from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from .libro import (
    COLS_PRODUCTOS,
    armar_pedidos,
    normalizar_compras,
    normalizar_fiado,
    normalizar_productos,
)

VERSION_ESQUEMA = 1
DIR_DATOS = Path(os.environ.get("REPON_DATOS", Path(__file__).resolve().parent.parent / "datos"))
MODOS = {"demo": "Historial de referencia", "operacion": "Operación diaria"}
AREAS = ["Cocina", "Condimentos", "Bebidas", "Chucheria", "Aseo", "Lacteos", "Panaderia", "Otros"]
METODOS_PAGO = ["Efectivo", "Transferencia", "Tarjeta", "Fiado"]
MOTIVOS_MERMA = ["Vencido", "Dañado", "Perdido o robo", "Consumo propio", "Otro"]
FMT = "%Y-%m-%d %H:%M:%S"

ESQUEMA = """
CREATE TABLE IF NOT EXISTS productos (
    id            INTEGER PRIMARY KEY,
    nombre        TEXT    NOT NULL UNIQUE COLLATE NOCASE CHECK (length(trim(nombre)) > 0),
    area          TEXT    NOT NULL DEFAULT 'Otros',
    precio        REAL    NOT NULL CHECK (precio >= 0),
    costo         REAL    NOT NULL CHECK (costo >= 0),
    stock         INTEGER NOT NULL DEFAULT 0 CHECK (stock >= 0),
    stock_minimo  INTEGER NOT NULL DEFAULT 0 CHECK (stock_minimo >= 0),
    activo        INTEGER NOT NULL DEFAULT 1,
    creado        TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS clientes (
    id        INTEGER PRIMARY KEY,
    nombre    TEXT NOT NULL UNIQUE COLLATE NOCASE CHECK (length(trim(nombre)) > 0),
    telefono  TEXT NOT NULL DEFAULT '',
    barrio    TEXT NOT NULL DEFAULT '',
    limite    REAL CHECK (limite IS NULL OR limite >= 0),
    activo    INTEGER NOT NULL DEFAULT 1,
    creado    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS proveedores (
    id        INTEGER PRIMARY KEY,
    nombre    TEXT NOT NULL UNIQUE COLLATE NOCASE CHECK (length(trim(nombre)) > 0),
    telefono  TEXT NOT NULL DEFAULT '',
    activo    INTEGER NOT NULL DEFAULT 1,
    creado    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ventas (
    id          INTEGER PRIMARY KEY,
    fecha_hora  TEXT NOT NULL,
    metodo      TEXT NOT NULL CHECK (metodo IN ('Efectivo', 'Transferencia', 'Tarjeta', 'Fiado')),
    cliente_id  INTEGER REFERENCES clientes(id),
    total       REAL NOT NULL CHECK (total >= 0),
    nota        TEXT NOT NULL DEFAULT '',
    anulada     INTEGER NOT NULL DEFAULT 0,
    CHECK (metodo <> 'Fiado' OR cliente_id IS NOT NULL)
);
CREATE TABLE IF NOT EXISTS venta_detalle (
    id           INTEGER PRIMARY KEY,
    venta_id     INTEGER NOT NULL REFERENCES ventas(id) ON DELETE CASCADE,
    producto_id  INTEGER NOT NULL REFERENCES productos(id),
    cantidad     INTEGER NOT NULL CHECK (cantidad > 0),
    precio       REAL NOT NULL CHECK (precio >= 0),
    costo        REAL NOT NULL CHECK (costo >= 0)
);
CREATE TABLE IF NOT EXISTS compras (
    id            INTEGER PRIMARY KEY,
    fecha_hora    TEXT NOT NULL,
    proveedor_id  INTEGER REFERENCES proveedores(id),
    total         REAL NOT NULL CHECK (total >= 0),
    nota          TEXT NOT NULL DEFAULT '',
    origen        TEXT NOT NULL DEFAULT 'registro' CHECK (origen IN ('registro', 'importado')),
    anulada       INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS compra_detalle (
    id           INTEGER PRIMARY KEY,
    compra_id    INTEGER NOT NULL REFERENCES compras(id) ON DELETE CASCADE,
    producto_id  INTEGER NOT NULL REFERENCES productos(id),
    cantidad     INTEGER NOT NULL CHECK (cantidad > 0),
    costo        REAL NOT NULL CHECK (costo >= 0)
);
CREATE TABLE IF NOT EXISTS mermas (
    id           INTEGER PRIMARY KEY,
    fecha_hora   TEXT NOT NULL,
    producto_id  INTEGER NOT NULL REFERENCES productos(id),
    cantidad     INTEGER NOT NULL CHECK (cantidad > 0),
    motivo       TEXT NOT NULL,
    costo        REAL NOT NULL CHECK (costo >= 0),
    nota         TEXT NOT NULL DEFAULT '',
    anulada      INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS movimientos (
    id           INTEGER PRIMARY KEY,
    fecha_hora   TEXT NOT NULL,
    producto_id  INTEGER NOT NULL REFERENCES productos(id),
    tipo         TEXT NOT NULL CHECK (tipo IN ('inicial', 'venta', 'compra', 'merma', 'entrada', 'salida', 'conteo')),
    cantidad     INTEGER NOT NULL CHECK (cantidad <> 0),
    ref_tipo     TEXT,
    ref_id       INTEGER,
    nota         TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS fiado (
    id          INTEGER PRIMARY KEY,
    fecha_hora  TEXT NOT NULL,
    cliente_id  INTEGER NOT NULL REFERENCES clientes(id),
    tipo        TEXT NOT NULL CHECK (tipo IN ('Fiado', 'Abono')),
    monto       REAL NOT NULL CHECK (monto > 0),
    venta_id    INTEGER REFERENCES ventas(id),
    producto    TEXT NOT NULL DEFAULT '',
    cantidad    INTEGER NOT NULL DEFAULT 0,
    precio      REAL NOT NULL DEFAULT 0,
    especial    INTEGER NOT NULL DEFAULT 0,
    nota        TEXT NOT NULL DEFAULT '',
    origen      TEXT NOT NULL DEFAULT 'registro' CHECK (origen IN ('registro', 'importado')),
    anulado     INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS historial_diario (
    fecha        TEXT    NOT NULL,
    producto_id  INTEGER NOT NULL REFERENCES productos(id),
    vendidas     INTEGER NOT NULL CHECK (vendidas >= 0),
    stock        INTEGER NOT NULL CHECK (stock >= 0),
    se_acabo     INTEGER NOT NULL DEFAULT 0,
    precio       REAL    NOT NULL CHECK (precio >= 0),
    costo        REAL    NOT NULL CHECK (costo >= 0),
    PRIMARY KEY (fecha, producto_id)
);
CREATE TABLE IF NOT EXISTS bitacora (
    id          INTEGER PRIMARY KEY,
    fecha_hora  TEXT NOT NULL,
    accion      TEXT NOT NULL,
    detalle     TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_mov_prod   ON movimientos(producto_id, fecha_hora);
CREATE INDEX IF NOT EXISTS ix_mov_ref    ON movimientos(ref_tipo, ref_id);
CREATE INDEX IF NOT EXISTS ix_ventas_f   ON ventas(fecha_hora);
CREATE INDEX IF NOT EXISTS ix_vdet_venta ON venta_detalle(venta_id);
CREATE INDEX IF NOT EXISTS ix_cdet       ON compra_detalle(compra_id);
CREATE INDEX IF NOT EXISTS ix_fiado_cli  ON fiado(cliente_id, fecha_hora);
"""


