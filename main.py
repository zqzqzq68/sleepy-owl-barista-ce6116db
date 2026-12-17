#!/usr/bin/env python3
"""Sleepy owl barista pouring a crooked-heart latte.

Pure-stdlib raster painting: shapes are filled scanline by scanline
into an RGB buffer, then encoded as a PNG with zlib. Deterministic.
"""

import math
import os
import struct
import zlib

W = 1024
H = 1024
buf = bytearray(W * H * 3)


def clamp(v):
    return 0 if v < 0 else 255 if v > 255 else int(v)


def mix(a, b, t):
    return tuple(clamp(a[i] + (b[i] - a[i]) * t) for i in range(3))


def put(x, y, color):
    if 0 <= x < W and 0 <= y < H:
        i = (y * W + x) * 3
        buf[i:i + 3] = bytes(color)


def blend(x, y, color, alpha):
    if 0 <= x < W and 0 <= y < H and alpha > 0:
        i = (y * W + x) * 3
        for k in range(3):
            buf[i + k] = clamp(buf[i + k] * (1 - alpha) + color[k] * alpha)


def rect(x0, y0, x1, y1, color):
    x0, x1 = max(0, int(x0)), min(W, int(x1))
    y0, y1 = max(0, int(y0)), min(H, int(y1))
    row = bytes(color) * max(0, x1 - x0)
    for y in range(y0, y1):
        i = (y * W + x0) * 3
        buf[i:i + len(row)] = row


def span(y, xa, xb, color, alpha=1.0):
    xa, xb = max(0, int(xa)), min(W - 1, int(xb))
    if xb < xa or not 0 <= y < H:
        return
    i = (y * W + xa) * 3
    if alpha >= 1.0:
        buf[i:i + (xb - xa + 1) * 3] = bytes(color) * (xb - xa + 1)
    else:
        for x in range(xa, xb + 1):
            blend(x, y, color, alpha)


def ellipse(cx, cy, rx, ry, color, alpha=1.0):
    for y in range(max(0, int(cy - ry)), min(H, int(cy + ry) + 1)):
        dy = (y - cy) / ry
        if abs(dy) >= 1.0:
            continue
        dx = rx * math.sqrt(1.0 - dy * dy)
        span(y, cx - dx, cx + dx, color, alpha)


def circle(cx, cy, r, color, alpha=1.0):
    ellipse(cx, cy, r, r, color, alpha)


def ring(cx, cy, rx, ry, width, color, alpha=1.0, a0=0.0, a1=6.2832):
    if a1 - a0 >= 6.28:
        hw = width / 2
        for y in range(max(0, int(cy - ry - hw)), min(H, int(cy + ry + hw) + 1)):
            dy = (y - cy) / (ry + hw)
            if abs(dy) >= 1.0:
                continue
            outer = (rx + hw) * math.sqrt(1.0 - dy * dy)
            inner_dy = (y - cy) / max(1.0, ry - hw)
            if abs(inner_dy) < 1.0:
                inner = max(0.0, rx - hw) * math.sqrt(1.0 - inner_dy * inner_dy)
                span(y, cx - outer, cx - inner, color, alpha)
                span(y, cx + inner, cx + outer, color, alpha)
            else:
                span(y, cx - outer, cx + outer, color, alpha)
        return
    steps = max(24, int(abs(a1 - a0) * max(rx, ry) / max(2.0, width / 2)))
    for s in range(steps + 1):
        a = a0 + (a1 - a0) * s / steps
        circle(cx + rx * math.cos(a), cy + ry * math.sin(a), width / 2, color, alpha)


def polygon(points, color, alpha=1.0):
    ys = [p[1] for p in points]
    y0, y1 = max(0, int(min(ys))), min(H - 1, int(max(ys)) + 1)
    n = len(points)
    for y in range(y0, y1 + 1):
        nodes = []
        for i in range(n):
            xa, ya = points[i]
            xb, yb = points[(i + 1) % n]
            if (ya <= y < yb) or (yb <= y < ya):
                nodes.append(xa + (y - ya) * (xb - xa) / (yb - ya))
        nodes.sort()
        for j in range(0, len(nodes) - 1, 2):
            span(y, nodes[j], nodes[j + 1], color, alpha)


