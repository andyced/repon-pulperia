from __future__ import annotations

from io import BytesIO
from pathlib import Path

import numpy as np
import pandas as pd

HOJAS_REQUERIDAS = ("Productos",)
HOJAS = ("Productos", "Compras", "Fiado", "Pedidos")

COLS_PRODUCTOS = ["fecha", "area", "producto", "vendidas", "stock", "se_acabo", "precio", "costo"]
COLS_COMPRAS = ["fecha", "area", "producto", "cantidad", "costo", "total"]
COLS_FIADO = ["fecha", "cliente", "telefono", "barrio", "tipo", "producto", "cantidad", "precio", "especial", "monto"]
COLS_PEDIDOS = ["area", "producto", "demanda", "stock", "traer", "costo", "total"]

# nombre, área, precio, costo, demanda base diaria (unidades)
ITEMS = [
    ("Arroz 5 lb", "Cocina", 72, 58, 6),
    ("Frijoles rojos 2 lb", "Cocina", 48, 36, 7),
    ("Azucar 2 lb", "Cocina", 32, 24, 5),
    ("Aceite 750 ml", "Cocina", 42, 34, 4),
    ("Refresco 3 L", "Bebidas", 38, 28, 8),
    ("Agua 600 ml", "Bebidas", 12, 7, 14),
    ("Cafe molido 250 g", "Bebidas", 65, 48, 3),
    ("Snacks (bolsa)", "Chucheria", 18, 11, 12),
    ("Galletas", "Chucheria", 15, 9, 10),
    ("Jabon de bola", "Aseo", 15, 9, 3),
    ("Detergente", "Aseo", 35, 24, 3),
    ("Leche 1 L", "Lacteos", 28, 22, 7),
    ("Huevos (carton 30)", "Lacteos", 110, 88, 2),
    ("Pan (bolsa)", "Panaderia", 22, 14, 10),
    ("Tortillas", "Panaderia", 18, 12, 9),
    ("Consome Maggi", "Condimentos", 8, 4, 6),
    ("Salsa de tomate", "Condimentos", 22, 14, 3),
    ("Sal 1 lb", "Condimentos", 12, 7, 2),
    ("Velas", "Otros", 12, 6, 1),
    ("Pilas AA", "Otros", 28, 18, 1),
]

# Feriados de Honduras dentro del rango de ejemplo (se pueden ampliar).
FERIADOS = {
    "2026-09-15": "Día de la Independencia",
    "2026-10-07": "Semana Morazánica",
    "2026-10-08": "Semana Morazánica",
    "2026-10-09": "Semana Morazánica",
    "2026-12-25": "Navidad",
    "2027-01-01": "Año Nuevo",
}

ALIAS = {
    "date": "fecha",
    "dia": "fecha",
    "item": "producto",
    "sku": "producto",
    "unidades": "vendidas",
    "unidades_vendidas": "vendidas",
    "venta": "vendidas",
    "stock_final": "stock",
    "inventario": "stock",
    "stock_ahora": "stock",
    "quiebre": "se_acabo",
    "agotado": "se_acabo",
    "seccion": "area",
    "categoría": "area",
    "categoria": "area",
    "nombre": "cliente",
    "cliente_nombre": "cliente",
    "price": "precio",
    "cost": "costo",
    "subtotal": "monto",
    "reponer": "traer",
    "pedir": "traer",
    "pred_demanda": "demanda",
    "comprado": "cantidad",
    "unidades_compradas": "cantidad",
}


# ---------------------------------------------------------------- utilidades


def es_quincena(fechas) -> pd.Series:
    """1 si el día cae en la ventana de pago (15–17, último día del mes, 1–2)."""
    f = pd.to_datetime(pd.Series(fechas))
    dia = f.dt.day
    return ((dia.between(15, 17)) | f.dt.is_month_end | (dia <= 2)).astype(int).reset_index(drop=True)


def es_feriado(fechas) -> pd.Series:
    f = pd.to_datetime(pd.Series(fechas)).dt.strftime("%Y-%m-%d")
    return f.isin(FERIADOS.keys()).astype(int).reset_index(drop=True)


def _renombrar(df: pd.DataFrame) -> pd.DataFrame:
    cols = {c: ALIAS.get(str(c).strip().lower(), str(c).strip().lower()) for c in df.columns}
    out = df.rename(columns=cols)
    return out.loc[:, ~out.columns.duplicated()].copy()


