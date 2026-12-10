"""Mermas: registrar pérdidas y detectar faltantes que nadie anotó."""

import pandas as pd
import streamlit as st

from src import almacen as A
from src import mermas as M
from src import operaciones as O
from ui import comp as K
from ui import estado as E
from ui import tema as T

K.encabezado("Mermas", "Producto vencido, dañado o perdido: cuánto se pierde y dónde.")
ruta = E.ruta()
cat = E.productos()
reg = A.mermas_df(ruta)
vig = reg.loc[reg["anulada"] == 0]

tab_reg, tab_hist, tab_falt = st.tabs(["Registrar merma", "Pérdidas registradas", "Faltantes detectados"])

with tab_reg:
    izq, der = st.columns([1.3, 1], gap="large")
    activos = cat.loc[cat["activo"] == 1].set_index("id")
    with izq:
        if activos.empty:
            K.vacio("No hay productos activos")
        else:
            with st.form("form_merma", clear_on_submit=True):
                pid = st.selectbox("Producto", activos.index.tolist(), index=None, placeholder="Escriba para buscar…",
                                   format_func=lambda i: f"{activos.loc[i, 'nombre']}  ·  hay {int(activos.loc[i, 'stock'])}")
                c1, c2 = st.columns(2)
                cant = c1.number_input("Cantidad", min_value=1, step=1, value=1)
                motivo = c2.selectbox("Motivo", A.MOTIVOS_MERMA)
                nota = st.text_input("Detalle (opcional)", max_chars=120, placeholder="Ej. se rompió al bajar del camión")
                fh = None
                enviar = st.form_submit_button("Registrar merma", type="primary", icon=":material/check:")
            if enviar:
                if pid is None:
                    st.error("Elija el producto.")
                else:
                    valor = cant * float(activos.loc[pid, "costo"])
                    K.ejecutar(O.registrar_merma, ruta, pid, cant, motivo, nota, fh,
                               exito=f"Merma registrada: {cant} × {activos.loc[pid, 'nombre']} ({motivo.lower()}). Pérdida de {T.lps(valor, 2)}.")
    with der:
        with st.container(border=True):
            st.markdown("<div class='rotulo'>Pérdidas registradas, últimos 30 días</div>", unsafe_allow_html=True)
            if len(vig):
                f = pd.to_datetime(vig["fecha_hora"])
                ult = vig.loc[f > pd.Timestamp.now() - pd.Timedelta(days=30)]
            else:
                ult = vig
            st.markdown(f"<div class='total-grande'>{T.lps(ult['valor'].sum() if len(ult) else 0)}</div>"
                        f"<p class='nota'>{int(ult['cantidad'].sum()) if len(ult) else 0} unidades en {len(ult)} registros</p>",
                        unsafe_allow_html=True)
            st.caption("El valor se calcula con el costo del producto. La merma se descuenta del inventario al registrarla.")

with tab_hist:
    if vig.empty:
        K.vacio("No hay mermas registradas", "Cuando registre productos vencidos, dañados o perdidos, aquí verá el resumen."
                + (" Las pérdidas del historial aparecen en «Faltantes detectados»." if E.es_demo() else ""))
    else:
        a, b, c = st.columns(3)
        a.metric("Pérdida total", T.lps(vig["valor"].sum()), border=True, height="stretch")
        b.metric("Unidades perdidas", int(vig["cantidad"].sum()), border=True, height="stretch")
        c.metric("Motivo principal", vig.groupby("motivo")["valor"].sum().idxmax(), border=True, height="stretch")
        c1, c2 = st.columns(2, gap="large")
        with c1:
            g = vig.groupby("motivo", as_index=False)["valor"].sum().sort_values("valor")
            T.mostrar(T.barras_h(g, "motivo", "valor", "Pérdida por motivo", color=T.NARANJA, height=280))
        with c2:
            g = vig.groupby("producto", as_index=False)["valor"].sum().sort_values("valor").tail(8)
            T.mostrar(T.barras_h(g, "producto", "valor", "Productos con más pérdida", color=T.NARANJA, height=280))
        vista = reg.assign(fecha_hora=pd.to_datetime(reg["fecha_hora"]), estado=reg["anulada"].map({0: "Vigente", 1: "Anulada"}))
        st.dataframe(
            vista[["fecha_hora", "producto", "cantidad", "motivo", "valor", "nota", "estado"]],
            hide_index=True, width="stretch", height=min(420, 38 + 35 * len(vista)),
            column_config={"fecha_hora": st.column_config.DatetimeColumn("Fecha", format="DD/MM/YYYY hh:mm a"),
                           "producto": "Producto", "cantidad": "Cantidad", "motivo": "Motivo",
                           "valor": st.column_config.NumberColumn("Pérdida", format="L. %.2f"), "nota": "Detalle", "estado": "Estado"},
        )
        with st.expander("Anular un registro equivocado"):
            ids = vig.set_index("id")
            mid = st.selectbox("Registro", ids.index.tolist(), index=None, placeholder="Elija…",
                               format_func=lambda i: f"{ids.loc[i, 'fecha_hora'][:16]} · {ids.loc[i, 'cantidad']} × {ids.loc[i, 'producto']}")
            ok = st.checkbox("Confirmo que quiero anular este registro", key="anular_merma_ok")
            if st.button("Anular", disabled=mid is None or not ok, icon=":material/block:"):
                K.ejecutar(O.anular_merma, ruta, mid, exito="Registro anulado; el producto regresó al inventario.")

