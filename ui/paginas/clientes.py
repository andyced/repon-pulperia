"""Clientes y fiado: saldos, abonos, fiar productos, estado de cuenta y fichas."""

import pandas as pd
import streamlit as st

from src import almacen as A
from src import clientes as C
from src import operaciones as O
from ui import comp as K
from ui import estado as E
from ui import tema as T

PLAZO = 30  # días: una deuda con cargos más viejos que esto se considera vencida

K.encabezado("Clientes y fiado", "Quién debe, cuánto y desde cuándo. Registre abonos en dos pasos.")
ruta = E.ruta()
cli = E.clientes()
fiado = E.pack_completo()["fiado"]

perfil = C.perfil_clientes(fiado, al=pd.Timestamp.today().normalize()) if len(fiado) and not E.es_demo() else C.perfil_clientes(fiado)
info = perfil.set_index("cliente")[["deuda_mas_vieja", "dias_sin_abono", "Más de 60 días"]] if len(perfil) else pd.DataFrame()
con_saldo = cli.loc[cli["saldo"] > 0.005].copy()
if len(con_saldo):
    con_saldo = con_saldo.join(info, on="nombre")
    con_saldo["deuda_mas_vieja"] = con_saldo["deuda_mas_vieja"].fillna(0)
    p75 = con_saldo["saldo"].quantile(0.75)
    con_saldo["vencida"] = con_saldo["deuda_mas_vieja"] > PLAZO
    con_saldo["alto"] = (con_saldo["limite"].notna() & (con_saldo["saldo"] > con_saldo["limite"])) | (con_saldo["saldo"] >= p75)
    con_saldo["estado"] = "Al corriente"
    con_saldo.loc[con_saldo["alto"], "estado"] = "Saldo alto"
    con_saldo.loc[con_saldo["vencida"], "estado"] = "Vencida"
    con_saldo.loc[con_saldo["vencida"] & con_saldo["alto"], "estado"] = "Vencida y alta"

a, b, c, d = st.columns(4)
a.metric("Cartera total", T.lps(con_saldo["saldo"].sum() if len(con_saldo) else 0), border=True, height="stretch")
b.metric("Clientes que deben", len(con_saldo), border=True, height="stretch")
c.metric(f"Con deuda vencida (+{PLAZO} días)", int(con_saldo["vencida"].sum()) if len(con_saldo) else 0, border=True, height="stretch")
d.metric("Deuda de más de 60 días", T.lps(con_saldo["Más de 60 días"].sum() if len(con_saldo) and "Más de 60 días" in con_saldo else 0), border=True, height="stretch")

tab_cobro, tab_fiar, tab_cuenta, tab_cli = st.tabs(["Cobros y abonos", "Fiar productos", "Estado de cuenta", "Clientes"])

with tab_cobro:
    izq, der = st.columns([1, 1.6], gap="large")
    with izq:
        K.seccion("Registrar abono")
        deudores = cli.loc[cli["saldo"] > 0.005].set_index("id")
        if deudores.empty:
            K.vacio("Nadie debe", "No hay saldos pendientes.")
        else:
            with st.form("form_abono", clear_on_submit=True):
                cid = st.selectbox("Cliente", deudores.index.tolist(), index=None, placeholder="Escriba para buscar…",
                                   format_func=lambda i: f"{deudores.loc[i, 'nombre']}  ·  debe {T.lps(deudores.loc[i, 'saldo'], 2)}")
                monto = st.number_input("Monto del abono (L.)", min_value=0.0, step=10.0, format="%.2f", value=None, placeholder="0.00")
                todo = st.checkbox("Paga todo lo que debe")
                nota = st.text_input("Nota (opcional)", max_chars=120)
                enviar = st.form_submit_button("Registrar abono", type="primary", icon=":material/payments:")
            if enviar:
                if cid is None:
                    st.error("Elija el cliente.")
                else:
                    m = float(deudores.loc[cid, "saldo"]) if todo else monto
                    if not m:
                        st.error("Escriba el monto del abono.")
                    else:
                        K.ejecutar(O.registrar_abono, ruta, cid, m, nota,
                                   exito=f"Abono de {T.lps(m, 2)} registrado a {deudores.loc[cid, 'nombre']}. Le queda debiendo L. {{res:,.2f}}.")
    with der:
        K.seccion("Saldos pendientes", f"«Vencida» = tiene compras de hace más de {PLAZO} días sin pagar. «Saldo alto» = pasa su límite o está entre los que más deben.")
        if len(con_saldo):
            con_saldo["whatsapp"] = [C.link_whatsapp(t, n, s) for t, n, s in zip(con_saldo["telefono"], con_saldo["nombre"], con_saldo["saldo"])]
            orden = {"Vencida y alta": 0, "Vencida": 1, "Saldo alto": 2, "Al corriente": 3}
            vista = con_saldo.sort_values(["estado", "saldo"], key=lambda s: s.map(orden) if s.name == "estado" else -s)
            st.dataframe(
                vista[["estado", "nombre", "saldo", "limite", "deuda_mas_vieja", "dias_sin_abono", "whatsapp"]]
                .assign(limite=vista["limite"].map(lambda v: "Sin límite" if pd.isna(v) else T.lps(v))),
                hide_index=True, width="stretch", height=min(520, 38 + 35 * len(vista)),
                column_config={
                    "estado": "Estado", "nombre": "Cliente",
                    "saldo": st.column_config.NumberColumn("Debe", format="L. %.2f"),
                    "limite": st.column_config.TextColumn("Límite"),
                    "deuda_mas_vieja": st.column_config.NumberColumn("Más vieja (días)", format="%d", help="Días desde la compra fiada más antigua que sigue sin pagar."),
                    "dias_sin_abono": st.column_config.NumberColumn("Sin abonar (días)", format="%d"),
                    "whatsapp": st.column_config.LinkColumn("Recordar", display_text="WhatsApp"),
                },
            )
            st.page_link("ui/paginas/analisis_clientes.py", label="Ver probabilidad de pago y segmentos", icon=":material/manage_accounts:")