def thick_line(xa, ya, xb, yb, width, color, alpha=1.0):
    steps = max(2, int(math.hypot(xb - xa, yb - ya) / max(1.5, width / 4)))
    for s in range(steps + 1):
        t = s / steps
        circle(xa + (xb - xa) * t, ya + (yb - ya) * t, width / 2, color, alpha)


def curve(points, width, color, alpha=1.0):
    for i in range(len(points) - 1):
        thick_line(points[i][0], points[i][1],
                   points[i + 1][0], points[i + 1][1], width, color, alpha)


def bezier(p0, p1, p2, p3, width, color, alpha=1.0):
    pts = []
    for s in range(41):
        t = s / 40
        u = 1 - t
        x = u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0]
        y = u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1]
        pts.append((x, y))
    curve(pts, width, color, alpha)


def rounded_rect(x0, y0, x1, y1, r, color, alpha=1.0):
    rect(x0 + r, y0, x1 - r, y1, color) if alpha == 1.0 else None
    if alpha != 1.0:
        for y in range(int(y0), int(y1)):
            for x in range(int(x0 + r), int(x1 - r)):
                blend(x, y, color, alpha)
    rect(x0, y0 + r, x1, y1 - r, color) if alpha == 1.0 else None
    if alpha != 1.0:
        for y in range(int(y0 + r), int(y1 - r)):
            for x in range(int(x0), int(x1)):
                blend(x, y, color, alpha)
    for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r),
                   (x0 + r, y1 - r), (x1 - r, y1 - r)):
        circle(cx, cy, r, color, alpha)


# palette
CREAM = (255, 243, 214)
WALL_TOP = (255, 214, 165)
WALL_BOT = (244, 164, 116)
WOOD = (146, 90, 52)
WOOD_D = (110, 64, 36)
OWL = (146, 104, 72)
OWL_D = (110, 74, 48)
OWL_L = (214, 178, 132)
BELLY = (255, 238, 205)
INK = (58, 38, 28)
TEAL = (43, 122, 120)
TEAL_D = (30, 92, 92)
CORAL = (232, 106, 84)
MILK = (255, 252, 240)
COFFEE = (122, 72, 38)
COFFEE_D = (92, 50, 26)
STEEL = (196, 205, 212)
STEEL_D = (140, 154, 164)
PINK = (244, 164, 150)
GOLD = (250, 196, 84)
LEAF = (96, 150, 88)


def background():
    for y in range(H):
        t = y / H
        rect(0, y, W, y + 1, mix(WALL_TOP, WALL_BOT, t))
    # sunrise window, left
    rounded_rect(56, 84, 356, 430, 90, (255, 236, 190))
    rounded_rect(56, 84, 356, 430, 90, (255, 236, 190))
    ellipse(206, 300, 128, 118, (255, 205, 110))
    circle(206, 318, 62, (255, 224, 140))
    rect(196, 84, 216, 430, WOOD)
    rect(56, 246, 356, 264, WOOD)
    ring(206, 257, 150, 173, 16, WOOD)
    # bunting across the top
    bezier((360, 60), (560, 150), (760, 150), (980, 56), 5, WOOD_D)
    flags = [CORAL, TEAL, GOLD, PINK, LEAF, CORAL, TEAL]
    for i, col in enumerate(flags):
        fx = 420 + i * 82
        fy = 108 - abs(i - 3) * 7
        polygon([(fx, fy), (fx + 54, fy - 4), (fx + 27, fy + 62)], col)
    # hanging lamps
    for lx in (470, 830):
        thick_line(lx, 0, lx, 118, 6, INK)
        polygon([(lx - 58, 176), (lx + 58, 176), (lx + 26, 116), (lx - 26, 116)], TEAL_D)
        circle(lx, 188, 20, (255, 226, 140))
        ellipse(lx, 210, 90, 44, (255, 226, 140), 0.16)
    # shelf with jars, right
    rect(742, 300, 986, 320, WOOD)
    for jx, jc in ((776, CORAL), (842, GOLD), (912, TEAL)):
        rounded_rect(jx - 26, 232, jx + 26, 302, 12, jc)
        rect(jx - 18, 218, jx + 18, 236, WOOD_D)
        ellipse(jx, 268, 15, 20, CREAM, 0.85)
    # chalk menu board
    rounded_rect(700, 356, 972, 520, 18, (62, 76, 72))
    rounded_rect(700, 356, 972, 520, 18, (62, 76, 72))
    ring(836, 438, 136, 82, 10, WOOD)
    for i, ww in enumerate((150, 190, 120)):
        thick_line(836 - ww // 2, 404 + i * 38, 836 + ww // 2, 404 + i * 38,
                   9, CREAM, 0.8)
    # counter
    rect(0, 806, W, H, WOOD)
    rect(0, 806, W, 838, WOOD_D)
    for gx in range(40, W, 128):
        thick_line(gx, 856, gx + 70, 856, 6, WOOD_D, 0.55)
        thick_line(gx + 20, 930, gx + 96, 930, 6, WOOD_D, 0.45)
    ellipse(512, 830, 430, 34, (255, 226, 170), 0.35)


