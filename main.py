#!/usr/bin/env python3
"""Loaf Achieved: a flour-dusted kitchen robot hoists its first sourdough.

Pure-stdlib procedural illustration. Everything is drawn with span fills on a
2048x2048 supersampled canvas, box-downscaled to 1024x1024 and encoded as
PNG with zlib. Deterministic: the only randomness is a fixed-seed LCG used
for flour specks and crumbs.
"""

import math
import os
import struct
import sys
import zlib

S = 2                 # supersample factor; design space is 1024x1024
W = H = 1024 * S
OUT = 1024


def rgb(hexstr):
    return (int(hexstr[0:2], 16), int(hexstr[2:4], 16), int(hexstr[4:6], 16))


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t + 0.5) for i in range(3))


def shade(c, f):
    return tuple(max(0, min(255, int(v * f + 0.5))) for v in c)


class Canvas:
    def __init__(self):
        self.buf = bytearray(W * H * 4)

    def span(self, x0, x1, y, color):
        if y < 0 or y >= H:
            return
        x0 = max(0, x0)
        x1 = min(W - 1, x1)
        if x1 < x0:
            return
        i = (y * W + x0) * 4
        n = x1 - x0 + 1
        self.buf[i:i + n * 4] = bytes((color[0], color[1], color[2], 255)) * n

    def span_alpha(self, x0, x1, y, color, alpha):
        if y < 0 or y >= H or alpha <= 0:
            return
        x0 = max(0, x0)
        x1 = min(W - 1, x1)
        if x1 < x0:
            return
        buf = self.buf
        ia = 255 - alpha
        r, g, b = color
        i = (y * W + x0) * 4
        for _ in range(x0, x1 + 1):
            buf[i] = (r * alpha + buf[i] * ia) // 255
            buf[i + 1] = (g * alpha + buf[i + 1] * ia) // 255
            buf[i + 2] = (b * alpha + buf[i + 2] * ia) // 255
            i += 4

    def vgrad(self, x0, y0, x1, y1, top, bottom):
        X0, X1 = int(x0 * S), int(x1 * S)
        Y0, Y1 = int(y0 * S), int(y1 * S)
        for y in range(Y0, Y1 + 1):
            t = (y - Y0) / max(1, Y1 - Y0)
            self.span(X0, X1, y, mix(top, bottom, t))

    def ellipse(self, cx, cy, rx, ry, color, alpha=255, clip=None):
        CX, CY, RX, RY = cx * S, cy * S, rx * S, ry * S
        y0, y1 = int(CY - RY), int(CY + RY)
        for y in range(y0, y1 + 1):
            dy = (y + 0.5 - CY) / RY
            if dy * dy >= 1.0:
                continue
            dx = RX * math.sqrt(1.0 - dy * dy)
            xa, xb = int(CX - dx), int(CX + dx)
            if clip is not None:
                if y < clip[1] * S or y > clip[3] * S:
                    continue
                xa = max(xa, int(clip[0] * S))
                xb = min(xb, int(clip[2] * S))
            if alpha == 255:
                self.span(xa, xb, y, color)
            else:
                self.span_alpha(xa, xb, y, color, alpha)

    def circle(self, cx, cy, r, color, alpha=255):
        self.ellipse(cx, cy, r, r, color, alpha)

    def polygon(self, pts, color, alpha=255):
        P = [(x * S, y * S) for x, y in pts]
        ys = [p[1] for p in P]
        y0, y1 = int(min(ys)), int(max(ys))
        n = len(P)
        edges = []
        for i in range(n):
            x1, y1e = P[i]
            x2, y2e = P[(i + 1) % n]
            if y1e != y2e:
                edges.append((x1, y1e, x2, y2e))
        for y in range(y0, y1 + 1):
            yc = y + 0.5
            xs = []
            for x1, y1e, x2, y2e in edges:
                if (y1e <= yc < y2e) or (y2e <= yc < y1e):
                    xs.append(x1 + (yc - y1e) * (x2 - x1) / (y2e - y1e))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                if alpha == 255:
                    self.span(int(xs[i]), int(xs[i + 1]), y, color)
                else:
                    self.span_alpha(int(xs[i]), int(xs[i + 1]), y, color, alpha)

    def rrect(self, x0, y0, x1, y1, r, color, alpha=255):
        pts = []
        for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0),
                           (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
            for k in range(9):
                a = math.radians(a0 + k * 11.25)
                pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        self.polygon(pts, color, alpha)

    def thick_line(self, pts, width, color, alpha=255):
        r = width / 2.0
        for i in range(len(pts) - 1):
            x1, y1 = pts[i]
            x2, y2 = pts[i + 1]
            dist = math.hypot(x2 - x1, y2 - y1)
            steps = max(1, int(dist / max(1.0, r * 0.6)))
            for k in range(steps + 1):
                t = k / steps
                self.circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, r, color, alpha)

    def soft_ellipse(self, cx, cy, rx, ry, color, alpha):
        for k in range(6, 0, -1):
            f = k / 6.0
            self.ellipse(cx, cy, rx * f, ry * f, color, int(alpha * (1.15 - f)))


