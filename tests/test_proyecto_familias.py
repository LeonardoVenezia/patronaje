"""Cada familia de ejemplo, en cada idioma: documento verificado, HTML y PDF."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from engine.proyecto import Estado, documento
from engine.recipe import Receta
from engine.spec import GarmentSpec, PatternParams
from render.html import render_html, render_pdf

EXAMPLES = sorted(Path("examples").glob("*.yaml"))


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
@pytest.mark.parametrize("lang", ["es", "en", "fr", "de", "it"])
def test_every_example_every_language(path: Path, lang: str) -> None:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    estado = Estado(GarmentSpec(**data["spec"]), PatternParams(**data.get("params", {})), Receta())
    doc = documento(estado, lang)
    html = render_html(doc, estado.receta.estilo)
    assert doc.language == lang and "{" not in doc.title and "<svg" in html
    if lang == "es":
        try:
            assert render_pdf(html).startswith(b"%PDF")
        except OSError:
            pytest.skip("WeasyPrint necesita pango en el sistema")
