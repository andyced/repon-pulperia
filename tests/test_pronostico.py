import numpy as np
import pandas as pd
import pytest

from src import pronostico as P


def sinteticos(productos: int, dias: int, fin: str = "2026-06-30", semilla: int = 0) -> pd.DataFrame:
    """Ventas diarias Poisson con patrón semanal, en el formato del pack (fecha, producto, area, vendidas, se_acabo)."""
    rng = np.random.default_rng(semilla)
    fechas = pd.date_range(end=fin, periods=dias, freq="D")
    base = rng.uniform(1, 12, productos)
    filas = [
        {"fecha": f, "producto": f"Producto {i:03d}", "area": "Otros",
         "vendidas": int(rng.poisson(base[i] * (1.4 if f.day_of_week >= 5 else 1.0))), "se_acabo": 0}
        for f in fechas for i in range(productos)
    ]
    return pd.DataFrame(filas)


@pytest.fixture(scope="module")
def bt(pack):
    return P.backtest(pack["productos"], cortes=4)


def test_censura_sube_demanda(pack):
    dem = P.corregir_censura(pack["productos"])
    cen = dem[dem["censurado"] == 1]
    assert (cen["demanda"] >= cen["vendidas"]).all()
    assert cen["demanda"].mean() > cen["vendidas"].mean()


def test_censura_acerca_a_la_real(pack):
    dem = P.corregir_censura(pack["productos"])
    v = pack["_verdad"]["demanda"].merge(dem, on=["fecha", "producto"])
    c = v[v["censurado_x"] == 1]
    assert (c["demanda"] - c["demanda_real"]).abs().mean() < (c["vendidas_x"] - c["demanda_real"]).abs().mean()


def test_backtest_sin_fuga(bt):
    assert (bt["fecha"] > bt["origen"]).all()
    assert bt["horizonte"].between(1, 7).all()


def test_solo_tres_metodos(bt):
    assert P.MODELOS == ["Promedio 7 días", "Promedio por día de semana", "Gradient Boosting"]
    assert set(bt["modelo"]) == set(P.MODELOS)
    assert bt["pred"].notna().all() and (bt["pred"] >= 0).all()


def test_metodos_comparados_en_las_mismas_filas(bt):
    m = P.metricas(bt)
    assert m["n"].nunique() == 1  # los tres se miden en los mismos días-producto


def test_wape_calculado_a_mano(bt):
    ok = bt.loc[(bt["censurado"] == 0) & (bt["modelo"] == "Promedio 7 días")]
    esperado = (ok["pred"] - ok["vendidas"]).abs().sum() / ok["vendidas"].sum()
    assert P.metricas(bt).loc["Promedio 7 días", "WAPE"] == pytest.approx(esperado)


def test_gbm_le_gana_al_promedio_simple(bt):
    m = P.metricas(bt)
    assert m.loc["Gradient Boosting", "WAPE"] < m.loc["Promedio 7 días", "WAPE"]


def test_eleccion_por_wape_y_prefiere_lo_sencillo():
    filas = []
    for origen in pd.date_range("2026-01-01", periods=3, freq="7D"):
        for d in range(1, 8):
            for prod in range(10):
                for modelo, error in [("Promedio 7 días", 3), ("Promedio por día de semana", 2), ("Gradient Boosting", 1)]:
                    filas.append({"fecha": origen + pd.Timedelta(days=d), "producto": prod, "origen": origen, "modelo": modelo,
                                  "vendidas": 10, "pred": 10 + error, "censurado": 0})
    bt = pd.DataFrame(filas)
    assert P.elegir_modelo(bt, 100)[0] == "Gradient Boosting"  # WAPE 10% contra 20% y 30%
    casi = bt.assign(pred=np.where(bt["modelo"] == "Gradient Boosting", 11.95, bt["pred"]))
    casi.loc[casi["modelo"] == "Promedio por día de semana", "pred"] = 12.0
    assert P.elegir_modelo(casi, 100)[0] == "Promedio por día de semana"  # 0.5 puntos de diferencia: gana el sencillo