def bez(p0, p1, p2, p3, n=24):
    pts = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        pts.append((
            u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0],
            u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1],
        ))
    return pts


def rot(pts, cx, cy, deg):
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    return [(cx + (x - cx) * ca - (y - cy) * sa,
             cy + (x - cx) * sa + (y - cy) * ca) for x, y in pts]


class LCG:
    def __init__(self, seed):
        self.state = seed

    def next(self):
        self.state = (self.state * 1103515245 + 12345) & 0x7FFFFFFF
        return self.state / 0x7FFFFFFF

    def range(self, lo, hi):
        return lo + self.next() * (hi - lo)


# Stroke glyphs in a 0..1 box (y down), only the letters the caption needs.
GLYPHS = {
    'L': [[(0.15, 0), (0.15, 1), (0.85, 1)]],
    'O': [[(0.5, 0), (0.85, 0.12), (0.95, 0.5), (0.85, 0.88), (0.5, 1),
           (0.15, 0.88), (0.05, 0.5), (0.15, 0.12), (0.5, 0)]],
    'A': [[(0.05, 1), (0.5, 0), (0.95, 1)], [(0.28, 0.62), (0.72, 0.62)]],
    'F': [[(0.85, 0), (0.15, 0), (0.15, 1)], [(0.15, 0.48), (0.7, 0.48)]],
    'C': [[(0.9, 0.18), (0.55, 0), (0.2, 0.18), (0.08, 0.5), (0.2, 0.82),
           (0.55, 1), (0.9, 0.82)]],
    'H': [[(0.15, 0), (0.15, 1)], [(0.85, 0), (0.85, 1)],
          [(0.15, 0.5), (0.85, 0.5)]],
    'I': [[(0.5, 0), (0.5, 1)], [(0.2, 0), (0.8, 0)], [(0.2, 1), (0.8, 1)]],
    'E': [[(0.85, 0), (0.15, 0), (0.15, 1), (0.85, 1)],
          [(0.15, 0.5), (0.68, 0.5)]],
    'V': [[(0.05, 0), (0.5, 1), (0.95, 0)]],
    'D': [[(0.15, 0), (0.15, 1)], [(0.15, 0), (0.6, 0.05), (0.92, 0.5),
                                  (0.6, 0.95), (0.15, 1)]],
    '!': [[(0.5, 0), (0.5, 0.68)]],
    ' ': [],
}


def draw_text(cv, text, cx, cy, height, color, width):
    adv = height * 0.72
    total = adv * len(text) - height * 0.22
    x = cx - total / 2.0
    for ch in text:
        for stroke in GLYPHS[ch]:
            pts = [(x + px * height * 0.5, cy - height / 2.0 + py * height)
                   for px, py in stroke]
            cv.thick_line(pts, width, color)
        if ch == '!':
            cv.circle(x + height * 0.25, cy + height * 0.42, width * 0.62, color)
        x += adv


