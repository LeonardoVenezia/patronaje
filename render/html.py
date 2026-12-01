"""Documento -> HTML (vista previa) y HTML -> PDF (WeasyPrint).

Un solo HTML sirve para la vista previa y para el PDF: lo que se aprueba en
pantalla es lo que se descarga. Los graficos son los SVG deterministas de
`render/*.py`, incrustados tal cual.
"""

from __future__ import annotations

import base64
import os
import re
import sys
from collections.abc import Mapping
from html import escape
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageFilter, ImageOps

from engine.blocks import Block, BlockKind
from engine.document import PatternDocument
from engine.i18n import t
from engine.recipe import Estilo, Portada
from render.chart import render_stitch_chart_svg
from render.colorwork import render_colorwork_chart_svg
from render.pdf import _highlight
from render.schematic import render_schematic_svg
from render.toy import render_round_chart_svg
from render.yoke_chart import render_yoke_overview_svg

_THEMES = Path(__file__).parent / "themes"
_ACCENT = {"clasico": "#9c4a2f", "minimal": "#2f4858", "calido": "#8a4b1f", "editorial": "#1f3a5f"}
_FONT = {
    "serif": 'Georgia, "Times New Roman", serif',
    "sans": '"Helvetica Neue", Helvetica, Arial, sans-serif',
}
_DENSITY = {  # (tamano de letra, interlineado, espacio entre parrafos)
    "aireada": ("11pt", "1.65", ".6em"),
    "normal": ("10.5pt", "1.45", ".35em"),
    "compacta": ("9.5pt", "1.33", ".2em"),
}
_PAPER = {"A4": "210mm 297mm", "Letter": "8.5in 11in"}
_HEIGHT = {"A4": "297mm", "Letter": "11in"}
_MARK = '<b class="hl">{}</b>'
_PROLOG = re.compile(r"^\s*<\?xml[^>]*\?>\s*")


def _svg(svg: str) -> str:
    return _PROLOG.sub("", svg)


def _css(estilo: Estilo) -> str:
    accent = estilo.acento or _ACCENT[estilo.tema]
    ink = "#1c1c1c"
    size, leading, gap = _DENSITY[estilo.densidad]
    title_color = ink if estilo.imprimir_bn else accent
    variables = f""":root {{
  --fuente: {_FONT[estilo.tipografia]}; --tinta: {ink}; --suave: #555; --linea: #cfcac4;
  --acento: {ink if estilo.imprimir_bn else accent}; --titulos: {title_color};
  --acento-suave: #ece7e1; --fondo-tabla: #f3f0ec; --fondo-pantalla: #e7e3dd;
  --cuerpo: {size}; --interlineado: {leading}; --espacio: {gap}; --papel: {_PAPER[estilo.papel]};
  --alto: {_HEIGHT[estilo.papel]};
}}"""
    base = (_THEMES / "base.css").read_text(encoding="utf-8")
    theme = (_THEMES / f"{estilo.tema}.css").read_text(encoding="utf-8")
    return "\n".join([variables, base, theme])


def _photo(data: bytes) -> str | None:
    try:
        with Image.open(BytesIO(data)) as image:
            mime = Image.MIME.get(image.format or "")
    except Exception:  # una foto ilegible no impide el documento
        return None
    if mime not in {"image/jpeg", "image/png", "image/webp"}:
        return None
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def _table(block: Block, document: PatternDocument) -> str:
    rows = block.rows
    header = len(rows) > 1 and len(rows[0]) > 2
    # Solo la tabla de talles tiene una columna por talle.
    sized = header and tuple(rows[0][1:]) == document.sizes
    column = document.highlight + 1 if sized and document.highlight is not None else None
    out = ["<table>"]
    for r, row in enumerate(rows):
        tag = "th" if header and r == 0 else "td"
        cells = []
        for c, cell in enumerate(row):
            cls = ' class="hlcol"' if column == c else ""
            cells.append(f"<{tag}{cls}>{escape(cell)}</{tag}>")
        out.append("<tr>" + "".join(cells) + "</tr>")
    out.append("</table>")
    return "".join(out)


_TITLE_FONT = {  # comillas simples: van dentro de un atributo style="..."
    "serif": "Georgia, 'Times New Roman', serif",
    "sans": "'Helvetica Neue', Helvetica, Arial, sans-serif",
    "manuscrita": "'Snell Roundhand', 'Apple Chancery', 'URW Chancery L', Z003, cursive",
    "redondeada": "'Arial Rounded MT Bold', 'Varela Round', Nunito, Helvetica, sans-serif",
    "condensada": "'Arial Narrow', 'Liberation Sans Narrow', 'Nimbus Sans Narrow', 'Helvetica Neue', sans-serif",
}
_SIZE_CM = {"chico": 3.5, "medio": 6.0, "grande": 9.0}


