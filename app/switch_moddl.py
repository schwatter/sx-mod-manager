#!/usr/bin/env python3
"""
switch_moddl.py – Mod-Downloader für Switch-Emulatoren unter Batocera.

Quelle:   GameBanana (öffentliche apiv11)
Ziele:    Ryujinx  -> <ryujinx>/mods/contents/<TitleID>/<ModName>/
          yuzu-Forks (Citron, Eden, Sudachi, Suyu) -> <emu>/load/<TitleID>/<ModName>/
Nur Python-Standardbibliothek. 7z/rar werden über py7zr bzw. 7z/unrar-Binaries entpackt,
falls vorhanden.

Beispiele:
  python3 switch_moddl.py                       # interaktiver Modus
  python3 switch_moddl.py games "mario kart"    # Spiel auf GameBanana suchen
  python3 switch_moddl.py mods 6498 -q 60fps    # Mods eines Spiels (Game-ID) suchen
  python3 switch_moddl.py install 123456 --tid 0100A3D008C5C000
  python3 switch_moddl.py install-file mod.zip --tid 0100A3D008C5C000
  python3 switch_moddl.py list
  python3 switch_moddl.py remove 0100A3D008C5C000 "60FPS"
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

API = "https://gamebanana.com/apiv11"
UA = "sx-mod-manager/1.0 (+Batocera)"
TID_RE = re.compile(r"\b(01[0-9A-Fa-f]{14})\b")
MOD_DIRS = {"romfs", "exefs", "cheats", "exefs_patches"}

# Kandidaten-Pfade unter Batocera (erster existierender gewinnt, --target überschreibt)
CONFIGS = Path("/userdata/system/configs")
SAVES = Path("/userdata/saves/switch")
# Nur auf Batocera bestätigte Ordner (Eden, Citron, Yuzu, Sudachi teilen sich einen).
# Andere Pfade stellt man in der GUI unter „Einstellungen“ ein.
EMULATORS = {
    "ryujinx": [SAVES / "ryujinx/mods/contents"],
    "eden":    [SAVES / "eden_citron/mods"],
    "citron":  [SAVES / "eden_citron/mods"],
    "sudachi": [SAVES / "eden_citron/mods"],
    "yuzu":    [SAVES / "eden_citron/mods"],
}
ROM_DIR = Path("/userdata/roms/switch")


# --------------------------------------------------------------------------- HTTP
def http_json(url, params=None):
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def download(url, dest, progress=None):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while chunk := r.read(1 << 16):
            f.write(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
            elif total:
                print(f"\r  {done * 100 // total:3d}%  {done / 1e6:.1f}/{total / 1e6:.1f} MB",
                      end="", flush=True)
    print()


# --------------------------------------------------------------------------- GameBanana
def gb_search_games(query):
    data = http_json(f"{API}/Util/Search/Results",
                     {"_sModelName": "Game", "_sSearchString": query, "_nPage": 1})
    return [(g["_idRow"], g["_sName"]) for g in data.get("_aRecords", [])]


def gb_list_mods(game_id, query=None, page=1, per_page=20):
    if query:
        data = http_json(f"{API}/Util/Search/Results",
                         {"_sModelName": "Mod", "_sSearchString": query,
                          "_idGameRow": game_id, "_nPage": page})
    else:
        data = http_json(f"{API}/Mod/Index",
                         {"_nPage": page, "_nPerpage": per_page,
                          "_aFilters[Generic_Game]": game_id, "_sSort": "Generic_MostDownloaded"})
    out = []
    for m in data.get("_aRecords", []):
        out.append({"id": m["_idRow"], "name": m.get("_sName", "?"),
                    "author": (m.get("_aSubmitter") or {}).get("_sName", "?"),
                    "likes": m.get("_nLikeCount", 0)})
    return out


def gb_mod_info(mod_id):
    data = http_json(f"{API}/Mod/{mod_id}/ProfilePage")
    files = [{"id": f["_idRow"], "name": f["_sFile"], "size": f.get("_nFilesize", 0),
              "url": f["_sDownloadUrl"], "desc": f.get("_sDescription", "")}
             for f in data.get("_aFiles", [])]
    game = data.get("_aGame") or {}
    return {"name": data.get("_sName", f"mod_{mod_id}"), "game": game.get("_sName", "?"),
            "files": files}


# --------------------------------------------------------------------------- Entpacken
def extract(archive, dest):
    archive, dest = Path(archive), Path(dest)
    ext = archive.suffix.lower()
    if ext == ".zip" or zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as z:
            for m in z.infolist():                       # Schutz gegen ../-Pfade
                target = (dest / m.filename).resolve()
                if not str(target).startswith(str(dest.resolve())):
                    raise RuntimeError(f"Unsicherer Pfad im Archiv: {m.filename}")
            z.extractall(dest)
        return
    if ext == ".7z":
        try:
            import py7zr
            with py7zr.SevenZipFile(archive) as z:
                z.extractall(dest)
            return
        except ImportError:
            pass
    tools = [("7z", ["x", "-y", f"-o{dest}"]), ("7za", ["x", "-y", f"-o{dest}"]),
             ("7zr", ["x", "-y", f"-o{dest}"]), ("unrar", ["x", "-o+"])]
    if ext == ".rar":                      # unrar zuerst, 7z kann RAR nicht immer
        tools.insert(0, tools.pop())
    for tool, args in tools:
        if shutil.which(tool):
            cmd = [tool, *args, str(archive)] + ([str(dest) + "/"] if tool == "unrar" else [])
            if subprocess.run(cmd, stdout=subprocess.DEVNULL).returncode == 0:
                return
    raise RuntimeError(f"Kann {archive.name} nicht entpacken – 7z/unrar fehlt "
                       f"(oder: pip install py7zr).")


# --------------------------------------------------------------------------- Mod-Erkennung
def find_mod_roots(base):
    """Ordner, die direkt romfs/exefs/cheats enthalten."""
    roots = []
    for d, subdirs, _ in os.walk(base):
        if any(s.lower() in MOD_DIRS for s in subdirs):
            roots.append(Path(d))
            subdirs[:] = []          # nicht tiefer suchen
    if not roots:                    # Fallback: lose .pchtxt/.ips -> exefs
        patches = [p for p in Path(base).rglob("*") if p.suffix.lower() in (".pchtxt", ".ips")]
        if patches:
            ex = Path(base) / "_auto" / "exefs"
            ex.mkdir(parents=True, exist_ok=True)
            for p in patches:
                shutil.move(str(p), ex / p.name)
            roots.append(ex.parent)
    return roots


def tid_from_path(p):
    m = TID_RE.search(str(p))
    return m.group(1).upper() if m else None


def clean_name(s):
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", s).strip(" .")
    return s[:80] or "mod"


def install_tree(extracted, mod_name, tid, target_base, force=False):
    roots = find_mod_roots(extracted)
    if not roots:
        raise RuntimeError("Keine romfs/exefs/cheats-Ordner im Archiv gefunden.")
    installed, skipped = [], []
    for root in roots:
        rtid = tid or tid_from_path(root.relative_to(extracted))
        if not rtid:
            raise RuntimeError("Title-ID unbekannt – bitte mit --tid angeben.")
        # Name: Ordnername, außer er ist Entpack-Root, eine Title-ID oder generisch
        nm = root.name
        if root == Path(extracted) or TID_RE.fullmatch(nm) or nm.lower() in ("_auto", "contents"):
            nm = mod_name
        elif len(roots) == 1 and nm.lower() != mod_name.lower():
            nm = f"{mod_name} - {nm}"
        dest = Path(target_base) / rtid.upper() / clean_name(nm)
        if dest.exists():
            if not force:
                print(f"  ! existiert schon, übersprungen: {dest}  (--force zum Überschreiben)")
                skipped.append(dest)
                continue
            shutil.rmtree(dest)
        dest.mkdir(parents=True)
        for child in root.iterdir():
            if child.is_dir() and child.name.lower() in MOD_DIRS:
                shutil.copytree(child, dest / child.name.lower())
        installed.append(dest)
        print(f"  ✓ installiert: {dest}")
    return installed, skipped


# --------------------------------------------------------------------------- Ziele
def resolve_targets(emus, override=None):
    if override:
        return [Path(override)]
    out = []
    for emu in emus:
        cands = EMULATORS[emu]
        hit = next((c for c in cands if c.exists() or c.parent.exists()), None)
        if hit and all(hit.resolve() != o.resolve() for o in out):  # gemeinsame Ordner nur einmal
            out.append(hit)
        elif not hit:
            print(f"  ! Kein Pfad für {emu} gefunden – übersprungen.")
    if not out:
        raise SystemExit("Kein Zielordner gefunden. Mit --target <pfad> angeben.")
    return out


def detect_emus():
    found = [e for e, c in EMULATORS.items() if any(p.exists() or p.parent.exists() for p in c)]
    return found or ["ryujinx"]


APP_DIR = Path(__file__).resolve().parent
TID_CACHE = APP_DIR / "tid_cache.json"
NAMES_FILE = APP_DIR / "names.json"


def scan_rom_tids(progress=None):
    """{TitleID: Spielname}. ID aus Dateiname, Ticket oder NCA-Header (prod.keys),
    Name aus titledb (names.json), sonst Dateiname."""
    import nsw_tid
    found = nsw_tid.scan(ROM_DIR, TID_CACHE, progress)
    names = nsw_tid.load_names(NAMES_FILE)
    return {t: names.get(t, stem) for t, stem in found.items()}


VERSION_CACHE = APP_DIR / "version_cache.json"


def scan_versions(progress=None):
    """{basis_tid: (version, aus_update)} aus Spiele-Ordner + in Ryujinx eingetragenen Updates."""
    import nsw_tid
    paths = [p for p in ROM_DIR.rglob("*") if p.suffix.lower() in nsw_tid.EXTS] \
        if ROM_DIR.exists() else []
    for uj in (SAVES / "ryujinx/games").glob("*/updates.json"):
        try:
            d = json.loads(uj.read_text())
            paths += [Path(x) for x in d.get("paths", []) if Path(x).exists()]
        except (OSError, ValueError):
            pass
    return nsw_tid.scan_versions(paths, VERSION_CACHE, progress)


def update_names(progress=None):
    import nsw_tid
    return nsw_tid.update_names(NAMES_FILE, progress)


# --------------------------------------------------------------------------- Aktionen
def fmt_size(n):
    return f"{n / 1e6:.1f} MB" if n else "?"


def do_install(mod_id, tid, emus, target, file_index=None, force=False):
    info = gb_mod_info(mod_id)
    print(f"Mod: {info['name']}  (Spiel: {info['game']})")
    if not info["files"]:
        raise SystemExit("Keine Dateien bei diesem Mod.")
    files = info["files"]
    if file_index is None:
        if len(files) == 1:
            file_index = 0
        else:
            for i, f in enumerate(files):
                print(f"  [{i}] {f['name']}  {fmt_size(f['size'])}  {f['desc'][:60]}")
            file_index = int(input("Datei wählen: "))
    f = files[file_index]
    with tempfile.TemporaryDirectory(prefix="moddl_") as tmp:
        arc = Path(tmp) / clean_name(f["name"])
        print(f"Lade {f['name']} ...")
        download(f["url"], arc)
        install_local(arc, info["name"], tid, emus, target, force)


def install_local(archive, mod_name, tid, emus, target, force=False, targets=None):
    installed, skipped = [], []
    for base in targets or resolve_targets(emus, target):
        with tempfile.TemporaryDirectory(prefix="moddl_x_") as xdir:
            extract(archive, xdir)
            print(f"→ {base}")
            i, s = install_tree(Path(xdir), mod_name, tid, base, force)
            installed += i
            skipped += s
    return installed, skipped


def do_list(emus, target):
    for base in resolve_targets(emus, target):
        print(f"\n[{base}]")
        if not base.exists():
            print("  (leer)")
            continue
        for tdir in sorted(p for p in base.iterdir() if p.is_dir()):
            mods = sorted(p.name for p in tdir.iterdir() if p.is_dir())
            if mods:
                print(f"  {tdir.name}")
                for m in mods:
                    print(f"    - {m}")


def do_remove(tid, name, emus, target):
    for base in resolve_targets(emus, target):
        p = base / tid.upper() / name
        if p.exists():
            shutil.rmtree(p)
            print(f"  ✓ gelöscht: {p}")
        else:
            print(f"  – nicht vorhanden: {p}")


# --------------------------------------------------------------------------- Interaktiv
def ask(prompt, default=None):
    v = input(f"{prompt}{f' [{default}]' if default else ''}: ").strip()
    return v or default


def interactive(emus, target):
    print("=== SX Mod Manager (Batocera) ===")
    print(f"Ziele: {', '.join(str(p) for p in resolve_targets(emus, target))}\n")
    roms = scan_rom_tids()
    while True:
        q = ask("Spiel suchen (leer = Ende)")
        if not q:
            return
        games = gb_search_games(q)
        if not games:
            print("Nichts gefunden.")
            continue
        for i, (gid, gname) in enumerate(games[:15]):
            print(f"  [{i}] {gname}  (id {gid})")
        gid, gname = games[int(ask("Spiel wählen", "0"))]

        page, mq = 1, None
        while True:
            mods = gb_list_mods(gid, mq, page)
            for i, m in enumerate(mods):
                print(f"  [{i}] {m['name']}  – {m['author']}  ♥{m['likes']}")
            c = ask("Nummer, n=nächste Seite, s=suchen, b=zurück", "0")
            if c == "n":
                page += 1
                continue
            if c == "s":
                mq, page = ask("Suchbegriff"), 1
                continue
            if c == "b":
                break
            mod = mods[int(c)]

            tid = None
            if roms:
                print("Title-IDs aus deinen ROMs:")
                lst = sorted(roms.items(), key=lambda x: x[1])
                for i, (t, n) in enumerate(lst):
                    print(f"  [{i}] {t}  {n}")
                v = ask("Nummer oder Title-ID (leer = aus Archiv erkennen)")
                if v and v.isdigit() and int(v) < len(lst):
                    tid = lst[int(v)][0]
                elif v:
                    tid = v
            else:
                tid = ask("Title-ID (leer = aus Archiv erkennen)")
            try:
                do_install(mod["id"], tid, emus, target)
            except Exception as e:
                print(f"Fehler: {e}")


# --------------------------------------------------------------------------- CLI
def main():
    ap = argparse.ArgumentParser(description="SX Mod Manager für Batocera (GameBanana)")
    ap.add_argument("--emu", action="append", choices=list(EMULATORS),
                    help="Ziel-Emulator (mehrfach möglich). Standard: automatisch erkennen")
    ap.add_argument("--target", help="Mod-Basisordner direkt angeben (…/contents bzw. …/load)")
    sub = ap.add_subparsers(dest="cmd")

    s = sub.add_parser("games", help="Spiel auf GameBanana suchen")
    s.add_argument("query")

    s = sub.add_parser("mods", help="Mods eines Spiels anzeigen")
    s.add_argument("game_id", type=int)
    s.add_argument("-q", "--query")
    s.add_argument("-p", "--page", type=int, default=1)

    s = sub.add_parser("info", help="Dateien eines Mods anzeigen")
    s.add_argument("mod_id", type=int)

    s = sub.add_parser("install", help="Mod von GameBanana installieren")
    s.add_argument("mod_id", type=int)
    s.add_argument("--tid", help="Title-ID (16 Hex-Zeichen)")
    s.add_argument("--file", type=int, help="Datei-Index (siehe info)")
    s.add_argument("--force", action="store_true")

    s = sub.add_parser("install-file", help="Lokales Archiv installieren")
    s.add_argument("archive")
    s.add_argument("--tid")
    s.add_argument("--name")
    s.add_argument("--force", action="store_true")

    sub.add_parser("list", help="Installierte Mods anzeigen")
    sub.add_parser("roms", help="Title-IDs aus ROM-Dateinamen anzeigen")

    s = sub.add_parser("remove", help="Mod löschen")
    s.add_argument("tid")
    s.add_argument("name")

    a = ap.parse_args()
    emus = a.emu or detect_emus()
    tid = getattr(a, "tid", None)
    if tid and not TID_RE.fullmatch(tid):
        raise SystemExit("Ungültige Title-ID (erwartet z. B. 0100A3D008C5C000).")

    try:
        if a.cmd is None:
            interactive(emus, a.target)
        elif a.cmd == "games":
            for gid, name in gb_search_games(a.query):
                print(f"{gid:>8}  {name}")
        elif a.cmd == "mods":
            for m in gb_list_mods(a.game_id, a.query, a.page):
                print(f"{m['id']:>8}  {m['name']}  – {m['author']}  ♥{m['likes']}")
        elif a.cmd == "info":
            info = gb_mod_info(a.mod_id)
            print(f"{info['name']}  (Spiel: {info['game']})")
            for i, f in enumerate(info["files"]):
                print(f"  [{i}] {f['name']}  {fmt_size(f['size'])}  {f['desc'][:60]}")
        elif a.cmd == "install":
            do_install(a.mod_id, tid, emus, a.target, a.file, a.force)
        elif a.cmd == "install-file":
            name = a.name or Path(a.archive).stem
            install_local(a.archive, name, tid, emus, a.target, a.force)
        elif a.cmd == "list":
            do_list(emus, a.target)
        elif a.cmd == "roms":
            for t, n in sorted(scan_rom_tids().items(), key=lambda x: x[1]):
                print(f"{t}  {n}")
        elif a.cmd == "remove":
            do_remove(a.tid, a.name, emus, a.target)
    except KeyboardInterrupt:
        print("\nAbgebrochen.")
    except urllib.error.URLError as e:
        raise SystemExit(f"Netzwerkfehler: {e}")


if __name__ == "__main__":
    main()
