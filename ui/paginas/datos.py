"""Datos y respaldos: modo de trabajo, importaciones controladas, respaldos y mantenimiento."""

from datetime import datetime

import pandas as pd
import streamlit as st

from src import almacen as A
from src import negocio as N
from src.libro import leer_libro
from ui import comp as K
from ui import estado as E
from ui import tema as T

K.encabezado("Datos y respaldos", "Dónde se guarda la información, cómo respaldarla y cómo traer datos anteriores.")
ruta = E.ruta()

# ------------------------------------------------------------------ modo
K.seccion("Base de datos activa", "Cada base es un archivo independiente; la información de una nunca se mezcla con la otra.")
c1, c2 = st.columns(2, gap="large")
for col, clave, texto in [
    (c1, "demo", "Seis meses de historial de 20 productos y 24 clientes, con quincenas, feriados y apagones. "
     "Sirve para analizar tendencias y validar los modelos."),
    (c2, "operacion", "Registro del día a día: ventas, compras, inventario, fiado y mermas que se anotan en la app."),
]:
    titulo = A.MODOS[clave]
    with col.container(border=True, height="stretch"):
        activo = E.modo() == clave
        st.markdown(f"**{titulo}**" + ("  :green-badge[En uso]" if activo else ""))
        st.markdown(f"<p class='nota'>{texto}</p>", unsafe_allow_html=True)
        n = A.conteos(A.ruta_modo(clave)) if A.ruta_modo(clave).exists() else None
        st.caption("Sin datos todavía." if not n else
                   f"{n['productos']} productos · {n['clientes']} clientes · {n['ventas']} ventas registradas · {n['historial_diario']:,} renglones de historial")
        if not activo and st.button(f"Usar {titulo.lower()}", key=f"modo_{clave}", type="primary", icon=":material/swap_horiz:"):
            E.cambiar_modo(clave)
            K.flash(f"Ahora está usando: {titulo.lower()}.")
            st.rerun()

st.caption(f"Archivo en uso: `{ruta}` (SQLite).")

tab_resp, tab_imp, tab_mant = st.tabs(["Respaldos", "Importar datos anteriores", "Mantenimiento"])

with tab_resp:
    st.markdown("La información se guarda sola en la computadora cada vez que registra algo. "
                "Aun así, descargue un respaldo de vez en cuando (por ejemplo, cada semana) y guárdelo en una memoria USB o en la nube.")
    x1, x2 = st.columns(2)
    if ruta.exists():
        x1.download_button("Descargar respaldo de la base (.db)", A.bytes_base(ruta), width="stretch",
                           file_name=f"Repon_{N.ARCHIVO}_{ruta.stem}_{datetime.now():%Y%m%d_%H%M}.db", icon=":material/backup:")
    x2.download_button("Descargar todo en Excel", E.excel_completo(), width="stretch",
                       file_name=f"Repon_{N.ARCHIVO}_{datetime.now():%Y%m%d}.xlsx", icon=":material/table_view:")
    st.caption("Para restaurar un respaldo .db: cierre la app y copie el archivo sobre "
               f"`datos/{E.modo()}.db` (guarde antes una copia del actual). Los respaldos automáticos quedan en `datos/respaldos/`.")
    bit = A.bitacora_df(ruta)
    if len(bit):
        with st.expander("Bitácora de importaciones y cambios de la base"):
            st.dataframe(bit, hide_index=True, width="stretch",
                         column_config={"fecha_hora": "Fecha", "accion": "Acción", "detalle": "Detalle"})

