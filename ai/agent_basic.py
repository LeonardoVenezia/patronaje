"""Interprete basico (sin IA) de los pedidos mas comunes.

Sirve de modo sin clave (el taller funciona igual) y de IA falsa para los tests
con FAKE_AI=1. Entiende un vocabulario chico; lo demas lo contesta con honestidad.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from engine.proyecto import Estado, documento
from engine.recipe import Seccion, catalogo

_SECTIONS = {
    "descripcion": Seccion.DESCRIPCION,
    "ficha": Seccion.FICHA,
    "materiales": Seccion.MATERIALES,
    "muestra": Seccion.MUESTRA,
    "abreviaturas": Seccion.ABREVIATURAS,
    "glosario": Seccion.ABREVIATURAS,
    "notas": Seccion.NOTAS,
    "terminacion": Seccion.TERMINACION,
    "armado": Seccion.TERMINACION,
    "esquema": Seccion.ESQUEMA,
    "tabla de talles": Seccion.TALLES,
    "instrucciones": Seccion.INSTRUCCIONES,
}
_HIDE = ("ocult", "sac", "quit", "elimin", "borr")
_SHOW = ("mostr", "agreg", "pone", "incluy", "volv")


def _plain(text: str) -> str:
    folded = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in folded if unicodedata.category(c) != "Mn")


def interpretar_basico(texto: str, estado: Estado) -> dict[str, Any]:
    low = _plain(texto)
    actions: list[dict[str, Any]] = []
    said: list[str] = []
    hide = any(v in low for v in _HIDE)
    show = any(v in low for v in _SHOW) and not hide
    for word, section in _SECTIONS.items():
        if word in low and (hide or show) and "por letras" not in low:
            actions.append({"accion": "mostrar_ocultar", "seccion": section.value, "visible": show})
            said.append(("mostré" if show else "oculté") + f" {word}")
    if "canesu" in low and "grafico" in low and (hide or show):
        if hide:
            ids = [o.id for o in catalogo(documento(estado)) if o.kind == "canesu"]
        else:
            ids = sorted(estado.receta.graficos_ocultos)
        for gid in ids:
            actions.append({"accion": "mostrar_ocultar_grafico", "id": gid, "visible": show})
            said.append(("volví a mostrar" if show else "oculté") + " el gráfico del canesú")
    if "por letras" in low or "con letras" in low:
        actions.append({"accion": "cambiar_esquema", "variante": "letras"})
        said.append("puse el esquema con letras")
    elif "con valores" in low or "por valores" in low:
        actions.append({"accion": "cambiar_esquema", "variante": "valores"})
        said.append("puse el esquema con valores")
    if ("texto original" in low or "textos originales" in low or "abreviado" in low) and (
        "restaur" in low or "volv" in low or "original" in low
    ):
        actions.append({"accion": "restaurar_texto"})
        said.append("volví al texto original")
    elif "sin abreviaturas" in low or "principiante" in low or "mas simple el texto" in low:
        return {
            "mensaje": "Para reescribir los textos necesito la IA, y ahora no está configurada. "
            "Puedo cambiar el orden, el estilo y las secciones del documento.",
            "acciones": [],
            "pedidos": [{"tipo": "otro", "descripcion": "Reescritura de texto sin IA configurada"}],
        }
    style: dict[str, Any] = {}
    if "minimal" in low or "simple" in low:
        style["tema"] = "minimal"
    elif "clasico" in low:
        style["tema"] = "clasico"
    elif "calido" in low or "cálido" in low:
        style["tema"] = "calido"
    elif "editorial" in low or "revista" in low:
        style["tema"] = "editorial"
    for word, key, value in (
        ("serif", "tipografia", "serif"), ("sans", "tipografia", "sans"),
        ("aireado", "densidad", "aireada"), ("compacto", "densidad", "compacta"),
        ("blanco y negro", "imprimir_bn", True), ("imprimir", "imprimir_bn", True),
        ("letter", "papel", "Letter"), ("carta", "papel", "Letter"), ("a4", "papel", "A4"),
    ):
        if word in low:
            style[key] = value
    if style:
        actions.append({"accion": "cambiar_estilo", "parche": style})
        said.append("cambié el estilo")
    match = re.search(r"t[ií]tulo\s*[:=]?\s*[\"“']([^\"”']+)[\"”']", texto, re.IGNORECASE)
    if match:
        actions.append({"accion": "editar_portada", "titulo": match.group(1).strip()})
        said.append("cambié el título")
    if not actions:
        return {
            "mensaje": "No entendí qué cambiar. Puedo ocultar o mostrar secciones, reordenarlas, "
            "cambiar el estilo o el título, y elegir talles.",
            "acciones": [],
            "pedidos": [],
        }
    return {"mensaje": "Listo: " + ", ".join(said) + ".", "acciones": actions, "pedidos": []}
