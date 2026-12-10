from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

from .almacen import AREAS, FMT, METODOS_PAGO, MOTIVOS_MERMA, ahora, transaccion


class ErrorNegocio(ValueError):
    """Error de datos explicado para la persona que usa la app."""


# ------------------------------------------------------------------ utilidades


def _fecha(fecha_hora: datetime | str | None) -> str:
    if fecha_hora is None:
        return ahora()
    if isinstance(fecha_hora, datetime):
        f = fecha_hora
    else:
        try:
            f = datetime.fromisoformat(str(fecha_hora))
        except ValueError as e:
            raise ErrorNegocio("La fecha no es válida.") from e
    if f > datetime.now().replace(microsecond=0) and (f - datetime.now()).total_seconds() > 60:
        raise ErrorNegocio("La fecha no puede estar en el futuro.")
    return f.strftime(FMT)


def _texto(valor, campo: str, obligatorio: bool = True, largo: int = 80) -> str:
    t = " ".join(str(valor or "").split())
    if obligatorio and not t:
        raise ErrorNegocio(f"Escriba {campo}.")
    if len(t) > largo:
        raise ErrorNegocio(f"{campo.capitalize()} es demasiado largo (máximo {largo} letras).")
    return t


def _entero(valor, campo: str, minimo: int = 1) -> int:
    try:
        f = float(valor)
    except (TypeError, ValueError) as e:
        raise ErrorNegocio(f"{campo} debe ser un número.") from e
    if f != int(f):
        raise ErrorNegocio(f"{campo} debe ser un número entero.")
    if f < minimo:
        raise ErrorNegocio(f"{campo} debe ser {'mayor que cero' if minimo == 1 else f'al menos {minimo}'}.")
    return int(f)


def _dinero(valor, campo: str, cero: bool = True) -> float:
    try:
        f = round(float(valor), 2)
    except (TypeError, ValueError) as e:
        raise ErrorNegocio(f"{campo} debe ser una cantidad en lempiras.") from e
    if f < 0 or (not cero and f == 0):
        raise ErrorNegocio(f"{campo} debe ser {'cero o más' if cero else 'mayor que cero'}.")
    return f


def _producto(con, pid: int) -> sqlite3.Row:
    fila = con.execute("SELECT * FROM productos WHERE id = ?", (int(pid),)).fetchone()
    if fila is None:
        raise ErrorNegocio("Ese producto no existe.")
    return fila


def _mover(con, pid: int, tipo: str, cantidad: int, fecha: str, ref_tipo=None, ref_id=None, nota: str = "") -> None:
    """Único punto que cambia existencias."""
    prod = _producto(con, pid)
    nuevo = prod["stock"] + cantidad
    if nuevo < 0:
        raise ErrorNegocio(
            f"No hay suficiente {prod['nombre']}: quedan {prod['stock']} y se necesitan {-cantidad}. "
            "Si en realidad hay más, registre una entrada o un conteo físico en Inventario."
        )
    con.execute("UPDATE productos SET stock = ? WHERE id = ?", (nuevo, pid))
    con.execute(
        "INSERT INTO movimientos (fecha_hora, producto_id, tipo, cantidad, ref_tipo, ref_id, nota) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (fecha, pid, tipo, int(cantidad), ref_tipo, ref_id, nota),
    )


def _revertir(con, ref_tipo: str, ref_id: int) -> None:
    """Deshace los movimientos de una operación (se usa al anular)."""
    for m in con.execute("SELECT id, producto_id, cantidad FROM movimientos WHERE ref_tipo = ? AND ref_id = ?", (ref_tipo, ref_id)).fetchall():
        prod = _producto(con, m["producto_id"])
        nuevo = prod["stock"] - m["cantidad"]
        if nuevo < 0:
            raise ErrorNegocio(
                f"No se puede anular: ya se vendió parte de {prod['nombre']} y el inventario quedaría en {nuevo}. "
                "Registre primero un conteo físico de ese producto."
            )
        con.execute("UPDATE productos SET stock = ? WHERE id = ?", (nuevo, m["producto_id"]))
        con.execute("DELETE FROM movimientos WHERE id = ?", (m["id"],))


