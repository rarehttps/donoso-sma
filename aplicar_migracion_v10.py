"""
aplicar_migracion_v10.py
--------------------------
SUCURSALES: el restaurante opera en 3 sucursales, cada una con su personal y
su propio almacen (inventario y stock).

  - sucursales            : Sucursal 1, Sucursal 2, Sucursal 3.
  - usuarios.sucursal_id  : donde trabaja cada persona (el admin no tiene: ve todas).
  - stock_sucursal        : stock y minimo de cada insumo en cada sucursal.

El inventario GENERAL (insumos.stock_actual) es la suma de las tres sucursales
y se mantiene solo mediante triggers:
  - al cambiar el stock de una sucursal se recalcula el total general;
  - al completar un pedido se descuentan los insumos de la sucursal de quien
    lo tomo (reemplaza al trigger general trg_descuenta_stock);
  - si el admin ajusta el total general, el ajuste se reparte entre las
    sucursales en proporcion a su stock;
  - un insumo nuevo entra al almacen de la Sucursal 1.

Asignacion inicial (solo la primera vez): el personal se reparte por rol en
orden de alta (1, 2, 3, 1, 2, 3...) y las cuentas base quedan en la Sucursal 1.
El stock existente se reparte segun la proporcion de pedidos de cada sucursal.

Idempotente: si ya se aplico, no cambia nada.
"""
import math

import proteccion_datos

DB_PATH = "restaurante.db"
SUCURSALES = ("Sucursal 1", "Sucursal 2", "Sucursal 3")
CUENTAS_BASE = ("mesero", "cocina", "almacen", "caja", "usuario")


def _redondear(valor, unidad):
    return float(round(valor)) if (unidad or "").lower().startswith("unid") else round(valor, 2)