def _si_no(s: pd.Series) -> pd.Series:
    if s.dtype == bool:
        return s.astype(int)
    txt = s.astype(str).str.strip().str.lower()
    mapa = {"1": 1, "true": 1, "si": 1, "sí": 1, "yes": 1, "agotado": 1, "0": 0, "false": 0, "no": 0, "nan": 0, "": 0}
    return txt.map(lambda x: mapa.get(x, 0)).fillna(0).astype(int)


def _num(s, entero=False, minimo=0):
    out = pd.to_numeric(s, errors="coerce").fillna(0).clip(lower=minimo)
    return out.round(0).astype(int) if entero else out


def pack_vacio() -> dict:
    return {
        "productos": pd.DataFrame(columns=COLS_PRODUCTOS + ["ingreso", "margen"]),
        "compras": pd.DataFrame(columns=COLS_COMPRAS),
        "fiado": pd.DataFrame(columns=COLS_FIADO),
        "pedidos": pd.DataFrame(columns=COLS_PEDIDOS),
    }


def _enriquecer(out: pd.DataFrame) -> pd.DataFrame:
    out["ingreso"] = out["vendidas"] * out["precio"]
    out["margen"] = out["vendidas"] * (out["precio"] - out["costo"])
    return out


# ------------------------------------------------------------- normalización


def normalizar_productos(df: pd.DataFrame) -> pd.DataFrame:
    out = _renombrar(df)
    faltan = [c for c in ["fecha", "producto", "vendidas", "stock", "precio", "costo"] if c not in out.columns]
    if faltan:
        raise ValueError("En Productos faltan: " + ", ".join(faltan))
    out["fecha"] = pd.to_datetime(out["fecha"], errors="coerce").dt.normalize()
    if out["fecha"].isna().any():
        raise ValueError("Hay fechas vacías o mal escritas en Productos.")
    out["producto"] = out["producto"].astype(str).str.strip()
    if "area" not in out.columns:
        out["area"] = "Otros"
    out["area"] = out["area"].astype(str).str.strip()
    out.loc[out["area"].isin(["", "nan", "None"]), "area"] = "Otros"
    out["vendidas"] = _num(out["vendidas"], entero=True)
    out["stock"] = _num(out["stock"], entero=True)
    out["precio"] = _num(out["precio"])
    out["costo"] = _num(out["costo"])
    if "se_acabo" not in out.columns:
        out["se_acabo"] = (out["stock"] <= 0).astype(int)
    else:
        out["se_acabo"] = _si_no(out["se_acabo"])
        out.loc[out["stock"] <= 0, "se_acabo"] = 1
    # Si el mismo producto aparece dos veces el mismo día, se suma la venta y se toma el último stock.
    out = (
        out.groupby(["fecha", "producto"], as_index=False)
        .agg(
            area=("area", "last"),
            vendidas=("vendidas", "sum"),
            stock=("stock", "last"),
            se_acabo=("se_acabo", "max"),
            precio=("precio", "last"),
            costo=("costo", "last"),
        )
    )
    out = _enriquecer(out)
    return out[COLS_PRODUCTOS + ["ingreso", "margen"]].sort_values(["fecha", "area", "producto"]).reset_index(drop=True)


def normalizar_compras(df: pd.DataFrame | None) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(columns=COLS_COMPRAS)
    out = _renombrar(df)
    if "producto" not in out.columns or "fecha" not in out.columns:
        raise ValueError("En Compras hacen falta fecha y producto.")
    out["fecha"] = pd.to_datetime(out["fecha"], errors="coerce").dt.normalize()
    out = out.loc[out["fecha"].notna()].copy()
    out["producto"] = out["producto"].astype(str).str.strip()
    out["area"] = out["area"].astype(str).str.strip() if "area" in out.columns else "Otros"
    out["cantidad"] = _num(out["cantidad"] if "cantidad" in out.columns else 0, entero=True)
    out["costo"] = _num(out["costo"] if "costo" in out.columns else 0)
    out["total"] = (out["cantidad"] * out["costo"]).round(2)
    out = out.loc[out["cantidad"] > 0]
    return out[COLS_COMPRAS].sort_values(["fecha", "producto"]).reset_index(drop=True)