def _unico(e: sqlite3.IntegrityError, que: str, nombre: str):
    if "UNIQUE" in str(e):
        raise ErrorNegocio(f"Ya existe {que} con el nombre «{nombre}».") from e
    raise ErrorNegocio(f"No se pudo guardar {que}: revise los datos.") from e


def _items(items) -> list[tuple[int, int]]:
    """Junta renglones repetidos del mismo producto."""
    juntos: dict[int, int] = {}
    for pid, cant in items:
        juntos[int(pid)] = juntos.get(int(pid), 0) + _entero(cant, "La cantidad")
    if not juntos:
        raise ErrorNegocio("Agregue al menos un producto.")
    return list(juntos.items())


# ------------------------------------------------------------------ productos


def crear_producto(ruta: Path, nombre, area, precio, costo, stock_inicial=0, stock_minimo=0) -> int:
    nombre = _texto(nombre, "el nombre del producto")
    area = area if area in AREAS else "Otros"
    precio, costo = _dinero(precio, "El precio de venta"), _dinero(costo, "El costo")
    stock_inicial = _entero(stock_inicial, "La existencia inicial", 0)
    stock_minimo = _entero(stock_minimo, "El stock mínimo", 0)
    try:
        with transaccion(ruta) as con:
            fecha = ahora()
            pid = con.execute(
                "INSERT INTO productos (nombre, area, precio, costo, stock, stock_minimo, creado) VALUES (?, ?, ?, ?, 0, ?, ?)",
                (nombre, area, precio, costo, stock_minimo, fecha),
            ).lastrowid
            if stock_inicial:
                _mover(con, pid, "inicial", stock_inicial, fecha, "producto", pid, "Existencia inicial")
            return pid
    except sqlite3.IntegrityError as e:
        _unico(e, "un producto", nombre)


def editar_producto(ruta: Path, pid: int, nombre, area, precio, costo, stock_minimo, activo=True) -> None:
    nombre = _texto(nombre, "el nombre del producto")
    area = area if area in AREAS else "Otros"
    precio, costo = _dinero(precio, "El precio de venta"), _dinero(costo, "El costo")
    stock_minimo = _entero(stock_minimo, "El stock mínimo", 0)
    try:
        with transaccion(ruta) as con:
            _producto(con, pid)
            con.execute(
                "UPDATE productos SET nombre = ?, area = ?, precio = ?, costo = ?, stock_minimo = ?, activo = ? WHERE id = ?",
                (nombre, area, precio, costo, stock_minimo, int(bool(activo)), int(pid)),
            )
    except sqlite3.IntegrityError as e:
        _unico(e, "un producto", nombre)


def fijar_minimos(ruta: Path, minimos: dict[int, int]) -> int:
    with transaccion(ruta) as con:
        for pid, m in minimos.items():
            con.execute("UPDATE productos SET stock_minimo = ? WHERE id = ?", (max(0, int(m)), int(pid)))
    return len(minimos)


def ajustar_stock(ruta: Path, pid: int, tipo: str, cantidad, nota="", fecha_hora=None) -> None:
    """Entrada (devolución, regalo, traspaso) o salida (consumo, donación) que no es venta, compra ni merma."""
    if tipo not in ("entrada", "salida"):
        raise ErrorNegocio("Tipo de movimiento no válido.")
    cant = _entero(cantidad, "La cantidad")
    nota = _texto(nota, "el motivo", obligatorio=True, largo=120)
    with transaccion(ruta) as con:
        _mover(con, pid, tipo, cant if tipo == "entrada" else -cant, _fecha(fecha_hora), "ajuste", None, nota)


def conteo_fisico(ruta: Path, pid: int, contado, nota="") -> int:
    """Iguala el sistema a lo que se contó en el estante. Devuelve la diferencia (contado − sistema)."""
    contado = _entero(contado, "La cantidad contada", 0)
    with transaccion(ruta) as con:
        prod = _producto(con, pid)
        dif = contado - prod["stock"]
        if dif:
            _mover(con, pid, "conteo", dif, ahora(), "conteo", None, _texto(nota, "nota", False, 120) or "Conteo físico")
        return dif


