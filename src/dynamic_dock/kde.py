"""Lecture et écriture du dock KDE Plasma (Icons-only Task Manager)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.parse

from .paths import kde_appletsrc_path

TASK_MANAGER_PLUGINS = ("org.kde.plasma.icontasks", "org.kde.plasma.taskmanager")

JS_READ_TEMPLATE = """
var pList = panels();
var found = [];
for (var i = 0; i < pList.length; i++) {
    var p = pList[i];
    for (var j = 0; j < p.widgetIds.length; j++) {
        var w = p.widgetById(p.widgetIds[j]);
        if (__PLUGIN_CONDITION__) {
            w.currentConfigGroup = ['General'];
            var l = w.readConfig('launchers');
            if (l) {
                if (Array.isArray(l)) { found.push(l.join(',')); }
                else { found.push(l); }
            }
        }
    }
}
var dList = desktops();
for (var i = 0; i < dList.length; i++) {
    var d = dList[i];
    for (var j = 0; j < d.widgetIds.length; j++) {
        var w = d.widgetById(d.widgetIds[j]);
        if (__PLUGIN_CONDITION__) {
            w.currentConfigGroup = ['General'];
            var l = w.readConfig('launchers');
            if (l) {
                if (Array.isArray(l)) { found.push(l.join(',')); }
                else { found.push(l); }
            }
        }
    }
}
print(found.join(';'));
"""

JS_WRITE_TEMPLATE = """
var targetLaunchers = __LAUNCHERS__;
var count = 0;
var pList = panels();
for (var i = 0; i < pList.length; i++) {
    var p = pList[i];
    for (var j = 0; j < p.widgetIds.length; j++) {
        var w = p.widgetById(p.widgetIds[j]);
        if (__PLUGIN_CONDITION__) {
            w.currentConfigGroup = ['General'];
            w.writeConfig('launchers', targetLaunchers);
            count++;
        }
    }
}
var dList = desktops();
for (var i = 0; i < dList.length; i++) {
    var d = dList[i];
    for (var j = 0; j < d.widgetIds.length; j++) {
        var w = d.widgetById(d.widgetIds[j]);
        if (__PLUGIN_CONDITION__) {
            w.currentConfigGroup = ['General'];
            w.writeConfig('launchers', targetLaunchers);
            count++;
        }
    }
}
print('UPDATED:' + count);
"""


def _normalize_plugins(plugins: tuple[str, ...] | list[str] | None) -> tuple[str, ...]:
    values = tuple(plugin for plugin in (plugins or TASK_MANAGER_PLUGINS) if plugin)
    return values or TASK_MANAGER_PLUGINS


def _plugin_condition(plugins: tuple[str, ...]) -> str:
    return " || ".join(f"w.type === {json.dumps(plugin)}" for plugin in plugins)


def _run_plasma_script(js_code: str) -> str | None:
    for command in ("qdbus6", "qdbus"):
        try:
            result = subprocess.run(
                [
                    command,
                    "org.kde.plasmashell",
                    "/PlasmaShell",
                    "org.kde.PlasmaShell.evaluateScript",
                    js_code,
                ],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode == 0:
                return result.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass

    try:
        result = subprocess.run(
            [
                "gdbus",
                "call",
                "--session",
                "--dest",
                "org.kde.plasmashell",
                "--object-path",
                "/PlasmaShell",
                "--method",
                "org.kde.PlasmaShell.evaluateScript",
                js_code,
            ],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0:
            output = result.stdout.strip()
            match = re.match(r"^\('(.*)',?\)$", output, re.DOTALL)
            if match:
                return match.group(1).encode().decode("unicode-escape")
            return output
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def parse_kde_launchers(raw: str | list[str] | None) -> list[str]:
    if not raw:
        return []

    items = raw if isinstance(raw, list) else raw.split(",")
    result: list[str] = []
    for item in items:
        item = item.strip()
        if not item:
            continue
        if item.startswith("applications:"):
            result.append(item[len("applications:") :])
        elif item.startswith("file://"):
            result.append(os.path.basename(urllib.parse.unquote(item[7:])))
        elif item.startswith("preferred:"):
            result.append(item)
        else:
            result.append(item)
    return result


def format_kde_launchers_list(apps: list[str]) -> list[str]:
    formatted: list[str] = []
    for app in apps:
        if app.startswith(("applications:", "file://", "preferred://")):
            formatted.append(app)
        else:
            formatted.append(f"applications:{app}")
    return formatted


def find_kde_taskmanager_applets(
    plugins: tuple[str, ...] | list[str] | None = None,
) -> list[tuple[str, str, str]]:
    wanted = _normalize_plugins(plugins)
    path = kde_appletsrc_path()
    if not path.exists():
        return []

    applets: list[tuple[str, str, str]] = []
    current_section = None
    current_plugin = None

    try:
        with path.open("r", encoding="utf-8", errors="ignore") as handle:
            for line in handle:
                line = line.strip()
                if line.startswith("[") and line.endswith("]"):
                    if current_section and current_plugin in wanted:
                        match = re.match(
                            r"\[Containments\]\[(\d+)\]\[Applets\]\[(\d+)\]$",
                            current_section,
                        )
                        if match:
                            applets.append(
                                (match.group(1), match.group(2), current_plugin)
                            )
                    current_section = line
                    current_plugin = None
                elif "=" in line:
                    key, value = line.split("=", 1)
                    if key.strip() == "plugin":
                        current_plugin = value.strip()

            if current_section and current_plugin in wanted:
                match = re.match(
                    r"\[Containments\]\[(\d+)\]\[Applets\]\[(\d+)\]$",
                    current_section,
                )
                if match:
                    applets.append((match.group(1), match.group(2), current_plugin))
    except OSError:
        pass

    return applets


def get_kde_dock(plugins: tuple[str, ...] | list[str] | None = None) -> list[str]:
    wanted = _normalize_plugins(plugins)
    js_read = JS_READ_TEMPLATE.replace("__PLUGIN_CONDITION__", _plugin_condition(wanted))

    output = _run_plasma_script(js_read)
    if output is not None:
        for part in output.split(";"):
            parsed = parse_kde_launchers(part)
            if parsed:
                return parsed

    for containment_id, applet_id, _ in find_kde_taskmanager_applets(wanted):
        for command in ("kreadconfig6", "kreadconfig5"):
            try:
                result = subprocess.run(
                    [
                        command,
                        "--file",
                        "plasma-org.kde.plasma.desktop-appletsrc",
                        "--group",
                        "Containments",
                        "--group",
                        containment_id,
                        "--group",
                        "Applets",
                        "--group",
                        applet_id,
                        "--group",
                        "Configuration",
                        "--group",
                        "General",
                        "--key",
                        "launchers",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=2,
                )
                if result.returncode == 0 and result.stdout.strip():
                    return parse_kde_launchers(result.stdout.strip())
            except (OSError, subprocess.SubprocessError):
                pass

    return []


def set_kde_dock(
    apps: list[str],
    plugins: tuple[str, ...] | list[str] | None = None,
) -> bool:
    wanted = _normalize_plugins(plugins)
    launchers = format_kde_launchers_list(apps)
    launchers_str = ",".join(launchers)
    success = False

    js_write = JS_WRITE_TEMPLATE.replace(
        "__LAUNCHERS__", json.dumps(launchers)
    ).replace("__PLUGIN_CONDITION__", _plugin_condition(wanted))

    output = _run_plasma_script(js_write)
    if output and "UPDATED:" in output:
        try:
            if int(output.split("UPDATED:")[1].strip().split()[0]) > 0:
                success = True
        except (IndexError, ValueError):
            pass

    for containment_id, applet_id, _ in find_kde_taskmanager_applets(wanted):
        for command in ("kwriteconfig6", "kwriteconfig5"):
            try:
                result = subprocess.run(
                    [
                        command,
                        "--file",
                        "plasma-org.kde.plasma.desktop-appletsrc",
                        "--group",
                        "Containments",
                        "--group",
                        containment_id,
                        "--group",
                        "Applets",
                        "--group",
                        applet_id,
                        "--group",
                        "Configuration",
                        "--group",
                        "General",
                        "--key",
                        "launchers",
                        launchers_str,
                    ],
                    capture_output=True,
                    text=True,
                    timeout=2,
                )
                if result.returncode == 0:
                    success = True
                    break
            except (OSError, subprocess.SubprocessError):
                pass

    return success
