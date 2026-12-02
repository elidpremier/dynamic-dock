"""Accès à la base SQLite des lancements."""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from .paths import db_path

SCHEMA = """
CREATE TABLE IF NOT EXISTS app_launches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp REAL NOT NULL,
    desktop_file TEXT NOT NULL,
    source TEXT NOT NULL,
    unit TEXT UNIQUE,
    duration_seconds REAL
);

CREATE TABLE IF NOT EXISTS sync_state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_launch_ts ON app_launches(timestamp);
CREATE INDEX IF NOT EXISTS idx_launch_app_ts ON app_launches(desktop_file, timestamp);
"""


def init_db(path: Path | None = None) -> tuple[sqlite3.Connection, bool]:
    """Ouvre la base et migre l'ancien schéma si nécessaire.

    Retourne ``(connexion, migré)``. ``migré`` vaut ``True`` quand une ancienne
    table (basée sur les lignes de log) a été mise de côté : un réimport complet
    du journal est alors nécessaire.
    """
    path = path or db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)

    with conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sync_state (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )

    columns = [row[1] for row in conn.execute("PRAGMA table_info(app_launches)")]
    migrated = False

    if columns and "unit" not in columns:
        # Ancien schéma : les lignes de log étaient comptées comme des
        # lancements. Les données sont fausses, on repartira du journal.
        with conn:
            conn.execute("DROP TABLE IF EXISTS app_launches_legacy")
            conn.execute("ALTER TABLE app_launches RENAME TO app_launches_legacy")
            conn.execute(
                "DELETE FROM sync_state WHERE key IN "
                "('last_journal_ts', 'dynamic_apps', 'last_applied_dock')"
            )
        migrated = True

    with conn:
        conn.executescript(SCHEMA)

    columns = [row[1] for row in conn.execute("PRAGMA table_info(app_launches)")]
    if columns and "duration_seconds" not in columns:
        # Ajout non destructif : les sessions déjà importées restent valides,
        # leur durée sera renseignée au prochain --rebuild ou à l'arrêt.
        with conn:
            conn.execute(
                "ALTER TABLE app_launches ADD COLUMN duration_seconds REAL"
            )

    return conn, migrated


def get_state(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM sync_state WHERE key = ?", (key,)).fetchone()
    return row[0] if row else default


def set_state(conn: sqlite3.Connection, key: str, value: object) -> None:
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO sync_state (key, value) VALUES (?, ?)",
            (key, str(value)),
        )


def prune_db(conn: sqlite3.Connection, retention_days: int) -> None:
    cutoff = time.time() - max(1, int(retention_days)) * 86400
    with conn:
        conn.execute("DELETE FROM app_launches WHERE timestamp < ?", (cutoff,))


def vacuum(conn: sqlite3.Connection) -> None:
    with conn:
        conn.execute("DROP TABLE IF EXISTS app_launches_legacy")
    conn.execute("VACUUM")
