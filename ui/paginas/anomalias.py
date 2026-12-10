"""Anomalías: días con venta fuera de lo habitual y faltantes de inventario raros.

Una anomalía es una situación que merece revisión, nunca una prueba de error o de mala conducta.
"""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src import mermas as M
from ui import comp as K
from ui import estado as E
from ui import tema as T

SENSIBILIDAD = {4.5: "Baja (solo lo muy raro)", 3.5: "Normal", 2.5: "Alta (marca más días)"}

K.encabezado("Anomalías", "Días y productos que se salen de lo habitual y vale la pena revisar.")
pk = E.pack_modelos()  # solo días cerrados: el día en curso está incompleto y parecería atípico
prod = pk["productos"]
if K.sin_historial(prod, 21, "detectar días atípicos"):
    st.stop()

st.markdown("<p class='nota'>Una anomalía es algo fuera de lo habitual que conviene revisar. <b>No es prueba de un error ni de "
            "mala conducta</b>: muchas veces tiene una explicación sencilla, como lluvia, un apagón, la quincena, una venta grande "
            "o una venta o un conteo que no se anotó.</p>", unsafe_allow_html=True)

umbral = st.session_state.get("anom_umbral", 3.5)  # el control está al final, en «Cómo se detecta»
at = M.dias_atipicos(prod, umbral=umbral)
raros = at.loc[at["atipico"] == 1]
ult = at.iloc[-1]

K.seccion("Ventas fuera de lo habitual")
a, b, c = st.columns(3)
a.metric("Días a revisar", len(raros), help=f"De {len(at)} días analizados.", border=True, height="stretch")
b.metric("Con venta más baja de lo esperado", int((raros["desvio"] < 0).sum()), border=True, height="stretch")
c.metric("Con venta más alta de lo esperado", int((raros["desvio"] > 0).sum()), border=True, height="stretch")

if ult["atipico"] == 1:
    K.aviso("atencion", "Revisar", f"La venta del {pd.Timestamp(ult['fecha']):%d/%m} fue {'más baja' if ult['desvio'] < 0 else 'más alta'} de lo habitual",
            f"Se vendió {T.lps(ult['venta'])} y lo esperado era {T.lps(ult['esperado'])} ({100 * ult['desvio']:+.0f}%). "
            + ("Si no hubo lluvia, apagón o un evento, revise que todas las ventas estén anotadas." if ult["desvio"] < 0
               else "Puede ser una venta grande, un evento o la quincena."))
else:
    K.aviso("bien", "Normal", f"La venta del {pd.Timestamp(ult['fecha']):%d/%m} está dentro de lo habitual",
            f"{T.lps(ult['venta'])} contra {T.lps(ult['esperado'])} esperado ({100 * ult['desvio']:+.0f}%).")

fig = go.Figure()
fig.add_scatter(x=at["fecha"], y=at["esperado"], mode="lines", name="Esperado", line=dict(color=T.GRIS, dash="dot", width=2),
                hovertemplate="%{x|%d/%m/%Y}<br>Esperado L. %{y:,.0f}<extra></extra>")
fig.add_scatter(x=at["fecha"], y=at["venta"], mode="lines", name="Venta real", line=dict(color=T.VERDE, width=2),
                hovertemplate="%{x|%d/%m/%Y}<br>Venta L. %{y:,.0f}<extra></extra>")
fig.add_scatter(x=raros["fecha"], y=raros["venta"], mode="markers", name="Día a revisar",
                marker=dict(size=13, color="rgba(0,0,0,0)", line=dict(color=T.CRITICO, width=2.5)),
                hovertemplate="%{x|%d/%m/%Y}<br>A revisar: L. %{y:,.0f}<extra></extra>")
fig = T.dinero_y(T.layout(fig, "Venta diaria contra lo esperado", height=380, leyenda=True))
fig.update_xaxes(tickformat="%d %b")
T.mostrar(fig)

if len(raros):
    tabla = raros.sort_values("fecha", ascending=False).assign(
        fecha=lambda d: d["fecha"].dt.date,
        revisar=lambda d: d["desvio"].map(lambda v: "¿Lluvia, apagón o ventas sin anotar?" if v < 0
                                          else "¿Venta grande, evento o quincena?"),
    )
    st.dataframe(
        tabla[["fecha", "venta", "esperado", "desvio", "calendario", "revisar"]],
        hide_index=True, width="stretch",
        column_config={"fecha": st.column_config.DateColumn("Fecha", format="DD/MM/YYYY"),
                       "venta": st.column_config.NumberColumn("Venta", format="L. %.0f"),
                       "esperado": st.column_config.NumberColumn("Esperado", format="L. %.0f"),
                       "desvio": st.column_config.NumberColumn("Diferencia", format="percent"),
                       "calendario": "Calendario", "revisar": st.column_config.TextColumn("Qué revisar", width="medium")},
    )

K.seccion("Diferencias de inventario fuera de lo habitual", "Compara lo que debería haber (stock anterior + compras − ventas) con lo contado.")
alertas = M.alertas_mermas(M.conciliar(prod, pk["compras"]))
if len(alertas):
    for al in alertas.head(3).itertuples():
        K.aviso("atencion", "Revisar", f"{al.producto}: faltaron {al.merma:.0f} unidades la semana del {pd.Timestamp(al.semana):%d/%m}",
                f"Lo habitual es {al.normal:.0f} por semana (pérdida de {T.lps(al.merma_lps)} a costo). Puede deberse a producto vencido "
                "o dañado, consumo propio sin anotar, una compra sin registrar o un error de conteo.")
    st.page_link("ui/paginas/mermas.py", label="Ver el detalle en Mermas", icon=":material/delete_sweep:")
else:
    K.aviso("bien", "Bien", "No hay diferencias de inventario fuera de lo habitual")

with st.expander("Cómo se detecta y sensibilidad"):
    st.select_slider("Sensibilidad", options=list(SENSIBILIDAD), value=3.5, format_func=SENSIBILIDAD.get, key="anom_umbral",
                     help="Más sensibilidad marca más días, incluidos algunos que solo son un poco distintos.")
    st.markdown(
        "<p class='nota'><b>Ventas.</b> Lo esperado de cada día combina el nivel de ventas de las semanas cercanas (mediana móvil de "
        "28 días) con el patrón de su día de la semana. La diferencia se convierte en un <b>z-score robusto</b> (con mediana y MAD), "
        f"para que los propios días raros no muevan la referencia. Un día se marca si |z| supera {umbral}.<br>"
        "<b>Inventario.</b> Por producto y semana se suma el faltante de la conciliación; se marca si supera lo habitual de ese "
        "producto (mediana) por más de 3 desviaciones robustas y al menos 3 unidades.</p>",
        unsafe_allow_html=True,
    )
    if len(raros):
        st.dataframe(raros.assign(fecha=raros["fecha"].dt.date)[["fecha", "z"]].sort_values("fecha", ascending=False),
                     hide_index=True, column_config={"fecha": st.column_config.DateColumn("Fecha", format="DD/MM/YYYY"),
                                                     "z": st.column_config.NumberColumn("z robusto", format="%.1f")})
