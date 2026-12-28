#!/usr/bin/env python3
"""One image: a cat beside a wrecked sofa, wearing complete innocence.

Pure standard library. A small scanline rasterizer draws the scene at
twice the output size, box-downsamples for anti-aliasing, and encodes
the PNG by hand (zlib + struct). No image assets, no captions.
"""
import math
import os
import struct
import zlib

W = H = 1024
SS = 2                      # supersampling factor
CW, CH = W * SS, H * SS    # canvas size


def C(hexcode):
    return tuple(int(hexcode[i:i + 2], 16) for i in (0, 2, 4))


class Canvas:
    def __init__(self):
        self.px = bytearray(CW * CH * 3)

    def span(self, y, x0, x1, col):
        """Fill one horizontal run (canvas coords) with a solid colour."""
        if y < 0 or y >= CH:
            return
        x0 = max(0, x0)
        x1 = min(CW - 1, x1)
        if x1 < x0:
            return
        i = (y * CW + x0) * 3
        n = x1 - x0 + 1
        self.px[i:i + n * 3] = bytes(col) * n

    def blend_span(self, y, x0, x1, col, a):
        if y < 0 or y >= CH:
            return
        x0 = max(0, x0)
        x1 = min(CW - 1, x1)
        px = self.px
        for x in range(x0, x1 + 1):
            i = (y * CW + x) * 3
            px[i] = int(px[i] * (1 - a) + col[0] * a)
            px[i + 1] = int(px[i + 1] * (1 - a) + col[1] * a)
            px[i + 2] = int(px[i + 2] * (1 - a) + col[2] * a)

    # ---- shape primitives, all in 1024-space coordinates ----

    def ellipse(self, cx, cy, rx, ry, col, alpha=1.0):
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        y0, y1 = int(cy - ry), int(cy + ry)
        for y in range(y0, y1 + 1):
            t = (y - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            if alpha >= 1.0:
                self.span(y, int(cx - dx), int(cx + dx), col)
            else:
                self.blend_span(y, int(cx - dx), int(cx + dx), col, alpha)

    def rrect(self, x, y, w, h, r, col, alpha=1.0):
        x, y, w, h, r = x * SS, y * SS, w * SS, h * SS, r * SS
        for yy in range(int(y), int(y + h) + 1):
            if yy < y + r:
                dy = (y + r) - yy
            elif yy > y + h - r:
                dy = yy - (y + h - r)
            else:
                dy = 0
            inset = r - math.sqrt(max(0.0, r * r - dy * dy)) if dy else 0
            if alpha >= 1.0:
                self.span(yy, int(x + inset), int(x + w - inset), col)
            else:
                self.blend_span(yy, int(x + inset), int(x + w - inset),
                                col, alpha)

    def poly(self, pts, col, alpha=1.0):
        pts = [(x * SS, y * SS) for x, y in pts]
        ys = [p[1] for p in pts]
        for y in range(int(min(ys)), int(max(ys)) + 1):
            nodes = []
            for i in range(len(pts)):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % len(pts)]
                if (y0 <= y < y1) or (y1 <= y < y0):
                    nodes.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                if alpha >= 1.0:
                    self.span(y, int(nodes[i]), int(nodes[i + 1]), col)
                else:
                    self.blend_span(y, int(nodes[i]), int(nodes[i + 1]),
                                    col, alpha)

    def line(self, x0, y0, x1, y1, width, col, alpha=1.0):
        """Thick segment: stamp filled circles along it."""
        dist = math.hypot(x1 - x0, y1 - y0)
        steps = max(2, int(dist * SS / max(1.0, width * SS * 0.35)))
        for i in range(steps + 1):
            t = i / steps
            self.ellipse(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t,
                         width / 2, width / 2, col, alpha)

    def curve(self, pts, width, col, alpha=1.0):
        """Smooth polyline through points (Catmull-Rom)."""
        if len(pts) < 3:
            for a, b in zip(pts, pts[1:]):
                self.line(a[0], a[1], b[0], b[1], width, col, alpha)
            return
        ext = [pts[0]] + list(pts) + [pts[-1]]
        smooth = []
        for i in range(len(ext) - 3):
            p0, p1, p2, p3 = ext[i:i + 4]
            for j in range(14):
                t = j / 14
                smooth.append(tuple(
                    0.5 * ((2 * p1[k]) + (-p0[k] + p2[k]) * t +
                           (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t * t +
                           (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t ** 3)
                    for k in (0, 1)))
        smooth.append(pts[-1])
        for a, b in zip(smooth, smooth[1:]):
            self.line(a[0], a[1], b[0], b[1], width, col, alpha)

    def ring(self, cx, cy, rx, ry, width, col, a0=0.0, a1=360.0):
        steps = max(24, int(abs(a1 - a0) * 1.2))
        prev = None
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * i / steps)
            p = (cx + rx * math.cos(a), cy + ry * math.sin(a))
            if prev:
                self.line(prev[0], prev[1], p[0], p[1], width, col)
            prev = p

    def vgrad(self, y0, y1, top, bottom):
        for y in range(y0 * SS, y1 * SS):
            t = (y / SS - y0) / max(1, y1 - y0)
            col = tuple(int(top[k] + (bottom[k] - top[k]) * t)
                        for k in range(3))
            self.span(y, 0, CW - 1, col)

    def downsample(self):
        out = bytearray(W * H * 3)
        px = self.px
        stride = CW * 3
        for y in range(H):
            src = y * SS * stride
            dst = y * W * 3
            for x in range(W):
                i = src + x * SS * 3
                j = dst + x * 3
                out[j] = (px[i] + px[i + 3] + px[i + stride] +
                          px[i + stride + 3]) >> 2
                out[j + 1] = (px[i + 1] + px[i + 4] + px[i + stride + 1] +
                              px[i + stride + 4]) >> 2
                out[j + 2] = (px[i + 2] + px[i + 5] + px[i + stride + 2] +
                              px[i + stride + 5]) >> 2
        return out


def write_png(path, rgb):
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    raw = bytearray()
    for y in range(H):
        raw.append(0)
        raw += rgb[y * W * 3:(y + 1) * W * 3]
    png = (b"\x89PNG\r\n\x1a\n" +
           chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)) +
           chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
           chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)


