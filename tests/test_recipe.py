"""Receta de presentacion: paridad con el documento actual y reglas."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from engine.blocks import BlockKind
from engine.document import build_document
from engine.garments import generate_size_set
from engine.ir import Pattern
from engine.recipe import (
    Estilo,
    Receta,
    Seccion,
    aplicar_receta,
    catalogo,
    componer,
    secciones,
    validar_receta,
)
from engine.spec import (
    Category,
    Colorwork,
    ColorworkType,
    Construction,
    GarmentSpec,
    PatternParams,
    Technique,
)

EXAMPLES = sorted(Path("examples").glob("*.yaml"))


def _from_example(path: Path) -> list[Pattern]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return generate_size_set(GarmentSpec(**data["spec"]), PatternParams(**data.get("params", {})))


def _yoke() -> list[Pattern]:
    spec = GarmentSpec(
        categoria=Category.PULLOVER,
        tecnica=Technique.CIRCULAR,
        construccion=Construction.YOKE,
        colorwork=Colorwork(tipo=ColorworkType.FAIR_ISLE, paleta=["#ffffff", "#222222"]),
    )
    return generate_size_set(spec, PatternParams(talla="M"))


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_default_recipe_keeps_the_document(path: Path) -> None:
    patterns = _from_example(path)
    assert componer(patterns, Receta()).blocks == build_document(patterns).blocks


def test_default_recipe_keeps_the_yoke_document() -> None:
    patterns = _yoke()
    assert componer(patterns, Receta()).blocks == build_document(patterns).blocks


def test_reorder_and_hide_sections() -> None:
    patterns = _yoke()
    receta = Receta(orden=[Seccion.INSTRUCCIONES], ocultas={Seccion.DESCRIPCION, Seccion.FICHA})
    sections = secciones(componer(patterns, receta))
    assert sections[0] is Seccion.INSTRUCCIONES
    assert Seccion.DESCRIPCION not in sections and Seccion.FICHA not in sections
    assert set(sections) | {Seccion.DESCRIPCION, Seccion.FICHA} == set(secciones(build_document(patterns)))


def test_reorder_moves_content_without_changing_it() -> None:
    patterns = _yoke()
    base = build_document(patterns)
    moved = aplicar_receta(base, Receta(orden=[Seccion.TERMINACION]))
    assert sorted(map(repr, moved.blocks)) == sorted(map(repr, base.blocks))


def test_required_sections_cannot_be_hidden() -> None:
    patterns = _yoke()
    problems = validar_receta(Receta(ocultas={Seccion.INSTRUCCIONES}), patterns, build_document(patterns))
    assert any("instrucciones" in p for p in problems)
    with pytest.raises(ValueError):
        componer(patterns, Receta(ocultas={Seccion.MATERIALES}))


def test_chart_catalog_and_hide_one_chart() -> None:
    patterns = _yoke()
    options = {o.id for o in catalogo(build_document(patterns))}
    assert "canesu-completo" in options and any(i.startswith("guarda-") for i in options)
    document = componer(patterns, Receta(graficos_ocultos={"canesu-completo"}))
    assert BlockKind.YOKE_CHART not in {b.kind for b in document.blocks}
    assert "canesu-completo" not in {o.id for o in catalogo(document)}
    assert BlockKind.COLORWORK_CHART in {b.kind for b in document.blocks}


def test_unknown_chart_is_a_problem() -> None:
    patterns = _yoke()
    assert validar_receta(Receta(graficos_ocultos={"nada"}), patterns, build_document(patterns))


def test_size_subset_projects_to_those_sizes() -> None:
    spec = GarmentSpec(
        categoria=Category.PULLOVER, tecnica=Technique.CIRCULAR, construccion=Construction.RAGLAN_TOP_DOWN
    )
    patterns = generate_size_set(spec, PatternParams(talla="M"))
    document = componer(patterns, Receta(talles=["S", "M"], resaltar="M"))
    assert document.sizes == ("S", "M")
    assert document.highlight == 1
    assert validar_receta(Receta(talles=["ZZ"]), patterns)
    assert validar_receta(Receta(talles=["S"], resaltar="M"), patterns)


def test_accent_must_be_hex_and_readable() -> None:
    patterns = _yoke()
    assert not validar_receta(Receta(estilo=Estilo(acento="#7a3b69")), patterns)
    assert validar_receta(Receta(estilo=Estilo(acento="#ffee00")), patterns)  # poco contraste
    assert validar_receta(Receta(estilo=Estilo(acento="rojo")), patterns)


def test_title_cannot_carry_numbers() -> None:
    patterns = _yoke()
    assert validar_receta(Receta(titulo="Pullover de 80 puntos"), patterns)
    assert componer(patterns, Receta(titulo="Pullover de Marcela")).title == "Pullover de Marcela"


def test_recipe_rejects_unknown_fields() -> None:
    with pytest.raises(ValueError):
        Receta(**{"puntos": 120})  # type: ignore[arg-type]
