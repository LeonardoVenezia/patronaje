"""Grafico completo del canesu (yoke) en SVG.

Todas las guardas apiladas en su orden real sobre un sector de la vuelta (dos
o tres repeticiones de cada guarda). Los tramos de vueltas lisas consecutivas
se comprimen en una sola franja etiquetada ("vueltas a a b: N vueltas lisas")
y cada vuelta de aumentos es una fila unica rotulada: el grafico queda
mayoritariamente motivo, como los patrones publicados. La numeracion de
vueltas del costado es continua; debajo de cada guarda, los numeros de
columna pegados a la cuadrícula y despues la llave del rapport con su
etiqueta, siempre por fuera de las celdas. Todos los numeros vienen de
YokeOverview (engine/document.py); este modulo solo dibuja.
"""

from __future__ import annotations

from collections.abc import Callable
from xml.sax.saxutils import escape

from engine.colorwork import ColorworkChart, color_letter, color_name
from engine.document import YokeBandInfo, YokeOverview, YokeRound
from engine.i18n import t
from render.colorwork import _ink, _symbol, _text
from render.draw import swatch

WIDTH = 760.0
CELL = 18.0
MARGIN_LEFT = 60.0    # titulo y leyenda
MARGIN_RIGHT = 46.0
MARGIN_BOTTOM = 58.0
BAND_ANN = 48.0        # zona de anotacion debajo de las celdas: numeros, llave, etiqueta
STRIP_H = 26.0         # franja comprimida de vueltas lisas
INC_H = 24.0           # fila unica de vuelta de aumentos
LEGEND_H = 92.0
GRID = "#555555"
PLAIN = "#ece7df"
INCREASE = "#cfc7ba"
INK_INC = "#6b5442"
RED = "#c0392b"
LABEL_W = 46           # caracteres por linea de la etiqueta de guarda


