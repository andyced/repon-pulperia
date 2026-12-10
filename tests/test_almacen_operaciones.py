from datetime import datetime, timedelta

import pandas as pd
import pytest

from src import almacen as A
from src import operaciones as O
from src.operaciones import ErrorNegocio


@pytest.fixture
def ruta(tmp_path):
    r = tmp_path / "op.db"
    A.asegurar(r)
    return r


@pytest.fixture
def tienda(ruta):
    arroz = O.crear_producto(ruta, "Arroz 5 lb", "Cocina", 72, 58, stock_inicial=10, stock_minimo=4)
    agua = O.crear_producto(ruta, "Agua 600 ml", "Bebidas", 12, 7, stock_inicial=24)
    ana = O.crear_cliente(ruta, "Cliente prueba", "0000-0000", "Sector 1", limite=500)
    return ruta, arroz, agua, ana


def stock(ruta, pid):
    return int(A.leer(ruta, "SELECT stock FROM productos WHERE id = ?", (pid,))["stock"].iloc[0])


def test_esquema_y_version(ruta):
    assert A.leer(ruta, "PRAGMA user_version").iloc[0, 0] == A.VERSION_ESQUEMA
    assert A.esta_vacia(ruta)


def test_producto_duplicado_y_validaciones(tienda):
    ruta, *_ = tienda
    with pytest.raises(ErrorNegocio, match="Ya existe"):
        O.crear_producto(ruta, "arroz 5 LB", "Cocina", 70, 50)
    with pytest.raises(ErrorNegocio):
        O.crear_producto(ruta, "Pan", "Panaderia", -5, 2)
    with pytest.raises(ErrorNegocio):
        O.crear_producto(ruta, "   ", "Panaderia", 5, 2)


def test_venta_descuenta_inventario_y_kardex(tienda):
    ruta, arroz, agua, _ = tienda
    vid = O.registrar_venta(ruta, [(arroz, 2), (agua, 3), (arroz, 1)], "Efectivo")
    assert stock(ruta, arroz) == 7 and stock(ruta, agua) == 21
    v = A.leer(ruta, "SELECT total FROM ventas WHERE id = ?", (vid,))
    assert v["total"].iloc[0] == 3 * 72 + 3 * 12
    k = A.kardex_df(ruta, arroz)
    assert k["saldo"].iloc[0] == 7  # el kardex cuadra con la ficha del producto


def test_no_vende_mas_de_lo_que_hay(tienda):
    ruta, arroz, *_ = tienda
    with pytest.raises(ErrorNegocio, match="No hay suficiente"):
        O.registrar_venta(ruta, [(arroz, 11)], "Efectivo")
    assert stock(ruta, arroz) == 10  # nada quedó a medias
    assert A.leer(ruta, "SELECT COUNT(*) AS n FROM ventas")["n"].iloc[0] == 0


def test_fiado_y_abonos(tienda):
    ruta, arroz, agua, ana = tienda
    with pytest.raises(ErrorNegocio, match="cliente"):
        O.registrar_venta(ruta, [(arroz, 1)], "Fiado")
    O.registrar_venta(ruta, [(arroz, 2)], "Fiado", cliente_id=ana)
    assert O.saldo_cliente(ruta, ana) == 144
    with pytest.raises(ErrorNegocio, match="mayor que lo que debe"):
        O.registrar_abono(ruta, ana, 200)
    assert O.registrar_abono(ruta, ana, 100) == 44
    cli = A.clientes_df(ruta).set_index("id")
    assert cli.loc[ana, "saldo"] == 44
    ec = A.estado_cuenta(ruta, ana)
    assert ec["saldo"].iloc[0] == 44


def test_anular_venta_revierte_todo(tienda):
    ruta, arroz, _, ana = tienda
    vid = O.registrar_venta(ruta, [(arroz, 3)], "Fiado", cliente_id=ana)
    O.anular_venta(ruta, vid)
    assert stock(ruta, arroz) == 10 and O.saldo_cliente(ruta, ana) == 0
    with pytest.raises(ErrorNegocio, match="ya estaba anulada"):
        O.anular_venta(ruta, vid)


def test_compra_suma_y_actualiza_costo(tienda):
    ruta, arroz, agua, _ = tienda
    prov = O.crear_proveedor(ruta, "Distribuidora Atlántida")
    cid = O.registrar_compra(ruta, [(arroz, 12, 60), (agua, 24, 7)], prov)
    assert stock(ruta, arroz) == 22 and stock(ruta, agua) == 48
    assert A.leer(ruta, "SELECT costo FROM productos WHERE id = ?", (arroz,))["costo"].iloc[0] == 60
    O.registrar_venta(ruta, [(arroz, 20)], "Efectivo")
    with pytest.raises(ErrorNegocio, match="No se puede anular"):
        O.anular_compra(ruta, cid)  # ya se vendió lo comprado
    assert stock(ruta, arroz) == 2