def normalizar_fiado(df: pd.DataFrame | None) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(columns=COLS_FIADO)
    out = _renombrar(df)
    if "cliente" not in out.columns or "fecha" not in out.columns:
        raise ValueError("En Fiado hacen falta fecha y cliente.")
    out["fecha"] = pd.to_datetime(out["fecha"], errors="coerce").dt.normalize()
    out = out.loc[out["fecha"].notna()].copy()
    out["cliente"] = out["cliente"].astype(str).str.strip()
    for c, default in [("telefono", ""), ("barrio", ""), ("producto", ""), ("tipo", "Fiado")]:
        if c not in out.columns:
            out[c] = default
        out[c] = out[c].astype(str).str.strip().replace({"nan": default, "None": default})
    tipo = out["tipo"].str.title()
    tipo = tipo.replace({"Cargo": "Fiado", "Venta": "Fiado", "Pago": "Abono"})
    out["tipo"] = tipo.where(tipo.isin(["Fiado", "Abono"]), "Fiado")
    out["cantidad"] = _num(out["cantidad"] if "cantidad" in out.columns else 0, entero=True)
    out["precio"] = _num(out["precio"] if "precio" in out.columns else 0)
    out["especial"] = _si_no(out["especial"]) if "especial" in out.columns else 0
    if "monto" not in out.columns:
        out["monto"] = 0
    out["monto"] = _num(out["monto"])
    vacio = out["monto"] <= 0
    out.loc[vacio, "monto"] = (out.loc[vacio, "cantidad"] * out.loc[vacio, "precio"]).round(2)
    return out[COLS_FIADO].sort_values(["fecha", "cliente"]).reset_index(drop=True)


def normalizar_pedidos(df: pd.DataFrame | None) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(columns=COLS_PEDIDOS)
    out = _renombrar(df)
    if "producto" not in out.columns:
        raise ValueError("En Pedidos hace falta la columna producto.")
    out["producto"] = out["producto"].astype(str).str.strip()
    out["area"] = out["area"].astype(str).str.strip() if "area" in out.columns else ""
    for c in ["demanda", "stock", "traer"]:
        out[c] = _num(out[c] if c in out.columns else 0, entero=True)
    out["costo"] = _num(out["costo"] if "costo" in out.columns else 0)
    out["total"] = (out["traer"] * out["costo"]).round(2)
    return out[COLS_PEDIDOS].sort_values(["traer", "producto"], ascending=[False, True]).reset_index(drop=True)


# ------------------------------------------------------------ cálculos base


def armar_pedidos(productos: pd.DataFrame) -> pd.DataFrame:
    """Regla del proyecto I (lo vendido ayer, +1 si se acabó, menos el stock). Solo arma la hoja «Pedidos» del Excel
    de ejemplo y de importación; no es un método de pronóstico de la app."""
    if productos.empty:
        return pd.DataFrame(columns=COLS_PEDIDOS)
    ultima = productos["fecha"].max()
    dia = productos.loc[productos["fecha"] == ultima].copy()
    demanda = dia["vendidas"].astype(int)
    se_acabo = dia["se_acabo"].astype(int)
    dia["demanda"] = demanda.where(se_acabo == 0, demanda + 1)
    dia["traer"] = (dia["demanda"] - dia["stock"]).clip(lower=0).astype(int)
    dia.loc[se_acabo == 1, "traer"] = dia.loc[se_acabo == 1, ["traer", "demanda"]].max(axis=1).astype(int)
    dia["total"] = (dia["traer"] * dia["costo"]).round(2)
    return dia[COLS_PEDIDOS].sort_values(["traer", "producto"], ascending=[False, True]).reset_index(drop=True)


def saldos_fiado(fiado: pd.DataFrame) -> pd.DataFrame:
    if fiado.empty:
        return pd.DataFrame(columns=["cliente", "barrio", "cargos", "abonos", "saldo"])
    cargos = fiado.loc[fiado["tipo"] == "Fiado"].groupby("cliente", as_index=False)["monto"].sum().rename(columns={"monto": "cargos"})
    abonos = fiado.loc[fiado["tipo"] == "Abono"].groupby("cliente", as_index=False)["monto"].sum().rename(columns={"monto": "abonos"})
    barrio = fiado.sort_values("fecha").groupby("cliente", as_index=False)["barrio"].last()
    out = barrio.merge(cargos, on="cliente", how="left").merge(abonos, on="cliente", how="left")
    out["cargos"] = out["cargos"].fillna(0)
    out["abonos"] = out["abonos"].fillna(0)
    out["saldo"] = (out["cargos"] - out["abonos"]).round(2)
    return out.sort_values("saldo", ascending=False).reset_index(drop=True)


