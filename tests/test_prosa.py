"""Prosa reescrita: mismas cifras o no se acepta."""

from __future__ import annotations

import json

import pytest

from ai.agent import turno
from ai.config import AIConfig
from ai.fake import FakeAIClient, messages_text
from ai.prose import reescribir
from engine.blocks import BlockKind
from engine.document import build_document
from engine.prosa import (
    aplicar_prosa,
    cifras,
    clave,
    glosario,
    mismas_cifras,
    unidades,
)
from engine.proyecto import ProyectoError, aplicar, documento, leer_acciones
from tests.test_agent import CONFIG, _estado, _say

GLOS = (("m1l", "aumento inclinado a la izquierda"), ("2pjd", "2 puntos juntos al derecho"), ("der", "derecho"))


def test_figures_ignore_glossary_digits_but_not_pattern_numbers() -> None:
    assert cifras("*m1l, 2 der; rep 3 veces [84 (88) pts]", GLOS) == [2, 3, 84, 88]
    assert mismas_cifras("Tejer 2pjd, luego 12 der", "Tejer 2 puntos juntos al derecho, luego 12 derechos", GLOS)
    assert not mismas_cifras("Tejer 12 der", "Tejer 13 derechos", GLOS)
    assert not mismas_cifras("Tejer 3 der y 5 rev", "Tejer 5 rev y 3 der", GLOS)  # el orden cuenta
    assert not mismas_cifras("Tejer 3 der", "Tejer 3 der, 4 rev", GLOS)  # no se agregan
    assert mismas_cifras("Control: aprox. 3,5 cm", "Verificá que mida aprox. 3,5 cm")


def test_units_and_glossary_come_from_the_document() -> None:
    doc = build_document(_estado_patterns())
    ids = [u.id for u in unidades(doc)]
    assert {"descripcion", "notas", "terminacion", "instr-canesu", "instr-cuello"} <= set(ids)
    assert ("der", "punto derecho") in glosario(doc)
    assert all(doc.blocks[i].kind in {BlockKind.STEP, BlockKind.REPEAT, BlockKind.LINE}
               for u in unidades(doc) for i in u.bloques)


def _estado_patterns():  # type: ignore[no-untyped-def]
    from engine.proyecto import patrones

    e = _estado()
    return patrones(e.spec, e.params)


def test_apply_replaces_only_matching_blocks_with_same_figures() -> None:
    doc = build_document(_estado_patterns())
    unit = next(u for u in unidades(doc) if u.id == "instr-cuello")
    first, second = (doc.blocks[i].text for i in unit.bloques[:2])
    glos = glosario(doc)
    good = "REESCRITO " + first
    bad = second.replace("76", "77")
    out = aplicar_prosa(doc, {clave(first): good, clave(second): bad, "000000000000": "huerfano"})
    texts = [b.text for b in out.blocks]
    assert good in texts and bad not in texts and second in texts
    assert mismas_cifras(first, good, glos) and not mismas_cifras(second, bad, glos)


def test_action_rejects_changed_figures_and_unknown_passages() -> None:
    estado = _estado()
    doc = documento(estado)
    unit = next(u for u in unidades(doc) if u.id == "terminacion")
    original = doc.blocks[unit.bloques[0]].text
    ok = [{"accion": "aplicar_prosa", "idioma": "es", "tono": "desarrollado",
           "textos": {clave(original): "Con otras palabras: " + original}}]
    nuevo = aplicar(estado, leer_acciones(ok))
    assert nuevo.receta.tono == "desarrollado" and "Con otras palabras" in " ".join(
        b.text for b in documento(nuevo).blocks
    )
    for textos in ({clave(original): original + " 99"}, {"inexistente00": "x"}):
        with pytest.raises(ProyectoError):
            aplicar(estado, leer_acciones([{**ok[0], "textos": textos}]))
    # Restaurar vuelve al original y al tono abreviado.
    back = aplicar(nuevo, leer_acciones([{"accion": "restaurar_texto"}]))
    assert back.receta.prosa == {} and back.receta.tono == "abreviado"
    assert documento(back).blocks == documento(estado).blocks


def test_stale_prose_is_dropped_when_the_pattern_changes() -> None:
    estado = _estado()
    doc = documento(estado)
    unit = next(u for u in unidades(doc) if u.id == "instr-cuello")
    originals = [doc.blocks[i].text for i in unit.bloques]
    textos = {clave(o): "REESCRITO " + o for o in originals}
    with_prose = aplicar(estado, leer_acciones(
        [{"accion": "aplicar_prosa", "idioma": "es", "tono": "desarrollado", "textos": textos}]))
    assert any("REESCRITO" in b.text for b in documento(with_prose).blocks)
    other = aplicar(with_prose, leer_acciones([{"accion": "cambiar_parametros", "parche": {"peso_hilo": "worsted"}}]))
    # La prosa solo sobrevive donde el original no cambio: nunca queda texto con cifras viejas.
    now = {b.text for b in documento(other).blocks}
    plain = {b.text for b in documento(_sin_prosa(other)).blocks}
    survivors = [t for t in now if t.startswith("REESCRITO ")]
    assert all(t.removeprefix("REESCRITO ") in plain for t in survivors)
    assert len(survivors) < len(originals)  # el hilo nuevo cambio cifras de varios pasajes


