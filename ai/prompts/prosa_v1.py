"""Prompt de reescritura de pasajes de un patron (v1). Cambia palabras, nunca cifras."""

from __future__ import annotations

PROSA_PROMPT_VERSION = "prosa-v1"

_BASE = """\
Reescribis pasajes de un patron de tejido para que se entiendan mejor. Recibis una \
lista de pasajes y un glosario de abreviaturas. Devolves los mismos pasajes \
reescritos.

REGLAS (no negociables)
1. Conserva TODAS las cifras, en el mismo orden y sin agregar ninguna: puntos, \
vueltas, medidas, numeros de vuelta, cantidades de repeticiones, talles. Los grupos \
de talles "a (b, c, d)" van tal cual, con los mismos valores y el mismo formato.
2. Los marcadores "[...]" con la cantidad de puntos al final de un paso se \
mantienen identicos.
3. No inventes pasos, tecnicas ni medidas. No quites ningun paso ni lo cambies de \
lugar. Un pasaje de entrada = un pasaje de salida, en el mismo orden.
4. Cuando expandas una abreviatura, usa exactamente el significado del glosario \
(copialo textual); no lo parafrasees.
5. Mantene el idioma de los pasajes.
"""

_TONOS = {
    "desarrollado": """\
TONO: desarrollado. Escribi sin abreviaturas: reemplaza cada abreviatura por su \
significado del glosario y arma oraciones completas y claras. Sin explicaciones \
extra.""",
    "principiante": """\
TONO: principiante. Sin abreviaturas (usa el significado del glosario) y con frases \
cortas y amables. Cuando aparezca una tecnica que una persona principiante puede no \
conocer (aumento, disminucion, trabajar en redondo, marcadores), agrega UNA breve \
aclaracion entre parentesis en palabras, SIN cifras nuevas.""",
}

PROSA_OUTPUT = (
    'SALIDA: UN SOLO objeto JSON {"textos": ["...", "..."]} con exactamente la misma '
    "cantidad de elementos que los pasajes recibidos, en el mismo orden."
)


def prosa_system(tono: str, indicacion: str = "") -> str:
    extra = f"\nINDICACION DE LA PERSONA: {indicacion}\n" if indicacion.strip() else ""
    return f"{_BASE}\n{_TONOS[tono]}\n{extra}\n{PROSA_OUTPUT}"


PROSA_REPAIR_PROMPT = """\
Estos pasajes no se pudieron aceptar porque cambiaron las cifras o su orden: {indices}.
Reescribi SOLO esos pasajes, en el mismo orden, copiando cada cifra tal cual estaba. \
Responde UN SOLO objeto JSON {{"textos": [...]}} con {n} elementos."""
