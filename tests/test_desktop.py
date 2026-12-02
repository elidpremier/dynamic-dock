from pathlib import Path

from dynamic_dock.desktop import (
    is_app_unit,
    is_background,
    load_desktop_index,
    resolve_unit,
)

UUID = "f361090c-12ad-4a40-846f-212f3bae03eb"


def write_desktop(directory: Path, name: str, exec_line: str, hidden: bool = False) -> None:
    lines = ["[Desktop Entry]", "Type=Application", f"Name={name}", f"Exec={exec_line}"]
    if hidden:
        lines.append("NoDisplay=true")
    (directory / name).write_text("\n".join(lines) + "\n", encoding="utf-8")


def make_index(tmp_path: Path):
    write_desktop(tmp_path, "positron.desktop", "/usr/share/positron/positron %F")
    write_desktop(
        tmp_path,
        "positron-url-handler.desktop",
        "/usr/share/positron/positron --open-url %U",
        hidden=True,
    )
    write_desktop(tmp_path, "firefox_firefox.desktop", "firefox %u")
    write_desktop(tmp_path, "com.foo.Bar.desktop", "/usr/bin/foo")
    write_desktop(tmp_path, "libreoffice26.8-writer.desktop", "libreoffice --writer")
    write_desktop(tmp_path, "pc-autopost.desktop", "pc-autopost")
    return load_desktop_index([tmp_path])


def test_handler_nodisplay_ne_vole_pas_l_application_principale(tmp_path):
    index = make_index(tmp_path)
    assert resolve_unit("app-gnome-positron-88372.scope", index) == "positron.desktop"
    assert resolve_unit("app-positron-88372.scope", index) == "positron.desktop"


def test_snap_firefox(tmp_path):
    index = make_index(tmp_path)
    assert (
        resolve_unit(f"snap.firefox.firefox-{UUID}.scope", index)
        == "firefox_firefox.desktop"
    )


def test_flatpak(tmp_path):
    index = make_index(tmp_path)
    assert (
        resolve_unit("app-flatpak-com.foo.Bar-3897995483.scope", index)
        == "com.foo.Bar.desktop"
    )


def test_service_instance_libreoffice(tmp_path):
    index = make_index(tmp_path)
    assert (
        resolve_unit(
            "libreoffice26.8-writer@65fea69e3bc9483998f452a40e39e594.service",
            index,
        )
        == "libreoffice26.8-writer.desktop"
    )


def test_nom_echappe(tmp_path):
    index = make_index(tmp_path)
    assert (
        resolve_unit(r"app-gnome-pc\x2dautopost-130324.scope", index)
        == "pc-autopost.desktop"
    )


def test_unites_reconnues():
    assert is_app_unit("app-gnome-foo-123.scope")
    assert is_app_unit(f"snap.firefox.firefox-{UUID}.scope")
    assert is_app_unit("libreoffice26.8-writer@abc12345.service")
    assert not is_app_unit("snapd-desktop-integration.service")
    assert not is_app_unit("dbus.service")


def test_background(tmp_path):
    index = make_index(tmp_path)
    config = {"exclude_apps": ["firefox_firefox.desktop"]}
    assert is_background("app-firefox-123.scope", "firefox_firefox.desktop", config)
    assert is_background("xdg-desktop-portal-gtk.service", "portal.desktop", config)
    assert not is_background("app-positron-123.scope", "positron.desktop", config)
    assert index.valid


def test_dossiers_desktop_supplementaires(tmp_path):
    base = tmp_path / "base"
    extra = tmp_path / "extra"
    base.mkdir()
    extra.mkdir()
    write_desktop(base, "firefox_firefox.desktop", "firefox %u")
    write_desktop(extra, "mon-outil.desktop", "/opt/mon-outil/bin/outil")

    index = load_desktop_index([base], extra_dirs=[extra])

    assert "mon-outil.desktop" in index.valid
    assert resolve_unit("app-mon-outil-42.scope", index) == "mon-outil.desktop"


def test_jetons_de_fond_configurables():
    base = {
        "exclude_apps": [],
        "ignore_unit_patterns": [],
        "background_tokens": [],
    }
    assert not is_background("app-veille-1.scope", "veille.desktop", base)

    with_token = {**base, "background_tokens": ["veille"]}
    assert is_background("app-veille-1.scope", "veille.desktop", with_token)

    with_pattern = {**base, "ignore_unit_patterns": [r"^app-veille-"]}
    assert is_background("app-veille-1.scope", "veille.desktop", with_pattern)

    # Une regex invalide est ignorée sans planter
    assert not is_background(
        "app-veille-1.scope", "veille.desktop", {**base, "ignore_unit_patterns": ["("]}
    )