# ---------------------------------------------------------------- palette
WALL_T, WALL_B = C("f8ead2"), C("f0d3ac")
FLOOR, FLOOR_D = C("b57f52"), C("96653d")
RUG, RUG_D = C("cf7a5e"), C("a9553f")
TEAL_D, TEAL, TEAL_L, TEAL_XL = (C("17524f"), C("1f6f6b"),
                                 C("2a8a84"), C("3aa79e"))
CREAM = C("fff3dd")
STUFF = C("fffaf0")
ORANGE, ORANGE_D, ORANGE_L = C("f29b38"), C("d97722"), C("ffb45e")
PINK, BLUSH = C("f29bb0"), C("f7b08a")
INK = C("33241c")
GOLD = C("f2c14e")
MUSTARD, MUSTARD_D = C("e9b44c"), C("c98f2e")


def room(cv):
    cv.vgrad(0, 712, WALL_T, WALL_B)
    # skirting board and floor
    cv.rrect(0, 690, 1024, 26, 2, C("e3c298"))
    cv.vgrad(712, 1024, FLOOR, FLOOR_D)
    for i, y in enumerate(range(748, 1024, 46)):
        cv.line(0, y, 1024, y, 3, FLOOR_D, 0.55)
        x = (i * 317) % 900
        cv.line(x, y, x, y + 46, 3, FLOOR_D, 0.45)
    # rug
    cv.ellipse(470, 918, 500, 104, RUG_D)
    cv.ellipse(470, 912, 478, 94, RUG)
    cv.ring(470, 912, 420, 74, 5, C("e8a183"))
    for i in range(14):
        a = i / 14 * 2 * math.pi
        cv.ellipse(470 + 368 * math.cos(a), 912 + 62 * math.sin(a),
                   9, 5, C("e8a183"))
    # crooked picture frame (someone knocked it) with a little fish
    cv.poly([(812, 96), (968, 126), (946, 252), (790, 222)], C("8a5a34"))
    cv.poly([(826, 112), (954, 137), (936, 238), (808, 213)], C("fdf6e3"))
    cv.ellipse(878, 176, 42, 20, C("7fb6c9"))
    cv.poly([(914, 176), (940, 158), (940, 196)], C("7fb6c9"))
    cv.ellipse(856, 170, 5, 5, INK)
    # window light patch on the wall, top left
    cv.poly([(60, 60), (300, 60), (210, 470), (40, 470)], C("fff8e6"), 0.35)


