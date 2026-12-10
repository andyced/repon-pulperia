"""Componentes de interfaz reutilizables."""

from __future__ import annotations

import html
import traceback
from datetime import datetime, time

import pandas as pd
import streamlit as st

from src.operaciones import ErrorNegocio

from .tema import lps


def _e(t) -> str:
    return html.escape(str(t))


def encabezado(titulo: str, subtitulo: str = "") -> None:
    st.title(titulo, anchor=False)
    if subtitulo:
        st.caption(subtitulo)
    mostrar_flash()


def seccion(titulo: str, ayuda: str = "") -> None:
    detalle = f"<div class='d'>{_e(ayuda)}</div>" if ayuda else ""
    st.markdown(f"<div class='seccion'><div class='t'>{_e(titulo)}</div>{detalle}</div>", unsafe_allow_html=True)


def aviso(nivel: str, etiqueta: str, titulo: str, detalle: str = "") -> None:
    """nivel: critico | atencion | bien | info. El texto siempre acompaña al color."""
    st.markdown(
        f"""<div class="aviso {nivel}"><span class="tag">{_e(etiqueta)}</span>
        <div class="cuerpo"><div class="t">{_e(titulo)}</div>{f'<div class="d">{_e(detalle)}</div>' if detalle else ''}</div></div>""",
        unsafe_allow_html=True,
    )


def vacio(titulo: str, detalle: str = "", progreso: float | None = None) -> None:
    barra = f"<div class='barra-progreso'><div style='width:{100 * max(0, min(1, progreso)):.0f}%'></div></div>" if progreso is not None else ""
    st.markdown(f"<div class='vacio'><div class='t'>{_e(titulo)}</div><div class='d'>{_e(detalle)}</div>{barra}</div>",
                unsafe_allow_html=True)


def sin_historial(prod: pd.DataFrame, minimo: int = 1, que: str = "este análisis") -> bool:
    """Muestra un estado vacío amable si no hay suficientes días registrados."""
    dias = prod["fecha"].nunique() if len(prod) else 0
    if dias >= minimo:
        return False
    if dias == 0:
        vacio("Todavía no hay ventas registradas",
              "Registre ventas en la página Ventas (o importe su historial en Datos y respaldos) y aquí aparecerán los resultados.")
    else:
        vacio(f"Faltan {minimo - dias} días de registros para {que}",
              f"Lleva {dias} de {minimo} días cerrados. Mientras tanto la app usa métodos más simples.", dias / minimo)
    return True


# ------------------------------------------------------------------ confirmaciones


def flash(mensaje: str) -> None:
    st.session_state["_flash"] = mensaje


def mostrar_flash() -> None:
    msg = st.session_state.pop("_flash", None)
    if msg:
        st.success(msg, icon=":material/check_circle:")


def ejecutar(fn, *args, exito: str | None = None, recargar: bool = True, **kwargs):
    """Corre una operación, explica el error en lenguaje sencillo y confirma si salió bien."""
    try:
        res = fn(*args, **kwargs)
    except ErrorNegocio as e:
        st.error(str(e), icon=":material/error:")
        return None
    except Exception as e:  # noqa: BLE001
        st.error("No se pudo guardar por un problema inesperado. No se guardó nada a medias; intente de nuevo.", icon=":material/error:")
        with st.expander("Detalle técnico"):
            st.code("".join(traceback.format_exception(e))[-2000:])
        return None
    if exito:
        texto = exito.format(res=res) if "{res" in exito else exito
        flash(texto)
        st.toast(texto, icon=":material/check_circle:")
    if recargar:
        st.rerun()
    return res


def fecha_hora(clave: str, etiqueta: str = "Fecha y hora") -> datetime | None:
    """Por defecto 'ahora'. Se puede cambiar para registrar algo que pasó antes."""
    otra = st.toggle("Registrar con otra fecha", key=f"{clave}_otra", help="Úselo si la operación ocurrió antes y la está anotando tarde.")
    if not otra:
        return None
    c1, c2 = st.columns(2)
    d = c1.date_input(etiqueta, value=datetime.now().date(), max_value=datetime.now().date(), key=f"{clave}_d", format="DD/MM/YYYY")
    t = c2.time_input("Hora", value=time(12, 0), key=f"{clave}_t", step=900)
    return datetime.combine(d, t)


