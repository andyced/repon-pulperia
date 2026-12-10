"""Ventas: registrar una venta en pocos pasos y consultar el historial."""

from datetime import date, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src import almacen as A
from src import operaciones as O
from ui import comp as K
from ui import estado as E
from ui import tema as T

K.encabezado("Ventas", "Registre ventas al contado o al fiado. El inventario se descuenta solo.")
ruta = E.ruta()
tab_nueva, tab_hist = st.tabs(["Nueva venta", "Historial de ventas"])

with tab_nueva:
    cat = E.productos()
    izq, der = st.columns([1.7, 1], gap="large")
    with izq:
        K.seccion("Productos", "Busque el producto, ponga la cantidad y presione Agregar (o Enter).")
        items = K.carrito("venta", cat)
    with der:
        with st.container(border=True):
            total = sum(i["cantidad"] * i["precio"] for i in items)
            unidades = sum(i["cantidad"] for i in items)
            st.markdown(f"<div class='rotulo'>Total a cobrar</div><div class='total-grande'>{T.lps(total, 2)}</div>"
                        f"<p class='nota'>{unidades} unidades · {len(items)} productos</p>", unsafe_allow_html=True)
            metodo = st.segmented_control("Forma de pago", A.METODOS_PAGO, default="Efectivo", key="venta_metodo")
            cliente_id = None
            if metodo == "Fiado":
                cli = E.clientes()
                cli = cli.loc[cli["activo"] == 1].set_index("id")
                if cli.empty:
                    st.info("No hay clientes registrados. Agréguelos en Clientes y fiado.")
                else:
                    cliente_id = st.selectbox(
                        "Cliente", cli.index.tolist(), index=None, placeholder="Elija el cliente…",
                        format_func=lambda i: f"{cli.loc[i, 'nombre']}  ·  debe {T.lps(cli.loc[i, 'saldo'])}", key="venta_cliente")
                    if cliente_id is not None:
                        c = cli.loc[cliente_id]
                        nuevo = c["saldo"] + total
                        if pd.notna(c["limite"]) and nuevo > c["limite"]:
                            st.warning(f"Con esta venta {c['nombre']} quedaría debiendo {T.lps(nuevo)}, "
                                       f"más que su límite de {T.lps(c['limite'])}.", icon=":material/warning:")
                        else:
                            st.caption(f"Quedará debiendo {T.lps(nuevo)}.")
            pagado = None
            if metodo == "Efectivo" and total > 0:
                pagado = st.number_input("Con cuánto paga (opcional)", min_value=0.0, value=None, step=10.0, format="%.2f",
                                         placeholder="Para calcular el vuelto", key="venta_pagado")
                if pagado:
                    if pagado < total:
                        st.warning(f"Faltan {T.lps(total - pagado, 2)}.")
                    else:
                        st.markdown(f"**Vuelto: {T.lps(pagado - total, 2)}**")
            fh = K.fecha_hora("venta_fecha")
            nota = st.text_input("Nota (opcional)", key="venta_nota", max_chars=120)
            listo = bool(items) and metodo is not None and (metodo != "Fiado" or cliente_id is not None)
            if st.button("Registrar venta", type="primary", width="stretch", disabled=not listo, icon=":material/check:"):
                def _registrar():
                    vid = O.registrar_venta(ruta, [(i["id"], i["cantidad"]) for i in items], metodo, cliente_id, fh, nota)
                    K.vaciar_carrito("venta")
                    return vid
                K.ejecutar(_registrar, exito=f"Venta registrada por {T.lps(total, 2)} ({metodo.lower()}). Número de venta: {{res}}.")
            if items and st.button("Vaciar lista", width="stretch", icon=":material/delete:"):
                K.vaciar_carrito("venta")
                st.rerun()
            if not items:
                st.caption("Agregue productos para registrar la venta.")
            elif metodo == "Fiado" and cliente_id is None:
                st.caption("Elija el cliente para vender al fiado.")

