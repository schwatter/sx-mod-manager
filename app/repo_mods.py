"""
repo_mods.py – Switch-Mods aus GitHub-Repos (für Emulatoren).

Quellen (gleiche wie ns-emu-mod-downloader):
  StevensND/switch-port-mods, StevensND/ue4-emuswitch-60fps,
  Kenji-NX/switch-pchtxt-mods, Fl4sh9174/Switch-Ultrawide-Mods

Ein Mod = ein Ordner unter <Spiel>/<[TitleID]>/… (mit .pchtxt, exefs/, romfs/, cheats/)
oder ein einzelnes Archiv. Installationen werden in installed.json festgehalten,
damit an-/abwählen sauber funktioniert.
"""

import json
import re
import shutil
import tempfile
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

import switch_moddl as core
import nsw_tid

REPOS = [  # (repo, branch, Kurzname)
    ("StevensND/switch-port-mods", "main", "Stevens"),
    ("StevensND/ue4-emuswitch-60fps", "main", "Stevens UE4"),
    ("Kenji-NX/switch-pchtxt-mods", "main", "Kenji"),
    ("Fl4sh9174/Switch-Ultrawide-Mods", "main", "Fl4sh Ultrawide"),
    ("theboy181/switch-ptchtxt-mods", "main", "theboy181"),
    ("Wollnashorn/switch-mods", "master", "Wollnashorn"),
]
# Repos, die jeden Mod zusätzlich als ZIP-Doppel ablegen -> ZIPs ausblenden
SKIP_DUP_ARCHIVES = {"Wollnashorn/switch-mods"}

# Einzelne Mods ohne eigenes Repo (Link + Title-ID)
EXTRA_MODS = [
    {"tid": "01007EF00011E000", "name": "60 FPS + FMV Cutscenes Speed Fix + DR Fix",
     "source": "theboy181 Issue #52 (1.6.0)",
     "url": "https://github.com/user-attachments/files/17878898/"
            "60.FPS.%2B.FMV.Cutscenes.Speed.Fix.v1.%2B.DR.Fix.zip"},
]
WAYBACK = "https://web.archive.org/web/2021id_/"
UA = "sx-mod-manager/1.0 (+Batocera)"
TID_RE = re.compile(r"(01[0-9A-Fa-f]{14})")
ARCHIVES = (".zip", ".rar", ".7z")
SKIP_EXT = (".md", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".yml", ".gitattributes")
SUBDIRS = {"exefs", "romfs", "cheats"}
# Ordner, die nur für echte Konsolen gedacht sind
HW_ONLY = re.compile(r"only for switch|switch users|not emulat|real hardware|for switch\)", re.I)
NOISE = {"zip folder", "mods"}

# yuzu-Mod-Archiv: Mods stehen als Tabelle in der README (Spielname statt TitleID)
YUZU_ARCHIVE = ("yuzu-mirror/yuzu-mod-archive", "main", "yuzu-Archiv")
SECTION_RE = re.compile(r"^### (.+?)\s*$(.*?)(?=^#)", re.M | re.S)
ROW_RE = re.compile(r"\[(.+?)\]\((https?://[^)\s]+)\)\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|")

CACHE_DIR = core.APP_DIR / "repo_cache"
MANIFEST = core.APP_DIR / "installed.json"
MAX_AGE = 24 * 3600


