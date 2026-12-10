"""Inventario: existencias, alertas, entradas y salidas, productos y movimientos."""

import pandas as pd
import streamlit as st

from src import almacen as A
from src import operaciones as O
from ui import comp as K
from ui import estado as E
from ui import tema as T

K.encabezado("Inventario", "Lo que hay en la tienda ahora mismo, con alertas de reposición.")
ruta = E.ruta()
cat = E.productos()

if cat.empty:
    K.vacio("Todavía no hay productos", "Agregue el primero en la pestaña Productos.")

activos = cat.loc[cat["activo"] == 1]
valor = float((activos["stock"] * activos["costo"]).sum())
agotados = activos.loc[activos["stock"] <= 0]
bajo_min = activos.loc[(activos["stock_minimo"] > 0) & (activos["stock"] > 0) & (activos["stock"] < activos["stock_minimo"])]
a, b, c, d = st.columns(4)
a.metric("Productos activos", len(activos), border=True, height="stretch")
b.metric("Valor del inventario", T.lps(valor), help="Existencias × costo.", border=True, height="stretch")
c.metric("Agotados", len(agotados), border=True, height="stretch")
d.metric("Bajo el mínimo", len(bajo_min), help="Productos con menos existencia que el mínimo configurado.", border=True, height="stretch")

tab_ex, tab_mov, tab_prod, tab_hist = st.tabs(["Existencias", "Entradas, salidas y conteo", "Productos", "Historial de movimientos"])

with tab_ex:
    if len(activos):
        f1, f2, f3 = st.columns([2, 1.4, 1])
        buscar = f1.text_input("Buscar producto", placeholder="Ej. arroz", key="inv_buscar")
        areas = f2.multiselect("Área", sorted(activos["area"].unique()), format_func=T.area, placeholder="Todas", key="inv_area")
        solo = f3.toggle("Solo con alerta", key="inv_alerta")
        v = activos.copy()
        v["estado"] = "Bien"
        v.loc[(v["stock_minimo"] > 0) & (v["stock"] < v["stock_minimo"]), "estado"] = "Bajo mínimo"
        v.loc[v["stock"] <= 0, "estado"] = "Agotado"
        v["margen_pct"] = (v["precio"] - v["costo"]) / v["precio"].where(v["precio"] > 0)
        v["valor"] = v["stock"] * v["costo"]
        v["area_l"] = v["area"].map(T.area)
        if buscar:
            v = v.loc[v["nombre"].str.contains(buscar, case=False, regex=False)]
        if areas:
            v = v.loc[v["area"].isin(areas)]
        if solo:
            v = v.loc[v["estado"] != "Bien"]
        orden = {"Agotado": 0, "Bajo mínimo": 1, "Bien": 2}
        v = v.sort_values(["estado", "nombre"], key=lambda s: s.map(orden) if s.name == "estado" else s)
        st.dataframe(
            v[["estado", "nombre", "area_l", "stock", "stock_minimo", "precio", "costo", "margen_pct", "valor"]],
            hide_index=True, width="stretch", height=min(560, 38 + 35 * max(1, len(v))),
            column_config={
                "estado": st.column_config.TextColumn("Estado", width="small"),
                "nombre": st.column_config.TextColumn("Producto", width="medium"),
                "area_l": "Área",
                "stock": st.column_config.NumberColumn("Existencia", format="%d"),
                "stock_minimo": st.column_config.NumberColumn("Mínimo", format="%d", help="0 = sin mínimo configurado"),
                "precio": st.column_config.NumberColumn("Precio", format="L. %.2f"),
                "costo": st.column_config.NumberColumn("Costo", format="L. %.2f"),
                "margen_pct": st.column_config.NumberColumn("Margen", format="percent"),
                "valor": st.column_config.NumberColumn("Valor a costo", format="L. %.0f"),
            },
        )
        st.caption("¿No sabe qué mínimo poner? En Predicciones y pedido puede usar el punto de reorden que calcula el modelo como mínimo.")

with tab_mov:
    if len(activos):
        idx = activos.set_index("id")
        tipo = st.segmented_control("¿Qué quiere registrar?", ["Entrada", "Salida", "Conteo físico"], default="Entrada", key="inv_tipo")
        ayuda = {
            "Entrada": "Producto que llega sin ser una compra: devolución de un cliente, regalo del proveedor, traspaso.",
            "Salida": "Producto que sale sin venderse: consumo de la casa, donación. Para vencidos o dañados use Mermas.",
            "Conteo físico": "Cuente lo que hay en el estante y escríbalo: el sistema se iguala y la diferencia queda anotada.",
        }
        if tipo:
            st.caption(ayuda[tipo])
            with st.form("form_ajuste", clear_on_submit=True):
                c1, c2 = st.columns([2, 1])
                pid = c1.selectbox("Producto", idx.index.tolist(), index=None, placeholder="Escriba para buscar…",
                                   format_func=lambda i: f"{idx.loc[i, 'nombre']}  ·  hay {int(idx.loc[i, 'stock'])}")
                if tipo == "Conteo físico":
                    cant = c2.number_input("Cantidad contada", min_value=0, step=1, value=None, placeholder="0")
                else:
                    cant = c2.number_input("Cantidad", min_value=1, step=1, value=1)
                nota = st.text_input("Motivo" if tipo != "Conteo físico" else "Nota (opcional)", max_chars=120,
                                     placeholder="Ej. devolución de Doña Tita" if tipo == "Entrada" else "")
                enviar = st.form_submit_button(f"Registrar {tipo.lower()}", type="primary", icon=":material/check:")
            if enviar:
                if pid is None:
                    st.error("Elija un producto.")
                elif tipo == "Conteo físico":
                    if cant is None:
                        st.error("Escriba la cantidad contada.")
                    else:
                        antes = int(idx.loc[pid, "stock"])
                        dif = int(cant) - antes
                        texto = ("El conteo coincide con el sistema." if dif == 0 else
                                 f"Conteo guardado: {idx.loc[pid, 'nombre']} pasa de {antes} a {int(cant)} ({dif:+d}).")
                        K.ejecutar(O.conteo_fisico, ruta, pid, cant, nota, exito=texto)
                else:
                    K.ejecutar(O.ajustar_stock, ruta, pid, "entrada" if tipo == "Entrada" else "salida", cant, nota,
                               exito=f"{tipo} registrada: {cant} × {idx.loc[pid, 'nombre']}.")

