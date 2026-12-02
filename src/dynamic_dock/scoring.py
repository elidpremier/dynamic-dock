"""Calcul des scores d'usage et construction du dock."""

from __future__ import annotations

import math
import sqlite3
import time
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class AppStat:
    desktop_file: str
    sessions: int
    counted_sessions: int
    days: int
    score: float
    last_used: float
    days_since_last: float
    per_day: Counter
    total_minutes: float = 0.0
    avg_minutes: float = 0.0
    timed_sessions: int = 0


@dataclass
class _Session:
    ts: float
    durations: tuple[float, ...] = ()


def _duration_ratio(seconds: float, cap_seconds: float, reference_seconds: float) -> float:
    """Ramène une durée dans [0, 1] avec une échelle logarithmique.

    Une session très longue ne peut pas écraser le classement : au-delà du
    plafond, le gain est nul. L'échelle log évite qu'une session de 8 h vaille
    48 fois une session de 10 min.
    """
    capped = min(max(0.0, seconds), cap_seconds)
    denominator = math.log1p(cap_seconds / reference_seconds)
    if denominator <= 0:
        return 0.0
    return math.log1p(capped / reference_seconds) / denominator


def _build_sessions(
    events: list[tuple[float, float | None]], gap_seconds: float
) -> list[_Session]:
    sessions: list[_Session] = []
    for ts, raw_duration in events:
        if not sessions or ts - sessions[-1].ts > gap_seconds:
            sessions.append(_Session(ts))
        if raw_duration is None:
            continue
        try:
            duration = float(raw_duration)
        except (TypeError, ValueError):
            continue
        if duration <= 0 or not math.isfinite(duration):
            continue
        sessions[-1].durations += (duration,)
    return sessions


def compute_stats(
    conn: sqlite3.Connection,
    config: Mapping[str, Any],
    *,
    now: float | None = None,
) -> dict[str, AppStat]:
    """Agrège les événements en sessions puis calcule un score par application.

    Le score est une somme de sessions pondérées par :
    - la décroissance temporelle (demi-vie) ;
    - la durée d'utilisation, saturée et centrée sur la moyenne personnelle.
    """
    now = now if now is not None else time.time()
    cutoff = now - max(1, int(config["lookback_days"])) * 86400

    per_app_events: dict[str, list[tuple[float, float | None]]] = defaultdict(list)
    for desktop_file, ts, duration in conn.execute(
        "SELECT desktop_file, timestamp, duration_seconds FROM app_launches "
        "WHERE timestamp >= ? ORDER BY timestamp",
        (cutoff,),
    ):
        per_app_events[desktop_file].append((float(ts), duration))

    gap_seconds = max(1, int(config["session_gap_minutes"])) * 60
    max_per_day = max(1, int(config["max_sessions_per_day"]))
    half_life = max(0.1, float(config["time_decay_half_life_days"]))
    decay = math.log(2) / (half_life * 86400)

    def weight(ts: float) -> float:
        return math.exp(-decay * max(0.0, now - ts))

    sessions_by_app: dict[str, list[_Session]] = {}
    counted_by_app: dict[str, list[_Session]] = {}
    per_day_by_app: dict[str, Counter] = {}

    for app, events in per_app_events.items():
        sessions = _build_sessions(events, gap_seconds)
        sessions_by_app[app] = sessions

        counted: list[_Session] = []
        per_day: Counter = Counter()
        for session in sessions:
            day = datetime.fromtimestamp(session.ts).date()
            if per_day[day] >= max_per_day:
                continue
            per_day[day] += 1
            counted.append(session)

        counted_by_app[app] = counted
        per_day_by_app[app] = per_day

    duration_weight = float(config.get("duration_weight", 0.0) or 0.0)
    reference_seconds = float(config["duration_reference_minutes"]) * 60
    cap_seconds = float(config["max_session_minutes"]) * 60

    # Durée « typique » de l'utilisateur, pondérée par la récence : la moyenne
    # des multiplicateurs vaut 1, donc les seuils en « sessions » restent valables.
    reference_ratio = 0.0
    if duration_weight > 0:
        ratio_sum = 0.0
        ratio_weight = 0.0
        for counted in counted_by_app.values():
            for session in counted:
                if not session.durations:
                    continue
                session_weight = weight(session.ts)
                ratio = _duration_ratio(
                    max(session.durations), cap_seconds, reference_seconds
                )
                ratio_sum += session_weight * ratio
                ratio_weight += session_weight
        if ratio_weight:
            reference_ratio = ratio_sum / ratio_weight

    stats: dict[str, AppStat] = {}

    for app, sessions in sessions_by_app.items():
        counted = counted_by_app[app]
        per_day = per_day_by_app[app]

        score = 0.0
        timed_sessions = 0
        total_minutes = 0.0

        for session in counted:
            session_weight = weight(session.ts)
            multiplier = 1.0

            if session.durations:
                seconds = max(session.durations)
                timed_sessions += 1
                total_minutes += min(seconds, cap_seconds) / 60.0

                if duration_weight > 0:
                    ratio = _duration_ratio(seconds, cap_seconds, reference_seconds)
                    multiplier = max(
                        0.05, 1.0 + duration_weight * (ratio - reference_ratio)
                    )

            score += session_weight * multiplier

        last_used = sessions[-1].ts if sessions else 0.0
        stats[app] = AppStat(
            desktop_file=app,
            sessions=len(sessions),
            counted_sessions=len(counted),
            days=len(per_day),
            score=score,
            last_used=last_used,
            days_since_last=((now - last_used) / 86400.0) if last_used else 1e9,
            per_day=per_day,
            total_minutes=total_minutes,
            avg_minutes=(total_minutes / timed_sessions) if timed_sessions else 0.0,
            timed_sessions=timed_sessions,
        )

    return stats