# ------------------------------------------------------------------ carrito (ventas, fiado y compras)


def _nombre_producto(r) -> str:
    return f"{r['nombre']}  ·  {lps(r['precio'])}  ·  quedan {int(r['stock'])}"


def carrito(clave: str, cat: pd.DataFrame, compra: bool = False) -> list[dict]:
    """Lista de productos con cantidades. En compras también se edita el costo unitario."""
    k = f"carrito_{clave}"
    st.session_state.setdefault(k, [])
    activos = cat.loc[cat["activo"] == 1].set_index("id")
    if activos.empty:
        vacio("No hay productos activos", "Agregue productos en la página Inventario.")
        return []
    with st.form(f"form_{clave}", clear_on_submit=True, border=False):
        cols = st.columns([2.3, 0.9, 1.1, 1.2] if compra else [3.2, 1, 1], vertical_alignment="bottom")
        pid = cols[0].selectbox("Producto", activos.index.tolist(), index=None, placeholder="Escriba para buscar…",
                                format_func=lambda i: _nombre_producto(activos.loc[i]), key=f"{clave}_pid")
        cant = cols[1].number_input("Cantidad", min_value=1, value=1, step=1, key=f"{clave}_cant")
        costo = None
        if compra:
            costo = cols[2].number_input("Costo c/u (L.)", min_value=0.0, value=None, step=1.0, format="%.2f", help="Costo unitario. Vacío = se usa el costo actual.",
                                         placeholder="El actual", key=f"{clave}_costo")
        agregar = cols[-1].form_submit_button("Agregar", type="secondary", width="stretch", icon=":material/add:")
    if agregar:
        if pid is None:
            st.warning("Elija un producto de la lista.")
        else:
            p = activos.loc[pid]
            items = st.session_state[k]
            previo = next((i for i in items if i["id"] == pid), None)
            if previo:
                previo["cantidad"] += int(cant)
                if costo is not None:
                    previo["costo"] = float(costo)
            else:
                items.append({"id": int(pid), "nombre": p["nombre"], "cantidad": int(cant), "precio": float(p["precio"]),
                              "costo": float(costo) if costo is not None else float(p["costo"]), "stock": int(p["stock"])})
    items = st.session_state[k]
    if not items:
        st.markdown("<p class='nota'>Todavía no hay productos en la lista.</p>", unsafe_allow_html=True)
        return []
    vista = pd.DataFrame(items)
    precio_col = "costo" if compra else "precio"
    vista["subtotal"] = vista["cantidad"] * vista[precio_col]
    columnas = ["nombre", "cantidad", precio_col, "subtotal"] + ([] if compra else ["stock"])
    editado = st.data_editor(
        vista[columnas],
        hide_index=True, width="stretch", key=f"{clave}_editor_{len(items)}_{sum(i['cantidad'] for i in items)}",
        disabled=["nombre", "subtotal", "stock"] + ([] if compra else ["precio"]),
        column_config={
            "nombre": st.column_config.TextColumn("Producto", width="large"),
            "cantidad": st.column_config.NumberColumn("Cantidad", min_value=0, step=1, help="Ponga 0 para quitar el producto"),
            "precio": st.column_config.NumberColumn("Precio", format="L. %.2f"),
            "costo": st.column_config.NumberColumn("Costo unitario", format="L. %.2f", min_value=0.0),
            "subtotal": st.column_config.NumberColumn("Subtotal", format="L. %.2f"),
            "stock": st.column_config.NumberColumn("Existencia", help="Lo que hay ahora en la tienda"),
        },
    )
    nuevos = []
    for item, (_, fila) in zip(items, editado.iterrows()):
        c = int(fila["cantidad"] or 0)
        if c > 0:
            item["cantidad"] = c
            if compra:
                item["costo"] = float(fila["costo"] or 0)
            nuevos.append(item)
    if len(nuevos) != len(items):
        st.session_state[k] = nuevos
        st.rerun()
    if not compra:
        faltan = [i for i in nuevos if i["cantidad"] > i["stock"]]
        for i in faltan:
            st.warning(f"De {i['nombre']} solo quedan {i['stock']}.", icon=":material/inventory_2:")
    return nuevos


def vaciar_carrito(clave: str) -> None:
    st.session_state[f"carrito_{clave}"] = []
