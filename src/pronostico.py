from __future__ import annotations

import numpy as np
import pandas as pd

from .libro import es_feriado, es_quincena

# Ordenados de lo más sencillo a lo más complejo (el orden importa para desempatar en `elegir_modelo`).
MODELOS = [
    "Promedio 7 días",
    "Promedio por día de semana",
    "Gradient Boosting",
]

DESCRIPCION = {
    "Promedio 7 días": "Promedio de la demanda de la última semana. Reacciona rápido a cambios recientes.",
    "Promedio por día de semana": "Promedio de los últimos 4 lunes, martes, etc. Captura que unos días se vende más que otros.",
    "Gradient Boosting": "Un solo modelo de aprendizaje automático para todos los productos (pérdida Poisson) con día de "
                         "semana, quincena, feriados, rezagos y promedios móviles.",
}

TOLERANCIA = 0.01  # 1 punto de WAPE: por debajo de esa diferencia se prefiere el método más sencillo
MIN_PUNTOS = 50  # días-producto sin agotado necesarios en la validación para confiar en la comparación
MAX_CATEGORIAS = 255  # límite de categorías de HistGradientBoostingRegressor

FEATURES = ["prod_code", "dow", "dia", "quincena", "feriado", "lag7", "lag14", "media_dow", "media28", "std28"]


# --------------------------------------------------------- días con información
#
# El historial diario (almacen.pack) solo tiene filas para los días con actividad registrada:
#   - Día registrado con ventas: un producto que no aparece en ninguna venta tiene vendidas = 0.
#     Es un cero con evidencia (la tienda vendió ese día; ese producto no).
#   - Día sin ninguna actividad: no tiene filas. Es un dato FALTANTE y nunca se convierte en 0.
#   - Día con actividad pero sin NINGUNA venta en toda la tienda (por ejemplo, solo se anotó una compra):
#     no se puede saber si no se vendió nada o si no se anotaron las ventas. Para los modelos se trata
#     como faltante (venta desconocida), no como demanda cero.
# En la rejilla del pronóstico (`_panel`) los faltantes quedan como NaN: los promedios usan solo días con
# información, Gradient Boosting no entrena con ellos (y sus rezagos quedan como valor faltante) y la
# validación no los evalúa.


def dias_con_ventas(productos: pd.DataFrame) -> pd.Index:
    """Fechas con al menos una venta registrada en la tienda (las que usan los modelos)."""
    if productos.empty:
        return pd.DatetimeIndex([])
    total = productos.groupby("fecha")["vendidas"].sum()
    return pd.DatetimeIndex(total.index[total > 0])


# --------------------------------------------------------- demanda censurada


def corregir_censura(productos: pd.DataFrame, semanas: int = 8) -> pd.DataFrame:
    """Devuelve fecha, producto, area, vendidas, se_acabo, demanda (corregida) y censurado.

    Solo usa días con ventas registradas en la tienda (ver `dias_con_ventas`)."""
    cols = ["fecha", "producto", "area", "vendidas", "se_acabo"]
    d = productos.loc[productos["fecha"].isin(dias_con_ventas(productos)), cols].copy()
    d = d.sort_values(["producto", "fecha"]).reset_index(drop=True)
    d["fecha"] = pd.to_datetime(d["fecha"])
    d["dow"] = d["fecha"].dt.day_of_week
    limpio = d["vendidas"].where(d["se_acabo"] == 0).astype(float)
    d["_limpio"] = limpio
    # Promedio de los mismos días de la semana anteriores (solo pasado, sin días agotados).
    ref = d.groupby(["producto", "dow"])["_limpio"].transform(
        lambda s: s.shift(1).rolling(semanas, min_periods=1).mean()
    )
    est = np.where(ref.notna(), np.round(ref), d["vendidas"] + 1)
    d["censurado"] = d["se_acabo"].astype(int)
    d["demanda"] = np.where(d["censurado"] == 1, np.maximum(d["vendidas"], est), d["vendidas"]).astype(float)
    return d.drop(columns=["_limpio", "dow"]).sort_values(["fecha", "producto"]).reset_index(drop=True)


# ------------------------------------------------------------------ features


