from __future__ import annotations

from urllib.parse import quote

from .negocio import NOMBRE

import numpy as np
import pandas as pd

TRAMOS = [(0, 15, "0–15 días"), (16, 30, "16–30 días"), (31, 60, "31–60 días"), (61, 10_000, "Más de 60 días")]
VARS_CLUSTER = ["saldo_log", "ratio_pago", "dias_sin_abono_log", "edad_deuda_log"]
VARS_MODELO = ["saldo_log", "ratio_pago", "dias_sin_abono_log", "edad_deuda_log", "cargos_30", "n_abonos_90", "antiguedad_log"]

SEGMENTOS = ["Paga bien", "Paga con retraso", "Requiere seguimiento"]  # de menor a mayor riesgo
DESCRIPCION_SEGMENTOS = {
    "Paga bien": "Clientes con buen comportamiento de pago: abonan seguido y deben poco tiempo.",
    "Paga con retraso": "Clientes que suelen pagar, pero con retraso.",
    "Requiere seguimiento": "Clientes con deuda más vieja y pocos abonos recientes: conviene darles seguimiento.",
}
SIN_GRUPO = "Sin datos suficientes"
ACCION_POR_SEGMENTO = {"Paga bien": "Puede seguir fiando", "Paga con retraso": "Recordar cobro",
                       "Requiere seguimiento": "Cobrar ya / solo contado"}
FACTOR_LIMITE = {"Al día": 1.0, "Puede seguir fiando": 1.0, "Recordar cobro": 0.5, "Cobrar ya / solo contado": 0.0}
AUC_MINIMO = 0.6  # por debajo, el modelo casi no ordena mejor que el azar y no se muestra como predicción
MIN_CLIENTES_K = 2  # K-Means necesita al menos 2 clientes por grupo


# ------------------------------------------------------------------ perfil


def _fifo(cargos: pd.DataFrame, abonado: float, al: pd.Timestamp) -> pd.DataFrame:
    """Aplica lo abonado a los cargos más viejos primero. Devuelve los cargos que siguen abiertos."""
    abiertos = cargos.sort_values("fecha")[["fecha", "monto"]].copy()
    resto = abonado
    pendientes = []
    for fecha, monto in abiertos.itertuples(index=False):
        if resto >= monto:
            resto -= monto
            continue
        pendientes.append({"fecha": fecha, "pendiente": monto - resto, "edad": (al - fecha).days})
        resto = 0
    return pd.DataFrame(pendientes, columns=["fecha", "pendiente", "edad"])


def perfil_clientes(fiado: pd.DataFrame, al: pd.Timestamp | None = None) -> pd.DataFrame:
    if fiado.empty:
        return pd.DataFrame()
    al = pd.Timestamp(al) if al is not None else pd.Timestamp(fiado["fecha"].max())
    mov = fiado.loc[fiado["fecha"] <= al]
    filas = []
    for cliente, g in mov.groupby("cliente"):
        car = g.loc[g["tipo"] == "Fiado"]
        abo = g.loc[g["tipo"] == "Abono"]
        cargos, abonos = float(car["monto"].sum()), float(abo["monto"].sum())
        saldo = cargos - abonos
        abiertos = _fifo(car, abonos, al)
        edad_prom = float(np.average(abiertos["edad"], weights=abiertos["pendiente"])) if len(abiertos) else 0.0
        primero = g["fecha"].min()
        ult_abono = abo["fecha"].max() if len(abo) else pd.NaT
        dias_sin_abono = (al - (ult_abono if pd.notna(ult_abono) else primero)).days
        fila = {
            "cliente": cliente,
            "telefono": g["telefono"].iloc[-1],
            "barrio": g["barrio"].iloc[-1],
            "cargos": cargos,
            "abonos": abonos,
            "saldo": round(saldo, 2),
            "ratio_pago": abonos / cargos if cargos > 0 else 1.0,
            "dias_sin_abono": int(dias_sin_abono),
            "ultimo_abono": ult_abono,
            "ultimo_cargo": car["fecha"].max() if len(car) else pd.NaT,
            "edad_deuda": edad_prom,
            "deuda_mas_vieja": int(abiertos["edad"].max()) if len(abiertos) else 0,
            "cargos_30": float(car.loc[car["fecha"] > al - pd.Timedelta(days=30), "monto"].sum()),
            "compra_mensual": float(car.loc[car["fecha"] > al - pd.Timedelta(days=90), "monto"].sum())
            / max(1.0, min(90, (al - primero).days + 1) / 30),
            "n_abonos_90": int((abo["fecha"] > al - pd.Timedelta(days=90)).sum()),
            "antiguedad": int((al - primero).days),
        }
        for a, b, nombre in TRAMOS:
            fila[nombre] = float(abiertos.loc[abiertos["edad"].between(a, b), "pendiente"].sum()) if len(abiertos) else 0.0
        filas.append(fila)
    out = pd.DataFrame(filas)
    out["saldo_log"] = np.log1p(out["saldo"].clip(lower=0))
    out["dias_sin_abono_log"] = np.log1p(out["dias_sin_abono"])
    out["edad_deuda_log"] = np.log1p(out["edad_deuda"])
    out["antiguedad_log"] = np.log1p(out["antiguedad"])
    return out.sort_values("saldo", ascending=False).reset_index(drop=True)


