"""Portada: fotos del proyecto, fondo desenfocado, tipografia del titulo y decoraciones."""

from __future__ import annotations

import io
import re
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from api.main import app
from engine.proyecto import Estado, ProyectoError, aplicar, documento, leer_acciones
from engine.recipe import Receta
from engine.spec import GarmentSpec, PatternParams
from render.html import render_html

SPEC = {"categoria": "pullover", "tecnica": "circular", "construccion": "yoke"}


def _jpeg(color: tuple[int, int, int] = (200, 30, 30), exif: bool = False) -> bytes:
    image = Image.new("RGB", (120, 90), color)
    out = io.BytesIO()
    if exif:
        data = Image.Exif()
        data[0x010F] = "CamaraSecreta"  # Make
        image.save(out, "JPEG", exif=data)
    else:
        image.save(out, "JPEG")
    return out.getvalue()


def _estado(*fotos: str) -> Estado:
    return Estado(GarmentSpec(**SPEC), PatternParams(talla="M"), Receta(), tuple(fotos))


def _portada(estado: Estado, parche: dict) -> Estado:  # type: ignore[type-arg]
    return aplicar(estado, leer_acciones([{"accion": "cambiar_portada", "parche": parche}]))


def test_cover_actions_validate_photo_ids() -> None:
    estado = _estado("foto-1", "foto-2")
    ok = _portada(estado, {"fondo": {"foto": "foto-2", "desenfoque": 12}, "fuente_titulo": "manuscrita"})
    assert ok.receta.portada.fondo is not None and ok.receta.portada.fuente_titulo == "manuscrita"
    with pytest.raises(ProyectoError, match="no existen"):
        _portada(estado, {"fondo": {"foto": "foto-9"}})
    with pytest.raises(ProyectoError):
        _portada(estado, {"fondo": {"foto": "foto-1", "desenfoque": 99}})  # fuera de rango
    with pytest.raises(ProyectoError):
        _portada(estado, {"inventado": 1})
    with pytest.raises(ProyectoError):
        _portada(estado, {"decoraciones": [{"foto": "../etc", "posicion": "centro"}]})


def test_cover_shows_project_photos_by_default_and_schematic_only_without_photos() -> None:
    with_photos = _estado("foto-1")
    html = render_html(documento(with_photos), photos={"foto-1": _jpeg()})
    cover = html.split('class="cover"')[1].split("<h1>")[0]
    assert "<img" in cover and "<svg" not in cover  # el esquema ya no ocupa la portada
    plain = render_html(documento(_estado()))
    assert "<svg" in plain.split('class="cover"')[1].split("<h1>")[0]


def test_cover_background_font_and_decorations_render() -> None:
    estado = _portada(
        _estado("foto-1", "foto-2"),
        {
            "fotos": ["foto-1"],
            "fondo": {"foto": "foto-2", "desenfoque": 10, "velo": 50},
            "fuente_titulo": "condensada",
            "decoraciones": [{"foto": "foto-1", "posicion": "inf_centro", "tamano": "chico", "forma": "redonda"}],
        },
    )
    html = render_html(
        documento(estado),
        photos={"foto-1": _jpeg(), "foto-2": _jpeg((10, 10, 200))},
        portada=estado.receta.portada,
    )
    assert "background: url(data:image/jpeg" in html
    assert re.search(r'<h1 class="title" style="font-family: [^"]*Arial Narrow[^"]*;">', html)
    assert 'class="deco"' in html and "border-radius: 50%" in html
    assert "translateX(-50%)" in html


def test_background_is_really_blurred_and_veiled() -> None:
    from render.html import _background

    sharp = Image.new("RGB", (200, 200), "black")
    for x in range(0, 200, 2):
        for y in range(200):
            sharp.putpixel((x, y), (255, 255, 255))
    raw = io.BytesIO()
    sharp.save(raw, "PNG")
    uri = _background(raw.getvalue(), 10, 0)
    assert uri is not None
    import base64

    blurred = Image.open(io.BytesIO(base64.b64decode(uri.split(",")[1]))).convert("L")
    spread = max(blurred.getdata()) - min(blurred.getdata())  # type: ignore[arg-type]
    assert spread < 100  # las rayas se mezclaron
    veiled = _background(raw.getvalue(), 0, 90)
    assert veiled is not None
    pixels = Image.open(io.BytesIO(base64.b64decode(veiled.split(",")[1]))).convert("L")
    assert min(pixels.getdata()) > 200  # type: ignore[arg-type]


def test_cover_stays_on_one_page_with_everything_on() -> None:
    from render.html import render_pdf

    estado = _portada(
        _estado("foto-1", "foto-2"),
        {
            "fondo": {"foto": "foto-2"},
            "decoraciones": [{"foto": "foto-1", "posicion": "centro", "tamano": "grande"}],
        },
    )
    html = render_html(
        documento(estado), photos={"foto-1": _jpeg(), "foto-2": _jpeg()}, portada=estado.receta.portada
    )
    base = render_html(documento(replace(estado, receta=Receta())))
    try:
        render_pdf(html)  # fija el entorno de pango antes de importar weasyprint
    except OSError:
        pytest.skip("WeasyPrint necesita pango en el sistema")
    import weasyprint

    pages = weasyprint.HTML(string=html).render().pages
    base_pages = weasyprint.HTML(string=base).render().pages
    assert len(pages) == len(base_pages)  # la portada no empuja contenido


# ---- API ----


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):  # type: ignore[no-untyped-def]
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "t.sqlite3"))
    from api import proyectos
    from api.ratelimit import RateLimiter

    monkeypatch.setattr(proyectos, "limiter", RateLimiter(1000))
    with TestClient(app) as c:
        yield c


def test_photos_live_in_the_project_without_exif_and_drive_the_preview(client: TestClient) -> None:
    from api.storage import database_from_env

    image_id = database_from_env().save_image(_jpeg(exif=True), "image/jpeg", ttl_hours=1)
    project = client.post("/proyectos", json={"spec": SPEC, "image_ids": [image_id]}).json()
    pid = project["id"]
    assert project["fotos"] == ["foto-1"]
    stored = client.get(f"/proyectos/{pid}/fotos/foto-1")
    assert stored.status_code == 200 and b"CamaraSecreta" not in stored.content
    assert not Image.open(io.BytesIO(stored.content)).getexif()

    added = client.post(
        f"/proyectos/{pid}/fotos", files=[("files", ("flor.jpg", _jpeg((0, 200, 0)), "image/jpeg"))]
    ).json()
    assert added["fotos"] == ["foto-1", "foto-2"]
    assert client.post(f"/proyectos/{pid}/fotos", files=[("files", ("x.txt", b"no", "text/plain"))]).status_code == 422

    edited = client.post(
        f"/proyectos/{pid}/acciones",
        json={"acciones": [{"accion": "cambiar_portada", "parche": {"fondo": {"foto": "foto-2"}}}]},
    )
    assert edited.status_code == 200, edited.text
    html = client.get(f"/proyectos/{pid}/vista").text
    assert html.count("data:image/jpeg") >= 2  # la galeria y el fondo
    assert client.post(
        f"/proyectos/{pid}/acciones",
        json={"acciones": [{"accion": "cambiar_portada", "parche": {"fondo": {"foto": "foto-7"}}}]},
    ).status_code == 422
    assert client.get(f"/proyectos/{pid}/pdf").content.startswith(b"%PDF")


def test_expired_image_is_rejected(client: TestClient) -> None:
    assert client.post("/proyectos", json={"spec": SPEC, "image_ids": ["nope"]}).status_code == 422
