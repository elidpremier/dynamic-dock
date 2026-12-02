import sqlite3

import pytest

from dynamic_dock.config import DEFAULT_CONFIG
from dynamic_dock.db import SCHEMA
from dynamic_dock.scoring import build_dock, compute_stats, eligibility

NOW = 1_800_000_000.0
DAY = 86400.0


@pytest.fixture
def config():
    value = dict(DEFAULT_CONFIG)
    value.update(
        {
            "max_dock_items": 25,
            "lookback_days": 21,
            "time_decay_half_life_days": 7,
            "session_gap_minutes": 20,
            "max_sessions_per_day": 3,
            "min_sessions_to_add": 5,
            "min_distinct_days_to_add": 3,
            "min_last_used_days_to_add": 10,
            "min_score_to_add": 1.2,
            "min_sessions_to_keep": 3,
            "min_distinct_days_to_keep": 2,
            "min_last_used_days_to_keep": 21,
            "min_score_to_keep": 0.5,
            "fixed_apps": ["fixed.desktop"],
            "exclude_apps": ["excluded.desktop"],
        }
    )
    return value


def make_db():
    conn = sqlite3.connect(":memory:")
    conn.executescript(SCHEMA)
    return conn


def add(conn, app, ts, unit=None, duration=None):
    conn.execute(
        "INSERT INTO app_launches "
        "(timestamp, desktop_file, source, unit, duration_seconds) "
        "VALUES (?, ?, ?, ?, ?)",
        (ts, app, "test", unit or f"{app}-{ts}", duration),
    )


def test_burst_est_une_seule_session(config):
    conn = make_db()
    for offset in range(100):
        add(conn, "burst.desktop", NOW - offset)
    stats = compute_stats(conn, config, now=NOW)
    assert stats["burst.desktop"].sessions == 1


def test_sessions_et_jours(config):
    conn = make_db()
    # 5 lancements sur 3 jours, espacés de plus de 20 minutes
    for day, hour in [(0, 9), (0, 14), (1, 9), (2, 9), (2, 15)]:
        add(conn, "regular.desktop", NOW - day * DAY - hour * 3600)
    stat = compute_stats(conn, config, now=NOW)["regular.desktop"]
    assert stat.sessions == 5
    assert stat.days == 3


def test_plafond_par_jour(config):
    conn = make_db()
    # 10 sessions espacées de 40 min, toutes dans la même journée
    for index in range(10):
        add(conn, "intensive.desktop", NOW - index * 2400)
    stat = compute_stats(conn, config, now=NOW)["intensive.desktop"]
    assert stat.sessions == 10
    assert stat.counted_sessions == 3
    assert stat.days == 1


def test_decroissance_demi_vie(config):
    conn = make_db()
    add(conn, "recent.desktop", NOW)
    add(conn, "old.desktop", NOW - 7 * DAY)
    stats = compute_stats(conn, config, now=NOW)
    ratio = stats["old.desktop"].score / stats["recent.desktop"].score
    assert ratio == pytest.approx(0.5, rel=0.01)


def test_jamovi_et_edge_exclus(config):
    conn = make_db()
    # jamovi : 2 sessions sur 2 jours
    add(conn, "jamovi.desktop", NOW - 9 * DAY)
    add(conn, "jamovi.desktop", NOW - 13 * DAY)
    # Edge : 2 sessions sur 2 jours
    add(conn, "edge.desktop", NOW - 8 * DAY)
    add(conn, "edge.desktop", NOW - 9 * DAY)
    stats = compute_stats(conn, config, now=NOW)

    dock, dynamic = build_dock(
        stats,
        config,
        ["fixed.desktop", "jamovi.desktop", "edge.desktop"],
        previous_dynamic=[],
    )
    assert "jamovi.desktop" not in dock
    assert "edge.desktop" not in dock
    assert dynamic == []


def test_application_reguliere_ajoutee(config):
    conn = make_db()
    for day in (0, 1, 2):
        add(conn, "regular.desktop", NOW - day * DAY)
    add(conn, "regular.desktop", NOW - 2 * DAY - 3600)
    add(conn, "regular.desktop", NOW - 2 * DAY - 7200)
    stats = compute_stats(conn, config, now=NOW)

    dock, dynamic = build_dock(
        stats, config, ["fixed.desktop", "regular.desktop"], previous_dynamic=[]
    )
    assert dock == ["fixed.desktop", "regular.desktop"]
    assert dynamic == ["regular.desktop"]


def test_hysteresis_maintien(config):
    conn = make_db()
    for day in (0, 1):
        add(conn, "previous.desktop", NOW - day * DAY)
    add(conn, "previous.desktop", NOW - DAY - 3600)
    stats = compute_stats(conn, config, now=NOW)

    # Sans historique : 3 sessions / 2 jours < 5 / 3 -> exclu
    dock, _ = build_dock(stats, config, ["previous.desktop"], previous_dynamic=[])
    assert dock == []

    # Avec historique : les seuils de maintien (3 / 2) suffisent
    dock, _ = build_dock(
        stats, config, ["previous.desktop"], previous_dynamic=["previous.desktop"]
    )
    assert dock == ["previous.desktop"]


