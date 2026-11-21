"""Grafico completo del canesu (yoke) en SVG.

Todas las guardas apiladas en su orden real, con las vueltas lisas y las
vueltas de aumentos entre medio, dibujadas sobre un sector de la vuelta (dos
o tres repeticiones de cada guarda). Vueltas numeradas a la derecha con la
numeracion continua del texto, columnas numeradas al pie de cada guarda y
llave con la cuenta de "repetir N veces hasta completar los puntos de la
vuelta". Todos los numeros vienen de YokeOverview (engine/document.py); este
modulo solo dibuja.
"""

from __future__ import annotations

from xml.sax.saxutils import escape

from engine.colorwork import ColorworkChart, color_letter, color_name
from engine.document import YokeOverview
from engine.i18n import t
from render.colorwork import _ink, _symbol, _text
from render.draw import swatch

WIDTH = 1000.0
CELL = 16.0
MARGIN_LEFT = 262.0   # etiquetas de guarda a la izquierda del sector
MARGIN_RIGHT = 46.0
MARGIN_TOP = 58.0
BAND_GAP = 46.0          # lugar bajo cada guarda: llave y numeros de columna
LEGEND_H = 92.0
GRID = "#555555"
PLAIN = "#ece7df"
INCREASE = "#cfc7ba"
INK_INC = "#6b5442"
RED = "#c0392b"
LABEL_W = 46             # caracteres por linea de la etiqueta de guarda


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


def render_yoke_overview_svg(
    overview: YokeOverview,
    charts: tuple[ColorworkChart, ...],
    palette: tuple[str, ...],
    *,
    lang: str = "es",
) -> str:
    rounds = overview.rounds
    chart_of = {chart.number: chart for chart in charts}
    band_of = {band.number: band for band in overview.bands}
    drawn = overview.drawn

    def fill(index: int) -> str:
        return swatch(palette[index], index) if index < len(palette) else "#ffffff"

    # Tramos de guarda: corridas de vueltas con el mismo grafico.
    runs: list[tuple[int, int, int]] = []  # (desde, hasta, numero de grafico)
    for index, rnd in enumerate(rounds):
        if rnd.kind != "chart":
            continue
        if runs and runs[-1][2] == rnd.chart and runs[-1][1] == index:
            runs[-1] = (runs[-1][0], index + 1, rnd.chart)
        else:
            runs.append((index, index + 1, rnd.chart))
    run_of: dict[int, tuple[int, int, int]] = {}
    for run in runs:
        for index in range(run[0], run[1]):
            run_of[index] = run

    max_cols = max((_sector_cols(chart_of[run[2]].width) for run in runs), default=8)
    grid_right = WIDTH - MARGIN_RIGHT
    grid_left = grid_right - max_cols * CELL
    body_h = len(rounds) * CELL + len(runs) * BAND_GAP
    used_colors = sorted({c for chart in charts for c in (chart.background, chart.contrast)})
    height = MARGIN_TOP + body_h + LEGEND_H + 40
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
    y = MARGIN_TOP + body_h - CELL  # borde superior de la vuelta 1
    for index, rnd in enumerate(rounds):
        band_run = run_of.get(index)
        if band_run is not None:
            chart = chart_of[band_run[2]]
            cols = _sector_cols(chart.width)
            row_in_band = index - band_run[0]
            for col in range(1, cols + 1):
                x = grid_right - col * CELL
                color = chart.color_at(row_in_band + 1, ((col - 1) % chart.width) + 1)
                parts.append(
                    f'<rect x="{_f(x)}" y="{_f(y)}" width="{CELL:g}" height="{CELL:g}" '
                    f'fill="{fill(color)}" stroke="{GRID}" stroke-width="0.6"/>'
                )
                parts.append(_symbol(color, x, y, CELL, _ink(fill(color))))
        else:
            strip = INCREASE if rnd.kind == "increase" else PLAIN
            parts.append(
                f'<rect x="{_f(grid_left)}" y="{_f(y)}" width="{_f(max_cols * CELL)}" '
                f'height="{CELL:g}" fill="{strip}" stroke="{GRID}" stroke-width="0.6"/>'
            )
            if rnd.kind == "increase":  # triangulo: la vuelta suma puntos
                cx = grid_left + max_cols * CELL / 2
                cy = y + CELL / 2
                parts.append(
                    f'<polygon points="{_f(cx)},{_f(cy - 4)} {_f(cx + 4.5)},{_f(cy + 3.5)} '
                    f'{_f(cx - 4.5)},{_f(cy + 3.5)}" fill="{INK_INC}"/>'
                )
        parts.append(_text(grid_right + 8, y + CELL / 2 + 3.5, str(rnd.number), size=10))
        y -= CELL
        if band_run is not None and index + 1 == band_run[1]:
            # Gap de anotacion al pie de la guarda.
            band = band_of[band_run[2]]
            chart = chart_of[band_run[2]]
            cols = _sector_cols(chart.width)
            left = grid_right - cols * CELL
            band_rows = band_run[1] - band_run[0]
            by = y + band_rows * CELL  # borde inferior de la guarda
            # Llave del rapport (una repeticion, desde el borde izquierdo).
            bracket_right = left + chart.width * CELL
            parts.append(
                f'<path d="M{_f(left + 1)},{_f(by)} v5 H{_f(bracket_right - 1)} v-5 '
                f'M{_f((left + bracket_right) / 2)},{_f(by + 5)} v4" '
                f'fill="none" stroke="{RED}" stroke-width="1.4"/>'
            )
            for col in range(1, cols + 1):  # numeros de columna (1 a la derecha)
                parts.append(
                    _text(
                        grid_right - col * CELL + CELL / 2, by + 19, str(col), size=9.5, anchor="middle"
                    )
                )
            parts.append(
                _text(
                    (left + bracket_right) / 2,
                    by + 32,
                    t("chart.colorwork_repeat", lang, w=chart.width),
                    size=9.5,
                    anchor="middle",
                )
            )
            # Etiqueta de la guarda a la izquierda del sector.
            reps = band.repeats[drawn]
            sts = band.round_stitches[drawn]
            lines = [
                t(
                    "chart.colorwork_title",
                    lang,
                    n=band.number,
                    name=t(f"colorwork.motif.{band.motif}", lang),
                ),
                *_wrap(t("chart.yoke_bracket", lang, n=reps, w=band.rapport, sts=sts), LABEL_W),
                t("chart.yoke_band_height", lang, cm=f"{band.height_cm:.1f}"),
            ]
            label_y = (by + by + band_rows * CELL) / 2
            for number, text_line in enumerate(lines):
                parts.append(
                    _text(
                        MARGIN_LEFT - 14,
                        label_y - (len(lines) - 1) * 6.5 + number * 13,
                        text_line,
                        size=10 if number == 0 else 9,
                        anchor="end",
                        bold=number == 0,
                    )
                )
            y -= BAND_GAP

    # Recuadro del sector y leyenda general (una sola para todo el grafico).
    parts.append(
        f'<rect x="{_f(grid_left)}" y="{_f(MARGIN_TOP)}" width="{_f(max_cols * CELL)}" '
        f'height="{_f(body_h)}" fill="none" stroke="{GRID}" stroke-width="0.8"/>'
    )
    legend_y = MARGIN_TOP + body_h + 24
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
