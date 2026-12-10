"""Compras a proveedores: registrar lo que llega, historial y proveedores."""

from datetime import date, timedelta

import pandas as pd
import streamlit as st

from src import almacen as A
from src import operaciones as O
from ui import comp as K
from ui import estado as E
from ui import tema as T

K.encabezado("Compras", "Lo que llega del proveedor se suma solo al inventario.")
ruta = E.ruta()
prov = A.proveedores_df(ruta)
cat = E.productos()

tab_nueva, tab_hist, tab_prov = st.tabs(["Nueva compra", "Historial de compras", "Proveedores"])

with tab_nueva:
    izq, der = st.columns([1.7, 1], gap="large")
    with izq:
        K.seccion("Productos que llegaron", "El costo unitario queda con el último costo si lo deja vacío.")
        if st.session_state.get("carrito_compra") == [] or "carrito_compra" not in st.session_state:
            st.caption("¿Va a comprar lo que recomienda el modelo? Cárguelo con un clic desde Predicciones y pedido.")
        items = K.carrito("compra", cat, compra=True)
    with der:
        with st.container(border=True):
            total = sum(i["cantidad"] * i["costo"] for i in items)
            st.markdown(f"<div class='rotulo'>Total de la compra</div><div class='total-grande'>{T.lps(total, 2)}</div>"
                        f"<p class='nota'>{sum(i['cantidad'] for i in items)} unidades · {len(items)} productos</p>", unsafe_allow_html=True)
            activos_p = prov.loc[prov["activo"] == 1].set_index("id") if len(prov) else pd.DataFrame()
            prid = st.selectbox("Proveedor", [None] + (activos_p.index.tolist() if len(activos_p) else []),
                                format_func=lambda i: "Sin proveedor" if i is None else activos_p.loc[i, "nombre"], key="compra_prov")
            actualizar = st.checkbox("Actualizar el costo de los productos", value=True,
                                     help="El costo nuevo se usará para calcular la ganancia de aquí en adelante.")
            fh = K.fecha_hora("compra_fecha")
            nota = st.text_input("Nota o número de factura (opcional)", max_chars=120, key="compra_nota")
            if items:
                idx = cat.set_index("id")
                caros = [i for i in items if i["costo"] > idx.loc[i["id"], "precio"]]
                for i in caros:
                    st.warning(f"{i['nombre']}: el costo (L. {i['costo']:.2f}) es mayor que el precio de venta "
                               f"(L. {idx.loc[i['id'], 'precio']:.2f}). Revise el precio en Inventario.")
            if st.button("Registrar compra", type="primary", width="stretch", disabled=not items, icon=":material/check:"):
                def _registrar():
                    cid = O.registrar_compra(ruta, [(i["id"], i["cantidad"], i["costo"]) for i in items], prid, fh, nota, actualizar)
                    K.vaciar_carrito("compra")
                    return cid
                K.ejecutar(_registrar, exito=f"Compra registrada por {T.lps(total, 2)}. El inventario ya se actualizó (compra N.º {{res}}).")
            if items and st.button("Vaciar lista", width="stretch", icon=":material/delete:"):
                K.vaciar_carrito("compra")
                st.rerun()

