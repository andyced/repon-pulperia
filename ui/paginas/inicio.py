"""Inicio: cómo va el negocio y qué hay que hacer hoy."""

from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src import mermas as M
from src.libro import resumen_hoy
from ui import comp as K
from ui import estado as E
from ui import tema as T

pk = E.pack_completo()
prod, fiado = pk["productos"], pk["fiado"]

if prod.empty:
    K.encabezado("Inicio", "Resumen del negocio")
    K.vacio("Bienvenida a Repon", "Empiece registrando sus productos en Inventario y sus ventas en Ventas. "
            "También puede cargar un historial de referencia desde Datos y respaldos.")
    c1, c2, c3 = st.columns(3)
    c1.page_link("ui/paginas/inventario.py", label="Agregar productos", icon=":material/inventory_2:")
    c2.page_link("ui/paginas/ventas.py", label="Registrar una venta", icon=":material/point_of_sale:")
    c3.page_link("ui/paginas/datos.py", label="Datos y respaldos", icon=":material/database:")
    st.stop()

r = resumen_hoy(prod, fiado)
fecha = pd.Timestamp(r["fecha"])
en_curso = fecha.date() == date.today()
K.encabezado("Inicio", f"Resumen al {T.fecha_larga(fecha)}{' (día en curso)' if en_curso else ''} · "
             f"{prod['fecha'].nunique()} días de historial · {prod['producto'].nunique()} productos")

# ------------------------------------------------------------------ cálculos
diario = prod.groupby("fecha", as_index=False)["ingreso"].sum()
mismo_dia = diario.loc[(diario["fecha"] < fecha) & (diario["fecha"].dt.day_of_week == fecha.day_of_week)].tail(4)["ingreso"]
delta_venta = (r["venta"] / mismo_dia.mean() - 1) if len(mismo_dia) and mismo_dia.mean() > 0 else None

pm = E.pack_modelos()["productos"]
ped = modelo = None
venta_manana = None
if pm["fecha"].nunique() >= 7:
    ped, modelo, pron, _bt = E.pedido_sugerido(pm)
    primer = pron.loc[pron["fecha"] == pron["fecha"].min()]
    precio = pm.sort_values("fecha").groupby("producto")["precio"].last()
    venta_manana = float((primer.set_index("producto")["pred"] * precio).sum())

conc = M.conciliar(prod, pk["compras"])
faltante_30 = 0.0
if len(conc):
    reciente = conc.loc[conc["fecha"] > conc["fecha"].max() - pd.Timedelta(days=30)]
    faltante_30 = float(reciente["merma_lps"].clip(lower=0).sum())

con_saldo = E.clientes()
con_saldo = con_saldo.loc[con_saldo["saldo"] > 0.005]

a, b, c, d, e = st.columns(5)
a.metric("Venta del día" if not en_curso else "Venta de hoy", T.lps(r["venta"]),
         None if delta_venta is None else f"{100 * delta_venta:+.0f}%", delta_description="vs. mismo día",
         help="Comparada con el promedio de los últimos 4 días iguales de la semana." + (" El día está en curso." if en_curso else ""), border=True, height="stretch")
b.metric("Venta de mañana", T.lps(venta_manana) if venta_manana is not None else "—",
         help=f"Estimación del modelo {modelo}." if modelo else "Se necesitan al menos 7 días cerrados.", border=True, height="stretch")
c.metric("Por reponer", f"{int(ped['urgente'].sum())} productos" if ped is not None else "—",
         help="Productos cuya existencia ya llegó al punto de reorden.", border=True, height="stretch")
d.metric("Fiado pendiente", T.lps(con_saldo["saldo"].sum()), f"{len(con_saldo)} clientes", delta_color="off", delta_arrow="off", border=True, height="stretch")
e.metric("Faltantes 30 días", T.lps(faltante_30),
         help="Producto que faltó en el inventario (a costo): mermas registradas y diferencias de conteo.", border=True, height="stretch")