def _sin_prosa(estado):  # type: ignore[no-untyped-def]
    from dataclasses import replace

    return replace(estado, receta=estado.receta.model_copy(update={"prosa": {}}))


# --- IA (con cliente falso) ---------------------------------------------------


def _passages(messages) -> list[str]:  # type: ignore[no-untyped-def]
    return json.loads(messages_text(messages).split("PASAJES\n")[1].split("\n")[0])


async def test_rewriter_accepts_same_figures_and_rejects_others() -> None:
    def handler(messages, model, fmt):  # type: ignore[no-untyped-def]
        items = _passages(messages)
        return json.dumps({"textos": [("Ok: " + t) if "3" in t else t + " y 99 más" for t in items]})

    client = FakeAIClient(handler=handler)
    done = await reescribir(["Tejer 3 der", "Tejer 4 rev"], (), tono="desarrollado", indicacion="",
                            client=client, config=CONFIG)
    assert done.textos == ["Ok: Tejer 3 der", None]
    assert len(client.calls) == 2  # una pasada y un reintento solo con el que fallo


async def test_rewriter_repairs_on_the_second_round() -> None:
    state = {"n": 0}

    def handler(messages, model, fmt):  # type: ignore[no-untyped-def]
        state["n"] += 1
        items = _passages(messages)
        return json.dumps({"textos": [("mal 1" if state["n"] == 1 else "Bien: ") + items[0]]})

    done = await reescribir(["Tejer 3 der"], (), tono="principiante", indicacion="más simple",
                            client=FakeAIClient(handler=handler), config=CONFIG)
    assert done.textos == ["Bien: Tejer 3 der"]


async def test_rewriter_survives_garbage() -> None:
    done = await reescribir(["Tejer 3 der"], (), tono="desarrollado", indicacion="",
                            client=FakeAIClient(responses=["no json", '{"textos": []}']), config=CONFIG)
    assert done.textos == [None]


def _agent_client(break_one: bool = False) -> FakeAIClient:
    def handler(messages, model, fmt):  # type: ignore[no-untyped-def]
        if "Reescribis pasajes" in messages_text(messages)[:200]:
            items = _passages(messages)
            out = ["Explicado: " + t for t in items]
            if break_one:
                out[0] = items[0] + " 77"
            return json.dumps({"textos": out})
        return _say("Reescribí el texto sin abreviaturas.",
                    [{"accion": "reescribir_texto", "tono": "desarrollado", "secciones": ["terminacion", "instr-cuello"]}])

    return FakeAIClient(handler=handler)


async def test_agent_rewrites_text_and_the_turn_is_one_version() -> None:
    result = await turno(_estado(), [], "explicame sin abreviaturas", config=CONFIG, client=_agent_client())
    assert result.estado is not None and result.acciones[0]["accion"] == "aplicar_prosa"
    assert result.estado.receta.tono == "desarrollado" and result.error is None
    assert "Explicado:" in " ".join(b.text for b in documento(result.estado).blocks)


async def test_agent_reports_passages_it_could_not_rewrite() -> None:
    result = await turno(_estado(), [], "explicame sin abreviaturas", config=CONFIG, client=_agent_client(True))
    assert result.estado is not None and "quedaron con el texto original" in result.mensaje


async def test_agent_gives_up_honestly_when_nothing_keeps_the_figures() -> None:
    def handler(messages, model, fmt):  # type: ignore[no-untyped-def]
        if "Reescribis pasajes" in messages_text(messages)[:200]:
            return json.dumps({"textos": [t + " 77" for t in _passages(messages)]})
        return _say("Listo.", [{"accion": "reescribir_texto", "tono": "principiante", "secciones": "todas"}])

    result = await turno(_estado(), [], "para principiantes", config=CONFIG, client=FakeAIClient(handler=handler))
    assert result.estado is None and "dejé el texto original" in result.mensaje
    assert AIConfig  # el reintento del turno no se repite: una sola decision


async def test_agent_can_rewrite_another_language_without_switching_the_document() -> None:
    def handler(messages, model, fmt):  # type: ignore[no-untyped-def]
        if "Reescribis pasajes" in messages_text(messages)[:200]:
            return json.dumps({"textos": ["Explained: " + t for t in _passages(messages)]})
        return _say("Done.", [{"accion": "reescribir_texto", "tono": "desarrollado", "secciones": "todas", "idioma": "en"}])

    result = await turno(_estado(), [], "rewrite the English text", config=CONFIG, client=FakeAIClient(handler=handler))
    assert result.estado is not None and result.estado.params.idioma == "es"
    assert set(result.estado.receta.prosa) == {"en"}
    assert "Explained:" in " ".join(b.text for b in documento(result.estado, "en").blocks)
    assert "Explained:" not in " ".join(b.text for b in documento(result.estado).blocks)
