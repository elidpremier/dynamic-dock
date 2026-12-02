import sqlite3

from dynamic_dock.db import init_db, prune_db


def test_init_cree_les_tables(tmp_path):
    conn, migrated = init_db(tmp_path / "stats.db")
    assert migrated is False

    tables = {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    assert "app_launches" in tables
    assert "sync_state" in tables

    columns = [row[1] for row in conn.execute("PRAGMA table_info(app_launches)")]
    assert "unit" in columns
    assert "duration_seconds" in columns


def test_migration_ancien_schema(tmp_path):
    path = tmp_path / "stats.db"
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE app_launches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp REAL NOT NULL,
            desktop_file TEXT NOT NULL,
            source TEXT NOT NULL,
            UNIQUE(timestamp, desktop_file)
        );
        CREATE TABLE sync_state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT INTO app_launches (timestamp, desktop_file, source)
            VALUES (1.0, 'firefox_firefox.desktop', 'journalctl');
        INSERT INTO sync_state (key, value) VALUES ('last_journal_ts', '1.0');
        """
    )
    conn.commit()
    conn.close()

    conn, migrated = init_db(path)
    assert migrated is True

    tables = {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    assert "app_launches_legacy" in tables
    assert conn.execute("SELECT COUNT(*) FROM app_launches").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM sync_state").fetchone()[0] == 0


def test_prune(tmp_path):
    conn, _ = init_db(tmp_path / "stats.db")
    conn.execute(
        "INSERT INTO app_launches (timestamp, desktop_file, source, unit) "
        "VALUES (?, ?, ?, ?)",
        (1.0, "old.desktop", "test", "old-unit"),
    )
    conn.commit()

    prune_db(conn, 90)
    assert conn.execute("SELECT COUNT(*) FROM app_launches").fetchone()[0] == 0