def _panel(dem: pd.DataFrame, futuro: int = 0) -> pd.DataFrame:
    """Rejilla completa fecha × producto (rellena huecos y agrega `futuro` días vacíos)."""
    fechas = pd.date_range(dem["fecha"].min(), dem["fecha"].max() + pd.Timedelta(days=futuro), freq="D")
    prods = sorted(dem["producto"].unique())
    idx = pd.MultiIndex.from_product([prods, fechas], names=["producto", "fecha"])
    p = dem.set_index(["producto", "fecha"])[["demanda", "vendidas", "se_acabo", "censurado"]].reindex(idx).reset_index()
    area = dem.groupby("producto")["area"].last()
    p["area"] = p["producto"].map(area)
    return p


def _features(p: pd.DataFrame) -> pd.DataFrame:
    p = p.sort_values(["producto", "fecha"]).reset_index(drop=True)
    g = p.groupby("producto")["demanda"]
    p["lag7"] = g.shift(7)
    p["lag14"] = g.shift(14)
    lags = pd.concat([g.shift(k) for k in (7, 14, 21, 28)], axis=1)
    p["media_dow"] = lags.mean(axis=1)
    p["media28"] = g.transform(lambda s: s.shift(7).rolling(28, min_periods=7).mean())
    p["std28"] = g.transform(lambda s: s.shift(7).rolling(28, min_periods=7).std())
    p["dow"] = p["fecha"].dt.day_of_week
    p["dia"] = p["fecha"].dt.day
    p["quincena"] = es_quincena(p["fecha"]).to_numpy()
    p["feriado"] = es_feriado(p["fecha"]).to_numpy()
    codigos = {n: i for i, n in enumerate(sorted(p["producto"].unique()))}
    p["prod_code"] = p["producto"].map(codigos)
    return p


# -------------------------------------------------------------------- modelos


def _pred_simple(hist: pd.DataFrame, destino: pd.DataFrame, modelo: str) -> np.ndarray:
    """hist: historial hasta el origen. destino: filas fecha/producto a pronosticar."""
    hist = hist.sort_values("fecha")
    if modelo == "Promedio 7 días":
        val = hist.groupby("producto").tail(7).groupby("producto")["demanda"].mean()
        return destino["producto"].map(val).to_numpy(dtype=float)
    if modelo == "Promedio por día de semana":
        h = hist.assign(dow=hist["fecha"].dt.day_of_week)
        val = h.groupby(["producto", "dow"]).tail(4).groupby(["producto", "dow"])["demanda"].mean()
        claves = list(zip(destino["producto"], destino["fecha"].dt.day_of_week))
        return np.array([val.get(k, np.nan) for k in claves], dtype=float)
    raise ValueError(modelo)


def _columnas(feat: pd.DataFrame) -> tuple[list[str], bool]:
    """El producto entra como variable categórica solo si hay ≤ 255 productos (límite de scikit-learn).
    Con más productos se omite: el nivel de cada uno ya lo describen sus rezagos y promedios."""
    if feat["prod_code"].nunique() <= MAX_CATEGORIAS:
        return FEATURES, True
    return [f for f in FEATURES if f != "prod_code"], False


def _gbm(categorico: bool = True):
    from sklearn.ensemble import HistGradientBoostingRegressor

    return HistGradientBoostingRegressor(
        loss="poisson",
        learning_rate=0.05,
        max_iter=300,
        max_leaf_nodes=15,
        min_samples_leaf=20,
        l2_regularization=1.0,
        categorical_features=[0] if categorico else None,
        random_state=7,
    )


def _pred_gbm(feat: pd.DataFrame, origen: pd.Timestamp, destino_mask: pd.Series) -> np.ndarray:
    """Entrena SOLO con filas hasta el origen (sin fuga de información) y pronostica las filas de destino."""
    cols, categorico = _columnas(feat)
    train = feat.loc[(feat["fecha"] <= origen) & feat["media28"].notna() & feat["demanda"].notna()]
    destino = feat.loc[destino_mask, cols]
    if destino.empty or len(train) < 50 or train["demanda"].sum() <= 0:
        return np.full(len(destino), np.nan)  # sin datos suficientes: se rellena con un método simple
    modelo = _gbm(categorico).fit(train[cols], train["demanda"])
    return modelo.predict(destino)