def owl():
    # tail feathers peeking behind the counter
    for dx, ang in ((-120, -0.5), (-70, -0.2), (120, 0.5)):
        polygon([(400 + dx, 760), (430 + dx, 760),
                 (415 + dx + ang * 90, 860)], OWL_D)
    # body
    ellipse(408, 590, 196, 238, OWL)
    ellipse(408, 590, 196, 238, OWL)
    # ruffled feather scallops on the body sides
    for row in range(5):
        for side in (-1, 1):
            cx = 408 + side * (150 - row * 8)
            cy = 470 + row * 62
            ring(cx, cy, 34, 26, 9, OWL_D, 0.55, 0.2, 2.9)
    # belly
    ellipse(408, 660, 128, 158, BELLY)
    for row in range(4):
        for col in range(3):
            ring(352 + col * 56, 590 + row * 54, 24, 18, 7,
                 (226, 192, 146), 0.8, 0.2, 2.9)
    # apron: teal bib over the belly, coral pocket + heart pin
    polygon([(318, 520), (498, 520), (532, 806), (284, 806)], TEAL)
    polygon([(318, 520), (498, 520), (512, 640), (304, 640)], TEAL_D, 0.35)
    thick_line(340, 520, 372, 452, 16, TEAL_D)
    thick_line(476, 520, 444, 452, 16, TEAL_D)
    rounded_rect(366, 690, 450, 772, 16, CORAL)
    thick_line(366, 714, 450, 714, 8, (198, 78, 60))
    heart(408, 612, 30, GOLD)
    # feet on the counter edge
    for fx in (330, 486):
        for toe in (-26, 0, 26):
            thick_line(fx, 812, fx + toe, 838, 13, GOLD)
    # head
    ellipse(408, 342, 178, 158, OWL)
    # ear tufts, one flopped over sleepily
    polygon([(262, 252), (306, 150), (348, 238)], OWL_D)
    polygon([(470, 232), (560, 196), (528, 286)], OWL_D)
    polygon([(492, 244), (552, 214), (524, 272)], OWL)
    # face disc
    ellipse(408, 366, 142, 122, BELLY)
    ellipse(340, 352, 66, 70, CREAM)
    ellipse(476, 352, 66, 70, CREAM)
    # left eye: wide and earnest
    circle(340, 352, 40, (255, 255, 255))
    circle(348, 360, 21, INK)
    circle(355, 352, 7, (255, 255, 255))
    ring(340, 352, 42, 42, 7, OWL_D, 0.8, 3.4, 6.0)
    # right eye: half-shut, heavy lid, lashes drooping
    circle(476, 352, 40, (255, 255, 255))
    circle(484, 366, 18, INK)
    circle(490, 360, 6, (255, 255, 255))
    ellipse(476, 322, 46, 36, OWL_L)
    ellipse(476, 306, 46, 24, BELLY)
    bezier((432, 350), (466, 368), (492, 368), (520, 360), 9, INK)
    for lx in (452, 478, 504):
        thick_line(lx, 362, lx - 4, 380, 6, INK)
    # sleepy brow over the shut eye, raised brow over the open one
    bezier((292, 292), (330, 272), (366, 272), (392, 290), 10, OWL_D)
    bezier((436, 300), (470, 292), (502, 296), (524, 310), 10, OWL_D)
    # beak: small open triangle of concentration
    polygon([(384, 404), (432, 404), (408, 442)], GOLD)
    polygon([(392, 420), (424, 420), (408, 442)], (226, 150, 60))
    # blush
    ellipse(292, 424, 34, 20, PINK, 0.75)
    ellipse(524, 424, 34, 20, PINK, 0.75)
    # stray ruffled feathers on the crown
    bezier((380, 196), (372, 156), (392, 132), (420, 124), 11, OWL_D)
    bezier((428, 192), (440, 152), (466, 138), (492, 146), 11, OWL_D)
    # bow tie at the neck
    polygon([(408, 486), (348, 458), (348, 514)], CORAL)
    polygon([(408, 486), (468, 458), (468, 514)], CORAL)
    circle(408, 486, 17, (198, 78, 60))
    # left wing resting on the counter, holding a cloth
    ellipse(232, 640, 62, 132, OWL_D)
    ellipse(244, 656, 44, 104, OWL)
    rounded_rect(168, 742, 268, 806, 14, CREAM)
    thick_line(168, 764, 268, 764, 7, CORAL)
    thick_line(168, 786, 268, 786, 7, TEAL)


