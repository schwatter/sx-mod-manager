#!/usr/bin/env bash
# SX Mod Manager – Installer für Batocera
#
#   Installieren / Aktualisieren:
#     curl -fsSL https://raw.githubusercontent.com/schwatter/sx-mod-manager/main/install.sh | bash
#   Deinstallieren:
#     curl -fsSL https://raw.githubusercontent.com/schwatter/sx-mod-manager/main/install.sh | bash -s -- --uninstall
#
# Einstellungen, Caches und die Liste installierter Mods bleiben bei einem Update erhalten.

set -euo pipefail

REPO="${SXMM_REPO:-schwatter/sx-mod-manager}"
BRANCH="${SXMM_BRANCH:-main}"
ROOT="${SXMM_ROOT:-/userdata}"          # nur zum Testen änderbar

APP_DIR="$ROOT/system/sx-mod-manager"
PORTS="$ROOT/roms/ports"
STARTER="$PORTS/SX-Mod-Manager.sh"
IMAGES="$PORTS/images"
GAMELIST="$PORTS/gamelist.xml"
OLD_APP="$ROOT/system/moddownloader"     # frühere Version (ModDownloader)
OLD_STARTER="$PORTS/ModDownloader.sh"

c_ok=$'\e[32m'; c_warn=$'\e[33m'; c_err=$'\e[31m'; c_off=$'\e[0m'
say()  { echo "${c_ok}▶${c_off} $*"; }
warn() { echo "${c_warn}!${c_off} $*"; }
die()  { echo "${c_err}✗ $*${c_off}" >&2; exit 1; }

for cmd in curl tar python3; do
    command -v "$cmd" >/dev/null 2>&1 || die "$cmd fehlt"
done

# ---------------------------------------------------------------- gamelist.xml
gamelist() {   # gamelist add|remove
    python3 - "$1" "$GAMELIST" <<'PY'
import shutil, sys, xml.etree.ElementTree as ET
from pathlib import Path
mode, gl = sys.argv[1], Path(sys.argv[2])
PATH = "./SX-Mod-Manager.sh"
fields = {
    "name": "SX Mod Manager",
    "desc": "Mods für Switch-Emulatoren (Ryujinx, Eden, Citron) suchen, installieren und "
            "entfernen – komplett mit dem Controller.",
    "image": "./images/sx-mod-manager-icon.png",
    "thumbnail": "./images/sx-mod-manager-icon.png",
    "marquee": "./images/sx-mod-manager-marquee.png",
    "developer": "SX Mod Manager",
    "genre": "Tools",
}
root = None
if gl.exists():
    try:
        root = ET.parse(gl).getroot()
    except ET.ParseError:
        shutil.copy(gl, gl.with_suffix(".xml.bak"))
        print("  gamelist.xml war beschädigt – Sicherung: gamelist.xml.bak")
if root is None:
    if mode == "remove":
        sys.exit(0)
    root = ET.Element("gameList")
for g in root.findall("game"):                      # Eintrag der alten Version entfernen
    if (g.findtext("path") or "") in ("./ModDownloader.sh", "ModDownloader.sh"):
        root.remove(g)
games = [g for g in root.findall("game") if (g.findtext("path") or "") in (PATH, PATH[2:])]
if mode == "remove":
    for g in games:
        root.remove(g)
else:
    g = games[0] if games else ET.SubElement(root, "game")
    for k in ["path", *fields]:
        el = g.find(k)
        if el is None:
            el = ET.SubElement(g, k)
        el.text = PATH if k == "path" else fields[k]
    for extra in games[1:]:
        root.remove(extra)
if hasattr(ET, "indent"):
    ET.indent(root)
ET.ElementTree(root).write(gl, encoding="utf-8", xml_declaration=True)
PY
}

reload_es() {
    if curl -fs -m 3 "http://127.0.0.1:1234/reloadgames" >/dev/null 2>&1; then
        say "Spielelisten in EmulationStation neu geladen"
    else
        warn "EmulationStation: Start → Spieleinstellungen → Spielelisten aktualisieren"
    fi
}

# ---------------------------------------------------------------- Deinstallation
if [[ "${1:-}" == "--uninstall" ]]; then
    say "Entferne SX Mod Manager …"
    rm -f "$STARTER" "$IMAGES/sx-mod-manager-icon.png" "$IMAGES/sx-mod-manager-marquee.png"
    gamelist remove
    rm -rf "$APP_DIR"
    say "Fertig. Bereits installierte Mods in den Emulator-Ordnern wurden nicht angefasst."
    reload_es
    exit 0
fi

# ---------------------------------------------------------------- Installation
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
if [[ -n "${SXMM_SRC:-}" ]]; then                 # lokaler Ordner (offline / Test)
    SRC="$SXMM_SRC"
    say "Installiere aus $SRC …"
else
    say "Lade SX Mod Manager ($REPO, Zweig $BRANCH) …"
    curl -fsSL "https://github.com/$REPO/archive/refs/heads/$BRANCH.tar.gz" | tar -xz -C "$TMP" \
        || die "Download fehlgeschlagen – Internetverbindung prüfen"
    SRC="$(find "$TMP" -mindepth 1 -maxdepth 1 -type d | head -n1)"
fi
[[ -f "$SRC/app/sx_mod_manager.py" ]] || die "Unerwarteter Inhalt im Archiv"

UPDATE=0
[[ -f "$APP_DIR/sx_mod_manager.py" ]] && UPDATE=1

mkdir -p "$APP_DIR" "$IMAGES"
cp -f "$SRC"/app/*.py "$SRC/app/icon.png" "$APP_DIR/"
date '+%Y-%m-%d %H:%M' >"$APP_DIR/INSTALLED"

# Starter (Pfade anpassen, falls ROOT nicht /userdata ist)
sed "s#/userdata/#$ROOT/#g" "$SRC/ports/SX-Mod-Manager.sh" >"$STARTER"
chmod +x "$STARTER"
cp -f "$SRC/ports/images/sx-mod-manager-icon.png" "$SRC/ports/images/sx-mod-manager-marquee.png" "$IMAGES/"
gamelist add

# Umzug von der alten Version (ModDownloader)
if [[ -d "$OLD_APP" && ! -f "$APP_DIR/.migrated" ]]; then
    for f in config.json installed.json names.json icons.json tid_cache.json version_cache.json; do
        if [[ -f "$OLD_APP/$f" && ! -f "$APP_DIR/$f" ]]; then cp "$OLD_APP/$f" "$APP_DIR/"; fi
    done
    if [[ -d "$OLD_APP/repo_cache" && ! -d "$APP_DIR/repo_cache" ]]; then
        cp -r "$OLD_APP/repo_cache" "$APP_DIR/"
    fi
    touch "$APP_DIR/.migrated"
    warn "Alte Version gefunden: Einstellungen übernommen. Den Ordner $OLD_APP kannst du löschen."
fi
if [[ -f "$OLD_STARTER" ]]; then
    rm -f "$OLD_STARTER"
    warn "Alten Port-Eintrag ModDownloader.sh entfernt."
fi

if [[ $UPDATE == 1 ]]; then
    say "SX Mod Manager aktualisiert."
else
    say "SX Mod Manager installiert."
fi
echo "   App:     $APP_DIR"
echo "   Starter: $STARTER   (in EmulationStation unter „Ports“)"
echo "   Log:     $ROOT/system/logs/sx-mod-manager.log"
reload_es