# =========================================================================== Index
def _fetch_tree(repo, branch):
    url = f"https://api.github.com/repos/{repo}/git/trees/{branch}?recursive=1"
    req = urllib.request.Request(url, headers={"User-Agent": UA,
                                               "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)
    return [e["path"] for e in data.get("tree", []) if e.get("type") == "blob"]


def _paths(repo, branch, refresh=False):
    """Dateiliste des Repos, 24 h gecacht. Bei Netzfehler alter Cache."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cf = CACHE_DIR / (repo.replace("/", "_") + ".json")
    if cf.exists() and not refresh and time.time() - cf.stat().st_mtime < MAX_AGE:
        return json.loads(cf.read_text())
    try:
        paths = _fetch_tree(repo, branch)
        cf.write_text(json.dumps(paths))
        return paths
    except Exception as e:  # noqa: BLE001
        print(f"{repo}: {e}")
        if cf.exists():
            return json.loads(cf.read_text())
        raise


def _parse(repo, branch, label, paths):
    mods = {}   # (tid, name) -> mod

    def add(tid, name_parts, kind, path, inmod=None):
        parts = [p for p in name_parts if p.lower() not in NOISE] or ["Mod"]
        name = " - ".join(parts[-3:])
        key = (tid, name)
        m = mods.setdefault(key, {"id": f"{repo}:{tid}:{name}", "tid": tid, "name": name,
                                  "source": label, "repo": repo, "branch": branch,
                                  "kind": kind, "files": []})
        m["files"].append([path, inmod])

    for p in paths:
        parts = p.split("/")
        if parts[0].startswith(".") or p.lower().endswith(SKIP_EXT) or HW_ONLY.search(p):
            continue
        ti = next((i for i, s in enumerate(parts) if TID_RE.search(s)), None)
        if ti is None:
            continue
        tid = core.TID_RE.search(parts[ti]).group(1).upper()
        rel = parts[ti + 1:]
        if not rel:                                    # Archiv trägt selbst die ID
            if p.lower().endswith(ARCHIVES):
                add(tid, ["Paket"], "archive", p)
            continue
        fn, dirs = rel[-1], rel[:-1]
        if fn.lower().endswith(ARCHIVES):
            add(tid, dirs + [fn.rsplit(".", 1)[0]], "archive", p)
            continue
        si = next((i for i, s in enumerate(dirs) if s.lower() in SUBDIRS), None)
        if si is not None:
            inmod = "/".join([dirs[si].lower()] + dirs[si + 1:] + [fn])
            add(tid, dirs[:si], "files", p, inmod)
        elif fn.lower().endswith((".pchtxt", ".ips")):
            add(tid, dirs, "files", p, "exefs/" + fn)
    for m in mods.values():
        if m["kind"] == "archive" and len(m["files"]) > 1:   # mehrere Archive gleichen Namens
            m["files"] = m["files"][:1]
    out = list(mods.values())
    if repo in SKIP_DUP_ARCHIVES:
        with_files = {m["tid"] for m in out if m["kind"] == "files"}
        out = [m for m in out if not (m["kind"] == "archive" and m["tid"] in with_files)]
    return out


def _norm(name):
    import unicodedata
    name = unicodedata.normalize("NFKD", re.sub(r"[™®©]", "", name)).encode("ascii", "ignore").decode()
    name = re.sub(r"\(.*?\)", "", name)
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _game_variants(game):
    """'Pokemon Sword/Shield (romFS)' -> ['Pokemon Sword', 'Pokemon Shield']"""
    game = re.sub(r"\(.*?\)", "", game).strip()
    parts = [p.strip() for p in game.split("/")]
    if len(parts) == 1:
        return parts
    prefix = parts[0].rsplit(" ", 1)[0]
    return [parts[0]] + [f"{prefix} {p}" for p in parts[1:]]


def _yuzu_archive(refresh=False):
    repo, branch, label = YUZU_ARCHIVE
    cf = CACHE_DIR / "yuzu-archive-README.md"
    if cf.exists() and not refresh and time.time() - cf.stat().st_mtime < MAX_AGE:
        text = cf.read_text()
    else:
        try:
            url = f"https://raw.githubusercontent.com/{repo}/{branch}/README.md"
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                text = r.read().decode("utf-8", "replace")
            cf.write_text(text)
        except Exception:  # noqa: BLE001
            if not cf.exists():
                raise
            text = cf.read_text()
    by_name = {}
    for tid, name in nsw_tid.load_names(core.NAMES_FILE).items():
        by_name.setdefault(_norm(name), []).append(tid)
    mods = []
    for game, body in SECTION_RE.findall(text + "\n#"):
        tids = [t for v in _game_variants(game) for t in by_name.get(_norm(v), [])]
        for title, url, desc, versions in ROW_RE.findall(body):
            path = urllib.parse.urlparse(url).path
            if not path.lower().endswith(ARCHIVES):      # kaputte Einträge überspringen
                continue
            title = re.sub(r"[*_`]", "", title).strip()
            ver = " ".join(re.findall(r"`([^`]+)`", versions))
            for tid in tids:
                mods.append({"id": f"{repo}:{tid}:{title}", "tid": tid, "name": title,
                             "source": label + (f" ({ver})" if ver and ver != "Any" else ""),
                             "repo": repo, "branch": branch, "kind": "archive",
                             "files": [[urllib.parse.unquote(path), None]], "url": url})
    return mods


def load_index(refresh=False, progress=None):
    """{tid: [mod, …]} über alle Repos."""
    index, errors = {}, []
    for i, (repo, branch, label) in enumerate(REPOS):
        if progress:
            progress(i, len(REPOS))
        try:
            for m in _parse(repo, branch, label, _paths(repo, branch, refresh)):
                index.setdefault(m["tid"], []).append(m)
        except Exception as e:  # noqa: BLE001
            errors.append(f"{repo}: {e}")
    for e in EXTRA_MODS:
        path = urllib.parse.unquote(urllib.parse.urlparse(e["url"]).path)
        index.setdefault(e["tid"], []).append(
            dict(e, id=f"extra:{e['tid']}:{e['name']}", repo="extra", branch="",
                 kind="archive", files=[[path, None]]))
    try:
        for m in _yuzu_archive(refresh):
            index.setdefault(m["tid"], []).append(m)
    except Exception as e:  # noqa: BLE001
        errors.append(f"{YUZU_ARCHIVE[0]}: {e}")
    for lst in index.values():
        lst.sort(key=lambda m: (m["source"], m["name"].lower()))
    return index, errors


# =========================================================================== ZIP-Inhalte
class _HTTPRangeFile:
    """Seekbare Datei über HTTP-Range – zipfile liest so nur das Inhaltsverzeichnis."""

    def __init__(self, url):
        self.url, self.pos, self.buf_start, self.buf = url, 0, 0, b""
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            self.size = int(r.headers["Content-Length"])

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else self.pos + off if whence == 1 else self.size + off
        return self.pos

    def read(self, n=-1):
        if n < 0:
            n = self.size - self.pos
        end = min(self.pos + n, self.size)
        if not (self.buf_start <= self.pos and end <= self.buf_start + len(self.buf)):
            start = max(0, self.pos - 1024)
            stop = min(self.size, max(end, self.pos + 256 * 1024))
            req = urllib.request.Request(self.url, headers={"User-Agent": UA,
                                                            "Range": f"bytes={start}-{stop - 1}"})
            with urllib.request.urlopen(req, timeout=30) as r:
                self.buf, self.buf_start = r.read(), start
        data = self.buf[self.pos - self.buf_start:end - self.buf_start]
        self.pos += len(data)
        return data


def _zip_roots(names):
    """Ordner im ZIP, die direkt exefs/romfs/cheats enthalten."""
    roots = set()
    for n in names:
        parts = PurePosixPath(n).parts
        for i, part in enumerate(parts[:-1]):
            if part.lower() in SUBDIRS:
                roots.add("/".join(parts[:i]))
                break
    if not roots and any(n.lower().endswith(".pchtxt") for n in names):
        roots.add("")
    return sorted(roots)


def _part_name(root):
    last = PurePosixPath(root).name if root else ""
    return re.sub(r"^\[(.*)\]$", r"\1", last).strip() or "Mod"


def expand_archives(mods, progress=None):
    """ZIP-Pakete mit mehreren Mods in einzelne, wählbare Einträge aufteilen."""
    cf = CACHE_DIR / "archives.json"
    try:
        cache = json.loads(cf.read_text())
    except (OSError, ValueError):
        cache = {}
    out, changed = [], False
    todo = [m for m in mods if m["kind"] == "archive" and m["files"][0][0].lower().endswith(".zip")]
    for m in mods:
        if m not in todo:
            out.append(m)
            continue
        key = f"{m['repo']}/{m['files'][0][0]}"
        if key not in cache:
            if progress:
                progress(todo.index(m), len(todo), f"Lese Inhalt: {m['name']}")
            try:
                with zipfile.ZipFile(_HTTPRangeFile(_raw_url(m, m["files"][0][0]))) as z:
                    cache[key] = _zip_roots(z.namelist())
                changed = True
            except Exception as e:  # noqa: BLE001
                print(f"ZIP-Inhalt nicht lesbar ({key}): {e}")   # nicht cachen -> später neu
        roots = cache.get(key)
        if not roots or len(roots) == 1:
            out.append(m)                      # Einzel-Mod: bleibt wie es ist
            continue
        for r in roots:
            name = _part_name(r) if m["name"] == "Paket" else f"{m['name']} - {_part_name(r)}"
            out.append(dict(m, id=f"{m['id']}::{r}", name=name, kind="archive_part", root=r))
        changed = True
    if changed:
        cf.write_text(json.dumps(cache))
    return out


# =========================================================================== Manifest
def _load_manifest():
    try:
        return json.loads(MANIFEST.read_text())
    except (OSError, ValueError):
        return {}


def _save_manifest(m):
    MANIFEST.write_text(json.dumps(m, indent=1, ensure_ascii=False))


def installed_in(mod):
    """Liste der Mod-Basisordner (Emulatoren), in denen der Mod installiert ist."""
    entry = _load_manifest().get(mod["id"], {})
    return [base for base, paths in entry.items() if any(Path(p).exists() for p in paths)]


def folder_name(mod):
    return core.clean_name(f"{mod['name']} [{mod['source']}]")


# =========================================================================== Installieren
def _raw_url(mod, path):
    if mod.get("url"):                     # externer Link (z. B. yuzu-Archiv / Discord)
        return mod["url"]
    return (f"https://raw.githubusercontent.com/{mod['repo']}/{mod['branch']}/"
            + urllib.parse.quote(path))


def _download(mod, path, dest, progress=None):
    """Download; ist ein externer Link tot, die Kopie aus der Wayback Machine nehmen."""
    url = _raw_url(mod, path)
    try:
        core.download(url, dest, progress)
    except Exception as e:  # noqa: BLE001
        if not mod.get("url"):
            raise
        print(f"{url}: {e} – versuche Wayback Machine")
        try:
            core.download(WAYBACK + url, dest, progress)
        except Exception as e2:  # noqa: BLE001
            raise RuntimeError(f"Download nicht möglich ({e}); auch nicht im Webarchiv ({e2})")
    if dest.suffix.lower() == ".zip" and not zipfile.is_zipfile(dest):
        raise RuntimeError("Heruntergeladene Datei ist kein ZIP (Link vermutlich tot).")


def install(mod, targets, progress=None):
    man = _load_manifest()
    entry = man.setdefault(mod["id"], {})
    with tempfile.TemporaryDirectory(prefix="moddl_repo_") as tmp:
        tmp = Path(tmp)
        if mod["kind"] == "files":
            stage = tmp / "mod"
            for path, inmod in mod["files"]:
                dest = stage / inmod
                dest.parent.mkdir(parents=True, exist_ok=True)
                _download(mod, path, dest, progress)
            for base in targets:
                out = Path(base) / mod["tid"] / folder_name(mod)
                if out.exists():
                    shutil.rmtree(out)
                shutil.copytree(stage, out)
                entry[str(base)] = [str(out)]
        elif mod["kind"] == "archive_part":
            path = mod["files"][0][0]
            arc = tmp / "pkg.zip"
            _download(mod, path, arc, progress)
            core.extract(arc, tmp / "x")
            src = tmp / "x" / mod["root"] if mod["root"] else tmp / "x"
            for base in targets:
                out = Path(base) / mod["tid"] / folder_name(mod)
                if out.exists():
                    shutil.rmtree(out)
                out.mkdir(parents=True)
                for child in src.iterdir():
                    if child.is_dir() and child.name.lower() in SUBDIRS:
                        shutil.copytree(child, out / child.name.lower())
                    elif child.suffix.lower() in (".pchtxt", ".ips"):
                        (out / "exefs").mkdir(exist_ok=True)
                        shutil.copy2(child, out / "exefs" / child.name)
                entry[str(base)] = [str(out)]
        else:
            path = mod["files"][0][0]
            arc = tmp / core.clean_name(Path(path).name)
            _download(mod, path, arc, progress)
            for base in targets:
                for old in entry.get(str(base), []):          # alte Installation weg
                    shutil.rmtree(old, ignore_errors=True)
                inst, _ = core.install_local(arc, folder_name(mod), mod["tid"], None, None,
                                             True, [Path(base)])
                entry[str(base)] = [str(p) for p in inst]
    _save_manifest(man)


def uninstall(mod, targets=None):
    man = _load_manifest()
    entry = man.get(mod["id"], {})
    for base in list(entry):
        if targets is None or base in {str(t) for t in targets}:
            for p in entry.pop(base):
                shutil.rmtree(p, ignore_errors=True)
                try:
                    Path(p).parent.rmdir()            # leeren TitleID-Ordner aufräumen
                except OSError:
                    pass
    if not entry:
        man.pop(mod["id"], None)
    _save_manifest(man)
