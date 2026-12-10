"""Predicciones y pedido: cuánto se espera vender y cuánto conviene comprar.

Pestaña principal: resumen del pedido, detalle de un producto (demanda estimada, stock actual, stock de
seguridad y cantidad a comprar, con su explicación) y la tabla de todos los productos.
Los detalles técnicos (método elegido, WAPE, validación) quedan en «Cómo se calculó».
"""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src import inventario as I
from src import negocio as N
from src import operaciones as O
from src import pronostico as P
from ui import comp as K
from ui import estado as E
from ui import tema as T

K.encabezado("Predicciones y pedido", "Cuánto se espera vender y cuánto conviene comprar.")
prod = E.pack_modelos()["productos"]
if K.sin_historial(prod, 7, "pronosticar"):
    st.stop()

dias = len(P.dias_con_ventas(prod))  # días cerrados con ventas registradas: los que usan los modelos
tab_ped, tab_tec = st.tabs(["Pedido sugerido", "Cómo se calculó"])


def uds(n) -> str:
    n = int(n)
    return f"{n} unidad" if n == 1 else f"{n} unidades"


with tab_ped:
    with st.expander("Ajustes del pedido", icon=":material/tune:"):
        c1, c2, c3 = st.columns(3)
        nivel = c1.slider("Nivel de servicio", 0.80, 0.99, 0.90, 0.01, format="%.2f", key="pred_nivel",
                          help="Probabilidad de NO quedarse sin producto antes de la próxima compra. Más alto = más stock de seguridad.")
        L = c2.slider("Días que tarda el proveedor", 1, 3, 1, key="pred_L")
        R = c3.slider("Cada cuántos días compra", 1, 7, 2, key="pred_R")
    ped, modelo, pron, _bt = E.pedido_sugerido(prod, nivel, L, R)
    cubre = L + R
    st.caption(f"El pedido cubre {cubre} días: el proveedor tarda {L} {'día' if L == 1 else 'días'} y usted compra cada "
               f"{R} {'día' if R == 1 else 'días'}. Puede cambiarlo en «Ajustes del pedido».")

    comprar = ped.loc[ped["traer"] > 0]
    urgentes = comprar.loc[comprar["urgente"] == 1]
    if comprar.empty:
        K.aviso("bien", "Pedido", "No hace falta comprar por ahora",
                f"La existencia de todos los productos alcanza para la venta esperada en los próximos {cubre} días más su stock de seguridad.")
    else:
        K.aviso("atencion" if len(urgentes) else "info", "Pedido",
                f"Conviene comprar {len(comprar)} {'producto' if len(comprar) == 1 else 'productos'} por unos {T.lps(comprar['total'].sum())}",
                (f"{len(urgentes)} {'es urgente' if len(urgentes) == 1 else 'son urgentes'}: su existencia ya no alcanza "
                 "hasta que llegue el proveedor." if len(urgentes) else "Ninguno es urgente todavía."))

    K.seccion("Detalle por producto", "Ordenados de mayor a menor necesidad. Escriba para buscar.")
    elegido = st.selectbox("Producto", ped["producto"].tolist(), key="pred_producto", label_visibility="collapsed")
    f = ped.set_index("producto").loc[elegido]
    a, b, c, d = st.columns(4)
    a.metric("Demanda estimada", uds(f["demanda_uds"]), help=f"Unidades que se espera vender en los próximos {cubre} días.",
             border=True, height="stretch")
    b.metric("Stock actual", uds(f["stock"]), help="Existencia registrada en este momento.", border=True, height="stretch")
    c.metric("Stock de seguridad", uds(f["stock_seguridad"]),
             help="Unidades de más por si se vende más de lo esperado. Crece cuando el pronóstico de este producto suele fallar "
                  "y cuando sube el nivel de servicio.", border=True, height="stretch")
    d.metric("Comprar", uds(f["traer"]), help="Demanda estimada + stock de seguridad − stock actual. Nunca es negativo.",
             border=True, height="stretch")
    detalle = f"Costo aproximado: {T.lps(f['total'])}." if f["traer"] > 0 else ""
    if f["urgente"] == 1 and f["traer"] > 0:
        detalle += " Es urgente: la existencia no alcanza hasta que llegue el proveedor."
    K.aviso("atencion" if f["urgente"] == 1 and f["traer"] > 0 else ("info" if f["traer"] > 0 else "bien"),
            "Por qué", f["motivo"], detalle.strip())

    with st.expander(f"Ver ventas recientes y pronóstico de {elegido}", icon=":material/show_chart:"):
        dem = P.corregir_censura(prod)
        h = dem.loc[(dem["producto"] == elegido) & (dem["fecha"] > dem["fecha"].max() - pd.Timedelta(days=56))]
        fp = pron.loc[pron["producto"] == elegido]
        fig = go.Figure()
        fig.add_scatter(x=h["fecha"], y=h["vendidas"], mode="lines+markers", name="Vendidas", line=dict(color=T.VERDE, width=2),
                        marker=dict(size=6), hovertemplate="%{x|%d/%m}<br>%{y} vendidas<extra></extra>")
        cen = h.loc[h["censurado"] == 1]
        fig.add_scatter(x=cen["fecha"], y=cen["demanda"], mode="markers", name="Demanda estimada (se acabó)",
                        marker=dict(size=11, color="rgba(0,0,0,0)", line=dict(color=T.CRITICO, width=2)),
                        hovertemplate="%{x|%d/%m}<br>Demanda estimada: %{y:.0f}<extra></extra>")
        fig.add_scatter(x=fp["fecha"], y=fp["pred"], mode="lines+markers", name="Pronóstico",
                        line=dict(color=T.AZUL, width=2.5, dash="dot"), marker=dict(size=8),
                        hovertemplate="%{x|%d/%m}<br>Se esperan %{y:.1f}<extra></extra>")
        fig = T.layout(fig, f"{elegido}: últimas 8 semanas y próximos días", height=360, leyenda=True)
        fig.update_xaxes(tickformat="%d %b")
        fig.update_yaxes(rangemode="tozero", title_text="unidades", title_font=dict(color=T.TEXTO_2, size=12))
        T.mostrar(fig)
        st.caption("Los círculos rojos son días en que el producto se acabó: se vendió menos de lo que la gente quería, "
                   "así que la demanda real se estima con días comparables.")

    K.seccion("Todos los productos", "Para leer la explicación completa de un producto, elíjalo en «Detalle por producto».")
    vista = ped.assign(urgente=ped["urgente"].astype(bool))
    st.dataframe(
        vista[["urgente", "producto", "demanda_uds", "stock", "stock_seguridad", "traer", "total", "motivo_corto"]],
        hide_index=True, width="stretch", height=430,
        column_config={
            "urgente": st.column_config.CheckboxColumn("Urgente", width="small",
                                                        help="La existencia ya no alcanza hasta que llegue el proveedor."),
            "producto": "Producto",
            "demanda_uds": st.column_config.NumberColumn("Demanda estimada", format="%d", help=f"Próximos {cubre} días."),
            "stock": st.column_config.NumberColumn("Stock actual", format="%d"),
            "stock_seguridad": st.column_config.NumberColumn("Stock de seguridad", format="%d"),
            "traer": st.column_config.NumberColumn("Comprar", format="%d"),
            "total": st.column_config.NumberColumn("Costo", format="L. %.0f"),
            "motivo_corto": st.column_config.TextColumn("Cuenta", width="medium",
                                                        help="Demanda estimada + stock de seguridad − stock actual = comprar. "
                                                             "«Alcanza» = no hace falta comprar. La explicación completa está en «Detalle por producto»."),
        },
    )

    x1, x2, x3 = st.columns(3)
    lista = comprar.sort_values(["area", "producto"])
    if x1.button("Pasar este pedido a Compras", type="primary", width="stretch", disabled=lista.empty, icon=":material/shopping_cart:"):
        cat = E.productos().set_index("nombre")
        st.session_state["carrito_compra"] = [
            {"id": int(cat.loc[r.producto, "id"]), "nombre": r.producto, "cantidad": int(r.traer), "precio": float(cat.loc[r.producto, "precio"]),
             "costo": float(cat.loc[r.producto, "costo"]), "stock": int(cat.loc[r.producto, "stock"])}
            for r in lista.itertuples() if r.producto in cat.index
        ]
        st.switch_page("ui/paginas/compras.py")
    x2.download_button("Descargar pedido en Excel", E.excel_pedido(ped), file_name=f"Pedido_{N.ARCHIVO}.xlsx", width="stretch",
                       icon=":material/download:")
    with x3.popover("Usar como stock mínimo", width="stretch", icon=":material/tune:"):
        st.markdown("Guarda el **punto de reorden** de cada producto como su stock mínimo en Inventario, "
                    "para que las alertas usen lo que calcula el modelo.")
        if st.button("Aplicar a todos los productos", type="primary"):
            cat = E.productos().set_index("nombre")
            minimos = {int(cat.loc[r.producto, "id"]): int(r.punto_reorden) for r in ped.itertuples() if r.producto in cat.index}
            K.ejecutar(O.fijar_minimos, E.ruta(), minimos, exito="Stock mínimo actualizado en {res} productos.")
    with st.expander("Lista para mandar al proveedor (texto)"):
        texto = f"Pedido {N.NOMBRE}\n" + "\n".join(f"- {r.producto}: {r.traer}" for r in lista.itertuples())
        st.code(texto, language=None)