# ------------------------------------------------------------------ clientes y proveedores


def crear_cliente(ruta: Path, nombre, telefono="", barrio="", limite=None) -> int:
    nombre = _texto(nombre, "el nombre del cliente")
    limite = None if limite in (None, "", 0) else _dinero(limite, "El límite de crédito")
    try:
        with transaccion(ruta) as con:
            return con.execute(
                "INSERT INTO clientes (nombre, telefono, barrio, limite, creado) VALUES (?, ?, ?, ?, ?)",
                (nombre, _texto(telefono, "el teléfono", False, 20), _texto(barrio, "el barrio", False, 60), limite, ahora()),
            ).lastrowid
    except sqlite3.IntegrityError as e:
        _unico(e, "un cliente", nombre)


def editar_cliente(ruta: Path, cid: int, nombre, telefono="", barrio="", limite=None, activo=True) -> None:
    nombre = _texto(nombre, "el nombre del cliente")
    limite = None if limite in (None, "", 0) else _dinero(limite, "El límite de crédito")
    try:
        with transaccion(ruta) as con:
            con.execute(
                "UPDATE clientes SET nombre = ?, telefono = ?, barrio = ?, limite = ?, activo = ? WHERE id = ?",
                (nombre, _texto(telefono, "el teléfono", False, 20), _texto(barrio, "el barrio", False, 60), limite, int(bool(activo)), int(cid)),
            )
    except sqlite3.IntegrityError as e:
        _unico(e, "un cliente", nombre)


def crear_proveedor(ruta: Path, nombre, telefono="") -> int:
    nombre = _texto(nombre, "el nombre del proveedor")
    try:
        with transaccion(ruta) as con:
            return con.execute("INSERT INTO proveedores (nombre, telefono, creado) VALUES (?, ?, ?)",
                               (nombre, _texto(telefono, "el teléfono", False, 20), ahora())).lastrowid
    except sqlite3.IntegrityError as e:
        _unico(e, "un proveedor", nombre)


def editar_proveedor(ruta: Path, prid: int, nombre, telefono="", activo=True) -> None:
    nombre = _texto(nombre, "el nombre del proveedor")
    try:
        with transaccion(ruta) as con:
            con.execute("UPDATE proveedores SET nombre = ?, telefono = ?, activo = ? WHERE id = ?",
                        (nombre, _texto(telefono, "el teléfono", False, 20), int(bool(activo)), int(prid)))
    except sqlite3.IntegrityError as e:
        _unico(e, "un proveedor", nombre)


def _saldo(con, cid: int) -> float:
    r = con.execute(
        "SELECT COALESCE(SUM(CASE WHEN tipo = 'Fiado' THEN monto ELSE -monto END), 0) FROM fiado WHERE cliente_id = ? AND anulado = 0",
        (int(cid),),
    ).fetchone()[0]
    return round(float(r), 2)


def saldo_cliente(ruta: Path, cid: int) -> float:
    with transaccion(ruta) as con:
        return _saldo(con, cid)


# ------------------------------------------------------------------ ventas


