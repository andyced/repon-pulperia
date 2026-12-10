from __future__ import annotations

import numpy as np
import pandas as pd

from .libro import FERIADOS, es_quincena


def conciliar(productos: pd.DataFrame, compras: pd.DataFrame) -> pd.DataFrame:
    if productos.empty or compras is None or compras.empty:
        return pd.DataFrame()
    c = compras.groupby(["fecha", "producto"], as_index=False)["cantidad"].sum().rename(columns={"cantidad": "compra"})
    d = productos[["fecha", "area", "producto", "vendidas", "stock", "costo", "precio"]].merge(c, on=["fecha", "producto"], how="left")
    d["compra"] = d["compra"].fillna(0).astype(int)
    d = d.sort_values(["producto", "fecha"]).reset_index(drop=True)
    d["stock_ayer"] = d.groupby("producto")["stock"].shift(1)
    d["esperado"] = d["stock_ayer"] + d["compra"] - d["vendidas"]
    d["merma"] = d["esperado"] - d["stock"]
    d["merma_lps"] = d["merma"] * d["costo"]
    return d.dropna(subset=["stock_ayer"]).reset_index(drop=True)


def resumen_mermas(conc: pd.DataFrame) -> pd.DataFrame:
    if conc.empty:
        return pd.DataFrame()
    g = conc.groupby("producto")
    out = pd.DataFrame(
        {
            "area": g["area"].last(),
            "faltante_uds": g["merma"].apply(lambda s: s.clip(lower=0).sum()),
            "sobrante_uds": g["merma"].apply(lambda s: (-s).clip(lower=0).sum()),
            "faltante_lps": g["merma_lps"].apply(lambda s: s.clip(lower=0).sum()),
            "dias_con_faltante": g["merma"].apply(lambda s: int((s > 0).sum())),
            "vendidas": g["vendidas"].sum(),
        }
    )
    out["merma_pct_venta"] = out["faltante_uds"] / out["vendidas"].replace(0, np.nan)
    return out.sort_values("faltante_lps", ascending=False).reset_index()


def alertas_mermas(conc: pd.DataFrame, minimo: int = 3) -> pd.DataFrame:
    """Semanas en que la merma de un producto se sale de lo normal para ese producto."""
    if conc.empty:
        return pd.DataFrame()
    w = conc.assign(semana=pd.to_datetime(conc["fecha"]).dt.to_period("W").dt.start_time)
    sem = w.groupby(["producto", "semana"], as_index=False).agg(merma=("merma", lambda s: s.clip(lower=0).sum()),
                                                                 merma_lps=("merma_lps", lambda s: s.clip(lower=0).sum()))
    base = sem.groupby("producto")["merma"].median()
    mad = sem.groupby("producto")["merma"].apply(lambda s: (s - s.median()).abs().median() * 1.4826)
    sem["normal"] = sem["producto"].map(base)
    sem["umbral"] = sem["normal"] + np.maximum(minimo, 3 * sem["producto"].map(mad))
    alerta = sem.loc[sem["merma"] > sem["umbral"]].copy()
    return alerta.sort_values(["semana", "merma"], ascending=[False, False]).reset_index(drop=True)


def dias_atipicos(productos: pd.DataFrame, umbral: float = 3.5, ventana: int = 28) -> pd.DataFrame:
    """Venta total diaria con su valor esperado, z robusto y etiqueta de calendario."""
    if productos.empty:
        return pd.DataFrame()
    v = productos.groupby("fecha", as_index=False).agg(venta=("ingreso", "sum"), agotados=("se_acabo", "sum"))
    v = v.sort_values("fecha").reset_index(drop=True)
    v["nivel"] = v["venta"].rolling(ventana, center=True, min_periods=7).median()
    v["dow"] = v["fecha"].dt.day_of_week
    factor = (v["venta"] / v["nivel"]).groupby(v["dow"]).median()
    v["esperado"] = v["nivel"] * v["dow"].map(factor)
    v["desvio"] = v["venta"] / v["esperado"] - 1
    med = v["desvio"].median()
    mad = (v["desvio"] - med).abs().median() * 1.4826
    v["z"] = (v["desvio"] - med) / (mad if mad > 0 else 1)
    v["atipico"] = (v["z"].abs() > umbral).astype(int)
    v["calendario"] = np.select(
        [v["fecha"].dt.strftime("%Y-%m-%d").isin(FERIADOS.keys()), es_quincena(v["fecha"]).to_numpy() == 1],
        [v["fecha"].dt.strftime("%Y-%m-%d").map(FERIADOS).fillna(""), "Quincena"],
        "",
    )
    return v.drop(columns=["dow"])
