"""Lecture incrémentale du journal systemd et enregistrement des lancements."""

from __future__ import annotations

import json
import re
import sqlite3
import subprocess
import sys
import time
from collections.abc import Mapping
from typing import Any

from .db import get_state, set_state
from .desktop import DesktopIndex, is_app_unit, is_background, resolve_unit, unescape_systemd_name

START_UNIT_RE = re.compile(r"^Started\s+((?:app-|snap\.).+?\.(?:scope|service))\.?$")
CONSUMED_RE = re.compile(
    r"^(?P<unit>.+?):\s+Consumed\b.*?\bover\s+(?P<duration>.+?)\s+wall clock time"
)
DURATION_TOKEN_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(d|h|min|ms|us|µs|s)\b")
DURATION_FACTORS = {
    "d": 86400.0,
    "h": 3600.0,
    "min": 60.0,
    "s": 1.0,
    "ms": 0.001,
    "us": 1e-6,
    "µs": 1e-6,
}


def parse_wall_clock_duration(text: str) -> float | None:
    """Convertit ``4h 6min 8.344s`` ou ``404ms`` en secondes."""
    total = 0.0
    found = False
    for value, unit in DURATION_TOKEN_RE.findall(text):
        total += float(value) * DURATION_FACTORS[unit]
        found = True
    return total if found else None


def decode_message(message: Any) -> str:
    if isinstance(message, list):
        try:
            return bytes(message).decode("utf-8", "replace")
        except (TypeError, ValueError):
            return ""
    return message or ""


def _journal_command(since_ts: float) -> list[str]:
    return [
        "journalctl",
        "--user",
        "--since",
        f"@{int(since_ts)}",
        "-o",
        "json",
        "--output-fields=__REALTIME_TIMESTAMP,USER_UNIT,_SYSTEMD_USER_UNIT,MESSAGE",
        "--no-pager",
        "-q",
    ]


def sync_journal(
    conn: sqlite3.Connection,
    config: Mapping[str, Any],
    index: DesktopIndex,
    full_rebuild: bool = False,
    *,
    now: float | None = None,
) -> int:
    """Importe les nouveaux lancements. Retourne le nombre d'événements ajoutés."""
    now = now if now is not None else time.time()

    if full_rebuild:
        last_ts = 0.0
        since_ts = now - max(1, int(config["rebuild_days"])) * 86400
    else:
        try:
            last_ts = float(get_state(conn, "last_journal_ts", 0) or 0)
        except (TypeError, ValueError):
            last_ts = 0.0
        if last_ts > now + 3600:  # horloge modifiée
            last_ts = 0.0
        since_ts = (
            last_ts - 60
            if last_ts
            else now - max(1, int(config["lookback_days"])) * 86400
        )

    if since_ts >= now:
        print("[sync] Journal déjà à jour.")
        return 0

    try:
        proc = subprocess.Popen(
            _journal_command(since_ts),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            errors="replace",
        )
    except OSError as exc:
        print(f"[erreur] journalctl indisponible : {exc}", file=sys.stderr)
        return 0

    max_seen = last_ts
    batch: list[tuple[float, str, str, str]] = []
    seen_units: set[str] = set()
    durations: dict[str, float] = {}

    assert proc.stdout is not None
    for line in proc.stdout:
        try:
            entry = json.loads(line)
            ts = int(entry["__REALTIME_TIMESTAMP"]) / 1_000_000.0
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            continue

        if ts > max_seen:
            max_seen = ts

        message = decode_message(entry.get("MESSAGE"))

        # Ligne d'arrêt : « unit: Consumed ... over 4h 6min 8.344s wall clock time ».
        # On l'associe au lancement déjà enregistré pour connaître sa durée.
        consumed = CONSUMED_RE.match(message)
        if consumed:
            seconds = parse_wall_clock_duration(consumed.group("duration"))
            if seconds is not None:
                unit = unescape_systemd_name(consumed.group("unit").rstrip("."))
                if is_app_unit(unit):
                    desktop_file = resolve_unit(unit, index)
                    if (
                        desktop_file
                        and desktop_file in index.valid
                        and not is_background(unit, desktop_file, config)
                    ):
                        durations[unit] = max(durations.get(unit, 0.0), seconds)
            continue

        unit = entry.get("USER_UNIT") or entry.get("_SYSTEMD_USER_UNIT") or ""
        if not unit:
            match = START_UNIT_RE.match(message)
            if match:
                unit = match.group(1)
        if not unit:
            continue

        unit = unescape_systemd_name(unit.rstrip("."))
        if not is_app_unit(unit):
            continue

        desktop_file = resolve_unit(unit, index)
        if not desktop_file or desktop_file not in index.valid:
            continue
        if is_background(unit, desktop_file, config):
            continue
        if unit in seen_units:
            continue

        seen_units.add(unit)
        batch.append((ts, desktop_file, "journalctl", unit))

    proc.wait()

    inserted = 0
    if batch:
        before = conn.total_changes
        with conn:
            conn.executemany(
                "INSERT OR IGNORE INTO app_launches "
                "(timestamp, desktop_file, source, unit) VALUES (?, ?, ?, ?)",
                batch,
            )
        inserted = conn.total_changes - before

    updated = 0
    if durations:
        with conn:
            for unit, seconds in durations.items():
                cursor = conn.execute(
                    "UPDATE app_launches SET duration_seconds = ? "
                    "WHERE unit = ? AND (duration_seconds IS NULL "
                    "OR duration_seconds < ?)",
                    (seconds, unit, seconds),
                )
                updated += cursor.rowcount

    if max_seen > last_ts:
        set_state(conn, "last_journal_ts", max_seen)

    print(
        f"[sync] {inserted} nouveau(x) lancement(s), "
        f"{updated} durée(s) mise(s) à jour."
    )
    return inserted