def resumen_hoy(productos: pd.DataFrame, fiado: pd.DataFrame) -> dict:
    if productos.empty:
        return {"fecha": None, "venta": 0, "agotados": 0, "stock": 0, "productos": 0, "cartera": 0, "tabla": productos}
    ultima = productos["fecha"].max()
    hoy = productos.loc[productos["fecha"] == ultima]
    cartera = float(saldos_fiado(fiado)["saldo"].clip(lower=0).sum()) if len(fiado) else 0
    return {
        "fecha": ultima,
        "venta": float(hoy["ingreso"].sum()),
        "agotados": int(hoy["se_acabo"].sum()),
        "stock": int(hoy["stock"].sum()),
        "productos": int(hoy["producto"].nunique()),
        "cartera": cartera,
        "tabla": hoy,
    }


# --------------------------------------------------------- datos de ejemplo

DOW_MULT = np.array([0.9, 0.9, 0.95, 1.0, 1.1, 1.3, 1.2])  # lunes..domingo
BASICOS = {"Cocina", "Lacteos", "Aseo", "Bebidas"}

CLIENTES = [
    ("Cliente 01", "Sector 1", "puntual"),
    ("Cliente 02", "Sector 2", "lento"),
    ("Cliente 03", "Sector 3", "puntual"),
    ("Cliente 04", "Sector 4", "moroso"),
    ("Cliente 05", "Sector 1", "puntual"),
    ("Cliente 06", "Sector 2", "lento"),
    ("Cliente 07", "Sector 3", "puntual"),
    ("Cliente 08", "Sector 4", "moroso"),
    ("Cliente 09", "Sector 1", "puntual"),
    ("Cliente 10", "Sector 2", "lento"),
    ("Cliente 11", "Sector 3", "puntual"),
    ("Cliente 12", "Sector 4", "moroso"),
    ("Cliente 13", "Sector 1", "lento"),
    ("Cliente 14", "Sector 2", "puntual"),
    ("Cliente 15", "Sector 3", "lento"),
    ("Cliente 16", "Sector 4", "moroso"),
    ("Cliente 17", "Sector 1", "puntual"),
    ("Cliente 18", "Sector 2", "lento"),
    ("Cliente 19", "Sector 3", "puntual"),
    ("Cliente 20", "Sector 4", "moroso"),
    ("Cliente 21", "Sector 1", "lento"),
    ("Cliente 22", "Sector 2", "puntual"),
    ("Cliente 23", "Sector 3", "lento"),
    ("Cliente 24", "Sector 4", "moroso"),
]