def heart(cx, cy, s, color, lean=0.0):
    # a heart built from two lobes and a tapered body; lean skews it
    circle(cx - s * 0.52 + lean, cy - s * 0.34, s * 0.58, color)
    circle(cx + s * 0.52 - lean * 0.4, cy - s * 0.40, s * 0.44, color)
    polygon([(cx - s * 1.05 + lean, cy - s * 0.18),
             (cx + s * 0.92 - lean * 0.4, cy - s * 0.24),
             (cx + lean * 1.6, cy + s * 1.25)], color)


def latte_heart(cx, cy, s, color):
    # flattened, lopsided foam heart lying on the coffee surface:
    # one fat left lobe, one skinny right lobe, tip kicked far right
    ellipse(cx - s * 0.48, cy - s * 0.16, s * 0.58, s * 0.30, color)
    ellipse(cx + s * 0.42, cy - s * 0.22, s * 0.34, s * 0.20, color)
    polygon([(cx - s * 1.02, cy - s * 0.10),
             (cx + s * 0.74, cy - s * 0.16),
             (cx + s * 0.52, cy + s * 0.52)], color)
    ellipse(cx - s * 0.30, cy - s * 0.05, s * 0.42, s * 0.20, color)


def mug_and_pour():
    # saucer shadow + saucer
    ellipse(724, 902, 238, 40, WOOD_D, 0.45)
    ellipse(724, 886, 232, 42, CREAM)
    ellipse(724, 880, 196, 34, (238, 220, 188))
    # big ceramic mug, coral with cream band
    polygon([(548, 648), (900, 648), (868, 884), (580, 884)], CORAL)
    polygon([(548, 648), (900, 648), (892, 724), (556, 724)], (244, 132, 104))
    polygon([(562, 790), (886, 790), (868, 884), (580, 884)], (198, 78, 60), 0.55)
    # handle on the right
    ring(922, 764, 62, 84, 34, CORAL, 1.0, -1.35, 1.35)
    ring(922, 764, 62, 84, 12, (244, 132, 104), 1.0, -1.2, 1.2)
    # little cream heart emblem on the mug body (straight one, for contrast)
    heart(724, 786, 34, CREAM)
    # coffee surface
    ellipse(724, 648, 176, 52, COFFEE_D)
    ellipse(724, 644, 166, 46, COFFEE)
    ellipse(660, 632, 74, 20, (150, 96, 54), 0.8)
    # THE crooked heart: one fat lobe, one skinny lobe, tip kicked sideways
    latte_heart(724, 642, 78, MILK)
    # foam splodge escaping toward the rim + stray dots
    ellipse(618, 662, 34, 13, MILK, 0.95)
    circle(842, 630, 11, MILK)
    circle(812, 664, 8, MILK)
    circle(596, 628, 7, MILK)
    # milk stream from pitcher spout down to the heart
    bezier((716, 452), (700, 520), (716, 580), (730, 626), 15, MILK)
    bezier((716, 452), (700, 520), (716, 580), (730, 626), 6, (255, 255, 255))
    circle(730, 632, 13, MILK)
    # steel milk pitcher, tilted, held high
    polygon([(596, 356), (724, 404), (692, 548), (576, 500)], STEEL)
    polygon([(596, 356), (724, 404), (714, 452), (588, 404)], STEEL_D, 0.6)
    ellipse(660, 380, 70, 26, STEEL_D)
    ellipse(660, 376, 60, 20, MILK)
    # spout lip pointing at the mug
    polygon([(700, 392), (748, 438), (706, 452)], STEEL)
    # pitcher handle
    ring(572, 438, 40, 58, 20, STEEL_D, 1.0, 1.2, 4.6)
    # shine
    bezier((612, 404), (606, 448), (612, 486), (626, 512), 12,
           (255, 255, 255), 0.75)
    # owl's right wing reaching over, gripping the pitcher handle
    bezier((548, 560), (590, 512), (584, 470), (566, 442), 58, OWL_D)
    bezier((548, 560), (590, 512), (584, 470), (566, 442), 40, OWL)
    for fx, fy in ((556, 430), (574, 452), (560, 472)):
        circle(fx, fy, 17, OWL_D)
    # steam curls rising past the owl's face
    for sx, ph in ((622, 0), (826, 30)):
        pts = []
        for s in range(31):
            t = s / 30
            pts.append((sx + math.sin(t * 5.2 + ph) * 22 * t, 600 - t * 130))
        curve(pts, 10, (255, 255, 255), 0.38)
    # a drip escaping down the mug's side
    bezier((566, 668), (556, 716), (562, 752), (574, 778), 12, MILK, 0.95)
    circle(576, 788, 10, MILK)


