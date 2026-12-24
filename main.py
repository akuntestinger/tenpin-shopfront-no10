#!/usr/bin/env python3
"""TENPIN No. 10 — a bowling-pin shopfront, drawn procedurally.

Python standard library only (no PIL). Renders one portrait 600x800 PNG:
a giant symmetrical bowling pin standing on pavement as a shop, with a
big TENPIN sign across its widest body, two round windows, and a red
central door numbered 10. Supersampled 3x and box-downsampled for
anti-aliasing; PNG written manually with zlib + struct.

Output: $MAKEFUN_OUTPUT_DIR/entry.png if set, else /output/entry.png.
Deterministic, no network.
"""

import math
import os
import struct
import zlib

W, H = 600, 800
SS = 3  # supersampling factor
SW, SH = W * SS, H * SS

# Palette: deep teal ground, cream pin, bowling red, mustard pavement.
TEAL_DARK = (9, 47, 54)
TEAL = (13, 66, 72)
TEAL_HALO = (20, 88, 94)
CREAM = (255, 243, 214)
CREAM_SHADE = (240, 219, 178)
RED = (215, 38, 61)
RED_DARK = (168, 24, 46)
INK = (23, 32, 38)
MUSTARD = (233, 180, 76)
MUSTARD_DARK = (201, 143, 46)
GLASS = (127, 200, 210)
GLASS_LIGHT = (196, 238, 240)
GOLD = (245, 197, 66)


class Canvas:
    def __init__(self):
        self.px = bytearray(SW * SH * 3)

    def _span(self, y, x0, x1, color):
        if y < 0 or y >= SH:
            return
        x0 = max(0, x0)
        x1 = min(SW - 1, x1)
        if x1 < x0:
            return
        i = (y * SW + x0) * 3
        n = x1 - x0 + 1
        self.px[i:i + n * 3] = bytes(color) * n

    def fill_all(self, color):
        self.px[:] = bytes(color) * (SW * SH)

    def v_gradient(self, top, bottom, y0=0, y1=H):
        for yy in range(int(y0 * SS), int(y1 * SS)):
            t = (yy / SS - y0) / max(1.0, (y1 - y0))
            c = tuple(round(top[k] + (bottom[k] - top[k]) * t) for k in range(3))
            self._span(yy, 0, SW - 1, c)

    def rect(self, x0, y0, x1, y1, color):
        for yy in range(round(y0 * SS), round(y1 * SS) + 1):
            self._span(yy, round(x0 * SS), round(x1 * SS), color)

    def polygon(self, pts, color):
        """Scanline polygon fill. pts in final-image coordinates."""
        sp = [(x * SS, y * SS) for x, y in pts]
        ys = [p[1] for p in sp]
        y_lo = max(0, int(math.floor(min(ys))))
        y_hi = min(SH - 1, int(math.ceil(max(ys))))
        n = len(sp)
        for yy in range(y_lo, y_hi + 1):
            yc = yy + 0.5
            xs = []
            for i in range(n):
                x_a, y_a = sp[i]
                x_b, y_b = sp[(i + 1) % n]
                if (y_a <= yc < y_b) or (y_b <= yc < y_a):
                    xs.append(x_a + (yc - y_a) * (x_b - x_a) / (y_b - y_a))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self._span(yy, int(math.ceil(xs[i])), int(math.floor(xs[i + 1])), color)

    def ellipse(self, cx, cy, rx, ry, color):
        y_lo = max(0, int(math.floor((cy - ry) * SS)))
        y_hi = min(SH - 1, int(math.ceil((cy + ry) * SS)))
        for yy in range(y_lo, y_hi + 1):
            dy = (yy / SS + 0.5 / SS - cy) / ry
            if abs(dy) >= 1.0:
                continue
            dx = rx * math.sqrt(1.0 - dy * dy)
            self._span(yy, round((cx - dx) * SS), round((cx + dx) * SS), color)

    def circle(self, cx, cy, r, color):
        self.ellipse(cx, cy, r, r, color)

    def thick_line(self, x0, y0, x1, y1, width, color):
        """Capsule: rectangle body plus round caps."""
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / length * width / 2.0, dx / length * width / 2.0
        self.polygon([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny),
                      (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], color)
        self.circle(x0, y0, width / 2.0, color)
        self.circle(x1, y1, width / 2.0, color)

    def polyline(self, pts, width, color):
        for i in range(len(pts) - 1):
            self.thick_line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                            width, color)