def plantilla_ejemplo(dias: int = 182, fin: str = "2026-11-22", semilla: int = 11) -> dict:
    """Simula `dias` días de la pulpería. Devuelve el pack + `_verdad` (datos ocultos para validar modelos)."""
    rng = np.random.default_rng(semilla)
    fechas = pd.date_range(end=fin, periods=dias, freq="D")
    n = len(fechas)
    dow = fechas.day_of_week.to_numpy()
    quin = es_quincena(fechas).to_numpy()
    feri = es_feriado(fechas).to_numpy()
    tendencia = np.linspace(1.0, 1.15, n)

    apagones = np.zeros(n, dtype=int)
    apagones[rng.choice(np.arange(5, n - 5), size=8, replace=False)] = 1
    eventos = {}
    tormenta = n - 34
    fiesta = n - 100
    eventos[fechas[tormenta]] = "Tormenta (venta muy baja)"
    eventos[fechas[fiesta]] = "Fiesta del barrio (venta muy alta)"

    # Faltante sistemático: alguien se lleva aceite sin pagar durante dos semanas.
    faltante_ini = n - 45
    faltante_fin = faltante_ini + 14

    filas, compras, verdad = [], [], []
    for nombre, area, precio, costo, base in ITEMS:
        erratico = nombre in ("Velas", "Pilas AA")
        k = 1.5 if erratico else 8.0
        stock = int(base * 2)
        vend_ayer, agot_ayer = base, 0
        for t, fecha in enumerate(fechas):
            lam = base * DOW_MULT[dow[t]] * tendencia[t]
            if quin[t]:
                lam *= 1.25 if area in BASICOS else 1.1
            if feri[t]:
                lam *= 1.2 if area in ("Bebidas", "Chucheria") else 1.1
            if apagones[t]:
                lam *= {"Velas": 8, "Pilas AA": 5, "Agua 600 ml": 1.3}.get(nombre, 1.0)
            if t == tormenta:
                lam *= 0.35
            if t == fiesta:
                lam *= 1.8
            demanda = int(rng.poisson(rng.gamma(k, lam / k)))

            # Compra de la mañana (decidida con la regla de la tendera). Los domingos no pasa el proveedor.
            traer = 0
            if dow[t] != 6 and t > 0:
                objetivo = int(np.ceil(1.2 * vend_ayer + 2 + (2 if agot_ayer else 0)))
                if dow[t] == 5:  # el sábado compra también para el domingo
                    objetivo = int(np.ceil(objetivo * 1.8))
                traer = max(0, objetivo - stock)
            if traer:
                compras.append({"fecha": fecha, "area": area, "producto": nombre, "cantidad": traer, "costo": costo})
            disponible = stock + traer
            vendidas = min(demanda, disponible)
            queda = disponible - vendidas

            merma = 0
            if queda > 0:
                if area in ("Panaderia", "Lacteos") and nombre != "Huevos (carton 30)" and rng.random() < 0.15:
                    merma = int(rng.integers(1, 3))
                elif nombre == "Huevos (carton 30)" and rng.random() < 0.04:
                    merma = 1
                elif area == "Chucheria" and rng.random() < 0.04:
                    merma = 1
                if nombre == "Aceite 750 ml" and faltante_ini <= t < faltante_fin:
                    merma += 1
                merma = min(merma, queda)
            queda -= merma

            se_acabo = int(queda == 0 and demanda >= disponible)
            filas.append(
                {
                    "fecha": fecha,
                    "area": area,
                    "producto": nombre,
                    "vendidas": vendidas,
                    "stock": queda,
                    "se_acabo": int(queda == 0),
                    "precio": precio,
                    "costo": costo,
                }
            )
            verdad.append(
                {
                    "fecha": fecha,
                    "producto": nombre,
                    "demanda_real": demanda,
                    "vendidas": vendidas,
                    "censurado": se_acabo,
                    "merma_real": merma,
                    "apagon": int(apagones[t]),
                }
            )
            stock = queda
            vend_ayer, agot_ayer = vendidas, int(queda == 0)

    productos = normalizar_productos(pd.DataFrame(filas))
    compras_df = normalizar_compras(pd.DataFrame(compras))
    fiado, perfiles = _fiado_ejemplo(rng, fechas)
    pack = {
        "productos": productos,
        "compras": compras_df,
        "fiado": fiado,
        "pedidos": armar_pedidos(productos),
        "_verdad": {
            "demanda": pd.DataFrame(verdad),
            "perfiles": perfiles,
            "eventos": eventos,
            "apagones": [fechas[i] for i in np.flatnonzero(apagones)],
            "faltante": ("Aceite 750 ml", fechas[faltante_ini], fechas[faltante_fin - 1]),
        },
    }
    return pack