def test_merma_y_ajustes(tienda):
    ruta, arroz, agua, _ = tienda
    mid = O.registrar_merma(ruta, agua, 4, "Vencido", "Se pasó la fecha")
    assert stock(ruta, agua) == 20
    assert A.mermas_df(ruta)["valor"].iloc[0] == 4 * 7
    O.anular_merma(ruta, mid)
    assert stock(ruta, agua) == 24
    O.ajustar_stock(ruta, arroz, "entrada", 5, "Devolución de cliente")
    O.ajustar_stock(ruta, arroz, "salida", 2, "Consumo de la casa")
    assert stock(ruta, arroz) == 13
    assert O.conteo_fisico(ruta, arroz, 11) == -2 and stock(ruta, arroz) == 11
    with pytest.raises(ErrorNegocio):
        O.ajustar_stock(ruta, arroz, "salida", 50, "Error")


def test_fecha_futura_rechazada(tienda):
    ruta, arroz, *_ = tienda
    with pytest.raises(ErrorNegocio, match="futuro"):
        O.registrar_venta(ruta, [(arroz, 1)], "Efectivo", fecha_hora=datetime.now() + timedelta(days=2))


def test_pack_desde_transacciones(tienda):
    ruta, arroz, agua, ana = tienda
    ayer = datetime.now() - timedelta(days=1)
    O.registrar_venta(ruta, [(arroz, 4)], "Efectivo", fecha_hora=ayer)
    O.registrar_venta(ruta, [(arroz, 6)], "Fiado", cliente_id=ana)
    p = A.pack(ruta)
    prod = p["productos"]
    assert set(prod["producto"]) == {"Arroz 5 lb", "Agua 600 ml"}
    a = prod.loc[prod["producto"] == "Arroz 5 lb"].sort_values("fecha")
    assert a["vendidas"].tolist() == [4, 6]
    assert a["stock"].tolist() == [6, 0] and a["se_acabo"].tolist() == [0, 1]
    assert len(p["fiado"]) == 1
    # "hasta" deja fuera el día en curso
    assert A.pack(ruta, hasta=datetime.now().strftime("%Y-%m-%d"))["productos"]["fecha"].nunique() == 1


def test_importar_sin_duplicar_y_demo_igual_a_simulacion(pack, tmp_path):
    ruta = tmp_path / "demo.db"
    A.crear_demo(ruta)
    p = A.pack(ruta)
    assert len(p["productos"]) == len(pack["productos"])
    pd.testing.assert_frame_equal(
        p["productos"][["fecha", "producto", "vendidas", "stock", "se_acabo"]].reset_index(drop=True),
        pack["productos"][["fecha", "producto", "vendidas", "stock", "se_acabo"]].reset_index(drop=True),
        check_dtype=False,
    )
    assert len(p["compras"]) == len(pack["compras"]) and len(p["fiado"]) == len(pack["fiado"])
    # Importar otra vez lo mismo no duplica nada
    sin_verdad = {k: v for k, v in pack.items() if not k.startswith("_")}
    res = A.importar_pack(ruta, sin_verdad)
    assert res["fiado"] == 0 and res["productos_nuevos"] == 0
    p2 = A.pack(ruta)
    assert len(p2["productos"]) == len(p["productos"]) and len(p2["fiado"]) == len(p["fiado"])
    assert len(p2["compras"]) == len(p["compras"])
    # El stock actual del catálogo es el del último día simulado
    cat = A.productos_df(ruta).set_index("nombre")["stock"]
    ult = pack["productos"].loc[pack["productos"]["fecha"] == pack["productos"]["fecha"].max()].set_index("producto")["stock"]
    assert (cat.reindex(ult.index) == ult).all()


def test_venta_en_demo_se_suma_al_historial(tmp_path):
    ruta = tmp_path / "demo.db"
    A.crear_demo(ruta)
    antes = A.pack(ruta)["productos"]
    pid = int(A.productos_df(ruta).set_index("nombre").loc["Pan (bolsa)", "id"])
    O.registrar_venta(ruta, [(pid, 1)], "Efectivo")
    despues = A.pack(ruta)["productos"]
    assert despues["fecha"].nunique() == antes["fecha"].nunique() + 1
    assert len(despues) == len(antes) + 20


def test_respaldo_y_borrado(tienda):
    ruta, *_ = tienda
    copia = A.borrar_base(ruta)
    assert copia.exists() and not ruta.exists()
    assert A.conteos(copia)["productos"] == 2


def test_dias_sin_actividad_no_se_inventan(tienda):
    """Un día sin ningún registro no aparece en el historial; un producto sin venta en un día con ventas vale 0."""
    ruta, arroz, agua, _ana = tienda
    O.registrar_venta(ruta, [(arroz, 2), (agua, 1)], "Efectivo", fecha_hora="2026-11-02 10:00")
    O.registrar_venta(ruta, [(arroz, 3)], "Efectivo", fecha_hora="2026-11-03 10:00")
    O.registrar_venta(ruta, [(arroz, 1)], "Efectivo", fecha_hora="2026-11-05 10:00")  # el 04/11 no tiene registros
    pr = A.pack(ruta)["productos"]
    fechas = set(pr["fecha"].dt.strftime("%Y-%m-%d"))
    assert "2026-11-04" not in fechas
    agua_03 = pr.loc[(pr["producto"] == "Agua 600 ml") & (pr["fecha"] == "2026-11-03"), "vendidas"]
    assert agua_03.tolist() == [0]
