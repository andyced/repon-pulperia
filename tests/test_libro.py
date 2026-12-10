from io import BytesIO

import pandas as pd

from src.libro import escribir_libro, es_quincena, leer_libro, normalizar_fiado, normalizar_productos


def test_plantilla_tamano(pack):
    assert pack["productos"]["fecha"].nunique() == 182
    assert pack["productos"]["producto"].nunique() == 20
    assert len(pack["compras"]) > 0 and len(pack["fiado"]) > 0


def test_excel_ida_y_vuelta(pack):
    leido = leer_libro(BytesIO(escribir_libro(pack)))
    assert len(leido["productos"]) == len(pack["productos"])
    assert len(leido["compras"]) == len(pack["compras"])
    assert len(leido["fiado"]) == len(pack["fiado"])


def test_excel_solo_productos(pack):
    """Un Excel viejo (proyecto I) sin hoja Compras debe seguir funcionando."""
    buf = BytesIO()
    with pd.ExcelWriter(buf) as xw:
        pack["productos"].head(40).to_excel(xw, sheet_name="Productos", index=False)
    leido = leer_libro(BytesIO(buf.getvalue()))
    assert leido["compras"].empty and len(leido["productos"]) == 40


def test_alias_y_duplicados():
    df = pd.DataFrame({"Dia": ["2026-01-01", "2026-01-01"], "Item": ["Pan", "Pan"], "Unidades": [3, 2],
                       "Inventario": [5, 4], "Price": [10, 10], "Cost": [6, 6]})
    out = normalizar_productos(df)
    assert len(out) == 1 and out.loc[0, "vendidas"] == 5 and out.loc[0, "stock"] == 4


def test_fiado_monto_calculado():
    df = pd.DataFrame({"fecha": ["2026-01-02"], "cliente": ["Ana"], "cantidad": [2], "precio": [15], "tipo": ["cargo"]})
    out = normalizar_fiado(df)
    assert out.loc[0, "monto"] == 30 and out.loc[0, "tipo"] == "Fiado"


def test_quincena():
    q = es_quincena(pd.to_datetime(["2026-11-15", "2026-11-30", "2026-12-01", "2026-11-08"]))
    assert q.tolist() == [1, 1, 1, 0]