def _place(position: str) -> str:
    """CSS de una de las 9 posiciones, dentro de la portada."""
    vert, _, horiz = position.partition("_")
    if position == "centro":
        return "top: 50%; left: 50%; transform: translate(-50%, -50%);"
    css = {"sup": "top: 0;", "centro": "top: 50%;", "inf": "bottom: 0;"}[vert]
    css += {"izq": "left: 0;", "centro": "left: 50%;", "der": "right: 0;"}[horiz]
    move = []
    if horiz == "centro":
        move.append("translateX(-50%)")
    if vert == "centro":
        move.append("translateY(-50%)")
    return css + (f" transform: {' '.join(move)};" if move else "")


def _background(data: bytes, blur: int, veil: int) -> str | None:
    """La foto desenfocada y velada de blanco, como JPEG: igual en pantalla y en PDF."""
    try:
        with Image.open(BytesIO(data)) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
        image.thumbnail((1400, 1400))
        if blur:
            image = image.filter(ImageFilter.GaussianBlur(blur))
        image = Image.blend(image, Image.new("RGB", image.size, "white"), veil / 100)
        out = BytesIO()
        image.save(out, "JPEG", quality=80)
    except Exception:  # una foto ilegible no impide el documento
        return None
    return f"data:image/jpeg;base64,{base64.b64encode(out.getvalue()).decode('ascii')}"


def _cover(
    document: PatternDocument,
    designer: str,
    photos: Mapping[str, bytes],
    portada: Portada,
) -> str:
    lang = document.language
    font = _TITLE_FONT.get(portada.fuente_titulo)
    style = f' style="font-family: {font};"' if font else ""
    parts = [
        f'<h1 class="title"{style}>{escape(document.title)}</h1>',
        f'<p class="sub">{escape(document.subtitle)}</p>',
    ]
    if designer:
        parts.append(f'<p class="sub">{escape(t("doc.designer", lang, name=designer))}</p>')
    shown = portada.fotos if portada.fotos is not None else list(photos)[:4]
    pictures = [uri for uri in (_photo(photos[i]) for i in shown if i in photos) if uri]
    if pictures:
        cls = "photos one" if len(pictures) == 1 else "photos"
        imgs = "".join(f'<img src="{uri}" alt="">' for uri in pictures)
        parts.append(f'<div class="{cls}">{imgs}</div><p class="sub">{escape(t("doc.cover_photo", lang))}</p>')
    elif not photos:  # sin fotos, el esquema ilustra la portada
        letters = len(document.sizes) > 1 if document.schematic_letters is None else document.schematic_letters
        svg = render_schematic_svg(document.schematic, lang=lang, letters_only=letters)
        parts.append(f"<figure>{_svg(svg)}</figure>")
    for deco in portada.decoraciones:
        uri = _photo(photos[deco.foto]) if deco.foto in photos else None
        if uri:
            width = _SIZE_CM[deco.tamano]
            shape = f"height: {width}cm; object-fit: cover;" + (" border-radius: 50%;" if deco.forma == "redonda" else "")
            parts.append(
                f'<img class="deco" alt="" src="{uri}" '
                f'style="position: absolute; width: {width}cm; {shape} {_place(deco.posicion)}">'
            )
    bg = ""
    if portada.fondo and portada.fondo.foto in photos:
        uri = _background(photos[portada.fondo.foto], portada.fondo.desenfoque, portada.fondo.velo)
        if uri:
            bg = f' style="background: url({uri}) center / cover no-repeat;"'
    return f'<div class="cover"{bg}>{"".join(parts)}</div>'