def main():
    con = proteccion_datos.conectar(DB_PATH)
    cur = con.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS sucursales ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT NOT NULL UNIQUE, direccion TEXT)")
    if not cur.execute("SELECT COUNT(*) FROM sucursales").fetchone()[0]:
        cur.executemany("INSERT INTO sucursales (nombre) VALUES (?)", [(n,) for n in SUCURSALES])

    columnas = {r[1] for r in cur.execute("PRAGMA table_info(usuarios)")}
    if "sucursal_id" not in columnas:
        cur.execute("ALTER TABLE usuarios ADD COLUMN sucursal_id INTEGER REFERENCES sucursales(id)")
    ids_suc = [r[0] for r in cur.execute("SELECT id FROM sucursales ORDER BY id")]

    # Reparto inicial del personal (solo si nadie tiene sucursal todavia)
    if not cur.execute("SELECT COUNT(*) FROM usuarios WHERE sucursal_id IS NOT NULL").fetchone()[0]:
        cur.execute(f"UPDATE usuarios SET sucursal_id = ? WHERE rol != 'admin' AND username IN ({','.join('?' * len(CUENTAS_BASE))})",
                    (ids_suc[0], *CUENTAS_BASE))
        for rol in ("mesero", "cocinero", "almacenero", "cajero"):
            filas = cur.execute("SELECT id FROM usuarios WHERE rol = ? AND sucursal_id IS NULL ORDER BY id", (rol,)).fetchall()
            for i, (uid,) in enumerate(filas):
                cur.execute("UPDATE usuarios SET sucursal_id = ? WHERE id = ?", (ids_suc[i % len(ids_suc)], uid))

    cur.execute("CREATE TABLE IF NOT EXISTS stock_sucursal ("
                " sucursal_id INTEGER NOT NULL REFERENCES sucursales(id),"
                " insumo_id INTEGER NOT NULL REFERENCES insumos(id) ON DELETE CASCADE,"
                " stock_actual REAL NOT NULL DEFAULT 0 CHECK (stock_actual >= 0),"
                " stock_minimo REAL NOT NULL DEFAULT 0,"
                " PRIMARY KEY (sucursal_id, insumo_id))")

    # Reparto inicial del stock (antes de crear los triggers, para no tocar el total general)
    if not cur.execute("SELECT COUNT(*) FROM stock_sucursal").fetchone()[0]:
        pedidos = dict(cur.execute(
            "SELECT u.sucursal_id, COUNT(*) FROM pedidos p JOIN usuarios u ON u.id = p.usuario_id "
            "WHERE u.sucursal_id IS NOT NULL GROUP BY u.sucursal_id").fetchall())
        total_ped = sum(pedidos.values())
        cuota = {s: (pedidos.get(s, 0) / total_ped if total_ped else 1 / len(ids_suc)) for s in ids_suc}
        for iid, unidad, stock, minimo in cur.execute(
                "SELECT id, unidad_medida, stock_actual, stock_minimo FROM insumos").fetchall():
            asignado = 0.0
            for j, s in enumerate(ids_suc):
                if j < len(ids_suc) - 1:
                    parte = _redondear(stock * cuota[s], unidad)
                    asignado += parte
                else:
                    parte = max(0.0, stock - asignado)          # el resto: la suma da el total exacto
                m = (math.ceil(minimo / len(ids_suc)) if (unidad or "").lower().startswith("unid")
                     else round(minimo / len(ids_suc), 2))
                cur.execute("INSERT INTO stock_sucursal (sucursal_id, insumo_id, stock_actual, stock_minimo) "
                            "VALUES (?, ?, ?, ?)", (s, iid, parte, m))

    # ---------------- triggers ----------------
    cur.execute("DROP TRIGGER IF EXISTS trg_descuenta_stock")
    cur.executescript("""
    CREATE TRIGGER IF NOT EXISTS trg_stock_total_ins AFTER INSERT ON stock_sucursal BEGIN
        UPDATE insumos SET stock_actual = (SELECT COALESCE(SUM(stock_actual), 0) FROM stock_sucursal WHERE insumo_id = NEW.insumo_id)
        WHERE id = NEW.insumo_id;
    END;
    CREATE TRIGGER IF NOT EXISTS trg_stock_total_upd AFTER UPDATE OF stock_actual ON stock_sucursal BEGIN
        UPDATE insumos SET stock_actual = (SELECT COALESCE(SUM(stock_actual), 0) FROM stock_sucursal WHERE insumo_id = NEW.insumo_id)
        WHERE id = NEW.insumo_id;
    END;
    CREATE TRIGGER IF NOT EXISTS trg_descuenta_stock_sucursal
    AFTER UPDATE OF estado ON pedidos
    WHEN NEW.estado = 'listo' AND OLD.estado != 'listo'
    BEGIN
        UPDATE stock_sucursal
        SET stock_actual = MAX(0, stock_actual - (
            SELECT COALESCE(SUM(ri.cantidad_usada * dp.cantidad), 0)
            FROM detalle_pedido dp JOIN receta_insumo ri ON ri.plato_id = dp.plato_id
            WHERE dp.pedido_id = NEW.id AND ri.insumo_id = stock_sucursal.insumo_id))
        WHERE sucursal_id = COALESCE((SELECT sucursal_id FROM usuarios WHERE id = NEW.usuario_id),
                                     (SELECT MIN(id) FROM sucursales))
          AND insumo_id IN (SELECT ri.insumo_id FROM detalle_pedido dp
                            JOIN receta_insumo ri ON ri.plato_id = dp.plato_id WHERE dp.pedido_id = NEW.id);
    END;
    CREATE TRIGGER IF NOT EXISTS trg_stock_general_ajuste
    AFTER UPDATE OF stock_actual ON insumos
    WHEN abs(NEW.stock_actual - (SELECT COALESCE(SUM(stock_actual), 0) FROM stock_sucursal WHERE insumo_id = NEW.id)) > 0.000001
    BEGIN
        UPDATE stock_sucursal
        SET stock_actual = CASE
            WHEN OLD.stock_actual > 0 THEN ROUND(stock_actual * NEW.stock_actual / OLD.stock_actual,
                 CASE WHEN lower(NEW.unidad_medida) LIKE 'unid%' THEN 0 ELSE 2 END)
            WHEN sucursal_id = (SELECT MIN(id) FROM sucursales) THEN NEW.stock_actual
            ELSE 0 END
        WHERE insumo_id = NEW.id;
        -- el redondeo se compensa en la Sucursal 1 para que la suma sea exacta
        UPDATE stock_sucursal
        SET stock_actual = MAX(0, stock_actual + NEW.stock_actual -
            (SELECT COALESCE(SUM(stock_actual), 0) FROM stock_sucursal WHERE insumo_id = NEW.id))
        WHERE insumo_id = NEW.id AND sucursal_id = (SELECT MIN(id) FROM sucursales);
    END;
    CREATE TRIGGER IF NOT EXISTS trg_insumo_nuevo_sucursales AFTER INSERT ON insumos BEGIN
        INSERT OR IGNORE INTO stock_sucursal (sucursal_id, insumo_id, stock_actual, stock_minimo)
        SELECT s.id, NEW.id,
               CASE WHEN s.id = (SELECT MIN(id) FROM sucursales) THEN NEW.stock_actual ELSE 0 END,
               ROUND(NEW.stock_minimo / (SELECT COUNT(*) FROM sucursales), 2)
        FROM sucursales s;
    END;
    CREATE TRIGGER IF NOT EXISTS trg_insumo_borrado_sucursales AFTER DELETE ON insumos BEGIN
        DELETE FROM stock_sucursal WHERE insumo_id = OLD.id;
    END;
    """)
    con.commit()
    con.close()
    print("Migracion v10 aplicada correctamente (sucursales con personal e inventario propio).")


if __name__ == "__main__":
    main()