def test_sin_validacion_usa_metodo_sencillo():
    vacio = pd.DataFrame()
    assert P.elegir_modelo(vacio, 10)[0] == "Promedio 7 días"
    assert P.elegir_modelo(vacio, 40)[0] == "Promedio por día de semana"
    un_corte = pd.DataFrame({"fecha": [pd.Timestamp("2026-01-02")], "producto": ["a"], "origen": [pd.Timestamp("2026-01-01")],
                             "modelo": ["Gradient Boosting"], "vendidas": [3], "pred": [3.0], "censurado": [0]})
    assert P.elegir_modelo(un_corte, 60)[0] == "Promedio por día de semana"  # 1 corte no basta para comparar


def test_producto_nuevo_con_poco_historial(pack):
    pr = pack["productos"]
    nuevo = pr.loc[pr["fecha"] > pr["fecha"].max() - pd.Timedelta(days=3)].query("producto == 'Arroz 5 lb'")
    pr2 = pd.concat([pr, nuevo.assign(producto="Producto nuevo")], ignore_index=True)
    bt = P.backtest(pr2, cortes=2, n_jobs=1)
    assert bt["pred"].notna().all()
    for modelo in P.MODELOS:
        f = P.pronosticar(pr2, modelo)
        assert f["pred"].notna().all() and "Producto nuevo" in set(f["producto"])


def test_backtest_con_dias_sin_ventas():
    """Un hueco de 16 días sin ventas (tienda cerrada) no debe romper la validación."""
    d = sinteticos(5, 120)
    hueco = (d["fecha"] > d["fecha"].max() - pd.Timedelta(days=17)) & (d["fecha"] < d["fecha"].max())
    d = d.loc[~hueco]
    bt = P.backtest(d, n_jobs=1)
    assert len(bt) and bt["pred"].notna().all()
    assert P.elegir_modelo(bt, d["fecha"].nunique())[0] in P.MODELOS


def test_gbm_con_mas_de_255_productos():
    d = sinteticos(300, 70)
    f = P.pronosticar(d, "Gradient Boosting", 7)
    assert len(f) == 300 * 7 and f["pred"].notna().all() and (f["pred"] >= 0).all()


def test_pronostico_forma(pack):
    f = P.pronosticar(pack["productos"], "Promedio por día de semana", 7)
    assert len(f) == 20 * 7 and (f["pred"] >= 0).all()
    assert f["fecha"].min() > pack["productos"]["fecha"].max()


def test_faltantes_no_se_convierten_en_cero():
    """Días sin información (sin filas, o con actividad pero sin ninguna venta en la tienda) quedan como
    faltantes: no entran a los promedios ni al entrenamiento como demanda cero."""
    d = sinteticos(3, 70)
    ultima = d["fecha"].max()
    sin_filas = ultima - pd.Timedelta(days=10)
    sin_ventas = ultima - pd.Timedelta(days=3)
    d = d.loc[d["fecha"] != sin_filas].copy()
    d.loc[d["fecha"] == sin_ventas, "vendidas"] = 0  # solo hubo, por ejemplo, una compra ese día
    assert sin_ventas not in set(P.dias_con_ventas(d))
    dem = P.corregir_censura(d)
    assert not dem["fecha"].isin([sin_filas, sin_ventas]).any()
    panel = P._panel(dem)
    assert panel.loc[panel["fecha"].isin([sin_filas, sin_ventas]), "demanda"].isna().all()
    # El promedio de 7 días usa los últimos 7 días CON información, no ceros
    destino = pd.DataFrame({"fecha": [ultima + pd.Timedelta(days=1)] * 3, "producto": sorted(dem["producto"].unique())})
    esperado = dem.sort_values("fecha").groupby("producto").tail(7).groupby("producto")["demanda"].mean()
    pred = P._pred_simple(dem, destino, "Promedio 7 días")
    assert pred == pytest.approx(esperado.reindex(destino["producto"]).to_numpy())
    f = P.pronosticar(d, "Gradient Boosting", 7)
    assert f["pred"].notna().all()


def test_sin_ningun_dia_con_ventas():
    d = sinteticos(2, 10).assign(vendidas=0)
    assert P.pronosticar(d, "Promedio 7 días").empty
    assert P.backtest(d).empty
