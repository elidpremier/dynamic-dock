"""Chargement, migration, validation et sauvegarde de la configuration."""

from __future__ import annotations

import copy
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .desktop import BACKGROUND_TOKENS as DEFAULT_BACKGROUND_TOKENS
from .paths import config_path

CONFIG_VERSION = 3

DEFAULT_CONFIG: dict[str, Any] = {
    "config_version": CONFIG_VERSION,
    "max_dock_items": 25,
    "fixed_apps": [
        "org.gnome.Nautilus.desktop",
        "org.gnome.Terminal.desktop",
        "firefox_firefox.desktop",
        "org.kde.dolphin.desktop",
        "org.kde.kate.desktop",
    ],
    "exclude_apps": [
        "snap-store_snap-store.desktop",
        "org.kde.discover.desktop",
        "com.mattjakeman.ExtensionManager.desktop",
        "xdg-desktop-portal-gtk.desktop",
        "xdg-desktop-portal-kde.desktop",
        "org.gnome.Evolution-alarm-notify.desktop",
        "gnome-power-panel.desktop",
        "xdman.desktop",
        "org.gnome.Yelp.desktop",
        "systemsettings.desktop",
        "kcm_filetypes.desktop",
        "org.kde.systemsettings.desktop",
        "gnome-bluetooth-panel.desktop",
        "user-dirs-update-gtk.desktop",
        "org.freedesktop.IBus.Panel.Emojier.desktop",
        "gnome-software-local-file-flatpak.desktop",
        "update-manager.desktop",
        "virt-manager.desktop",
    ],
    # Fenêtre d'analyse et décroissance
    "lookback_days": 21,
    "time_decay_half_life_days": 7,
    # Déduplication : deux événements séparés de moins de N minutes = 1 session
    "session_gap_minutes": 20,
    # Maximum de sessions comptées par jour
    "max_sessions_per_day": 3,
    # Durée d'utilisation : poids, référence et plafond par session
    "duration_weight": 0.5,
    "duration_reference_minutes": 10.0,
    "max_session_minutes": 480.0,
    # Seuils pour ENTRER dans le dock
    "min_sessions_to_add": 5,
    "min_distinct_days_to_add": 3,
    "min_last_used_days_to_add": 10,
    "min_score_to_add": 1.2,
    # Seuils pour RESTER dans le dock (hystérésis)
    "min_sessions_to_keep": 3,
    "min_distinct_days_to_keep": 2,
    "min_last_used_days_to_keep": 21,
    "min_score_to_keep": 0.5,
    # Base de données
    "retention_days": 90,
    "rebuild_days": 60,
    # Comportement
    "sync_gnome_on_kde": False,
    "target_desktop": "auto",
    # Emplacements .desktop supplémentaires (en plus des emplacements XDG)
    "extra_desktop_dirs": [],
    # Unités à ignorer, en plus des filtres internes (regex, insensible à la casse)
    "ignore_unit_patterns": [],
    # Jetons d'unités considérées comme du bruit système (sous-chaîne, minuscules)
    "background_tokens": list(DEFAULT_BACKGROUND_TOKENS),
    # Types d'applets KDE dont les lanceurs sont synchronisés
    "kde_task_manager_plugins": [
        "org.kde.plasma.icontasks",
        "org.kde.plasma.taskmanager",
    ],
}

# Clés ajoutées lors de la migration vers la version 2. On les force pour que
# les nouvelles règles s'appliquent même si un ancien config.json existe.
V2_TUNING_KEYS = (
    "lookback_days",
    "time_decay_half_life_days",
    "session_gap_minutes",
    "max_sessions_per_day",
    "min_sessions_to_add",
    "min_distinct_days_to_add",
    "min_last_used_days_to_add",
    "min_score_to_add",
    "min_sessions_to_keep",
    "min_distinct_days_to_keep",
    "min_last_used_days_to_keep",
    "min_score_to_keep",
    "retention_days",
    "rebuild_days",
    "sync_gnome_on_kde",
)