def _predecir(modelo: str, dem_hist: pd.DataFrame, destino: pd.DataFrame, feat=None, origen=None, mask=None) -> np.ndarray:
    """Pronóstico de `destino` con `modelo`. Si un método no puede estimar alguna fila (producto nuevo o
    sin ese día de la semana en su historial), esa fila usa el promedio de 7 días y, si tampoco hay, 0.
    Así todos los métodos pronostican exactamente las mismas filas y se comparan en igualdad de condiciones."""
    if modelo == "Gradient Boosting":
        pred = _pred_gbm(feat, origen, mask)
    else:
        pred = _pred_simple(dem_hist, destino, modelo)
    if np.isnan(pred).any() and modelo != "Promedio 7 días":
        pred = np.where(np.isnan(pred), _pred_simple(dem_hist, destino, "Promedio 7 días"), pred)
    return np.nan_to_num(pred, nan=0.0)


# ------------------------------------------------------------------- backtest


def _un_corte(modelos, dem, feat, origen, horizonte):
    fin = origen + pd.Timedelta(days=horizonte)
    hist = dem.loc[dem["fecha"] <= origen]
    mask = (feat["fecha"] > origen) & (feat["fecha"] <= fin) & feat["vendidas"].notna()
    destino = feat.loc[mask, ["fecha", "producto", "area", "vendidas", "se_acabo", "censurado", "demanda"]].copy()
    salida = []
    for m in modelos:
        pred = _predecir(m, hist, destino, feat, origen, mask)
        salida.append(destino.assign(modelo=m, origen=origen, pred=np.clip(pred, 0, None)))
    return pd.concat(salida, ignore_index=True)


def backtest(productos: pd.DataFrame, cortes: int = 8, horizonte: int = 7, modelos=None, n_jobs: int = -1) -> pd.DataFrame:
    """Predicciones fuera de muestra con origen móvil. Una fila por fecha × producto × modelo × corte.

    Cada corte entrena solo con el pasado y pronostica los `horizonte` días siguientes. Se omiten los
    cortes cuya semana siguiente no tiene ventas registradas (por ejemplo, días en que no se abrió).
    Los cortes son independientes, así que se reparten entre los núcleos del procesador (joblib).
    """
    from joblib import Parallel, delayed

    modelos = list(modelos or MODELOS)
    vacio = pd.DataFrame(columns=["fecha", "producto", "modelo", "origen", "pred", "vendidas", "censurado", "horizonte"])
    dem = corregir_censura(productos)
    if dem.empty:
        return vacio
    feat = _features(_panel(dem))
    ultima = dem["fecha"].max()
    minimo = dem["fecha"].min() + pd.Timedelta(days=41)  # cada corte entrena con al menos 42 días (del día 0 al 41)
    fechas = set(dem["fecha"])
    origenes = [ultima - pd.Timedelta(days=horizonte * k) for k in range(cortes, 0, -1)]
    origenes = [o for o in origenes if o >= minimo
                and any(o + pd.Timedelta(days=d) in fechas for d in range(1, horizonte + 1))]
    if not origenes:
        return vacio
    partes = Parallel(n_jobs=n_jobs)(delayed(_un_corte)(modelos, dem, feat, o, horizonte) for o in origenes)
    bt = pd.concat(partes, ignore_index=True)
    bt["horizonte"] = (bt["fecha"] - bt["origen"]).dt.days
    return bt


def metricas(bt: pd.DataFrame, por: str | list = "modelo") -> pd.DataFrame:
    """Error medido solo en días sin agotado (ahí lo vendido sí es la demanda real).

    WAPE = Σ|pronóstico − vendido| / Σ vendido. Solo se usan las filas (fecha, producto, corte) que
    TODOS los métodos pronosticaron, para que la comparación sea en igualdad de condiciones.
    """
    ok = bt.loc[bt["censurado"] == 0].copy()
    llave = ["fecha", "producto", "origen"]
    n_modelos = ok["modelo"].nunique()
    ok = ok.loc[ok.groupby(llave)["modelo"].transform("nunique") == n_modelos]
    ok["err"] = ok["pred"] - ok["vendidas"]
    ok["abs"] = ok["err"].abs()
    g = ok.groupby(por)
    vendidas = g["vendidas"].sum().replace(0, np.nan)
    out = pd.DataFrame(
        {
            "MAE": g["abs"].mean(),
            "RMSE": np.sqrt(g["err"].apply(lambda e: (e**2).mean())),
            "WAPE": g["abs"].sum() / vendidas,
            "Sesgo": g["err"].sum() / vendidas,
            "n": g.size(),
        }
    )
    return out.sort_values("WAPE") if por == "modelo" else out


