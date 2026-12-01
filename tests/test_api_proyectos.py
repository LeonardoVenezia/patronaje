"""API de proyectos: crear, editar por transaccion, deshacer/rehacer, vista y descarga."""

from __future__ import annotations

import io
import zipfile
from dataclasses import replace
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
    # La web la incrusta en un iframe: permitido solo desde sus origenes.
    assert "frame-ancestors http://localhost:3000" in response.headers["content-security-policy"]
    assert "x-frame-options" not in response.headers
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


def test_chat_turn_edits_the_document_and_keeps_the_conversation(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_AI", "1")
    pid = _crear(client)["id"]
    turn = client.post(f"/proyectos/{pid}/mensajes", json={"texto": "sacá la descripción"}).json()
    assert turn["version"] == 2 and "descripcion" in turn["receta"]["ocultas"]
    assert turn["respuesta"]["modo"] == "basico" and turn["respuesta"]["acciones"]
    chat = client.get(f"/proyectos/{pid}/mensajes").json()
    assert [m["rol"] for m in chat] == ["persona", "asistente"] and chat[1]["version"] == 2
    # El turno es una version: se deshace entero.
    assert "descripcion" not in client.post(f"/proyectos/{pid}/deshacer").json()["receta"]["ocultas"]
    # Una consulta sin cambios no crea version.
    same = client.post(f"/proyectos/{pid}/mensajes", json={"texto": "hacelo más lindo"}).json()
    assert same["version"] == 1 and same["respuesta"]["acciones"] == []
    assert client.post(f"/proyectos/{pid}/mensajes", json={"texto": ""}).status_code == 422


def test_without_ai_configured_the_workshop_still_answers(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("FAKE_AI", "AI_MODEL", "AI_BASE_URL", "AI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    pid = _crear(client)["id"]
    reply = client.post(f"/proyectos/{pid}/mensajes", json={"texto": "poné el esquema con letras"}).json()
    assert reply["respuesta"]["modo"] == "basico" and reply["receta"]["esquema"] == "letras"


def test_requests_are_stored_and_conflicts_are_detected(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ai.agent import Pedido, ResultadoTurno
    from api import proyectos
    from api.storage import projects_from_env
    from engine.proyecto import estado_a_json

    pid = _crear(client)["id"]

    async def wishes(estado, historial, texto, *, config):  # type: ignore[no-untyped-def]
        return ResultadoTurno("No existe.", [], None, [Pedido(tipo="grafico_faltante", descripcion="x")])

    monkeypatch.setattr(proyectos, "turno", wishes)
    client.post(f"/proyectos/{pid}/mensajes", json={"texto": "un gráfico raro"})
    with projects_from_env()._connect() as connection:
        assert connection.execute("SELECT tipo FROM pedidos").fetchone()["tipo"] == "grafico_faltante"
    assert client.get("/pedidos").status_code == 404  # sin ADMIN_TOKEN no se expone
    monkeypatch.setenv("ADMIN_TOKEN", "secreto")
    assert client.get("/pedidos", headers={"X-Admin-Token": "mal"}).status_code == 404
    listed = client.get("/pedidos", headers={"X-Admin-Token": "secreto"}).json()
    assert listed[0]["tipo"] == "grafico_faltante" and listed[0]["proyecto_id"] == pid

    async def racing(estado, historial, texto, *, config):  # type: ignore[no-untyped-def]
        # Mientras el agente "piensa", otra pestaña edita el proyecto.
        other = replace(estado, receta=estado.receta.model_copy(update={"esquema": "valores"}))
        projects_from_env().add_version(pid, estado_a_json(other), "[]")
        return ResultadoTurno("Listo.", [{"accion": "cambiar_esquema", "variante": "letras"}], estado)

    monkeypatch.setattr(proyectos, "turno", racing)
    assert client.post(f"/proyectos/{pid}/mensajes", json={"texto": "x"}).status_code == 409
    assert client.get(f"/proyectos/{pid}").json()["receta"]["esquema"] == "valores"


def test_rewritten_text_shows_in_preview_and_undoes(client: TestClient) -> None:
    from engine.prosa import clave, unidades
    from engine.proyecto import Estado, documento
    from engine.recipe import Receta
    from engine.spec import GarmentSpec, PatternParams

    pid = _crear(client)["id"]
    doc = documento(Estado(GarmentSpec(**SPEC), PatternParams(talla="M"), Receta()))
    unit = next(u for u in unidades(doc) if u.id == "terminacion")
    textos = {clave(doc.blocks[i].text): "REESCRITO " + doc.blocks[i].text for i in unit.bloques}
    sent = client.post(
        f"/proyectos/{pid}/acciones",
        json={"acciones": [{"accion": "aplicar_prosa", "idioma": "es", "tono": "desarrollado", "textos": textos}]},
    ).json()
    assert sent["receta"]["prosa"] == {"es": len(textos)} and sent["receta"]["tono"] == "desarrollado"
    assert sent["historial"][-1]["acciones"][0]["pasajes"] == len(textos)  # sin los textos largos
    assert "REESCRITO" in client.get(f"/proyectos/{pid}/vista").text
    assert "REESCRITO" not in client.get(f"/proyectos/{pid}/vista?lang=en").text  # otro idioma: texto estandar
    client.post(f"/proyectos/{pid}/deshacer")
    assert "REESCRITO" not in client.get(f"/proyectos/{pid}/vista").text
    bad = client.post(
        f"/proyectos/{pid}/acciones",
        json={"acciones": [{"accion": "aplicar_prosa", "idioma": "es", "tono": "desarrollado",
                            "textos": {k: v + " 99" for k, v in textos.items()}}]},
    )
    assert bad.status_code == 422