class ConfigError(ValueError):
    """Paramètre inconnu, mal typé ou hors bornes."""


@dataclass(frozen=True)
class Rule:
    kind: str
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple[str, ...] = ()


# Bornes volontairement larges : elles empêchent les valeurs absurdes sans
# imposer une politique d'usage. Les valeurs par défaut restent dans la doc.
CONFIG_RULES: dict[str, Rule] = {
    "max_dock_items": Rule("int", 1, 100),
    "lookback_days": Rule("int", 1, 3650),
    "time_decay_half_life_days": Rule("float", 0.1, 3650),
    "session_gap_minutes": Rule("int", 1, 1440),
    "max_sessions_per_day": Rule("int", 1, 100),
    "duration_weight": Rule("float", 0, 5),
    "duration_reference_minutes": Rule("float", 1, 1440),
    "max_session_minutes": Rule("float", 1, 1440),
    "min_sessions_to_add": Rule("int", 0, 10000),
    "min_distinct_days_to_add": Rule("int", 0, 3650),
    "min_last_used_days_to_add": Rule("float", 0, 3650),
    "min_score_to_add": Rule("float", 0, 1_000_000),
    "min_sessions_to_keep": Rule("int", 0, 10000),
    "min_distinct_days_to_keep": Rule("int", 0, 3650),
    "min_last_used_days_to_keep": Rule("float", 0, 3650),
    "min_score_to_keep": Rule("float", 0, 1_000_000),
    "retention_days": Rule("int", 1, 3650),
    "rebuild_days": Rule("int", 1, 3650),
    "sync_gnome_on_kde": Rule("bool"),
    "target_desktop": Rule("str", choices=("auto", "kde", "gnome", "both")),
    "fixed_apps": Rule("list"),
    "exclude_apps": Rule("list"),
    "extra_desktop_dirs": Rule("list"),
    "ignore_unit_patterns": Rule("list"),
    "background_tokens": Rule("list"),
    "kde_task_manager_plugins": Rule("list"),
}


def save_config(config: dict[str, Any], path: Path | None = None) -> None:
    path = path or config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(config, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)


def load_config(path: Path | None = None) -> dict[str, Any]:
    path = path or config_path()

    if not path.exists():
        save_config(DEFAULT_CONFIG, path)
        return copy.deepcopy(DEFAULT_CONFIG)

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(
            f"[attention] config.json illisible ({exc}), valeurs par défaut.",
            file=sys.stderr,
        )
        return copy.deepcopy(DEFAULT_CONFIG)

    changed = False
    version = int(data.get("config_version", 1))
    if version < 2:
        for key in V2_TUNING_KEYS:
            data[key] = copy.deepcopy(DEFAULT_CONFIG[key])
        changed = True
    if version < CONFIG_VERSION:
        data["config_version"] = CONFIG_VERSION
        changed = True

    for key, value in DEFAULT_CONFIG.items():
        if key not in data:
            data[key] = copy.deepcopy(value)
            changed = True

    if changed:
        save_config(data, path)
    return data