with tab_falt:
    pk = E.pack_completo()
    prod = pk["productos"]
    conc = M.conciliar(prod, pk["compras"])
    st.markdown(
        "<p class='nota'>Para cada producto y día: <b>esperado = existencia de ayer + compras de hoy − vendido hoy</b>. "
        "Si lo contado es menor, faltó producto (merma registrada, vencido, dañado, consumo propio o pérdida). Así se descubren pérdidas que nadie anotó.</p>",
        unsafe_allow_html=True,
    )
    if conc.empty:
        K.vacio("Aún no se puede calcular", "Hacen falta al menos dos días con ventas y el registro de compras.")
    else:
        res = M.resumen_mermas(conc)
        alertas = M.alertas_mermas(conc)
        semanas = max(1, conc["fecha"].nunique() / 7)
        a, b, c = st.columns(3)
        a.metric("Faltante total (a costo)", T.lps(res["faltante_lps"].sum()), border=True, height="stretch")
        b.metric("Faltante por semana", T.lps(res["faltante_lps"].sum() / semanas), border=True, height="stretch")
        c.metric("Semanas fuera de lo normal", len(alertas), border=True, height="stretch")
        c1, c2 = st.columns([1, 1.15], gap="large")
        with c1:
            top = res.loc[res["faltante_lps"] > 0].sort_values("faltante_lps").tail(10)
            if len(top):
                T.mostrar(T.barras_h(top, "producto", "faltante_lps", "¿Dónde se pierde producto?", color=T.NARANJA, height=360))
        with c2:
            K.seccion("Alertas semanales", "Semanas en que un producto perdió mucho más de lo que suele perder.")
            if len(alertas):
                for al in alertas.head(3).itertuples():
                    K.aviso("atencion", "Revisar", f"{al.producto}: faltaron {al.merma:.0f} unidades la semana del {pd.Timestamp(al.semana):%d/%m}",
                            f"Lo normal es {al.normal:.0f}. Pérdida de {T.lps(al.merma_lps)}. Si se repite varias semanas, conviene revisar cómo se guarda, se cuenta y se anota ese producto.")
                st.dataframe(
                    alertas.assign(semana=alertas["semana"].dt.date)[["semana", "producto", "merma", "normal", "umbral", "merma_lps"]],
                    hide_index=True, width="stretch",
                    column_config={"semana": "Semana del", "producto": "Producto", "merma": "Faltó (uds.)", "normal": "Lo normal",
                                   "umbral": st.column_config.NumberColumn("Umbral", format="%.1f"),
                                   "merma_lps": st.column_config.NumberColumn("Pérdida", format="L. %.0f")},
                )
                st.caption("Umbral = mediana semanal del producto + máx(3, 3 × MAD). MAD = desviación absoluta mediana, una medida robusta de variación.")
            else:
                K.aviso("bien", "Bien", "No hay semanas con faltantes fuera de lo normal")
