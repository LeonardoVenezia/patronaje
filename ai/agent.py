"""Agente del taller: una conversacion que edita la presentacion del documento.

La IA interpreta; el codigo calcula; el agente edita la presentacion. Cada turno
es UN solo JSON validado (mensaje + acciones + pedidos), con hasta 2 reparaciones
y una transaccion: si algo no valida, no se aplica nada. Los numeros de un
patron no pasan por aca: los parches de parametros solo pueden llevar numeros
que la persona escribio, y el mensaje no puede inventar numeros.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ai.agent_basic import interpretar_basico
from ai.client import AIClient, OpenAICompatibleClient
from ai.config import AIConfig
from ai.errors import AIError
from ai.extractor import _parse_json
from ai.fake import FakeAIClient
from ai.prompts.agent_v1 import (
    AGENT_EXAMPLES,
    AGENT_PROMPT_VERSION,
    AGENT_REPAIR_PROMPT,
    AGENT_SYSTEM_PROMPT,
)
from ai.prose import reescribir
from ai.types import Message, Usage
from ai.writer import _normalize, extract_numbers, unknown_numbers
from engine.blocks import BlockKind
from engine.prosa import clave, glosario, unidades
from engine.proyecto import (
    Accion,
    AplicarProsa,
    CambiarParametros,
    CambiarPrenda,
    Estado,
    ProyectoError,
    ReescribirTexto,
    aplicar,
    documento,
)
from engine.recipe import catalogo, secciones

MAX_REPAIRS = 2
HISTORY_LINES = 8


class _SinRescritura(Exception):
    """No se pudo reescribir nada conservando las cifras: no se reintenta."""


class Pedido(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tipo: Literal["grafico_faltante", "error_contenido", "estilo", "imagen_faltante", "otro"]
    descripcion: str = Field(min_length=1, max_length=300)


class Respuesta(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mensaje: str = Field(min_length=1, max_length=800)
    acciones: list[Accion] = Field(default_factory=list, max_length=12)
    pedidos: list[Pedido] = Field(default_factory=list, max_length=3)


@dataclass(frozen=True)
class ResultadoTurno:
    mensaje: str
    acciones: list[dict[str, Any]]  # las aplicadas, listas para guardar
    estado: Estado | None  # None = no hubo cambios
    pedidos: list[Pedido] = field(default_factory=list)
    intentos: int = 1
    usage: Usage = field(default_factory=Usage)
    modo: Literal["ia", "basico"] = "ia"
    error: str | None = None


def contexto(estado: Estado) -> str:
    """Estado del documento en texto: lo unico que el modelo sabe del patron."""
    doc = documento(estado)
    receta = estado.receta
    hidden = {s.value for s in receta.ocultas}
    present = [f"{s.value}{' (oculta)' if s.value in hidden else ''}" for s in secciones(doc)]
    shown = {s.value for s in secciones(doc)}
    present += [f"{h} (oculta)" for h in sorted(hidden - shown)]  # ocultas ya fuera del documento
    charts = [f"{g.id} ({g.nombre})" for g in catalogo(doc)]
    spec = estado.spec
    warnings = [b.text for b in doc.blocks if b.kind is BlockKind.WARNING][:4]
    lines = [
        f"Prenda: {spec.categoria.value}, tecnica {spec.tecnica.value}"
        + (f", construccion {spec.construccion.value}" if spec.construccion else ""),
        f"Idioma del documento: {estado.params.idioma}; unidades: {estado.params.unidades}; "
        f"hilo: {estado.params.peso_hilo.value}; talle base: {estado.params.talla}",
        f"Talles en el documento: {', '.join(doc.sizes)}; resaltado: {receta.resaltar or 'ninguno'}",
        f"Titulo: {doc.title}; disenadora: {receta.disenadora or '(sin nombre)'}",
        f"Secciones en orden: {', '.join(present)}",
        f"Graficos: {', '.join(charts) if charts else '(ninguno)'}"
        + (f"; ocultos: {', '.join(sorted(receta.graficos_ocultos))}" if receta.graficos_ocultos else ""),
        "Fotos del proyecto (en el orden en que se subieron): "
        + (", ".join(estado.fotos) or "(ninguna)")
        + f"; portada: {receta.portada.model_dump_json(exclude_defaults=True)}",
        f"Esquema: {receta.esquema}; estilo: {receta.estilo.model_dump_json()}",
        f"Tono del texto: {receta.tono} (reescrito en: {', '.join(sorted(receta.prosa)) or 'ningun idioma'})",
        "Pasajes de texto reescribibles (id = nombre): "
        + ", ".join(f"{u.id} = {u.nombre}" for u in unidades(doc)),
    ]
    if warnings:
        lines.append("Avisos del sistema: " + " | ".join(warnings))
    return "\n".join(lines)


def _numeric_values(value: object) -> list[float]:
    if isinstance(value, bool):
        return []
    if isinstance(value, int | float):
        return [float(value)]
    if isinstance(value, dict):
        return [n for v in value.values() for n in _numeric_values(v)]
    if isinstance(value, list):
        return [n for v in value for n in _numeric_values(v)]
    return []


def _check_numbers(respuesta: Respuesta, said: set[float], known: set[float]) -> None:
    """Ningun numero sale del modelo: los de los parches los dijo la persona y
    los del mensaje ya estaban en la conversacion o en el estado."""
    for accion in respuesta.acciones:
        if isinstance(accion, CambiarParametros | CambiarPrenda):
            invented = sorted({_normalize(n) for n in _numeric_values(accion.parche)} - said)
            if invented:
                shown = ", ".join(f"{n:g}" for n in invented)
                raise ProyectoError(
                    f"el numero {shown} no lo escribio la persona: preguntale en vez de usarlo"
                )
    bad = unknown_numbers(respuesta.mensaje, said | known)
    if bad:
        raise ProyectoError(
            "el mensaje tiene numeros que no estan en la conversacion ni en el estado: "
            + ", ".join(f"{n:g}" for n in bad)
        )


def _prompt(estado: Estado, historial: list[tuple[str, str]], texto: str) -> list[Message]:
    shots = "\n".join(
        f"Persona: {user}\nRespuesta: {_json(answer)}" for user, answer in AGENT_EXAMPLES
    )
    recent = "\n".join(f"{rol}: {t}" for rol, t in historial[-HISTORY_LINES:]) or "(sin mensajes)"
    return [
        Message.system(AGENT_SYSTEM_PROMPT + "\nEJEMPLOS\n" + shots),
        Message.user_text(
            f"ESTADO DEL DOCUMENTO\n{contexto(estado)}\n\nCONVERSACION RECIENTE\n{recent}\n\n"
            f"PEDIDO DE LA PERSONA\n{texto}"
        ),
    ]


async def _resolver(
    acciones: list[Accion], estado: Estado, client: AIClient, config: AIConfig
) -> tuple[list[Accion], Usage, str]:
    """Convierte cada `reescribir_texto` en un `aplicar_prosa` ya validado."""
    if not any(isinstance(a, ReescribirTexto) for a in acciones):
        return acciones, Usage(), ""
    resolved: list[Accion] = []
    usage = Usage()
    note = ""
    for accion in acciones:
        if not isinstance(accion, ReescribirTexto):
            resolved.append(accion)
            continue
        lang = accion.idioma or estado.params.idioma
        doc = documento(estado, lang)  # los ids y el texto son los de ese idioma
        glos = glosario(doc)
        units = {u.id: u for u in unidades(doc)}
        chosen = list(units) if accion.secciones == "todas" else accion.secciones
        unknown = [c for c in chosen if c not in units]
        if unknown:
            raise ProyectoError(f"pasajes desconocidos {unknown}; hay {sorted(units)}")
        blocks = [doc.blocks[i].text for c in chosen for i in units[c].bloques]
        done = await reescribir(
            blocks, glos, tono=accion.tono, indicacion=accion.indicacion, client=client, config=config
        )
        usage = _merge(usage, done.usage)
        texts = {clave(o): n for o, n in zip(blocks, done.textos, strict=True) if n and n != o}
        kept = sum(1 for n in done.textos if n is None)
        if not texts:
            raise _SinRescritura
        if kept:
            note = f" ({kept} de {len(blocks)} pasajes quedaron con el texto original: no pude reescribirlos sin riesgo de cambiar cifras.)"
        resolved.append(
            AplicarProsa(accion="aplicar_prosa", idioma=lang, tono=accion.tono, textos=texts)
        )
    return resolved, usage, note


def _json(value: object) -> str:
    import json

    return json.dumps(value, ensure_ascii=False)


def _merge(total: Usage, extra: Usage) -> Usage:
    return Usage(
        total.prompt_tokens + extra.prompt_tokens,
        total.completion_tokens + extra.completion_tokens,
        total.total_tokens + extra.total_tokens,
        total.cost_usd + extra.cost_usd,
    )


async def turno(
    estado: Estado,
    historial: list[tuple[str, str]],
    texto: str,
    *,
    config: AIConfig,
    client: AIClient | None = None,
) -> ResultadoTurno:
    """Un turno de conversacion. `historial`: [(rol, texto)] mas reciente al final.
    Sin IA configurada (o con FAKE_AI=1) responde el interprete basico."""
    modo: Literal["ia", "basico"] = "ia"
    own_client = client is None
    if client is None:
        if config.fake:
            modo = "basico"
            client = FakeAIClient(handler=lambda *_: _json(interpretar_basico(texto, estado)))
        else:
            client = OpenAICompatibleClient(config)
    said = {
        _normalize(n) for line in [*(t for r, t in historial if r == "persona"), texto]
        for n in extract_numbers(line)
    }
    known = {_normalize(n) for n in extract_numbers(contexto(estado))}
    messages = _prompt(estado, historial, texto)
    usage = Usage()
    error = "sin respuesta"
    try:
        for intento in range(1, MAX_REPAIRS + 2):
            try:
                response = await client.complete(
                    messages,
                    model=config.model_for("agent"),
                    response_format={"type": "json_object"},
                    temperature=0.2,
                    max_tokens=1200,
                )
            except AIError as exc:
                error = str(exc)
                break
            usage = _merge(usage, response.usage)
            try:
                respuesta = Respuesta.model_validate(_parse_json(response.text))
                _check_numbers(respuesta, said, known)
                acciones, extra, note = await _resolver(respuesta.acciones, estado, client, config)
                usage = _merge(usage, extra)
                nuevo = aplicar(estado, acciones) if acciones else None
                return ResultadoTurno(
                    mensaje=respuesta.mensaje.strip() + note,
                    acciones=[a.model_dump(mode="json", exclude_none=True) for a in acciones],
                    estado=nuevo,
                    pedidos=respuesta.pedidos,
                    intentos=intento,
                    usage=usage,
                    modo=modo,
                )
            except _SinRescritura:
                return ResultadoTurno(
                    mensaje="No pude reescribir ese texto sin riesgo de cambiar alguna cifra del "
                    "patrón, así que dejé el texto original. Probá con una sección más chica.",
                    acciones=[],
                    estado=None,
                    intentos=intento,
                    usage=usage,
                    modo=modo,
                    error="reescritura sin cifras validas",
                )
            except (ValueError, ValidationError) as exc:  # ProyectoError es ValueError
                error = _short(exc)
                messages = [*messages, Message.text("assistant", response.text),
                            Message.user_text(AGENT_REPAIR_PROMPT.format(error=error))]
    finally:
        if own_client:
            await client.aclose()
    return ResultadoTurno(
        mensaje="No pude aplicar ese cambio sin riesgo de dejar el documento mal. "
        "No toqué nada; ¿me lo pedís de otra forma?",
        acciones=[],
        estado=None,
        intentos=MAX_REPAIRS + 1,
        usage=usage,
        modo=modo,
        error=error,
    )


def _short(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        return "; ".join(
            f"{'.'.join(str(p) for p in e['loc']) or 'valor'}: {e['msg']}" for e in exc.errors()
        )[:700]
    return str(exc)[:700]


__all__ = ["AGENT_PROMPT_VERSION", "Pedido", "Respuesta", "ResultadoTurno", "contexto", "turno"]