def sofa(cv):
    # floor shadow
    cv.ellipse(392, 852, 360, 46, C("7a4a2a"), 0.45)
    # legs
    for x in (128, 618):
        cv.rrect(x, 806, 26, 52, 6, C("6e4525"))
    # back frame and back cushions
    cv.rrect(84, 288, 624, 372, 64, TEAL_D)
    cv.rrect(104, 308, 584, 332, 52, TEAL)
    cv.rrect(126, 330, 262, 252, 44, TEAL_L)
    cv.rrect(404, 330, 262, 252, 44, TEAL_L)
    for x in (126, 404):                       # cushion top light
        cv.rrect(x + 14, 342, 234, 60, 30, TEAL_XL, 0.55)
    # cat-shaped dent pressed into the right back cushion
    dent = C("1c5a56")
    cv.ellipse(540, 486, 78, 66, dent, 0.85)
    cv.ellipse(540, 412, 46, 42, dent, 0.85)
    cv.poly([(506, 392), (514, 348), (540, 384)], dent, 0.85)
    cv.poly([(574, 392), (566, 348), (540, 384)], dent, 0.85)
    cv.curve([(606, 520), (648, 500), (644, 448)], 22, dent, 0.85)
    # arms
    cv.rrect(62, 462, 138, 356, 56, TEAL)
    cv.rrect(592, 462, 138, 356, 56, TEAL)
    cv.ellipse(131, 492, 62, 44, TEAL_L)
    cv.ellipse(661, 492, 62, 44, TEAL_L)
    # base and seat cushions
    cv.rrect(104, 726, 584, 96, 30, TEAL_D)
    cv.rrect(186, 622, 216, 118, 34, TEAL_XL)
    cv.rrect(410, 622, 216, 118, 34, TEAL_XL)
    cv.line(404, 640, 404, 724, 6, TEAL_D, 0.6)
    # piping seam on the intact left cushion
    cv.ring(294, 681, 96, 46, 4, TEAL_L)
    wreckage(cv)


def stuffing(cv, cx, cy, scale=1.0, seed=0):
    """A cloud of cushion stuffing bursting out."""
    blobs = [(-38, 6, 30), (-12, -16, 36), (18, -10, 34), (42, 8, 28),
             (-24, 18, 28), (8, 16, 32), (34, 24, 22), (-2, -30, 24)]
    for i, (dx, dy, r) in enumerate(blobs):
        shade = STUFF if i % 2 == 0 else C("f3e6cf")
        cv.ellipse(cx + dx * scale, cy + dy * scale,
                   r * scale, r * 0.82 * scale, shade)
    for dx, dy in ((-30, -4), (14, 2), (30, -18)):
        cv.curve([(cx + dx * scale, cy + dy * scale),
                  (cx + (dx + 14) * scale, cy + (dy - 8) * scale),
                  (cx + (dx + 26) * scale, cy + (dy + 2) * scale)],
                 4 * scale, C("e5d3b3"))


def claw_slashes(cv, x, y, length=120, angle=-32):
    """Three parallel claw tears: dark gash with a pale ripped edge."""
    a = math.radians(angle)
    px, py = -math.sin(a), math.cos(a)
    for i in (-1, 0, 1):
        ox, oy = px * i * 26, py * i * 26
        ln = length * (1.0 if i == 0 else 0.82)
        x0, y0 = x + ox, y + oy
        x1, y1 = x0 + ln * math.cos(a), y0 + ln * math.sin(a)
        mx, my = (x0 + x1) / 2 + px * 10, (y0 + y1) / 2 + py * 10
        cv.curve([(x0, y0 + 4), (mx, my + 4), (x1, y1 + 4)], 10, C("d9f2ec"))
        cv.curve([(x0, y0), (mx, my), (x1, y1)], 6.5, C("123c39"))


def fur_tuft(cv, x, y, s=1.0, col=ORANGE):
    for dx, dy, ln in ((-12, 0, 20), (0, -6, 26), (12, 0, 20), (-6, 6, 16)):
        cv.curve([(x + dx * s, y + dy * s),
                  (x + (dx + ln * 0.4) * s, y + (dy - 9) * s),
                  (x + (dx + ln) * s, y + (dy - 4) * s)], 5 * s, col)