def smooth_profile(profile, samples_per_seg=14):
    """Catmull-Rom through (y, half_width) points -> dense [(y, hw)]."""
    pts = [profile[0]] + list(profile) + [profile[-1]]
    out = []
    for i in range(1, len(pts) - 2):
        p0, p1, p2, p3 = pts[i - 1], pts[i], pts[i + 1], pts[i + 2]
        for s in range(samples_per_seg):
            t = s / samples_per_seg
            t2, t3 = t * t, t * t * t
            y = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t +
                       (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 +
                       (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
            hw = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t +
                        (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 +
                        (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            out.append((y, max(0.0, hw)))
    out.append(profile[-1])
    return out


# Bowling-pin silhouette: (y, half-width), top to flat base.
PIN_PROFILE = [
    (46, 2), (56, 40), (76, 68), (106, 86), (140, 90), (172, 80),
    (200, 62), (226, 55), (252, 58), (286, 82), (330, 128), (380, 166),
    (432, 192), (486, 202), (546, 196), (606, 184), (654, 174),
    (678, 170),
]
CX = 300.0


def pin_polygon(inset=0.0, top_drop=0.0, base_lift=0.0):
    prof = smooth_profile(PIN_PROFILE)
    right = [(CX + max(0.0, hw - inset), y + (top_drop if i == 0 else 0))
             for i, (y, hw) in enumerate(prof)]
    left = [(CX - max(0.0, hw - inset), y) for y, hw in reversed(prof)]
    poly = right + left
    if base_lift:
        poly = [(x, min(y, 678 - base_lift)) for x, y in poly]
    return poly


def half_width_at(y):
    prof = PIN_PROFILE
    for i in range(len(prof) - 1):
        y0, h0 = prof[i]
        y1, h1 = prof[i + 1]
        if y0 <= y <= y1:
            return h0 + (h1 - h0) * (y - y0) / (y1 - y0)
    return prof[-1][1]


# --- Letter / digit glyphs: polylines in a unit box (x right, y down). ---
def arc(cx, cy, rx, ry, a0, a1, n=16):
    return [(cx + rx * math.cos(a0 + (a1 - a0) * i / n),
             cy + ry * math.sin(a0 + (a1 - a0) * i / n)) for i in range(n + 1)]


GLYPHS = {
    "T": [[(0.02, 0.02), (0.98, 0.02)], [(0.5, 0.02), (0.5, 0.98)]],
    "E": [[(0.95, 0.02), (0.08, 0.02), (0.08, 0.98), (0.95, 0.98)],
          [(0.08, 0.5), (0.78, 0.5)]],
    "N": [[(0.08, 0.98), (0.08, 0.02), (0.92, 0.98), (0.92, 0.02)]],
    "P": [[(0.1, 0.98), (0.1, 0.02), (0.58, 0.02)] +
          arc(0.58, 0.27, 0.34, 0.25, -math.pi / 2, math.pi / 2) +
          [(0.1, 0.52)]],
    "I": [[(0.15, 0.02), (0.85, 0.02)], [(0.5, 0.02), (0.5, 0.98)],
          [(0.15, 0.98), (0.85, 0.98)]],
    "1": [[(0.22, 0.28), (0.55, 0.02), (0.55, 0.98)],
          [(0.2, 0.98), (0.88, 0.98)]],
}


def draw_text(cv, text, cx, cy, glyph_w, glyph_h, spacing, stroke, color):
    total = len(text) * glyph_w + (len(text) - 1) * spacing
    x = cx - total / 2.0
    y = cy - glyph_h / 2.0
    for ch in text:
        if ch == "0":
            cv.ellipse(x + glyph_w / 2, cy, glyph_w * 0.46, glyph_h * 0.5, color)
            cv.ellipse(x + glyph_w / 2, cy,
                       glyph_w * 0.48 - stroke * 0.82,
                       glyph_h * 0.5 - stroke * 0.82, RED)
        else:
            for line in GLYPHS[ch]:
                pts = [(x + gx * glyph_w, y + gy * glyph_h) for gx, gy in line]
                cv.polyline(pts, stroke, color)
        x += glyph_w + spacing


def draw():
    cv = Canvas()

    # Background: deep teal gradient with a soft halo behind the pin.
    cv.v_gradient(TEAL, TEAL_DARK)
    cv.circle(CX, 372, 272, TEAL_HALO)

    # Pavement with perspective slab joints.
    cv.rect(0, 668, W, H, MUSTARD)
    cv.rect(0, 668, W, 676, MUSTARD_DARK)
    for x_top, x_bot in [(-40, -190), (110, -30), (300, 300), (490, 630), (640, 790)]:
        cv.thick_line(x_top, 676, x_bot, H, 5, MUSTARD_DARK)
    cv.rect(0, 730, W, 734, MUSTARD_DARK)

    # Ground shadow.
    cv.ellipse(CX, 690, 238, 27, MUSTARD_DARK)

    # The pin building: dark outline, cream body, gentle side shading.
    cv.polygon(pin_polygon(), INK)
    cv.polygon(pin_polygon(inset=7, top_drop=6, base_lift=7), CREAM)

    # Two red neck stripes, clipped to the pin's width at that height.
    for y0, y1 in [(212, 230), (240, 258)]:
        hw0 = half_width_at(y0) - 8
        hw1 = half_width_at(y1) - 8
        cv.polygon([(CX - hw0, y0), (CX + hw0, y0),
                    (CX + hw1, y1), (CX - hw1, y1)], RED)

    # Round windows flanking the door.
    for wx in (184, 416):
        cv.circle(wx, 592, 50, INK)
        cv.circle(wx, 592, 42, GLASS)
        cv.thick_line(wx, 552, wx, 632, 7, INK)
        cv.thick_line(wx - 40, 592, wx + 40, 592, 7, INK)
        cv.thick_line(wx - 26, 618, wx + 4, 566, 11, GLASS_LIGHT)

    # Red central door with arched top, dark frame, gold knob.
    door_w, door_top, door_base = 128, 524, 678
    for grow, col in [(9, INK), (0, RED)]:
        hw = door_w / 2 + grow
        top = door_top - grow
        pts = [(CX - hw, door_base), (CX - hw, top + hw)]
        pts += [(CX + hw * math.cos(a), top + hw + hw * math.sin(a))
                for a in [math.pi + i * math.pi / 24 for i in range(25)]]
        pts += [(CX + hw, door_base)]
        cv.polygon(pts, col)
    cv.circle(CX + 48, 650, 8, GOLD)

    # Door number, very large and white.
    draw_text(cv, "10", CX, 588, 54, 80, 10, 16, CREAM)

    # Sign ribbon across the widest body: red board, cream TENPIN.
    sign_y0, sign_y1 = 398, 494
    cv.polygon([(58, sign_y0 + 14), (88, sign_y0), (512, sign_y0),
                (542, sign_y0 + 14), (542, sign_y1 - 14), (512, sign_y1),
                (88, sign_y1), (58, sign_y1 - 14)], INK)
    cv.polygon([(66, sign_y0 + 15), (92, sign_y0 + 8), (508, sign_y0 + 8),
                (534, sign_y0 + 15), (534, sign_y1 - 15), (508, sign_y1 - 8),
                (92, sign_y1 - 8), (66, sign_y1 - 15)], RED)
    draw_text(cv, "TENPIN", CX, (sign_y0 + sign_y1) / 2,
              58, 66, 13, 14, CREAM)

    # Doorstep.
    cv.polygon([(CX - 84, 678), (CX + 84, 678), (CX + 100, 696),
                (CX - 100, 696)], INK)
    cv.polygon([(CX - 78, 680), (CX + 78, 680), (CX + 92, 693),
                (CX - 92, 693)], (250, 226, 170))

    return cv


def downsample(cv):
    """Box-downsample the supersampled canvas to W x H RGB bytes."""
    src = cv.px
    out = bytearray(W * H * 3)
    area = SS * SS
    for oy in range(H):
        for ox in range(W):
            r = g = b = 0
            base = ((oy * SS) * SW + ox * SS) * 3
            for dy in range(SS):
                i = base + dy * SW * 3
                for dx in range(SS):
                    j = i + dx * 3
                    r += src[j]
                    g += src[j + 1]
                    b += src[j + 2]
            o = (oy * W + ox) * 3
            out[o] = r // area
            out[o + 1] = g // area
            out[o + 2] = b // area
    return bytes(out)


def write_png(path, rgb):
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + rgb[y * W * 3:(y + 1) * W * 3] for y in range(H))
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "entry.png")
    write_png(out_path, downsample(draw()))
    os.chmod(out_path, 0o644)
    print("wrote %s (%dx%d)" % (out_path, W, H))


if __name__ == "__main__":
    main()
