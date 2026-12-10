from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

from .libro import COLS_COMPRAS, COLS_FIADO, COLS_PRODUCTOS, armar_pedidos, normalizar_compras, normalizar_fiado, normalizar_productos

RUTA = Path(__file__).resolve().parent.parent / "datos" / "historial.db"
CLAVE_FIADO = ["fecha", "cliente", "tipo", "producto", "monto"]


def _con(ruta: Path | None = None) -> sqlite3.Connection:
    ruta = Path(ruta or RUTA)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(ruta)


def _leer(con, tabla: str) -> pd.DataFrame:
    try:
        return pd.read_sql(f"SELECT * FROM {tabla}", con, parse_dates=["fecha"])
    except Exception:  # noqa: BLE001 — la tabla todavía no existe
        return pd.DataFrame()


def _fecha_txt(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["fecha"] = pd.to_datetime(out["fecha"]).dt.strftime("%Y-%m-%d")
    return out


def guardar(pack: dict, ruta: Path | None = None) -> dict:
    """Une el pack con lo que ya hay en la base y devuelve el pack completo."""
    with _con(ruta) as con:
        viejo = cargar(ruta)

        prod = pd.concat([viejo["productos"], pack["productos"]], ignore_index=True)
        prod = prod.drop_duplicates(["fecha", "producto"], keep="last")[COLS_PRODUCTOS]

        nuevas = pack.get("compras", pd.DataFrame(columns=COLS_COMPRAS))
        comp = viejo["compras"]
        if len(nuevas):
            comp = comp.loc[~comp["fecha"].isin(nuevas["fecha"].unique())] if len(comp) else comp
        comp = pd.concat([comp, nuevas], ignore_index=True).reindex(columns=COLS_COMPRAS)

        fia = pd.concat([viejo["fiado"], pack["fiado"]], ignore_index=True)
        if len(fia):
            fia["monto"] = fia["monto"].astype(float).round(2)
            fia = fia.drop_duplicates(CLAVE_FIADO, keep="last")
        fia = fia.reindex(columns=COLS_FIADO)

        _fecha_txt(prod).to_sql("productos", con, if_exists="replace", index=False)
        _fecha_txt(comp).to_sql("compras", con, if_exists="replace", index=False)
        _fecha_txt(fia).to_sql("fiado", con, if_exists="replace", index=False)
    return cargar(ruta)


def cargar(ruta: Path | None = None) -> dict:
    if not Path(ruta or RUTA).exists():
        from .libro import pack_vacio

        return pack_vacio()
    with _con(ruta) as con:
        prod, comp, fia = _leer(con, "productos"), _leer(con, "compras"), _leer(con, "fiado")
    productos = normalizar_productos(prod) if len(prod) else pd.DataFrame(columns=COLS_PRODUCTOS + ["ingreso", "margen"])
    return {
        "productos": productos,
        "compras": normalizar_compras(comp),
        "fiado": normalizar_fiado(fia),
        "pedidos": armar_pedidos(productos) if len(productos) else pd.DataFrame(),
    }


def borrar(ruta: Path | None = None) -> None:
    p = Path(ruta or RUTA)
    if p.exists():
        p.unlink()


def hay_datos(ruta: Path | None = None) -> bool:
    return Path(ruta or RUTA).exists() and len(cargar(ruta)["productos"]) > 0