with tab_fiar:
    K.seccion("Fiar productos", "Es una venta al fiado: descuenta del inventario y se suma a la cuenta del cliente.")
    activos_c = cli.loc[cli["activo"] == 1].set_index("id")
    if activos_c.empty:
        K.vacio("No hay clientes", "Agregue el cliente en la pestaña Clientes.")
    else:
        cid = st.selectbox("Cliente", activos_c.index.tolist(), index=None, placeholder="Escriba para buscar…",
                           format_func=lambda i: f"{activos_c.loc[i, 'nombre']}  ·  debe {T.lps(activos_c.loc[i, 'saldo'])}", key="fiar_cli")
        items = K.carrito("fiado", E.productos())
        total = sum(i["cantidad"] * i["precio"] for i in items)
        if cid is not None and items:
            c = activos_c.loc[cid]
            nuevo = c["saldo"] + total
            if pd.notna(c["limite"]) and nuevo > c["limite"]:
                st.warning(f"Con esto {c['nombre']} quedaría debiendo {T.lps(nuevo)}, más que su límite de {T.lps(c['limite'])}.", icon=":material/warning:")
            st.markdown(f"**Total a fiar: {T.lps(total, 2)}** · quedará debiendo {T.lps(nuevo, 2)}")
        fh = K.fecha_hora("fiar_fecha")
        if st.button("Registrar fiado", type="primary", disabled=not (items and cid is not None), icon=":material/check:"):
            def _fiar():
                vid = O.registrar_venta(ruta, [(i["id"], i["cantidad"]) for i in items], "Fiado", cid, fh)
                K.vaciar_carrito("fiado")
                return vid
            K.ejecutar(_fiar, exito=f"Fiado registrado por {T.lps(total, 2)} (venta N.º {{res}}).")

