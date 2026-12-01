"""Agente: un JSON validado por turno, reparacion, transaccion y guardas de numeros."""

from __future__ import annotations

import json

import pytest

from ai.agent import Respuesta, contexto, turno
from ai.config import AIConfig
from ai.errors import AIError
from ai.fake import FakeAIClient
from ai.prompts.agent_v1 import AGENT_EXAMPLES
from engine.proyecto import Estado
from engine.recipe import Receta, Seccion
from engine.spec import (
    Category,
    Colorwork,
    ColorworkType,
    Construction,
    GarmentSpec,
    PatternParams,
    Technique,
)

CONFIG = AIConfig(provider="t", base_url="x", api_key="x", model="m")
FAKE = AIConfig(provider="none", base_url=None, api_key=None, model="fake", fake=True)


def _estado() -> Estado:
    spec = GarmentSpec(
        categoria=Category.PULLOVER,
        tecnica=Technique.CIRCULAR,
        construccion=Construction.YOKE,
        colorwork=Colorwork(tipo=ColorworkType.FAIR_ISLE, paleta=["#ffffff", "#222222"]),
    )
    return Estado(spec, PatternParams(talla="M"), Receta())


def _say(mensaje: str, acciones: list | None = None, pedidos: list | None = None) -> str:  # type: ignore[type-arg]
    return json.dumps({"mensaje": mensaje, "acciones": acciones or [], "pedidos": pedidos or []})


HIDE = {"accion": "mostrar_ocultar", "seccion": "descripcion", "visible": False}


def test_prompt_examples_are_valid() -> None:
    for _, answer in AGENT_EXAMPLES:
        Respuesta.model_validate(answer)


def test_context_describes_the_document_without_pattern_numbers() -> None:
    text = contexto(_estado())
    assert "canesu-completo" in text and "instrucciones" in text and "XS" in text
    assert "puntos" not in text


async def test_valid_turn_applies_actions() -> None:
    client = FakeAIClient(responses=[_say("Listo, saqué la descripción.", [HIDE])])
    result = await turno(_estado(), [], "sacá la descripción", config=CONFIG, client=client)
    assert result.estado is not None and Seccion.DESCRIPCION in result.estado.receta.ocultas
    assert result.acciones == [HIDE] and result.intentos == 1 and result.error is None
    assert client.calls[0].response_format == {"type": "json_object"}


async def test_invalid_action_is_repaired_with_the_error() -> None:
    bad = {"accion": "mostrar_ocultar", "seccion": "instrucciones", "visible": False}
    client = FakeAIClient(responses=[_say("ok", [bad]), _say("Listo.", [HIDE])])
    result = await turno(_estado(), [], "sacá la descripción", config=CONFIG, client=client)
    assert result.intentos == 2 and result.estado is not None
    repair = client.calls[1].messages[-1].parts[0].text  # type: ignore[union-attr]
    assert "instrucciones" in repair and "no se pueden ocultar" in repair


async def test_garbage_three_times_changes_nothing() -> None:
    client = FakeAIClient(responses=["no es json", '{"mensaje": ""}', _say("x", [{"accion": "borrar"}])])
    result = await turno(_estado(), [], "hacé algo", config=CONFIG, client=client)
    assert result.estado is None and result.acciones == [] and result.error and result.intentos == 3
    assert len(client.calls) == 3


async def test_ai_failure_is_reported_honestly() -> None:
    class Down(FakeAIClient):
        async def complete(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            raise AIError("sin red")

    result = await turno(_estado(), [], "hola", config=CONFIG, client=Down())
    assert result.estado is None and "No pude" in result.mensaje and result.error == "sin red"


async def test_numbers_in_params_must_come_from_the_person() -> None:
    patch = {"accion": "cambiar_parametros", "parche": {"ease_cm": 5}}
    invented = FakeAIClient(responses=[_say("ok", [patch])] * 3)
    refused = await turno(_estado(), [], "dame más holgura", config=CONFIG, client=invented)
    assert refused.estado is None and "no lo escribio la persona" in (refused.error or "")
    told = FakeAIClient(responses=[_say("Pasé la holgura a 5 cm.", [patch])])
    ok = await turno(_estado(), [], "quiero 5 cm de holgura", config=CONFIG, client=told)
    assert ok.estado is not None and ok.estado.params.ease_cm == 5


async def test_message_cannot_invent_numbers() -> None:
    client = FakeAIClient(responses=[_say("Quedó con 120 puntos en el canesú.", [HIDE])] * 3)
    result = await turno(_estado(), [], "sacá la descripción", config=CONFIG, client=client)
    assert result.estado is None and "120" in (result.error or "")
    fine = FakeAIClient(responses=[_say("Listo, el talle M queda resaltado.", [HIDE])])
    assert (await turno(_estado(), [], "sacá la descripción", config=CONFIG, client=fine)).estado


async def test_request_without_action_records_it() -> None:
    answer = _say(
        "Ese gráfico no existe todavía.", [],
        [{"tipo": "grafico_faltante", "descripcion": "símbolos de crochet"}],
    )
    result = await turno(_estado(), [], "gráfico de símbolos", config=CONFIG, client=FakeAIClient(responses=[answer]))
    assert result.estado is None and result.pedidos[0].tipo == "grafico_faltante"


async def test_history_reaches_the_model() -> None:
    client = FakeAIClient(responses=[_say("Listo.", [HIDE])])
    await turno(_estado(), [("persona", "hola"), ("asistente", "¡Hola!")], "sacá la descripción",
                config=CONFIG, client=client)
    prompt = client.calls[0].messages[-1].parts[0].text  # type: ignore[union-attr]
    assert "persona: hola" in prompt and "sacá la descripción" in prompt


@pytest.mark.parametrize(
    ("texto", "check"),
    [
        ("sacá la descripción y la ficha técnica", lambda r: {Seccion.DESCRIPCION, Seccion.FICHA} <= r.ocultas),
        ("poné el esquema con letras", lambda r: r.esquema == "letras"),
        ("quiero un estilo minimal para imprimir en blanco y negro",
         lambda r: r.estilo.tema == "minimal" and r.estilo.imprimir_bn),
        ('cambiá el título: "Pullover de Marcela"', lambda r: r.titulo == "Pullover de Marcela"),
        ("ocultá el gráfico del canesú", lambda r: "canesu-completo" in r.graficos_ocultos),
    ],
)
async def test_basic_mode_understands_common_requests(texto: str, check) -> None:  # type: ignore[no-untyped-def]
    result = await turno(_estado(), [], texto, config=FAKE)
    assert result.modo == "basico" and result.estado is not None, result.mensaje
    assert check(result.estado.receta)


async def test_basic_mode_is_honest_when_it_does_not_understand() -> None:
    result = await turno(_estado(), [], "hacelo más lindo", config=FAKE)
    assert result.estado is None and "No entendí" in result.mensaje
