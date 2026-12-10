"""Estado de la app: modo de trabajo, base activa y cálculos en caché.

Los cálculos pesados se guardan en caché por contenido. Los modelos se entrenan solo con días
COMPLETOS (hasta ayer), así que registrar ventas durante el día no obliga a re-entrenar.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

from src import almacen as A
from src import clientes as C
from src import inventario as I
from src import pronostico as P

MIN_DIAS_MODELOS = 56


# ------------------------------------------------------------------ modo y base


def modo() -> str:
    if "modo" not in st.session_state:
        st.session_state.modo = A.leer_modo()
    return st.session_state.modo


def ruta() -> Path:
    return A.ruta_modo(modo())


def cambiar_modo(nuevo: str) -> None:
    A.guardar_modo(nuevo)
    st.session_state.modo = nuevo
    for k in [k for k in st.session_state if str(k).startswith("carrito_")]:
        del st.session_state[k]
    preparar_base()


def preparar_base() -> None:
    """La primera vez que se usa el historial de referencia se construye demo.db."""
    r = ruta()
    if modo() == "demo" and (not r.exists() or A.esta_vacia(r)):
        with st.spinner("Preparando los datos (solo la primera vez)…"):
            A.crear_demo(r)
    else:
        A.asegurar(r)


def es_demo() -> bool:
    return modo() == "demo"


# ------------------------------------------------------------------ datos


@st.cache_data(show_spinner=False, max_entries=8)
def _pack(ruta_txt: str, huella: tuple, hasta: str | None) -> dict:
    return A.pack(Path(ruta_txt), hasta=hasta)


def hoy() -> str:
    return date.today().isoformat()


def pack_completo() -> dict:
    """Todo lo registrado, incluido el día en curso (para indicadores descriptivos)."""
    r = ruta()
    return _pack(str(r), A.huella(r), None)


def pack_modelos() -> dict:
    """Solo días cerrados (para entrenar y validar modelos)."""
    r = ruta()
    return _pack(str(r), A.huella(r), hoy())


def productos() -> pd.DataFrame:
    return A.productos_df(ruta())


def clientes() -> pd.DataFrame:
    return A.clientes_df(ruta())


def stock_actual() -> pd.Series:
    cat = productos()
    return cat.set_index("nombre")["stock"]


# ------------------------------------------------------------------ modelos en caché


@st.cache_data(show_spinner="Probando los 3 métodos con el historial (la primera vez tarda unos segundos)…", persist="disk", max_entries=4)
def c_backtest(prod: pd.DataFrame, modelos: tuple = tuple(P.MODELOS)) -> pd.DataFrame:
    # `modelos` forma parte de la clave de la caché: si cambian los métodos, no se reutiliza un resultado viejo guardado en disco.
    return P.backtest(prod, modelos=list(modelos))


@st.cache_data(show_spinner="Calculando el pronóstico…", max_entries=16)
def c_pronostico(prod: pd.DataFrame, modelo: str, horizonte: int = 7) -> pd.DataFrame:
    return P.pronosticar(prod, modelo, horizonte)


@st.cache_data(show_spinner="Midiendo qué variables pesan más…", max_entries=4)
def c_importancia(prod: pd.DataFrame) -> pd.DataFrame:
    return P.importancia_gbm(prod)


@st.cache_data(show_spinner="Analizando a los clientes…", max_entries=4)
def c_cobro(fiado: pd.DataFrame):
    tab, info = C.tabla_cobro(fiado)
    mod = {k: v for k, v in info.get("modelo", {}).items() if k != "modelo"}
    return tab, {"silueta": info.get("silueta", {}), "modelo": mod, "fuente": info.get("fuente", "regla"),
                 "grupo_minimo": info.get("grupo_minimo")}


def suficiente_historia(prod: pd.DataFrame) -> bool:
    """Habilita la comparación de métodos. No garantiza precisión: solo que haya cortes suficientes para medirla."""
    return len(P.dias_con_ventas(prod)) >= MIN_DIAS_MODELOS


def eleccion(prod: pd.DataFrame) -> tuple[str, str, pd.Series, pd.DataFrame]:
    """(método, motivo, σ del error por producto, backtest). La regla de elección vive en `P.elegir_modelo`."""
    dias = len(P.dias_con_ventas(prod))
    bt = c_backtest(prod) if suficiente_historia(prod) else pd.DataFrame()
    modelo, motivo = P.elegir_modelo(bt, dias)
    if len(bt) and modelo in set(bt["modelo"]):
        sigma = P.error_por_producto(bt, modelo)
    else:  # sin validación: σ = variabilidad diaria de la demanda de cada producto
        sigma = P.corregir_censura(prod).groupby("producto")["demanda"].std().fillna(1.0)
    return modelo, motivo, sigma, bt


def modelo_y_sigma(prod: pd.DataFrame):
    """Método elegido, σ del error por producto y backtest (vacío si no hubo validación)."""
    modelo, _motivo, sigma, bt = eleccion(prod)
    return modelo, sigma, bt


def pedido_sugerido(prod: pd.DataFrame, nivel=0.90, L=1, R=2):
    """Pronóstico + política de inventario, con la existencia ACTUAL del catálogo."""
    modelo, sigma, bt = modelo_y_sigma(prod)
    pron = c_pronostico(prod, modelo, max(7, L + R))
    ped = I.politica_pedido(prod, pron, sigma, nivel, L, R, stock_actual=stock_actual())
    return ped, modelo, pron, bt


# ------------------------------------------------------------------ descargas en caché


@st.cache_data(show_spinner=False, max_entries=4)
def _excel(ruta_txt: str, huella: tuple) -> bytes:
    from src.libro import escribir_libro

    return escribir_libro(A.pack(Path(ruta_txt)))


def excel_completo() -> bytes:
    r = ruta()
    return _excel(str(r), A.huella(r))


@st.cache_data(show_spinner=False)
def excel_plantilla() -> bytes:
    from src.libro import escribir_libro, plantilla_ejemplo

    return escribir_libro(plantilla_ejemplo())


@st.cache_data(show_spinner=False, max_entries=8)
def excel_pedido(ped: pd.DataFrame) -> bytes:
    from src.libro import COLS_PEDIDOS, pack_vacio, escribir_libro

    return escribir_libro({**pack_vacio(), "pedidos": ped.rename(columns={"demanda_periodo": "demanda"}).reindex(columns=COLS_PEDIDOS)})
