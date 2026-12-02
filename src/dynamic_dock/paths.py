"""Chemins XDG utilisés par l'application."""

from __future__ import annotations

import os
from pathlib import Path


def _xdg(env_name: str, default: Path) -> Path:
    value = os.environ.get(env_name)
    return Path(value).expanduser() if value else default


def config_home() -> Path:
    return _xdg("XDG_CONFIG_HOME", Path.home() / ".config")


def data_home() -> Path:
    return _xdg("XDG_DATA_HOME", Path.home() / ".local" / "share")


def config_dir() -> Path:
    return config_home() / "dynamic-dock"


def config_path() -> Path:
    return config_dir() / "config.json"


def db_path() -> Path:
    return data_home() / "dynamic-dock" / "dock_stats.db"


def kde_appletsrc_path() -> Path:
    return config_home() / "plasma-org.kde.plasma.desktop-appletsrc"
