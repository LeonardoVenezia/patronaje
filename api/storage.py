"""Almacenamiento SQLite de patrones e imagenes con vencimiento."""

from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class PatternRecord:
    id: str
    pattern: dict[str, Any]
    text_es: str
    text_en: str
    created_at: str


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    def _init(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS patterns (
                    id TEXT PRIMARY KEY,
                    pattern_json TEXT NOT NULL,
                    text_es TEXT NOT NULL,
                    text_en TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS images (
                    id TEXT PRIMARY KEY,
                    data BLOB NOT NULL,
                    mime_type TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS proyectos (
                    id TEXT PRIMARY KEY,
                    version_actual INTEGER NOT NULL,
                    creado TEXT NOT NULL,
                    actualizado TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS versiones (
                    proyecto_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    spec_json TEXT NOT NULL,
                    params_json TEXT NOT NULL,
                    receta_json TEXT NOT NULL,
                    acciones_json TEXT NOT NULL,
                    creado TEXT NOT NULL,
                    PRIMARY KEY (proyecto_id, version)
                );
                CREATE TABLE IF NOT EXISTS mensajes (
                    proyecto_id TEXT NOT NULL,
                    n INTEGER NOT NULL,
                    rol TEXT NOT NULL,
                    texto TEXT NOT NULL,
                    acciones_json TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    creado TEXT NOT NULL,
                    PRIMARY KEY (proyecto_id, n)
                );
                CREATE TABLE IF NOT EXISTS fotos (
                    proyecto_id TEXT NOT NULL,
                    id TEXT NOT NULL,
                    mime TEXT NOT NULL,
                    data BLOB NOT NULL,
                    PRIMARY KEY (proyecto_id, id)
                );
                CREATE TABLE IF NOT EXISTS pedidos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    proyecto_id TEXT NOT NULL,
                    tipo TEXT NOT NULL,
                    descripcion TEXT NOT NULL,
                    creado TEXT NOT NULL
                );
                """
            )

    def save_pattern(
        self,
        pattern: dict[str, Any],
        text_es: str,
        text_en: str,
        *,
        created_at: str,
    ) -> str:
        pattern_id = uuid.uuid4().hex
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO patterns (id, pattern_json, text_es, text_en, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (
                    pattern_id,
                    json.dumps(pattern, ensure_ascii=False),
                    text_es,
                    text_en,
                    created_at,
                ),
            )
        return pattern_id

    def get_pattern(self, pattern_id: str) -> PatternRecord | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT id, pattern_json, text_es, text_en, created_at"
                " FROM patterns WHERE id = ?",
                (pattern_id,),
            ).fetchone()
        if row is None:
            return None
        return PatternRecord(
            id=row["id"],
            pattern=json.loads(row["pattern_json"]),
            text_es=row["text_es"],
            text_en=row["text_en"],
            created_at=row["created_at"],
        )

    def save_image(self, data: bytes, mime_type: str, *, ttl_hours: float) -> str:
        image_id = uuid.uuid4().hex
        now = time.time()
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO images (id, data, mime_type, created_at, expires_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (
                    image_id,
                    data,
                    mime_type,
                    time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
                    now + ttl_hours * 3600,
                ),
            )
        return image_id

    def get_image(self, image_id: str) -> tuple[bytes, str] | None:
        now = time.time()
        with self._connect() as connection:
            row = connection.execute(
                "SELECT data, mime_type FROM images WHERE id = ? AND expires_at > ?",
                (image_id, now),
            ).fetchone()
        if row is None:
            return None
        return bytes(row["data"]), str(row["mime_type"])

    def purge_expired_images(self) -> int:
        now = time.time()
        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM images WHERE expires_at <= ?", (now,)
            )
            return int(cursor.rowcount)


MAX_VERSIONS = 50
MAX_PROJECT_PHOTOS = 8


@dataclass(frozen=True)
class VersionRecord:
    version: int
    spec: str
    params: str
    receta: str
    acciones: str  # JSON de las acciones que produjeron esta version
    creado: str


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class VersionConflict(Exception):
    """El proyecto cambio mientras se procesaba un pedido."""


class ProjectStore(Database):
    """Proyectos con historial lineal de versiones (deshacer/rehacer por turno)."""

    def create_project(self, state: tuple[str, str, str], actions: str = "[]") -> str:
        project_id = uuid.uuid4().hex
        now = _now()
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO proyectos (id, version_actual, creado, actualizado) VALUES (?, 1, ?, ?)",
                (project_id, now, now),
            )
            connection.execute(
                "INSERT INTO versiones VALUES (?, 1, ?, ?, ?, ?, ?)",
                (project_id, *state, actions, now),
            )
        return project_id

    def current_version(self, project_id: str) -> int | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT version_actual FROM proyectos WHERE id = ?", (project_id,)
            ).fetchone()
        return None if row is None else int(row["version_actual"])

    def get_version(self, project_id: str, version: int | None = None) -> VersionRecord | None:
        with self._connect() as connection:
            if version is None:
                row = connection.execute(
                    "SELECT v.* FROM versiones v JOIN proyectos p"
                    " ON p.id = v.proyecto_id AND p.version_actual = v.version WHERE p.id = ?",
                    (project_id,),
                ).fetchone()
            else:
                row = connection.execute(
                    "SELECT * FROM versiones WHERE proyecto_id = ? AND version = ?",
                    (project_id, version),
                ).fetchone()
        if row is None:
            return None
        return VersionRecord(
            row["version"], row["spec_json"], row["params_json"], row["receta_json"],
            row["acciones_json"], row["creado"],
        )

    def history(self, project_id: str) -> list[VersionRecord]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM versiones WHERE proyecto_id = ? ORDER BY version", (project_id,)
            ).fetchall()
        return [
            VersionRecord(r["version"], r["spec_json"], r["params_json"], r["receta_json"],
                          r["acciones_json"], r["creado"])
            for r in rows
        ]

    def add_version(
        self, project_id: str, state: tuple[str, str, str], actions: str, *, expected: int | None = None
    ) -> int:
        """Nueva version despues de la actual; lo que habia para rehacer se descarta.
        `expected`: la version sobre la que se trabajo; si cambio mientras tanto, VersionConflict."""
        now = _now()
        with self._connect() as connection:
            row = connection.execute(
                "SELECT version_actual FROM proyectos WHERE id = ?", (project_id,)
            ).fetchone()
            if row is None:
                raise KeyError(project_id)
            if expected is not None and int(row["version_actual"]) != expected:
                raise VersionConflict(project_id)
            version = int(row["version_actual"]) + 1
            connection.execute(
                "DELETE FROM versiones WHERE proyecto_id = ? AND version >= ?", (project_id, version)
            )
            connection.execute(
                "INSERT INTO versiones VALUES (?, ?, ?, ?, ?, ?, ?)",
                (project_id, version, *state, actions, now),
            )
            connection.execute(
                "DELETE FROM versiones WHERE proyecto_id = ? AND version <= ?",
                (project_id, version - MAX_VERSIONS),
            )
            connection.execute(
                "UPDATE proyectos SET version_actual = ?, actualizado = ? WHERE id = ?",
                (version, now, project_id),
            )
        return version

    def add_message(
        self, project_id: str, role: str, text: str, actions: str = "[]", version: int = 0
    ) -> None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT COALESCE(MAX(n), 0) + 1 AS n FROM mensajes WHERE proyecto_id = ?", (project_id,)
            ).fetchone()
            connection.execute(
                "INSERT INTO mensajes VALUES (?, ?, ?, ?, ?, ?, ?)",
                (project_id, row["n"], role, text, actions, version, _now()),
            )

    def messages(self, project_id: str, limit: int = 200) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT n, rol, texto, acciones_json, version, creado FROM mensajes"
                " WHERE proyecto_id = ? ORDER BY n DESC LIMIT ?",
                (project_id, limit),
            ).fetchall()
        return [
            {"n": r["n"], "rol": r["rol"], "texto": r["texto"],
             "acciones": json.loads(r["acciones_json"]), "version": r["version"], "creado": r["creado"]}
            for r in reversed(rows)
        ]

    def add_request(self, project_id: str, kind: str, description: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO pedidos (proyecto_id, tipo, descripcion, creado) VALUES (?, ?, ?, ?)",
                (project_id, kind, description, _now()),
            )

    def add_photo(self, project_id: str, data: bytes, mime: str) -> str:
        """Guarda una foto (ya limpia de EXIF) y devuelve su id `foto-N`."""
        with self._connect() as connection:
            count = connection.execute(
                "SELECT COUNT(*) FROM fotos WHERE proyecto_id = ?", (project_id,)
            ).fetchone()[0]
            if count >= MAX_PROJECT_PHOTOS:
                raise ValueError(f"hasta {MAX_PROJECT_PHOTOS} fotos por proyecto")
            top = connection.execute(
                "SELECT MAX(CAST(SUBSTR(id, 6) AS INTEGER)) FROM fotos WHERE proyecto_id = ?",
                (project_id,),
            ).fetchone()[0]
            photo_id = f"foto-{(top or 0) + 1}"
            connection.execute(
                "INSERT INTO fotos (proyecto_id, id, mime, data) VALUES (?, ?, ?, ?)",
                (project_id, photo_id, mime, data),
            )
        return photo_id

    def photo_ids(self, project_id: str) -> tuple[str, ...]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT id FROM fotos WHERE proyecto_id = ? ORDER BY CAST(SUBSTR(id, 6) AS INTEGER)",
                (project_id,),
            ).fetchall()
        return tuple(r[0] for r in rows)

    def photo(self, project_id: str, photo_id: str) -> tuple[bytes, str] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT data, mime FROM fotos WHERE proyecto_id = ? AND id = ?", (project_id, photo_id)
            ).fetchone()
        return None if row is None else (bytes(row[0]), str(row[1]))

    def requests(self, limit: int = 200) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT proyecto_id, tipo, descripcion, creado FROM pedidos ORDER BY rowid DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            {"proyecto_id": r[0], "tipo": r[1], "descripcion": r[2], "creado": r[3]} for r in rows
        ]

    def move(self, project_id: str, delta: int) -> int | None:
        """Deshacer (-1) o rehacer (+1). None si no hay version en esa direccion."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT version_actual FROM proyectos WHERE id = ?", (project_id,)
            ).fetchone()
            if row is None:
                return None
            target = int(row["version_actual"]) + delta
            exists = connection.execute(
                "SELECT 1 FROM versiones WHERE proyecto_id = ? AND version = ?", (project_id, target)
            ).fetchone()
            if exists is None:
                return None
            connection.execute(
                "UPDATE proyectos SET version_actual = ?, actualizado = ? WHERE id = ?",
                (target, _now(), project_id),
            )
        return target


def projects_from_env(env: dict[str, str] | None = None) -> ProjectStore:
    values = os.environ if env is None else env
    return ProjectStore(Path(values.get("DATABASE_PATH") or "data/tejedora.sqlite3"))


def database_from_env(env: dict[str, str] | None = None) -> Database:
    values = os.environ if env is None else env
    path = Path(values.get("DATABASE_PATH") or "data/tejedora.sqlite3")
    return Database(path)