def antiguedad(perfil: pd.DataFrame) -> pd.DataFrame:
    """Cartera total por tramo de antigüedad."""
    if perfil.empty:
        return pd.DataFrame(columns=["tramo", "monto"])
    return pd.DataFrame({"tramo": [t[2] for t in TRAMOS], "monto": [perfil[t[2]].sum() for t in TRAMOS]})


# ---------------------------------------------------------------- clustering


def segmentar(perfil: pd.DataFrame, k: int = 3, semilla: int = 0) -> tuple[pd.DataFrame, dict]:
    from sklearn.cluster import KMeans
    from sklearn.metrics import silhouette_score
    from sklearn.preprocessing import StandardScaler

    p = perfil.copy()
    if len(p) < MIN_CLIENTES_K * k:
        p["segmento"] = SIN_GRUPO
        return p, {"silueta": {}}
    X = StandardScaler().fit_transform(p[VARS_CLUSTER])
    siluetas = {}
    for kk in range(2, min(6, len(p))):
        etiquetas = KMeans(n_clusters=kk, n_init=20, random_state=semilla).fit_predict(X)
        siluetas[kk] = float(silhouette_score(X, etiquetas))
    km = KMeans(n_clusters=k, n_init=20, random_state=semilla).fit(X)
    p["cluster"] = km.labels_
    # Índice de riesgo de cada centro: más días sin abonar y deuda más vieja = peor; más % pagado = mejor.
    c = pd.DataFrame(km.cluster_centers_, columns=VARS_CLUSTER)
    riesgo = c["dias_sin_abono_log"] + c["edad_deuda_log"] + 0.5 * c["saldo_log"] - c["ratio_pago"]
    orden = riesgo.sort_values().index.tolist()
    nombres = SEGMENTOS if k == 3 else [f"Grupo {i + 1}" for i in range(k)]
    mapa = {cl: nombres[i] for i, cl in enumerate(orden)}
    p["segmento"] = p["cluster"].map(mapa)
    # Si un grupo queda con menos de MIN_CLIENTES_K clientes, suele ser un caso atípico y no un grupo real.
    return p, {"silueta": siluetas, "centros": c.assign(segmento=[mapa[i] for i in c.index]),
               "grupo_minimo": int(p["segmento"].value_counts().min())}


# ------------------------------------------------------- modelo probabilidad


def dataset_historico(fiado: pd.DataFrame, cada: int = 7, ventana: int = 30, minimo_saldo: float = 20) -> pd.DataFrame:
    """Fotos semanales: variables del cliente en la fecha s y si abonó ≥ 50% del saldo en (s, s+30]."""
    if fiado.empty:
        return pd.DataFrame()
    ini = fiado["fecha"].min() + pd.Timedelta(days=30)
    fin = fiado["fecha"].max() - pd.Timedelta(days=ventana)
    filas = []
    for s in pd.date_range(ini, fin, freq=f"{cada}D"):
        perf = perfil_clientes(fiado, al=s)
        perf = perf.loc[perf["saldo"] >= minimo_saldo]
        if perf.empty:
            continue
        fut = fiado.loc[(fiado["tipo"] == "Abono") & (fiado["fecha"] > s) & (fiado["fecha"] <= s + pd.Timedelta(days=ventana))]
        pagado = fut.groupby("cliente")["monto"].sum()
        perf = perf.assign(foto=s, pago_futuro=perf["cliente"].map(pagado).fillna(0))
        perf["pago"] = (perf["pago_futuro"] >= 0.5 * perf["saldo"]).astype(int)
        filas.append(perf)
    return pd.concat(filas, ignore_index=True) if filas else pd.DataFrame()


def _logit():
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    return make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced", max_iter=1000))