def test_inactif_exclu(config):
    conn = make_db()
    for day in (11, 12, 13):
        add(conn, "stale.desktop", NOW - day * DAY)
    stats = compute_stats(conn, config, now=NOW)
    dock, _ = build_dock(stats, config, ["stale.desktop"], previous_dynamic=[])
    assert dock == []


def test_exclu_et_fixe(config):
    conn = make_db()
    for day in (0, 1, 2):
        add(conn, "excluded.desktop", NOW - day * DAY)
        add(conn, "excluded.desktop", NOW - day * DAY - 3600)
    stats = compute_stats(conn, config, now=NOW)
    dock, _ = build_dock(
        stats,
        config,
        ["fixed.desktop", "excluded.desktop"],
        previous_dynamic=[],
    )
    assert dock == ["fixed.desktop"]


def test_limite_de_places(config):
    config["max_dock_items"] = 2
    conn = make_db()
    for app in ("a.desktop", "b.desktop", "c.desktop"):
        for day in (0, 1, 2):
            add(conn, app, NOW - day * DAY)
            add(conn, app, NOW - day * DAY - 3600)
    stats = compute_stats(conn, config, now=NOW)
    dock, dynamic = build_dock(
        stats,
        config,
        ["fixed.desktop", "a.desktop", "b.desktop", "c.desktop"],
        previous_dynamic=[],
    )
    assert dock[0] == "fixed.desktop"
    assert len(dock) == 2
    assert len(dynamic) == 1


def test_raison_eligibility(config):
    conn = make_db()
    add(conn, "jamovi.desktop", NOW - 9 * DAY)
    add(conn, "jamovi.desktop", NOW - 13 * DAY)
    stats = compute_stats(conn, config, now=NOW)
    ok, reason = eligibility(
        "jamovi.desktop",
        stats["jamovi.desktop"],
        config,
        fixed_set=set(),
        excluded_set=set(),
        previous_dynamic=set(),
    )
    assert not ok
    assert reason.startswith("sessions<")


def test_duree_absente_est_neutre(config):
    """Sans durée connue, le score reste exactement celui des sessions."""
    conn = make_db()
    for day in (0, 1, 2):
        add(conn, "no_duration.desktop", NOW - day * DAY)

    config["duration_weight"] = 0.5
    stat = compute_stats(conn, config, now=NOW)["no_duration.desktop"]

    # Une seule application : sa durée de référence est la sienne, donc le
    # multiplicateur vaut 1. Le score est la somme des décroissances.
    assert stat.score == pytest.approx(
        2 ** (-0 / 7) + 2 ** (-1 / 7) + 2 ** (-2 / 7), rel=0.01
    )
    assert stat.timed_sessions == 0
    assert stat.avg_minutes == 0.0


def test_duree_pondere_le_classement(config):
    """À fréquence égale, une application utilisée plus longtemps passe devant."""
    conn = make_db()
    for day in (0, 1, 2):
        add(conn, "long.desktop", NOW - day * DAY, duration=2 * 3600)
        add(conn, "short.desktop", NOW - day * DAY, duration=60)

    config["duration_weight"] = 0.5
    stats = compute_stats(conn, config, now=NOW)

    assert stats["long.desktop"].score > stats["short.desktop"].score
    assert stats["long.desktop"].avg_minutes == pytest.approx(120.0)
    assert stats["short.desktop"].avg_minutes == pytest.approx(1.0)
    # La centrage garde des scores du même ordre que le nombre de sessions.
    assert stats["long.desktop"].score < 4.5
    assert stats["short.desktop"].score > 1.5


def test_duree_plafonnee(config):
    """Au-delà du plafond, deux durées différentes donnent le même score."""
    conn = make_db()
    add(conn, "cap.desktop", NOW, duration=480 * 60)
    add(conn, "huge.desktop", NOW, duration=7 * 24 * 3600)

    config["duration_weight"] = 0.5
    stats = compute_stats(conn, config, now=NOW)

    assert stats["cap.desktop"].score == pytest.approx(stats["huge.desktop"].score)
    assert stats["huge.desktop"].total_minutes == pytest.approx(480.0)


def test_duree_desactivee(config):
    """duration_weight=0 restitue exactement l'ancien score par sessions."""
    conn = make_db()
    for day in (0, 1, 2):
        add(conn, "with.desktop", NOW - day * DAY, duration=3600)
        add(conn, "without.desktop", NOW - day * DAY)

    config["duration_weight"] = 0.0
    stats = compute_stats(conn, config, now=NOW)

    assert stats["with.desktop"].score == pytest.approx(
        stats["without.desktop"].score
    )


def test_duree_multiple_prend_le_maximum(config):
    """Plusieurs unités pour un même lancement ne cumulent pas leur durée."""
    conn = make_db()
    add(conn, "multi.desktop", NOW, unit="app-multi-1.scope", duration=5)
    add(conn, "multi.desktop", NOW + 30, unit="app-multi-2.scope", duration=3600)

    config["duration_weight"] = 0.5
    stat = compute_stats(conn, config, now=NOW)["multi.desktop"]

    assert stat.sessions == 1
    assert stat.timed_sessions == 1
    assert stat.avg_minutes == pytest.approx(60.0)