with tab_cuenta:
    if cli.empty:
        K.vacio("No hay clientes registrados")
    else:
        todos = cli.set_index("id")
        cid = st.selectbox("Cliente", todos.index.tolist(), index=None, placeholder="Escriba para buscar…",
                           format_func=lambda i: todos.loc[i, "nombre"], key="cuenta_cli")
        if cid is not None:
            c = todos.loc[cid]
            ec = A.estado_cuenta(ruta, cid)
            x, y, z, w = st.columns(4)
            x.metric("Debe", T.lps(c["saldo"], 2), border=True, height="stretch")
            y.metric("Total fiado", T.lps(c["cargos"]), border=True, height="stretch")
            z.metric("Total abonado", T.lps(c["abonos"]), border=True, height="stretch")
            w.metric("Último abono", pd.Timestamp(c["ultimo_abono"]).strftime("%d/%m/%Y") if pd.notna(c["ultimo_abono"]) else "Nunca", border=True, height="stretch")
            if ec.empty:
                st.caption("Sin movimientos.")
            else:
                vista = ec.assign(fecha_hora=pd.to_datetime(ec["fecha_hora"]),
                                  cargo=ec["monto"].where(ec["tipo"] == "Fiado"), abono=ec["monto"].where(ec["tipo"] == "Abono"),
                                  estado=ec["anulado"].map({0: "", 1: "Anulado"}))
                st.dataframe(
                    vista[["fecha_hora", "tipo", "producto", "cargo", "abono", "saldo", "estado", "nota"]],
                    hide_index=True, width="stretch", height=min(460, 38 + 35 * len(vista)),
                    column_config={
                        "fecha_hora": st.column_config.DatetimeColumn("Fecha", format="DD/MM/YYYY hh:mm a"),
                        "tipo": "Tipo", "producto": "Detalle",
                        "cargo": st.column_config.NumberColumn("Fiado", format="L. %.2f"),
                        "abono": st.column_config.NumberColumn("Abono", format="L. %.2f"),
                        "saldo": st.column_config.NumberColumn("Saldo", format="L. %.2f"),
                        "estado": "Estado", "nota": "Nota",
                    },
                )
                abonos = ec.loc[(ec["tipo"] == "Abono") & (ec["anulado"] == 0)].set_index("id")
                with st.expander("Anular un abono mal registrado"):
                    if abonos.empty:
                        st.caption("No hay abonos para anular.")
                    else:
                        fid = st.selectbox("Abono", abonos.index.tolist(), index=None, placeholder="Elija…",
                                           format_func=lambda i: f"{abonos.loc[i, 'fecha_hora'][:16]} · {T.lps(abonos.loc[i, 'monto'], 2)}")
                        ok = st.checkbox("Confirmo que quiero anular este abono", key="anular_abono_ok")
                        if st.button("Anular abono", disabled=fid is None or not ok, icon=":material/block:"):
                            K.ejecutar(O.anular_movimiento_fiado, ruta, fid, exito="Abono anulado; el saldo se recalculó.")

with tab_cli:
    c1, c2 = st.columns(2, gap="large")
    with c1:
        K.seccion("Nuevo cliente")
        with st.form("form_nuevo_cli", clear_on_submit=True):
            nombre = st.text_input("Nombre", max_chars=80)
            x1, x2 = st.columns(2)
            tel = x1.text_input("Teléfono", max_chars=20, placeholder="9876-5432")
            barrio = x2.text_input("Barrio o colonia", max_chars=60)
            limite = st.number_input("Límite de crédito (L.)", min_value=0.0, step=50.0, value=None, placeholder="Sin límite",
                                     help="Opcional. La app avisa cuando una venta al fiado lo pasa.")
            crear = st.form_submit_button("Guardar cliente", type="primary", icon=":material/person_add:")
        if crear:
            K.ejecutar(O.crear_cliente, ruta, nombre, tel, barrio, limite, exito=f"Cliente «{nombre.strip()}» agregado.")
    with c2:
        K.seccion("Editar cliente")
        if cli.empty:
            st.caption("No hay clientes todavía.")
        else:
            todos = cli.set_index("id")
            cid = st.selectbox("Cliente a editar", todos.index.tolist(), index=None, placeholder="Elija…",
                               format_func=lambda i: todos.loc[i, "nombre"] + ("" if todos.loc[i, "activo"] else " (inactivo)"), key="edit_cli")
            if cid is not None:
                c = todos.loc[cid]
                with st.form(f"form_edit_cli_{cid}"):
                    nombre_e = st.text_input("Nombre", value=c["nombre"], max_chars=80)
                    x1, x2 = st.columns(2)
                    tel_e = x1.text_input("Teléfono", value=c["telefono"], max_chars=20)
                    barrio_e = x2.text_input("Barrio o colonia", value=c["barrio"], max_chars=60)
                    limite_e = st.number_input("Límite de crédito (L.)", min_value=0.0, step=50.0,
                                               value=float(c["limite"]) if pd.notna(c["limite"]) else None, placeholder="Sin límite")
                    activo_e = st.checkbox("Cliente activo", value=bool(c["activo"]))
                    guardar = st.form_submit_button("Guardar cambios", type="primary", icon=":material/save:")
                if guardar:
                    K.ejecutar(O.editar_cliente, ruta, cid, nombre_e, tel_e, barrio_e, limite_e, activo_e, exito="Cambios guardados.")
    K.seccion("Todos los clientes")
    if len(cli):
        st.dataframe(
            cli[["nombre", "telefono", "barrio", "limite", "saldo", "activo"]].assign(
                activo=cli["activo"].astype(bool),
                limite=cli["limite"].map(lambda v: "Sin límite" if pd.isna(v) else T.lps(v))),
            hide_index=True, width="stretch", height=min(420, 38 + 35 * len(cli)),
            column_config={"nombre": "Cliente", "telefono": "Teléfono", "barrio": "Barrio",
                           "limite": st.column_config.TextColumn("Límite"),
                           "saldo": st.column_config.NumberColumn("Debe", format="L. %.2f"),
                           "activo": st.column_config.CheckboxColumn("Activo")},
        )
