from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from src import almacen as A
from src import operaciones as O

APP = str(Path(__file__).resolve().parent.parent / "app.py")
PAGINAS = ["inicio", "ventas", "inventario", "clientes", "compras", "mermas", "predicciones",
           "analisis_clientes", "anomalias", "reportes", "datos"]


@pytest.fixture
def datos(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "DIR_DATOS", tmp_path)
    return tmp_path


def abrir(pagina: str | None = None, modo: str = "demo") -> AppTest:
    at = AppTest.from_file(APP, default_timeout=300)
    at.session_state["modo"] = modo
    at.run()
    if pagina:
        at.switch_page(f"ui/paginas/{pagina}.py")
        at.run()
    return at


def sin_errores(at: AppTest):
    assert not at.exception, [e.message for e in at.exception]
    assert not at.error, [e.value for e in at.error]


@pytest.fixture(scope="module")
def demo_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("demo")
    A.crear_demo(d / "demo.db")
    return d


@pytest.mark.parametrize("pagina", PAGINAS)
def test_paginas_demo(pagina, demo_dir, monkeypatch):
    monkeypatch.setattr(A, "DIR_DATOS", demo_dir)
    at = abrir(pagina, "demo")
    sin_errores(at)


@pytest.mark.parametrize("pagina", PAGINAS)
def test_paginas_operacion_vacia(pagina, datos):
    """Sin ningún dato, cada página debe explicar qué falta en vez de fallar."""
    at = abrir(pagina, "operacion")
    sin_errores(at)


def test_inicio_demo_muestra_recomendaciones(demo_dir, monkeypatch):
    monkeypatch.setattr(A, "DIR_DATOS", demo_dir)
    at = abrir("inicio", "demo")
    textos = " ".join(m.value for m in at.markdown)
    assert "Se recomienda comprar" in textos
    assert "seguimiento de cobro" in textos
    assert {m.label for m in at.metric} >= {"Venta de mañana", "Fiado pendiente"}


def test_flujo_operacion_por_formularios(datos):
    ruta = A.ruta_modo("operacion")
    A.asegurar(ruta)

    # 1. Alta de producto desde Inventario
    at = abrir("inventario", "operacion")
    form = at.tabs[2]
    form.text_input[0].input("Arroz 5 lb")
    form.number_input[0].set_value(58.0)
    form.number_input[1].set_value(72.0)
    form.number_input[2].set_value(10)
    form.button[0].click()
    at.run()
    sin_errores(at)
    cat = A.productos_df(ruta)
    assert cat["nombre"].tolist() == ["Arroz 5 lb"] and cat["stock"].iloc[0] == 10
    pid = int(cat["id"].iloc[0])

    # 2. Venta al contado desde Ventas
    at = abrir("ventas", "operacion")
    at.selectbox(key="venta_pid").set_value(pid)
    at.number_input(key="venta_cant").set_value(3)
    at.button[0].click()  # Agregar
    at.run()
    sin_errores(at)
    registrar = next(b for b in at.button if b.label == "Registrar venta")
    registrar.click()
    at.run()
    sin_errores(at)
    assert A.productos_df(ruta)["stock"].iloc[0] == 7
    assert any("Venta registrada" in s.value for s in at.success)

    # 3. Cliente, fiado y abono
    cid = O.crear_cliente(ruta, "Cliente prueba", "0000-0000")
    O.registrar_venta(ruta, [(pid, 2)], "Fiado", cid)
    at = abrir("clientes", "operacion")
    sin_errores(at)
    t = at.tabs[0]
    t.selectbox[0].set_value(cid)
    t.number_input[0].set_value(100.0)
    t.button[0].click()
    at.run()
    sin_errores(at)
    assert O.saldo_cliente(ruta, cid) == 44

    # 4. Un abono mayor a la deuda se rechaza con un mensaje claro
    at = abrir("clientes", "operacion")
    t = at.tabs[0]
    t.selectbox[0].set_value(cid)
    t.number_input[0].set_value(500.0)
    t.button[0].click()
    at.run()
    assert any("mayor que lo que debe" in e.value for e in at.error)
    assert O.saldo_cliente(ruta, cid) == 44

    # 5. Merma desde su formulario
    at = abrir("mermas", "operacion")
    t = at.tabs[0]
    t.selectbox[0].set_value(pid)
    t.number_input[0].set_value(1)
    t.selectbox[1].set_value("Dañado")
    t.button[0].click()
    at.run()
    sin_errores(at)
    assert A.productos_df(ruta)["stock"].iloc[0] == 4  # 10 − 3 − 2 − 1