def _f(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _wrap(text: str, limit: int) -> list[str]:
    lines: list[str] = []
    for word in text.split():
        if lines and len(lines[-1]) + 1 + len(word) <= limit:
            lines[-1] = f"{lines[-1]} {word}"
        else:
            lines.append(word)
    return lines


def _sector_cols(rapport: int) -> int:
    """Columnas del sector: 3 repeticiones (2 si el rapport es ancho)."""
    return rapport * (3 if rapport <= 6 else 2)


def yoke_segments(rounds: tuple[YokeRound, ...]) -> tuple[tuple[str, int, int], ...]:
    """Segmentos de abajo hacia arriba: ("plain"|"increase"|"band", desde, hasta).

    `desde`/`hasta` son indices sobre `rounds` ([desde, hasta)). Las vueltas
    lisas consecutivas se comprimen en un solo segmento "plain"; cada vuelta
    de aumento es su propio segmento; las vueltas consecutivas del mismo
    grafico forman una guarda ("band").
    """
    segments: list[tuple[str, int, int]] = []
    index = 0
    while index < len(rounds):
        rnd = rounds[index]
        if rnd.kind == "chart":
            end = index + 1
            while end < len(rounds) and rounds[end].kind == "chart" and rounds[end].chart == rnd.chart:
                end += 1
            segments.append(("band", index, end))
            index = end
        elif rnd.kind == "increase":
            segments.append(("increase", index, index + 1))
            index += 1
        else:
            end = index + 1
            while end < len(rounds) and rounds[end].kind == "plain":
                end += 1
            segments.append(("plain", index, end))
            index = end
    return tuple(segments)


def _segment_heights(
    segments: tuple[tuple[str, int, int], ...], charts: dict[int, ColorworkChart]
) -> list[float]:
    heights: list[float] = []
    for kind, start, end in segments:
        if kind == "band":
            heights.append((end - start) * CELL + BAND_ANN)
        elif kind == "increase":
            heights.append(INC_H)
        else:
            heights.append(STRIP_H)
    return heights


def render_yoke_overview_svg(
    overview: YokeOverview,
    charts: tuple[ColorworkChart, ...],
    palette: tuple[str, ...],
    *,
    lang: str = "es",
) -> str:
    """El dibujo completo del canesu del talle `overview.drawn`."""
    rounds = overview.rounds
    chart_of = {chart.number: chart for chart in charts}
    band_of = {band.number: band for band in overview.bands}
    segments = yoke_segments(rounds)

    def fill(index: int) -> str:
        return swatch(palette[index], index) if index < len(palette) else "#ffffff"

    sector_cols = {n: _sector_cols(c.width) for n, c in chart_of.items()}
    max_cols = max((sector_cols[run] for run in chart_of), default=8)
    grid_right = WIDTH - MARGIN_RIGHT
    grid_left = grid_right - max_cols * CELL
    body_h = sum(_segment_heights(segments, chart_of))
    used_colors = sorted({c for chart in charts for c in (chart.background, chart.contrast)})
    height = MARGIN_BOTTOM + body_h + LEGEND_H + 40
    title = t("chart.yoke_title", lang)
    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{_f(WIDTH)}" height="{_f(height)}" '
        f'viewBox="0 0 {_f(WIDTH)} {_f(height)}" aria-label="{escape(title)}">',
        f"<title>{escape(title)}</title>",
        f'<rect x="0" y="0" width="{_f(WIDTH)}" height="{_f(height)}" fill="#ffffff"/>',
        _text(MARGIN_LEFT, 24, title, size=15, bold=True),
        _text(MARGIN_LEFT, 42, t("chart.colorwork_rows", lang), size=10),
    ]

    # Vueltas de abajo hacia arriba: la vuelta 1 (la primera que se teje) abajo.
    yb = MARGIN_BOTTOM + body_h  # borde inferior del segmento actual
    for (kind, start, end), seg_h in zip(segments, _segment_heights(segments, chart_of), strict=True):
        top = yb - seg_h
        if kind == "band":
            _draw_band(parts, overview, chart_of, band_of, fill, rounds, start, end, yb, grid_left, lang)
        elif kind == "increase":
            rnd = rounds[start]
            parts.append(
                f'<rect x="{_f(grid_left)}" y="{_f(top)}" width="{_f(max_cols * CELL)}" '
                f'height="{INC_H:g}" fill="{INCREASE}" stroke="{GRID}" stroke-width="0.6"/>'
            )
            label = t("chart.yoke_increase_round", lang)
            width = len(label) * 4.9 + 26
            cx = grid_left + max_cols * CELL / 2
            parts.append(
                f'<polygon points="{_f(cx - width / 2)},{_f(top + INC_H / 2 - 4)} '
                f'{_f(cx - width / 2 + 5)},{_f(top + INC_H / 2 + 3.5)} '
                f'{_f(cx - width / 2 - 5)},{_f(top + INC_H / 2 + 3.5)}" fill="{INK_INC}"/>'
            )
            parts.append(_text(cx + 8, top + INC_H / 2 + 3.5, label, size=9.5, anchor="start"))
            parts.append(_text(grid_right + 8, top + INC_H / 2 + 3.5, str(rnd.number), size=10))
        else:
            _draw_plain_strip(parts, rounds, start, end, top, grid_left, grid_right, max_cols, lang)
        yb = top

    # Recuadro del sector y leyenda general (una sola para todo el grafico).
    parts.append(
        f'<rect x="{_f(grid_left)}" y="{_f(MARGIN_BOTTOM)}" width="{_f(max_cols * CELL)}" '
        f'height="{_f(body_h)}" fill="none" stroke="{GRID}" stroke-width="0.8"/>'
    )
    legend_y = MARGIN_BOTTOM + body_h + 24
    parts.append(_text(60, legend_y, t("chart.legend", lang), size=11, bold=True))
    legend_y += 14
    x = 60.0
    for index in used_colors:
        parts.append(
            f'<rect x="{_f(x)}" y="{_f(legend_y)}" width="18" height="18" '
            f'fill="{fill(index)}" stroke="{GRID}" stroke-width="0.6"/>'
        )
        parts.append(_symbol(index, x, legend_y, 18, _ink(fill(index))))
        given = palette[index] if index < len(palette) else ""
        named = given if given and not given.startswith("#") else color_name(fill(index), lang)
        parts.append(_text(x + 24, legend_y + 13, f"{color_letter(index)}: {named}", size=10))
        x += 160
    legend_y += 26
    x = 60.0
    for tone, label in (
        (PLAIN, t("chart.yoke_legend_plain", lang)),
        (INCREASE, t("chart.yoke_legend_increase", lang)),
    ):
        parts.append(
            f'<rect x="{_f(x)}" y="{_f(legend_y)}" width="18" height="18" '
            f'fill="{tone}" stroke="{GRID}" stroke-width="0.6"/>'
        )
        parts.append(_text(x + 24, legend_y + 13, label, size=10))
        x += 260
    parts.append("</svg>")
    return "\n".join(parts)


def _draw_plain_strip(
    parts: list[str],
    rounds: tuple[YokeRound, ...],
    start: int,
    end: int,
    top: float,
    grid_left: float,
    grid_right: float,
    max_cols: int,
    lang: str,
) -> None:
    """Franja comprimida de vueltas lisas: el rango a la derecha y la cuenta adentro."""
    count = end - start
    first, last = rounds[start].number, rounds[end - 1].number
    parts.append(
        f'<rect x="{_f(grid_left)}" y="{_f(top)}" width="{_f(max_cols * CELL)}" '
        f'height="{STRIP_H:g}" fill="{PLAIN}" stroke="{GRID}" stroke-width="0.6"/>'
    )
    if count == 1:
        full = t("chart.yoke_plain_round_one", lang, a=first)
        short = t("chart.yoke_plain_one_short", lang)
    else:
        full = t("chart.yoke_plain_rounds", lang, a=first, b=last, n=count)
        short = t("chart.yoke_plain_rounds_short", lang, n=count)
    # La etiqueta completa si entra en la franja; si el sector es angosto, la corta.
    label = full if len(full) * 4.9 + 10 <= max_cols * CELL else short
    parts.append(
        _text(grid_left + max_cols * CELL / 2, top + STRIP_H / 2 + 3.5, label, size=9.5, anchor="middle")
    )
    if count == 1:
        parts.append(_text(grid_right + 8, top + STRIP_H / 2 + 3.5, str(first), size=10))
    else:  # el rango que cubre, en los bordes de la franja
        parts.append(_text(grid_right + 8, top + STRIP_H - 4, str(first), size=10))
        parts.append(_text(grid_right + 8, top + 10, str(last), size=10))


