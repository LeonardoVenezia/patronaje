"""Proyecto = prenda + parametros + receta, y las acciones cerradas que lo editan.

Es la unica puerta de entrada de los cambios (del agente y de los tests): cada
accion tiene un esquema cerrado y ninguna acepta numeros de un patron. Los
patrones no se guardan; se regeneran y se verifican desde `(spec, params)`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import date
from functools import lru_cache
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from engine.document import PatternDocument
from engine.garments import generate_size_set
from engine.ir import Pattern
from engine.prosa import clave, glosario, mismas_cifras, unidades
from engine.recipe import (
    Estilo,
    OpcionGrafico,
    Receta,
    Seccion,
    catalogo,
    componer,
    secciones,
)
from engine.simulator import simulate
from engine.spec import GarmentSpec, Language, PatternParams


class ProyectoError(ValueError):
    """Una edicion o un patron que no se puede aceptar; el mensaje es para la persona."""


@dataclass(frozen=True)
class Estado:
    spec: GarmentSpec
    params: PatternParams
    receta: Receta
    fotos: tuple[str, ...] = ()  # ids de las fotos del proyecto (viven en el almacen, no en la receta)


# ---------------------------------------------------------------------------
# Acciones (esquemas cerrados).
# ---------------------------------------------------------------------------


class _Accion(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OrdenarSecciones(_Accion):
    accion: Literal["ordenar_secciones"]
    orden: list[Seccion]


class MostrarOcultar(_Accion):
    accion: Literal["mostrar_ocultar"]
    seccion: Seccion
    visible: bool


class MostrarOcultarGrafico(_Accion):
    accion: Literal["mostrar_ocultar_grafico"]
    id: str
    visible: bool


class CambiarEsquema(_Accion):
    accion: Literal["cambiar_esquema"]
    variante: Literal["auto", "letras", "valores"]


class CambiarEstilo(_Accion):
    accion: Literal["cambiar_estilo"]
    parche: dict[str, Any]  # claves de `Estilo`


class EditarPortada(_Accion):
    accion: Literal["editar_portada"]
    titulo: str | None = None
    disenadora: str | None = None
    restaurar_titulo: bool = False


class CambiarPortada(_Accion):
    accion: Literal["cambiar_portada"]
    parche: dict[str, Any]  # claves de `Portada`: fotos, fondo, fuente_titulo, decoraciones


class ElegirTalles(_Accion):
    accion: Literal["elegir_talles"]
    talles: Literal["todos"] | list[str]
    resaltar: str | None = None


class CambiarParametros(_Accion):
    accion: Literal["cambiar_parametros"]
    parche: dict[str, Any]  # claves de `PatternParams`: datos que dio la persona


class CambiarPrenda(_Accion):
    accion: Literal["cambiar_prenda"]
    parche: dict[str, Any]  # claves de `GarmentSpec`: correcciones de lo visto en la foto


class ReescribirTexto(_Accion):
    """Pedido de IA: se resuelve a `aplicar_prosa` (en `ai/agent.py`) antes de aplicar."""

    accion: Literal["reescribir_texto"]
    tono: Literal["desarrollado", "principiante"]
    secciones: Literal["todas"] | list[str] = "todas"  # ids de `unidades`
    indicacion: str = Field(default="", max_length=200)
    idioma: Language | None = None  # None = el del documento


class AplicarProsa(_Accion):
    accion: Literal["aplicar_prosa"]
    idioma: Language
    tono: Literal["desarrollado", "principiante"]
    textos: dict[str, str] = Field(max_length=400)  # clave del original -> texto


class RestaurarTexto(_Accion):
    accion: Literal["restaurar_texto"]
    idioma: Language | Literal["todos"] = "todos"


Accion = Annotated[
    OrdenarSecciones
    | MostrarOcultar
    | MostrarOcultarGrafico
    | CambiarEsquema
    | CambiarEstilo
    | EditarPortada
    | CambiarPortada
    | ElegirTalles
    | CambiarParametros
    | CambiarPrenda
    | ReescribirTexto
    | AplicarProsa
    | RestaurarTexto,
    Field(discriminator="accion"),
]
ACCIONES: TypeAdapter[Accion] = TypeAdapter(Accion)


def leer_acciones(raw: list[dict[str, Any]]) -> list[Accion]:
    try:
        return [ACCIONES.validate_python(item) for item in raw]
    except ValidationError as exc:
        raise ProyectoError(_explicar(exc)) from exc


def _explicar(exc: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(p) for p in e['loc']) or 'valor'}: {e['msg']}" for e in exc.errors()
    )


def _parchar[M: BaseModel](modelo: M, parche: dict[str, Any], nombre: str) -> M:
    unknown = sorted(set(parche) - set(type(modelo).model_fields))
    if unknown:
        raise ProyectoError(f"{nombre}: campos desconocidos {unknown}")
    try:
        return type(modelo).model_validate({**modelo.model_dump(), **parche})
    except ValidationError as exc:
        raise ProyectoError(f"{nombre}: {_explicar(exc)}") from exc


def aplicar_accion(estado: Estado, accion: Accion) -> Estado:
    receta = estado.receta
    match accion:
        case OrdenarSecciones():
            return replace(estado, receta=receta.model_copy(update={"orden": accion.orden}))
        case MostrarOcultar():
            hidden = set(receta.ocultas)
            (hidden.discard if accion.visible else hidden.add)(accion.seccion)
            return replace(estado, receta=receta.model_copy(update={"ocultas": hidden}))
        case MostrarOcultarGrafico():
            hidden_charts = set(receta.graficos_ocultos)
            (hidden_charts.discard if accion.visible else hidden_charts.add)(accion.id)
            return replace(estado, receta=receta.model_copy(update={"graficos_ocultos": hidden_charts}))
        case CambiarEsquema():
            return replace(estado, receta=receta.model_copy(update={"esquema": accion.variante}))
        case CambiarEstilo():
            style = _parchar(receta.estilo, accion.parche, "estilo")
            return replace(estado, receta=receta.model_copy(update={"estilo": style}))
        case EditarPortada():
            update: dict[str, Any] = {}
            if accion.restaurar_titulo:
                update["titulo"] = None
            elif accion.titulo is not None:
                update["titulo"] = accion.titulo
            if accion.disenadora is not None:
                update["disenadora"] = accion.disenadora
            return replace(estado, receta=_validar_receta(receta, update))
        case CambiarPortada():
            cover = _parchar(receta.portada, accion.parche, "portada")
            return replace(estado, receta=_validar_receta(receta, {"portada": cover.model_dump()}))
        case ElegirTalles():
            chosen = accion.talles
            highlight = accion.resaltar
            if highlight is None and receta.resaltar is not None:
                keep = chosen == "todos" or receta.resaltar in chosen
                highlight = receta.resaltar if keep else None
            update = {"talles": chosen, "resaltar": highlight}
            return replace(estado, receta=_validar_receta(receta, update))
        case CambiarParametros():
            return replace(estado, params=_parchar(estado.params, accion.parche, "parametros"))
        case CambiarPrenda():
            return replace(estado, spec=_parchar(estado.spec, accion.parche, "prenda"))
        case ReescribirTexto():
            raise ProyectoError("reescribir_texto necesita la IA: lo resuelve el agente")
        case AplicarProsa():
            return replace(estado, receta=_con_prosa(estado, accion))
        case RestaurarTexto():
            kept = {} if accion.idioma == "todos" else {
                k: v for k, v in receta.prosa.items() if k != accion.idioma
            }
            update = {"prosa": kept, **({"tono": "abreviado"} if not kept else {})}
            return replace(estado, receta=_validar_receta(receta, update))
    raise ProyectoError("accion desconocida")  # pragma: no cover


def _con_prosa(estado: Estado, accion: AplicarProsa) -> Receta:
    """Acepta solo reescrituras de pasajes que existen y con las mismas cifras."""
    base = estado.receta.model_copy(update={"prosa": {}, "ocultas": set(), "graficos_ocultos": set()})
    doc = documento(replace(estado, receta=base), accion.idioma)
    glos = glosario(doc)
    originals = {clave(doc.blocks[i].text): doc.blocks[i].text for u in unidades(doc) for i in u.bloques}
    for key, text in accion.textos.items():
        if key not in originals:
            raise ProyectoError("reescritura de un pasaje que no existe (el patrón cambió)")
        if not mismas_cifras(originals[key], text, glos):
            raise ProyectoError("la reescritura cambia cifras del patrón: no se acepta")
    merged = {**estado.receta.prosa.get(accion.idioma, {}), **accion.textos}
    return _validar_receta(
        estado.receta,
        {"prosa": {**estado.receta.prosa, accion.idioma: merged}, "tono": accion.tono},
    )


def _validar_receta(receta: Receta, update: dict[str, Any]) -> Receta:
    try:
        return Receta.model_validate({**receta.model_dump(), **update})
    except ValidationError as exc:
        raise ProyectoError(f"receta: {_explicar(exc)}") from exc


def aplicar(estado: Estado, acciones: list[Accion]) -> Estado:
    """Aplica todas las acciones o ninguna: valida el resultado final entero
    (el patron se regenera y se verifica; la receta se valida contra el documento)."""
    if not acciones:
        raise ProyectoError("no hay acciones para aplicar")
    for accion in acciones:
        estado = aplicar_accion(estado, accion)
    documento(estado)  # lanza ProyectoError si el resultado no es entregable
    return estado


# ---------------------------------------------------------------------------
# Patrones verificados y documento.
# ---------------------------------------------------------------------------


@lru_cache(maxsize=32)
def _patrones(spec_json: str, params_json: str) -> tuple[Pattern, ...]:
    from engine.garments import GarmentError

    spec = GarmentSpec.model_validate_json(spec_json)
    params = PatternParams.model_validate_json(params_json)
    try:
        patterns = generate_size_set(spec, params)
    except GarmentError as exc:
        raise ProyectoError(f"no se pudo generar el patrón: {exc.key}") from exc
    for pattern in patterns:
        report = simulate(pattern)
        if not report.ok:
            issues = "; ".join(i.message for i in report.errors)
            raise ProyectoError(f"el patrón no cierra (talle {pattern.meta.size}): {issues}")
    return tuple(patterns)


def patrones(spec: GarmentSpec, params: PatternParams, lang: str | None = None) -> list[Pattern]:
    """Un patron verificado por talle, en el idioma pedido. Nunca devuelve uno sin simular."""
    if lang is not None and lang != params.idioma:
        params = params.model_copy(update={"idioma": lang})
    return list(_patrones(spec.model_dump_json(), params.model_dump_json()))


def documento(
    estado: Estado, lang: str | None = None, *, today: date | None = None
) -> PatternDocument:
    found = patrones(estado.spec, estado.params, lang)
    try:
        return componer(found, estado.receta, lang=lang, today=today, fotos=estado.fotos)
    except ValueError as exc:
        raise ProyectoError(str(exc)) from exc


@dataclass(frozen=True)
class Resumen:
    talles: list[str]
    secciones: list[Seccion]
    graficos: list[OpcionGrafico]
    titulo: str


def resumir(estado: Estado) -> Resumen:
    doc = documento(estado)
    return Resumen(list(doc.sizes), secciones(doc), catalogo(doc), doc.title)


def estado_desde_json(spec: str, params: str, receta: str) -> Estado:
    return Estado(
        GarmentSpec.model_validate_json(spec),
        PatternParams.model_validate_json(params),
        Receta.model_validate_json(receta),
    )


def estado_a_json(estado: Estado) -> tuple[str, str, str]:
    return (
        json.dumps(estado.spec.model_dump(mode="json"), ensure_ascii=False),
        json.dumps(estado.params.model_dump(mode="json"), ensure_ascii=False),
        json.dumps(estado.receta.model_dump(mode="json"), ensure_ascii=False),
    )


__all__ = [
    "Accion",
    "Estado",
    "Estilo",
    "ProyectoError",
    "aplicar",
    "documento",
    "leer_acciones",
    "patrones",
    "resumir",
]
