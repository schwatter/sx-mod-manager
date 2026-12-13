#!/usr/bin/env python3
"""Erzeugt Icon und Marquee für die Batocera-Ports-Liste.  Benötigt: pip install cairocffi"""
import math
import sys
from pathlib import Path

import cairocffi as cairo
from collections import namedtuple

Ext = namedtuple("Ext", "x_bearing y_bearing width height x_advance y_advance")


def extents(cr, txt):
    return Ext(*cr.text_extents(txt))

OUT = Path(__file__).resolve().parent.parent / "ports" / "images"
FONT = "DejaVu Sans"

RED = ((1.0, 0.30, 0.38), (0.80, 0.06, 0.20))
BLUE = ((0.20, 0.80, 1.0), (0.0, 0.45, 0.86))
GREEN = (0.34, 0.84, 0.55)


def rrect(cr, x, y, w, h, r):
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def glow(cr, x, y, r, rgb, a):
    g = cairo.RadialGradient(x, y, 0, x, y, r)
    g.add_color_stop_rgba(0, *rgb, a)
    g.add_color_stop_rgba(1, *rgb, 0)
    cr.set_source(g)
    cr.arc(x, y, r, 0, 2 * math.pi)
    cr.fill()


def letter(cr, ch, x, baseline, size, cols):
    cr.select_font_face(FONT, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    cr.set_font_size(size)
    ext = extents(cr, ch)
    # Schatten
    cr.move_to(x - ext.x_bearing + 6, baseline + 8)
    cr.text_path(ch)
    cr.set_source_rgba(0, 0, 0, 0.45)
    cr.fill()
    cr.move_to(x - ext.x_bearing, baseline)
    cr.text_path(ch)
    g = cairo.LinearGradient(0, baseline + ext.y_bearing, 0, baseline)
    g.add_color_stop_rgb(0, *cols[0])
    g.add_color_stop_rgb(1, *cols[1])
    cr.set_source(g)
    cr.fill()
    return ext.width


def draw_icon(cr, s):
    """Icon in ein Quadrat der Kantenlänge s zeichnen (Ursprung oben links)."""
    k = s / 512
    rrect(cr, 8 * k, 8 * k, 496 * k, 496 * k, 112 * k)
    cr.save()
    cr.clip_preserve()
    bg = cairo.LinearGradient(0, 0, s, s)
    bg.add_color_stop_rgb(0, 0.13, 0.14, 0.25)
    bg.add_color_stop_rgb(1, 0.04, 0.045, 0.08)
    cr.set_source(bg)
    cr.fill()
    glow(cr, 90 * k, 70 * k, 300 * k, RED[1], 0.35)
    glow(cr, 450 * k, 470 * k, 320 * k, BLUE[1], 0.35)
    # feines Raster
    cr.set_source_rgba(1, 1, 1, 0.035)
    cr.set_line_width(2 * k)
    for i in range(1, 8):
        cr.move_to(i * 64 * k, 0)
        cr.line_to(i * 64 * k, s)
        cr.move_to(0, i * 64 * k)
        cr.line_to(s, i * 64 * k)
    cr.stroke()
    # SX
    size = 250 * k
    cr.select_font_face(FONT, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    cr.set_font_size(size)
    ws, wx = extents(cr, "S").width, extents(cr, "X").width
    gap = 6 * k
    x0 = (s - (ws + gap + wx)) / 2 - 10 * k
    base = 330 * k
    letter(cr, "S", x0, base, size, RED)
    letter(cr, "X", x0 + ws + gap, base, size, BLUE)
    # Balken "Mods"
    for i, w in enumerate((150, 110, 70)):
        y = (374 + i * 30) * k
        rrect(cr, 70 * k, y, w * k, 16 * k, 8 * k)
        cr.set_source_rgba(1, 1, 1, 0.80 - i * 0.22)
        cr.fill()
    cr.restore()
    # Installieren-Abzeichen
    cx, cy, r = 392 * k, 398 * k, 76 * k
    cr.arc(cx, cy + 6 * k, r, 0, 2 * math.pi)
    cr.set_source_rgba(0, 0, 0, 0.45)
    cr.fill()
    cr.arc(cx, cy, r, 0, 2 * math.pi)
    cr.set_source_rgb(0.08, 0.09, 0.15)
    cr.fill_preserve()
    cr.set_source_rgb(*GREEN)
    cr.set_line_width(8 * k)
    cr.stroke()
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    cr.set_line_width(13 * k)
    cr.move_to(cx, cy - 38 * k)
    cr.line_to(cx, cy + 14 * k)
    cr.move_to(cx - 24 * k, cy - 10 * k)
    cr.line_to(cx, cy + 14 * k)
    cr.line_to(cx + 24 * k, cy - 10 * k)
    cr.move_to(cx - 36 * k, cy + 34 * k)
    cr.line_to(cx + 36 * k, cy + 34 * k)
    cr.stroke()
    # Rand
    rrect(cr, 8 * k, 8 * k, 496 * k, 496 * k, 112 * k)
    cr.set_source_rgba(1, 1, 1, 0.10)
    cr.set_line_width(3 * k)
    cr.stroke()


def icon(size=512):
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    draw_icon(cairo.Context(surf), size)
    surf.write_to_png(str(OUT / "sx-mod-manager-icon.png"))


def marquee(w=1200, h=360, tagline="Mods für Switch-Emulatoren auf Batocera",
            name="sx-mod-manager-marquee.png"):
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    cr = cairo.Context(surf)
    isz = 300
    cr.save()
    cr.translate(20, (h - isz) / 2)
    draw_icon(cr, isz)
    cr.restore()
    tx = 360
    cr.select_font_face(FONT, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    size = 112
    cr.set_font_size(size)
    while extents(cr, "SX Mod Manager").width > w - tx - 30:      # passend verkleinern
        size -= 2
        cr.set_font_size(size)
    cr.move_to(tx, 200)
    cr.text_path("SX")
    g = cairo.LinearGradient(tx, 0, tx + 170, 0)
    g.add_color_stop_rgb(0, *RED[0])
    g.add_color_stop_rgb(1, *BLUE[0])
    cr.set_source(g)
    cr.fill()
    cr.move_to(tx + extents(cr, "SX ").x_advance, 200)
    cr.set_source_rgb(0.96, 0.96, 0.98)
    cr.show_text("Mod Manager")
    cr.select_font_face(FONT, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
    cr.set_font_size(38)
    cr.move_to(tx + 4, 262)
    cr.set_source_rgb(0.66, 0.68, 0.78)
    cr.show_text(tagline)
    surf.write_to_png(str(OUT / name))
    return OUT / name


def banner(w=1280, h=400):
    """README-Banner mit eigenem dunklen Hintergrund (lesbar in hellem und dunklem GitHub-Design)."""
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    cr = cairo.Context(surf)
    rrect(cr, 4, 4, w - 8, h - 8, 36)
    cr.save()
    cr.clip_preserve()
    bg = cairo.LinearGradient(0, 0, w, h)
    bg.add_color_stop_rgb(0, 0.13, 0.14, 0.25)
    bg.add_color_stop_rgb(1, 0.04, 0.045, 0.08)
    cr.set_source(bg)
    cr.fill()
    glow(cr, 120, 40, 420, RED[1], 0.30)
    glow(cr, w - 80, h + 40, 480, BLUE[1], 0.30)
    cr.restore()
    rrect(cr, 4, 4, w - 8, h - 8, 36)
    cr.set_source_rgba(1, 1, 1, 0.10)
    cr.set_line_width(2)
    cr.stroke()
    tmp = marquee(tagline="Mods for Switch emulators on Batocera", name="_banner_tmp.png")
    m = cairo.ImageSurface.create_from_png(str(tmp))
    tmp.unlink()
    sc = min((w - 100) / m.get_width(), (h - 60) / m.get_height())
    cr.save()
    cr.translate((w - m.get_width() * sc) / 2, (h - m.get_height() * sc) / 2)
    cr.scale(sc, sc)
    cr.set_source_surface(m, 0, 0)
    cr.paint()
    cr.restore()
    docs = OUT.parent.parent / "docs"
    docs.mkdir(exist_ok=True)
    surf.write_to_png(str(docs / "banner.png"))


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    icon()
    marquee()
    banner()
    print("ok:", *sorted(p.name for p in OUT.iterdir()))