def _draw_band(
    parts: list[str],
    overview: YokeOverview,
    chart_of: dict[int, ColorworkChart],
    band_of: dict[int, YokeBandInfo],
    fill: Callable[[int], str],
    rounds: tuple[YokeRound, ...],
    start: int,
    end: int,
    yb: float,
    grid_left: float,
    lang: str,
) -> None:
    """Una guarda: celdas del sector y, DEBAJO (zona reservada), numeros de
    columna pegados a la cuadrícula, llave del rapport y su etiqueta."""
    chart = chart_of[rounds[start].chart]
    band = band_of[rounds[start].chart]
    grid_right = WIDTH - MARGIN_RIGHT
    cols = _sector_cols(chart.width)
    rows = end - start
    cells_top = yb - BAND_ANN - rows * CELL
    # Celdas: fila 1 (la primera que se teje) abajo.
    for r in range(rows):
        y = yb - BAND_ANN - (r + 1) * CELL
        for col in range(1, cols + 1):
            x = grid_right - col * CELL
            color = chart.color_at(r + 1, ((col - 1) % chart.width) + 1)
            parts.append(
                f'<rect x="{_f(x)}" y="{_f(y)}" width="{CELL:g}" height="{CELL:g}" '
                f'fill="{fill(color)}" stroke="{GRID}" stroke-width="0.6"/>'
            )
            parts.append(_symbol(color, x, y, CELL, _ink(fill(color))))
        parts.append(
            _text(grid_right + 8, y + CELL / 2 + 3.5, str(rounds[start + r].number), size=10)
        )
    # Zona de anotacion (reservada): numeros de columna, llave, etiqueta.
    left = grid_right - cols * CELL
    numbers_y = yb - BAND_ANN + 11
    for col in range(1, cols + 1):
        parts.append(
            _text(grid_right - col * CELL + CELL / 2, numbers_y, str(col), size=8.5, anchor="middle")
        )
    bracket_top = yb - BAND_ANN + 17
    bracket_right = left + chart.width * CELL
    parts.append(
        f'<path d="M{_f(left + 1)},{_f(bracket_top)} v5 H{_f(bracket_right - 1)} v-5 '
        f'M{_f((left + bracket_right) / 2)},{_f(bracket_top + 5)} v4" '
        f'fill="none" stroke="{RED}" stroke-width="1.4"/>'
    )
    parts.append(
        _text(
            (left + bracket_right) / 2,
            bracket_top + 20,
            t("chart.colorwork_repeat", lang, w=chart.width),
            size=9.5,
            anchor="middle",
        )
    )
    # Etiqueta de la guarda pegada al borde izquierdo de la cuadrícula, con
    # una linea guía hasta su borde (las guardas angostas arrancan más a la
    # derecha y la etiqueta queda lejos si no se las ata).
    reps = band.repeats[overview.drawn]
    sts = band.round_stitches[overview.drawn]
    lines = [
        t("chart.colorwork_title", lang, n=band.number, name=t(f"colorwork.motif.{band.motif}", lang)),
        t("chart.yoke_band_rounds", lang, a=band.first_round, b=band.last_round),
        *_wrap(t("chart.yoke_bracket", lang, n=reps, w=band.rapport, sts=sts), LABEL_W),
        t("chart.yoke_band_height", lang, cm=f"{band.height_cm:.1f}"),
    ]
    label_y = cells_top + rows * CELL / 2
    for number, text_line in enumerate(lines):
        parts.append(
            _text(
                grid_left - 16,
                label_y - (len(lines) - 1) * 6.5 + number * 13,
                text_line,
                size=10 if number == 0 else 9,
                anchor="end",
                bold=number == 0,
            )
        )
    if left - grid_left > 40:  # linea guía hasta la guarda angosta
        parts.append(
            f'<line x1="{_f(grid_left - 10)}" y1="{_f(label_y)}" x2="{_f(left - 6)}" '
            f'y2="{_f(label_y)}" stroke="#b08b6e" stroke-width="0.9"/>'
        )
        parts.append(f'<circle cx="{_f(left - 4)}" cy="{_f(label_y)}" r="1.8" fill="#b08b6e"/>')
