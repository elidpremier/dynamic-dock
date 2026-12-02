from dynamic_dock.cli import main
from dynamic_dock.config import load_config


def test_cli_set_puis_get(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))

    assert main(["--set", "lookback_days=30"]) == 0
    assert load_config()["lookback_days"] == 30
    capsys.readouterr()

    assert main(["--get", "lookback_days"]) == 0
    assert capsys.readouterr().out.strip() == "30"


def test_cli_set_plusieurs_fois(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))

    code = main(
        [
            "--set",
            "lookback_days=30",
            "--set",
            "time_decay_half_life_days=14",
            "--set",
            "target_desktop=both",
        ]
    )
    assert code == 0

    config = load_config()
    assert config["lookback_days"] == 30
    assert config["time_decay_half_life_days"] == 14.0
    assert config["target_desktop"] == "both"


def test_cli_ajout_et_retrait_fixed(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))

    assert main(["--add-fixed", "org.jamovi.jamovi.desktop"]) == 0
    assert "org.jamovi.jamovi.desktop" in load_config()["fixed_apps"]

    assert main(["--remove-fixed", "org.jamovi.jamovi.desktop"]) == 0
    assert "org.jamovi.jamovi.desktop" not in load_config()["fixed_apps"]


def test_cli_valeur_invalide_ne_sauvegarde_rien(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))

    code = main(["--set", "lookback_days=0"])

    assert code == 2
    assert "doit être" in capsys.readouterr().err
    assert load_config()["lookback_days"] == 21


def test_cli_incoherence_ne_sauvegarde_rien(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))

    code = main(["--set", "lookback_days=120"])

    assert code == 2
    assert "retention_days" in capsys.readouterr().err
    assert load_config()["lookback_days"] == 21


def test_cli_cle_inconnue(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))

    assert main(["--get", "inexistant"]) == 2
    assert "inconnu" in capsys.readouterr().err.lower()