def modelo_pago(fiado: pd.DataFrame, ventana: int = 30) -> dict:
    """Entrena con corte temporal (últimas fotos = prueba), reporta métricas y reentrena con todo.

    Entre entrenamiento y prueba se deja un hueco de `ventana` días: la etiqueta de una foto mira los
    30 días siguientes, así que las fotos de entrenamiento no pueden usar pagos del periodo de prueba.
    """
    from sklearn.metrics import accuracy_score, roc_auc_score

    falta = {"ok": False, "motivo": "Todavía no hay suficiente historial de fiado para entrenar y evaluar el modelo de "
                                    "probabilidad de pago. Hacen falta varias semanas con fiados y abonos de distintos clientes."}
    hist = dataset_historico(fiado, ventana=ventana)
    if hist.empty or hist["pago"].nunique() < 2 or len(hist) < 40:
        return falta
    fotos = sorted(hist["foto"].unique())
    corte = fotos[int(len(fotos) * 0.7)]
    train = hist.loc[hist["foto"] + pd.Timedelta(days=ventana) <= corte]
    test = hist.loc[hist["foto"] >= corte]
    if len(train) < 30 or len(test) < 10 or train["pago"].nunique() < 2 or test["pago"].nunique() < 2:
        return falta
    m = _logit().fit(train[VARS_MODELO], train["pago"])
    prob = m.predict_proba(test[VARS_MODELO])[:, 1]
    res = {"ok": True, "n": len(hist), "n_train": len(train), "n_test": len(test), "tasa_pago": float(hist["pago"].mean()),
           "auc": float(roc_auc_score(test["pago"], prob)),
           "accuracy": float(accuracy_score(test["pago"], prob >= 0.5)),
           "base": float(max(test["pago"].mean(), 1 - test["pago"].mean()))}
    if res["auc"] < AUC_MINIMO:
        return {"ok": False, "auc": res["auc"],
                "motivo": f"El modelo de probabilidad de pago se probó con las semanas más recientes y no ordenó a los clientes "
                          f"mejor que el azar (AUC {res['auc']:.2f}, se pide al menos {AUC_MINIMO}). Por eso no se muestra."}
    final = _logit().fit(hist[VARS_MODELO], hist["pago"])
    res["modelo"] = final
    coefs = final[-1].coef_[0]
    res["coeficientes"] = pd.DataFrame({"variable": VARS_MODELO, "coef": coefs}).sort_values("coef")
    return res


# ------------------------------------------------------------- tabla final


def link_whatsapp(telefono: str, cliente: str, saldo: float, tienda: str = NOMBRE) -> str:
    digitos = "".join(ch for ch in str(telefono) if ch.isdigit())
    if len(digitos) == 8:
        digitos = "504" + digitos
    if not digitos:
        return ""
    texto = (
        f"Buenas {cliente.split()[0]}, le saluda {tienda}. "
        f"Su saldo pendiente es de L. {saldo:,.0f}. ¿Cuándo podría pasar a abonar? Muchas gracias."
    )
    return f"https://wa.me/{digitos}?text={quote(texto)}"


def tabla_cobro(fiado: pd.DataFrame, k: int = 3) -> tuple[pd.DataFrame, dict]:
    perfil = perfil_clientes(fiado)
    if perfil.empty:
        return perfil, {}
    seg, info = segmentar(perfil, k=k)
    mod = modelo_pago(fiado)
    debe = seg["saldo"] > 0
    if mod.get("ok"):
        seg["prob_pago"] = mod["modelo"].predict_proba(seg[VARS_MODELO])[:, 1]
        seg.loc[~debe, "prob_pago"] = 1.0
        seg["puntaje"] = (100 * seg["prob_pago"]).round(0).astype("Int64")
        seg["riesgo_lps"] = seg["saldo"].clip(lower=0) * (1 - seg["prob_pago"])
        seg["accion"] = np.select(
            [~debe, seg["prob_pago"] < 0.4, seg["prob_pago"] < 0.7],
            ["Al día", "Cobrar ya / solo contado", "Recordar cobro"],
            "Puede seguir fiando",
        )
        fuente = "modelo"
    else:
        # Sin modelo validado NO se inventa una probabilidad: la acción sale del grupo de K-Means
        # y, si tampoco hay grupos, de una regla explícita (más de 30 días sin abonar).
        seg["prob_pago"] = np.nan
        seg["puntaje"] = pd.array([pd.NA] * len(seg), dtype="Int64")
        seg["riesgo_lps"] = np.nan
        por_regla = np.where(seg["dias_sin_abono"] > 30, "Recordar cobro", "Puede seguir fiando")
        seg["accion"] = np.where(~debe, "Al día", seg["segmento"].map(ACCION_POR_SEGMENTO).fillna(pd.Series(por_regla, index=seg.index)))
        fuente = "segmentos" if (seg["segmento"] != SIN_GRUPO).any() else "regla"
    factor = seg["accion"].map(FACTOR_LIMITE).fillna(0.0)
    seg["limite_sugerido"] = (np.floor(seg["compra_mensual"] * factor / 50) * 50).clip(lower=0)
    seg["whatsapp"] = [
        link_whatsapp(t, c, s) if s > 0 else "" for t, c, s in zip(seg["telefono"], seg["cliente"], seg["saldo"])
    ]
    orden = "riesgo_lps" if fuente == "modelo" else "saldo"
    seg = seg.sort_values(orden, ascending=False).reset_index(drop=True)
    return seg, {**info, "modelo": mod, "fuente": fuente}
