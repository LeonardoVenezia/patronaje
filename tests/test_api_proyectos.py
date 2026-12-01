"""API de proyectos: crear, editar por transaccion, deshacer/rehacer, vista y descarga."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import app

SPEC = {
    "categoria": "pullover",
    "tecnica": "circular",
    "construccion": "yoke",
    "colorwork": {"tipo": "fair_isle", "paleta": ["#ffffff", "#222222"]},
}


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):  # type: ignore[no-untyped-def]
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "t.sqlite3"))
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "1000")
    from api import proyectos
    from api.ratelimit import RateLimiter

    monkeypatch.setattr(proyectos, "limiter", RateLimiter(1000))
    with TestClient(app) as c:
        yield c


def _crear(client: TestClient) -> dict:  # type: ignore[type-arg]
    response = client.post("/proyectos", json={"spec": SPEC, "params": {"talla": "M"}})
    assert response.status_code == 200, response.text
    return response.json()


def test_create_returns_the_default_document(client: TestClient) -> None:
    project = _crear(client)
    assert project["version"] == 1 and not project["puede_deshacer"]
    assert project["talles"][:2] == ["XS", "S"] and "instrucciones" in project["secciones"]
    assert any(g["id"] == "canesu-completo" for g in project["graficos"])
    assert client.get(f"/proyectos/{project['id']}").json()["version"] == 1
    assert client.get("/proyectos/no-existe").status_code == 404


def test_edit_undo_redo(client: TestClient) -> None:
    pid = _crear(client)["id"]
    edit = client.post(
        f"/proyectos/{pid}/acciones",
        json={"acciones": [{"accion": "mostrar_ocultar", "seccion": "ficha", "visible": False}]},
    ).json()
    assert edit["version"] == 2 and edit["puede_deshacer"] and "ficha" in edit["receta"]["ocultas"]
    undone = client.post(f"/proyectos/{pid}/deshacer").json()
    assert undone["version"] == 1 and undone["puede_rehacer"] and not undone["receta"]["ocultas"]
    assert client.post(f"/proyectos/{pid}/deshacer").status_code == 409
    assert client.post(f"/proyectos/{pid}/rehacer").json()["version"] == 2
    # Editar despues de deshacer descarta lo que habia para rehacer.
    client.post(f"/proyectos/{pid}/deshacer")
    branch = client.post(
        f"/proyectos/{pid}/acciones",
        json={"acciones": [{"accion": "cambiar_esquema", "variante": "valores"}]},
    ).json()
    assert branch["version"] == 2 and not branch["puede_rehacer"]
    assert "ficha" not in branch["receta"]["ocultas"]


def test_invalid_turn_applies_nothing(client: TestClient) -> None:
    pid = _crear(client)["id"]
    response = client.post(
        f"/proyectos/{pid}/acciones",
        json={
            "acciones": [
                {"accion": "cambiar_estilo", "parche": {"tema": "minimal"}},
                {"accion": "mostrar_ocultar", "seccion": "instrucciones", "visible": False},
            ]
        },
    )
    assert response.status_code == 422 and response.json()["detail"]["error"] == "proyecto_invalido"
    after = client.get(f"/proyectos/{pid}").json()
    assert after["version"] == 1 and after["receta"]["estilo"]["tema"] == "clasico"
    assert client.post(f"/proyectos/{pid}/acciones", json={"acciones": [{"accion": "x"}]}).status_code == 422


def test_preview_is_the_html_of_the_document(client: TestClient) -> None:
    pid = _crear(client)["id"]
    client.post(
        f"/proyectos/{pid}/acciones",
        json={"acciones": [{"accion": "editar_portada", "titulo": "Para Marcela"}]},
    )
    response = client.get(f"/proyectos/{pid}/vista")
    assert response.status_code == 200 and "Para Marcela" in response.text and "<svg" in response.text
    assert "sandbox" in response.headers["content-security-policy"]
    english = client.get(f"/proyectos/{pid}/vista?lang=en").text
    assert 'lang="en"' in english


def _pdf_ok(response) -> bool:  # type: ignore[no-untyped-def]
    if response.status_code == 503:
        pytest.skip("WeasyPrint necesita pango en el sistema")
    return response.status_code == 200


def test_download_one_document_or_one_per_size(client: TestClient) -> None:
    pid = _crear(client)["id"]
    one = client.get(f"/proyectos/{pid}/pdf?lang=en&papel=Letter")
    if _pdf_ok(one):
        assert one.content.startswith(b"%PDF") and one.headers["content-type"] == "application/pdf"
    many = client.get(f"/proyectos/{pid}/pdf?modo=por_talle&talles=S,M")
    assert many.status_code == 200 and many.headers["content-type"] == "application/zip"
    names = sorted(zipfile.ZipFile(io.BytesIO(many.content)).namelist())
    assert [n.rsplit("-", 1)[1] for n in names] == ["M.pdf", "S.pdf"]
    assert client.get(f"/proyectos/{pid}/pdf?talles=ZZ").status_code == 422