with tab_hist:
    pk = E.pack_completo()
    ultimo = pk["productos"]["fecha"].max().date() if len(pk["productos"]) else date.today()
    fin = ultimo if E.es_demo() else date.today()
    rango = st.date_input("Periodo", value=(fin - timedelta(days=13), fin), format="DD/MM/YYYY", key="compras_rango")
    if isinstance(rango, (tuple, list)) and len(rango) == 2:
        comp = A.compras_df(ruta, rango[0].isoformat(), rango[1].isoformat())
        validas = comp.loc[comp["anulada"] == 0]
        a, b, c = st.columns(3)
        a.metric("Total comprado", T.lps(validas["total"].sum()), border=True, height="stretch")
        b.metric("Compras", len(validas), border=True, height="stretch")
        c.metric("Unidades", f"{int(validas['unidades'].sum()):,}" if len(validas) else "0", border=True, height="stretch")
        if comp.empty:
            K.vacio("No hay compras en este periodo")
        else:
            vista = comp.assign(fecha_hora=pd.to_datetime(comp["fecha_hora"]),
                                estado=comp["anulada"].map({0: "Vigente", 1: "Anulada"}),
                                origen=comp["origen"].map({"registro": "Registrada", "importado": "Historial importado"}))
            st.dataframe(
                vista[["id", "fecha_hora", "proveedor", "productos", "total", "origen", "estado"]],
                hide_index=True, width="stretch", height=min(460, 38 + 35 * len(vista)),
                column_config={
                    "id": st.column_config.NumberColumn("N.º", format="%d", width="small"),
                    "fecha_hora": st.column_config.DatetimeColumn("Fecha", format="DD/MM/YYYY hh:mm a"),
                    "proveedor": "Proveedor", "productos": st.column_config.TextColumn("Productos", width="large"),
                    "total": st.column_config.NumberColumn("Total", format="L. %.2f"), "origen": "Origen", "estado": "Estado",
                },
            )
            anulables = validas.loc[validas["origen"] == "registro"].set_index("id")
            with st.expander("Anular una compra mal registrada"):
                if anulables.empty:
                    st.caption("No hay compras registradas en la app en este periodo.")
                else:
                    cid = st.selectbox("Compra", anulables.index.tolist(), index=None, placeholder="Elija…",
                                       format_func=lambda i: f"N.º {i} · {anulables.loc[i, 'fecha_hora'][:16]} · {T.lps(anulables.loc[i, 'total'], 2)}")
                    st.caption("Se quitan del inventario las unidades de esa compra. Si ya se vendieron, no se podrá anular.")
                    ok = st.checkbox("Confirmo que quiero anular esta compra", key="anular_compra_ok")
                    if st.button("Anular compra", disabled=cid is None or not ok, icon=":material/block:"):
                        K.ejecutar(O.anular_compra, ruta, cid, exito=f"Compra N.º {cid} anulada.")

with tab_prov:
    c1, c2 = st.columns(2, gap="large")
    with c1:
        K.seccion("Nuevo proveedor")
        with st.form("form_prov", clear_on_submit=True):
            nombre = st.text_input("Nombre", max_chars=80, placeholder="Ej. Distribuidora Atlántida")
            tel = st.text_input("Teléfono", max_chars=20)
            crear = st.form_submit_button("Guardar proveedor", type="primary", icon=":material/add_business:")
        if crear:
            K.ejecutar(O.crear_proveedor, ruta, nombre, tel, exito=f"Proveedor «{nombre.strip()}» agregado.")
        if len(prov):
            K.seccion("Editar proveedor")
            todos = prov.set_index("id")
            prid = st.selectbox("Proveedor", todos.index.tolist(), index=None, placeholder="Elija…",
                                format_func=lambda i: todos.loc[i, "nombre"], key="edit_prov")
            if prid is not None:
                with st.form(f"form_edit_prov_{prid}"):
                    n = st.text_input("Nombre", value=todos.loc[prid, "nombre"], max_chars=80)
                    t = st.text_input("Teléfono", value=todos.loc[prid, "telefono"], max_chars=20)
                    act = st.checkbox("Activo", value=bool(todos.loc[prid, "activo"]))
                    if st.form_submit_button("Guardar cambios", type="primary", icon=":material/save:"):
                        K.ejecutar(O.editar_proveedor, ruta, prid, n, t, act, exito="Cambios guardados.")
    with c2:
        K.seccion("Proveedores")
        if prov.empty:
            st.caption("Todavía no hay proveedores.")
        else:
            st.dataframe(
                prov[["nombre", "telefono", "compras", "total_comprado", "ultima_compra"]].assign(
                    ultima_compra=pd.to_datetime(prov["ultima_compra"])),
                hide_index=True, width="stretch",
                column_config={"nombre": "Proveedor", "telefono": "Teléfono", "compras": "Compras",
                               "total_comprado": st.column_config.NumberColumn("Total comprado", format="L. %.0f"),
                               "ultima_compra": st.column_config.DatetimeColumn("Última compra", format="DD/MM/YYYY")},
            )
