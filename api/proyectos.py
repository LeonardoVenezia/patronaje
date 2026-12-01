"""Proyectos: el documento que la persona revisa, edita y descarga.

Un proyecto es (prenda, parametros, receta) con historial lineal de versiones.
La vista previa y el PDF salen del mismo HTML (`render/html.py`). El patron se
regenera y se verifica en cada pedido: nunca se entrega uno sin simular.
"""

from __future__ import annotations

import hmac
import json
import os
import zipfile
from dataclasses import replace
from io import BytesIO
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field

from ai.agent import turno
from ai.config import AIConfig
from ai.errors import AIConfigError
from api.ratelimit import limiter_from_env
from api.storage import (
    MAX_PROJECT_PHOTOS,
    VersionConflict,
    VersionRecord,
    database_from_env,
    projects_from_env,
)
from engine.document import PatternDocument
from engine.proyecto import (
    Estado,
    ProyectoError,
    aplicar,
    documento,
    estado_a_json,
    estado_desde_json,
    leer_acciones,
    patrones,
    resumir,
)
from engine.recipe import Receta
from engine.spec import GarmentSpec, Language, PatternParams
from render.html import render_html, render_pdf
from vision.preprocess import ImageValidationError, prepare_image

router = APIRouter(prefix="/proyectos", tags=["proyectos"])
pedidos_router = APIRouter(tags=["proyectos"])


@pedidos_router.get("/pedidos")
def pedidos(x_admin_token: Annotated[str, Header()] = "") -> list[dict[str, Any]]:
    """Backlog: lo que las personas pidieron y el agente no pudo hacer.
    Solo con `ADMIN_TOKEN` configurado y enviado en la cabecera `X-Admin-Token`."""
    expected = os.environ.get("ADMIN_TOKEN", "")
    if not expected or not hmac.compare_digest(x_admin_token, expected):
        raise HTTPException(status_code=404, detail="no encontrado")
    return projects_from_env().requests()

limiter = limiter_from_env()
# El HTML del documento no necesita scripts ni recursos externos.
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
_ORIGINS = os.environ.get("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").replace(",", " ")
_CSP = f"default-src 'none'; img-src data:; style-src 'unsafe-inline'; sandbox; frame-ancestors {_ORIGINS}"


class NuevoProyecto(BaseModel):
    spec: GarmentSpec
    image_ids: list[str] = Field(default_factory=list, max_length=MAX_PROJECT_PHOTOS)  # de /analyze
    params: PatternParams = Field(default_factory=PatternParams)
    receta: Receta = Field(default_factory=Receta)


class Mensaje(BaseModel):
    texto: str = Field(min_length=1, max_length=2000)


class Acciones(BaseModel):
    acciones: list[dict[str, Any]] = Field(min_length=1, max_length=20)


def _check_rate(request: Request) -> None:
    if not limiter.allow(request.client.host if request.client else "unknown"):
        raise HTTPException(status_code=429, detail="demasiadas solicitudes")


def _invalid(exc: ProyectoError) -> HTTPException:
    return HTTPException(status_code=422, detail={"error": "proyecto_invalido", "detalle": str(exc)})


def _load(project_id: str) -> tuple[VersionRecord, Estado]:
    record = projects_from_env().get_version(project_id)
    if record is None:
        raise HTTPException(status_code=404, detail="proyecto no encontrado")
    estado = estado_desde_json(record.spec, record.params, record.receta)
    return record, replace(estado, fotos=projects_from_env().photo_ids(project_id))


