"""Reportes: indicadores históricos, clasificación ABC/XYZ, pruebas de hipótesis y exportación."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src import hipotesis as H
from src import inventario as I
from src import negocio as N
from src import pronostico as P
from ui import comp as K
from ui import estado as E
from ui import tema as T

K.encabezado("Reportes", "La historia completa del negocio y los resultados de los modelos.")
pk = E.pack_completo()
prod = pk["productos"]
if K.sin_historial(prod, 1):
    st.stop()

tab_v, tab_abc, tab_h, tab_x = st.tabs(["Ventas", "Clasificación de productos", "Pruebas de hipótesis", "Exportar"])

with tab_v:
    mes = prod.assign(mes=prod["fecha"].dt.to_period("M").dt.start_time).groupby("mes", as_index=False).agg(
        ingreso=("ingreso", "sum"), margen=("margen", "sum"), dias=("fecha", "nunique"))
    a, b, c, d = st.columns(4)
    a.metric("Venta total", T.lps(prod["ingreso"].sum()), border=True, height="stretch")
    b.metric("Ganancia bruta", T.lps(prod["margen"].sum()), border=True, height="stretch")
    c.metric("Margen promedio", T.pct(prod["margen"].sum() / prod["ingreso"].sum()) if prod["ingreso"].sum() else "—", border=True, height="stretch")
    d.metric("Venta promedio por día", T.lps(prod.groupby("fecha")["ingreso"].sum().mean()), border=True, height="stretch")
    nombres_mes = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
    etiquetas = [f"{nombres_mes[m.month - 1]} {m:%y}" + ("*" if dd < m.days_in_month else "") for m, dd in zip(mes["mes"], mes["dias"])]
    fig = go.Figure()
    fig.add_bar(x=etiquetas, y=mes["ingreso"], name="Venta", marker=dict(color=T.VERDE, cornerradius=4),
                hovertemplate="%{x}<br>Venta L. %{y:,.0f}<extra></extra>")
    fig.add_bar(x=etiquetas, y=mes["margen"], name="Ganancia", marker=dict(color=T.AZUL, cornerradius=4),
                hovertemplate="%{x}<br>Ganancia L. %{y:,.0f}<extra></extra>")
    fig = T.dinero_y(T.layout(fig, "Venta y ganancia por mes", height=340, leyenda=True))
    fig.update_layout(barmode="group", bargroupgap=0.08)
    T.mostrar(fig)
    if any(e.endswith("*") for e in etiquetas):
        st.caption("\\* Mes incompleto (no tiene todos sus días registrados).")
    c1, c2 = st.columns(2, gap="large")
    with c1:
        top = prod.groupby("producto", as_index=False)["ingreso"].sum().sort_values("ingreso").tail(10)
        T.mostrar(T.barras_h(top, "producto", "ingreso", "Productos más vendidos (L.)", height=380))
    with c2:
        ag = prod.groupby("producto", as_index=False)["se_acabo"].mean().sort_values("se_acabo").tail(10)
        T.mostrar(T.barras_h(ag, "producto", "se_acabo", "¿Cuáles se agotan más seguido? (% de días)", color=T.CRITICO, formato="pct", height=380))

with tab_abc:
    valor = st.segmented_control("Clasificar por", ["margen", "ingreso"], default="margen",
                                 format_func=lambda x: "Ganancia" if x == "margen" else "Venta", key="abc_valor") or "margen"
    seg = I.abc_xyz(prod, valor=valor)
    a, b, c = st.columns(3)
    for col, letra in zip((a, b, c), "ABC"):
        s = seg.loc[seg["ABC"] == letra]
        col.metric(f"Clase {letra}", f"{len(s)} productos", f"{T.pct(s['participacion'].sum())} del total", delta_color="off", border=True, height="stretch")
    color_abc = {"A": T.VERDE, "B": T.AZUL, "C": T.GRIS}
    s = seg.sort_values("participacion")
    fig = go.Figure()
    for letra in "ABC":
        t = s.loc[s["ABC"] == letra]
        fig.add_bar(x=t["participacion"], y=t["producto"], orientation="h", name=f"Clase {letra}",
                    marker=dict(color=color_abc[letra], cornerradius=3), customdata=t["acumulado"],
                    text=[f"{100 * v:.1f}%" for v in t["participacion"]], textposition="outside", cliponaxis=False,
                    textfont=dict(color=T.TEXTO_2, size=11),
                    hovertemplate="%{y}<br>Aporta %{x:.1%}<br>Acumulado %{customdata:.0%}<extra></extra>")
    fig = T.layout(fig, "Análisis de Pareto: aporte de cada producto", height=600, leyenda=True)
    fig.update_layout(margin=dict(l=8, r=56, t=72, b=8), bargap=0.3)
    fig.update_xaxes(showticklabels=False, showgrid=False)
    fig.update_yaxes(showgrid=False, categoryorder="array", categoryarray=s["producto"].tolist())
    T.mostrar(fig)
    st.caption("A = productos que juntos dan el 80% del total; B = el siguiente 15%; C = el último 5%. El acumulado aparece al pasar el cursor.")
    c1, c2 = st.columns([1, 1.25], gap="large")
    with c1:
        matriz = seg.groupby(["ABC", "XYZ"])["producto"].apply(lambda x: "<br>".join(x)).unstack().reindex(index=list("ABC"), columns=list("XYZ"))
        conteo = seg.groupby(["ABC", "XYZ"]).size().unstack().reindex(index=list("ABC"), columns=list("XYZ")).fillna(0)
        fig = go.Figure(go.Heatmap(
            z=conteo.values, x=["X (estable)", "Y (varía)", "Z (errático)"], y=["A", "B", "C"],
            text=matriz.fillna("").values, texttemplate="%{text}", textfont=dict(size=10.5, color=T.TEXTO),
            colorscale=[[0, "#F4F7F2"], [1, "#9CCFB2"]], showscale=False, hoverinfo="skip", xgap=3, ygap=3,
        ))
        fig = T.layout(fig, "Matriz ABC × XYZ", height=470, cartesiano=False)
        fig.update_yaxes(autorange="reversed", tickfont=dict(color=T.TEXTO_2))
        fig.update_xaxes(side="top", tickfont=dict(color=T.TEXTO_2))
        T.mostrar(fig)
        st.caption("XYZ mide qué tan estable es la demanda semanal (coeficiente de variación): X < 0.18 ≤ Y < 0.30 ≤ Z.")
    with c2:
        st.dataframe(
            seg[["producto", "segmento", "participacion", "cv_semanal", "dias_agotado", "recomendacion"]],
            hide_index=True, width="stretch", height=470,
            column_config={
                "producto": "Producto", "segmento": st.column_config.TextColumn("Segmento", width="small"),
                "participacion": st.column_config.NumberColumn("Aporte", format="percent"),
                "cv_semanal": st.column_config.NumberColumn("CV semanal", format="%.2f", help="Desviación / promedio de la demanda semanal"),
                "dias_agotado": st.column_config.NumberColumn("Días agotado", format="percent"),
                "recomendacion": st.column_config.TextColumn("Qué hacer", width="large"),
            },
        )

with tab_h:
    pm = E.pack_modelos()["productos"]
    st.markdown(f"Se usa un nivel de significancia de **α = {H.ALFA}**: si el valor p es menor, se rechaza la hipótesis nula "
                "(la diferencia no se explica por casualidad).")
    if pm["fecha"].nunique() < 14:
        K.vacio("Hacen falta al menos 14 días cerrados", "Con pocos días las pruebas no son confiables.", pm["fecha"].nunique() / 14)
    else:
        modelo, _s, bt = E.modelo_y_sigma(pm)
        pruebas = H.todas(pm, bt if not bt.empty else None, modelo if not bt.empty else None)
        for p in pruebas:
            with st.container(border=True):
                c1, c2 = st.columns([3, 1])
                c1.markdown(f"**{p['pregunta']}**")
                c1.markdown(f"<p class='nota'>H₀: {p['h0']}<br>Prueba: {p['prueba']} · estadístico = {p['estadistico']:,.2f} · n = {p['n']:,}</p>",
                            unsafe_allow_html=True)
                c2.metric("Valor p", H.con_signo(p["p"]), border=True, height="stretch")
                K.aviso("bien" if p["significativo"] else "info", "Se rechaza H₀" if p["significativo"] else "No se rechaza H₀",
                        p["conclusion"], p["detalle"])
        if bt.empty:
            st.caption(f"La prueba que compara modelos aparece cuando hay {E.MIN_DIAS_MODELOS} días cerrados.")

with tab_x:
    K.seccion("Descargar información", "Para respaldo, para la clase o para abrir en Excel.")
    st.download_button("Historial diario completo (Excel)", E.excel_completo(), file_name=f"Historial_{N.ARCHIVO}.xlsx",
                       icon=":material/download:")
    pm = E.pack_modelos()["productos"]
    _m, _s, bt = E.modelo_y_sigma(pm) if len(pm) else (None, None, pd.DataFrame())
    if not bt.empty:
        st.download_button("Métricas de los modelos (CSV)", P.metricas(bt).reset_index().to_csv(index=False).encode("utf-8-sig"),
                           file_name="metricas_modelos.csv", icon=":material/download:")
    st.caption("La base de datos completa (SQLite) se descarga en Datos y respaldos.")
