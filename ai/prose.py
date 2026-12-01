"""Reescritura de pasajes con IA, validada pasaje por pasaje.

El modelo cambia palabras; el codigo verifica que las cifras sean EXACTAMENTE las
mismas y en el mismo orden (`engine.prosa.mismas_cifras`). Un pasaje que no pasa
queda con su texto original: nunca se acepta una cifra distinta.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from ai.client import AIClient
from ai.config import AIConfig
from ai.errors import AIError
from ai.extractor import _parse_json
from ai.prompts.prosa_v1 import PROSA_REPAIR_PROMPT, prosa_system
from ai.types import Message, Usage
from engine.prosa import mismas_cifras

CHUNK = 10  # pasajes por llamada: respuestas cortas, menos errores
ROUNDS = 2  # una pasada y un reintento solo con los que fallaron


@dataclass(frozen=True)
class Reescritura:
    textos: list[str | None]  # None = quedo el original
    usage: Usage


def _add(total: Usage, extra: Usage) -> Usage:
    return Usage(
        total.prompt_tokens + extra.prompt_tokens,
        total.completion_tokens + extra.completion_tokens,
        total.total_tokens + extra.total_tokens,
        total.cost_usd + extra.cost_usd,
    )


def _user(originals: list[str], glos: tuple[tuple[str, str], ...]) -> str:
    table = "\n".join(f"{a} = {b}" for a, b in glos)
    return f"GLOSARIO\n{table}\n\nPASAJES\n{json.dumps(originals, ensure_ascii=False)}"


async def _ask(
    client: AIClient, config: AIConfig, messages: list[Message], count: int
) -> tuple[list[str] | None, Usage]:
    try:
        response = await client.complete(
            messages,
            model=config.model_for("writer"),
            response_format={"type": "json_object"},
            temperature=0.3,
            max_tokens=4000,
        )
    except AIError:
        return None, Usage()
    try:
        items = _parse_json(response.text).get("textos")
    except ValueError:
        return None, response.usage
    if not isinstance(items, list) or len(items) != count or not all(isinstance(t, str) for t in items):
        return None, response.usage
    return items, response.usage


async def reescribir(
    originals: list[str],
    glos: tuple[tuple[str, str], ...],
    *,
    tono: str,
    indicacion: str,
    client: AIClient,
    config: AIConfig,
) -> Reescritura:
    """Reescribe `originals`; devuelve None donde no se pudo conservar las cifras."""
    result: list[str | None] = [None] * len(originals)
    usage = Usage()
    pending = list(range(len(originals)))
    system = prosa_system(tono, indicacion)
    for round_number in range(ROUNDS):
        failed: list[int] = []
        for start in range(0, len(pending), CHUNK):
            group = pending[start : start + CHUNK]
            messages = [
                Message.system(system),
                Message.user_text(_user([originals[i] for i in group], glos)),
            ]
            if round_number:
                messages.append(
                    Message.user_text(
                        PROSA_REPAIR_PROMPT.format(indices=", ".join(str(i + 1) for i in group), n=len(group))
                    )
                )
            items, used = await _ask(client, config, messages, len(group))
            usage = _add(usage, used)
            for slot, i in enumerate(group):
                text = items[slot].strip() if items else ""
                if text and mismas_cifras(originals[i], text, glos):
                    result[i] = text
                else:
                    failed.append(i)
        pending = failed
        if not pending:
            break
    return Reescritura(result, usage)