# ------------------------------------------------------------------ rutas y modo


def ruta_modo(modo: str) -> Path:
    if modo not in MODOS:
        raise ValueError(f"Modo desconocido: {modo}")
    return DIR_DATOS / f"{modo}.db"


def ruta_legado() -> Path:
    """Base del proyecto anterior (tres tablas planas que se llenaban desde Excel)."""
    return DIR_DATOS / "historial.db"


def _ruta_ajustes() -> Path:
    return DIR_DATOS / "ajustes.json"


def leer_modo() -> str:
    try:
        modo = json.loads(_ruta_ajustes().read_text(encoding="utf-8")).get("modo", "demo")
    except (OSError, ValueError):
        modo = "demo"
    return modo if modo in MODOS else "demo"


def guardar_modo(modo: str) -> None:
    if modo not in MODOS:
        raise ValueError(modo)
    DIR_DATOS.mkdir(parents=True, exist_ok=True)
    _ruta_ajustes().write_text(json.dumps({"modo": modo}), encoding="utf-8")


def ahora() -> str:
    return datetime.now().strftime(FMT)


def huella(ruta: Path) -> tuple:
    """Cambia cada vez que la base cambia: sirve de llave para el caché de la app."""
    p = Path(ruta)
    if not p.exists():
        return (str(p), 0, 0)
    st = p.stat()
    return (str(p), st.st_mtime_ns, st.st_size)