with tab_tec:
    modelo, motivo, _s, bt = E.eleccion(prod)
    K.aviso("info", "Método", f"El pronóstico usa «{modelo}»", motivo)
    st.caption(f"Entrenado con {dias} días cerrados con ventas, del {prod['fecha'].min():%d/%m/%Y} al {prod['fecha'].max():%d/%m/%Y}. "
               "El día en curso no se usa porque todavía está incompleto, y los días sin información no se cuentan como venta cero.")
    for m in P.MODELOS:
        st.markdown(f"- **{m}:** {P.DESCRIPCION[m]}")

    K.seccion("Comparación de los tres métodos")
    if bt.empty:
        K.vacio(f"La comparación se activa con {E.MIN_DIAS_MODELOS} días cerrados con ventas",
                f"Ahora hay {dias}. Mientras tanto se usa «{modelo}», que no necesita entrenamiento.", dias / E.MIN_DIAS_MODELOS)
    else:
        met = P.metricas(bt)
        c1, c2 = st.columns([1.15, 1], gap="large")
        with c1:
            tabla = met.reset_index().rename(columns={"modelo": "Método"})
            tabla["Método"] = [f"{m} ✓" if m == modelo else m for m in tabla["Método"]]
            st.dataframe(
                tabla[["Método", "WAPE", "MAE", "RMSE", "Sesgo"]], hide_index=True, width="stretch",
                column_config={
                    "WAPE": st.column_config.NumberColumn("WAPE", format="percent", help="Error total / venta total. Menos es mejor."),
                    "MAE": st.column_config.NumberColumn("MAE (uds.)", format="%.2f", help="Error absoluto medio por producto y día"),
                    "RMSE": st.column_config.NumberColumn("RMSE", format="%.2f", help="Castiga más los errores grandes"),
                    "Sesgo": st.column_config.NumberColumn("Sesgo", format="percent", help="+ = pronostica de más"),
                },
            )
            st.caption(f"✓ = método elegido. {int(met['n'].iloc[0]):,} días-producto evaluados por método.")
        with c2:
            w = met.reset_index().sort_values("WAPE", ascending=False)
            fig = go.Figure(go.Bar(x=w["WAPE"], y=w["modelo"], orientation="h",
                                   marker=dict(color=[T.MODELO_COLOR.get(m, T.GRIS) for m in w["modelo"]], cornerradius=4),
                                   text=[f"{100 * v:.1f}%" for v in w["WAPE"]], textposition="outside", cliponaxis=False,
                                   textfont=dict(color=T.TEXTO_2), hovertemplate="%{y}<br>WAPE %{x:.1%}<extra></extra>"))
            fig = T.layout(fig, "Error (WAPE) por método · menos es mejor", height=260)
            fig.update_layout(margin=dict(l=8, r=56, t=48, b=8))
            fig.update_xaxes(showticklabels=False)
            fig.update_yaxes(showgrid=False)
            T.mostrar(fig)
        st.markdown(
            f"<p class='nota'><b>Cómo se validó.</b> Se «regresó en el tiempo» {bt['origen'].nunique()} veces: en cada corte los métodos "
            "se entrenan solo con los días anteriores y pronostican los 7 días siguientes, sin ver información futura (validación "
            "con origen móvil). Los tres métodos se evalúan sobre exactamente los mismos días y productos, y el error se mide solo en "
            "días sin agotado, porque el día que un producto se acaba lo vendido es menor que lo que la gente quería comprar.<br>"
            f"<b>Cómo se elige.</b> Gana el de menor WAPE. Si un método más sencillo queda a {100 * P.TOLERANCIA:.0f} punto de WAPE "
            "o menos del mejor, se prefiere el sencillo: el modelo complejo solo se usa si de verdad se equivoca menos.</p>",
            unsafe_allow_html=True,
        )
        por_h = P.metricas(bt, por=["modelo", "horizonte"]).reset_index()
        fig = go.Figure()
        for m in P.MODELOS:
            s = por_h.loc[por_h["modelo"] == m]
            if len(s):
                fig.add_scatter(x=s["horizonte"], y=s["WAPE"], mode="lines+markers", name=m,
                                line=dict(color=T.MODELO_COLOR.get(m, T.GRIS), width=2), marker=dict(size=8),
                                hovertemplate=m + "<br>Día %{x}: %{y:.1%}<extra></extra>")
        fig = T.layout(fig, "¿Empeora el error al pronosticar más lejos?", height=300, leyenda=True)
        fig.update_xaxes(title_text="días hacia adelante", dtick=1, title_font=dict(color=T.TEXTO_2, size=12))
        fig.update_yaxes(tickformat=".0%", rangemode="tozero")
        T.mostrar(fig)
        if modelo == "Gradient Boosting":
            imp = E.c_importancia(prod).sort_values("importancia")
            T.mostrar(T.barras_h(imp, "variable", "importancia", "¿Qué usa Gradient Boosting para decidir?", color=T.AZUL,
                                 formato="num", height=360))
            st.caption("Importancia por permutación: cuánto empeora el error (MAE) si se revuelve cada variable.")

    K.seccion("Cómo se calcula la cantidad a comprar")
    st.markdown(
        f"<p class='nota'>Stock de seguridad = z · σ · √(L+R), con z = {I.z_de(nivel):.2f} (nivel de servicio {nivel:.0%}), "
        f"L = {L} días de entrega, R = {R} días entre compras y σ = error típico del pronóstico de cada producto "
        "(medido en la validación; sin validación, la variabilidad diaria de su venta).<br>"
        "Comprar = demanda estimada de L+R días + stock de seguridad − stock actual, y nunca menos de 0.<br>"
        "Un producto es urgente cuando su existencia ya llegó al punto de reorden (venta esperada mientras llega el proveedor "
        "más su parte de seguridad).</p>",
        unsafe_allow_html=True,
    )
    with st.expander("Unidades esperadas por día (todos los productos)"):
        tabla = pron.pivot_table(index="producto", columns="fecha", values="pred")
        tabla.columns = [f"{T.DIAS[c.day_of_week]} {c:%d/%m}" for c in tabla.columns]
        tabla["Total"] = tabla.sum(axis=1)
        st.dataframe(tabla.round(1), width="stretch", height=420)
