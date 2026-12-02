"""Lecture et écriture des favoris GNOME Shell."""

from __future__ import annotations

import re
import subprocess
import sys

GSETTINGS_SCHEMA = "org.gnome.shell"
GSETTINGS_KEY = "favorite-apps"


def get_gnome_dock() -> list[str]:
    try:
        output = subprocess.check_output(
            ["gsettings", "get", GSETTINGS_SCHEMA, GSETTINGS_KEY],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        return re.findall(r"'([^']+)'", output)
    except (OSError, subprocess.CalledProcessError):
        return []


def set_gnome_dock(favorites: list[str]) -> bool:
    formatted = "[" + ", ".join(f"'{app}'" for app in favorites) + "]"
    try:
        subprocess.check_call(
            ["gsettings", "set", GSETTINGS_SCHEMA, GSETTINGS_KEY, formatted],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"[erreur] Mise à jour GNOME impossible : {exc}", file=sys.stderr)
        return False
