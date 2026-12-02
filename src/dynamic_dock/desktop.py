"""Index des fichiers .desktop et résolution des unités systemd."""

from __future__ import annotations

import os
import re
import shlex
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

# Unités qui ne correspondent pas à une application lancée par l'utilisateur.
# Comparaison par sous-chaîne sur (unité + identifiant desktop), en minuscules.
BACKGROUND_TOKENS = (
    "snapd-desktop-integration",
    "prompting-client",
    "canonical-livepatch",
    "firmware-updater",
    "update-notifier",
    "ubuntu-advantage",
    "ubuntu-report",
    "evolution-alarm-notify",
    "evolution-source-registry",
    "evolution-addressbook",
    "evolution-calendar",
    "settingsdaemon",
    "snap-userd-autostart",
    "xdg-desktop-portal",
    "xdg-permission-store",
    "xdg-document-portal",
    "xdg-terminal-exec",
    "flatpak-portal",
    "gvfs",
    "pipewire",
    "wireplumber",
    "at-spi",
    "ibus",
    "kde-baloo",
    "baloo",
    "kactivitymanager",
    "kded",
    "kglobalaccel",
    "kscreen",
    "ksmserver",
    "kwallet",
    "powerdevil",
    "polkit",
    "kioworker",
    "gmenudbusmenuproxy",
    "xembedsniproxy",
    "systemsettings",
    "gnome-software",
    "gnome-bluetooth-panel",
    "gnome-control-center",
    "user-dirs-update",
    "im-launch",
    "geoclue",
    "kalendarac",
    "discovernotifier",
    "desktop-security-center",
    "gnome-session",
    "org.gnome.shell",
    "gnome-keyring",
    "gcr-ssh-agent",
    "speech-dispatcher",
    "dbus-daemon",
    "xdg-dbus-proxy",
    "tracker-miner",
    "tracker3",
    "gnome-online-accounts",
    "goa-",
    "kdeconnect",
    "plasmashell",
    "kwin",
    "xwayland",
    "gvfsd",
)

SERVICE_INSTANCE_RE = re.compile(r"^[^\s@]+@[0-9a-fA-F][0-9a-fA-F-]{7,}\.service$")
UUID_RE = re.compile(r"-[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
PID_RE = re.compile(r"-\d+$")
INSTANCE_RE = re.compile(r"@[0-9a-fA-F][0-9a-fA-F-]{7,}.*$")


@dataclass(frozen=True)
class DesktopIndex:
    """Fichiers .desktop valides et table de résolution normalisée."""

    valid: frozenset[str]
    mapping: Mapping[str, str]


def default_desktop_dirs() -> list[Path]:
    return [
        Path("/usr/share/applications"),
        Path.home() / ".local" / "share" / "applications",
        Path("/var/lib/snapd/desktop/applications"),
        Path("/var/lib/flatpak/exports/share/applications"),
        Path.home() / ".local" / "share" / "flatpak" / "exports" / "share" / "applications",
    ]


def norm(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def unescape_systemd_name(name: str) -> str:
    def repl(match: re.Match[str]) -> str:
        try:
            return chr(int(match.group(1), 16))
        except ValueError:
            return match.group(0)

    return re.sub(r"\\x([0-9a-fA-F]{2})", repl, name)


def _executable_name(command: str) -> str | None:
    try:
        parts = shlex.split(command)
    except ValueError:
        parts = command.split()

    while parts and parts[0] in ("env",):
        parts = parts[1:]

    if len(parts) >= 3 and parts[0] == "flatpak" and parts[1] == "run":
        return parts[2]
    if len(parts) >= 3 and parts[0] == "snap" and parts[1] == "run":
        return parts[2]
    if parts:
        return os.path.basename(parts[0])
    return None


def load_desktop_index(
    dirs: Iterable[Path] | None = None,
    extra_dirs: Iterable[str | Path] | None = None,
) -> DesktopIndex:
    entries: list[tuple[str, bool, str | None]] = []

    directories: list[Path] = []
    for directory in dirs if dirs is not None else default_desktop_dirs():
        path = Path(directory).expanduser()
        if path not in directories:
            directories.append(path)
    for directory in extra_dirs or []:
        path = Path(directory).expanduser()
        if path not in directories:
            directories.append(path)

    for directory in directories:
        if not directory.is_dir():
            continue

        for filename in directory.iterdir():
            if filename.suffix != ".desktop":
                continue

            hidden = False
            executable = None
            try:
                with filename.open("r", encoding="utf-8", errors="ignore") as handle:
                    for line in handle:
                        if line.startswith("NoDisplay="):
                            hidden = line.split("=", 1)[1].strip().lower() == "true"
                        elif line.startswith("Exec=") and executable is None:
                            executable = _executable_name(line.split("=", 1)[1].strip())
            except OSError:
                pass

            entries.append((filename.name, hidden, executable))

    valid = frozenset(filename for filename, _, _ in entries)
    mapping: dict[str, str] = {}

    def register(key: str | None, desktop_file: str) -> None:
        if not key:
            return
        normalized = norm(key)
        if normalized and normalized not in mapping:
            mapping[normalized] = desktop_file

    # 1) Les noms de fichiers .desktop sont prioritaires. Cela évite qu'un
    #    handler NoDisplay (ex. positron-url-handler) vole les lancements de
    #    l'application principale via un Exec identique.
    for filename, _, _ in entries:
        register(filename[:-8], filename)

    # 2) Puis les noms d'exécutables, en commençant par les entrées visibles.
    for filename, _, executable in sorted(entries, key=lambda item: item[1]):
        register(executable, filename)

    return DesktopIndex(valid=valid, mapping=mapping)


def is_app_unit(unit: str) -> bool:
    if unit.startswith(("app-", "snap.")):
        return True
    return bool(SERVICE_INSTANCE_RE.match(unit))


def resolve_unit(unit: str, index: DesktopIndex) -> str | None:
    """Transforme ``app-gnome-foo-1234.scope`` en fichier .desktop."""
    value = unescape_systemd_name(unit).rstrip(".")
    value = INSTANCE_RE.sub("", value)
    value = re.sub(r"\.(scope|service)$", "", value)
    value = re.sub(r"^(app-gnome-|app-flatpak-|app-|snap\.)", "", value)

    if "/" in value:
        value = os.path.basename(value)

    value = UUID_RE.sub("", value)
    value = PID_RE.sub("", value)

    for candidate in [value, *value.split(".")]:
        matched = index.mapping.get(norm(candidate))
        if matched:
            return matched
    return None


def is_background(unit: str, desktop_file: str, config: Mapping[str, object]) -> bool:
    if desktop_file in set(config.get("exclude_apps", [])):  # type: ignore[arg-type]
        return True

    tokens = config.get("background_tokens")
    if not isinstance(tokens, (list, tuple)):
        tokens = BACKGROUND_TOKENS

    haystack = f"{unit} {desktop_file}".lower()
    if any(
        isinstance(token, str) and token and token.lower() in haystack
        for token in tokens
    ):
        return True

    for pattern in config.get("ignore_unit_patterns", []):  # type: ignore[union-attr]
        try:
            if re.search(pattern, unit, re.IGNORECASE):
                return True
        except (re.error, TypeError):
            pass
    return False
