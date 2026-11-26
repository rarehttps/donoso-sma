"""
deteccion_estres.py
---------------------
Detecta senales de estres o presion en los mensajes que los TRABAJADORES
(mesero, cocinero, almacenero, cajero) escriben al agente por el chat.
Es un indicador en tiempo real, complementario a CarMen-Q (que mide la
carga percibida via cuestionario), util para correlacionar picos de
presion con los SLA de tiempo de espera.

Metodo HIBRIDO en dos etapas:
  1. LEXICO (inmediato, explicable): puntaje por palabras de urgencia,
     signos de exclamacion y mayusculas excesivas -> nivel bajo/medio/alto.
  2. IA (LLM local, en segundo plano): los mensajes que el lexico no
     clasifica con claridad (puntaje 0-3) se validan con el LLM, que
     reconoce presion expresada sin palabras clave ("no doy abasto con
     tantas ordenes") o falsos positivos ("necesito 2 donoso"). El nivel
     final es el de la IA; si el LLM no esta disponible, queda el lexico.
"""
import re

PALABRAS_ALTA_URGENCIA = {
    "urgente", "rapido", "ya", "apurate", "apurense", "apuren",
    "demora", "demoran", "tardanza", "tarde", "esperando", "espera",
    "molesto", "molesta", "harto", "harta", "pesimo", "pesima",
    "terrible", "horrible", "inaceptable", "increible",
}

PALABRAS_MEDIA_URGENCIA = {
    "cuanto", "falta", "todavia", "aun", "porfavor", "favor", "necesito",
    "rapidito", "pronto",
}


def analizar_mensaje(texto: str) -> dict:
    """
    Devuelve {puntaje, nivel, palabras_detectadas}.
    Puntaje: suma de senales encontradas (cada una vale un punto, salvo
    mayusculas/exclamaciones que valen lo que se indica abajo).
    Nivel: 'bajo' (0-1), 'medio' (2-3), 'alto' (4+).
    """
    texto_low = texto.lower()
    palabras = re.findall(r"[a-záéíóúñ]+", texto_low)
    palabras_set = set(palabras)

    detectadas = []
    puntaje = 0

    for palabra in palabras_set & PALABRAS_ALTA_URGENCIA:
        detectadas.append(palabra)
        puntaje += 2

    for palabra in palabras_set & PALABRAS_MEDIA_URGENCIA:
        detectadas.append(palabra)
        puntaje += 1

    num_exclamaciones = texto.count("!") + texto.count("¡")
    if num_exclamaciones >= 2:
        detectadas.append("exclamaciones_multiples")
        puntaje += 2
    elif num_exclamaciones == 1:
        puntaje += 1

    letras = [c for c in texto if c.isalpha()]
    if len(letras) >= 6:
        proporcion_mayus = sum(1 for c in letras if c.isupper()) / len(letras)
        if proporcion_mayus > 0.6:
            detectadas.append("mayusculas_excesivas")
            puntaje += 2

    if puntaje >= 4:
        nivel = "alto"
    elif puntaje >= 2:
        nivel = "medio"
    else:
        nivel = "bajo"

    return {"puntaje": puntaje, "nivel": nivel, "palabras_detectadas": detectadas}


# ---------------------------------------------------------------
# Etapa 2: validacion con IA (LLM local)
# ---------------------------------------------------------------
NIVELES = ("bajo", "medio", "alto")
PUNTAJE_MAX_AMBIGUO = 3   # de 4 en adelante el lexico ya es concluyente (alto)


def requiere_validacion_ia(analisis: dict, texto: str) -> bool:
    """El LLM solo revisa los casos que el lexico no resuelve con claridad."""
    return analisis["puntaje"] <= PUNTAJE_MAX_AMBIGUO and len(texto.strip()) >= 8


def prompt_clasificacion(texto: str) -> str:
    return (
        "Eres un analista de carga de trabajo en un restaurante. Clasifica el nivel de "
        "estres o presion que expresa el siguiente mensaje que un trabajador escribio "
        "en el chat interno del restaurante.\n"
        "- bajo: tono tranquilo, rutinario o consulta normal.\n"
        "- medio: apuro, insistencia o preocupacion moderada.\n"
        "- alto: urgencia fuerte, frustracion, enojo o sensacion de no dar abasto.\n"
        f'Mensaje: "{texto}"\n'
        'Responde UNICAMENTE con JSON: {"nivel": "bajo"} o {"nivel": "medio"} o {"nivel": "alto"}'
    )


def clasificar_con_ia(texto: str, llm) -> str | None:
    """Devuelve 'bajo'/'medio'/'alto' segun el LLM, o None si no responde bien."""
    import json
    try:
        salida = llm.invoke(prompt_clasificacion(texto)).strip().strip("`")
        if salida.lower().startswith("json"):
            salida = salida[4:].strip()
        nivel = str(json.loads(salida).get("nivel", "")).strip().lower()
    except Exception:
        return None
    return nivel if nivel in NIVELES else None