def eligibility(
    app: str,
    stat: AppStat,
    config: Mapping[str, Any],
    fixed_set: set[str],
    excluded_set: set[str],
    previous_dynamic: set[str],
) -> tuple[bool, str]:
    """Retourne ``(ok, raison)`` pour une application."""
    if app in fixed_set:
        return True, "fixe"
    if app in excluded_set:
        return False, "exclu (config)"

    if app in previous_dynamic:
        if stat.sessions < int(config["min_sessions_to_keep"]):
            return False, f"sessions<{config['min_sessions_to_keep']} (maintien)"
        if stat.days < int(config["min_distinct_days_to_keep"]):
            return False, f"jours<{config['min_distinct_days_to_keep']} (maintien)"
        if stat.days_since_last > float(config["min_last_used_days_to_keep"]):
            return False, f"inactif>{config['min_last_used_days_to_keep']}j (maintien)"
        if stat.score < float(config["min_score_to_keep"]):
            return False, f"score<{config['min_score_to_keep']} (maintien)"
        return True, "gardé"

    if stat.sessions < int(config["min_sessions_to_add"]):
        return False, f"sessions<{config['min_sessions_to_add']}"
    if stat.days < int(config["min_distinct_days_to_add"]):
        return False, f"jours<{config['min_distinct_days_to_add']}"
    if stat.days_since_last > float(config["min_last_used_days_to_add"]):
        return False, f"inactif>{config['min_last_used_days_to_add']}j"
    if stat.score < float(config["min_score_to_add"]):
        return False, f"score<{config['min_score_to_add']}"
    return True, "ajouté"


def build_dock(
    stats: Mapping[str, AppStat],
    config: Mapping[str, Any],
    valid_desktops: Iterable[str],
    previous_dynamic: Iterable[str],
) -> tuple[list[str], list[str]]:
    """Retourne ``(dock_complet, applications_dynamiques)``."""
    valid = set(valid_desktops)

    fixed: list[str] = []
    for app in config.get("fixed_apps", []):
        if app in valid and app not in fixed:
            fixed.append(app)

    fixed_set = set(fixed)
    excluded_set = set(config.get("exclude_apps", []))
    previous = set(previous_dynamic)

    dynamic: list[str] = []
    for app, stat in stats.items():
        if app in fixed_set or app in excluded_set or app not in valid:
            continue
        ok, _ = eligibility(app, stat, config, fixed_set, excluded_set, previous)
        if ok:
            dynamic.append(app)

    dynamic.sort(key=lambda app: (stats[app].score, stats[app].last_used), reverse=True)
    slots = max(0, int(config["max_dock_items"]) - len(fixed))
    dynamic = dynamic[:slots]

    return fixed + dynamic, dynamic
