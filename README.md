# Repon — Pulpería La Esperanza

Sistema de administración y análisis para la Pulpería La Esperanza.
Proyecto de **Ciencia de Datos I** ampliado para **Ciencia de Datos II**: además de registrar el día a día
(ventas, inventario, fiado, compras y mermas), **pronostica** la demanda y la probabilidad de pago y **recomienda**
qué comprar y a quién cobrar.

## Cómo correrlo

```bash
# Windows: doble clic en abrir.bat
# Linux / macOS: ./abrir.sh
```

Los scripts crean un entorno virtual local, instalan `requirements.txt` e inician Streamlit.
La instalación de dependencias requiere conexión a internet; después, la aplicación se ejecuta localmente
en `http://localhost:8501`. No está alojada en internet ni requiere un servicio remoto para su uso normal.
Excel es opcional.

Para instalar y ejecutar manualmente:

```powershell
# Windows
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

```bash
# Linux / macOS
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m streamlit run app.py
```

## Tecnologías

Python, Streamlit, SQLite, pandas, NumPy, Plotly, scikit-learn, SciPy, statsmodels y openpyxl.
Las pruebas automatizadas usan pytest.

## Dos bases de datos

| Base (nombre en la app) | Archivo | Para qué |
|---|---|---|
| **Historial de referencia** | `datos/demo.db` | Los 6 meses generados con datos sintéticos (20 productos y 24 clientes anónimos), para presentar y validar los modelos. Se puede restablecer. |
| **Operación diaria** | `datos/operacion.db` | Los datos reales ingresados desde la app. |

Son dos archivos SQLite distintos: los datos simulados nunca se mezclan con los reales. En una instalación nueva,
la app genera el historial de referencia automáticamente; la base activa se cambia en **Datos y respaldos** y se
recuerda localmente en `datos/ajustes.json`. Las bases, ajustes y respaldos locales están excluidos de Git.
El historial de referencia es sintético; no contiene los datos reales del negocio.

## Páginas

**Negocio**
- **Inicio:** indicadores del día y "Qué hacer hoy" (qué comprar, qué está bajo el stock de seguridad, a quién cobrar, anomalías).
- **Ventas:** registro tipo caja (buscar producto → cantidad → forma de pago), vuelto, venta al fiado con aviso de límite, historial y anulación.
- **Inventario:** existencias con alertas, entradas / salidas / conteo físico, alta y edición de productos (precio, costo, mínimo), historial de movimientos (kardex).
- **Clientes y fiado:** abonos en dos pasos, fiar productos, estado de cuenta, deudas vencidas (> 30 días) y saldos altos, WhatsApp de cobro, fichas de clientes.
- **Compras:** registro por proveedor con costo unitario (actualiza el costo del producto), historial y proveedores. Se puede cargar el pedido sugerido con un clic.
- **Mermas:** registro por motivo (vencido, dañado, perdido…), pérdidas en lempiras, y faltantes detectados por conciliación.

**Análisis**
- **Predicciones y pedido:** por cada producto, demanda estimada, stock actual, stock de seguridad y cantidad a comprar, con una
  frase que explica la recomendación. Los detalles técnicos (método elegido, WAPE, validación) están en una pestaña aparte.
- **Análisis de clientes:** grupos K-Means explicados en lenguaje sencillo, probabilidad de pago (regresión logística, solo si
  hay historial para entrenarla y evaluarla), antigüedad FIFO y prioridad de cobro.
- **Anomalías:** días con venta fuera de lo habitual (z robusto) y diferencias de inventario raras, presentadas como situaciones a revisar.
- **Reportes:** ventas por mes, clasificación ABC/XYZ, **pruebas de hipótesis** y exportación.

**Sistema**
- **Datos y respaldos:** modo de trabajo, respaldo de la base (.db) o en Excel, importación controlada de Excel o de la base anterior, restablecer / borrar.

## Cómo se guardan los datos (SQLite)

Esquema en `src/almacen.py` (versión controlada con `PRAGMA user_version`):

```
productos, clientes, proveedores        catálogos (nombres únicos, sin importar mayúsculas)
ventas ─< venta_detalle >─ productos    cada venta con su detalle; precio y costo del momento
compras ─< compra_detalle >─ productos
mermas                                  cantidad, motivo y costo del momento
movimientos (kardex)                    TODO cambio de existencias: venta, compra, merma, entrada, salida, conteo
fiado                                   cargos (ligados a su venta) y abonos de cada cliente
historial_diario                        días importados (simulación o Excel antiguo)
bitacora                                importaciones y cambios de la base
```

Reglas que hace cumplir `src/operaciones.py`, cada operación en **una sola transacción** (se guarda completa o nada):

- Las existencias nunca quedan negativas; no se vende más de lo que hay.
- Vender descuenta del inventario; comprar suma; registrar una merma descuenta.
- Una venta al fiado crea su cargo en la cuenta del cliente; un abono no puede ser mayor que el saldo.
- Nada se borra: los errores se corrigen **anulando**, y la anulación devuelve el inventario y quita el cargo.
- Las cantidades deben ser enteras y positivas, los montos no negativos y las fechas no pueden estar en el futuro.
- Los errores se muestran en lenguaje sencillo ("No hay suficiente Arroz 5 lb: quedan 3…").

**Cómo lo usan los modelos.** `almacen.pack()` arma el mismo "pack" diario que usaban los análisis del proyecto
(una fila por producto y día con vendidas, existencia al cierre, si se agotó, precio y costo; más compras y fiado):

- días importados → de `historial_diario`;
- días registrados en la app → se derivan de las ventas y del kardex (los días sin ninguna actividad no se inventan);
- si un día está en ambos, mandan las transacciones.

Los modelos se entrenan **solo con días cerrados** (hasta ayer); el día en curso se usa para los indicadores
descriptivos y la existencia actual del catálogo para calcular el pedido.

## Métodos de Ciencia de Datos

**Demanda censurada.** El día que un producto se acaba, lo vendido es menor que la demanda. Se estima con el promedio de
los últimos 8 mismos días de la semana sin agotado.

**Pronóstico** (`src/pronostico.py`): tres métodos, de lo más simple a lo más complejo: promedio de 7 días, promedio
por día de semana y Gradient Boosting (`HistGradientBoostingRegressor`, pérdida Poisson, un modelo global con producto,
día de semana, quincena, feriado, rezagos y medias móviles; con más de 255 productos el producto deja de ser variable
categórica, por el límite de scikit-learn).
**Validación con origen móvil** (8 cortes, 7 días hacia adelante, sin ver el futuro; se omiten cortes cuya semana no tiene
ventas). MAE, RMSE, WAPE y sesgo medidos solo en días sin agotado y sobre exactamente las mismas filas para los tres métodos.
**Elección:** gana el de menor WAPE si hay al menos 2 cortes y 50 días-producto evaluados; si un método más sencillo queda a
1 punto de WAPE o menos, se prefiere el sencillo. Sin validación (menos de 56 días cerrados) se usa el promedio por día de
semana (≥ 28 días) o el de 7 días. Si un método no puede estimar un producto (por ejemplo, uno nuevo), esa fila usa el
promedio de 7 días. Con el historial de referencia: Gradient Boosting 43% de WAPE, promedio por día de semana 45%,
promedio de 7 días 46%.

**Días sin ventas y días sin información.** El historial diario solo tiene filas para días con actividad registrada.
Un producto que no se vendió en un día con ventas vale 0 (hay evidencia). Un día sin registros, o con actividad pero sin
ninguna venta en toda la tienda, es un dato faltante: los promedios usan solo días con información, Gradient Boosting no
entrena con él y la validación no lo evalúa. Nunca se convierte en demanda cero. (Anomalías sí lo muestra para revisión.)

**Umbrales provisionales.** 56 días con ventas para comparar métodos (42 de entrenamiento + 2 cortes de 7 días; no garantiza
precisión), 1 punto de WAPE para preferir el método más sencillo (≈ un error estándar de la diferencia entre cortes en el
historial de referencia), AUC ≥ 0.6 para mostrar la probabilidad de pago (descarta modelos casi al azar; no garantiza
calidad) y k = 3 en K-Means (por interpretabilidad; si un grupo queda con un solo cliente, la app lo advierte). Se revisaron
con datos simulados y deben revisarse con historial real.

**Política de inventario** (`src/inventario.py`): `SS = z·σ·√(L+R)`, `objetivo = demanda(L+R) + SS`,
`comprar = max(0, objetivo − existencia)`, con σ = error del pronóstico de cada producto. Cada recomendación trae una frase
con esos mismos números. El punto de reorden se puede guardar como stock mínimo del producto.

**Clientes** (`src/clientes.py`): antigüedad de deuda con FIFO, K-Means (k = 3, silueta para k = 2…5) y regresión logística
entrenada con fotos semanales (¿abonará ≥ 50% del saldo en 30 días?) validada con corte temporal y 30 días de separación
entre entrenamiento y prueba (AUC 0.92 en el historial de referencia). Si no hay datos para entrenarla y evaluarla, o su AUC
es menor que 0.6, no se muestra ninguna probabilidad: la acción sugerida sale del grupo de K-Means.

**Mermas y anomalías** (`src/mermas.py`): `merma = existencia de ayer + compras − vendidas − existencia contada`;
alertas semanales con mediana + 3·MAD; días atípicos con z-score robusto sobre la venta ajustada por nivel y día de semana.

**Pruebas de hipótesis** (`src/hipotesis.py`, α = 0.05): t de Welch (efecto quincena), U de Mann-Whitney (fin de semana),
Kruskal-Wallis (día de la semana) y Wilcoxon pareado (método elegido vs. promedio de 7 días).

## Estructura

```
app.py                     punto de entrada: tema, base activa y navegación
ui/tema.py                 identidad visual: colores, CSS, estilo de gráficas
ui/comp.py                 componentes: encabezados, avisos, carrito, confirmaciones, manejo de errores
ui/estado.py               modo, base activa y cálculos en caché
ui/paginas/*.py            una página por sección
src/almacen.py             esquema SQLite, lecturas, pack para modelos, importación, respaldos
src/operaciones.py         ventas, compras, mermas, fiado, inventario (con validaciones)
src/pronostico.py          demanda censurada, 3 métodos, backtest, elección por WAPE
src/inventario.py          política de pedido con explicación, ABC/XYZ
src/clientes.py            perfil, FIFO, K-Means, regresión logística, WhatsApp
src/mermas.py              conciliación y días atípicos
src/hipotesis.py           pruebas de hipótesis
src/libro.py               Excel (lectura/escritura) y generador de datos simulados
src/db.py                  historial del proyecto anterior (se conserva por compatibilidad)
notebooks/                 análisis completo con validación contra la verdad simulada
tests/                     pruebas automáticas (pytest)
```

## Pruebas

```bash
pip install -r requirements-dev.txt
pytest -q
```

La suite cubre modelos y análisis, base de datos y operaciones (inventario nunca negativo, anulaciones,
fiado y abonos, importación sin duplicar, que la base demo reproduzca exactamente la simulación) y la interfaz
(páginas en los dos modos y formularios guardando en SQLite, con `streamlit.testing`).

## Migración desde la versión anterior

- `datos/historial.db` (la base que se llenaba con Excel) **no se modifica ni se borra**. Si tenía datos propios, se
  pueden traer en **Datos y respaldos → Importar datos anteriores**, con resumen previo y respaldo automático.
- El Excel sigue funcionando como **importación opcional** y como formato de exportación, pero ya no es necesario.

## Limitaciones

- Los datos del historial de referencia son simulados; con datos reales hay que volver a validar los modelos (la app lo hace sola
  al acumular 56 días cerrados).
- La corrección de demanda censurada se queda corta (los días de agotado suelen ser de demanda alta).
- Un día con actividad pero sin ninguna venta no permite distinguir entre "no se vendió nada" y "no se anotaron las ventas": se trata como faltante.
- Con los tickets que ahora se registran se podría agregar análisis de canasta (reglas de asociación).
