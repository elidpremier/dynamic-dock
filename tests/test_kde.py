from dynamic_dock.kde import (
    TASK_MANAGER_PLUGINS,
    _normalize_plugins,
    _plugin_condition,
    format_kde_launchers_list,
    parse_kde_launchers,
)


def test_plugins_par_defaut():
    assert _normalize_plugins(None) == TASK_MANAGER_PLUGINS
    assert _normalize_plugins([]) == TASK_MANAGER_PLUGINS


def test_plugins_personnalises():
    plugins = ("org.kde.plasma.icontasks", "mon.applet")
    condition = _plugin_condition(plugins)
    assert 'w.type === "org.kde.plasma.icontasks"' in condition
    assert 'w.type === "mon.applet"' in condition
    assert " || " in condition


def test_parse_launchers():
    assert parse_kde_launchers("applications:firefox_firefox.desktop") == [
        "firefox_firefox.desktop"
    ]
    assert parse_kde_launchers("applications:a.desktop,applications:b.desktop") == [
        "a.desktop",
        "b.desktop",
    ]
    assert parse_kde_launchers("file:///usr/share/applications/kate.desktop") == [
        "kate.desktop"
    ]
    assert parse_kde_launchers(None) == []


def test_format_launchers():
    assert format_kde_launchers_list(["a.desktop"]) == ["applications:a.desktop"]
    assert format_kde_launchers_list(["applications:b.desktop"]) == [
        "applications:b.desktop"
    ]
