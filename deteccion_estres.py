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
     Es la lectura provisional y el respaldo si la IA no esta disponible.
  2. IA (LLM local, en segundo plano): TODOS los mensajes pasan por el LLM,
     que interpreta el sentido completo del texto y su estado emocional:
     no solo la urgencia ("apurense"), tambien el animo del trabajador
     ("estoy triste", "tuve un mal dia", "ya no doy mas", "no doy abasto").
     Devuelve el nivel de carga (bajo/medio/alto) y la emocion predominante.
     El nivel final de la lectura es el que asigna la IA.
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
# Etapa 2: analisis con IA (LLM local) de TODOS los mensajes
# ---------------------------------------------------------------
NIVELES = ("bajo", "medio", "alto")
EMOCIONES = ("calma", "alegria", "apuro", "preocupacion", "cansancio",
             "tristeza", "frustracion", "enojo")


def requiere_validacion_ia(analisis: dict, texto: str) -> bool:
    """Todo mensaje con contenido pasa por la IA (se omiten solo los vacios)."""
    return len(texto.strip()) >= 2


def prompt_clasificacion(texto: str) -> str:
    return (
        "Eres un analista de bienestar y carga de trabajo en un restaurante. Lee el "
        "siguiente mensaje que un trabajador escribio en el chat interno y evalua su "
        "estado: no solo la urgencia del trabajo, tambien su animo (tristeza, cansancio, "
        "un mal dia, frustracion, enojo, sentir que no da abasto).\n"
        "Nivel de carga o estres:\n"
        "- bajo: tranquilo, neutral, rutinario o positivo.\n"
        "- medio: apuro, insistencia, preocupacion, cansancio o desanimo leve.\n"
        "- alto: urgencia fuerte, frustracion, enojo, tristeza marcada, agotamiento "
        "o sensacion de no poder mas.\n"
        "Emocion predominante (una de): calma, alegria, apuro, preocupacion, cansancio, "
        "tristeza, frustracion, enojo.\n"
        f'Mensaje: "{texto}"\n'
        'Responde UNICAMENTE con JSON, por ejemplo: {"nivel": "medio", "emocion": "cansancio"}'
    )


def clasificar_con_ia(texto: str, llm) -> dict | None:
    """Devuelve {"nivel": bajo/medio/alto, "emocion": ...} segun el LLM, o None."""
    import json
    try:
        salida = llm.invoke(prompt_clasificacion(texto)).strip().strip("`")
        if salida.lower().startswith("json"):
            salida = salida[4:].strip()
        datos = json.loads(salida)
        nivel = str(datos.get("nivel", "")).strip().lower()
        emocion = str(datos.get("emocion", "")).strip().lower()
    except Exception:
        return None
    if nivel not in NIVELES:
        return None
    return {"nivel": nivel, "emocion": emocion if emocion in EMOCIONES else None}