def wreckage(cv):
    # torn-open right seat cushion: dark hole, stuffing, slashes
    cv.poly([(452, 656), (560, 638), (606, 690), (566, 736), (470, 732),
             (438, 694)], C("123c39"))
    stuffing(cv, 522, 686, 1.05)
    claw_slashes(cv, 446, 724, 128, -38)
    claw_slashes(cv, 612, 560, 92, 58)          # down the right arm
    claw_slashes(cv, 150, 560, 84, 64)          # and the left arm too
    # a sprung coil poking out of the seat
    pts = []
    for i in range(41):
        t = i / 40
        pts.append((600 + 22 * math.sin(t * math.pi * 5),
                    700 - 72 * t))
    cv.curve(pts, 5, C("9aa3a8"))
    cv.ellipse(600, 622, 11, 8, C("c3ccd1"))
    # loose threads hanging from the tear
    for x in (470, 540, 592):
        cv.curve([(x, 730), (x - 8, 766), (x + 4, 796)], 4, C("d9f2ec"))
    # orange fur everywhere it should not be
    for x, y, s in ((250, 640, 1.0), (330, 706, 0.8), (660, 500, 1.0),
                    (140, 500, 0.9), (520, 560, 0.9), (430, 880, 1.1),
                    (600, 902, 0.9), (240, 896, 1.0), (700, 860, 0.8)):
        fur_tuft(cv, x, y, s)
    # toppled mustard cushion on the floor, corner torn
    cv.ellipse(300, 884, 150, 30, C("7a4a2a"), 0.4)
    cv.poly([(196, 806), (392, 772), (446, 862), (248, 900)], MUSTARD)
    cv.poly([(196, 806), (392, 772), (404, 800), (212, 836)], MUSTARD_D)
    cv.line(248, 900, 446, 862, 8, MUSTARD_D)
    claw_slashes(cv, 250, 856, 104, -24)
    stuffing(cv, 420, 838, 0.62)
    fur_tuft(cv, 320, 828, 1.0)
    # a few feathers drifting from the cushion
    for x, y, r in ((470, 560, -30), (640, 640, 24), (380, 760, -14),
                    (700, 740, 40)):
        feather(cv, x, y, r)


def feather(cv, x, y, rot=0, s=1.0, col=C("ffffff")):
    a = math.radians(rot)
    dx, dy = math.cos(a), math.sin(a)
    px, py = -dy, dx
    tip = (x + dx * 34 * s, y + dy * 34 * s)
    base = (x - dx * 30 * s, y - dy * 30 * s)
    cv.poly([base,
             (x + px * 9 * s, y + py * 9 * s), tip,
             (x - px * 9 * s, y - py * 9 * s)], col)
    cv.line(base[0], base[1], tip[0], tip[1], 3 * s, C("d8c9a8"))
    for t in (-0.45, -0.1, 0.25):
        bx, by = x + dx * 30 * t * s, y + dy * 30 * t * s
        cv.line(bx, by, bx + (dx * 0.6 + px * 0.8) * 11 * s,
                by + (dy * 0.6 + py * 0.8) * 11 * s, 2.2 * s, C("e3d5b8"))
        cv.line(bx, by, bx + (dx * 0.6 - px * 0.8) * 11 * s,
                by + (dy * 0.6 - py * 0.8) * 11 * s, 2.2 * s, C("e3d5b8"))



