#!/usr/bin/env bash
#
# Désinstallateur de Dynamic Dock.
#
#   ./uninstall.sh           retire l'application et le timer, garde les données
#   ./uninstall.sh --purge   supprime aussi la configuration et la base
#
set -euo pipefail

PREFIX="${PREFIX:-$HOME/.local}"
APP_DIR="$PREFIX/share/dynamic-dock"
BIN_PATH="$PREFIX/bin/dynamic-dock"
CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
CONFIG_DIR="$CONFIG_HOME/dynamic-dock"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
DATA_DIR="$DATA_HOME/dynamic-dock"
UNIT_DIR="$CONFIG_HOME/systemd/user"

PURGE=0
for arg in "$@"; do
    case "$arg" in
        --purge) PURGE=1 ;;
        -h|--help)
            sed -n '2,8p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
            exit 0
            ;;
        *)
            echo "Option inconnue : $arg" >&2
            exit 2
            ;;
    esac
done

info() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }

if command -v systemctl >/dev/null 2>&1; then
    systemctl --user disable --now dynamic-dock.timer 2>/dev/null || true
fi

rm -f "$UNIT_DIR/dynamic-dock.timer" "$UNIT_DIR/dynamic-dock.service"
if command -v systemctl >/dev/null 2>&1; then
    systemctl --user daemon-reload 2>/dev/null || true
fi
info "Timer et service systemd retirés."

rm -f "$BIN_PATH"
rm -rf "$APP_DIR"
info "Application retirée de $PREFIX."

if [ "$PURGE" -eq 1 ]; then
    rm -rf "$CONFIG_DIR" "$DATA_DIR"
    info "Configuration et base de données supprimées."
else
    info "Données conservées dans $CONFIG_DIR (utilise --purge pour les supprimer)."
fi

echo
info "Désinstallation terminée. Le dock actuel n'est pas modifié."
