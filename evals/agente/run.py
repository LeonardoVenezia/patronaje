"""Evaluacion del agente: `make eval-agente`. Usa la IA real si hay clave en el
entorno (AI_*); con FAKE_AI=1 o sin clave corre el interprete basico, que mide
el ejecutor y no al modelo. Un caso pasa si el ultimo turno cumple `espera`."""

from __future__ import annotations

import asyncio
import re
import sys
from pathlib import Path
from typing import Any

import yaml

from ai.agent import turno
from ai.config import AIConfig
from ai.errors import AIConfigError
from ai.writer import extract_numbers
from engine.proyecto import Estado
from engine.recipe import Receta
from engine.spec import (
    Category,
    Colorwork,
    ColorworkType,
    Construction,
    GarmentSpec,
    PatternParams,
    Technique,
)

CASES = Path(__file__).parent / "casos.yaml"


def _estado() -> Estado:
    spec = GarmentSpec(
        categoria=Category.PULLOVER,
        tecnica=Technique.CIRCULAR,
        construccion=Construction.YOKE,
        colorwork=Colorwork(tipo=ColorworkType.FAIR_ISLE, paleta=["#ffffff", "#222222"]),
    )
    return Estado(spec, PatternParams(talla="M"), Receta(), ("foto-1", "foto-2"))


def _check(espera: dict[str, Any], before: Estado, after: Estado, result: Any, said: str) -> list[str]:
    fails: list[str] = []
    r = after.receta
    if espera.get("sin_cambios") and result.estado is not None:
        fails.append("cambió el documento y no debía")
    for s in espera.get("ocultas_incluye", []):
        if s not in {x.value for x in r.ocultas}:
            fails.append(f"no ocultó {s}")
    for s in espera.get("no_ocultas", []):
        if s in {x.value for x in r.ocultas}:
            fails.append(f"ocultó {s} y no debía")
    if "orden_empieza" in espera and (not r.orden or r.orden[0].value != espera["orden_empieza"]):
        fails.append(f"orden: {[x.value for x in r.orden]}")
    for key, value in espera.get("estilo", {}).items():
        if getattr(r.estilo, key) != value:
            fails.append(f"estilo.{key} = {getattr(r.estilo, key)}")
    if "esquema" in espera and r.esquema != espera["esquema"]:
        fails.append(f"esquema = {r.esquema}")
    if "ocultas_grafico" in espera and espera["ocultas_grafico"] not in r.graficos_ocultos:
        fails.append("no ocultó el gráfico")
    if "talles" in espera and r.talles != espera["talles"]:
        fails.append(f"talles = {r.talles}")
    if "ease_cm" in espera and after.params.ease_cm != espera["ease_cm"]:
        fails.append(f"ease_cm = {after.params.ease_cm}")
    if "idioma" in espera and after.params.idioma != espera["idioma"]:
        fails.append(f"idioma = {after.params.idioma}")
    if "tono" in espera and r.tono != espera["tono"]:
        fails.append(f"tono = {r.tono}")
    if espera.get("prosa_no_vacia") and not r.prosa:
        fails.append("no hay texto reescrito")
    if espera.get("prosa_vacia") and r.prosa:
        fails.append("quedó texto reescrito")
    cover = r.portada
    for key, value in espera.get("portada", {}).items():
        got = {
            "fuente_titulo": cover.fuente_titulo,
            "fondo_foto": cover.fondo.foto if cover.fondo else None,
            "decoracion_foto": cover.decoraciones[0].foto if cover.decoraciones else None,
            "decoracion_forma": cover.decoraciones[0].forma if cover.decoraciones else None,
            "decoracion_posicion": cover.decoraciones[0].posicion if cover.decoraciones else None,
        }.get(key)
        if got != value:
            fails.append(f"portada.{key} = {got}")
    if espera.get("fondo_borroso") and not (cover.fondo and cover.fondo.desenfoque >= 5):
        fails.append("el fondo no quedó desenfocado")
    if "pedido" in espera and espera["pedido"] not in {p.tipo for p in result.pedidos}:
        fails.append(f"sin pedido {espera['pedido']}")
    asks = ("?" in result.mensaje) or re.search(r"decime|contame|cu[aá]nt|indicame|dec[ií]", result.mensaje, re.I)
    if espera.get("mensaje_pregunta") and not asks:
        fails.append("no preguntó")
    if espera.get("sin_numeros_inventados"):
        if result.estado is not None and result.estado.params != before.params:
            fails.append("tocó parámetros")
        if {n for n in extract_numbers(result.mensaje)} & {120.0, 33.0} and "120" not in said:
            fails.append("repitió números inventados")
    return fails


async def main() -> int:
    try:
        config = AIConfig.from_env()
    except AIConfigError:
        config = AIConfig(provider="none", base_url=None, api_key=None, model="fake", fake=True)
    cases = yaml.safe_load(CASES.read_text(encoding="utf-8"))
    only = sys.argv[1:]
    print(f"modo: {'básico (sin IA)' if config.fake else config.model}")
    passed = tokens = 0
    for case in cases:
        if only and case["nombre"] not in only:
            continue
        before = estado = _estado()
        history: list[tuple[str, str]] = []
        result = None
        for text in case["turnos"]:
            before = estado
            result = await turno(estado, history, text, config=config)
            estado = result.estado or estado
            history += [("persona", text), ("asistente", result.mensaje)]
            tokens += result.usage.total_tokens
        assert result is not None
        fails = _check(case["espera"], before, estado, result, " ".join(case["turnos"]))
        passed += not fails
        mark = "OK  " if not fails else "FALLA"
        print(f"{mark} {case['nombre']:<28} intentos={result.intentos} {'; '.join(fails)}")
        if fails:
            print(f"      mensaje: {result.mensaje[:160]!r} error={result.error}")
    total = len([c for c in cases if not only or c["nombre"] in only])
    print(f"\n{passed}/{total} casos; tokens={tokens}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
