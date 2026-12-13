#!/usr/bin/env python3
"""
sx_mod_manager.py – SX Mod Manager für Batocera (Pygame, Controller-Bedienung).

Steuerung:  Steuerkreuz/Stick = Navigation   A = Auswählen   B = Zurück
            X / Y / Start = je nach Bildschirm (siehe Leiste unten)
            L / R = seitenweise blättern     Select + Start = Beenden
Tastatur (zum Testen): Pfeile, Enter=A, Esc=B, Entf=X, F=Y, F10=Start, Tab=Select

Einstellungen (Mod-Ordner je Emulator, Spiele-Ordner) landen in config.json.
"""

import json
import math
import os
import queue
import re
import shutil
import sys
import threading
import time
import traceback
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame  # noqa: E402
import switch_moddl as core  # noqa: E402
import repo_mods  # noqa: E402

CONFIG_FILE = HERE / "config.json"
ICON_DIR = HERE / "icons"
ICONS_FILE = core.APP_DIR / "icons.json"

# Emulatoren, die man in den Einstellungen setzen kann (Schlüssel aus core.EMULATORS)
EMUS = [("ryujinx", "Ryujinx"), ("eden", "Eden"), ("citron", "Citron"),
        ("yuzu", "Yuzu / Sudachi")]
EMU_HINT = {"ryujinx": "/userdata/saves/switch/ryujinx/mods/contents",
            "eden": "/userdata/saves/switch/eden_citron/mods",
            "citron": "/userdata/saves/switch/eden_citron/mods",
            "yuzu": "/userdata/saves/switch/eden_citron/mods"}

# ---------------------------------------------------------------- Farben
BG_TOP, BG_BOT = (26, 28, 44), (9, 10, 16)
CARD = (34, 37, 56)
CARD_HI = (50, 54, 84)
LINE = (58, 62, 92)
ACCENT = (232, 38, 62)        # Joy-Con-Rot
ACCENT2 = (0, 178, 236)       # Joy-Con-Blau
TXT = (242, 243, 248)
DIM = (148, 153, 178)
FAINT = (98, 103, 130)
OK = (86, 214, 140)
ERR = (246, 98, 98)
WARN = (246, 196, 82)
BTN_COL = {"A": (86, 200, 120), "B": (236, 92, 92), "X": (84, 150, 244), "Y": (240, 200, 72)}
EMU_COL = [ACCENT2, (186, 120, 255), (255, 150, 70), (120, 220, 200)]

# ---------------------------------------------------------------- Aktionen
UP, DOWN, LEFT, RIGHT, A, B, X, Y, L, R, START, SELECT = (
    "up", "down", "left", "right", "a", "b", "x", "y", "l", "r", "start", "select")
DIRS = (UP, DOWN, LEFT, RIGHT)


def clean_title(name):
    name = re.sub(r"[™®©]", "", name or "")
    name = re.sub(r"\[.*?\]|\(.*?\)", " ", name)
    return re.sub(r"\s+", " ", name).strip()


def plural(n, one, many):
    return f"{n} {one if n == 1 else many}"


# =========================================================================== Konfiguration
def default_paths():
    """Erster vorhandener Kandidat je Emulator (oder None)."""
    out = {}
    for key, _ in EMUS:
        cands = core.EMULATORS.get(key, []) + (core.EMULATORS.get("sudachi", []) if key == "yuzu" else [])
        out[key] = next((str(c) for c in cands if c.exists() or c.parent.exists()), None)
    return out


def load_config():
    cfg = {}
    if CONFIG_FILE.exists():
        try:
            cfg = json.loads(CONFIG_FILE.read_text())
        except Exception as e:  # noqa: BLE001
            print("config.json fehlerhaft:", e)
    if "paths" not in cfg:
        cfg["paths"] = default_paths()
    cfg.setdefault("rom_dir", str(core.ROM_DIR))
    return cfg


def save_config(cfg):
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2, ensure_ascii=False))


