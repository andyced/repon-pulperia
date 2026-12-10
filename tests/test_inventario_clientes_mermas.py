import pandas as pd

from src import clientes as C
from src import inventario as I
from src import mermas as M
from src import pronostico as P


def test_politica_pedido(pack):
    pr = pack["productos"]
    f = P.pronosticar(pr, "Promedio por día de semana")
    sigma = pd.Series(2.0, index=pr["producto"].unique())
    ped = I.politica_pedido(pr, f, sigma, 0.95, 1, 2)
    assert (ped["traer"] >= 0).all()
    assert (ped["objetivo"] >= ped["stock_seguridad"]).all()
    assert ((ped["stock"] + ped["traer"]) >= ped["objetivo"]).all()


def test_mas_servicio_mas_stock(pack):
    pr = pack["productos"]
    f = P.pronosticar(pr, "Promedio 7 días")
    sigma = pd.Series(2.0, index=pr["producto"].unique())
    bajo = I.politica_pedido(pr, f, sigma, 0.80)["stock_seguridad"].sum()
    alto = I.politica_pedido(pr, f, sigma, 0.99)["stock_seguridad"].sum()
    assert alto > bajo


def test_abc_suma_100(pack):
    seg = I.abc_xyz(pack["productos"])
    assert abs(seg["participacion"].sum() - 1) < 1e-9
    assert set(seg["ABC"]) <= set("ABC") and set(seg["XYZ"]) <= set("XYZ")


def test_pedido_nunca_negativo_y_explicacion_cuadra(pack):
    pr = pack["productos"]
    f = P.pronosticar(pr, "Promedio por día de semana")
    sigma = pd.Series(2.0, index=pr["producto"].unique())
    stock = pd.Series(0, index=pr["producto"].unique())
    stock.iloc[:10] = 500  # la mitad con mucho stock: no hace falta comprar
    ped = I.politica_pedido(pr, f, sigma, 0.90, 1, 2, stock_actual=stock)
    assert (ped["traer"] >= 0).all()
    compra = ped.loc[ped["traer"] > 0]
    assert len(compra) and len(compra) < len(ped)
    # Comprar = demanda estimada + stock de seguridad − stock actual (los mismos números que dice la explicación)
    assert (compra["demanda_uds"] + compra["stock_seguridad"] - compra["stock"] == compra["traer"]).all()
    for r in compra.itertuples():
        assert r.motivo.startswith(f"Se recomienda comprar {r.traer} unidad")
        assert f"{r.stock_seguridad} unidad" in r.motivo
        assert r.motivo_corto == f"{r.demanda_uds} + {r.stock_seguridad} − {r.stock} = {r.traer}"
    assert ped.loc[ped["traer"] == 0, "motivo"].str.startswith("No hace falta comprar").all()
    assert (ped.loc[ped["traer"] == 0, "motivo_corto"] == "Alcanza").all()


def test_segmentos_recuperan_perfiles(pack):
    tab, _ = C.tabla_cobro(pack["fiado"])
    t = tab.merge(pack["_verdad"]["perfiles"], on="cliente")
    aciertos = ((t["perfil"] == "puntual") & (t["segmento"] == "Paga bien")).sum() + (
        (t["perfil"] == "moroso") & (t["segmento"] == "Requiere seguimiento")).sum()
    total = ((t["perfil"] == "puntual") | (t["perfil"] == "moroso")).sum()
    assert aciertos / total >= 0.8


def test_modelo_pago_mejor_que_azar(pack):
    m = C.modelo_pago(pack["fiado"])
    assert m["ok"] and m["auc"] > 0.7
    # Entre entrenamiento y prueba hay 30 días: ninguna etiqueta de entrenamiento mira el periodo de prueba
    assert m["n_train"] + m["n_test"] < m["n"]


def test_sin_historial_no_inventa_probabilidad(pack):
    """Con pocas semanas de fiado no se entrena la regresión logística ni se muestra una probabilidad inventada."""
    f = pack["fiado"]
    poco = f.loc[f["fecha"] <= f["fecha"].min() + pd.Timedelta(days=45)]
    m = C.modelo_pago(poco)
    assert not m["ok"] and "historial" in m["motivo"]
    tab, info = C.tabla_cobro(poco)
    assert info["fuente"] in {"segmentos", "regla"}
    assert tab["prob_pago"].isna().all() and tab["puntaje"].isna().all()
    assert set(tab["accion"]) <= {"Al día", "Puede seguir fiando", "Recordar cobro", "Cobrar ya / solo contado"}
    assert (tab["limite_sugerido"] >= 0).all()


def test_fifo():
    car = pd.DataFrame({"fecha": pd.to_datetime(["2026-01-01", "2026-01-10"]), "monto": [100.0, 50.0]})
    abiertos = C._fifo(car, 120.0, pd.Timestamp("2026-01-20"))
    assert len(abiertos) == 1 and abiertos.iloc[0]["pendiente"] == 30 and abiertos.iloc[0]["edad"] == 10


def test_whatsapp():
    url = C.link_whatsapp("0000-0000", "Cliente prueba", 150)
    assert url.startswith("https://wa.me/50400000000?text=")


def test_mermas_cuadran_con_la_verdad(pack):
    conc = M.conciliar(pack["productos"], pack["compras"])
    v = pack["_verdad"]["demanda"].merge(conc, on=["fecha", "producto"])
    assert (v["merma"] == v["merma_real"]).all()


def test_alerta_del_faltante(pack):
    alertas = M.alertas_mermas(M.conciliar(pack["productos"], pack["compras"]))
    assert "Aceite 750 ml" in set(alertas["producto"])


def test_atipicos_detecta_eventos(pack):
    at = M.dias_atipicos(pack["productos"])
    raros = set(at.loc[at["atipico"] == 1, "fecha"])
    assert set(pack["_verdad"]["eventos"].keys()) <= raros


def test_db_sin_duplicar(pack, tmp_path):
    from src import db

    ruta = tmp_path / "h.db"
    sin_verdad = {k: v for k, v in pack.items() if not k.startswith("_")}
    db.guardar(sin_verdad, ruta)
    otra = db.guardar(sin_verdad, ruta)
    assert len(otra["productos"]) == len(pack["productos"])
    assert len(otra["fiado"]) == len(pack["fiado"])


def test_grupo_de_un_cliente_se_detecta(pack):
    """Con la plantilla los tres grupos tienen varios clientes; si uno quedara con un solo cliente se informa."""
    _seg, info = C.segmentar(C.perfil_clientes(pack["fiado"]))
    assert info["grupo_minimo"] >= C.MIN_CLIENTES_K