with tab_hist:
    pk = E.pack_completo()
    prod = pk["productos"]
    ultimo = prod["fecha"].max().date() if len(prod) else date.today()
    fin_def = ultimo if E.es_demo() else date.today()
    c1, c2 = st.columns([1.2, 2])
    rango = c1.date_input("Periodo", value=(fin_def - timedelta(days=6), fin_def), format="DD/MM/YYYY", key="ventas_rango")
    if not isinstance(rango, (tuple, list)) or len(rango) != 2:
        st.info("Elija la fecha de inicio y la de fin.")
        st.stop()
    desde, hasta = rango
    tickets = A.ventas_df(ruta, desde.isoformat(), hasta.isoformat())
    validos = tickets.loc[tickets["anulada"] == 0]

    dia = prod.loc[(prod["fecha"].dt.date >= desde) & (prod["fecha"].dt.date <= hasta)].groupby("fecha", as_index=False).agg(
        ingreso=("ingreso", "sum"), margen=("margen", "sum"), unidades=("vendidas", "sum"))
    a, b, c, d = st.columns(4)
    a.metric("Venta del periodo", T.lps(dia["ingreso"].sum()), border=True, height="stretch")
    b.metric("Ganancia bruta", T.lps(dia["margen"].sum()), help="Venta menos costo de lo vendido.", border=True, height="stretch")
    c.metric("Unidades vendidas", f"{int(dia['unidades'].sum()):,}", border=True, height="stretch")
    d.metric("Ventas registradas", f"{len(validos):,}", help="Tickets registrados en la app (no incluye días importados).", border=True, height="stretch")

    if len(dia):
        fig = go.Figure(go.Bar(x=dia["fecha"], y=dia["ingreso"], marker=dict(color=T.VERDE, cornerradius=4),
                               hovertemplate="%{x|%d/%m/%Y}<br>L. %{y:,.0f}<extra></extra>"))
        fig = T.dinero_y(T.layout(fig, "Venta por día", height=280))
        fig.update_xaxes(tickformat="%d %b")
        T.mostrar(fig)
    if E.es_demo() and len(dia) and validos.empty:
        st.caption("Los días del historial se guardan como totales diarios por producto; aquí aparecen las ventas que se registran en la app.")

    K.seccion("Ventas registradas", "Cada venta con su detalle. Las anuladas aparecen tachadas en Estado.")
    if tickets.empty:
        K.vacio("No hay ventas registradas en este periodo", "Use la pestaña Nueva venta.")
    else:
        vista = tickets.assign(estado=tickets["anulada"].map({0: "Vigente", 1: "Anulada"}),
                               fecha_hora=pd.to_datetime(tickets["fecha_hora"]))
        st.dataframe(
            vista[["id", "fecha_hora", "productos", "metodo", "cliente", "total", "estado"]],
            hide_index=True, width="stretch", height=min(420, 38 + 35 * len(vista)),
            column_config={
                "id": st.column_config.NumberColumn("N.º", format="%d", width="small"),
                "fecha_hora": st.column_config.DatetimeColumn("Fecha y hora", format="DD/MM/YYYY hh:mm a"),
                "productos": st.column_config.TextColumn("Productos", width="large"),
                "metodo": "Pago", "cliente": "Cliente",
                "total": st.column_config.NumberColumn("Total", format="L. %.2f"),
                "estado": "Estado",
            },
        )
        st.download_button("Descargar estas ventas (CSV)", vista.to_csv(index=False).encode("utf-8-sig"),
                           file_name=f"ventas_{desde}_{hasta}.csv", icon=":material/download:")
        with st.expander("Anular una venta (por error al registrar)"):
            vig = validos.set_index("id")
            if vig.empty:
                st.caption("No hay ventas vigentes en este periodo.")
            else:
                vid = st.selectbox("Venta", vig.index.tolist(), index=None, placeholder="Elija la venta…",
                                   format_func=lambda i: f"N.º {i} · {vig.loc[i, 'fecha_hora'][:16]} · {T.lps(vig.loc[i, 'total'], 2)} · {vig.loc[i, 'productos'][:60]}")
                st.caption("Al anular, los productos regresan al inventario y, si fue al fiado, se quita el cargo del cliente.")
                confirmar = st.checkbox("Confirmo que quiero anular esta venta", key="anular_ok")
                if st.button("Anular venta", disabled=vid is None or not confirmar, icon=":material/block:"):
                    K.ejecutar(O.anular_venta, ruta, vid, exito=f"Venta N.º {vid} anulada. El inventario se restableció.")