def _ligera(acciones: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Las acciones sin los textos reescritos (pueden ser muchos y largos)."""
    out = []
    for a in acciones:
        if a.get("accion") == "aplicar_prosa":
            a = {"accion": "aplicar_prosa", "idioma": a.get("idioma"), "tono": a.get("tono"),
                 "pasajes": len(a.get("textos", {}))}
        out.append(a)
    return out


def _view(project_id: str, record: VersionRecord, estado: Estado) -> dict[str, Any]:
    try:
        summary = resumir(estado)
    except ProyectoError as exc:  # una version vieja que ya no cierra (motor actualizado)
        raise _invalid(exc) from exc
    history = projects_from_env().history(project_id)
    versions = [h.version for h in history]
    return {
        "id": project_id,
        "version": record.version,
        "puede_deshacer": record.version - 1 in versions,
        "puede_rehacer": record.version + 1 in versions,
        "historial": [{"version": h.version, "acciones": _ligera(json.loads(h.acciones))} for h in history],
        "spec": estado.spec.model_dump(mode="json"),
        "params": estado.params.model_dump(mode="json"),
        "receta": {
            **estado.receta.model_dump(mode="json"),
            "prosa": {lang: len(texts) for lang, texts in estado.receta.prosa.items()},
        },
        "fotos": list(estado.fotos),
        "titulo": summary.titulo,
        "talles": summary.talles,
        "secciones": [s.value for s in summary.secciones],
        "graficos": [{"id": g.id, "tipo": g.kind, "nombre": g.nombre} for g in summary.graficos],
    }


@router.post("")
def crear(request: Request, payload: NuevoProyecto) -> dict[str, Any]:
    _check_rate(request)
    estado = Estado(payload.spec, payload.params, payload.receta)
    try:
        documento(estado)
    except ProyectoError as exc:
        raise _invalid(exc) from exc
    store = projects_from_env()
    project_id = store.create_project(estado_a_json(estado))
    for image_id in payload.image_ids:
        found = database_from_env().get_image(image_id)
        if found is None:
            raise HTTPException(status_code=422, detail="una de las fotos venció: subila de nuevo")
        _guardar_foto(project_id, found[0])
    record, estado = _load(project_id)
    return _view(project_id, record, estado)


def _guardar_foto(project_id: str, raw: bytes) -> str:
    """Limpia la foto (EXIF fuera, orientada, tamano acotado) y la guarda en el proyecto."""
    try:
        clean = prepare_image(raw)
        return projects_from_env().add_photo(project_id, clean.main, clean.mime_type)
    except ImageValidationError as exc:
        raise HTTPException(status_code=422, detail=f"foto: {exc}") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/{project_id}/fotos")
async def subir_fotos(request: Request, project_id: str, files: list[UploadFile]) -> dict[str, Any]:
    """Suma fotos al proyecto (para la portada o para decorarla)."""
    _check_rate(request)
    _load(project_id)
    for upload in files[:MAX_PROJECT_PHOTOS]:
        data = await upload.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="la foto supera el máximo permitido")
        _guardar_foto(project_id, data)
    record, estado = _load(project_id)
    return _view(project_id, record, estado)


@router.get("/{project_id}/fotos/{photo_id}")
def foto(project_id: str, photo_id: str) -> Response:
    found = projects_from_env().photo(project_id, photo_id)
    if found is None:
        raise HTTPException(status_code=404, detail="foto no encontrada")
    return Response(found[0], media_type=found[1], headers={"Cache-Control": "private, max-age=3600"})


@router.get("/{project_id}")
def ver(project_id: str) -> dict[str, Any]:
    record, estado = _load(project_id)
    return _view(project_id, record, estado)


@router.post("/{project_id}/acciones")
def editar(request: Request, project_id: str, payload: Acciones) -> dict[str, Any]:
    """Aplica las acciones como una sola transaccion: una version nueva o ninguna."""
    _check_rate(request)
    record, estado = _load(project_id)
    try:
        acciones = leer_acciones(payload.acciones)
        nuevo = aplicar(estado, acciones)
    except ProyectoError as exc:
        raise _invalid(exc) from exc
    try:
        projects_from_env().add_version(
            project_id,
            estado_a_json(nuevo),
            json.dumps(payload.acciones, ensure_ascii=False),
            expected=record.version,
        )
    except VersionConflict as exc:
        raise HTTPException(status_code=409, detail="el proyecto cambió mientras se procesaba el pedido") from exc
    record, estado = _load(project_id)
    return _view(project_id, record, estado)


def _move(project_id: str, delta: int) -> dict[str, Any]:
    _load(project_id)
    if projects_from_env().move(project_id, delta) is None:
        raise HTTPException(status_code=409, detail="no hay nada para " + ("rehacer" if delta > 0 else "deshacer"))
    record, estado = _load(project_id)
    return _view(project_id, record, estado)


@router.post("/{project_id}/deshacer")
def deshacer(request: Request, project_id: str) -> dict[str, Any]:
    _check_rate(request)
    return _move(project_id, -1)


@router.post("/{project_id}/rehacer")
def rehacer(request: Request, project_id: str) -> dict[str, Any]:
    _check_rate(request)
    return _move(project_id, 1)


@router.get("/{project_id}/vista")
def vista(project_id: str, lang: Language | None = None) -> HTMLResponse:
    """HTML de la vista previa (el mismo que se imprime a PDF)."""
    _, estado = _load(project_id)
    try:
        doc = documento(estado, lang)
    except ProyectoError as exc:
        raise _invalid(exc) from exc
    html = _html(project_id, estado, doc)
    return HTMLResponse(html, headers={"Content-Security-Policy": _CSP, "Cache-Control": "no-store"})


def _html(project_id: str, estado: Estado, doc: PatternDocument) -> str:
    store = projects_from_env()
    photos = {i: found[0] for i in estado.fotos if (found := store.photo(project_id, i))}
    receta = estado.receta
    return render_html(
        doc, receta.estilo, designer=receta.disenadora, photos=photos, portada=receta.portada
    )


def _pdf(project_id: str, estado: Estado, lang: str | None) -> bytes:
    return render_pdf(_html(project_id, estado, documento(estado, lang)))


@router.get("/{project_id}/pdf")
def descargar(
    request: Request,
    project_id: str,
    lang: Language | None = None,
    talles: Annotated[str, Query(max_length=120)] = "",
    modo: Literal["uno", "por_talle"] = "uno",
    papel: Literal["A4", "Letter"] | None = None,
) -> Response:
    """`talles`: vacio = lo que dice la receta; `todos` o una lista `M,L`.
    `modo=por_talle`: un ZIP con un PDF por talle elegido."""
    _check_rate(request)
    _, estado = _load(project_id)
    receta = estado.receta
    if papel is not None:
        receta = receta.model_copy(update={"estilo": receta.estilo.model_copy(update={"papel": papel})})
    if talles:
        chosen: Any = "todos" if talles == "todos" else [s.strip() for s in talles.split(",") if s.strip()]
        keep = receta.resaltar if chosen == "todos" or receta.resaltar in chosen else None
        receta = receta.model_copy(update={"talles": chosen, "resaltar": keep})
    estado = replace(estado, receta=receta)
    try:
        if modo == "por_talle":
            sizes = [p.meta.size for p in patrones(estado.spec, estado.params, lang)]
            if estado.receta.talles != "todos":
                sizes = [s for s in sizes if s in estado.receta.talles]
            if not sizes:
                raise ProyectoError("no hay talles para descargar")
            buffer = BytesIO()
            with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
                for size in sizes:
                    one = receta.model_copy(update={"talles": [size], "resaltar": size})
                    archive.writestr(
                        f"patron-{project_id[:8]}-{size}.pdf",
                        _pdf(project_id, replace(estado, receta=one), lang),
                    )
            content, media, name = buffer.getvalue(), "application/zip", f"patron-{project_id[:8]}.zip"
        else:
            content, media, name = _pdf(project_id, estado, lang), "application/pdf", f"patron-{project_id[:8]}.pdf"
    except ProyectoError as exc:
        raise _invalid(exc) from exc
    except OSError as exc:  # WeasyPrint sin pango
        raise HTTPException(status_code=503, detail="pdf_no_disponible") from exc
    return Response(
        content=content,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"},
    )


@router.get("/{project_id}/mensajes")
def conversacion(project_id: str) -> list[dict[str, Any]]:
    _load(project_id)
    return projects_from_env().messages(project_id)


@router.post("/{project_id}/mensajes")
async def conversar(request: Request, project_id: str, payload: Mensaje) -> dict[str, Any]:
    """Un turno con el agente: la persona pide, el agente edita el documento.
    Sin IA configurada responde el interprete basico (el taller sigue andando)."""
    _check_rate(request)
    record, estado = _load(project_id)
    store = projects_from_env()
    history = [
        ("persona" if m["rol"] == "persona" else "asistente", m["texto"])
        for m in store.messages(project_id, limit=12)
    ]
    try:
        config = AIConfig.from_env()
    except AIConfigError:
        config = AIConfig(provider="none", base_url=None, api_key=None, model="fake", fake=True)
    result = await turno(estado, history, payload.texto, config=config)
    version = record.version
    if result.estado is not None:
        try:
            version = store.add_version(
                project_id,
                estado_a_json(result.estado),
                json.dumps(result.acciones, ensure_ascii=False),
                expected=record.version,
            )
        except VersionConflict as exc:
            raise HTTPException(status_code=409, detail="el proyecto cambió mientras se procesaba el pedido") from exc
    store.add_message(project_id, "persona", payload.texto, "[]", record.version)
    store.add_message(
        project_id, "asistente", result.mensaje, json.dumps(result.acciones, ensure_ascii=False), version
    )
    for pedido in result.pedidos:
        store.add_request(project_id, pedido.tipo, pedido.descripcion)
    new_record, new_state = _load(project_id)
    view = _view(project_id, new_record, new_state)
    view["respuesta"] = {
        "mensaje": result.mensaje,
        "acciones": _ligera(result.acciones),
        "pedidos": [p.model_dump() for p in result.pedidos],
        "modo": result.modo,
        "intentos": result.intentos,
        "tokens": result.usage.total_tokens,
        "costo_usd": result.usage.cost_usd,
    }
    return view
