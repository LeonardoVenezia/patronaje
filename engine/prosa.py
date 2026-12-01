"""Prosa reescrita: el texto del patron con otras palabras, nunca con otras cifras.

Una reescritura (hecha por IA, en `ai/prosa.py`) reemplaza el texto de un bloque
solo si conserva EXACTAMENTE las mismas cifras en el mismo orden. Se verifica al
aceptarla y otra vez al mostrarla. La clave de cada reescritura es el hash del
texto original: si cambian los parametros, el original cambia, la clave deja de
coincidir y vuelve el texto determinista (no hay prosa vieja con cifras viejas).
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, replace

from engine.blocks import BlockKind
from engine.document import PatternDocument

# Clave i18n del encabezado -> id de la unidad de texto.
_FIXED = {
    "doc.description": "descripcion",
    "pattern.notes": "notas",
    "pattern.finished": "terminacion",
}
_INSTRUCTIONS = "pattern.instructions"
_ABBREVIATIONS = "pattern.abbreviations"
_TEXT_KINDS = {BlockKind.STEP, BlockKind.REPEAT, BlockKind.LINE}
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


@dataclass(frozen=True)
class UnidadTexto:
    id: str  # "descripcion", "notas", "terminacion" o "instr-<seccion>"
    nombre: str
    bloques: tuple[int, ...]  # indices en document.blocks


def clave(texto: str) -> str:
    return hashlib.sha1(texto.encode("utf-8")).hexdigest()[:12]


def glosario(document: PatternDocument) -> tuple[tuple[str, str], ...]:
    """(abreviatura, significado) tal como las muestra el documento."""
    rows: list[tuple[str, str]] = []
    inside = False
    for block in document.blocks:
        if block.kind is BlockKind.DOC_HEADING:
            inside = block.label == _ABBREVIATIONS
        elif inside and block.kind is BlockKind.TABLE:
            rows += [(r[0], r[1]) for r in block.rows if len(r) == 2]
    return tuple(rows)


def cifras(texto: str, glos: tuple[tuple[str, str], ...] = ()) -> list[float]:
    """Cifras del texto en orden. Los digitos que pertenecen al glosario (`m1l`,
    `2pjd` y su significado "2 puntos juntos...") no cuentan: son vocabulario."""
    pieces = sorted({p for pair in glos for p in pair if any(c.isdigit() for c in p)}, key=len, reverse=True)
    for piece in pieces:
        texto = re.sub(rf"(?<!\w){re.escape(piece)}(?!\w)", " ", texto)
    return [round(float(m.replace(",", ".")), 4) for m in _NUMBER.findall(texto)]


def mismas_cifras(original: str, nuevo: str, glos: tuple[tuple[str, str], ...] = ()) -> bool:
    return cifras(original, glos) == cifras(nuevo, glos)


def _slug(text: str) -> str:
    folded = unicodedata.normalize("NFD", text.lower())
    plain = "".join(c for c in folded if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-") or "seccion"


def unidades(document: PatternDocument) -> list[UnidadTexto]:
    """Los pasajes de texto que se pueden reescribir, agrupados por seccion."""
    found: dict[str, tuple[str, list[int]]] = {}
    current: str | None = None
    area: str | None = None
    for index, block in enumerate(document.blocks):
        if block.kind is BlockKind.DOC_HEADING:
            area = block.label
            current = _FIXED.get(area or "")
            if current:
                found.setdefault(current, (block.text, []))
        elif block.kind is BlockKind.SECTION_HEADING and area == _INSTRUCTIONS:
            base = f"instr-{_slug(block.text)}"
            current, n = base, 2
            while current in found:
                current, n = f"{base}-{n}", n + 1
            found[current] = (block.text, [])
        elif block.kind in _TEXT_KINDS and current and (area in _FIXED or area == _INSTRUCTIONS):
            found[current][1].append(index)
    return [UnidadTexto(i, name, tuple(idx)) for i, (name, idx) in found.items() if idx]


def aplicar_prosa(document: PatternDocument, textos: dict[str, str]) -> PatternDocument:
    """Reemplaza los bloques cuya clave coincide y cuyas cifras se conservan."""
    if not textos:
        return document
    glos = glosario(document)
    blocks = list(document.blocks)
    for unit in unidades(document):
        for index in unit.bloques:
            block = blocks[index]
            new = textos.get(clave(block.text))
            if new and mismas_cifras(block.text, new, glos):
                blocks[index] = replace(block, text=new)
    return replace(document, blocks=tuple(blocks))