def registrar_venta(ruta: Path, items, metodo: str, cliente_id=None, fecha_hora=None, nota="") -> int:
    """items = [(producto_id, cantidad), ...]. Usa el precio vigente de cada producto."""
    if metodo not in METODOS_PAGO:
        raise ErrorNegocio("Elija un método de pago.")
    if metodo == "Fiado" and not cliente_id:
        raise ErrorNegocio("Para vender al fiado hay que elegir el cliente.")
    items = _items(items)
    fecha = _fecha(fecha_hora)
    nota = _texto(nota, "nota", False, 120)
    with transaccion(ruta) as con:
        if cliente_id:
            cli = con.execute("SELECT activo FROM clientes WHERE id = ?", (int(cliente_id),)).fetchone()
            if cli is None:
                raise ErrorNegocio("Ese cliente no existe.")
        lineas = []
        for pid, cant in items:
            p = _producto(con, pid)
            if not p["activo"]:
                raise ErrorNegocio(f"{p['nombre']} está desactivado. Actívelo en Inventario para venderlo.")
            lineas.append((p, cant))
        total = round(sum(p["precio"] * c for p, c in lineas), 2)
        vid = con.execute(
            "INSERT INTO ventas (fecha_hora, metodo, cliente_id, total, nota) VALUES (?, ?, ?, ?, ?)",
            (fecha, metodo, int(cliente_id) if cliente_id else None, total, nota),
        ).lastrowid
        for p, cant in lineas:
            con.execute("INSERT INTO venta_detalle (venta_id, producto_id, cantidad, precio, costo) VALUES (?, ?, ?, ?, ?)",
                        (vid, p["id"], cant, p["precio"], p["costo"]))
            _mover(con, p["id"], "venta", -cant, fecha, "venta", vid)
        if metodo == "Fiado" and total > 0:
            texto = ", ".join(f"{c} × {p['nombre']}" for p, c in lineas)
            unico = lineas[0] if len(lineas) == 1 else None
            con.execute(
                "INSERT INTO fiado (fecha_hora, cliente_id, tipo, monto, venta_id, producto, cantidad, precio, nota) VALUES (?, ?, 'Fiado', ?, ?, ?, ?, ?, ?)",
                (fecha, int(cliente_id), total, vid, unico[0]["nombre"] if unico else texto[:200],
                 unico[1] if unico else sum(c for _, c in lineas), unico[0]["precio"] if unico else 0, nota),
            )
        return vid


def anular_venta(ruta: Path, vid: int) -> None:
    with transaccion(ruta) as con:
        v = con.execute("SELECT * FROM ventas WHERE id = ?", (int(vid),)).fetchone()
        if v is None:
            raise ErrorNegocio("Esa venta no existe.")
        if v["anulada"]:
            raise ErrorNegocio("Esa venta ya estaba anulada.")
        _revertir(con, "venta", int(vid))
        con.execute("UPDATE ventas SET anulada = 1 WHERE id = ?", (int(vid),))
        con.execute("UPDATE fiado SET anulado = 1 WHERE venta_id = ?", (int(vid),))


# ------------------------------------------------------------------ compras


def registrar_compra(ruta: Path, items, proveedor_id=None, fecha_hora=None, nota="", actualizar_costo=True) -> int:
    """items = [(producto_id, cantidad, costo_unitario), ...]."""
    juntos: dict[int, list] = {}
    for pid, cant, costo in items:
        cant = _entero(cant, "La cantidad")
        costo = _dinero(costo, "El costo unitario")
        if int(pid) in juntos:
            juntos[int(pid)][0] += cant
            juntos[int(pid)][1] = costo
        else:
            juntos[int(pid)] = [cant, costo]
    if not juntos:
        raise ErrorNegocio("Agregue al menos un producto a la compra.")
    fecha = _fecha(fecha_hora)
    with transaccion(ruta) as con:
        if proveedor_id and con.execute("SELECT 1 FROM proveedores WHERE id = ?", (int(proveedor_id),)).fetchone() is None:
            raise ErrorNegocio("Ese proveedor no existe.")
        total = round(sum(c * k for c, k in juntos.values()), 2)
        cid = con.execute("INSERT INTO compras (fecha_hora, proveedor_id, total, nota) VALUES (?, ?, ?, ?)",
                          (fecha, int(proveedor_id) if proveedor_id else None, total, _texto(nota, "nota", False, 120))).lastrowid
        for pid, (cant, costo) in juntos.items():
            _producto(con, pid)
            con.execute("INSERT INTO compra_detalle (compra_id, producto_id, cantidad, costo) VALUES (?, ?, ?, ?)", (cid, pid, cant, costo))
            _mover(con, pid, "compra", cant, fecha, "compra", cid)
            if actualizar_costo:
                con.execute("UPDATE productos SET costo = ? WHERE id = ?", (costo, pid))
        return cid


