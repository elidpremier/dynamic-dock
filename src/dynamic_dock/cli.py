"""Interface en ligne de commande de Dynamic Dock."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from . import __version__
from .config import (
    ConfigError,
    add_to_list,
    format_config_value,
    load_config,
    remove_from_list,
    reset_config,
    save_config,
    set_config_value,
    validate_config,
)
from .db import get_state, init_db, prune_db, set_state, vacuum
from .desktop import load_desktop_index
from .detect import detect_desktop_environment
from .gnome import get_gnome_dock, set_gnome_dock
from .journal import sync_journal
from .kde import get_kde_dock, set_kde_dock
from .scoring import AppStat, build_dock, compute_stats, eligibility


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dynamic-dock",
        description=(
            "Dock dynamique GNOME/KDE basé sur les lancements réels "
            "(unités systemd, pas les lignes de log)."
        ),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--dry-run", action="store_true", help="Calcule sans appliquer.")
    parser.add_argument(
        "--status",
        action="store_true",
        help="Affiche l'état, le classement et le dock proposé.",
    )
    parser.add_argument(
        "--explain",
        action="store_true",
        help="Affiche le classement complet avec la raison de chaque choix.",
    )
    parser.add_argument("--config", action="store_true", help="Affiche la configuration active.")
    parser.add_argument(
        "--get",
        metavar="KEY",
        help="Affiche la valeur d'un paramètre (ex. lookback_days).",
    )
    parser.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="Modifie un paramètre (répétable, ex. --set lookback_days=30).",
    )
    parser.add_argument(
        "--add-fixed",
        action="append",
        default=[],
        metavar="APP",
        help="Ajoute une application à fixed_apps (répétable).",
    )
    parser.add_argument(
        "--remove-fixed",
        action="append",
        default=[],
        metavar="APP",
        help="Retire une application de fixed_apps (répétable).",
    )
    parser.add_argument(
        "--add-exclude",
        action="append",
        default=[],
        metavar="APP",
        help="Ajoute une application à exclude_apps (répétable).",
    )
    parser.add_argument(
        "--remove-exclude",
        action="append",
        default=[],
        metavar="APP",
        help="Retire une application de exclude_apps (répétable).",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Réinitialise toute la configuration aux valeurs par défaut.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Réapplique même si le dock semble identique.",
    )
    parser.add_argument(
        "--rebuild",
        action="store_true",
        help="Purge la base et réimporte le journal sur rebuild_days.",
    )
    parser.add_argument(
        "--vacuum",
        action="store_true",
        help="Compacte la base après l'opération.",
    )
    parser.add_argument(
        "--desktop",
        choices=["auto", "kde", "gnome", "both", "all"],
        default=None,
        help="Environnement cible (défaut : auto).",
    )
    return parser


def format_last_used(timestamp: float) -> str:
    if not timestamp:
        return "jamais"
    return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M")


def print_status(
    config: Mapping[str, Any],
    detected_de: str,
    target_de: str,
    current_dock: list[str],
    new_dock: list[str],
    stats: Mapping[str, AppStat],
    valid_desktops: set[str],
    previous_dynamic: list[str],
    *,
    explain: bool = False,
) -> None:
    fixed = [app for app in config.get("fixed_apps", []) if app in valid_desktops]
    fixed_set = set(fixed)
    excluded_set = set(config.get("exclude_apps", []))
    previous = set(previous_dynamic)

    print("=== Dynamic Dock Status ===")
    print(f"Session détectée : {detected_de.upper()}  (cible : {target_de})")
    print(
        f"Fenêtre : {config['lookback_days']} jours | "
        f"demi-vie : {config['time_decay_half_life_days']} j | "
        f"session : {config['session_gap_minutes']} min | "
        f"plafond/jour : {config['max_sessions_per_day']}"
    )
    print(
        f"Seuils entrée : {config['min_sessions_to_add']} sessions / "
        f"{config['min_distinct_days_to_add']} jours / "
        f"score {config['min_score_to_add']}"
    )
    print(
        f"Seuils maintien : {config['min_sessions_to_keep']} sessions / "
        f"{config['min_distinct_days_to_keep']} jours / "
        f"score {config['min_score_to_keep']}"
    )
    if float(config.get("duration_weight", 0) or 0) > 0:
        print(
            f"Durée : poids {config['duration_weight']} | "
            f"référence {config['duration_reference_minutes']:g} min | "
            f"plafond {config['max_session_minutes']:g} min/session"
        )

    invalid_fixed = [app for app in config.get("fixed_apps", []) if app not in valid_desktops]
    if invalid_fixed:
        print("\n[attention] fixed_apps introuvables (ignorées) : " + ", ".join(invalid_fixed))

    print("\n--- Dock actuel ---")
    if current_dock:
        for index, app in enumerate(current_dock, 1):
            stat = stats.get(app)
            extra = ""
            if stat:
                duration = (
                    f" dur≈{stat.avg_minutes:4.0f}min"
                    if stat.timed_sessions
                    else ""
                )
                extra = (
                    f"  sessions={stat.sessions:3d} jours={stat.days:2d} "
                    f"score={stat.score:.2f}{duration} "
                    f"dernier={format_last_used(stat.last_used)}"
                )
            print(f"  {index:2d}. {app:<44}{extra}")
    else:
        print("  [aucun élément épinglé]")

    print("\n--- Classement des applications observées ---")
    rows = sorted(stats.items(), key=lambda item: (item[1].score, item[1].last_used), reverse=True)
    limit = len(rows) if explain else min(25, len(rows))
    for app, stat in rows[:limit]:
        ok, reason = eligibility(app, stat, config, fixed_set, excluded_set, previous)
        marker = "*" if ok else " "
        duration = f" dur≈{stat.avg_minutes:4.0f}min" if stat.timed_sessions else ""
        print(
            f" {marker} {app:<44} sessions={stat.sessions:3d} jours={stat.days:2d} "
            f"score={stat.score:6.2f}{duration} "
            f"dernier={format_last_used(stat.last_used):<16} {reason}"
        )

    print("\n--- Dock proposé ---")
    for index, app in enumerate(new_dock, 1):
        stat = stats.get(app)
        score = stat.score if stat else 0.0
        tag = " [fixe]" if app in fixed_set else ""
        print(f"  {index:2d}. {app:<44} score={score:6.2f}{tag}")

    print("\nLégende : * = retenu (fixe ou seuils atteints).")
    print("Pour épingler définitivement une application : l'ajouter dans fixed_apps.")


def _read_current_dock(
    de: str, plugins: tuple[str, ...] | list[str] | None = None
) -> list[str]:
    return get_kde_dock(plugins) if de == "kde" else get_gnome_dock()


def _apply_config_actions(
    args: argparse.Namespace, config: dict[str, Any]
) -> tuple[dict[str, Any], bool, int | None]:
    """Applique --set / --add-* / --remove-* / --reset.

    Retourne ``(config, modifiée, code_erreur)``. Rien n'est écrit si une
    valeur est invalide : la configuration reste inchangée sur le disque.
    """
    changed = False

    if args.reset:
        config = reset_config()
        print("[config] Réinitialisée aux valeurs par défaut.")
        changed = True

    try:
        for assignment in args.set:
            key, separator, raw = assignment.partition("=")
            if not separator:
                raise ConfigError(
                    f"--set attend KEY=VALUE, reçu : {assignment!r}."
                )
            key = key.strip()
            old, new = set_config_value(config, key, raw)
            print(
                f"[config] {key} : {format_config_value(old)} "
                f"-> {format_config_value(new)}"
            )
            changed = True

        for app in args.add_fixed:
            if add_to_list(config, "fixed_apps", app):
                print(f"[config] fixed_apps += {app}")
                changed = True
            else:
                print(f"[config] {app} déjà dans fixed_apps.")

        for app in args.remove_fixed:
            if remove_from_list(config, "fixed_apps", app):
                print(f"[config] fixed_apps -= {app}")
                changed = True
            else:
                print(f"[config] {app} absent de fixed_apps.")

        for app in args.add_exclude:
            if add_to_list(config, "exclude_apps", app):
                print(f"[config] exclude_apps += {app}")
                changed = True
            else:
                print(f"[config] {app} déjà dans exclude_apps.")

        for app in args.remove_exclude:
            if remove_from_list(config, "exclude_apps", app):
                print(f"[config] exclude_apps -= {app}")
                changed = True
            else:
                print(f"[config] {app} absent de exclude_apps.")
    except ConfigError as exc:
        print(f"[erreur] {exc}", file=sys.stderr)
        return config, changed, 2

    if changed:
        save_config(config)
    return config, changed, None


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = load_config()

    if args.get:
        if args.get not in config:
            print(
                f"[erreur] Paramètre inconnu : {args.get}. "
                "Utilise --config pour voir les clés disponibles.",
                file=sys.stderr,
            )
            return 2
        print(format_config_value(config[args.get]))
        return 0

    config, config_changed, error = _apply_config_actions(args, config)
    if error is not None:
        return error

    if args.config:
        try:
            validate_config(config)
        except ConfigError as exc:
            print(f"[attention] {exc}", file=sys.stderr)
        print(json.dumps(config, indent=2, ensure_ascii=False))
        return 0

    if config_changed and not (
        args.status
        or args.explain
        or args.dry_run
        or args.rebuild
        or args.vacuum
    ):
        print("[config] Enregistrée. Relance --status pour voir le dock proposé.")
        return 0

    detected_de = detect_desktop_environment()
    target_de = args.desktop or config.get("target_desktop", "auto")
    kde_plugins = config.get("kde_task_manager_plugins") or None

    if target_de in ("all", "both"):
        desktops_to_update = ["kde", "gnome"]
    elif target_de == "auto":
        desktops_to_update = [detected_de] if detected_de != "unknown" else ["kde", "gnome"]
    else:
        desktops_to_update = [target_de]

    conn, migrated = init_db()
    full_rebuild = args.rebuild or migrated
    if migrated:
        print("[migration] Ancienne base (lignes de log) mise de côté ; réimport du journal.")

    if full_rebuild:
        with conn:
            conn.execute("DELETE FROM app_launches")
            conn.execute(
                "DELETE FROM sync_state WHERE key IN "
                "('last_journal_ts', 'dynamic_apps', 'last_applied_dock')"
            )

    index = load_desktop_index(extra_dirs=config.get("extra_desktop_dirs") or None)
    sync_journal(conn, config, index, full_rebuild=full_rebuild)
    prune_db(conn, int(config["retention_days"]))

    stats = compute_stats(conn, config)

    previous_dynamic: list[str] = []
    if not full_rebuild:
        try:
            previous_dynamic = json.loads(get_state(conn, "dynamic_apps", "[]") or "[]")
        except (TypeError, ValueError, json.JSONDecodeError):
            previous_dynamic = []

    new_dock, dynamic = build_dock(stats, config, index.valid, previous_dynamic)

    if args.status or args.explain:
        current_dock: list[str] = []
        if detected_de in ("kde", "unknown") or "kde" in desktops_to_update:
            current_dock = get_kde_dock(kde_plugins)
        elif detected_de in ("gnome", "unknown") or "gnome" in desktops_to_update:
            current_dock = get_gnome_dock()

        print_status(
            config,
            detected_de,
            target_de,
            current_dock,
            new_dock,
            stats,
            set(index.valid),
            previous_dynamic,
            explain=args.explain,
        )
        if args.vacuum or full_rebuild:
            vacuum(conn)
        return 0

    now = time.time()
    updated_any = False
    state_consistent = False

    for de in desktops_to_update:
        current_dock = _read_current_dock(de, kde_plugins)
        if current_dock == new_dock and not args.force:
            print(f"[info] Dock {de.upper()} déjà à jour.")
            state_consistent = True
            continue

        print(f"[info] Mise à jour du dock {de.upper()} :")
        print(f"  Avant : {current_dock}")
        print(f"  Après : {new_dock}")

        if args.dry_run:
            print("  [dry-run] non appliqué.")
            continue

        success = (
            set_kde_dock(new_dock, kde_plugins)
            if de == "kde"
            else set_gnome_dock(new_dock)
        )
        if success:
            print(f"[ok] Dock {de.upper()} mis à jour.")
            updated_any = True
            state_consistent = True
        else:
            print(f"[échec] Dock {de.upper()} non mis à jour.", file=sys.stderr)

    if (
        target_de == "auto"
        and detected_de == "kde"
        and config.get("sync_gnome_on_kde")
        and not args.dry_run
    ):
        try:
            set_gnome_dock(new_dock)
        except (OSError, subprocess.SubprocessError):
            pass

    if not args.dry_run and state_consistent:
        set_state(conn, "dynamic_apps", json.dumps(dynamic, ensure_ascii=False))
        set_state(conn, "last_applied_dock", json.dumps(new_dock, ensure_ascii=False))
        set_state(conn, "last_run", now)

    if (full_rebuild or args.vacuum) and not args.dry_run:
        vacuum(conn)

    if not updated_any and not args.dry_run:
        print("[info] Aucun changement appliqué.")

    return 0