def cat(cv):
    cx = 828
    cv.ellipse(cx, 912, 150, 30, C("7a4a2a"), 0.42)
    # tail curled primly around the front paws
    cv.curve([(724, 820), (700, 884), (772, 916), (884, 912), (936, 878)],
             42, ORANGE)
    for x, y in ((742, 888), (806, 906), (872, 902)):
        cv.curve([(x, y - 18), (x + 8, y), (x, y + 18)], 11, ORANGE_D)
    cv.ellipse(936, 878, 26, 22, CREAM)          # pale tail tip
    # sitting body: pear shape, haunches, cream chest
    cv.ellipse(cx, 752, 124, 164, ORANGE)
    cv.ellipse(cx - 104, 838, 56, 72, ORANGE)
    cv.ellipse(cx + 104, 838, 56, 72, ORANGE)
    cv.ellipse(cx, 776, 72, 118, CREAM)
    for sx, sy in ((-112, 700), (-118, 756), (112, 700), (118, 756)):
        cv.curve([(cx + sx, sy), (cx + sx * 0.82, sy + 16),
                  (cx + sx, sy + 34)], 12, ORANGE_D)
    # one front leg planted neatly down...
    cv.line(cx - 40, 764, cx - 38, 884, 48, ORANGE)
    cv.ellipse(cx - 38, 892, 34, 20, ORANGE_L)
    for dx in (-14, 0, 14):
        cv.line(cx - 38 + dx, 880, cx - 38 + dx, 894, 4, ORANGE_D)
    # (the other paw is drawn after the head, still raised)
    # collar and bell
    cv.ring(cx, 640, 84, 34, 17, C("c94f4f"), 12, 168)
    cv.ellipse(cx, 682, 17, 17, GOLD)
    cv.line(cx - 12, 688, cx + 12, 688, 4, C("b8860b"))
    cv.ellipse(cx, 694, 4, 4, C("b8860b"))
    # ears
    cv.poly([(cx - 88, 458), (cx - 108, 332), (cx - 18, 398)], ORANGE)
    cv.poly([(cx + 88, 458), (cx + 108, 332), (cx + 18, 398)], ORANGE)
    cv.poly([(cx - 82, 438), (cx - 94, 360), (cx - 36, 402)], PINK)
    cv.poly([(cx + 82, 438), (cx + 94, 360), (cx + 36, 402)], PINK)
    # head
    cv.ellipse(cx, 516, 120, 112, ORANGE)
    cv.ellipse(cx - 96, 560, 44, 52, ORANGE)     # cheek fluff
    cv.ellipse(cx + 96, 560, 44, 52, ORANGE)
    for dx in (-38, 0, 38):                      # forehead stripes
        cv.curve([(cx + dx, 414), (cx + dx * 1.1, 440), (cx + dx, 462)],
                 11, ORANGE_D)
    # muzzle, nose, tiny innocent mouth
    cv.ellipse(cx, 584, 56, 38, CREAM)
    cv.poly([(cx - 15, 562), (cx + 15, 562), (cx, 580)], C("e86a8a"))
    cv.curve([(cx, 580), (cx - 4, 594), (cx - 18, 596)], 5, INK)
    cv.curve([(cx, 580), (cx + 4, 594), (cx + 18, 596)], 5, INK)
    # huge round eyes, glancing up and away from the sofa
    for ex in (cx - 48, cx + 48):
        cv.ellipse(ex, 516, 31, 37, C("ffffff"))
        cv.ellipse(ex - 9, 504, 18, 21, C("3f7d4e"))
        cv.ellipse(ex - 10, 502, 10, 13, INK)
        cv.ellipse(ex - 15, 494, 6, 6, C("ffffff"))
        cv.ellipse(ex - 3, 512, 3.5, 3.5, C("ffffff"))
        cv.ring(ex, 516, 32, 38, 6, INK, 180, 360)   # upper lash line
        cv.curve([(ex - 26, 462), (ex, 450), (ex + 26, 462)],
                 7, ORANGE_D)                        # raised brows
    cv.ellipse(cx - 84, 572, 24, 14, BLUSH, 0.75)
    cv.ellipse(cx + 84, 572, 24, 14, BLUSH, 0.75)
    # whiskers
    for s in (-1, 1):
        for dy, lift in ((-8, -16), (6, 0), (20, 16)):
            cv.curve([(cx + s * 44, 578 + dy), (cx + s * 96, 574 + dy),
                      (cx + s * 140, 578 + dy + lift)], 4, C("fff8ec"))
    # a feather stuck to the head, a wisp of stuffing on one cheek
    feather(cv, cx + 66, 410, -52, 0.95)
    stuffing(cv, cx - 108, 616, 0.26)
    # the other paw, still raised mid-scratch, stuffing stuck to it
    cv.line(cx + 66, 736, cx + 116, 634, 46, ORANGE)
    cv.ellipse(cx + 124, 610, 37, 42, ORANGE_L)
    for dx, dy in ((-20, -26), (0, -34), (20, -26)):
        cv.ellipse(cx + 124 + dx, 610 + dy, 9, 12, PINK)
    cv.ellipse(cx + 124, 618, 15, 12, PINK)
    stuffing(cv, cx + 96, 664, 0.4)
    # halo of complete innocence
    cv.ring(cx, 300, 78, 21, 13, GOLD)
    cv.ring(cx, 300, 78, 21, 5, C("ffe29a"))
    for sx, sy, s in ((cx - 118, 282, 13), (cx + 122, 318, 10),
                      (cx + 96, 252, 8)):
        cv.line(sx - s, sy, sx + s, sy, 5, GOLD)
        cv.line(sx, sy - s, sx, sy + s, 5, GOLD)


def main():
    cv = Canvas()
    room(cv)
    sofa(cv)
    cat(cv)
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    write_png(os.path.join(out_dir, "entry.png"), cv.downsample())


if __name__ == "__main__":
    main()