with tab_imp:
    st.markdown("La app ya **no necesita Excel** para funcionar. Esta sección es solo para traer, una vez, información que "
                f"ya tenía. Los datos se agregan a la base activa (**{A.MODOS[E.modo()].lower()}**) sin duplicar: si un día ya existe, se actualiza.")
    K.seccion("Desde un archivo Excel", "Hojas: Productos (obligatoria), Compras y Fiado (opcionales). Antes de guardar verá un resumen.")
    archivo = st.file_uploader("Archivo Excel (.xlsx)", type=["xlsx"], key="imp_xlsx")
    if archivo is not None:
        try:
            nuevo = leer_libro(archivo)
        except Exception as e:  # noqa: BLE001
            st.error(f"No se pudo leer el archivo: {e}")
            nuevo = None
        if nuevo is not None:
            r = A.resumen_pack(nuevo)
            st.info(f"El archivo trae **{r['dias']} días** ({r['desde']:%d/%m/%Y} al {r['hasta']:%d/%m/%Y}) de **{r['productos']} productos**, "
                    f"{r['compras']} renglones de compras y {r['fiado']} movimientos de fiado de {r['clientes']} clientes.", icon=":material/description:")
            ok = st.checkbox("Revisé el resumen y quiero agregar estos datos", key="imp_ok")
            if st.button("Importar a la base", type="primary", disabled=not ok, icon=":material/upload:"):
                def _importar():
                    A.respaldar(ruta, "antes_de_importar")
                    return A.importar_pack(ruta, nuevo, etiqueta=f"Excel {archivo.name}")
                K.ejecutar(_importar, exito="Importación terminada: {res[dias]} días, {res[productos_nuevos]} productos nuevos, "
                                            "{res[fiado]} movimientos de fiado nuevos. Se guardó un respaldo previo.")
    st.download_button("Descargar plantilla de Excel con datos de ejemplo", E.excel_plantilla(),
                       file_name=f"Plantilla_{N.ARCHIVO}.xlsx", icon=":material/download:")

    legado = A.leer_legado()
    if legado is not None:
        K.seccion("Desde la base del proyecto anterior", f"Se encontró `{A.ruta_legado()}`. No se modifica; solo se lee.")
        r = A.resumen_pack(legado)
        st.markdown(f"<p class='nota'>Contiene {r['dias']} días ({r['desde']:%d/%m/%Y} al {r['hasta']:%d/%m/%Y}), {r['productos']} productos, "
                    f"{r['compras']} compras y {r['fiado']} movimientos de fiado.</p>", unsafe_allow_html=True)
        ok2 = st.checkbox(f"Quiero agregar estos datos a la base activa ({A.MODOS[E.modo()].lower()})", key="leg_ok")
        if st.button("Importar base anterior", disabled=not ok2, icon=":material/history:"):
            def _legado():
                A.respaldar(ruta, "antes_de_importar")
                return A.importar_pack(ruta, legado, etiqueta="historial.db del proyecto anterior")
            K.ejecutar(_legado, exito="Base anterior importada: {res[dias]} días y {res[fiado]} movimientos de fiado nuevos.")

with tab_mant:
    if E.es_demo():
        K.seccion("Restablecer el historial de referencia", "Vuelve al historial original de 6 meses y quita lo que se haya registrado en esta base.")
        ok = st.checkbox("Entiendo que se perderán los registros hechos en esta base", key="reset_demo_ok")
        if st.button("Restablecer historial", disabled=not ok, icon=":material/restart_alt:"):
            def _reset():
                A.respaldar(ruta, "antes_de_restablecer")
                A.crear_demo(ruta)
                st.cache_data.clear()
            K.ejecutar(_reset, exito="Historial de referencia restablecido. Se guardó un respaldo previo.")
    else:
        K.seccion("Borrar todos los datos de operación diaria", "Úselo solo si quiere empezar de cero. Antes se guarda un respaldo automático.")
        texto = st.text_input("Para confirmar escriba BORRAR", key="borrar_txt")
        if st.button("Borrar datos de operación", disabled=texto.strip().upper() != "BORRAR", icon=":material/delete_forever:"):
            def _borrar():
                copia = A.borrar_base(ruta)
                A.asegurar(ruta)
                st.cache_data.clear()
                return copia
            K.ejecutar(_borrar, exito="Datos borrados. Respaldo guardado en {res}.")
    K.seccion("Contenido de la base activa")
    n = A.conteos(ruta)
    st.dataframe(pd.DataFrame({"Tabla": list(n.keys()), "Registros": list(n.values())}), hide_index=True, width=420)
    st.caption(f"Versión del esquema: {A.VERSION_ESQUEMA}. Moneda: lempiras (L.).  {T.fecha_larga(datetime.now())}.")
