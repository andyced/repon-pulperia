"""Análisis de clientes: segmentación (K-Means), probabilidad de pago (regresión logística) y cartera."""

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from src import clientes as C
from ui import comp as K
from ui import estado as E
from ui import tema as T

K.encabezado("Análisis de clientes", "Quién paga bien, quién se atrasa y a quién conviene cobrar primero.")
fiado = E.pack_completo()["fiado"]
if fiado.empty:
    K.vacio("Todavía no hay movimientos de fiado", "Cuando registre ventas al fiado y abonos, aquí aparecerá el análisis.")
    st.stop()

tab, info = E.c_cobro(fiado)
m = info["modelo"]
con_modelo = info["fuente"] == "modelo"
con_saldo = tab.loc[tab["saldo"] > 0]

a, b, c, d = st.columns(4)
a.metric("Cartera", T.lps(con_saldo["saldo"].sum()), border=True, height="stretch")
b.metric("Clientes con saldo", len(con_saldo), border=True, height="stretch")
c.metric("Clientes a cobrar ya", int((tab["accion"] == "Cobrar ya / solo contado").sum()), border=True, height="stretch")
d.metric("Cartera en riesgo", T.lps(tab["riesgo_lps"].sum()) if con_modelo else "—",
         help="Saldo × probabilidad de NO pagar en 30 días." if con_modelo else "Necesita el modelo de probabilidad de pago.",
         border=True, height="stretch")

if not con_modelo:
    K.aviso("info", "Modelo", "La probabilidad de pago todavía no está disponible", m.get("motivo", "") +
            (" Mientras tanto, la acción sugerida sale del grupo de K-Means de cada cliente." if info["fuente"] == "segmentos"
             else " Mientras tanto, se sugiere recordar el cobro a quien lleva más de 30 días sin abonar."))

cobrar = tab.loc[tab["accion"] == "Cobrar ya / solo contado"]
if len(cobrar):
    nombres = list(cobrar["cliente"].head(3))
    texto = nombres[0] if len(nombres) == 1 else ", ".join(nombres[:-1]) + " y " + nombres[-1]
    razon = ("tienen baja probabilidad de pagar en 30 días" if con_modelo
             else "están en el grupo que requiere más seguimiento")
    K.aviso("critico", "Cobro", f"{'Estos clientes requieren' if len(nombres) > 1 else 'Este cliente requiere'} seguimiento de cobro: {texto}",
            f"En total, {len(cobrar)} {'cliente' if len(cobrar) == 1 else 'clientes'} {razon} y deben {T.lps(cobrar['saldo'].sum())}. "
            "Sugerencia: cobrar y venderles de contado por ahora.")
recordar = tab.loc[tab["accion"] == "Recordar cobro"]
if len(recordar):
    K.aviso("atencion", "Recordar", f"A {len(recordar)} clientes conviene recordarles su saldo",
            "Un mensaje por WhatsApp suele bastar.")

c1, c2 = st.columns(2, gap="large")
with c1:
    ant = C.antiguedad(tab)
    fig = go.Figure(go.Bar(x=ant["tramo"], y=ant["monto"], marker=dict(color=[T.BIEN, T.MOSTAZA, T.NARANJA, T.CRITICO], cornerradius=4),
                           text=[T.lps(v) for v in ant["monto"]], textposition="outside", cliponaxis=False,
                           textfont=dict(color=T.TEXTO_2), hovertemplate="%{x}<br>L. %{y:,.0f}<extra></extra>"))
    fig = T.dinero_y(T.layout(fig, "¿Qué tan vieja es la deuda? (método FIFO)", height=340))
    T.mostrar(fig)
    st.caption("FIFO: cada abono paga primero lo más viejo. Lo que queda abierto se clasifica por días.")
with c2:
    g = tab.copy()
    g["tam"] = g["saldo"].clip(lower=0) + 30
    fig = px.scatter(g, x="dias_sin_abono", y="ratio_pago", color="segmento", size="tam", hover_name="cliente",
                     color_discrete_map=T.SEG_COLOR, custom_data=["saldo"], size_max=28,
                     category_orders={"segmento": C.SEGMENTOS + [C.SIN_GRUPO]})
    fig.update_traces(marker=dict(line=dict(color="#FFFFFF", width=1.5), opacity=0.85),
                      hovertemplate="<b>%{hovertext}</b><br>%{x} días sin abonar<br>Ha pagado %{y:.0%} de lo fiado<br>Debe L. %{customdata[0]:,.0f}<extra></extra>")
    fig = T.layout(fig, "Grupos de clientes (K-Means)", height=340, leyenda=True)
    fig.update_xaxes(title_text="días sin abonar", title_font=dict(color=T.TEXTO_2, size=12))
    fig.update_yaxes(tickformat=".0%", title_text="% de lo fiado que ha pagado", title_font=dict(color=T.TEXTO_2, size=12))
    T.mostrar(fig)
    st.caption("Cada burbuja es un cliente; el tamaño es lo que debe.")

if info["silueta"] and info["grupo_minimo"] is not None and info["grupo_minimo"] < C.MIN_CLIENTES_K:
    pequenos = tab["segmento"].value_counts()
    pequenos = pequenos[pequenos < C.MIN_CLIENTES_K]
    K.aviso("atencion", "Grupos", "Con los datos actuales, los grupos no son confiables",
            f"El grupo «{pequenos.index[0]}» quedó con un solo cliente ({tab.loc[tab['segmento'] == pequenos.index[0], 'cliente'].iloc[0]}): "
            "es un caso atípico, no un grupo real. Use los grupos solo como referencia hasta tener más historial.")