def sleepy_marks():
    # floating Zzz drifting from the half-shut eye
    for cx, cy, s, a in ((592, 286, 15, 0.95), (632, 238, 20, 0.8),
                         (682, 182, 26, 0.62)):
        thick_line(cx - s, cy - s, cx + s, cy - s, 9, TEAL_D, a)
        thick_line(cx + s, cy - s, cx - s, cy + s, 9, TEAL_D, a)
        thick_line(cx - s, cy + s, cx + s, cy + s, 9, TEAL_D, a)
    # sparkle stars around the crooked heart
    for cx, cy, s in ((520, 596, 20), (928, 580, 24), (876, 700, 16)):
        thick_line(cx - s, cy, cx + s, cy, 8, GOLD)
        thick_line(cx, cy - s, cx, cy + s, 8, GOLD)
        circle(cx, cy, 7, GOLD)
    # scattered coffee beans on the counter
    for bx, by in ((120, 884), (420, 926), (952, 930), (300, 964)):
        ellipse(bx, by, 26, 17, COFFEE_D)
        bezier((bx - 20, by), (bx - 6, by - 9), (bx + 6, by + 9),
               (bx + 20, by), 6, (70, 40, 20))
    # soft vignette
    for y in range(H):
        for x in (0, W - 1):
            pass
    ring(512, 512, 560, 560, 90, (120, 60, 30), 0.10)


def write_png(path):
    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw += buf[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        body = tag + data
        return (struct.pack(">I", len(data)) + body +
                struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as fh:
        fh.write(png)


def main():
    background()
    owl()
    mug_and_pour()
    sleepy_marks()
    out = os.environ.get("ENTRY_OUT", "/output/entry.png")
    folder = os.path.dirname(out)
    if folder:
        os.makedirs(folder, exist_ok=True)
    write_png(out)


if __name__ == "__main__":
    main()