def draw():
    cv = Canvas()
    rng = LCG(20261217)

    # ---- warm kitchen wall ---------------------------------------------
    cv.vgrad(0, 0, 1024, 1024, rgb('f9e7c8'), rgb('eec493'))
    # arched window, left, with daylight
    cv.rrect(56, 84, 300, 520, 110, rgb('b5763f'))
    cv.rrect(72, 100, 284, 504, 96, rgb('fdf3d8'))
    cv.vgrad(72, 100, 284, 504, rgb('fff8e2'), rgb('f6d9a0'))
    cv.rrect(72, 100, 284, 504, 96, rgb('000000'), alpha=0)
    cv.polygon([(168, 104), (188, 104), (188, 500), (168, 500)], rgb('c98a4e'))
    cv.polygon([(76, 292), (280, 292), (280, 312), (76, 312)], rgb('c98a4e'))
    cv.circle(128, 196, 34, rgb('ffd970'))          # low sun
    cv.soft_ellipse(128, 196, 84, 84, rgb('ffe9a8'), 60)
    for hx, hy, hr in ((104, 468, 48), (196, 486, 60), (262, 462, 40)):
        cv.ellipse(hx, hy, hr, hr, rgb('a8c686'), clip=(74, 102, 282, 502))
    cv.ellipse(150, 500, 90, 26, rgb('8fb573'), clip=(74, 102, 282, 502))
    # shelf with jars, right
    cv.rrect(726, 238, 976, 256, 6, rgb('a96f3c'))
    cv.rrect(726, 238, 976, 246, 4, rgb('c98a4e'))
    for jx, jw, jh, jc in ((744, 52, 86, 'e8b04b'), (810, 44, 66, 'c95d4e'),
                           (868, 58, 96, '7fae8e'), (940, 40, 58, 'e8dcc0')):
        cv.rrect(jx, 238 - jh, jx + jw, 238, 10, rgb(jc))
        cv.rrect(jx + 4, 238 - jh - 12, jx + jw - 4, 238 - jh + 4, 5, rgb('8a5a30'))
        cv.rrect(jx + 8, 238 - jh + 16, jx + 18, 226, 5, rgb('ffffff'), alpha=70)
    # hanging plant
    cv.thick_line([(884, 0), (884, 66)], 5, rgb('8a5a30'))
    cv.polygon([(846, 66), (922, 66), (906, 118), (862, 118)], rgb('c95d4e'))
    for px, py, pr in ((852, 62, 22), (884, 48, 26), (916, 62, 22),
                       (838, 84, 16), (930, 84, 16)):
        cv.circle(px, py, pr, rgb('6d9c5f'))
    # pendant lamp glow, top centre-right
    cv.thick_line([(640, 0), (640, 58)], 5, rgb('7a4e28'))
    cv.polygon([(596, 108), (684, 108), (656, 58), (624, 58)], rgb('d96f4e'))
    cv.circle(640, 116, 17, rgb('ffe6a3'))
    cv.soft_ellipse(640, 150, 210, 150, rgb('ffdf9e'), 46)
    # bunting across the top
    bunt = ['e2725b', 'e8b04b', '7fae8e', 'e8dcc0', 'c95d4e']
    rope = bez((300, 26), (470, 84), (700, 84), (880, 20), 40)
    cv.thick_line(rope, 4, rgb('a9764a'))
    for i in range(9):
        bx, by = rope[3 + i * 4]
        cv.polygon([(bx - 21, by), (bx + 21, by + 2), (bx, by + 46)],
                   rgb(bunt[i % len(bunt)]))

    # ---- counter ---------------------------------------------------------
    cv.vgrad(0, 742, 1024, 1024, rgb('b57a42'), rgb('8a5a30'))
    cv.polygon([(0, 742), (1024, 742), (1024, 776), (0, 776)], rgb('c98a4e'))
    cv.polygon([(0, 742), (1024, 742), (1024, 752), (0, 752)], rgb('e0aa68'))
    for gy in (812, 884, 956):
        cv.polygon([(0, gy), (1024, gy), (1024, gy + 5), (0, gy + 5)],
                   rgb('7a4e28'), alpha=120)
    for gx in (150, 430, 700, 920):
        cv.polygon([(gx, 776), (gx + 5, 776), (gx + 5, 1024), (gx, 1024)],
                   rgb('7a4e28'), alpha=70)

    # soft shadow under the robot
    cv.soft_ellipse(512, 762, 300, 42, rgb('5e3c1e'), 130)

    # ---- tipped flour bag + spill, left ---------------------------------
    bag = rot([(96, 640), (238, 640), (252, 742), (84, 742)], 168, 700, -14)
    cv.polygon(bag, rgb('e8dcc0'))
    cv.polygon(rot([(96, 640), (238, 640), (242, 672), (92, 672)], 168, 700, -14),
               rgb('d9c9a8'))
    cv.ellipse(168, 706, 34, 26, rgb('c95d4e'))
    cv.thick_line([(168, 724), (168, 692)], 6, rgb('fdf3d8'))
    for wy in (700, 710, 720):
        cv.thick_line([(168, wy), (154, wy - 10)], 5, rgb('fdf3d8'))
        cv.thick_line([(168, wy), (182, wy - 10)], 5, rgb('fdf3d8'))
    cv.ellipse(232, 668, 26, 15, rgb('ffffff'), alpha=220)
    cv.ellipse(292, 748, 96, 20, rgb('fffaf0'))
    cv.ellipse(262, 738, 58, 16, rgb('ffffff'))
    cv.ellipse(338, 754, 44, 12, rgb('fdf3e0'))
    cv.thick_line([(330, 716), (392, 744)], 13, rgb('a96f3c'))   # scoop handle
    cv.ellipse(322, 712, 30, 17, rgb('d9c9a8'))
    cv.ellipse(322, 706, 24, 12, rgb('ffffff'))

    # rolling pin + bowl, right
    cv.thick_line([(742, 726), (948, 700)], 34, rgb('e0aa68'))
    cv.thick_line([(742, 726), (948, 700)], 12, rgb('c98a4e'))
    cv.circle(742, 726, 13, rgb('8a5a30'))
    cv.circle(948, 700, 13, rgb('8a5a30'))
    bowl = bez((806, 646), (812, 716), (918, 716), (924, 646), 20)
    cv.polygon(bowl + [(924, 646), (806, 646)], rgb('7fae8e'))
    cv.ellipse(865, 646, 59, 13, rgb('5f8a6e'))
    cv.ellipse(865, 642, 46, 9, rgb('fff6e6'))

    # ---- robot -----------------------------------------------------------
    # feet and legs
    for fx in (440, 584):
        cv.rrect(fx - 16, 690, fx + 16, 738, 12, rgb('5b7d8a'))
        cv.rrect(fx - 46, 728, fx + 46, 758, 15, rgb('46636f'))
        cv.rrect(fx - 46, 728, fx + 46, 740, 6, rgb('5b7d8a'))
    # arms raised in a V (behind body top, hands under the board)
    cv.thick_line([(404, 596), (318, 452), (298, 330)], 52, rgb('6f97a5'))
    cv.thick_line([(620, 596), (708, 442), (740, 318)], 52, rgb('6f97a5'))
    cv.thick_line([(404, 596), (318, 452), (298, 330)], 20, rgb('8fb4c0'))
    cv.thick_line([(620, 596), (708, 442), (740, 318)], 20, rgb('8fb4c0'))
    # body: enamel capsule
    body = (bez((392, 556), (392, 472), (452, 442), (512, 442), 16) +
            bez((512, 442), (572, 442), (632, 472), (632, 556), 16) +
            bez((632, 556), (632, 672), (580, 716), (512, 716), 16) +
            bez((512, 716), (444, 716), (392, 672), (392, 556), 16))
    cv.polygon(body, rgb('7fb3b0'))
    cv.polygon(bez((420, 540), (428, 486), (470, 462), (500, 460), 12) +
               bez((500, 460), (452, 492), (440, 588), (446, 652), 12) +
               bez((446, 652), (420, 614), (416, 584), (420, 540), 8),
               rgb('9cc8c4'))
    # belly dial + buttons
    cv.circle(512, 492, 30, rgb('46636f'))
    cv.circle(512, 492, 23, rgb('fdf3d8'))
    cv.thick_line([(512, 492), (526, 478)], 6, rgb('c95d4e'))
    cv.circle(512, 492, 5, rgb('46636f'))
    for bx, bc in ((478, 'e2725b'), (512, 0), (546, 'e8b04b')):
        if bc:
            cv.circle(bx, 538, 11, rgb(bc))
    # apron, flour-dusted
    apron = (bez((442, 556), (470, 532), (554, 532), (582, 556), 12) +
             bez((582, 556), (592, 628), (576, 686), (548, 702), 12) +
             bez((548, 702), (524, 712), (500, 712), (476, 702), 8) +
             bez((476, 702), (448, 686), (432, 628), (442, 556), 12))
    cv.polygon(apron, rgb('fdf6e9'))
    cv.polygon(bez((442, 556), (470, 532), (554, 532), (582, 556), 12) +
               [(582, 576), (442, 576)], rgb('f3e2c8'))
    cv.rrect(474, 628, 550, 684, 12, rgb('f3e2c8'))
    cv.rrect(474, 628, 550, 644, 8, rgb('e8d0ac'))
    cv.thick_line([(452, 564), (404, 536)], 13, rgb('e8d0ac'))   # apron ties
    cv.thick_line([(572, 564), (620, 536)], 13, rgb('e8d0ac'))
    # flour smears on apron
    for sx, sy, sr in ((486, 600, 30), (540, 626, 22), (500, 662, 18),
                       (556, 582, 14), (462, 640, 16)):
        cv.ellipse(sx, sy, sr, sr * 0.62, rgb('ffffff'), alpha=205)
    cv.thick_line([(478, 612), (522, 598)], 15, rgb('ffffff'), alpha=170)

    # neck + head (tilted with pride)
    cv.rrect(486, 424, 538, 456, 10, rgb('5b7d8a'))
    head = []
    for cx, cy, a0 in ((606, 314, -90), (606, 398, 0), (418, 398, 90),
                       (418, 314, 180)):
        for k in range(10):
            a = math.radians(a0 + k * 10)
            head.append((cx + 62 * math.cos(a), cy + 62 * math.sin(a)))
    head = rot(head, 512, 356, -4)
    cv.polygon(head, rgb('8fb4c0'))
    face = []
    for cx, cy, a0 in ((582, 328, -90), (582, 386, 0), (442, 386, 90),
                       (442, 328, 180)):
        for k in range(10):
            a = math.radians(a0 + k * 10)
            face.append((cx + 44 * math.cos(a), cy + 44 * math.sin(a)))
    face = rot(face, 512, 356, -4)
    cv.polygon(face, rgb('2e3d47'))
    # ear dials
    for ex in (368, 656):
        cv.circle(ex, 358, 30, rgb('d96f4e'))
        cv.circle(ex, 358, 19, rgb('e8b04b'))
        cv.circle(ex, 358, 8, rgb('b5763f'))
    # antenna angled out to the left, flour puff on its ball
    cv.thick_line([(452, 262), (404, 206)], 11, rgb('5b7d8a'))
    cv.circle(398, 198, 19, rgb('e2725b'))
    cv.circle(392, 192, 7, rgb('f2a18e'))
    cv.ellipse(386, 176, 30, 15, rgb('ffffff'), alpha=220)
    cv.ellipse(418, 168, 20, 11, rgb('ffffff'), alpha=190)
    # flour dusting on the head dome
    for sx, sy, sr in ((452, 274, 34), (512, 258, 40), (580, 276, 28),
                       (430, 302, 20)):
        cv.ellipse(sx, sy, sr, sr * 0.5, rgb('ffffff'), alpha=215)
    # eyes: left round and glowing, right squinting with pride
    cv.soft_ellipse(470, 352, 40, 40, rgb('ffca66'), 90)
    cv.ellipse(470, 352, 21, 27, rgb('ffd970'))
    cv.circle(477, 342, 8, rgb('fff6da'))
    cv.thick_line(bez((532, 358), (548, 338), (572, 338), (590, 356), 14),
                  13, rgb('ffd970'))
    cv.soft_ellipse(561, 350, 42, 26, rgb('ffca66'), 70)
    # proud little smile + rosy cheeks (one flour-smudged)
    cv.thick_line(bez((492, 394), (506, 408), (528, 408), (540, 392), 12),
                  9, rgb('ffd970'))
    cv.ellipse(438, 386, 22, 13, rgb('f2a18e'), alpha=200)
    cv.ellipse(592, 382, 22, 13, rgb('ffffff'), alpha=215)
    cv.ellipse(584, 376, 12, 7, rgb('f2a18e'), alpha=150)

    # ---- board + lopsided loaf, hoisted high ----------------------------
    board = rot([(238, 292), (800, 292), (800, 324), (238, 324)], 512, 308, -7)
    cv.polygon([(x, y + 14) for x, y in board], rgb('8a5a30'))
    cv.polygon(board, rgb('c98a4e'))
    cv.polygon(rot([(238, 292), (800, 292), (800, 302), (238, 302)], 512, 308, -7),
               rgb('e0aa68'))
    for gy in (306, 316):
        cv.polygon(rot([(252, gy), (786, gy), (786, gy + 3), (252, gy + 3)],
                       512, 308, -7), rgb('a96f3c'), alpha=160)
    # mitten hands gripping the board underside
    for hx, hy in ((300, 330), (738, 276)):
        cv.ellipse(hx, hy, 34, 26, rgb('46636f'))
        cv.ellipse(hx - 8, hy - 8, 20, 13, rgb('5b7d8a'))
        cv.ellipse(hx + 4, hy - 14, 16, 8, rgb('ffffff'), alpha=200)
    # the loaf: a great golden dome sagging to the right, over the edge
    loaf = (bez((356, 272), (352, 188), (430, 122), (540, 114), 18) +
            bez((540, 114), (656, 106), (742, 164), (756, 240), 18) +
            bez((756, 240), (760, 276), (724, 294), (664, 296), 10) +
            bez((664, 296), (560, 302), (440, 298), (356, 272), 10))
    loaf = rot(loaf, 556, 246, -5)
    cv.polygon([(x, y + 10) for x, y in loaf], rgb('a96a34'))
    cv.polygon(loaf, rgb('d99a4e'))
    # crust shading: darker base, toasted crown
    cv.polygon(rot(bez((372, 268), (470, 290), (650, 290), (742, 248), 14) +
                   bez((742, 248), (736, 282), (700, 296), (640, 298), 8) +
                   bez((640, 298), (520, 304), (420, 296), (372, 268), 8),
                   556, 246, -5), rgb('c07f3a'))
    cv.polygon(rot(bez((420, 178), (470, 128), (560, 114), (636, 132), 14) +
                   bez((636, 132), (580, 150), (490, 160), (420, 178), 10),
                   556, 246, -5), rgb('eab468'))
    # sagging drip over the board's right edge
    drip = rot(bez((716, 248), (762, 260), (776, 300), (758, 334), 12) +
               bez((758, 334), (742, 350), (716, 340), (708, 310), 10) +
               bez((708, 310), (704, 278), (706, 260), (716, 248), 8),
               556, 246, -5)
    cv.polygon(drip, rgb('cf8c42'))
    cv.ellipse(742, 340, 17, 12, rgb('e0a558'))
    # scoring slashes, pale and proud
    for sx, sy, ln in ((452, 176, 96), (548, 152, 110), (640, 178, 92)):
        slash = rot(bez((sx - ln / 2, sy + 16), (sx - ln / 6, sy - 14),
                        (sx + ln / 6, sy - 16), (sx + ln / 2, sy + 12), 12),
                    556, 246, -5)
        cv.thick_line(slash, 13, rgb('f6e3bc'))
        cv.thick_line([(x, y + 5) for x, y in slash], 5, rgb('e8cf9e'))
    # flour dusting on the crown
    for sx, sy, sr in ((486, 150, 38), (586, 138, 32), (668, 164, 24)):
        cv.ellipse(sx, sy, sr, sr * 0.42, rgb('fffaf0'), alpha=165)
    # steam curls
    for sx in (470, 580, 672):
        steam = bez((sx, 92), (sx - 20, 64), (sx + 20, 44), (sx - 6, 16), 16)
        cv.thick_line(steam, 9, rgb('ffffff'), alpha=120)

    # flour cloud puffs + falling specks + crumbs
    for px, py, pr, pa in ((252, 420, 44, 120), (806, 420, 50, 110),
                           (330, 300, 34, 100), (724, 250, 30, 90)):
        cv.soft_ellipse(px, py, pr, pr * 0.66, rgb('ffffff'), pa)
    for _ in range(130):
        px = rng.range(180, 860)
        py = rng.range(90, 720)
        pr = rng.range(2.0, 5.5)
        cv.circle(px, py, pr, rgb('ffffff'), alpha=int(rng.range(90, 200)))
    for _ in range(14):
        px = rng.range(770, 880)
        py = rng.range(360, 540)
        cv.circle(px, py, rng.range(3, 7), rgb('c07f3a'))
    # sparkles of triumph
    for sx, sy, sr in ((268, 196, 20), (788, 150, 24), (842, 300, 16),
                       (196, 320, 15)):
        cv.polygon([(sx, sy - sr), (sx + sr * 0.28, sy - sr * 0.28),
                    (sx + sr, sy), (sx + sr * 0.28, sy + sr * 0.28),
                    (sx, sy + sr), (sx - sr * 0.28, sy + sr * 0.28),
                    (sx - sr, sy), (sx - sr * 0.28, sy - sr * 0.28)],
                   rgb('ffd970'))

    # caption on the counter front
    draw_text(cv, 'LOAF ACHIEVED!', 512, 920, 74, rgb('5e3c1e'), 17)
    draw_text(cv, 'LOAF ACHIEVED!', 512, 914, 74, rgb('fdf3d8'), 15)

    # warm vignette
    for k in range(10):
        inset = k * 14
        cv.polygon([(inset, inset), (1024 - inset, inset),
                    (1024 - inset, inset + 16), (inset, inset + 16)],
                   rgb('7a4e28'), alpha=10)
        cv.polygon([(inset, 1008 - inset), (1024 - inset, 1008 - inset),
                    (1024 - inset, 1024 - inset), (inset, 1024 - inset)],
                   rgb('7a4e28'), alpha=10)
    return cv


