#!/usr/bin/env bash
#
# Installateur de Dynamic Dock (installation utilisateur, sans root).
#
#   ./install.sh              installation standard
#   ./install.sh --no-sync    ne pas importer le journal tout de suite
#   ./install.sh --no-systemd ne pas activer le timer systemd
#   ./install.sh --force      écraser la configuration existante
#
# Variables reconnues :
#   PREFIX   préfixe d'installation (défaut : ~/.local)
#   PYTHON   interpréteur Python à utiliser (défaut : python3)
#
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PREFIX="${PREFIX:-$HOME/.local}"
PYTHON="${PYTHON:-python3}"

APP_DIR="$PREFIX/share/dynamic-dock"
LIB_DIR="$APP_DIR/lib"
BIN_PATH="$PREFIX/bin/dynamic-dock"
CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
CONFIG_DIR="$CONFIG_HOME/dynamic-dock"
CONFIG_PATH="$CONFIG_DIR/config.json"
UNIT_DIR="$CONFIG_HOME/systemd/user"

DO_SYNC=1
DO_SYSTEMD=1
FORCE_CONFIG=0

usage() {
    sed -n '2,14p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
}

for arg in "$@"; do
    case "$arg" in
        --no-sync) DO_SYNC=0 ;;
        --no-systemd) DO_SYSTEMD=0 ;;
        --force) FORCE_CONFIG=1 ;;
        -h|--help) usage; exit 0 ;;
        *)
            echo "Option inconnue : $arg" >&2
            usage >&2
            exit 2
            ;;
    esac
done

info() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[attention]\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31m[erreur]\033[0m %s\n' "$*" >&2; exit 1; }

# --- Vérifications ----------------------------------------------------------

command -v "$PYTHON" >/dev/null 2>&1 || die "Python introuvable ($PYTHON)."
PYTHON_BIN="$(command -v "$PYTHON")"

if ! "$PYTHON" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
    die "Python 3.10 ou plus récent est requis ($("$PYTHON" --version 2>&1))."
fi

if [ ! -d "$SCRIPT_DIR/src/dynamic_dock" ]; then
    die "Dossier src/dynamic_dock introuvable. Lance l'installateur depuis le dépôt."
fi

if [ "$(id -u)" -eq 0 ]; then
    warn "Installation en root : le dock sera installé pour root, pas pour ton utilisateur."
fi

# --- Fichiers de l'application ---------------------------------------------

info "Installation dans $APP_DIR"
mkdir -p "$LIB_DIR" "$PREFIX/bin" "$CONFIG_DIR"

rm -rf "$LIB_DIR/dynamic_dock"
cp -R "$SCRIPT_DIR/src/dynamic_dock" "$LIB_DIR/dynamic_dock"
find "$LIB_DIR/dynamic_dock" -name '__pycache__' -type d -prune -exec rm -rf {} +
cp "$SCRIPT_DIR/run.py" "$APP_DIR/run.py"
chmod 0644 "$APP_DIR/run.py"

cat > "$BIN_PATH" <<EOF
#!/usr/bin/env bash
# Lanceur généré par l'installateur de Dynamic Dock.
exec "$PYTHON_BIN" "$APP_DIR/run.py" "\$@"
EOF
chmod 0755 "$BIN_PATH"

info "Commande installée : $BIN_PATH"

# --- Configuration ---------------------------------------------------------

if [ -f "$CONFIG_PATH" ] && [ "$FORCE_CONFIG" -eq 0 ]; then
    info "Configuration existante conservée : $CONFIG_PATH"
else
    cp "$SCRIPT_DIR/config.example.json" "$CONFIG_PATH"
    info "Configuration créée : $CONFIG_PATH"
fi

# --- Service systemd utilisateur -------------------------------------------

SYSTEMD_READY=0

if [ "$DO_SYSTEMD" -eq 1 ]; then
    mkdir -p "$UNIT_DIR"

    # Évite qu'un timer déjà actif lance le service pendant le réimport.
    systemctl --user stop dynamic-dock.timer dynamic-dock.service 2>/dev/null || true

    sed "s|%h/.local/bin/dynamic-dock|$BIN_PATH|" \
        "$SCRIPT_DIR/systemd/dynamic-dock.service" > "$UNIT_DIR/dynamic-dock.service"
    cp "$SCRIPT_DIR/systemd/dynamic-dock.timer" "$UNIT_DIR/dynamic-dock.timer"

    if systemctl --user daemon-reload 2>/dev/null; then
        SYSTEMD_READY=1
    else
        warn "systemctl --user indisponible : timer non activé."
        warn "Les unités sont dans $UNIT_DIR."
    fi
else
    info "Timer systemd non installé (--no-systemd)."
fi

# --- Premier import --------------------------------------------------------

if [ "$DO_SYNC" -eq 1 ]; then
    info "Premier import du journal (peut prendre une minute)..."
    "$BIN_PATH" --rebuild || warn "Le premier import a échoué, il sera retenté par le timer."
else
    info "Import initial ignoré (--no-sync)."
fi

# Le timer n'est activé qu'après le premier import, pour éviter deux
# synchronisations concurrentes sur la même base.
if [ "$DO_SYSTEMD" -eq 1 ] && [ "$SYSTEMD_READY" -eq 1 ]; then
    systemctl --user enable --now dynamic-dock.timer
    info "Timer systemd activé (mise à jour horaire)."
fi

echo
info "Terminé."
echo "  Statut      : dynamic-dock --status"
echo "  Explication : dynamic-dock --explain"
echo "  Config      : $CONFIG_PATH"
echo "  Désinstaller: $SCRIPT_DIR/uninstall.sh"