# ------------------------------------------------------------------ conexión


def _abrir(ruta: Path) -> sqlite3.Connection:
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(ruta, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def _migrar(con: sqlite3.Connection) -> None:
    version = con.execute("PRAGMA user_version").fetchone()[0]
    if version < 1:
        con.executescript(ESQUEMA)
        con.execute(f"PRAGMA user_version = {VERSION_ESQUEMA}")
        con.commit()


@contextmanager
def transaccion(ruta: Path):
    """Todo o nada: si algo falla a la mitad, la base queda como estaba."""
    con = _abrir(ruta)
    try:
        _migrar(con)
        con.execute("BEGIN IMMEDIATE")
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def leer(ruta: Path, sql: str, params: tuple | dict = ()) -> pd.DataFrame:
    con = _abrir(ruta)
    try:
        _migrar(con)
        return pd.read_sql_query(sql, con, params=params)
    finally:
        con.close()


def asegurar(ruta: Path) -> None:
    con = _abrir(ruta)
    try:
        _migrar(con)
    finally:
        con.close()


def esta_vacia(ruta: Path) -> bool:
    if not Path(ruta).exists():
        return True
    return leer(ruta, "SELECT COUNT(*) AS n FROM productos")["n"].iloc[0] == 0


def bitacora(con: sqlite3.Connection, accion: str, detalle: str = "") -> None:
    con.execute("INSERT INTO bitacora (fecha_hora, accion, detalle) VALUES (?, ?, ?)", (ahora(), accion, detalle))


# ------------------------------------------------------------------ lecturas para la interfaz


def productos_df(ruta: Path, solo_activos: bool = False) -> pd.DataFrame:
    sql = "SELECT * FROM productos" + (" WHERE activo = 1" if solo_activos else "") + " ORDER BY area, nombre"
    return leer(ruta, sql)


def clientes_df(ruta: Path, solo_activos: bool = False) -> pd.DataFrame:
    sql = f"""
        SELECT c.*,
               COALESCE(SUM(CASE WHEN f.tipo = 'Fiado' THEN f.monto END), 0) AS cargos,
               COALESCE(SUM(CASE WHEN f.tipo = 'Abono' THEN f.monto END), 0) AS abonos,
               MAX(CASE WHEN f.tipo = 'Abono' THEN f.fecha_hora END) AS ultimo_abono,
               MAX(f.fecha_hora) AS ultimo_movimiento
        FROM clientes c LEFT JOIN fiado f ON f.cliente_id = c.id AND f.anulado = 0
        {"WHERE c.activo = 1" if solo_activos else ""}
        GROUP BY c.id ORDER BY c.nombre
    """
    df = leer(ruta, sql)
    df["limite"] = pd.to_numeric(df["limite"], errors="coerce")
    df["saldo"] = (df["cargos"] - df["abonos"]).round(2)
    return df


def proveedores_df(ruta: Path) -> pd.DataFrame:
    return leer(ruta, """
        SELECT p.*, COUNT(c.id) AS compras, COALESCE(SUM(c.total), 0) AS total_comprado, MAX(c.fecha_hora) AS ultima_compra
        FROM proveedores p LEFT JOIN compras c ON c.proveedor_id = p.id AND c.anulada = 0
        GROUP BY p.id ORDER BY p.nombre
    """)


def ventas_df(ruta: Path, desde: str, hasta: str) -> pd.DataFrame:
    """Tickets entre dos fechas (YYYY-MM-DD, inclusive) con el detalle resumido en texto."""
    return leer(ruta, """
        SELECT v.id, v.fecha_hora, v.metodo, COALESCE(c.nombre, '') AS cliente, v.total, v.anulada, v.nota,
               GROUP_CONCAT(d.cantidad || ' × ' || p.nombre, ', ') AS productos,
               SUM(d.cantidad) AS unidades
        FROM ventas v
        JOIN venta_detalle d ON d.venta_id = v.id
        JOIN productos p ON p.id = d.producto_id
        LEFT JOIN clientes c ON c.id = v.cliente_id
        WHERE date(v.fecha_hora) BETWEEN ? AND ?
        GROUP BY v.id ORDER BY v.fecha_hora DESC, v.id DESC
    """, (desde, hasta))


def compras_df(ruta: Path, desde: str, hasta: str) -> pd.DataFrame:
    return leer(ruta, """
        SELECT c.id, c.fecha_hora, COALESCE(pr.nombre, 'Sin proveedor') AS proveedor, c.total, c.origen, c.anulada, c.nota,
               GROUP_CONCAT(d.cantidad || ' × ' || p.nombre, ', ') AS productos, SUM(d.cantidad) AS unidades
        FROM compras c
        JOIN compra_detalle d ON d.compra_id = c.id
        JOIN productos p ON p.id = d.producto_id
        LEFT JOIN proveedores pr ON pr.id = c.proveedor_id
        WHERE date(c.fecha_hora) BETWEEN ? AND ?
        GROUP BY c.id ORDER BY c.fecha_hora DESC, c.id DESC
    """, (desde, hasta))


def mermas_df(ruta: Path) -> pd.DataFrame:
    df = leer(ruta, """
        SELECT m.id, m.fecha_hora, p.nombre AS producto, p.area, m.cantidad, m.motivo, m.costo, m.nota, m.anulada
        FROM mermas m JOIN productos p ON p.id = m.producto_id
        ORDER BY m.fecha_hora DESC, m.id DESC
    """)
    df["valor"] = (df["cantidad"] * df["costo"]).round(2)
    return df


def kardex_df(ruta: Path, producto_id: int | None = None) -> pd.DataFrame:
    """Movimientos de inventario con el saldo que quedó después de cada uno (orden cronológico)."""
    filtro = "WHERE m.producto_id = ?" if producto_id is not None else ""
    params = (int(producto_id),) if producto_id is not None else ()
    df = leer(ruta, f"""
        SELECT m.id, m.fecha_hora, p.nombre AS producto, m.producto_id, m.tipo, m.cantidad, m.nota, m.ref_tipo, m.ref_id
        FROM movimientos m JOIN productos p ON p.id = m.producto_id {filtro}
        ORDER BY m.tipo <> 'inicial', m.fecha_hora, m.id
    """, params)
    df["saldo"] = df.groupby("producto_id")["cantidad"].cumsum()
    return df.iloc[::-1].reset_index(drop=True)


def estado_cuenta(ruta: Path, cliente_id: int) -> pd.DataFrame:
    df = leer(ruta, """
        SELECT id, fecha_hora, tipo, monto, producto, nota, venta_id, origen, anulado
        FROM fiado WHERE cliente_id = ? ORDER BY fecha_hora, id
    """, (int(cliente_id),))
    signo = np.where(df["tipo"] == "Fiado", 1, -1) * (1 - df["anulado"])
    df["saldo"] = (df["monto"] * signo).cumsum().round(2)
    return df.iloc[::-1].reset_index(drop=True)


def bitacora_df(ruta: Path) -> pd.DataFrame:
    return leer(ruta, "SELECT fecha_hora, accion, detalle FROM bitacora ORDER BY id DESC")


def conteos(ruta: Path) -> dict:
    tablas = ["productos", "clientes", "proveedores", "ventas", "compras", "mermas", "movimientos", "fiado", "historial_diario"]
    con = _abrir(ruta)
    try:
        _migrar(con)
        return {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tablas}
    finally:
        con.close()


# ------------------------------------------------------------------ pack para los modelos


def _panel_transacciones(ruta: Path, prods: pd.DataFrame) -> pd.DataFrame:
    """Un renglón por producto y por cada día con actividad registrada en la app.

    vendidas = suma del detalle de ventas no anuladas; stock = saldo del kardex al cierre del día;
    se_acabo = 1 si el día cerró sin existencias. Los días sin ninguna actividad no se inventan.
    """
    mov = leer(ruta, "SELECT date(fecha_hora) AS fecha, producto_id, tipo, cantidad FROM movimientos")
    activos = mov.loc[mov["tipo"] != "inicial"]
    if activos.empty:
        return pd.DataFrame()
    dias = pd.to_datetime(sorted(activos["fecha"].unique()))
    mov["fecha"] = pd.to_datetime(mov["fecha"])
    # La existencia inicial es el saldo de apertura: va antes de cualquier otro movimiento del producto.
    primero = mov.groupby("producto_id")["fecha"].transform("min")
    mov.loc[mov["tipo"] == "inicial", "fecha"] = primero[mov["tipo"] == "inicial"]
    neto = mov.groupby(["producto_id", "fecha"])["cantidad"].sum()

    ven = leer(ruta, """
        SELECT date(v.fecha_hora) AS fecha, d.producto_id, SUM(d.cantidad) AS vendidas,
               SUM(d.cantidad * d.precio) / SUM(d.cantidad) AS precio, SUM(d.cantidad * d.costo) / SUM(d.cantidad) AS costo
        FROM ventas v JOIN venta_detalle d ON d.venta_id = v.id
        WHERE v.anulada = 0 GROUP BY 1, 2
    """)
    ven["fecha"] = pd.to_datetime(ven["fecha"])
    ven = ven.set_index(["producto_id", "fecha"])

    filas = []
    for p in prods.itertuples():
        creado = pd.Timestamp(str(p.creado)[:10])
        primer_mov = neto.loc[p.Index].index.min() if p.Index in neto.index.get_level_values(0) else pd.NaT
        inicio = min(creado, primer_mov) if pd.notna(primer_mov) else creado
        mis_dias = dias[dias >= inicio]
        if not p.activo:
            usados = neto.loc[p.Index].index if p.Index in neto.index.get_level_values(0) else []
            mis_dias = mis_dias[mis_dias.isin(usados)]
        if len(mis_dias) == 0:
            continue
        serie = neto.loc[p.Index] if p.Index in neto.index.get_level_values(0) else pd.Series(dtype=float)
        todas = serie.index.union(mis_dias).sort_values()
        stock = serie.reindex(todas).fillna(0).cumsum().reindex(mis_dias)
        df = pd.DataFrame({"fecha": mis_dias, "stock": stock.to_numpy()})
        df["producto"], df["area"] = p.nombre, p.area
        v = ven.loc[p.Index] if p.Index in ven.index.get_level_values(0) else pd.DataFrame(columns=["vendidas", "precio", "costo"])
        df = df.merge(v, left_on="fecha", right_index=True, how="left")
        df["vendidas"] = df["vendidas"].fillna(0)
        df["precio"] = df["precio"].ffill().fillna(p.precio)
        df["costo"] = df["costo"].ffill().fillna(p.costo)
        filas.append(df)
    if not filas:
        return pd.DataFrame()
    out = pd.concat(filas, ignore_index=True)
    out["stock"] = out["stock"].clip(lower=0)
    out["se_acabo"] = (out["stock"] <= 0).astype(int)
    return out


def pack(ruta: Path, hasta: str | None = None) -> dict:
    """Arma el pack diario que consumen los análisis (mismo formato que el proyecto basado en Excel).

    Si un día existe tanto en el historial importado como en las transacciones, mandan las transacciones.
    ``hasta`` (YYYY-MM-DD, exclusivo) deja fuera el día en curso, que todavía está incompleto.
    """
    prods = leer(ruta, "SELECT id, nombre, area, precio, costo, creado, activo FROM productos").set_index("id")
    imp = leer(ruta, """
        SELECT h.fecha, p.area, p.nombre AS producto, h.vendidas, h.stock, h.se_acabo, h.precio, h.costo
        FROM historial_diario h JOIN productos p ON p.id = h.producto_id
    """)
    tra = _panel_transacciones(ruta, prods)
    partes = []
    if len(imp):
        imp["fecha"] = pd.to_datetime(imp["fecha"])
        if len(tra):
            imp = imp.loc[~imp["fecha"].isin(tra["fecha"].unique())]
        partes.append(imp)
    if len(tra):
        partes.append(tra[COLS_PRODUCTOS])
    if partes:
        panel = normalizar_productos(pd.concat(partes, ignore_index=True))
        if hasta is not None:
            panel = panel.loc[panel["fecha"] < pd.Timestamp(hasta)].reset_index(drop=True)
    else:
        panel = pd.DataFrame(columns=COLS_PRODUCTOS + ["ingreso", "margen"])
        panel["fecha"] = pd.to_datetime(panel["fecha"])

    comp = leer(ruta, """
        SELECT date(c.fecha_hora) AS fecha, p.area, p.nombre AS producto, SUM(d.cantidad) AS cantidad,
               SUM(d.cantidad * d.costo) / SUM(d.cantidad) AS costo
        FROM compras c JOIN compra_detalle d ON d.compra_id = c.id JOIN productos p ON p.id = d.producto_id
        WHERE c.anulada = 0 GROUP BY 1, 2, 3
    """)
    if hasta is not None and len(comp):
        comp = comp.loc[comp["fecha"] < hasta]
    fia = leer(ruta, """
        SELECT date(f.fecha_hora) AS fecha, c.nombre AS cliente, c.telefono, c.barrio, f.tipo, f.producto,
               f.cantidad, f.precio, f.especial, f.monto
        FROM fiado f JOIN clientes c ON c.id = f.cliente_id WHERE f.anulado = 0
    """)
    if hasta is not None and len(fia):
        fia = fia.loc[fia["fecha"] < hasta]
    return {
        "productos": panel,
        "compras": normalizar_compras(comp),
        "fiado": normalizar_fiado(fia),
        "pedidos": armar_pedidos(panel) if len(panel) else pd.DataFrame(),
    }


# ------------------------------------------------------------------ importación controlada


def _id_producto(con, nombre: str, area: str, precio: float, costo: float, creado: str) -> int:
    fila = con.execute("SELECT id FROM productos WHERE nombre = ?", (nombre,)).fetchone()
    if fila:
        return fila["id"]
    cur = con.execute(
        "INSERT INTO productos (nombre, area, precio, costo, stock, creado) VALUES (?, ?, ?, ?, 0, ?)",
        (nombre, area or "Otros", float(precio), float(costo), creado),
    )
    return cur.lastrowid


def _id_cliente(con, nombre: str, telefono: str, barrio: str, creado: str) -> int:
    fila = con.execute("SELECT id, telefono, barrio FROM clientes WHERE nombre = ?", (nombre,)).fetchone()
    if fila:
        if (not fila["telefono"] and telefono) or (not fila["barrio"] and barrio):
            con.execute("UPDATE clientes SET telefono = COALESCE(NULLIF(telefono, ''), ?), barrio = COALESCE(NULLIF(barrio, ''), ?) WHERE id = ?",
                        (telefono, barrio, fila["id"]))
        return fila["id"]
    return con.execute("INSERT INTO clientes (nombre, telefono, barrio, creado) VALUES (?, ?, ?, ?)",
                       (nombre, telefono or "", barrio or "", creado)).lastrowid


def resumen_pack(p: dict) -> dict:
    prod = p["productos"]
    return {
        "dias": int(prod["fecha"].nunique()) if len(prod) else 0,
        "desde": prod["fecha"].min() if len(prod) else None,
        "hasta": prod["fecha"].max() if len(prod) else None,
        "productos": int(prod["producto"].nunique()) if len(prod) else 0,
        "filas": len(prod),
        "compras": len(p.get("compras", [])),
        "fiado": len(p.get("fiado", [])),
        "clientes": int(p["fiado"]["cliente"].nunique()) if len(p.get("fiado", [])) else 0,
    }


def importar_pack(ruta: Path, p: dict, etiqueta: str = "Excel") -> dict:
    """Pasa un pack diario (Excel o base anterior) a la base, sin duplicar y en una sola transacción.

    - Productos nuevos se crean; los existentes conservan su ficha.
    - Historial diario: un renglón por (fecha, producto); si se vuelve a importar el mismo día, gana lo último.
    - Compras: se reemplazan solo las compras IMPORTADAS de los días que trae el archivo; las registradas
      en la app nunca se tocan.
    - Fiado: un movimiento idéntico (fecha, cliente, tipo, producto, monto) no se repite.
    - Existencias: solo se fijan para productos que todavía no tienen movimientos en la app.
    """
    prod = p["productos"]
    if prod.empty:
        raise ValueError("El archivo no trae ventas diarias de productos.")
    creado = pd.Timestamp(prod["fecha"].min()).strftime(FMT)
    res = {"productos_nuevos": 0, "dias": 0, "compras": 0, "fiado": 0, "fiado_repetido": 0, "stock_fijado": 0}
    with transaccion(ruta) as con:
        antes = con.execute("SELECT COUNT(*) FROM productos").fetchone()[0]
        ultimo = prod.sort_values("fecha").groupby("producto").tail(1).set_index("producto")
        ids = {n: _id_producto(con, n, r.area, r.precio, r.costo, creado) for n, r in ultimo.iterrows()}
        res["productos_nuevos"] = con.execute("SELECT COUNT(*) FROM productos").fetchone()[0] - antes

        filas = [(pd.Timestamp(r.fecha).strftime("%Y-%m-%d"), ids[r.producto], int(r.vendidas), int(r.stock), int(r.se_acabo),
                  float(r.precio), float(r.costo)) for r in prod.itertuples()]
        con.executemany("INSERT OR REPLACE INTO historial_diario VALUES (?, ?, ?, ?, ?, ?, ?)", filas)
        res["dias"] = int(prod["fecha"].nunique())

        for nombre, r in ultimo.iterrows():
            pid = ids[nombre]
            if con.execute("SELECT COUNT(*) FROM movimientos WHERE producto_id = ?", (pid,)).fetchone()[0] == 0 and int(r.stock) > 0:
                f = pd.Timestamp(r.fecha).strftime("%Y-%m-%d") + " 23:59:59"
                con.execute("INSERT INTO movimientos (fecha_hora, producto_id, tipo, cantidad, nota) VALUES (?, ?, 'inicial', ?, ?)",
                            (f, pid, int(r.stock), f"Existencia al cierre del último día importado ({etiqueta})"))
                con.execute("UPDATE productos SET stock = ?, precio = ?, costo = ? WHERE id = ?", (int(r.stock), float(r.precio), float(r.costo), pid))
                res["stock_fijado"] += 1

        comp = p.get("compras")
        if comp is not None and len(comp):
            dias_c = sorted(pd.to_datetime(comp["fecha"]).dt.strftime("%Y-%m-%d").unique())
            for d in dias_c:
                con.execute("DELETE FROM compras WHERE origen = 'importado' AND date(fecha_hora) = ?", (d,))
            for fecha, g in comp.groupby(pd.to_datetime(comp["fecha"]).dt.strftime("%Y-%m-%d")):
                cid = con.execute("INSERT INTO compras (fecha_hora, total, nota, origen) VALUES (?, ?, ?, 'importado')",
                                  (fecha + " 07:00:00", float((g["cantidad"] * g["costo"]).sum()), f"Importado de {etiqueta}")).lastrowid
                for r in g.itertuples():
                    pid = ids.get(r.producto) or _id_producto(con, r.producto, r.area, r.costo, r.costo, creado)
                    con.execute("INSERT INTO compra_detalle (compra_id, producto_id, cantidad, costo) VALUES (?, ?, ?, ?)",
                                (cid, pid, int(r.cantidad), float(r.costo)))
                res["compras"] += 1

        fia = p.get("fiado")
        if fia is not None and len(fia):
            ultimos = fia.sort_values("fecha").groupby("cliente").tail(1).set_index("cliente")
            cids = {c: _id_cliente(con, c, str(r.telefono), str(r.barrio), creado) for c, r in ultimos.iterrows()}
            for r in fia.itertuples():
                f = pd.Timestamp(r.fecha).strftime("%Y-%m-%d")
                existe = con.execute(
                    "SELECT 1 FROM fiado WHERE date(fecha_hora) = ? AND cliente_id = ? AND tipo = ? AND producto = ? AND round(monto, 2) = round(?, 2) AND anulado = 0",
                    (f, cids[r.cliente], r.tipo, str(r.producto), float(r.monto)),
                ).fetchone()
                if existe or float(r.monto) <= 0:
                    res["fiado_repetido"] += 1
                    continue
                con.execute(
                    "INSERT INTO fiado (fecha_hora, cliente_id, tipo, monto, producto, cantidad, precio, especial, origen) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'importado')",
                    (f + (" 12:00:00" if r.tipo == "Fiado" else " 17:00:00"), cids[r.cliente], r.tipo, float(r.monto), str(r.producto),
                     int(r.cantidad), float(r.precio), int(r.especial)),
                )
                res["fiado"] += 1
        bitacora(con, f"Importación desde {etiqueta}", json.dumps(res, ensure_ascii=False))
    return res


def leer_legado() -> dict | None:
    """Lee la base del proyecto anterior (datos/historial.db) sin modificarla."""
    p = ruta_legado()
    if not p.exists():
        return None
    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    try:
        tablas = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "productos" not in tablas:
            return None
        prod = pd.read_sql("SELECT * FROM productos", con)
        comp = pd.read_sql("SELECT * FROM compras", con) if "compras" in tablas else None
        fia = pd.read_sql("SELECT * FROM fiado", con) if "fiado" in tablas else None
    finally:
        con.close()
    if prod.empty:
        return None
    return {"productos": normalizar_productos(prod), "compras": normalizar_compras(comp), "fiado": normalizar_fiado(fia)}


def crear_demo(ruta: Path | None = None) -> dict:
    """(Re)construye la base de demostración con los 6 meses simulados. Solo toca demo.db."""
    from .libro import plantilla_ejemplo

    ruta = Path(ruta or ruta_modo("demo"))
    if ruta.exists():
        ruta.unlink()
    asegurar(ruta)
    sim = plantilla_ejemplo()
    res = importar_pack(ruta, sim, etiqueta="simulación de 6 meses")
    with transaccion(ruta) as con:
        con.execute("INSERT INTO proveedores (nombre, telefono, creado) VALUES ('Distribuidora general', '', ?)", (ahora(),))
        bitacora(con, "Historial de referencia creado", "Generado con plantilla_ejemplo(semilla=11, 182 días)")
    return res


def respaldar(ruta: Path, motivo: str = "respaldo") -> Path | None:
    """Copia la base a datos/respaldos/ antes de una operación delicada."""
    ruta = Path(ruta)
    if not ruta.exists():
        return None
    destino = ruta.parent / "respaldos" / f"{ruta.stem}_{motivo}_{datetime.now():%Y%m%d_%H%M%S}.db"
    destino.parent.mkdir(parents=True, exist_ok=True)
    origen = sqlite3.connect(ruta)
    copia = sqlite3.connect(destino)
    try:
        origen.backup(copia)
    finally:
        copia.close()
        origen.close()
    return destino


def bytes_base(ruta: Path) -> bytes:
    """Copia consistente de la base (aunque esté abierta) para descargarla."""
    tmp = DIR_DATOS / f".descarga_{os.getpid()}.db"
    origen, copia = sqlite3.connect(ruta), sqlite3.connect(tmp)
    try:
        origen.backup(copia)
    finally:
        copia.close()
        origen.close()
    try:
        return tmp.read_bytes()
    finally:
        tmp.unlink(missing_ok=True)


def borrar_base(ruta: Path) -> Path | None:
    """Borra la base después de guardar un respaldo. Devuelve la ruta del respaldo."""
    copia = respaldar(ruta, "antes_de_borrar")
    Path(ruta).unlink(missing_ok=True)
    return copia