# ------------------------------------------------------------------ qué hacer hoy
izq, der = st.columns([1.25, 1], gap="large")
with izq:
    K.seccion("Qué hacer hoy", "Recomendaciones calculadas con los modelos, ordenadas por importancia.")
    n_avisos = 0
    if ped is not None:
        cat = E.productos().set_index("nombre")
        agotados = ped.loc[ped["stock"] <= 0, "producto"].tolist()
        if agotados:
            K.aviso("critico", "Agotado", f"Sin existencia: {', '.join(agotados[:4])}{'…' if len(agotados) > 4 else ''}",
                    "Se está perdiendo venta. Inclúyalos en la próxima compra.")
            n_avisos += 1
        bajo_ss = ped.loc[(ped["stock"] > 0) & (ped["stock"] < ped["stock_seguridad"])].head(3)
        for f in bajo_ss.itertuples():
            K.aviso("atencion", "Inventario", f"El inventario de {f.producto} está por debajo del stock de seguridad",
                    f"Quedan {f.stock}; el modelo recomienda tener al menos {f.stock_seguridad} para no quedarse sin producto.")
            n_avisos += 1
        traer = ped.loc[(ped["traer"] > 0) & (ped["urgente"] == 1)].sort_values("total", ascending=False)
        if len(traer):
            top = traer.head(3)
            frases = [f"{t.traer} de {t.producto}" for t in top.itertuples()]
            resto = len(traer) - len(top)
            K.aviso("info", "Comprar", "Se recomienda comprar " + ", ".join(frases) + (f" y {resto} productos más" if resto > 0 else ""),
                    f"Costo estimado del pedido urgente: {T.lps(traer['total'].sum())} · pronóstico con {modelo}.")
            n_avisos += 1
        bajo_min = cat.loc[(cat["activo"] == 1) & (cat["stock_minimo"] > 0) & (cat["stock"] < cat["stock_minimo"])]
        bajo_min = bajo_min.loc[~bajo_min.index.isin(bajo_ss["producto"]) & ~bajo_min.index.isin(agotados)]
        if len(bajo_min):
            K.aviso("atencion", "Mínimo", f"{len(bajo_min)} productos están bajo el mínimo que usted configuró",
                    ", ".join(bajo_min.index[:5]) + ("…" if len(bajo_min) > 5 else ""))
            n_avisos += 1
    if len(fiado):
        tab, info_cobro = E.c_cobro(fiado)
        cobrar = tab.loc[tab["accion"] == "Cobrar ya / solo contado"].head(3)
        if len(cobrar):
            nombres = list(cobrar["cliente"])
            texto = nombres[0] if len(nombres) == 1 else ", ".join(nombres[:-1]) + " y " + nombres[-1]
            K.aviso("critico" if len(cobrar) >= 3 else "atencion", "Cobro",
                    f"{'Estos ' + str(len(nombres)) + ' clientes requieren' if len(nombres) > 1 else 'Este cliente requiere'} seguimiento de cobro: {texto}",
                    f"Deben {T.lps(cobrar['saldo'].sum())} y " + ("tienen baja probabilidad de pagar en 30 días."
                    if info_cobro["fuente"] == "modelo" else "están en el grupo de clientes que requiere más seguimiento."))
            n_avisos += 1
    if pm["fecha"].nunique() >= 21:  # solo días cerrados: el día en curso está incompleto
        at = M.dias_atipicos(pm)
        ult = at.iloc[-1]
        recientes = at.loc[(at["atipico"] == 1) & (at["fecha"] > at["fecha"].max() - pd.Timedelta(days=14))]
        if ult["atipico"] == 1:
            K.aviso("atencion", "Anomalía", "Se detectó una posible anomalía en las ventas del día",
                    f"Se vendió {T.lps(ult['venta'])} cuando lo esperado era {T.lps(ult['esperado'])} ({100 * ult['desvio']:+.0f}%).")
            n_avisos += 1
        elif len(recientes):
            f = recientes.iloc[-1]
            K.aviso("info", "Anomalía", f"Venta fuera de lo normal el {pd.Timestamp(f['fecha']):%d/%m}",
                    f"{T.lps(f['venta'])} contra {T.lps(f['esperado'])} esperado ({100 * f['desvio']:+.0f}%). Revise si hubo lluvia, apagón o un error al anotar.")
            n_avisos += 1
    alertas = M.alertas_mermas(conc)
    if len(alertas):
        al = alertas.iloc[0]
        if pd.Timestamp(al["semana"]) > prod["fecha"].max() - pd.Timedelta(days=21):
            K.aviso("atencion", "Merma", f"Faltante fuera de lo normal en {al['producto']}",
                    f"Semana del {pd.Timestamp(al['semana']):%d/%m}: faltaron {al['merma']:.0f} unidades (lo normal es {al['normal']:.0f}).")
            n_avisos += 1
    if n_avisos == 0:
        K.aviso("bien", "Todo bien", "No hay pendientes urgentes", "El inventario alcanza, la cartera está sana y no hay ventas raras.")
    with st.container(horizontal=True, gap="medium"):
        st.page_link("ui/paginas/predicciones.py", label="Ver pedido sugerido", icon=":material/shopping_cart:")
        st.page_link("ui/paginas/clientes.py", label="Ir a cobros", icon=":material/payments:")
        st.page_link("ui/paginas/anomalias.py", label="Ver anomalías", icon=":material/troubleshoot:")

ventana = prod.loc[prod["fecha"] > prod["fecha"].max() - pd.Timedelta(days=90)].copy()
ventana["area_l"] = ventana["area"].map(T.area)

with der:
    K.seccion("Venta por día de la semana", "Promedio por día de todo el historial. Naranja = fin de semana.")
    dow = diario.assign(dia=diario["fecha"].dt.day_of_week).groupby("dia", as_index=False)["ingreso"].mean()
    fig = go.Figure(go.Bar(x=[T.DIAS[i] for i in dow["dia"]], y=dow["ingreso"],
                           marker=dict(color=[T.NARANJA if i >= 5 else T.VERDE for i in dow["dia"]], cornerradius=4),
                           hovertemplate="%{x}<br>L. %{y:,.0f}<extra></extra>"))
    T.mostrar(T.dinero_y(T.layout(fig, height=280)))
    K.seccion("¿De qué área sale la venta?", "Últimos 90 días.")
    ar = ventana.groupby("area_l", as_index=False)["ingreso"].sum().sort_values("ingreso")
    T.mostrar(T.barras_h(ar, "area_l", "ingreso", height=300))

# ------------------------------------------------------------------ gráficas
K.seccion("Ventas diarias", "Últimos 90 días: cada punto es un día; la línea es el promedio de 7 días.")
T.mostrar(T.linea_ventas(diario, dias=90))

c1, c2 = st.columns(2, gap="large")
with c1:
    K.seccion("Productos que más ganancia dejan", "Ganancia (precio − costo) de los últimos 90 días.")
    top = ventana.groupby("producto", as_index=False)["margen"].sum().sort_values("margen").tail(8)
    T.mostrar(T.barras_h(top, "producto", "margen", height=310))
with c2:
    K.seccion("¿Cuáles se agotan más seguido?", "Porcentaje de días que terminaron sin existencia, últimos 90 días.")
    ag = ventana.groupby("producto", as_index=False)["se_acabo"].mean().sort_values("se_acabo").tail(8)
    T.mostrar(T.barras_h(ag, "producto", "se_acabo", color=T.CRITICO, formato="pct", height=310))
