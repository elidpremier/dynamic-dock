import json

import pytest

from dynamic_dock.config import DEFAULT_CONFIG
from dynamic_dock.db import init_db, set_state
from dynamic_dock.desktop import load_desktop_index
from dynamic_dock.journal import (
    _journal_command,
    decode_message,
    parse_wall_clock_duration,
    sync_journal,
)

NOW = 1_800_000_000.0


def write_desktop(directory, name, exec_line, hidden=False):
    lines = ["[Desktop Entry]", "Type=Application", f"Name={name}", f"Exec={exec_line}"]
    if hidden:
        lines.append("NoDisplay=true")
    (directory / name).write_text("\n".join(lines) + "\n", encoding="utf-8")


class FakeProc:
    def __init__(self, lines):
        self.stdout = iter(lines)

    def wait(self):
        return 0


def test_decode_message():
    assert decode_message("Started app-gnome-foo-1.scope") == "Started app-gnome-foo-1.scope"
    assert decode_message(None) == ""
    assert decode_message([ord("o"), ord("k")]) == "ok"


def test_journal_command():
    command = _journal_command(1234.0)
    assert command[0] == "journalctl"
    assert "--user" in command
    assert "@1234" in command
    assert any(field.startswith("--output-fields=") for field in command)


def test_parse_duree_systemd():
    assert parse_wall_clock_duration("4h 6min 8.344s") == pytest.approx(14768.344)
    assert parse_wall_clock_duration("2min 18.299s") == pytest.approx(138.299)
    assert parse_wall_clock_duration("404ms") == pytest.approx(0.404)
    assert parse_wall_clock_duration("1d 2h") == pytest.approx(93600.0)
    assert parse_wall_clock_duration("n'importe quoi") is None


def test_sync_journal_enregistre_la_duree(tmp_path, monkeypatch):
    write_desktop(tmp_path, "firefox_firefox.desktop", "firefox %u")

    config = dict(DEFAULT_CONFIG)
    config["rebuild_days"] = 60
    index = load_desktop_index([tmp_path])
    conn, _ = init_db(tmp_path / "stats.db")

    def start(unit, offset=0):
        return json.dumps(
            {
                "__REALTIME_TIMESTAMP": str(int((NOW - offset) * 1_000_000)),
                "USER_UNIT": unit,
                "MESSAGE": f"Started {unit}.",
            }
        )

    def consumed(unit, duration, offset):
        return json.dumps(
            {
                "__REALTIME_TIMESTAMP": str(int((NOW - offset) * 1_000_000)),
                "MESSAGE": (
                    f"{unit}: Consumed 1min CPU time over {duration} wall clock "
                    "time, 100M memory peak."
                ),
            }
        )

    lines = [
        start("app-gnome-firefox-111.scope", 30),
        consumed("app-gnome-firefox-111.scope", "2h 3min 4.5s", 20),
    ]

    import dynamic_dock.journal as journal

    monkeypatch.setattr(journal.subprocess, "Popen", lambda *a, **k: FakeProc(lines))

    added = sync_journal(conn, config, index, full_rebuild=True, now=NOW)

    assert added == 1
    row = conn.execute(
        "SELECT desktop_file, duration_seconds FROM app_launches"
    ).fetchone()
    assert row[0] == "firefox_firefox.desktop"
    assert row[1] == pytest.approx(7384.5)


def test_sync_journal_dedoublonne_et_ignore_le_bruit(tmp_path, monkeypatch):
    write_desktop(tmp_path, "firefox_firefox.desktop", "firefox %u")

    config = dict(DEFAULT_CONFIG)
    config["rebuild_days"] = 60
    config["exclude_apps"] = ["org.gnome.Yelp.desktop"]
    index = load_desktop_index([tmp_path])
    conn, _ = init_db(tmp_path / "stats.db")

    def entry(unit, offset=0):
        return json.dumps(
            {
                "__REALTIME_TIMESTAMP": str(int((NOW - offset) * 1_000_000)),
                "USER_UNIT": unit,
                "MESSAGE": f"Started {unit}.",
            }
        )

    lines = [
        entry("app-gnome-firefox-111.scope", 10),
        entry("app-gnome-firefox-111.scope", 5),  # doublon
        entry("app-gnome-yelp-222.scope", 20),  # exclu
        entry("dbus.service", 30),  # pas une application
        "pas du json",
        "",
    ]

    import dynamic_dock.journal as journal

    monkeypatch.setattr(journal.subprocess, "Popen", lambda *a, **k: FakeProc(lines))

    added = sync_journal(conn, config, index, full_rebuild=True, now=NOW)

    assert added == 1
    rows = list(conn.execute("SELECT desktop_file, unit FROM app_launches"))
    assert rows == [("firefox_firefox.desktop", "app-gnome-firefox-111.scope")]

    # Deuxième passage : l'unité existe déjà, elle ne doit pas être recomptée.
    added_again = sync_journal(conn, config, index, full_rebuild=False, now=NOW)
    assert added_again == 0
    assert conn.execute("SELECT COUNT(*) FROM app_launches").fetchone()[0] == 1


def test_sync_journal_sans_nouveaute(tmp_path, monkeypatch, capsys):
    config = dict(DEFAULT_CONFIG)
    index = load_desktop_index([tmp_path])
    conn, _ = init_db(tmp_path / "stats.db")
    set_state(conn, "last_journal_ts", NOW + 120)

    import dynamic_dock.journal as journal

    def boom(*args, **kwargs):
        raise AssertionError("journalctl ne doit pas être appelé")

    monkeypatch.setattr(journal.subprocess, "Popen", boom)
    added = sync_journal(conn, config, index, full_rebuild=False, now=NOW)
    assert added == 0
    assert "Journal déjà à jour" in capsys.readouterr().out
