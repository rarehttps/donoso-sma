"""
aplicar_migracion_v9.py
-------------------------
Deteccion de estres HIBRIDA (lexico + IA): agrega a 'interacciones_estres'
  - nivel_ia : nivel que asigno el LLM local al validar el mensaje (o NULL)
  - emocion_ia : emocion predominante segun el LLM (tristeza, cansancio, ...)
  - metodo   : 'lexico' (solo reglas) o 'hibrido' (reglas + analisis IA)
Las filas existentes no cambian (quedan como metodo 'lexico').

Idempotente: si las columnas ya existen, no hace nada.
"""
import proteccion_datos

DB_PATH = "restaurante.db"


def main():
    con = proteccion_datos.conectar(DB_PATH)
    cur = con.cursor()
    columnas = {r[1] for r in cur.execute("PRAGMA table_info(interacciones_estres)")}
    if "nivel_ia" not in columnas:
        cur.execute("ALTER TABLE interacciones_estres ADD COLUMN nivel_ia TEXT "
                    "CHECK (nivel_ia IS NULL OR nivel_ia IN ('bajo','medio','alto'))")
    if "emocion_ia" not in columnas:
        cur.execute("ALTER TABLE interacciones_estres ADD COLUMN emocion_ia TEXT")
    if "metodo" not in columnas:
        cur.execute("ALTER TABLE interacciones_estres ADD COLUMN metodo TEXT NOT NULL DEFAULT 'lexico'")
    con.commit()
    con.close()
    print("Migracion v9 aplicada correctamente (deteccion de estres hibrida).")


if __name__ == "__main__":
    main()