def parse_config_value(key: str, raw: str) -> Any:
    """Convertit une valeur texte en valeur typée, avec validation."""
    rule = CONFIG_RULES.get(key)
    if rule is None:
        if key == "config_version":
            raise ConfigError("config_version est interne et ne doit pas être modifié.")
        raise ConfigError(
            f"Paramètre inconnu : {key}. "
            f"Paramètres modifiables : {', '.join(sorted(CONFIG_RULES))}."
        )

    text = raw.strip()

    if rule.kind == "bool":
        lowered = text.lower()
        if lowered in ("1", "true", "yes", "on", "oui"):
            value: Any = True
        elif lowered in ("0", "false", "no", "off", "non"):
            value = False
        else:
            raise ConfigError(f"{key} attend true/false, reçu : {raw!r}.")
    elif rule.kind == "int":
        try:
            value = int(text)
        except ValueError as exc:
            raise ConfigError(f"{key} attend un entier, reçu : {raw!r}.") from exc
    elif rule.kind == "float":
        try:
            value = float(text)
        except ValueError as exc:
            raise ConfigError(f"{key} attend un nombre, reçu : {raw!r}.") from exc
    elif rule.kind == "str":
        value = text
        if rule.choices and value not in rule.choices:
            raise ConfigError(
                f"{key} doit valoir l'un de : {', '.join(rule.choices)}."
            )
    elif rule.kind == "list":
        if text.startswith("["):
            try:
                value = json.loads(text)
            except json.JSONDecodeError as exc:
                raise ConfigError(
                    f"{key} attend une liste JSON, reçu : {raw!r}."
                ) from exc
        else:
            value = [item.strip() for item in text.split(",") if item.strip()]
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise ConfigError(f"{key} attend une liste de chaînes.")
        value = [item for item in value if item]
        if key in ("fixed_apps", "exclude_apps"):
            invalid = [item for item in value if not item.endswith(".desktop")]
            if invalid:
                raise ConfigError(
                    f"{key} attend des noms de fichiers .desktop "
                    f"(reçu : {', '.join(invalid)})."
                )
    else:  # pragma: no cover - garde-fou si une règle est mal déclarée
        raise ConfigError(f"Type de règle inconnu pour {key} : {rule.kind}.")

    if rule.minimum is not None and value < rule.minimum:
        raise ConfigError(f"{key} doit être ≥ {rule.minimum} (reçu {value}).")
    if rule.maximum is not None and value > rule.maximum:
        raise ConfigError(f"{key} doit être ≤ {rule.maximum} (reçu {value}).")
    return value


def validate_config(config: dict[str, Any]) -> None:
    """Vérifie les cohérences entre paramètres."""
    lookback = int(config["lookback_days"])
    retention = int(config["retention_days"])
    rebuild = int(config["rebuild_days"])

    if retention < lookback:
        raise ConfigError(
            f"retention_days ({retention}) doit être ≥ lookback_days ({lookback}). "
            "Augmente d'abord retention_days."
        )
    if rebuild > retention:
        raise ConfigError(
            f"rebuild_days ({rebuild}) doit être ≤ retention_days ({retention})."
        )

    reference = float(config["duration_reference_minutes"])
    cap = float(config["max_session_minutes"])
    if cap < reference:
        raise ConfigError(
            f"max_session_minutes ({cap:g}) doit être ≥ "
            f"duration_reference_minutes ({reference:g})."
        )


def set_config_value(config: dict[str, Any], key: str, raw: str) -> tuple[Any, Any]:
    """Applique une valeur et annule tout si la configuration devient incohérente."""
    old = config.get(key)
    new = parse_config_value(key, raw)
    config[key] = new
    try:
        validate_config(config)
    except ConfigError:
        config[key] = old
        raise
    return old, new


def reset_config() -> dict[str, Any]:
    return copy.deepcopy(DEFAULT_CONFIG)


def format_config_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, tuple)):
        return json.dumps(list(value), ensure_ascii=False)
    return str(value)


def add_to_list(config: dict[str, Any], key: str, value: str) -> bool:
    item = value.strip()
    if not item:
        raise ConfigError(f"{key} : valeur vide.")
    if key in ("fixed_apps", "exclude_apps") and not item.endswith(".desktop"):
        raise ConfigError(
            f"{key} attend un nom de fichier .desktop (reçu : {item})."
        )
    current = list(config.get(key, []))
    if item in current:
        return False
    current.append(item)
    config[key] = current
    return True


def remove_from_list(config: dict[str, Any], key: str, value: str) -> bool:
    item = value.strip()
    current = list(config.get(key, []))
    if item not in current:
        return False
    current.remove(item)
    config[key] = current
    return True
