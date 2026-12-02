"""Détection de l'environnement de bureau actif."""

from __future__ import annotations

import os
import subprocess


def _dbus_name_has_owner(name: str) -> bool:
    try:
        result = subprocess.run(
            [
                "gdbus",
                "call",
                "--session",
                "--dest",
                "org.freedesktop.DBus",
                "--object-path",
                "/org/freedesktop/DBus",
                "--method",
                "org.freedesktop.DBus.NameHasOwner",
                name,
            ],
            capture_output=True,
            text=True,
            timeout=2,
        )
        return "(true,)" in result.stdout.lower()
    except (OSError, subprocess.SubprocessError):
        return False


def detect_desktop_environment() -> str:
    """Retourne ``kde``, ``gnome`` ou ``unknown``."""
    if _dbus_name_has_owner("org.kde.plasmashell"):
        return "kde"
    if _dbus_name_has_owner("org.gnome.Shell"):
        return "gnome"

    xdg_current = os.environ.get("XDG_CURRENT_DESKTOP", "").upper()
    desktop_session = os.environ.get("DESKTOP_SESSION", "").upper()
    if (
        "KDE" in xdg_current
        or "KDE" in desktop_session
        or os.environ.get("KDE_FULL_SESSION") == "true"
    ):
        return "kde"
    if "GNOME" in xdg_current or "GNOME" in desktop_session or "UBUNTU" in xdg_current:
        return "gnome"

    try:
        processes = set(
            subprocess.check_output(
                ["ps", "-u", str(os.getuid()), "-o", "comm="],
                text=True,
            ).splitlines()
        )
        if "plasmashell" in processes:
            return "kde"
        if "gnome-shell" in processes:
            return "gnome"
    except (OSError, subprocess.SubprocessError):
        pass

    return "unknown"