def elegir_modelo(bt: pd.DataFrame, dias: int) -> tuple[str, str]:
    """Devuelve (método elegido, motivo en palabras sencillas).

    - Si la validación tiene información suficiente (al menos 2 cortes y 50 días-producto sin agotado),
      gana el método con menor WAPE. Si un método más sencillo queda a menos de `TOLERANCIA`
      (1 punto porcentual) del mejor, se prefiere el sencillo: un modelo complejo solo se usa
      si de verdad se equivoca menos, no porque esté disponible.
    - Si no, se usa un método sencillo según los días de historial.
    """
    if bt is not None and len(bt) and bt["origen"].nunique() >= 2:
        met = metricas(bt)
        if met["n"].min() >= MIN_PUNTOS and met["WAPE"].notna().all():
            mejor = float(met["WAPE"].min())
            elegido = next(m for m in MODELOS if m in met.index and met.loc[m, "WAPE"] <= mejor + TOLERANCIA)
            motivo = (f"Es el que menos se equivocó al probarlo con semanas pasadas "
                      f"(error de {met.loc[elegido, 'WAPE']:.0%} de lo vendido).")
            if met.loc[elegido, "WAPE"] > mejor:
                motivo = (f"Se equivoca casi lo mismo que el mejor (error de {met.loc[elegido, 'WAPE']:.0%} contra "
                          f"{mejor:.0%}) y es más sencillo.")
            return elegido, motivo
    if dias >= 28:
        return "Promedio por día de semana", (f"Todavía no hay historial suficiente para comparar los métodos ({dias} días); "
                                              "se usa el promedio por día de semana, que ya tiene al menos 4 semanas de datos.")
    return "Promedio 7 días", f"Con {dias} días de historial se usa el promedio de los últimos 7 días."


def error_por_producto(bt: pd.DataFrame, modelo: str) -> pd.Series:
    """Desviación estándar del error diario por producto (se usa para el stock de seguridad)."""
    ok = bt.loc[(bt["modelo"] == modelo) & (bt["censurado"] == 0)]
    sd = (ok["pred"] - ok["vendidas"]).groupby(ok["producto"]).std()
    return sd.fillna(sd.median() if len(sd) else 1.0)


# ------------------------------------------------------------------ pronóstico


def pronosticar(productos: pd.DataFrame, modelo: str = "Gradient Boosting", horizonte: int = 7) -> pd.DataFrame:
    """Pronóstico de los próximos `horizonte` días: fecha, producto, area, pred."""
    dem = corregir_censura(productos)
    if dem.empty:  # sin ningún día con ventas no hay nada que pronosticar
        return pd.DataFrame(columns=["fecha", "producto", "area", "pred"])
    ultima = dem["fecha"].max()
    feat = _features(_panel(dem, futuro=horizonte))
    mask = feat["fecha"] > ultima
    destino = feat.loc[mask, ["fecha", "producto", "area"]].copy()
    pred = _predecir(modelo, dem, destino, feat, ultima, mask)
    destino["pred"] = np.clip(pred, 0, None)
    return destino.sort_values(["fecha", "producto"]).reset_index(drop=True)


def importancia_gbm(productos: pd.DataFrame, repeticiones: int = 5) -> pd.DataFrame:
    """Importancia por permutación de las variables del Gradient Boosting (últimas 4 semanas como prueba)."""
    from sklearn.inspection import permutation_importance

    dem = corregir_censura(productos)
    feat = _features(_panel(dem)).dropna(subset=["media28", "demanda"])
    cols, categorico = _columnas(feat)
    corte = feat["fecha"].max() - pd.Timedelta(days=28)
    train, test = feat.loc[feat["fecha"] <= corte], feat.loc[feat["fecha"] > corte]
    m = _gbm(categorico).fit(train[cols], train["demanda"])
    r = permutation_importance(
        m, test[cols], test["demanda"], n_repeats=repeticiones, random_state=0, scoring="neg_mean_absolute_error"
    )
    nombres = {
        "prod_code": "Producto", "dow": "Día de la semana", "dia": "Día del mes", "quincena": "Quincena",
        "feriado": "Feriado", "lag7": "Venta hace 7 días", "lag14": "Venta hace 14 días",
        "media_dow": "Promedio mismo día (4 sem.)", "media28": "Promedio 28 días", "std28": "Variabilidad 28 días",
    }
    return (
        pd.DataFrame({"variable": [nombres[f] for f in cols], "importancia": r.importances_mean})
        .sort_values("importancia", ascending=False)
        .reset_index(drop=True)
    )
