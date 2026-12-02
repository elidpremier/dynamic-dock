import json

import pytest

from dynamic_dock.config import (
    CONFIG_VERSION,
    DEFAULT_CONFIG,
    ConfigError,
    add_to_list,
    load_config,
    parse_config_value,
    remove_from_list,
    reset_config,
    save_config,
    set_config_value,
    validate_config,
)


def test_migration_v1_vers_v2(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "fixed_apps": ["firefox_firefox.desktop"],
                "lookback_days": 14,
            }
        ),
        encoding="utf-8",
    )

    config = load_config(path)

    assert config["config_version"] == CONFIG_VERSION
    assert config["lookback_days"] == 21
    assert config["fixed_apps"] == ["firefox_firefox.desktop"]
    assert config["min_sessions_to_add"] == 5

    # La migration est persistée
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["config_version"] == CONFIG_VERSION


def test_migration_v2_vers_v3_conserve_les_reglages(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "config_version": 2,
                "lookback_days": 30,
                "min_sessions_to_add": 8,
            }
        ),
        encoding="utf-8",
    )

    config = load_config(path)

    assert config["config_version"] == CONFIG_VERSION
    assert config["lookback_days"] == 30
    assert config["min_sessions_to_add"] == 8
    assert config["duration_weight"] == 0.5
    assert config["max_session_minutes"] == 480.0


def test_valeurs_par_defaut_ajoutees(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"config_version": CONFIG_VERSION}), encoding="utf-8")

    config = load_config(path)

    for key in DEFAULT_CONFIG:
        assert key in config


def test_save_roundtrip(tmp_path):
    path = tmp_path / "config.json"
    config = dict(DEFAULT_CONFIG)
    config["max_dock_items"] = 12

    save_config(config, path)
    assert load_config(path)["max_dock_items"] == 12


def test_example_matches_defaults():
    from pathlib import Path

    example = Path(__file__).resolve().parents[1] / "config.example.json"
    data = json.loads(example.read_text(encoding="utf-8"))
    assert set(data) == set(DEFAULT_CONFIG)
    for key in DEFAULT_CONFIG:
        assert data[key] == DEFAULT_CONFIG[key], key


def test_parse_types():
    assert parse_config_value("lookback_days", "30") == 30
    assert parse_config_value("time_decay_half_life_days", "7.5") == 7.5
    assert parse_config_value("duration_weight", "0.8") == 0.8
    assert parse_config_value("duration_reference_minutes", "15") == 15.0
    assert parse_config_value("max_session_minutes", "300") == 300.0
    assert parse_config_value("sync_gnome_on_kde", "oui") is True
    assert parse_config_value("sync_gnome_on_kde", "off") is False
    assert parse_config_value("target_desktop", "both") == "both"
    assert parse_config_value("fixed_apps", '["a.desktop", "b.desktop"]') == [
        "a.desktop",
        "b.desktop",
    ]
    assert parse_config_value("fixed_apps", "a.desktop, b.desktop") == [
        "a.desktop",
        "b.desktop",
    ]


@pytest.mark.parametrize(
    ("key", "raw"),
    [
        ("lookback_days", "0"),
        ("lookback_days", "beaucoup"),
        ("time_decay_half_life_days", "-1"),
        ("max_sessions_per_day", "0"),
        ("sync_gnome_on_kde", "peut-être"),
        ("target_desktop", "windows"),
        ("fixed_apps", "123"),
        ("fixed_apps", '["a.desktop", 3]'),
        ("inconnu", "1"),
        ("config_version", "3"),
    ],
)
def test_parse_rejects_invalid_values(key, raw):
    with pytest.raises(ConfigError):
        parse_config_value(key, raw)


def test_set_value_and_cross_validation_rollback():
    config = reset_config()
    old, new = set_config_value(config, "lookback_days", "30")
    assert (old, new) == (21, 30)
    assert config["lookback_days"] == 30

    # retention_days (90) reste >= lookback_days (30) : ok
    validate_config(config)

    # Passer lookback au-delà de la rétention doit échouer et annuler
    with pytest.raises(ConfigError):
        set_config_value(config, "lookback_days", "120")
    assert config["lookback_days"] == 30


def test_set_rebuild_above_retention_rejected():
    config = reset_config()
    with pytest.raises(ConfigError):
        set_config_value(config, "rebuild_days", "200")
    assert config["rebuild_days"] == 60


def test_validation_duree_plafond():
    config = reset_config()
    with pytest.raises(ConfigError):
        set_config_value(config, "max_session_minutes", "5")
    assert config["max_session_minutes"] == 480.0

    set_config_value(config, "duration_reference_minutes", "30")
    set_config_value(config, "max_session_minutes", "60")
    assert config["max_session_minutes"] == 60.0


def test_list_helpers():
    config = reset_config()
    assert add_to_list(config, "fixed_apps", "org.jamovi.jamovi.desktop")
    assert not add_to_list(config, "fixed_apps", "org.jamovi.jamovi.desktop")
    assert "org.jamovi.jamovi.desktop" in config["fixed_apps"]

    assert remove_from_list(config, "fixed_apps", "org.jamovi.jamovi.desktop")
    assert not remove_from_list(config, "fixed_apps", "org.jamovi.jamovi.desktop")


def test_reset_is_a_deep_copy():
    first = reset_config()
    first["fixed_apps"].append("perso.desktop")
    assert "perso.desktop" not in reset_config()["fixed_apps"]
    assert "perso.desktop" not in DEFAULT_CONFIG["fixed_apps"]


def test_load_config_returns_independent_lists(tmp_path):
    path = tmp_path / "config.json"
    config = load_config(path)
    config["fixed_apps"].append("perso.desktop")
    assert "perso.desktop" not in DEFAULT_CONFIG["fixed_apps"]