def _fiado_ejemplo(rng, fechas):
    n = len(fechas)
    quin = es_quincena(fechas).to_numpy()
    movs, perfiles = [], []
    for i, (cliente, barrio, perfil) in enumerate(CLIENTES):
        # Mantiene la secuencia aleatoria histórica sin generar números de teléfono.
        rng.choice([3, 8, 9])
        rng.integers(100, 999)
        rng.integers(1000, 9999)
        tel = ""
        inicio = int(rng.integers(0, n // 2)) if i % 5 else int(rng.integers(n - 40, n - 15))
        tasa = float(rng.uniform(0.12, 0.35))
        deja_de_comprar = int(rng.integers(n - 60, n - 20)) if perfil == "moroso" else n
        saldo = 0.0
        ultimo_abono = inicio
        perfiles.append({"cliente": cliente, "perfil": perfil})
        for t in range(inicio, n):
            fecha = fechas[t]
            if t < deja_de_comprar and rng.random() < tasa:
                prod, area, precio, _c, _b = ITEMS[int(rng.integers(0, len(ITEMS)))]
                cant = int(rng.integers(1, 4))
                especial = int(rng.random() < 0.08)
                monto = round(cant * precio * (0.9 if especial else 1), 2)
                saldo += monto
                movs.append(
                    {"fecha": fecha, "cliente": cliente, "telefono": tel, "barrio": barrio, "tipo": "Fiado",
                     "producto": prod, "cantidad": cant, "precio": precio, "especial": especial, "monto": monto}
                )
            abono = 0.0
            if saldo > 0:
                if perfil == "puntual" and quin[t] and rng.random() < 0.55:
                    abono = saldo * rng.uniform(0.85, 1.0)
                elif perfil == "lento" and t - ultimo_abono > rng.integers(18, 32):
                    abono = saldo * rng.uniform(0.3, 0.6)
                elif perfil == "moroso" and rng.random() < 0.015:
                    abono = min(saldo, float(rng.integers(2, 6) * 10))
            if abono >= 10:
                abono = float(round(abono / 5) * 5)
                saldo -= abono
                ultimo_abono = t
                movs.append(
                    {"fecha": fecha, "cliente": cliente, "telefono": tel, "barrio": barrio, "tipo": "Abono",
                     "producto": "", "cantidad": 0, "precio": 0, "especial": 0, "monto": abono}
                )
    return normalizar_fiado(pd.DataFrame(movs)), pd.DataFrame(perfiles)


# ------------------------------------------------------------ Excel E/S


def _hoja(wb, nombre, df, columnas):
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.utils.dataframe import dataframe_to_rows

    ws = wb.create_sheet(nombre)
    verde = PatternFill("solid", fgColor="1F6F4A")
    letra = Font(name="Calibri", color="FFFFFF", bold=True)
    borde = Border(
        left=Side(style="thin", color="E4DED3"),
        right=Side(style="thin", color="E4DED3"),
        top=Side(style="thin", color="E4DED3"),
        bottom=Side(style="thin", color="E4DED3"),
    )
    vista = df.reindex(columns=columnas).copy() if len(df) else pd.DataFrame(columns=columnas)
    if "fecha" in vista.columns:
        vista["fecha"] = pd.to_datetime(vista["fecha"], errors="coerce").dt.strftime("%Y-%m-%d")
    for r_i, fila in enumerate(dataframe_to_rows(vista, index=False, header=True), start=1):
        for c_i, valor in enumerate(fila, start=1):
            cel = ws.cell(r_i, c_i, "" if valor is None or (isinstance(valor, float) and pd.isna(valor)) else valor)
            cel.border = borde
            cel.font = letra if r_i == 1 else Font(name="Calibri", size=11)
            if r_i == 1:
                cel.fill = verde
                cel.alignment = Alignment(horizontal="center")
    anchos = {"fecha": 14, "area": 14, "producto": 28, "cliente": 18, "telefono": 14, "barrio": 18, "tipo": 10}
    for i, nombre_col in enumerate(columnas, start=1):
        ws.column_dimensions[get_column_letter(i)].width = anchos.get(nombre_col, 12)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    return ws


def escribir_libro(pack: dict, ruta: Path | None = None) -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    wb.remove(wb.active)
    _hoja(wb, "Productos", pack["productos"], COLS_PRODUCTOS)
    _hoja(wb, "Compras", pack.get("compras", pd.DataFrame(columns=COLS_COMPRAS)), COLS_COMPRAS)
    _hoja(wb, "Fiado", pack["fiado"], COLS_FIADO)
    _hoja(wb, "Pedidos", pack["pedidos"], COLS_PEDIDOS)
    buf = BytesIO()
    wb.save(buf)
    data = buf.getvalue()
    if ruta is not None:
        destino = Path(ruta)
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(data)
    return data


def leer_libro(origen) -> dict:
    """Lee el Excel. Solo la hoja Productos es obligatoria; Compras, Fiado y Pedidos son opcionales."""
    crudo = pd.ExcelFile(origen)
    nombres = {str(h).strip().lower(): h for h in crudo.sheet_names}
    if "productos" not in nombres:
        raise ValueError("El Excel tiene que traer al menos la hoja Productos.")

    def hoja(nombre):
        return pd.read_excel(crudo, nombres[nombre]) if nombre in nombres else None

    productos = normalizar_productos(hoja("productos"))
    compras = normalizar_compras(hoja("compras"))
    fiado = normalizar_fiado(hoja("fiado"))
    pedidos = normalizar_pedidos(hoja("pedidos"))
    if pedidos.empty or int(pedidos["traer"].sum()) == 0:
        pedidos = armar_pedidos(productos)
    return {"productos": productos, "compras": compras, "fiado": fiado, "pedidos": pedidos}