def downscale(cv):
    """Box-average the 2048 RGBA buffer down to 1024 RGB rows."""
    buf = cv.buf
    rows = []
    for y in range(OUT):
        r0 = (2 * y) * W * 4
        r1 = r0 + W * 4
        row = bytearray(OUT * 3)
        j = 0
        for x in range(OUT):
            i = r0 + x * 8
            k = r1 + x * 8
            row[j] = (buf[i] + buf[i + 4] + buf[k] + buf[k + 4] + 2) >> 2
            row[j + 1] = (buf[i + 1] + buf[i + 5] + buf[k + 1] + buf[k + 5] + 2) >> 2
            row[j + 2] = (buf[i + 2] + buf[i + 6] + buf[k + 2] + buf[k + 6] + 2) >> 2
            j += 3
        rows.append(bytes(row))
    return rows


def png_bytes(rows):
    raw = b''.join(b'\x00' + row for row in rows)

    def chunk(tag, data):
        c = struct.pack('>I', len(data)) + tag + data
        return c + struct.pack('>I', zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack('>IIBBBBB', OUT, OUT, 8, 2, 0, 0, 0)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr) +
            chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))


def main():
    out_dir = sys.argv[1] if len(sys.argv) > 1 else '/output'
    os.makedirs(out_dir, exist_ok=True)
    for name in os.listdir(out_dir):
        path = os.path.join(out_dir, name)
        if os.path.isdir(path):
            for sub in os.listdir(path):
                os.remove(os.path.join(path, sub))
            os.rmdir(path)
        else:
            os.remove(path)
    data = png_bytes(downscale(draw()))
    with open(os.path.join(out_dir, 'entry.png'), 'wb') as fh:
        fh.write(data)


if __name__ == '__main__':
    main()
