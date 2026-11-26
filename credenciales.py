"""
credenciales.py
----------------
Contrasenas XMPP de los agentes (mesero, cocinero, almacenero, cajero).

Las contrasenas NO estan escritas en el codigo: se leen del archivo .env
(XMPP_CLAVE_MESERO, XMPP_CLAVE_COCINERO, ...), que esta en .gitignore y no
se sube al repositorio. Si alguna falta (por ejemplo, en una instalacion
nueva), se genera una contrasena aleatoria y se guarda en .env.
"""
import os
import secrets

_ENV = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")

def _cargar_env():
    """Lee .env sin depender de librerias (KEY=valor por linea)."""
    if not os.path.exists(_ENV):
        return
    with open(_ENV, encoding="utf-8") as f:
        for linea in f:
            linea = linea.strip()
            if linea and not linea.startswith("#") and "=" in linea:
                clave, valor = linea.split("=", 1)
                os.environ.setdefault(clave.strip(), valor.strip().strip('"').strip("'"))


_cargar_env()

_AGENTES = ("mesero", "cocinero", "almacenero", "cajero", "prueba")


def _clave(agente: str) -> str:
    variable = f"XMPP_CLAVE_{agente.upper()}"
    valor = os.environ.get(variable, "").strip()
    if not valor:
        valor = secrets.token_urlsafe(18)
        with open(_ENV, "a", encoding="utf-8") as f:
            f.write(f"\n{variable}={valor}\n")
        os.environ[variable] = valor
    return valor


CLAVES = {agente: _clave(agente) for agente in _AGENTES}
