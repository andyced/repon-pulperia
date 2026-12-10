from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

RAIZ = Path(__file__).resolve().parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from src import negocio as N  # noqa: E402
from ui import estado as E  # noqa: E402
from ui import tema  # noqa: E402

st.set_page_config(page_title=N.NOMBRE, page_icon=str(RAIZ / "ui" / "icono.svg"), layout="wide",
                   initial_sidebar_state="auto")
tema.css()
E.preparar_base()

P = "ui/paginas/"
paginas = {
    "Negocio": [
        st.Page(P + "inicio.py", title="Inicio", icon=":material/space_dashboard:", default=True),
        st.Page(P + "ventas.py", title="Ventas", icon=":material/point_of_sale:"),
        st.Page(P + "inventario.py", title="Inventario", icon=":material/inventory_2:"),
        st.Page(P + "clientes.py", title="Clientes y fiado", icon=":material/group:"),
        st.Page(P + "compras.py", title="Compras", icon=":material/local_shipping:"),
        st.Page(P + "mermas.py", title="Mermas", icon=":material/delete_sweep:"),
    ],
    "Análisis": [
        st.Page(P + "predicciones.py", title="Predicciones y pedido", icon=":material/insights:"),
        st.Page(P + "analisis_clientes.py", title="Análisis de clientes", icon=":material/manage_accounts:"),
        st.Page(P + "anomalias.py", title="Anomalías", icon=":material/troubleshoot:"),
        st.Page(P + "reportes.py", title="Reportes", icon=":material/monitoring:"),
    ],
    "Sistema": [
        st.Page(P + "datos.py", title="Datos y respaldos", icon=":material/database:"),
    ],
}

st.logo(str(RAIZ / "ui" / "logo.svg"), size="large", icon_image=str(RAIZ / "ui" / "icono.svg"))
nav = st.navigation(paginas, position="sidebar", expanded=True)

nav.run()