def anular_compra(ruta: Path, cid: int) -> None:
    with transaccion(ruta) as con:
        c = con.execute("SELECT * FROM compras WHERE id = ?", (int(cid),)).fetchone()
        if c is None:
            raise ErrorNegocio("Esa compra no existe.")
        if c["anulada"]:
            raise ErrorNegocio("Esa compra ya estaba anulada.")
        if c["origen"] != "registro":
            raise ErrorNegocio("Las compras importadas del historial no se pueden anular desde aquí.")
        _revertir(con, "compra", int(cid))
        con.execute("UPDATE compras SET anulada = 1 WHERE id = ?", (int(cid),))


# ------------------------------------------------------------------ mermas


def registrar_merma(ruta: Path, pid: int, cantidad, motivo: str, nota="", fecha_hora=None) -> int:
    if motivo not in MOTIVOS_MERMA:
        raise ErrorNegocio("Elija el motivo de la pérdida.")
    cant = _entero(cantidad, "La cantidad")
    fecha = _fecha(fecha_hora)
    with transaccion(ruta) as con:
        p = _producto(con, pid)
        mid = con.execute("INSERT INTO mermas (fecha_hora, producto_id, cantidad, motivo, costo, nota) VALUES (?, ?, ?, ?, ?, ?)",
                          (fecha, int(pid), cant, motivo, p["costo"], _texto(nota, "nota", False, 120))).lastrowid
        _mover(con, pid, "merma", -cant, fecha, "merma", mid, motivo)
        return mid


def anular_merma(ruta: Path, mid: int) -> None:
    with transaccion(ruta) as con:
        m = con.execute("SELECT anulada FROM mermas WHERE id = ?", (int(mid),)).fetchone()
        if m is None:
            raise ErrorNegocio("Ese registro no existe.")
        if m["anulada"]:
            raise ErrorNegocio("Ese registro ya estaba anulado.")
        _revertir(con, "merma", int(mid))
        con.execute("UPDATE mermas SET anulada = 1 WHERE id = ?", (int(mid),))


# ------------------------------------------------------------------ fiado


def registrar_abono(ruta: Path, cid: int, monto, nota="", fecha_hora=None) -> float:
    """Devuelve el saldo que queda."""
    monto = _dinero(monto, "El abono", cero=False)
    fecha = _fecha(fecha_hora)
    with transaccion(ruta) as con:
        if con.execute("SELECT 1 FROM clientes WHERE id = ?", (int(cid),)).fetchone() is None:
            raise ErrorNegocio("Ese cliente no existe.")
        saldo = _saldo(con, cid)
        if saldo <= 0:
            raise ErrorNegocio("Este cliente no tiene saldo pendiente.")
        if monto > saldo + 0.005:
            raise ErrorNegocio(f"El abono (L. {monto:,.2f}) es mayor que lo que debe (L. {saldo:,.2f}).")
        con.execute("INSERT INTO fiado (fecha_hora, cliente_id, tipo, monto, nota) VALUES (?, ?, 'Abono', ?, ?)",
                    (fecha, int(cid), monto, _texto(nota, "nota", False, 120)))
        return round(saldo - monto, 2)


def anular_movimiento_fiado(ruta: Path, fid: int) -> None:
    """Anula un abono o un cargo manual. Los cargos de una venta se anulan anulando la venta."""
    with transaccion(ruta) as con:
        f = con.execute("SELECT * FROM fiado WHERE id = ?", (int(fid),)).fetchone()
        if f is None:
            raise ErrorNegocio("Ese movimiento no existe.")
        if f["anulado"]:
            raise ErrorNegocio("Ese movimiento ya estaba anulado.")
        if f["venta_id"]:
            raise ErrorNegocio(f"Este cargo viene de la venta #{f['venta_id']}: anule la venta en la página Ventas.")
        con.execute("UPDATE fiado SET anulado = 1 WHERE id = ?", (int(fid),))
