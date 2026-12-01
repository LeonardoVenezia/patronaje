"""Acciones cerradas sobre un proyecto: se aplican enteras o no se aplican."""

from __future__ import annotations

import pytest

from engine.proyecto import (
    Estado,
    ProyectoError,
    aplicar,
    documento,
    estado_a_json,
    estado_desde_json,
    leer_acciones,
    resumir,
)
from engine.recipe import Receta, Seccion
from engine.spec import (
    Category,
    Colorwork,
    ColorworkType,
    Construction,
    GarmentSpec,
    PatternParams,
    Technique,
    YarnWeight,
)


def _estado() -> Estado:
    spec = GarmentSpec(
        categoria=Category.PULLOVER,
        tecnica=Technique.CIRCULAR,
        construccion=Construction.YOKE,
        colorwork=Colorwork(tipo=ColorworkType.FAIR_ISLE, paleta=["#ffffff", "#222222"]),
    )
    return Estado(spec, PatternParams(talla="M"), Receta())


def _hacer(estado: Estado, *raw: dict) -> Estado:  # type: ignore[type-arg]
    return aplicar(estado, leer_acciones(list(raw)))


def test_actions_edit_the_recipe() -> None:
    estado = _hacer(
        _estado(),
        {"accion": "ordenar_secciones", "orden": ["instrucciones"]},
        {"accion": "mostrar_ocultar", "seccion": "descripcion", "visible": False},
        {"accion": "mostrar_ocultar_grafico", "id": "canesu-completo", "visible": False},
        {"accion": "cambiar_estilo", "parche": {"tema": "minimal", "densidad": "aireada"}},
        {"accion": "cambiar_esquema", "variante": "valores"},
        {"accion": "editar_portada", "titulo": "Pullover de Marcela", "disenadora": "Marcela"},
        {"accion": "elegir_talles", "talles": ["S", "M"], "resaltar": "M"},
    )
    receta = estado.receta
    assert receta.orden == [Seccion.INSTRUCCIONES] and Seccion.DESCRIPCION in receta.ocultas
    assert receta.estilo.tema == "minimal" and receta.esquema == "valores"
    assert documento(estado).sizes == ("S", "M")
    assert documento(estado).title == "Pullover de Marcela"
    assert "canesu-completo" not in {g.id for g in resumir(estado).graficos}


def test_params_change_regenerates_and_reverifies() -> None:
    base = _estado()
    other = _hacer(base, {"accion": "cambiar_parametros", "parche": {"peso_hilo": "worsted"}})
    assert other.params.peso_hilo is YarnWeight.WORSTED
    assert documento(other).blocks != documento(base).blocks
    english = documento(base, lang="en")
    assert english.language == "en" and english.title != documento(base).title


def test_invalid_action_is_rejected_and_nothing_applies() -> None:
    base = _estado()
    for bad in (
        {"accion": "mostrar_ocultar", "seccion": "instrucciones", "visible": False},
        {"accion": "cambiar_estilo", "parche": {"acento": "#ffee00"}},
        {"accion": "cambiar_estilo", "parche": {"fuente": "comic"}},
        {"accion": "cambiar_parametros", "parche": {"puntos": 100}},
        {"accion": "cambiar_parametros", "parche": {"peso_hilo": "no_existe"}},
        {"accion": "elegir_talles", "talles": ["ZZ"]},
        {"accion": "editar_portada", "titulo": "Con 80 puntos"},
        {"accion": "mostrar_ocultar_grafico", "id": "nada", "visible": False},
    ):
        with pytest.raises(ProyectoError):
            _hacer(base, {"accion": "cambiar_estilo", "parche": {"tema": "minimal"}}, bad)
    assert base.receta == Receta()  # el estado es inmutable


def test_unknown_action_or_field_is_rejected() -> None:
    with pytest.raises(ProyectoError):
        leer_acciones([{"accion": "borrar_todo"}])
    with pytest.raises(ProyectoError):
        leer_acciones([{"accion": "cambiar_esquema", "variante": "letras", "puntos": 5}])
    with pytest.raises(ProyectoError):
        aplicar(_estado(), [])


def test_unverifiable_pattern_is_not_delivered() -> None:
    with pytest.raises(ProyectoError):
        _hacer(_estado(), {"accion": "cambiar_parametros", "parche": {"medidas_cm": {"bust": 1.0}}})


def test_state_round_trips_through_json() -> None:
    estado = _hacer(_estado(), {"accion": "mostrar_ocultar", "seccion": "ficha", "visible": False})
    assert estado_desde_json(*estado_a_json(estado)) == estado
