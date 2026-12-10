from __future__ import annotations

from statistics import NormalDist

import numpy as np
import pandas as pd

from .pronostico import corregir_censura


def z_de(nivel: float) -> float:
    return float(NormalDist().inv_cdf(nivel))


def ultimo_dia(productos: pd.DataFrame) -> pd.DataFrame:
    ult = productos["fecha"].max()
    return productos.loc[productos["fecha"] == ult].set_index("producto")


# --------------------------------------------------------------- pedido


def politica_pedido(
    productos: pd.DataFrame,
    pron: pd.DataFrame,
    sigma: pd.Series,
    nivel_servicio: float = 0.95,
    dias_entrega: int = 1,
    cada_cuanto: int = 2,
    stock_actual: pd.Series | None = None,
) -> pd.DataFrame:
    """`stock_actual` (opcional, índice = producto) reemplaza la existencia del último día cerrado
    por la existencia de este momento, cuando la app lleva el inventario en vivo."""
    hoy = ultimo_dia(productos).copy()
    if stock_actual is not None:
        hoy["stock"] = stock_actual.reindex(hoy.index).fillna(hoy["stock"])
    L, R = int(dias_entrega), int(cada_cuanto)
    z = z_de(nivel_servicio)
    pron = pron.sort_values("fecha")
    fechas = sorted(pron["fecha"].unique())
    en_l = pron.loc[pron["fecha"].isin(fechas[:L])].groupby("producto")["pred"].sum()
    en_lr = pron.loc[pron["fecha"].isin(fechas[: L + R])].groupby("producto")["pred"].sum()
    por_dia = pron.groupby("producto")["pred"].mean()

    out = pd.DataFrame(index=hoy.index)
    out["area"] = hoy["area"]
    out["stock"] = hoy["stock"].astype(int)
    out["demanda_dia"] = por_dia.reindex(out.index).fillna(0)
    out["demanda_periodo"] = en_lr.reindex(out.index).fillna(0)
    # Unidades enteras que se esperan vender en L+R días. Como el stock de seguridad es entero,
    # ceil(demanda + SS) = ceil(demanda) + SS: la explicación «demanda + seguridad − hay» cuadra exacto.
    out["demanda_uds"] = np.ceil(out["demanda_periodo"].round(6)).astype(int)
    s = sigma.reindex(out.index).fillna(sigma.median() if len(sigma) else 1.0)
    out["stock_seguridad"] = np.ceil(z * s * np.sqrt(L + R)).clip(lower=0).astype(int)
    out["punto_reorden"] = np.ceil(en_l.reindex(out.index).fillna(0) + z * s * np.sqrt(L)).astype(int)
    out["objetivo"] = (out["demanda_uds"] + out["stock_seguridad"]).astype(int)
    out["traer"] = (out["objetivo"] - out["stock"]).clip(lower=0).astype(int)
    out["cobertura_dias"] = np.where(out["demanda_dia"] > 0, out["stock"] / out["demanda_dia"], np.inf)
    out["urgente"] = (out["stock"] <= out["punto_reorden"]).astype(int)
    out["costo"] = hoy["costo"]
    out["total"] = (out["traer"] * out["costo"]).round(2)
    out = out.reset_index().sort_values(["urgente", "traer"], ascending=[False, False]).reset_index(drop=True)
    out["motivo"] = [explicar(f, L + R) for f in out.itertuples()]
    out["motivo_corto"] = [resumir(f) for f in out.itertuples()]
    return out


def resumir(f) -> str:
    """La misma cuenta de `explicar`, en pocas palabras (para tablas)."""
    if f.traer > 0:
        return f"Venta esperada {f.demanda_uds} + seguridad {f.stock_seguridad} − hay {f.stock}"
    return f"Alcanza: hay {f.stock}, se necesitan {f.demanda_uds + f.stock_seguridad}"


def _uds(n: int) -> str:
    return f"{n} unidad" if abs(n) == 1 else f"{n} unidades"


def explicar(f, dias: int) -> str:
    """Una frase que justifica la cantidad sugerida con los mismos números de la fórmula."""
    plazo = "el próximo día" if dias == 1 else f"los próximos {dias} días"
    hay = "no hay existencia" if f.stock <= 0 else f"actualmente hay {_uds(f.stock)} disponibles"
    if f.traer > 0:
        return (f"Se recomienda comprar {_uds(f.traer)} porque se espera vender {_uds(f.demanda_uds)} en {plazo}, "
                f"se necesitan {_uds(f.stock_seguridad)} adicionales como stock de seguridad y {hay}.")
    return (f"No hace falta comprar: hay {_uds(f.stock)} y alcanzan para la venta esperada en {plazo} "
            f"({_uds(f.demanda_uds)}) más el stock de seguridad ({_uds(f.stock_seguridad)}).")


# ------------------------------------------------------------- ABC / XYZ


def abc_xyz(productos: pd.DataFrame, valor: str = "margen", cortes_abc=(0.8, 0.95), cortes_xyz=(0.18, 0.30)) -> pd.DataFrame:
    dem = corregir_censura(productos)
    tot = productos.groupby("producto").agg(area=("area", "last"), valor=(valor, "sum"), ingreso=("ingreso", "sum"),
                                             margen=("margen", "sum"), dias_agotado=("se_acabo", "mean"))
    tot = tot.sort_values("valor", ascending=False)
    tot["participacion"] = tot["valor"] / tot["valor"].sum()
    tot["acumulado"] = tot["participacion"].cumsum()
    previo = tot["acumulado"] - tot["participacion"]
    tot["ABC"] = np.where(previo < cortes_abc[0], "A", np.where(previo < cortes_abc[1], "B", "C"))

    sem = dem.assign(semana=pd.to_datetime(dem["fecha"]).dt.to_period("W")).groupby(["producto", "semana"])["demanda"].sum()
    # Se descartan semanas incompletas en los extremos.
    dias_sem = dem.assign(semana=pd.to_datetime(dem["fecha"]).dt.to_period("W")).groupby(["producto", "semana"]).size()
    sem = sem[dias_sem == 7]
    cv = sem.groupby("producto").std() / sem.groupby("producto").mean()
    tot["cv_semanal"] = cv.reindex(tot.index)
    tot["XYZ"] = np.where(tot["cv_semanal"] < cortes_xyz[0], "X", np.where(tot["cv_semanal"] < cortes_xyz[1], "Y", "Z"))
    tot["segmento"] = tot["ABC"] + tot["XYZ"]
    tot["recomendacion"] = tot["segmento"].map(RECOMENDACION).fillna("")
    return tot.reset_index()


RECOMENDACION = {
    "AX": "Nunca debe faltar: pedido automático y stock de seguridad alto.",
    "AY": "Clave pero varía: revisar cada compra y ajustar en quincena.",
    "AZ": "Clave y errático: vigilar a diario, tener reserva.",
    "BX": "Estable: pedido automático con stock moderado.",
    "BY": "Revisión semanal.",
    "BZ": "Revisión semanal; comprar poco y seguido.",
    "CX": "Poco aporte y estable: mínimo en estante.",
    "CY": "Poco aporte: no sobre-comprar.",
    "CZ": "Poco aporte y errático (picos por apagones u ocasiones): tener poco y comprar por evento.",
}