with tab_prod:
    c1, c2 = st.columns(2, gap="large")
    with c1:
        K.seccion("Nuevo producto")
        with st.form("form_nuevo_prod", clear_on_submit=True):
            nombre = st.text_input("Nombre", max_chars=80, placeholder="Ej. Arroz 5 lb")
            area = st.selectbox("Área", A.AREAS, format_func=T.area)
            x1, x2 = st.columns(2)
            costo = x1.number_input("Costo (L.)", min_value=0.0, step=1.0, format="%.2f", help="Lo que le cuesta a usted.")
            precio = x2.number_input("Precio de venta (L.)", min_value=0.0, step=1.0, format="%.2f")
            y1, y2 = st.columns(2)
            inicial = y1.number_input("Existencia inicial", min_value=0, step=1)
            minimo = y2.number_input("Stock mínimo", min_value=0, step=1, help="Avisa cuando la existencia baje de aquí.")
            crear = st.form_submit_button("Guardar producto", type="primary", icon=":material/add:")
        if crear:
            if precio and costo and precio < costo:
                st.warning("Ojo: el precio de venta es menor que el costo. Se guardará de todos modos.")
            K.ejecutar(O.crear_producto, ruta, nombre, area, precio, costo, inicial, minimo, exito=f"Producto «{nombre.strip()}» agregado.")
    with c2:
        K.seccion("Editar producto", "Cambie precio, costo, mínimo o desactive lo que ya no vende.")
        if cat.empty:
            st.caption("No hay productos todavía.")
        else:
            todos = cat.set_index("id")
            pid = st.selectbox("Producto a editar", todos.index.tolist(), index=None, placeholder="Elija…",
                               format_func=lambda i: todos.loc[i, "nombre"] + ("" if todos.loc[i, "activo"] else " (inactivo)"), key="edit_pid")
            if pid is not None:
                p = todos.loc[pid]
                with st.form(f"form_edit_{pid}"):
                    nombre_e = st.text_input("Nombre", value=p["nombre"], max_chars=80)
                    area_e = st.selectbox("Área", A.AREAS, index=A.AREAS.index(p["area"]) if p["area"] in A.AREAS else len(A.AREAS) - 1,
                                          format_func=T.area)
                    x1, x2 = st.columns(2)
                    costo_e = x1.number_input("Costo (L.)", min_value=0.0, value=float(p["costo"]), step=1.0, format="%.2f")
                    precio_e = x2.number_input("Precio de venta (L.)", min_value=0.0, value=float(p["precio"]), step=1.0, format="%.2f")
                    minimo_e = st.number_input("Stock mínimo", min_value=0, value=int(p["stock_minimo"]), step=1)
                    activo_e = st.checkbox("Producto activo (se puede vender)", value=bool(p["activo"]))
                    st.caption(f"Existencia actual: {int(p['stock'])}. Para cambiarla use Entradas, salidas y conteo.")
                    guardar = st.form_submit_button("Guardar cambios", type="primary", icon=":material/save:")
                if guardar:
                    K.ejecutar(O.editar_producto, ruta, pid, nombre_e, area_e, precio_e, costo_e, minimo_e, activo_e,
                               exito=f"Cambios guardados en «{nombre_e.strip()}».")

with tab_hist:
    if cat.empty:
        st.caption("Sin movimientos.")
    else:
        todos = cat.set_index("id")
        pid = st.selectbox("Producto", [None] + todos.index.tolist(), format_func=lambda i: "Todos los productos" if i is None else todos.loc[i, "nombre"],
                           key="kardex_pid")
        k = A.kardex_df(ruta, pid)
        if k.empty:
            K.vacio("Sin movimientos registrados", "Aquí aparecen ventas, compras, mermas, entradas, salidas y conteos.")
        else:
            nombres = {"inicial": "Existencia inicial", "venta": "Venta", "compra": "Compra", "merma": "Merma",
                       "entrada": "Entrada", "salida": "Salida", "conteo": "Conteo físico"}
            k = k.assign(tipo=k["tipo"].map(nombres), fecha_hora=pd.to_datetime(k["fecha_hora"]))
            st.dataframe(
                k[["fecha_hora", "producto", "tipo", "cantidad", "saldo", "nota"]].head(1000),
                hide_index=True, width="stretch", height=480,
                column_config={
                    "fecha_hora": st.column_config.DatetimeColumn("Fecha y hora", format="DD/MM/YYYY hh:mm a"),
                    "producto": "Producto", "tipo": "Movimiento",
                    "cantidad": st.column_config.NumberColumn("Cantidad", format="%+d"),
                    "saldo": st.column_config.NumberColumn("Queda", format="%d", help="Existencia después del movimiento"),
                    "nota": "Nota",
                },
            )
            if E.es_demo():
                st.caption("El historial de 6 meses está guardado como totales diarios; aquí aparece la existencia "
                           "con la que arrancó cada producto y lo que usted registre.")
