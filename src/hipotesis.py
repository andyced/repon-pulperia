from __future__ import annotations

import pandas as pd
from scipy import stats

from .libro import es_quincena

ALFA = 0.05


def _resultado(pregunta, h0, prueba, estadistico, p, si, no, detalle, n):
    return {
        "pregunta": pregunta,
        "h0": h0,
        "prueba": prueba,
        "estadistico": float(estadistico),
        "p": float(p),
        "significativo": bool(p < ALFA),
        "conclusion": si if p < ALFA else no,
        "detalle": detalle,
        "n": int(n),
    }


def venta_diaria(productos: pd.DataFrame) -> pd.DataFrame:
    d = productos.groupby("fecha", as_index=False)["ingreso"].sum().rename(columns={"ingreso": "venta"})
    d["fecha"] = pd.to_datetime(d["fecha"])
    d["dow"] = d["fecha"].dt.day_of_week
    d["quincena"] = es_quincena(d["fecha"]).to_numpy()
    d["finde"] = (d["dow"] >= 5).astype(int)
    return d


def prueba_quincena(dia: pd.DataFrame) -> dict | None:
    rel = dia["venta"] / dia.groupby("dow")["venta"].transform("mean")
    a, b = rel[dia["quincena"] == 1], rel[dia["quincena"] == 0]
    if len(a) < 5 or len(b) < 5:
        return None
    t, p = stats.ttest_ind(a, b, equal_var=False)
    sube = 100 * (a.mean() / b.mean() - 1)
    return _resultado(
        "¿Se vende más en quincena?",
        "La venta en quincena es igual a la del resto del mes.",
        "t de Welch (venta relativa a su día de semana)",
        t, p,
        f"Sí: en quincena se vende {sube:+.0f}% respecto a días comparables. Conviene reforzar el pedido antes del 15 y del fin de mes.",
        "No hay evidencia suficiente de que la quincena cambie la venta.",
        f"Promedio relativo: {a.mean():.3f} en quincena vs {b.mean():.3f} fuera ({len(a)} y {len(b)} días).",
        len(dia),
    )


def prueba_fin_de_semana(dia: pd.DataFrame) -> dict | None:
    a, b = dia.loc[dia["finde"] == 1, "venta"], dia.loc[dia["finde"] == 0, "venta"]
    if len(a) < 4 or len(b) < 4:
        return None
    u, p = stats.mannwhitneyu(a, b, alternative="greater")
    return _resultado(
        "¿El fin de semana se vende más?",
        "La venta de sábado y domingo no es mayor que la de entre semana.",
        "U de Mann-Whitney (una cola)",
        u, p,
        f"Sí: la mediana del fin de semana es L. {a.median():,.0f} contra L. {b.median():,.0f} entre semana.",
        "No hay evidencia de que el fin de semana se venda más.",
        f"Medianas: L. {a.median():,.0f} (fin de semana) y L. {b.median():,.0f} (entre semana).",
        len(dia),
    )


def prueba_dia_semana(dia: pd.DataFrame) -> dict | None:
    grupos = [g["venta"].to_numpy() for _, g in dia.groupby("dow") if len(g) >= 3]
    if len(grupos) < 3:
        return None
    h, p = stats.kruskal(*grupos)
    nombres = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
    med = dia.groupby("dow")["venta"].median()
    return _resultado(
        "¿La venta cambia según el día de la semana?",
        "Todos los días de la semana venden lo mismo.",
        "Kruskal-Wallis",
        h, p,
        f"Sí: el día más fuerte es el {nombres[int(med.idxmax())]} y el más flojo el {nombres[int(med.idxmin())]}. Por eso los modelos usan el día de la semana.",
        "No hay evidencia de diferencias entre días de la semana.",
        f"{len(grupos)} grupos con {len(dia)} días en total.",
        len(dia),
    )


def prueba_modelo(bt: pd.DataFrame, mejor: str, base: str = "Promedio 7 días") -> dict | None:
    """Si el método elegido ES el más sencillo, no hay nada que comparar y no se hace la prueba."""
    if bt is None or bt.empty or mejor == base:
        return None
    ok = bt.loc[bt["censurado"] == 0]
    llave = ["fecha", "producto", "origen"]
    a = ok.loc[ok["modelo"] == mejor].set_index(llave)
    b = ok.loc[ok["modelo"] == base].set_index(llave)
    comun = a.index.intersection(b.index)
    if len(comun) < 20:
        return None
    ea = (a.loc[comun, "pred"] - a.loc[comun, "vendidas"]).abs()
    eb = (b.loc[comun, "pred"] - b.loc[comun, "vendidas"]).abs()
    w, p = stats.wilcoxon(ea, eb, alternative="less", zero_method="wilcox")
    return _resultado(
        f"¿{mejor} se equivoca menos que el {base.lower()}?",
        f"El error de {mejor} no es menor que el del {base.lower()}.",
        "Wilcoxon de rangos con signo (errores pareados, una cola)",
        w, p,
        f"Sí: el error típico baja de {eb.mean():.2f} a {ea.mean():.2f} unidades por producto y día. La mejora no es casualidad.",
        f"No hay evidencia suficiente de que {mejor} mejore al {base.lower()}.",
        f"{len(comun):,} pronósticos pareados (mismo día, producto y corte), solo días sin agotado.",
        len(comun),
    )


def todas(productos: pd.DataFrame, bt: pd.DataFrame | None = None, mejor: str | None = None) -> list[dict]:
    if productos.empty:
        return []
    dia = venta_diaria(productos)
    pruebas = [prueba_quincena(dia), prueba_fin_de_semana(dia), prueba_dia_semana(dia)]
    if bt is not None and mejor:
        pruebas.append(prueba_modelo(bt, mejor))
    return [p for p in pruebas if p is not None]


def con_signo(p: float) -> str:
    return "< 0.001" if p < 0.001 else f"{p:.3f}"


