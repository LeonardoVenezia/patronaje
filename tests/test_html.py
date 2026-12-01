"""Render HTML (vista previa) y PDF con WeasyPrint."""

from __future__ import annotations

import re
from html.parser import HTMLParser

import pytest

from engine.document import build_document
from engine.garments import generate_size_set
from engine.i18n import t
from engine.recipe import Estilo, Receta, Seccion, componer
from engine.spec import (
    Category,
    Colorwork,
    ColorworkType,
    Construction,
    GarmentSpec,
    PatternParams,
    Technique,
)
from render.html import render_html, render_pdf


def _yoke():
    spec = GarmentSpec(
        categoria=Category.PULLOVER,
        tecnica=Technique.CIRCULAR,
        construccion=Construction.YOKE,
        colorwork=Colorwork(tipo=ColorworkType.FAIR_ISLE, paleta=["#ffffff", "#222222"]),
    )
    return generate_size_set(spec, PatternParams(talla="M"))


class _Headings(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.h1: list[str] = []
        self.tags: list[str] = []
        self._in_h1 = False

    def handle_starttag(self, tag, attrs):  # type: ignore[no-untyped-def]
        self.tags.append(tag)
        self._in_h1 = tag == "h1" and ("class", "title") not in attrs

    def handle_data(self, data):  # type: ignore[no-untyped-def]
        if self._in_h1:
            self.h1.append(data)
            self._in_h1 = False


def _parse(html: str) -> _Headings:
    parser = _Headings()
    parser.feed(html)
    return parser


def test_html_has_every_section_in_recipe_order() -> None:
    patterns = _yoke()
    receta = Receta(orden=[Seccion.MATERIALES, Seccion.MUESTRA], ocultas={Seccion.DESCRIPCION})
    html = render_html(componer(patterns, receta))
    headings = _parse(html).h1
    assert headings[0] == t("doc.materials", "es") and headings[1] == t("doc.gauge", "es")
    assert t("doc.description", "es") not in headings
    assert t("pattern.instructions", "es") in headings


def test_html_embeds_charts_and_highlights_the_size() -> None:
    html = render_html(componer(_yoke(), Receta(resaltar="M")))
    assert html.count("<svg") >= 3  # esquema, canesu completo, guardas
    assert 'class="hl"' in html and 'class="hlcol"' in html


def test_hidden_chart_leaves_the_html() -> None:
    with_chart = render_html(componer(_yoke(), Receta()))
    without = render_html(componer(_yoke(), Receta(graficos_ocultos={"canesu-completo"})))
    assert without.count("<svg") < with_chart.count("<svg")


@pytest.mark.parametrize("tema", ["clasico", "minimal", "calido", "editorial"])
def test_style_changes_css_not_content(tema: str) -> None:
    patterns = _yoke()
    document = build_document(patterns)
    base = render_html(document, Estilo(tema=tema))  # type: ignore[arg-type]
    custom = render_html(document, Estilo(tema=tema, acento="#1b5e20", densidad="compacta", papel="Letter"))  # type: ignore[arg-type]
    body = lambda h: re.sub(r"<style>.*</style>", "", h, flags=re.S)  # noqa: E731
    assert body(base) == body(custom)
    assert "#1b5e20" in custom and "8.5in" in custom and "#1b5e20" not in base


def test_print_mode_drops_the_accent_color() -> None:
    html = render_html(build_document(_yoke()), Estilo(imprimir_bn=True))
    assert "--acento: #1c1c1c" in html


def test_text_is_escaped() -> None:
    document = componer(_yoke(), Receta(titulo="A <b>&</b> B"))
    html = render_html(document, designer="<script>x</script>")
    assert "<script>" not in html and "A &lt;b&gt;&amp;&lt;/b&gt; B" in html


def test_pdf_from_the_same_html() -> None:
    html = render_html(componer(_yoke(), Receta(estilo=Estilo(tema="minimal"))))
    try:
        pdf = render_pdf(html)
    except OSError:
        pytest.skip("WeasyPrint necesita pango en el sistema")
    assert pdf.startswith(b"%PDF")
    from weasyprint import HTML

    assert len(HTML(string=html).render().pages) >= 5


def test_theme_accents_pass_contrast() -> None:
    from engine.recipe import MIN_CONTRAST, contraste_sobre_blanco
    from render.html import _ACCENT

    assert all(contraste_sobre_blanco(c) >= MIN_CONTRAST for c in _ACCENT.values())