if info["silueta"]:
    st.markdown("<p class='nota'><b>Cómo leer los grupos.</b> K-Means junta a los clientes que se parecen en su forma de pagar "
                "(saldo, % pagado, días sin abonar y edad de la deuda). Los nombres son una <b>interpretación</b> de cada grupo, "
                "no una calificación definitiva de la persona:<br>"
                + "<br>".join(f"• <b>{n}</b>: {C.DESCRIPCION_SEGMENTOS[n]}" for n in C.SEGMENTOS) + "</p>",
                unsafe_allow_html=True)
else:
    st.caption(f"Los grupos aparecen cuando hay al menos {C.MIN_CLIENTES_K * 3} clientes con movimientos de fiado.")

orden = "lempiras en riesgo (saldo × probabilidad de no pagar)" if con_modelo else "saldo"
K.seccion("Prioridad de cobro", f"Ordenada por {orden}.")
columnas = ["cliente", "segmento", "saldo"] + (["puntaje"] if con_modelo else []) + [
    "dias_sin_abono", "deuda_mas_vieja", "limite_sugerido", "accion", "whatsapp"]
st.dataframe(
    tab[columnas],
    hide_index=True, width="stretch", height=min(500, 38 + 35 * len(tab)),
    column_config={
        "cliente": "Cliente", "segmento": "Grupo",
        "saldo": st.column_config.NumberColumn("Debe", format="L. %.0f"),
        "puntaje": st.column_config.ProgressColumn("Prob. de pago", min_value=0, max_value=100, format="%d%%", help="Probabilidad de que abone en los próximos 30 días (regresión logística)."),
        "dias_sin_abono": st.column_config.NumberColumn("Sin abonar (días)", format="%d"),
        "deuda_mas_vieja": st.column_config.NumberColumn("Más vieja (días)", format="%d"),
        "limite_sugerido": st.column_config.NumberColumn("Límite sugerido", format="L. %.0f"),
        "accion": "Qué hacer",
        "whatsapp": st.column_config.LinkColumn("Cobrar", display_text="WhatsApp"),
    },
)
st.caption("Límite sugerido = compra mensual promedio × 1 (puede seguir fiando), × 0.5 (recordar cobro) o 0 (cobrar ya: solo contado)."
           + (" La acción sale de la probabilidad de pago: 70% o más, 40–70% o menos de 40%." if con_modelo else ""))

with st.expander("¿Cómo se calcula? Modelo y validación"):
    if m.get("ok") and "auc" in m:
        x, y, z = st.columns(3)
        x.metric("AUC (prueba)", f"{m['auc']:.2f}", border=True, height="stretch")
        y.metric("Exactitud (prueba)", T.pct(m["accuracy"]), border=True, height="stretch")
        z.metric("Exactitud de adivinar siempre lo mismo", T.pct(m["base"]), border=True, height="stretch")
        st.markdown(
            f"**Regresión logística** sobre **{m['n']} fotos semanales** de los clientes. Para evaluarla se entrenó con {m['n_train']} "
            f"fotos antiguas y se probó con {m['n_test']} de las semanas más recientes, dejando 30 días de separación para no usar "
            "información futura; después se reentrena con todas. "
            "La pregunta es: *¿abonará al menos la mitad de su saldo en los próximos 30 días?* "
            f"Si el AUC de prueba fuera menor que {C.AUC_MINIMO}, el modelo no se usaría."
        )
        coef = m["coeficientes"].copy()
        coef["variable"] = coef["variable"].map({
            "saldo_log": "Saldo (log)", "ratio_pago": "% pagado histórico", "dias_sin_abono_log": "Días sin abonar (log)",
            "edad_deuda_log": "Edad de la deuda (log)", "cargos_30": "Fiado últimos 30 días",
            "n_abonos_90": "Abonos últimos 90 días", "antiguedad_log": "Antigüedad como cliente (log)",
        })
        coef["color"] = [T.BIEN if v > 0 else T.CRITICO for v in coef["coef"]]
        fig = go.Figure(go.Bar(x=coef["coef"], y=coef["variable"], orientation="h", marker=dict(color=coef["color"], cornerradius=4),
                               hovertemplate="%{y}<br>%{x:+.2f}<extra></extra>"))
        fig = T.layout(fig, "Coeficientes (variables estandarizadas)", height=320)
        fig.update_xaxes(zeroline=True, zerolinecolor=T.BORDE)
        T.mostrar(fig)
        st.caption("Verde = sube la probabilidad de pago; rojo = la baja.")
    else:
        st.markdown(m.get("motivo", "Todavía no hay suficiente historial para el modelo de probabilidad de pago."))
    if info["silueta"]:
        sil = pd.DataFrame({"Grupos (k)": list(info["silueta"].keys()), "Silueta": list(info["silueta"].values())})
        st.markdown("**K-Means** agrupa a los clientes por saldo, % pagado, días sin abonar y edad de la deuda (variables estandarizadas). "
                    "Coeficiente de silueta para distintos k (cerca de 1 = grupos bien separados; cerca de 0 = grupos que se traslapan). "
                    "Se usan 3 grupos para que el resultado sea fácil de usar aunque otro k separe un poco mejor:")
        st.dataframe(sil, hide_index=True, column_config={"Silueta": st.column_config.NumberColumn(format="%.3f")})