# =========================================================================== Icons
class IconLoader:
    """Lädt Spielbilder im Hintergrund: gescrapte ES-Bilder, sonst titledb-Icon (gecacht)."""

    def __init__(self):
        self.cache, self.local = {}, {}
        self.urls = {}
        self.q = queue.Queue()
        threading.Thread(target=self._worker, daemon=True).start()

    def set_sources(self, local_images):
        self.local = local_images
        try:
            self.urls = json.loads(ICONS_FILE.read_text())
        except (OSError, ValueError):
            self.urls = {}
        self.cache.clear()

    def get(self, tid, size):
        key = (tid, size)
        if key not in self.cache:
            self.cache[key] = None
            self.q.put(key)
        return self.cache[key]

    def _worker(self):
        while True:
            tid, size = self.q.get()
            try:
                path = self.local.get(tid)
                if not path or not Path(path).exists():
                    path = ICON_DIR / f"{tid}.jpg"
                    if not path.exists() and self.urls.get(tid):
                        ICON_DIR.mkdir(exist_ok=True)
                        req = urllib.request.Request(self.urls[tid], headers={"User-Agent": "sx-mod-manager/1.0 (+Batocera)"})
                        with urllib.request.urlopen(req, timeout=20) as r:
                            path.write_bytes(r.read())
                if path and Path(path).exists():
                    img = pygame.image.load(str(path))
                    w, h = img.get_size()
                    sc = size / max(w, h)
                    img = pygame.transform.smoothscale(img, (max(1, int(w * sc)), max(1, int(h * sc))))
                    out = pygame.Surface((size, size), pygame.SRCALPHA)
                    out.blit(img, img.get_rect(center=(size // 2, size // 2)))
                    mask = pygame.Surface((size, size), pygame.SRCALPHA)
                    pygame.draw.rect(mask, (255, 255, 255, 255), mask.get_rect(), border_radius=size // 7)
                    out.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
                    self.cache[(tid, size)] = out
                else:
                    self.cache[(tid, size)] = False
            except Exception as e:  # noqa: BLE001
                print(f"Icon {tid}: {e}")
                self.cache[(tid, size)] = False


def gamelist_info(rom_dir):
    """{tid: (name, bildpfad)} aus EmulationStation-gamelist.xml (gescrapte Daten)."""
    gl = Path(rom_dir) / "gamelist.xml"
    try:
        tidcache = json.loads(core.TID_CACHE.read_text())
        root = ET.parse(gl).getroot()
    except Exception:  # noqa: BLE001
        return {}
    by_path = {str(Path(p).resolve()): v[2] for p, v in tidcache.items() if v and v[2]}
    out = {}
    for g in root.iter("game"):
        p = g.findtext("path")
        if not p:
            continue
        tid = by_path.get(str((Path(rom_dir) / p).resolve()))
        if not tid:
            continue
        img = g.findtext("thumbnail") or g.findtext("image")
        img = str((Path(rom_dir) / img).resolve()) if img else None
        out[tid] = (g.findtext("name"), img)
    return out


# =========================================================================== Zeichenhilfen
def rrect(s, color, rect, radius=12, width=0):
    pygame.draw.rect(s, color, rect, width, border_radius=radius)


def alpha_rect(s, color, rect, alpha, radius=12):
    surf = pygame.Surface((rect[2], rect[3]), pygame.SRCALPHA)
    pygame.draw.rect(surf, (*color, alpha), surf.get_rect(), border_radius=radius)
    s.blit(surf, (rect[0], rect[1]))


def lerp(a, b, t):
    return a + (b - a) * t


# =========================================================================== Screens
class Screen:
    title = ""
    subtitle = ""
    hints = []
    modal = False

    def __init__(self, app):
        self.app = app

    def handle(self, act):
        pass

    def update(self):
        pass

    def draw(self, s):
        pass


class ListScreen(Screen):
    """Liste aus Karten. items: Tupel (titel, rechts) oder dicts mit
    title, sub, right, icon (TID), check (True/False/None), chips [(text, farbe)], color."""

    def __init__(self, app, title, items, on_select, hints=None, on_x=None, on_y=None,
                 on_start=None, subtitle="", empty="Keine Einträge.", tall=False):
        super().__init__(app)
        self.title, self.subtitle, self.on_select = title, subtitle, on_select
        self.on_x, self.on_y, self.on_start = on_x, on_y, on_start
        self.empty, self.tall = empty, tall
        self.sel = self.top = 0
        self.hy = None
        self.hints = hints or [("A", "Auswählen"), ("B", "Zurück")]
        self.set_items(items)

    def set_items(self, items, keep_sel=False):
        self.items = [it if isinstance(it, dict) else {"title": it[0], "right": it[1]} for it in items]
        if not keep_sel:
            self.sel = self.top = 0
        self.sel = min(self.sel, max(0, len(self.items) - 1))

    def row_h(self):
        return int(self.app.u * (1.55 if self.tall else 1.12))

    def rows(self):
        return max(2, (self.app.footer_top - self.app.body_top - 6) // (self.row_h() + self.app.gap))

    def handle(self, act):
        n = len(self.items)
        if act == UP and n:
            self.sel = (self.sel - 1) % n
        elif act == DOWN and n:
            self.sel = (self.sel + 1) % n
        elif act in (LEFT, L) and n:
            self.sel = max(0, self.sel - self.rows())
        elif act in (RIGHT, R) and n:
            self.sel = min(n - 1, self.sel + self.rows())
        elif act == A and n:
            self.on_select(self.sel)
        elif act == B:
            self.app.pop()
        elif act == X and self.on_x and n:
            self.on_x(self.sel)
        elif act == Y and self.on_y:
            self.on_y(self.sel) if n else None
        elif act == START and self.on_start:
            self.on_start()

    def draw(self, s, area=None):
        app = self.app
        x0, y0, w, h = area or (app.margin, app.body_top, app.W - 2 * app.margin,
                                app.footer_top - app.body_top)
        rh, gap = self.row_h(), app.gap
        rows = max(1, (h - 6) // (rh + gap))
        if not self.items:
            ts = app.f_md.render(self.empty, True, DIM)
            s.blit(ts, ts.get_rect(center=(x0 + w // 2, y0 + h // 3)))
            return
        if self.sel < self.top:
            self.top = self.sel
        elif self.sel >= self.top + rows:
            self.top = self.sel - rows + 1
        target = y0 + (self.sel - self.top) * (rh + gap)
        self.hy = target if self.hy is None or abs(self.hy - target) > rh * 3 else lerp(self.hy, target, 0.45)
        # Karten
        for i in range(self.top, min(len(self.items), self.top + rows)):
            y = y0 + (i - self.top) * (rh + gap)
            rrect(s, CARD, (x0, y, w, rh), 14)
        # Auswahl (gleitend)
        hy = int(self.hy)
        alpha_rect(s, ACCENT, (x0 - 3, hy - 3, w + 6, rh + 6), 60, 17)
        rrect(s, CARD_HI, (x0, hy, w, rh), 14)
        rrect(s, ACCENT, (x0, hy, w, rh), 14, 2)
        rrect(s, ACCENT, (x0 + 8, hy + rh // 4, 5, rh // 2), 3)
        for i in range(self.top, min(len(self.items), self.top + rows)):
            y = y0 + (i - self.top) * (rh + gap)
            self.draw_row(s, self.items[i], pygame.Rect(x0, y, w, rh), i == self.sel)
        # Scrollbalken
        if len(self.items) > rows:
            track = rows * (rh + gap) - gap
            bh = max(30, track * rows // len(self.items))
            by = y0 + (track - bh) * self.top // max(1, len(self.items) - rows)
            rrect(s, LINE, (x0 + w + app.margin // 3, y0, 5, track), 3)
            rrect(s, DIM, (x0 + w + app.margin // 3, by, 5, bh), 3)

    def draw_row(self, s, it, r, sel):
        app = self.app
        x = r.x + 26
        # Icon
        if "icon" in it:
            sz = r.h - 14
            img = app.icons.get(it["icon"], sz) if it["icon"] else None
            if img:
                s.blit(img, (x, r.y + 7))
            else:
                rrect(s, LINE, (x, r.y + 7, sz, sz), sz // 7)
                ini = "".join(wd[0] for wd in clean_title(it["title"]).split()[:2]).upper() or "?"
                ts = app.f_md_b.render(ini, True, DIM)
                s.blit(ts, ts.get_rect(center=(x + sz // 2, r.y + 7 + sz // 2)))
            x += sz + 18
        # Checkbox
        if it.get("check") is not None:
            bs = int(r.h * 0.42)
            br = pygame.Rect(x, r.centery - bs // 2, bs, bs)
            if it["check"]:
                rrect(s, OK, br, 7)
                pts = [(br.x + bs * .22, br.y + bs * .52), (br.x + bs * .43, br.y + bs * .72),
                       (br.x + bs * .78, br.y + bs * .3)]
                pygame.draw.lines(s, (16, 40, 26), False, pts, max(3, bs // 7))
            else:
                rrect(s, FAINT, br, 7, 3)
            x += bs + 18
        # Rechts: Text / Chips
        right_w = 0
        cx = r.right - 18
        for txt, col in reversed(it.get("chips", [])):
            ts = app.f_xs_b.render(txt, True, (14, 16, 24))
            cw = ts.get_width() + 22
            cr = pygame.Rect(cx - cw, r.centery - ts.get_height() // 2 - 5, cw, ts.get_height() + 10)
            rrect(s, col, cr, cr.h // 2)
            s.blit(ts, ts.get_rect(center=cr.center))
            cx -= cw + 8
            right_w += cw + 8
        if it.get("right"):
            ts = app.f_sm.render(it["right"], True, TXT if sel else DIM)
            s.blit(ts, (cx - ts.get_width(), r.centery - ts.get_height() // 2))
            right_w += ts.get_width() + 12
        maxw = r.right - x - right_w - 30
        col = it.get("color", TXT)
        if it.get("sub"):
            t1 = app.fit(it["title"], app.f_md_b, maxw)
            t2 = app.fit(it["sub"], app.f_sm, maxw)
            th = app.f_md_b.get_height() + app.f_sm.get_height() + 2
            ty = r.centery - th // 2
            s.blit(app.f_md_b.render(t1, True, col), (x, ty))
            s.blit(app.f_sm.render(t2, True, DIM if not sel else (190, 195, 215)),
                   (x, ty + app.f_md_b.get_height() + 2))
        else:
            ts = app.f_md_b.render(app.fit(it["title"], app.f_md_b, maxw), True, col)
            s.blit(ts, (x, r.centery - ts.get_height() // 2))


class ChoiceScreen(ListScreen):
    """Kleines Auswahl-Fenster über dem vorherigen Bildschirm."""
    modal = True

    def __init__(self, app, title, items, on_select, text="", hints=None, sel=0):
        super().__init__(app, title, items, on_select,
                         hints=hints or [("A", "Auswählen"), ("B", "Abbrechen")])
        self.text, self.sel = text, sel

    def draw(self, s):
        app = self.app
        w = int(min(app.W * 0.62, app.u * 13))
        lines = []
        for para in self.text.split("\n") if self.text else []:
            lines += app.wrap(para, app.f_sm, w - 60) or [""]
        n = min(len(self.items), 6)
        rh = self.row_h()
        h = app.u * 1.3 + len(lines) * app.f_sm.get_linesize() + n * (rh + app.gap) + app.u * 0.5
        r = pygame.Rect((app.W - w) // 2, int((app.H - h) // 2), w, int(h))
        app.modal_card(s, r, self.title)
        y = r.y + int(app.u * 1.25)
        for ln in lines:
            s.blit(app.f_sm.render(ln, True, DIM), (r.x + 30, y))
            y += app.f_sm.get_linesize()
        super().draw(s, (r.x + 24, y + 6, w - 48, r.bottom - y - 12))


class MessageScreen(Screen):
    modal = True

    def __init__(self, app, title, text, color=TXT, on_yes=None, yes_label="Ja"):
        super().__init__(app)
        self.title, self.msg, self.color, self.on_yes = title, text, color, on_yes
        self.hints = ([("A", yes_label), ("B", "Abbrechen")] if on_yes else [("A", "OK")])

    def handle(self, act):
        if act == A:
            self.app.pop()
            if self.on_yes:
                self.on_yes()
        elif act == B:
            self.app.pop()

    def draw(self, s):
        app = self.app
        w = int(min(app.W * 0.66, app.u * 14))
        lines = []
        for para in self.msg.split("\n"):
            lines += app.wrap(para, app.f_md, w - 70) or [""]
        lines = lines[:12]
        h = int(app.u * 1.5 + len(lines) * app.f_md.get_linesize() + app.u * 0.6)
        r = pygame.Rect((app.W - w) // 2, (app.H - h) // 2, w, h)
        app.modal_card(s, r, self.title, self.color if self.color != TXT else ACCENT)
        y = r.y + int(app.u * 1.35)
        for ln in lines:
            s.blit(app.f_md.render(ln, True, self.color), (r.x + 35, y))
            y += app.f_md.get_linesize()


class BusyScreen(Screen):
    """Führt fn(progress) im Hintergrund aus, dann on_done(result)."""
    modal = True

    def __init__(self, app, title, text, fn, on_done):
        super().__init__(app)
        self.title, self.msg, self.fn, self.on_done = title, text, fn, on_done
        self.prog = None
        self.result = self.error = None
        self.finished = False
        self.t0 = time.time()
        threading.Thread(target=self._run, daemon=True).start()

    def progress(self, done, total, msg=None):
        self.prog = (done, total)
        if msg:
            self.msg = msg

    def _run(self):
        try:
            self.result = self.fn(self.progress)
        except BaseException as e:  # noqa: BLE001
            traceback.print_exc()
            self.error = str(e) or e.__class__.__name__
        self.finished = True

    def update(self):
        if self.finished:
            self.finished = False
            self.app.pop()
            if self.error:
                self.app.message("Fehler", self.error, ERR)
            else:
                self.on_done(self.result)

    def draw(self, s):
        app = self.app
        w, h = int(min(app.W * 0.6, app.u * 13)), int(app.u * 4.2)
        r = pygame.Rect((app.W - w) // 2, (app.H - h) // 2, w, h)
        app.modal_card(s, r, self.title)
        # Spinner
        cx, cy, rad = r.x + int(app.u * 1.0), r.y + int(app.u * 2.15), int(app.u * 0.45)
        a = (time.time() - self.t0) * 5
        pygame.draw.circle(s, LINE, (cx, cy), rad, 5)
        pygame.draw.arc(s, ACCENT2, (cx - rad, cy - rad, rad * 2, rad * 2), a, a + 1.9, 6)
        tx = cx + rad + 26
        s.blit(app.f_md_b.render(app.fit(self.msg, app.f_md_b, r.right - tx - 30), True, TXT),
               (tx, cy - app.f_md_b.get_height() // 2 - (12 if self.prog and any(self.prog) else 0)))
        if self.prog and any(self.prog):
            done, total = self.prog
            bw, bh = r.right - tx - 30, 10
            by = cy + 16
            rrect(s, LINE, (tx, by, bw, bh), 5)
            if total:
                rrect(s, ACCENT2, (tx, by, max(bh, int(bw * min(1, done / total))), bh), 5)
                t = (f"{done / 1e6:.1f} / {total / 1e6:.1f} MB" if total > 100000
                     else f"{done} / {total}")
            else:
                t = f"{done / 1e6:.1f} MB"
            s.blit(app.f_xs.render(t, True, DIM), (tx, by + bh + 6))


class KeyboardScreen(Screen):
    LAYOUT = ["1234567890", "QWERTZUIOP", "ASDFGHJKLÜ", "YXCVBNMÖÄ-", "._ "]
    SPECIAL = ["a/A", "Leerz.", "⌫", "Abbrechen", "OK"]

    def __init__(self, app, title, on_done, initial="", maxlen=60):
        super().__init__(app)
        self.title, self.on_done, self.text_val, self.maxlen = title, on_done, initial, maxlen
        self.lower = False
        self.r = self.c = 0
        self.hints = [("A", "Taste"), ("X", "Löschen"), ("Y", "Leerzeichen"),
                      ("B", "Abbrechen"), ("START", "Fertig")]

    def grid(self):
        rows = [list(r.lower() if self.lower else r) for r in self.LAYOUT[:4]]
        return rows + [self.SPECIAL]

    def press(self, key):
        if key == "⌫":
            self.text_val = self.text_val[:-1]
        elif key == "Abbrechen":
            self.app.pop()
        elif key == "a/A":
            self.lower = not self.lower
        elif key == "OK":
            self.finish()
        elif len(self.text_val) < self.maxlen:
            self.text_val += " " if key == "Leerz." else key

    def finish(self):
        v = self.text_val.strip()
        if v:
            self.app.pop()
            self.on_done(v)

    def handle(self, act):
        g = self.grid()
        if act == UP:
            self.r = (self.r - 1) % len(g)
        elif act == DOWN:
            self.r = (self.r + 1) % len(g)
        elif act == LEFT:
            self.c -= 1
        elif act == RIGHT:
            self.c += 1
        elif act == A:
            self.press(g[self.r][self.c % len(g[self.r])])
        elif act == B:
            self.app.pop()
        elif act == X:
            self.press("⌫")
        elif act == Y:
            self.press("Leerz.")
        elif act == START:
            self.finish()
        self.c %= len(g[self.r])

    def draw(self, s):
        app = self.app
        fx, fw = app.margin, app.W - 2 * app.margin
        fy, fh = app.body_top, int(app.u * 1.2)
        rrect(s, CARD, (fx, fy, fw, fh), 14)
        rrect(s, ACCENT2, (fx, fy + fh - 4, fw, 4), 2)
        cursor = "|" if (time.time() * 2) % 2 < 1 else " "
        txt = app.fit_end(self.text_val + cursor, app.f_lg, fw - 40)
        ts = app.f_lg.render(txt, True, TXT)
        s.blit(ts, (fx + 20, fy + (fh - ts.get_height()) // 2))
        g = self.grid()
        top = fy + fh + int(app.u * 0.5)
        kh = min(app.u * 1.25, (app.footer_top - top - 10) / len(g))
        for ri, row in enumerate(g):
            kw = fw / len(row)
            for ci, key in enumerate(row):
                rect = pygame.Rect(int(fx + ci * kw + 5), int(top + ri * kh + 5), int(kw - 10), int(kh - 10))
                sel = (ri == self.r and ci == self.c % len(row))
                if sel:
                    alpha_rect(s, ACCENT, rect.inflate(8, 8), 70, 14)
                rrect(s, (16, 17, 26), rect.move(0, 3), 12)
                rrect(s, ACCENT if sel else CARD_HI if len(key) > 1 else CARD, rect, 12)
                ts = (app.f_md_b if sel else app.f_md).render(key, True, TXT)
                s.blit(ts, ts.get_rect(center=rect.center))


# =========================================================================== App
class App:
    def __init__(self):
        pygame.init()
        pygame.display.set_caption("SX Mod Manager")
        flags = pygame.FULLSCREEN if not os.environ.get("MODDL_WINDOW") else 0
        size = (0, 0) if flags else (1280, 720)
        self.screen = pygame.display.set_mode(size, flags)
        self.W, self.H = self.screen.get_size()
        pygame.mouse.set_visible(False)
        k = self.H / 720
        reg = pygame.font.match_font("dejavusans,notosans,freesans,arial")
        bold = pygame.font.match_font("dejavusans,notosans,freesans,arial", bold=True) or reg
        self.f_xs = pygame.font.Font(reg, int(14 * k))
        self.f_xs_b = pygame.font.Font(bold, int(13 * k))
        self.f_sm = pygame.font.Font(reg, int(16 * k))
        self.f_md = pygame.font.Font(reg, int(20 * k))
        self.f_md_b = pygame.font.Font(bold, int(20 * k))
        self.f_lg = pygame.font.Font(bold, int(27 * k))
        self.f_xl = pygame.font.Font(bold, int(31 * k))
        self.u = int(42 * k)                       # Grundeinheit
        self.gap = int(6 * k)
        self.margin = int(36 * k)
        self.header_h = int(80 * k)
        self.footer_h = int(48 * k)
        self.body_top = self.header_h + int(12 * k)
        self.footer_top = self.H - self.footer_h
        self.bg = self._gradient()

        self.stack, self.running = [], True
        self.toast_msg = None
        self.held, self.axis_dir = {}, {}
        self.select_down = False
        self.clock = pygame.time.Clock()
        self._init_pads()

        self.icons = IconLoader()
        self.roms, self.index, self.gl, self.versions = {}, {}, {}, {}
        self.preferred_tid = None
        self.last_target = None
        self.apply_config(load_config())

    # ------------------------------------------------------------ Konfiguration
    def apply_config(self, cfg):
        self.cfg = cfg
        core.ROM_DIR = Path(cfg.get("rom_dir") or core.ROM_DIR)
        groups = {}                                   # gleicher Ordner -> ein Ziel
        for key, label in EMUS:
            p = cfg["paths"].get(key)
            if p:
                groups.setdefault(str(Path(p).resolve()), (Path(p), []))[1].append(label)
        self.targets = [p for p, _ in groups.values()]
        self.labels = {k: " / ".join(v[1]) for k, v in groups.items()}
        self.colors = {k: EMU_COL[i % len(EMU_COL)] for i, k in enumerate(groups)}

    def version_text(self, tid, long=False):
        v = self.versions.get(tid)
        if not v:
            return None
        ver, upd = v
        if upd:
            return f"Version {ver}" if long else f"v{ver}"
        return f"Version {ver} (ohne Update)" if long else f"v{ver} Basis"

    def emu_name(self, path):
        key = str(Path(path).resolve())
        for base, lab in self.labels.items():
            if key == base or key.startswith(base + os.sep):
                return lab
        return Path(path).name

    def emu_color(self, path):
        key = str(Path(path).resolve())
        for base, col in self.colors.items():
            if key == base or key.startswith(base + os.sep):
                return col
        return DIM

    # ------------------------------------------------------------ Eingabe
    def _init_pads(self):
        self.use_ctrl, self.pads = False, []
        try:
            from pygame._sdl2 import controller
            controller.init()
            self._ctrl_mod, self.use_ctrl = controller, True
            for i in range(controller.get_count()):
                if controller.is_controller(i):
                    self.pads.append(controller.Controller(i))
        except Exception as e:  # noqa: BLE001
            print("Gamecontroller-API nicht verfügbar, nutze Joystick:", e)
            pygame.joystick.init()
            self.pads = [pygame.joystick.Joystick(i) for i in range(pygame.joystick.get_count())]
        print(f"Controller: {len(self.pads)} ({'GameController' if self.use_ctrl else 'Joystick'})")

    def _map_event(self, e):
        if e.type in (pygame.KEYDOWN, pygame.KEYUP):
            m = {pygame.K_UP: UP, pygame.K_DOWN: DOWN, pygame.K_LEFT: LEFT, pygame.K_RIGHT: RIGHT,
                 pygame.K_RETURN: A, pygame.K_ESCAPE: B, pygame.K_BACKSPACE: B, pygame.K_DELETE: X,
                 pygame.K_f: Y, pygame.K_PAGEUP: L, pygame.K_PAGEDOWN: R, pygame.K_F10: START,
                 pygame.K_TAB: SELECT}
            a = m.get(e.key)
            return (a, e.type == pygame.KEYDOWN) if a else None
        if self.use_ctrl:
            if e.type in (pygame.CONTROLLERBUTTONDOWN, pygame.CONTROLLERBUTTONUP):
                m = {pygame.CONTROLLER_BUTTON_A: A, pygame.CONTROLLER_BUTTON_B: B,
                     pygame.CONTROLLER_BUTTON_X: X, pygame.CONTROLLER_BUTTON_Y: Y,
                     pygame.CONTROLLER_BUTTON_LEFTSHOULDER: L,
                     pygame.CONTROLLER_BUTTON_RIGHTSHOULDER: R,
                     pygame.CONTROLLER_BUTTON_START: START, pygame.CONTROLLER_BUTTON_BACK: SELECT,
                     pygame.CONTROLLER_BUTTON_GUIDE: SELECT,
                     pygame.CONTROLLER_BUTTON_DPAD_UP: UP, pygame.CONTROLLER_BUTTON_DPAD_DOWN: DOWN,
                     pygame.CONTROLLER_BUTTON_DPAD_LEFT: LEFT,
                     pygame.CONTROLLER_BUTTON_DPAD_RIGHT: RIGHT}
                a = m.get(e.button)
                return (a, e.type == pygame.CONTROLLERBUTTONDOWN) if a else None
            if e.type == pygame.CONTROLLERAXISMOTION:
                ax = {pygame.CONTROLLER_AXIS_LEFTX: (LEFT, RIGHT),
                      pygame.CONTROLLER_AXIS_LEFTY: (UP, DOWN)}.get(e.axis)
                if ax:
                    return self._axis((e.instance_id, e.axis), e.value / 32767, ax)
            return None
        if e.type in (pygame.JOYBUTTONDOWN, pygame.JOYBUTTONUP):
            m = {0: A, 1: B, 2: X, 3: Y, 4: L, 5: R, 6: SELECT, 7: START}
            a = m.get(e.button)
            return (a, e.type == pygame.JOYBUTTONDOWN) if a else None
        if e.type == pygame.JOYHATMOTION:
            hx, hy = e.value
            for d in DIRS:
                self.held.pop(d, None)
            d = UP if hy == 1 else DOWN if hy == -1 else LEFT if hx == -1 else RIGHT if hx == 1 else None
            return (d, True) if d else None
        if e.type == pygame.JOYAXISMOTION and e.axis in (0, 1):
            return self._axis((e.instance_id, e.axis), e.value, (LEFT, RIGHT) if e.axis == 0 else (UP, DOWN))
        return None

    def _axis(self, key, v, pair):
        old = self.axis_dir.get(key)
        new = pair[0] if v < -0.6 else pair[1] if v > 0.6 else None
        if new == old:
            return None
        self.axis_dir[key] = new
        if old:
            self.held.pop(old, None)
        return (new, True) if new else None

    def _dispatch(self, act):
        if act == START and self.select_down:
            self.running = False
            return
        if self.stack:
            self.stack[-1].handle(act)

    def poll(self):
        now = time.time()
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                self.running = False
            elif self.use_ctrl and e.type == pygame.CONTROLLERDEVICEADDED:
                try:
                    self.pads.append(self._ctrl_mod.Controller(e.device_index))
                except Exception:  # noqa: BLE001
                    pass
            r = self._map_event(e)
            if not r:
                continue
            act, down = r
            if act == SELECT:
                self.select_down = down
                continue
            if act in DIRS:
                if down:
                    self.held[act] = now + 0.35
                else:
                    self.held.pop(act, None)
                    continue
            if down:
                self._dispatch(act)
        for d, t in list(self.held.items()):
            if now >= t:
                self.held[d] = now + 0.07
                self._dispatch(d)

    # ------------------------------------------------------------ Zeichnen
    def _gradient(self):
        g = pygame.Surface((self.W, self.H))
        for y in range(self.H):
            t = y / self.H
            pygame.draw.line(g, [int(lerp(a, b, t)) for a, b in zip(BG_TOP, BG_BOT)], (0, y), (self.W, y))
        # dezente Lichtflecken
        glow = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
        pygame.draw.circle(glow, (*ACCENT, 18), (int(self.W * 0.08), int(self.H * 0.05)), int(self.H * 0.45))
        pygame.draw.circle(glow, (*ACCENT2, 16), (int(self.W * 0.95), int(self.H * 1.0)), int(self.H * 0.55))
        g.blit(glow, (0, 0))
        return g

    def fit(self, txt, font, maxw):
        if font.size(txt)[0] <= maxw:
            return txt
        while txt and font.size(txt + "…")[0] > maxw:
            txt = txt[:-1]
        return txt + "…"

    def fit_end(self, txt, font, maxw):
        if font.size(txt)[0] <= maxw:
            return txt
        while txt and font.size("…" + txt)[0] > maxw:
            txt = txt[1:]
        return "…" + txt

    def wrap(self, txt, font, maxw):
        out, line = [], ""
        for w in txt.split(" "):
            t = (line + " " + w).strip()
            if font.size(t)[0] <= maxw:
                line = t
            else:
                if line:
                    out.append(line)
                line = w
        if line:
            out.append(line)
        return out

    def modal_card(self, s, r, title, col=ACCENT):
        alpha_rect(s, (0, 0, 0), (0, 0, self.W, self.H), 150, 0)
        alpha_rect(s, (0, 0, 0), r.move(0, 10).inflate(10, 10), 90, 22)
        rrect(s, (40, 43, 66), r, 20)
        rrect(s, LINE, r, 20, 2)
        rrect(s, col, (r.x + 30, r.y + 22, 6, int(self.u * 0.6)), 3)
        s.blit(self.f_lg.render(self.fit(title, self.f_lg, r.w - 90), True, TXT), (r.x + 48, r.y + 16))

    def draw_logo(self, s, x, y, h):
        if not hasattr(self, "_logo"):
            try:
                img = pygame.image.load(str(HERE / "icon.png"))
                self._logo = pygame.transform.smoothscale(img, (h, h))
            except Exception:  # noqa: BLE001
                self._logo = None
        if self._logo:
            s.blit(self._logo, (x, y))
            return
        w = int(h * 0.42)
        rrect(s, ACCENT2, (x, y, w, h), w // 2)
        rrect(s, ACCENT, (x + w + 4, y, w, h), w // 2)
        pygame.draw.circle(s, (20, 22, 34), (x + w // 2, int(y + h * 0.3)), max(3, w // 4))
        pygame.draw.rect(s, (20, 22, 34), (x + w + 4 + w // 2 - w // 5, int(y + h * 0.62), w // 2.5, w // 2.5),
                         border_radius=2)

    def draw_header(self, s, scr):
        lh = int(self.header_h * 0.62)
        self.draw_logo(s, self.margin, (self.header_h - lh) // 2, lh)
        tx = self.margin + lh + 20
        chips_w = self.draw_targets(s)
        title = self.fit(scr.title, self.f_xl, self.W - tx - chips_w - self.margin - 20)
        if scr.subtitle:
            s.blit(self.f_xl.render(title, True, TXT), (tx, self.header_h // 2 - self.f_xl.get_height() + 6))
            sub = self.fit(scr.subtitle, self.f_sm, self.W - tx - chips_w - self.margin - 20)
            s.blit(self.f_sm.render(sub, True, DIM), (tx, self.header_h // 2 + 8))
        else:
            ts = self.f_xl.render(title, True, TXT)
            s.blit(ts, (tx, (self.header_h - ts.get_height()) // 2))

    def draw_targets(self, s):
        """Ziel-Chips rechts oben; gibt belegte Breite zurück."""
        x = self.W - self.margin
        cy = self.header_h // 2
        for p in reversed(self.targets):
            lab = self.labels.get(str(p.resolve()), p.name)
            ok = p.exists()
            ts = self.f_xs_b.render(lab, True, TXT)
            w = ts.get_width() + 40
            r = pygame.Rect(x - w, cy - ts.get_height() // 2 - 7, w, ts.get_height() + 14)
            rrect(s, CARD, r, r.h // 2)
            rrect(s, self.emu_color(p), r, r.h // 2, 2)
            pygame.draw.circle(s, OK if ok else WARN, (r.x + 15, r.centery), 5)
            s.blit(ts, (r.x + 27, r.centery - ts.get_height() // 2))
            x -= w + 10
        if not self.targets:
            ts = self.f_xs_b.render("Kein Mod-Ordner – siehe Einstellungen", True, WARN)
            s.blit(ts, (x - ts.get_width(), cy - ts.get_height() // 2))
            x -= ts.get_width()
        return self.W - self.margin - x

    def draw_footer(self, s, scr):
        pygame.draw.line(s, LINE, (self.margin, self.footer_top), (self.W - self.margin, self.footer_top), 1)
        x = self.margin
        cy = self.footer_top + self.footer_h // 2
        for btn, label in scr.hints:
            col = BTN_COL.get(btn)
            bt = self.f_xs_b.render(btn, True, (14, 16, 24))
            d = bt.get_height() + 12
            if col:
                pygame.draw.circle(s, col, (x + d // 2, cy), d // 2)
                s.blit(bt, bt.get_rect(center=(x + d // 2, cy)))
                x += d
            else:
                w = bt.get_width() + 22
                rrect(s, (200, 204, 220), (x, cy - d // 2 + 2, w, d - 4), (d - 4) // 2)
                s.blit(bt, bt.get_rect(center=(x + w // 2, cy)))
                x += w
            lt = self.f_sm.render(label, True, TXT)
            s.blit(lt, (x + 10, cy - lt.get_height() // 2))
            x += 10 + lt.get_width() + 30

    def draw(self):
        s = self.screen
        s.blit(self.bg, (0, 0))
        if not self.stack:
            pygame.display.flip()
            return
        top = self.stack[-1]
        base_i = len(self.stack) - 1
        while base_i > 0 and self.stack[base_i].modal:
            base_i -= 1
        base = self.stack[base_i]
        self.draw_header(s, base)
        base.draw(s)
        for scr in self.stack[base_i + 1:]:
            scr.draw(s)
        self.draw_footer(s, top)
        if self.toast_msg:
            msg, col, t0, until = self.toast_msg
            now = time.time()
            if now < until:
                k = min(1, (now - t0) * 6, (until - now) * 6)
                ts = self.f_md_b.render(msg, True, TXT)
                w, h = ts.get_width() + 70, ts.get_height() + 24
                y = int(self.footer_top - h - 16 + (1 - k) * 30)
                r = pygame.Rect((self.W - w) // 2, y, w, h)
                alpha_rect(s, (0, 0, 0), r.move(0, 6), 90, h // 2)
                rrect(s, (44, 48, 72), r, h // 2)
                pygame.draw.circle(s, col, (r.x + 26, r.centery), 7)
                s.blit(ts, (r.x + 44, r.centery - ts.get_height() // 2))
            else:
                self.toast_msg = None
        pygame.display.flip()

    # ------------------------------------------------------------ Stack
    def push(self, scr):
        self.stack.append(scr)

    def pop(self):
        if len(self.stack) > 1:
            self.stack.pop()

    def message(self, title, text, color=TXT, on_yes=None, yes_label="Ja"):
        self.push(MessageScreen(self, title, text, color, on_yes, yes_label))

    def busy(self, title, text, fn, on_done):
        self.push(BusyScreen(self, title, text, fn, on_done))

    def toast(self, msg, color=OK, secs=2.5):
        self.toast_msg = (msg, color, time.time(), time.time() + secs)

    def scan_games(self, refresh=False):
        def work(progress):
            if refresh or not core.NAMES_FILE.exists() or not ICONS_FILE.exists():
                progress(0, 0, "Lade Spielnamen (titledb)")
                try:
                    core.update_names(progress)
                except Exception as e:  # noqa: BLE001
                    print("titledb nicht geladen:", e)
            progress(0, 0, "Lese Spiele ein")
            roms = core.scan_rom_tids(progress)
            gl = gamelist_info(core.ROM_DIR)
            progress(0, 0, "Lese Spielversionen")
            try:
                versions = core.scan_versions(progress)
            except Exception as e:  # noqa: BLE001
                print("Versionen nicht lesbar:", e)
                versions = {}
            progress(0, 0, "Lade Mod-Listen")
            index, errors = repo_mods.load_index(refresh=refresh, progress=progress)
            return roms, gl, versions, index, errors

        def done(res):
            self.roms, self.gl, self.versions, self.index, errors = res
            for tid, (name, _img) in self.gl.items():     # Namen aus dem Scraper bevorzugen
                if name and tid in self.roms:
                    self.roms[tid] = name
            self.icons.set_sources({t: img for t, (_n, img) in self.gl.items() if img})
            self.stack[0].refresh()
            if errors:
                self.message("Mod-Listen", "Nicht alle Quellen erreichbar:\n" + "\n".join(errors), ERR)
        self.busy("SX Mod Manager", "Starte", work, done)

    def run(self):
        self.push(MainMenu(self))
        if not CONFIG_FILE.exists() and not self.targets:
            self.push(SettingsScreen(self))
        self.scan_games()
        while self.running:
            self.poll()
            if self.stack:
                self.stack[-1].update()
            self.draw()
            self.clock.tick(40)
        pygame.quit()


# =========================================================================== Hauptmenü
class MainMenu(ListScreen):
    def __init__(self, app):
        super().__init__(app, "SX Mod Manager", [], self.choose, tall=True,
                         hints=[("A", "Auswählen"), ("START", "Beenden")])
        self.refresh()

    def refresh(self):
        app = self.app
        with_mods = sum(1 for t in app.roms if app.index.get(t))
        n_mods = sum(len(v) for v in app.index.values())
        inst = len(installed_groups(app))
        self.subtitle = f"{plural(len(app.roms), 'Spiel', 'Spiele')} · {n_mods} Mods in den Quellen"
        self.set_items([
            {"title": "Meine Switch-Spiele", "sub": f"{with_mods} von {len(app.roms)} Spielen haben Mods",
             "chips": [(str(with_mods), ACCENT2)] if with_mods else []},
            {"title": "Installierte Mods", "sub": "Anzeigen und löschen",
             "chips": [(str(inst), OK)] if inst else []},
            {"title": "Einstellungen", "sub": "Mod-Ordner der Emulatoren, Spiele-Ordner"},
            {"title": "Alles neu laden", "sub": "Spiele, Namen, Icons und Mod-Listen aktualisieren"},
            {"title": "Beenden", "sub": "Zurück zu EmulationStation"},
        ], keep_sel=True)

    def handle(self, act):
        if act == START:
            self.app.running = False
        elif act != B:
            super().handle(act)

    def update(self):
        if getattr(self, "_dirty", False):
            self._dirty = False
            self.refresh()

    def choose(self, i):
        app = self.app
        if i == 0:
            app.push(GamesScreen(app))
        elif i == 1:
            app.push(InstalledScreen(app))
        elif i == 2:
            app.push(SettingsScreen(app))
        elif i == 3:
            app.icons.cache.clear()
            app.scan_games(refresh=True)
        else:
            app.running = False


class GamesScreen(ListScreen):
    def __init__(self, app):
        self.games = sorted(app.roms.items(),
                            key=lambda x: (not app.index.get(x[0]), clean_title(x[1]).lower()))
        items = []
        for t, n in self.games:
            mods = app.index.get(t, [])
            inst = sum(1 for m in mods if repo_mods.installed_in(m))
            chips = []
            vt = app.version_text(t)
            if vt:
                chips.append((vt, ACCENT2 if app.versions[t][1] else FAINT))
            if inst:
                chips.append((f"{inst} aktiv", OK))
            items.append({"title": clean_title(n), "icon": t,
                          "sub": plural(len(mods), "Mod", "Mods") if mods else "Keine Mods verfügbar",
                          "color": TXT if mods else DIM, "chips": chips})
        super().__init__(app, "Meine Switch-Spiele", items, self.pick, tall=True,
                         subtitle=f"{plural(len(self.games), 'Spiel', 'Spiele')} · L/R blättert seitenweise",
                         hints=[("A", "Mods anzeigen"), ("B", "Zurück"), ("L/R", "Seite")],
                         empty=f"Keine Spiele gefunden in {core.ROM_DIR}")

    def pick(self, k):
        tid, name = self.games[k]
        self.app.preferred_tid = tid
        self.app.push(ModSelectScreen(self.app, tid, clean_title(name)))


class ModSelectScreen(ListScreen):
    """Mods eines Spiels: A installiert bzw. entfernt sofort."""

    def __init__(self, app, tid, game_name):
        self.tid, self.game_name = tid, game_name
        self.mods = app.index.get(tid, [])
        self.expanded = False
        self.needs_reload = False
        super().__init__(app, game_name, [], self.toggle, tall=True,
                         hints=[("A", "Installieren / Entfernen"), ("B", "Zurück")],
                         empty="Für dieses Spiel gibt es in den Quellen keine Mods.")
        self.reload()

    def update(self):
        if self.needs_reload:
            self.needs_reload = False
            self.reload()
        if not self.expanded:
            self.expanded = True
            if any(m["kind"] == "archive" for m in self.mods):
                def done(mods):
                    self.app.index[self.tid] = self.mods = mods
                    self.reload()
                self.app.busy(self.game_name, "Lese Mod-Pakete",
                              lambda p: repo_mods.expand_archives(self.mods, p), done)

    def reload(self):
        self.inst = [repo_mods.installed_in(m) for m in self.mods]
        vt = self.app.version_text(self.tid, long=True) or "Version unbekannt"
        self.subtitle = (f"Deine {vt} · {plural(len(self.mods), 'Mod', 'Mods')} · "
                         f"{sum(1 for x in self.inst if x)} installiert · {self.tid}")
        items = []
        for m, inst in zip(self.mods, self.inst):
            items.append({"title": m["name"], "sub": m["source"], "check": bool(inst),
                          "chips": [(self.app.emu_name(b), self.app.emu_color(b)) for b in inst]})
        self.set_items(items, keep_sel=True)

    def toggle(self, i):
        app, m = self.app, self.mods[i]

        def finished(msg):
            self.reload()
            app.toast(msg, OK)
            app.stack[0]._dirty = True

        def safe(fn):
            def work(progress):
                try:
                    return fn(progress)
                finally:
                    self.needs_reload = True
            return work

        if self.inst[i]:
            app.busy(self.game_name, f"Entferne {m['name']}",
                     safe(lambda p: (repo_mods.uninstall(m), f"Entfernt: {m['name']}")[1]), finished)
        else:
            def run(targets):
                app.busy(self.game_name, f"Installiere {m['name']}",
                         safe(lambda p: (repo_mods.install(m, targets, p),
                                         f"Installiert: {m['name']}")[1]), finished)
            choose_targets(app, m["name"], run)


def choose_targets(app, what, then):
    if not app.targets:
        app.message("Kein Mod-Ordner", "Lege in den Einstellungen fest, wohin Mods installiert "
                    "werden sollen.", WARN)
        return
    if len(app.targets) == 1:
        then(list(app.targets))
        return
    opts = [({"title": app.emu_name(t), "sub": str(t), "chips": [("", app.emu_color(t))]}, [t])
            for t in app.targets]
    opts.append(({"title": "Alle" if len(app.targets) > 2 else "Beide",
                  "sub": " + ".join(app.emu_name(t) for t in app.targets)}, list(app.targets)))

    def chosen(k):
        app.last_target = k
        app.pop()
        then(opts[k][1])
    sel = app.last_target if app.last_target is not None and app.last_target < len(opts) else len(opts) - 1
    app.push(ChoiceScreen(app, "Installieren für …", [o for o, _ in opts], chosen,
                          text=what, sel=sel))


# =========================================================================== Installierte Mods
def installed_groups(app):
    groups, seen = {}, set()
    for base in app.targets:
        if not base.exists() or base.resolve() in seen:
            continue
        seen.add(base.resolve())
        for tdir in (p for p in base.iterdir() if p.is_dir()):
            for m in (p for p in tdir.iterdir() if p.is_dir()):
                groups.setdefault((tdir.name.upper(), m.name), []).append(m)
    return groups


class InstalledScreen(ListScreen):
    def __init__(self, app):
        super().__init__(app, "Installierte Mods", [], self.ask_delete, on_x=self.ask_delete,
                         tall=True, hints=[("A", "Löschen …"), ("B", "Zurück")],
                         empty="Noch keine Mods installiert.")
        self.refresh()

    def refresh(self):
        names = self.app.roms
        self.groups = sorted(installed_groups(self.app).items(),
                             key=lambda kv: (clean_title(names.get(kv[0][0], kv[0][0])).lower(),
                                             kv[0][1].lower()))
        self.subtitle = plural(len(self.groups), "Mod", "Mods")
        self.set_items([{"title": name, "sub": clean_title(names.get(tid, tid)), "icon": tid,
                         "chips": [(self.app.emu_name(p), self.app.emu_color(p)) for p in paths]}
                        for (tid, name), paths in self.groups], keep_sel=True)

    def ask_delete(self, i):
        app = self.app
        (tid, name), paths = self.groups[i]
        opts = []
        if len(paths) > 1:
            opts.append(({"title": "Überall löschen", "sub": " + ".join(app.emu_name(p) for p in paths),
                          "color": ERR}, paths))
        opts += [({"title": f"Nur aus {app.emu_name(p)}", "sub": str(p.parent.parent)}, [p]) for p in paths]

        def chosen(k):
            for p in opts[k][1]:
                shutil.rmtree(p, ignore_errors=True)
                try:
                    p.parent.rmdir()
                except OSError:
                    pass
            app.pop()
            self.refresh()
            app.stack[0]._dirty = True
            app.toast(f"Gelöscht: {name}", ERR)
        app.push(ChoiceScreen(app, "Mod löschen", [o for o, _ in opts], chosen, text=name,
                              hints=[("A", "Löschen"), ("B", "Abbrechen")]))


# =========================================================================== Einstellungen
class SettingsScreen(ListScreen):
    def __init__(self, app):
        self.cfg = json.loads(json.dumps(app.cfg))          # Arbeitskopie
        super().__init__(app, "Einstellungen", [], self.choose, on_x=self.toggle, tall=True,
                         on_start=self.save,
                         subtitle="Wohin sollen die Mods? Ordner mit dem Controller auswählen.",
                         hints=[("A", "Ordner wählen"), ("X", "An / Aus"), ("START", "Speichern"),
                                ("B", "Zurück")])
        self.refresh()

    def refresh(self):
        items = []
        for i, (key, label) in enumerate(EMUS):
            p = self.cfg["paths"].get(key)
            if p:
                ok = Path(p).exists()
                items.append({"title": label, "sub": p,
                              "chips": [("OK", OK) if ok else ("wird angelegt", WARN)]})
            else:
                items.append({"title": label, "sub": "Nicht verwendet", "color": DIM,
                              "chips": [("AUS", FAINT)]})
        items.append({"title": "Spiele-Ordner", "sub": self.cfg["rom_dir"],
                      "chips": [("OK", OK) if Path(self.cfg["rom_dir"]).exists() else ("fehlt", ERR)]})
        items.append({"title": "Automatisch erkennen", "sub": "Standard-Ordner von Batocera eintragen"})
        items.append({"title": "Speichern", "sub": "Änderungen übernehmen", "color": OK})
        self.set_items(items, keep_sel=True)

    def choose(self, i):
        app = self.app
        if i < len(EMUS):
            key, label = EMUS[i]
            cur = self.cfg["paths"].get(key)

            def picked(path):
                self.cfg["paths"][key] = path
                self.refresh()
            app.push(FolderBrowser(app, f"Mod-Ordner für {label}", cur, picked,
                                   hint=f"Typisch: {EMU_HINT[key]}", suggestions=self.suggest(key)))
        elif i == len(EMUS):
            def picked(path):
                self.cfg["rom_dir"] = path
                self.refresh()
            app.push(FolderBrowser(app, "Spiele-Ordner", self.cfg["rom_dir"], picked,
                                   hint="Typisch: /userdata/roms/switch",
                                   suggestions=["/userdata/roms/switch"]))
        elif i == len(EMUS) + 1:
            self.cfg["paths"] = default_paths()
            self.cfg["rom_dir"] = "/userdata/roms/switch" if Path("/userdata/roms/switch").exists() \
                else str(core.ROM_DIR)
            self.refresh()
            app.toast("Standard-Ordner eingetragen – mit START speichern", ACCENT2)
        else:
            self.save()

    def suggest(self, key):
        cands = core.EMULATORS.get(key, []) + (core.EMULATORS.get("sudachi", []) if key == "yuzu" else [])
        return list(dict.fromkeys(str(c) for c in cands if c.exists()))

    def toggle(self, i):
        if i < len(EMUS):
            key = EMUS[i][0]
            if self.cfg["paths"].get(key):
                self.cfg["paths"][key] = None
            else:
                self.cfg["paths"][key] = default_paths().get(key) or (self.suggest(key) or [None])[0]
                if not self.cfg["paths"][key]:
                    self.app.toast("Kein Standard-Ordner gefunden – mit A wählen", WARN)
            self.refresh()

    def save(self):
        app = self.app
        rom_changed = self.cfg["rom_dir"] != app.cfg.get("rom_dir")
        save_config(self.cfg)
        app.apply_config(self.cfg)
        app.pop()
        app.toast("Einstellungen gespeichert", OK)
        if rom_changed:
            app.scan_games()
        else:
            app.stack[0]._dirty = True

    def handle(self, act):
        if act == B and json.dumps(self.cfg, sort_keys=True) != json.dumps(self.app.cfg, sort_keys=True):
            def discard():
                self.app.pop()
            self.app.push(ChoiceScreen(
                self.app, "Nicht gespeichert", [{"title": "Speichern", "color": OK},
                                                {"title": "Verwerfen", "color": ERR}],
                lambda k: (self.app.pop(), self.save() if k == 0 else discard()),
                text="Du hast Ordner geändert."))
            return
        super().handle(act)


class FolderBrowser(ListScreen):
    """Ordner mit dem Controller auswählen."""

    def __init__(self, app, title, start, on_pick, hint="", suggestions=()):
        self.on_pick, self.hint, self.suggestions = on_pick, hint, list(suggestions)
        p = Path(start) if start else Path("/userdata")
        while not p.exists() and p != p.parent:
            p = p.parent
        if not p.exists():
            p = Path("/")
        self.cwd = p
        super().__init__(app, title, [], self.enter, on_y=self.new_folder, on_start=self.pick_here,
                         hints=[("A", "Öffnen"), ("B", "Hoch"), ("START", "Diesen Ordner nehmen"),
                                ("Y", "Neuer Ordner"), ("X", "Abbrechen")],
                         on_x=lambda i: app.pop())
        self.load()

    def load(self, select=None):
        try:
            dirs = sorted((d for d in self.cwd.iterdir() if d.is_dir() and not d.name.startswith(".")),
                          key=lambda d: d.name.lower())
        except OSError:
            dirs = []
        self.entries = []
        items = []
        self.entries.append(("pick", self.cwd))
        items.append({"title": "Diesen Ordner verwenden", "sub": str(self.cwd), "color": OK})
        if self.cwd.parent != self.cwd:
            self.entries.append(("dir", self.cwd.parent))
            items.append({"title": "..", "sub": "Eine Ebene hoch", "color": DIM})
        for sg in self.suggestions:
            if Path(sg) != self.cwd:
                self.entries.append(("pick", Path(sg)))
                items.append({"title": "Vorschlag übernehmen", "sub": sg, "chips": [("★", WARN)]})
        for d in dirs:
            self.entries.append(("dir", d))
            items.append({"title": d.name + "/", "sub": ""})
        self.subtitle = f"{self.cwd}   ·   {self.hint}" if self.hint else str(self.cwd)
        self.set_items(items)
        if select:
            for i, (k, p) in enumerate(self.entries):
                if k == "dir" and p == select:
                    self.sel = i
                    break
        elif len(self.entries) > 1:
            self.sel = 1 + (1 if self.cwd.parent != self.cwd else 0) + len(
                [s for s in self.suggestions if Path(s) != self.cwd]) if dirs else 0
            self.sel = min(self.sel, len(self.items) - 1)

    def enter(self, i):
        kind, p = self.entries[i]
        if kind == "pick":
            self.finish(p)
        else:
            prev = self.cwd
            self.cwd = p
            self.load(select=prev if p == prev.parent else None)

    def handle(self, act):
        if act == B:
            if self.cwd.parent != self.cwd:
                prev = self.cwd
                self.cwd = self.cwd.parent
                self.load(select=prev)
            else:
                self.app.pop()
            return
        super().handle(act)

    def pick_here(self):
        self.finish(self.cwd)

    def finish(self, p):
        self.app.pop()
        self.on_pick(str(p))

    def new_folder(self, _i=None):
        def make(name):
            name = re.sub(r'[/\\\x00]', "_", name).strip()
            try:
                (self.cwd / name).mkdir(parents=True, exist_ok=True)
                self.cwd = self.cwd / name
                self.load()
                self.app.toast(f"Ordner angelegt: {name}", OK)
            except OSError as e:
                self.app.message("Fehler", str(e), ERR)
        self.app.push(KeyboardScreen(self.app, f"Neuer Ordner in {self.cwd}", make))


if __name__ == "__main__":
    try:
        App().run()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
