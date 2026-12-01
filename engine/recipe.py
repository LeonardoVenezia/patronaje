"""Receta de presentacion: lo unico que el agente edita del documento.

Es una descripcion cerrada de COMO se muestra un patron ya verificado (que
secciones, en que orden, que graficos, estilo, talles). Nunca contiene numeros
del patron: el contenido sale siempre de `build_document`. Con la receta por
defecto el documento es identico al actual.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import date
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from engine.blocks import Block, BlockKind
from engine.document import PatternDocument, build_document
from engine.ir import Pattern
from engine.prosa import aplicar_prosa


class Seccion(StrEnum):
    ESQUEMA = "esquema"
    GRAFICOS = "graficos"
    DESCRIPCION = "descripcion"
    FICHA = "ficha"
    TALLES = "talles"
    MATERIALES = "materiales"
    MUESTRA = "muestra"
    ABREVIATURAS = "abreviaturas"
    NOTAS = "notas"
    INSTRUCCIONES = "instrucciones"
    TERMINACION = "terminacion"


# Clave i18n del encabezado (Block.label) -> seccion de la receta.
_KEYS: dict[str, Seccion] = {
    "pattern.schematic": Seccion.ESQUEMA,
    "doc.charts": Seccion.GRAFICOS,
    "doc.description": Seccion.DESCRIPCION,
    "doc.technical": Seccion.FICHA,
    "doc.size_table": Seccion.TALLES,
    "doc.materials": Seccion.MATERIALES,
    "doc.gauge": Seccion.MUESTRA,
    "pattern.abbreviations": Seccion.ABREVIATURAS,
    "pattern.notes": Seccion.NOTAS,
    "pattern.instructions": Seccion.INSTRUCCIONES,
    "pattern.finished": Seccion.TERMINACION,
}
# Sin estas no se puede tejer: la receta no puede ocultarlas.
OBLIGATORIAS = frozenset(
    {Seccion.MATERIALES, Seccion.MUESTRA, Seccion.INSTRUCCIONES, Seccion.ABREVIATURAS}
)
_CHART_KINDS = {
    BlockKind.CHART,
    BlockKind.COLORWORK_CHART,
    BlockKind.YOKE_CHART,
    BlockKind.ROUND_CHART,
}
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
MIN_CONTRAST = 4.5  # WCAG AA para texto normal, sobre fondo blanco


class Estilo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tema: Literal["clasico", "minimal", "calido", "editorial"] = "clasico"
    acento: str | None = None  # #rrggbb; None = el del tema
    tipografia: Literal["serif", "sans"] = "sans"
    densidad: Literal["aireada", "normal", "compacta"] = "normal"
    imprimir_bn: bool = False  # tinta negra en vez de color de acento
    papel: Literal["A4", "Letter"] = "A4"


Posicion = Literal[
    "sup_izq", "sup_centro", "sup_der", "centro_izq", "centro", "centro_der",
    "inf_izq", "inf_centro", "inf_der",
]  # fmt: skip
_FOTO = re.compile(r"^foto-\d{1,3}$")


class Fondo(BaseModel):
    """Una foto del proyecto detras de la portada, desenfocada y velada de blanco."""

    model_config = ConfigDict(extra="forbid")

    foto: str
    desenfoque: int = Field(default=8, ge=0, le=20)  # radio, en pixeles de una imagen de ~1400
    velo: int = Field(default=55, ge=0, le=90)  # % de blanco encima, para que el texto se lea


class Decoracion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    foto: str
    posicion: Posicion = "inf_der"
    tamano: Literal["chico", "medio", "grande"] = "medio"
    forma: Literal["cuadrada", "redonda"] = "cuadrada"


class Portada(BaseModel):
    """Como se arma la primera pagina. Las fotos son ids del proyecto (`foto-N`)."""

    model_config = ConfigDict(extra="forbid")

    fotos: list[str] | None = Field(default=None, max_length=4)  # None = las del proyecto
    fondo: Fondo | None = None
    fuente_titulo: Literal["igual", "serif", "sans", "manuscrita", "redondeada", "condensada"] = "igual"
    decoraciones: list[Decoracion] = Field(default_factory=list, max_length=4)

    def usa(self) -> set[str]:
        ids = set(self.fotos or ())
        ids |= {self.fondo.foto} if self.fondo else set()
        return ids | {d.foto for d in self.decoraciones}


class Receta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Preferencia de orden: lo ausente del documento se ignora y lo que falte
    # aqui va al final en su orden natural. Asi sobrevive a cambios de talle.
    orden: list[Seccion] = Field(default_factory=list)
    ocultas: set[Seccion] = Field(default_factory=set)
    graficos_ocultos: set[str] = Field(default_factory=set)  # ids de `catalogo`
    esquema: Literal["auto", "letras", "valores"] = "auto"
    talles: Literal["todos"] | list[str] = "todos"
    resaltar: str | None = None
    estilo: Estilo = Field(default_factory=Estilo)
    portada: Portada = Field(default_factory=Portada)
    titulo: str | None = Field(default=None, max_length=120)
    disenadora: str = Field(default="", max_length=80)
    # Reescrituras de texto (engine/prosa.py): idioma -> clave del original -> texto.
    # `tono` es la etiqueta de lo ultimo que se reescribio; el texto sale de `prosa`.
    tono: Literal["abreviado", "desarrollado", "principiante"] = "abreviado"
    prosa: dict[str, dict[str, str]] = Field(default_factory=dict)

    @field_validator("prosa")
    @classmethod
    def _prosa_acotada(cls, value: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
        if sum(len(v) for v in value.values()) > 600 or any(
            len(text) > 2500 for texts in value.values() for text in texts.values()
        ):
            raise ValueError("demasiado texto reescrito")
        return value


@dataclass(frozen=True)
class OpcionGrafico:
    id: str  # estable mientras no cambien el patron ni los talles
    kind: str  # "puntos" | "guarda" | "canesu" | "aumentos"
    nombre: str


def _group(blocks: tuple[Block, ...]) -> tuple[list[Block], dict[Seccion, list[Block]]]:
    """Parte los bloques por encabezado. Un PAGE_BREAK justo antes de un
    encabezado pertenece a la seccion que abre. Las secciones con la misma
    clave se unen (los graficos pueden tener dos encabezados)."""
    head: list[Block] = []
    groups: dict[Seccion, list[Block]] = {}
    current: list[Block] = head
    pending: list[Block] = []
    for block in blocks:
        if block.kind is BlockKind.PAGE_BREAK:
            pending.append(block)
            continue
        if block.kind is BlockKind.DOC_HEADING and block.label in _KEYS:
            current = groups.setdefault(_KEYS[block.label], [])
            current.extend(pending)
            pending = []
        else:
            current.extend(pending)
            pending = []
        current.append(block)
    current.extend(pending)
    return head, groups


def secciones(document: PatternDocument) -> list[Seccion]:
    """Secciones presentes, en el orden actual del documento."""
    return list(_group(document.blocks)[1])


def _items(blocks: list[Block]) -> list[tuple[str | None, list[Block]]]:
    """Parte los graficos: cada grafico con las notas que le siguen. El primer
    elemento (id None) es lo anterior al primer grafico (encabezados)."""
    items: list[tuple[str | None, list[Block]]] = [(None, [])]
    for block in blocks:
        if block.kind in _CHART_KINDS:
            items.append((f"@{block.kind.name}:{block.text}", [block]))
        else:
            items[-1][1].append(block)
    return items


def _chart_id(document: PatternDocument, raw: str) -> tuple[str, str, str]:
    """(id estable, tipo, nombre legible) de un grafico del documento."""
    kind, _, text = raw[1:].partition(":")
    if kind == "YOKE_CHART":
        return "canesu-completo", "canesu", "Gráfico completo del canesú"
    if kind == "COLORWORK_CHART":
        chart = document.colorwork_charts[int(text)]
        return f"guarda-{chart.number}", "guarda", f"Guarda {chart.number} ({chart.motif})"
    if kind == "ROUND_CHART":
        return f"aumentos-{text}", "aumentos", f"Aumentos de {text}"
    return f"puntos-{text}", "puntos", f"Gráfico de puntos {int(text) + 1}"


def catalogo(document: PatternDocument) -> list[OpcionGrafico]:
    """Graficos que este documento tiene y que la receta puede ocultar."""
    _, groups = _group(document.blocks)
    found = []
    for raw, _ in _items(groups.get(Seccion.GRAFICOS, []))[1:]:
        assert raw is not None
        found.append(OpcionGrafico(*_chart_id(document, raw)))
    return found


def _luminance(hex_color: str) -> float:
    def channel(value: int) -> float:
        c = value / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (int(hex_color[i : i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contraste_sobre_blanco(hex_color: str) -> float:
    return 1.05 / (_luminance(hex_color) + 0.05)


def validar_receta(
    receta: Receta,
    patterns: list[Pattern],
    document: PatternDocument | None = None,
    fotos: tuple[str, ...] = (),
) -> list[str]:
    """Problemas de la receta (vacio = valida). Mensajes para el agente."""
    problems: list[str] = []
    if len(set(receta.orden)) != len(receta.orden):
        problems.append("orden: hay secciones repetidas")
    sizes = [p.meta.size for p in patterns]
    if receta.talles != "todos":
        unknown = [s for s in receta.talles if s not in sizes]
        if unknown or not receta.talles:
            problems.append(f"talles: desconocidos {unknown}; disponibles {sizes}")
    chosen = sizes if receta.talles == "todos" else list(receta.talles)
    if receta.resaltar is not None and receta.resaltar not in chosen:
        problems.append(f"resaltar: {receta.resaltar!r} no está entre los talles elegidos")
    accent = receta.estilo.acento
    if accent is not None:
        if not _HEX.match(accent):
            problems.append("acento: debe ser #rrggbb")
        elif contraste_sobre_blanco(accent) < MIN_CONTRAST:
            problems.append("acento: contraste insuficiente sobre blanco (mínimo 4,5)")
    bad_ids = sorted(i for i in receta.portada.usa() if not _FOTO.match(i) or i not in fotos)
    if bad_ids:
        problems.append(f"portada: fotos que no existen {bad_ids}; hay {list(fotos)}")
    if receta.titulo is not None and (not receta.titulo.strip() or re.search(r"\d", receta.titulo)):
        problems.append("titulo: no puede estar vacío ni llevar números (los números salen del patrón)")
    if document is not None:
        present = set(secciones(document))
        blocked = sorted(s.value for s in receta.ocultas & OBLIGATORIAS & present)
        if blocked:
            problems.append(f"ocultas: no se pueden ocultar {blocked} (son necesarias para tejer)")
        ids = {o.id for o in catalogo(document)}
        missing = sorted(receta.graficos_ocultos - ids)
        if missing:
            problems.append(f"graficos_ocultos: no existen {missing}; hay {sorted(ids)}")
    return problems


def aplicar_receta(document: PatternDocument, receta: Receta) -> PatternDocument:
    """Reordena y oculta secciones y graficos. Con la receta por defecto el
    resultado tiene los mismos bloques que `document`."""
    head, groups = _group(document.blocks)
    for section in receta.ocultas - OBLIGATORIAS:
        groups.pop(section, None)
    if Seccion.GRAFICOS in groups and receta.graficos_ocultos:
        kept: list[Block] = []
        for raw, item in _items(groups[Seccion.GRAFICOS]):
            if raw is None or _chart_id(document, raw)[0] not in receta.graficos_ocultos:
                kept.extend(item)
        groups[Seccion.GRAFICOS] = kept
    natural = list(groups)
    order = [s for s in receta.orden if s in groups]
    order += [s for s in natural if s not in order]
    blocks = tuple(head) + tuple(b for s in order for b in groups[s])
    letters = {"auto": None, "letras": True, "valores": False}[receta.esquema]
    result = replace(
        document,
        blocks=blocks,
        schematic_letters=letters,
        title=receta.titulo.strip() if receta.titulo else document.title,
    )
    return aplicar_prosa(result, receta.prosa.get(document.language, {}))


def componer(
    patterns: list[Pattern],
    receta: Receta,
    *,
    lang: str | None = None,
    today: date | None = None,
    fotos: tuple[str, ...] = (),
) -> PatternDocument:
    """Documento final: patrones verificados + receta. Lanza ValueError si la
    receta es invalida (el llamador decide como mostrarlo)."""
    first = build_document(patterns, lang=lang, today=today)
    problems = validar_receta(receta, patterns, first, fotos)
    if problems:
        raise ValueError("; ".join(problems))
    chosen = (
        patterns
        if receta.talles == "todos"
        else [p for p in patterns if p.meta.size in receta.talles]
    )
    document = build_document(chosen, highlight=receta.resaltar, lang=lang, today=today)
    return aplicar_receta(document, receta)