def render_html(
    document: PatternDocument,
    estilo: Estilo | None = None,
    *,
    designer: str = "",
    photos: Mapping[str, bytes] | None = None,
    portada: Portada | None = None,
) -> str:
    estilo = estilo or Estilo()
    lang = document.language
    designer = " ".join(designer.split())[:80]
    letters = len(document.sizes) > 1 if document.schematic_letters is None else document.schematic_letters
    out: list[str] = [_cover(document, designer, photos or {}, portada or Portada())]
    blocks = document.blocks
    chart_idx = [i for i, b in enumerate(blocks) if b.kind is BlockKind.COLORWORK_CHART]
    index = 0

    def mark(text: str) -> str:
        return _highlight(text, document.highlight, document.sizes, lang, _MARK)

    while index < len(blocks):
        block = blocks[index]
        kind = block.kind
        index += 1
        if kind is BlockKind.PAGE_BREAK:
            out.append('<div class="pagebreak"></div>')
        elif kind is BlockKind.DOC_HEADING:
            out.append(f"<h1>{escape(block.text)}</h1>")
        elif kind is BlockKind.SECTION_HEADING:
            out.append(f"<h2>{escape(block.text)}</h2>")
        elif kind is BlockKind.TABLE:
            out.append(_table(block, document))
        elif kind is BlockKind.SCHEMATIC:
            svg = render_schematic_svg(document.schematic, lang=lang, letters_only=letters)
            out.append(f"<figure>{_svg(svg)}</figure>")
        elif kind is BlockKind.CHART:
            chart = document.charts[int(block.text)]
            out.append(f"<figure>{_svg(render_stitch_chart_svg(chart, repeats=2, lang=lang, in_the_round=True))}</figure>")
        elif kind is BlockKind.ROUND_CHART:
            svg = render_round_chart_svg(document.schematic, block.text, lang)
            if svg:
                out.append(f"<figure>{_svg(svg)}</figure>")
        elif kind is BlockKind.YOKE_CHART:
            if document.yoke_overview is not None:
                svg = render_yoke_overview_svg(
                    document.yoke_overview, document.colorwork_charts, document.palette, lang=lang
                )
                out.append(f"<figure>{_svg(svg)}</figure>")
        elif kind is BlockKind.COLORWORK_CHART:
            # Guardas de a dos por fila con su texto al pie; una sola leyenda
            # general (la del canesu). Sin canesu el grafico conserva la suya.
            cells: list[str] = []
            index -= 1
            while index < len(blocks) and blocks[index].kind is BlockKind.COLORWORK_CHART:
                current = index
                chart = document.colorwork_charts[int(blocks[current].text)]
                svg = render_colorwork_chart_svg(
                    chart, document.palette, lang=lang, legend=document.yoke_overview is None
                )
                index += 1
                notes: list[str] = []
                if current != chart_idx[-1]:
                    while index < len(blocks) and blocks[index].kind is BlockKind.LINE:
                        notes.append(f"<p>{mark(blocks[index].text)}</p>")
                        index += 1
                cells.append(f"<div>{_svg(svg)}{''.join(notes)}</div>")
            out.append(f'<div class="grid2">{"".join(cells)}</div>')
        elif kind in {BlockKind.STEP, BlockKind.REPEAT}:
            out.append(f'<p class="step">• {mark(block.text)}</p>')
        elif kind is BlockKind.WARNING:
            out.append(f'<p class="note">• {escape(block.text)}</p>')
        elif kind is BlockKind.MEASURE:
            out.append(f"<p><b>{escape(block.label or '')}:</b> {escape(block.text)}</p>")
        elif kind is BlockKind.GLOSSARY:
            out.append(f"<p><b>{escape(block.label or '')}</b> = {escape(block.value or '')}</p>")
        elif kind in {BlockKind.LINE, BlockKind.SUBTITLE}:
            out.append(f"<p>{mark(block.text)}</p>")
    author = f'<meta name="author" content="{escape(designer)}">' if designer else ""
    return (
        f'<!doctype html><html lang="{escape(lang)}"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(document.title)}</title>{author}<style>{_css(estilo)}</style></head>"
        f"<body>{''.join(out)}</body></html>"
    )


def render_pdf(html: str) -> bytes:
    """PDF a partir del mismo HTML de la vista previa."""
    # En macOS con Homebrew pango esta en /opt/homebrew/lib, fuera de la ruta de
    # busqueda por defecto. Se fija aqui (ctypes la lee al buscar) porque `uv`
    # descarta DYLD_* del entorno de sus hijos.
    if sys.platform == "darwin" and Path("/opt/homebrew/lib").is_dir():
        paths = os.environ.get("DYLD_FALLBACK_LIBRARY_PATH", "")
        if "/opt/homebrew/lib" not in paths:
            os.environ["DYLD_FALLBACK_LIBRARY_PATH"] = ":".join(["/opt/homebrew/lib", *filter(None, [paths])])
    from weasyprint import HTML  # import tardio: necesita pango en el sistema

    return bytes(HTML(string=html).write_pdf())
