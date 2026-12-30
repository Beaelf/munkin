"""Away screen: a cat, a mouse and a great deal of empty page.

draw(t, width, height, light) is a pure function of t.  Everything is computed
in "u" units (one u is roughly the length of the cat's trunk) and put on the
page as solid blocks, so the drawing scales with the window.
"""
from __future__ import annotations

import random
from math import ceil, cos, exp, floor, hypot, pi, sin, sqrt

NAME = "Cat & Mouse"
NAME_ZH = "猫抓老鼠"
IDEA = "On a huge blank page a very serious cat hunts a very small mouse, and the mouse always has the better idea."

INK = {
    True: ("#aca69d", "#dc9a86", "#e3c77e"),   # cat, mouse, accent on a light page
    False: ("#8f8a82", "#b57a69", "#b39a5c"),  # the same on a dark page
}

TAU = 2 * pi
RAD = pi / 180


# ------------------------------------------------------------------ easing
def clamp(v, a=0.0, b=1.0):
    return a if v < a else b if v > b else v


def smooth(v):
    v = clamp(v)
    return v * v * (3 - 2 * v)


def lerp(a, b, k):
    return a + (b - a) * k


def trk(t, *keys):
    """Smooth (ease in and out) interpolation through (time, value) keys."""
    if t <= keys[0][0]:
        return keys[0][1]
    for (t0, v0), (t1, v1) in zip(keys, keys[1:], strict=False):
        if t < t1:
            return lerp(v0, v1, smooth((t - t0) / (t1 - t0)))
    return keys[-1][1]


def lin(t, *keys):
    """Linear interpolation, extrapolated past both ends (for running)."""
    n = len(keys)
    i = 0
    while i < n - 2 and t >= keys[i + 1][0]:
        i += 1
    (t0, v0), (t1, v1) = keys[i], keys[i + 1]
    return v0 + (v1 - v0) * (t - t0) / (t1 - t0)


def dash(t, t0, x0, v, ramp=0.35):
    """Start from rest at t0 and accelerate to speed v within `ramp` seconds."""
    s = t - t0
    if s <= 0:
        return x0
    if s < ramp:
        return x0 + v * s * s / (2 * ramp)
    return x0 + v * (s - ramp / 2)


def brake(t, t1, x1, v, ramp=0.5):
    """Arrive at x1 at t1, running at speed v before the last `ramp` seconds."""
    s = t1 - t
    if s <= 0:
        return x1
    if s < ramp:
        return x1 - v * s * s / (2 * ramp)
    return x1 - v * (s - ramp / 2)


def amble(t, t1, x1, ramp=.9):
    """Walk in from beyond the left edge and come to rest at x1 at t1."""
    return brake(t, t1, x1, (x1 + .9) / (t1 - ramp / 2), ramp)


def pulse(t, t0, dur):
    """0 -> 1 -> 0 bump."""
    s = (t - t0) / dur
    return sin(pi * s) ** 2 if 0 < s < 1 else 0.0


def blink(t, *times):
    """Eye openness, closing briefly at the given times."""
    v = 1.0
    for b in times:
        v = min(v, 1 - pulse(t, b - 0.05, 0.36) * 1.3)
    return clamp(v)


# ------------------------------------------------------------------ canvas
OFF = 2048  # keeps x positive inside the integer bitmaps


class Layer:
    """A 1-bit picture: every dot row is one big integer."""

    __slots__ = ("rows", "h")

    def __init__(self, h):
        self.h = h
        self.rows = [0] * h

    def disc(self, cx, cy, rx, ry=None):
        ry = rx if ry is None else ry
        rows, h = self.rows, self.h
        if not -1500 < cx < 6000:
            return
        cx += OFF
        y0, y1 = max(0, ceil(cy - ry)), min(h - 1, floor(cy + ry))
        if rx < 1.0 or ry < 1.0:  # never let a hairline vanish between dots
            yy = floor(cy + 0.5)
            if 0 <= yy < h:
                rows[yy] |= 1 << floor(cx + 0.5)
        for y in range(y0, y1 + 1):
            q = (y - cy) / ry
            w = rx * sqrt(max(0.0, 1 - q * q))
            a, b = ceil(cx - w), floor(cx + w)
            if b >= a:
                rows[y] |= ((1 << (b - a + 1)) - 1) << a

    def limb(self, x0, y0, r0, x1, y1, r1):
        d = hypot(x1 - x0, y1 - y0)
        n = max(1, int(d / max(0.7, 0.34 * min(r0, r1))) + 1)
        disc = self.disc
        for i in range(n + 1):
            k = i / n
            disc(x0 + (x1 - x0) * k, y0 + (y1 - y0) * k, r0 + (r1 - r0) * k)

    def path(self, pts):
        for a, b in zip(pts, pts[1:], strict=False):
            self.limb(*a, *b)

    def poly(self, pts):
        ys = [p[1] for p in pts]
        n = len(pts)
        for y in range(max(0, ceil(min(ys))), min(self.h - 1, floor(max(ys))) + 1):
            xs = []
            for i in range(n):
                (xa, ya), (xb, yb) = pts[i], pts[(i + 1) % n]
                if (ya <= y) != (yb <= y):
                    xs.append(xa + (xb - xa) * (y - ya) / (yb - ya))
            xs.sort()
            for a, b in zip(xs[::2], xs[1::2], strict=False):
                a, b = ceil(a + OFF - 0.25), floor(b + OFF + 0.25)
                if b >= a > 0:
                    self.rows[y] |= ((1 << (b - a + 1)) - 1) << a

    def cut(self, other, halo=0):
        """Erase another layer (grown by one dot when halo) from this one."""
        o, h, rows = other.rows, self.h, self.rows
        for y in range(h):
            if rows[y]:
                m = o[y]
                if halo:
                    m |= (m << 1) | (m >> 1)
                    if y:
                        m |= o[y - 1]
                    if y < h - 1:
                        m |= o[y + 1]
                if m:
                    rows[y] &= ~m

    def add(self, other):
        r = self.rows
        for y, v in enumerate(other.rows):
            if v:
                r[y] |= v


# ------------------------------------------------------------------ cat poses
# A pose is a flat tuple, so any two poses can be blended.
# hip xy, chest xy, arch, head xy (from chest), tilt, near/far fore paw xy,
# near/far hind paw xy, tail base angle, bend, tip bend, ears flat, girth, fluff
def pose(hip, ch, arch, head, fn, ff, hn, hf, tail, tilt=0.0, ear=0.0, fat=1.0, fluff=0.0):
    return (*hip, *ch, arch, *head, tilt, *fn, *ff, *hn, *hf, *tail, ear, fat, fluff)


def mix(a, b, k):
    k = clamp(k)
    if k == 0:
        return a
    if k == 1:
        return b
    return tuple([x + (y - x) * k for x, y in zip(a, b, strict=False)])


STAND = pose((-.31, .47), (.30, .48), .015, (.25, .23), (.33, 0), (.23, 0), (-.38, 0), (-.27, 0), (20, 75, -75))
SIT = pose((-.17, .185), (.09, .50), .05, (.09, .27), (.20, 0), (.13, 0), (.09, 0), (.03, 0), (-22, 8, 75), fat=1.06)
LOAF = pose((-.25, .19), (.18, .17), .10, (.29, .085), (.66, 0), (.58, 0), (-.06, 0), (-.10, 0), (-12, 0, 40), fat=1.10, ear=.08)
CROUCH = pose((-.29, .35), (.25, .20), .03, (.27, .06), (.44, 0), (.35, 0), (-.20, 0), (-.30, 0), (12, 0, 75), ear=.12)
LEAP = pose((-.36, .46), (.34, .52), -.035, (.20, .24), (.88, .40), (.80, .27), (-.95, .26), (-.86, .15), (18, -8, -25), ear=.25)
TUCK = pose((-.24, .48), (.26, .46), .10, (.26, .10), (.44, .16), (.36, .10), (-.05, .12), (-.13, .06), (40, 20, -30), ear=.2)
LAND = pose((-.22, .44), (.25, .25), .08, (.25, .10), (.42, 0), (.33, 0), (-.10, .02), (-.18, .0), (60, 10, -30), ear=.2)
SKID = pose((-.27, .27), (.25, .43), .04, (.16, .25), (.60, 0), (.50, 0), (.12, 0), (.02, 0), (48, 40, -30), ear=.35)
ARCH = pose((-.21, .56), (.20, .54), .17, (.23, .08), (.22, 0), (.13, 0), (-.24, 0), (-.14, 0), (78, 12, 10), ear=.42, fluff=1)
REAR = pose((-.14, .37), (.06, .86), .03, (.07, .27), (.52, 1.20), (.50, .92), (-.02, 0), (-.14, 0), (-14, 0, 70))
BOW = pose((-.24, .50), (.24, .20), -.06, (.25, .10), (.66, 0), (.58, 0), (-.30, 0), (-.20, 0), (62, 30, -50), ear=.2)


def _step(p, stance, sweep, lift):
    """Paw offset for a walking step: planted, then a quick lifted swing."""
    p %= 1.0
    if p < stance:
        return sweep * (0.5 - p / stance), 0.0
    k = (p - stance) / (1 - stance)
    return sweep * (smooth(k) - 0.5), lift * sin(pi * k)


WALK_L, STALK_L, RUN_L = 0.80, 0.56, 1.95


def walk(p):
    s = list(STAND)
    for i, ph, x in ((8, .25, .31), (10, .75, .27), (12, 0, -.33), (14, .5, -.31)):
        dx, y = _step(p + ph, .62, WALK_L * .62, .10)
        s[i], s[i + 1] = x + dx, y
    s[1] += .012 * sin(TAU * 2 * p)
    s[3] += .012 * sin(TAU * 2 * p + 1.6)
    s[6] += .010 * sin(TAU * 2 * p + .8)
    s[16] += 6 * sin(TAU * p)
    s[18] += 12 * sin(TAU * p - 1)
    return tuple(s)


def stalk(p):
    s = list(pose((-.32, .33), (.27, .285), -.02, (.31, .07), (0, 0), (0, 0), (0, 0), (0, 0), (-4, -4, 48), ear=.1))
    for i, ph, x in ((8, .25, .34), (10, .75, .30), (12, 0, -.27), (14, .5, -.25)):
        dx, y = _step(p + ph, .68, STALK_L * .68, .07)
        s[i], s[i + 1] = x + dx, y
    s[1] += .022 * sin(TAU * 2 * p)
    s[3] += .020 * sin(TAU * 2 * p + 2.4)
    return tuple(s)


def run(p):
    a = TAU * p
    c = cos(a)
    paws = []
    for x, ph, amp, lift in ((.34, .50, .50, .19), (.28, .40, .48, .17), (-.27, .02, .54, .11), (-.31, -.09, .52, .10)):
        th = a - TAU * ph
        paws.append((x + amp * cos(th) - .03, max(0.0, -sin(th)) * lift + .10 * (1 - c) * .5))
    bob = .035 * cos(a * 2 + .5)
    return pose(
        (-.31 + .08 * c, .43 + bob + .05 * sin(a)), (.31 - .06 * c, .44 + bob - .05 * sin(a)), .03 + .10 * c,
        (.24, .19 + .03 * sin(a)), *paws, (22 + 16 * sin(a - .6), 6, -26 + 14 * sin(a - 2)), ear=.35)


def gait(x, v):
    """Pick and blend stand / walk / gallop from the speed; paws follow x."""
    v = abs(v)
    a = mix(STAND, walk(x / WALK_L), smooth(v / .35))
    return mix(a, run(x / RUN_L), smooth((v - 2.1) / .9)) if v > 2.1 else a


class Cat:
    __slots__ = ("x", "y", "air", "d", "look", "p", "eye", "rot", "wag", "wagf", "nod", "earl", "earr", "breath")

    def __init__(self, x, y, d, p, look=None, air=0.0, eye=1.0, rot=0.0, wag=0.0, wagf=1.0, nod=0.0, earl=0.0, earr=0.0):
        self.x, self.y, self.d, self.p = x, y, d, p
        self.look = d if look is None else look
        self.air, self.eye, self.rot, self.wag, self.wagf = air, eye, rot, wag, wagf
        self.nod, self.earl, self.earr = nod, earl, earr


HEAD_R = .212


def cat_points(c):
    """Transform from the cat's own space to page units."""
    d = c.d
    s = sqrt(max(0.0, 1 - d * d))
    cr, sr = cos(c.rot), sin(c.rot)
    x0, y0 = c.x, c.y + c.air

    def tf(x, y, z=0.0):
        if c.rot:
            y -= .42
            x, y = x * cr - y * sr, x * sr + y * cr + .42
        return x0 + x * d + z * s, y0 + y
    return tf


def cat_head(c):
    p = c.p
    return cat_points(c)(p[2] + p[5], p[3] + p[6])


def ik(ax, ay, bx, by, l1, l2, side):
    dx, dy = bx - ax, by - ay
    d = hypot(dx, dy) or 1e-6
    m = (l1 + l2) * .995
    if d > m:
        bx, by = ax + dx / d * m, ay + dy / d * m
        dx, dy, d = bx - ax, by - ay, m
    d2 = max(d, abs(l1 - l2) + .01)
    a = (l1 * l1 - l2 * l2 + d2 * d2) / (2 * d2)
    h = sqrt(max(0.0, l1 * l1 - a * a)) * side
    return ax + dx / d * a - dy / d * h, ay + dy / d * a + dx / d * h, bx, by


def draw_cat(L, c, past, t, u, Y0):
    """L: cat layer. past: the same cat a few moments ago (drives the tail)."""
    p = c.p
    tf = cat_points(c)
    fat = p[20]

    def dot(x, y, r, z=0.0):
        X, Y = tf(x, y, z)
        return X * u, Y0 - Y * u, r * u

    # tail: each part repeats what the root did a moment earlier
    x, y = p[0] - .11, p[1] + .05
    n, seg = 15, .92 / 15
    pts = [dot(x + .06, y - .02, .06)]
    fl = p[21]
    for i in range(n):
        s = (i + 1) / n
        j = s * (len(past) - 1)
        k = int(min(j, len(past) - 2))
        f = j - k
        a_, b_ = past[k], past[k + 1]
        q0, q1 = a_.p, b_.p
        base = lerp(q0[16], q1[16], f)
        bend = lerp(q0[17], q1[17], f)
        tip = lerp(q0[18], q1[18], f)
        rot = lerp(a_.rot, b_.rot, f) - c.rot
        fall = lerp(past[0].air - past[1].air, a_.air - b_.air, .5)
        ang = base + bend * min(1, s * 1.8) + tip * max(0.0, s - .35) / .65
        ang += c.wag * s * s * sin(TAU * c.wagf * t - 2.2 * s)
        ang = ang * RAD - rot - clamp(fall * 3.2, -1.1, 1.1) * s
        x -= seg * cos(ang)
        y += seg * sin(ang)
        r = lerp(.050, .034, s) + fl * .045 * sin(pi * min(1, .15 + s * .8))
        if c.rot == 0 and c.air + y < r:
            y = r - c.air
        pts.append(dot(x, y, r))
    L.path(pts)

    # legs: far pair, near pair; one flat silhouette
    def fore(fx, fy, z, w):
        sx, sy = p[2] + .015, p[3] - .05
        ex, ey, fx, fy = ik(sx, sy, fx, fy + .035, .23, .26, -1)
        if not c.rot:
            ey = max(ey, .06)
        return [dot(sx, sy, .092 * w, z), dot(ex, ey, .058 * w, z), dot(fx, fy, .036, z), dot(fx + .045, fy - .004, .034, z)]

    def hind(fx, fy, z, w):
        hx, hy = p[0] + .02, p[1] - .03
        fy += .035
        vx, vy = hx - fx, hy - fy
        m = hypot(vx, vy) or 1
        k = clamp((m - .42) * 5)
        ax, ay = lerp(-.75, vx / m - .42, k), lerp(.55, vy / m, k)
        m = hypot(ax, ay) or 1
        kx, ky = fx + ax / m * .15, fy + ay / m * .15
        nx, ny, kx2, ky2 = ik(hx, hy, kx, ky, .23, .22, 1)
        if not c.rot:
            ny = max(.07, min(ny, hy + .02))
        return [dot(hx, hy, .125 * w * fat, z), dot(nx, ny, .078 * w, z), dot(kx2, ky2, .040, z),
                dot(fx, fy, .034, z), dot(fx + .055, fy - .004, .034, z)]

    far, near = Layer(L.h), Layer(L.h)
    far.path(fore(p[10], p[11], -.085, .94))
    far.path(hind(p[14], p[15], -.085, .94))
    near.path(fore(p[8], p[9], .085, 1))
    near.path(hind(p[12], p[13], .085, 1))
    L.add(far)
    L.add(near)

    # trunk: one bent tube with a waist
    hx, hy, cx, cy = p[0], p[1], p[2], p[3]
    dx, dy = cx - hx, cy - hy
    m = hypot(dx, dy) or 1
    qx, qy = (hx + cx) / 2 - dy / m * p[4] * 2, (hy + cy) / 2 + dx / m * p[4] * 2
    pts = []
    for i in range(9):
        k = i / 8
        a, b, e = (1 - k) ** 2, 2 * k * (1 - k), k * k
        r = (.146 * a + .092 * b + .142 * e) * fat + (.012 * b if fat > 1 else 0)
        pts.append(dot(a * hx + b * qx + e * cx, a * hy + b * qy + e * cy, r))
    L.path(pts)

    # neck and head
    H = Layer(L.h)
    X, Y = tf(cx + p[5], cy + p[6])
    nx, ny = tf(cx + .03, cy + .03)
    L.limb(nx * u, Y0 - ny * u, .118 * u, X * u, Y0 - (Y - .03) * u, .092 * u)
    R = HEAD_R * u
    X, Y = X * u, Y0 - Y * u
    yaw = c.look * 1.0
    sy, cyaw = sin(yaw), cos(yaw)
    sg = 1 if c.d >= 0 else -1
    tilt = (p[7] + c.nod) * sg - c.rot * c.d * .55
    ct, st = cos(tilt), sin(tilt)

    def h(ax, ay):  # head space (x right, y up, in head radii) -> dots
        return X + (ax * ct + ay * st) * R, Y - (ay * ct - ax * st) * R

    wide = max(0.0, cyaw - .54) / .46
    H.disc(X, Y, R * (1.02 + .14 * wide), R * .86)
    for side in (-1, 1):  # cheeks make the face wide and low
        a, b = h(side * .66 * cyaw + sy * .16, -.20)
        H.disc(a, b, R * .58, R * .52)
    a, b = h(sy * .98, -.30)  # muzzle
    H.disc(a, b, R * .36, R * .30)
    for side, tw in ((-1, c.earl), (1, c.earr)):
        fl = clamp(p[19] + tw)
        bx = side * .70 * cyaw - sy * .20
        out = side * (.16 + .50 * fl) * (.45 + .55 * cyaw) - sy * (.16 + .55 * fl)
        top = 1.60 - .62 * fl
        w = .50 - .06 * abs(sy)
        H.poly([h(bx - w, .42), h(bx + out - .05, top), h(bx + out + .05, top), h(bx + w, .42), h(bx, .1)])
    # eyes are simply windows in the ink
    E = Layer(L.h)
    for side in (-1, 1):
        a = yaw + side * .50
        if cos(a) < .30:
            continue
        ex, ey = h(sin(a) * .72, .08)
        if c.eye > .3:
            E.disc(ex, ey, max(1.0, R * .19 * (.55 + .45 * cos(a))), max(1.0, R * .26 * c.eye))
        else:
            w = max(1.0, R * .20)
            E.limb(ex - w, ey + .3, .4, ex, ey + .9, .4)
            E.limb(ex, ey + .9, .4, ex + w, ey + .3, .4)
    H.cut(E)
    return H


# ------------------------------------------------------------------ mouse
class Mouse:
    __slots__ = ("x", "y", "air", "d", "look", "up", "ph", "v", "tail", "hang", "size", "sq", "arms", "tw", "cower")

    def __init__(self, x, y, d, look=None, air=0.0, up=0.0, v=0.0, ph=None, tail=0.0, hang=0.0, size=1.0, sq=0.0, arms=0.0, tw=1.0):
        self.x, self.y, self.d, self.air, self.up, self.v = x, y, d, air, up, abs(v)
        self.look = d if look is None else look
        self.ph = x / (1.0 if abs(v) > 1.2 else .30) if ph is None else ph
        self.tail, self.hang, self.size, self.sq, self.arms, self.tw = tail, hang, size, sq, arms, tw


def draw_mouse(L, m, t, u, Y0):
    k = max(1.0, min(1.2, 34 / u)) * m.size * u * 1.06
    if k < .12 * u:
        return
    d = m.d
    s = sqrt(max(0.0, 1 - d * d))
    fast = smooth((m.v - 1.0) / 1.2)
    a = TAU * m.ph
    # bounding: the whole body rocks and stretches
    hop = fast * .055 * (1 + cos(a))
    st = 1 + fast * .20 * sin(a) - m.sq * .22
    up = m.up
    ang = up * 1.25 + fast * .22 * cos(a + 1.2)
    rx, ry = -.09 * (1 - up), .095 + .065 * up * (1 - m.sq) + hop + .01 * m.sq
    ca, sa = cos(ang), sin(ang)
    bl = .165 * st
    cx, cy = rx + bl * ca, ry + bl * sa
    ha = ang * .5
    hx, hy = cx + .075 * cos(ha), cy + .03 + .075 * sin(ha)

    X0, YB = m.x * u, Y0 - (m.y + m.air) * u

    def dot(x, y, r, z=0.0):
        return X0 + (x * d + z * s) * k, YB - y * k, r * k

    # tail: a hairline that whips behind
    n = 12
    x, y = rx - .07, ry - .03
    pts = [dot(x, y, .022)]
    for i in range(n):
        q = (i + 1) / n
        an = m.tail * (.4 + q) + (.30 + .35 * fast) * sin(TAU * t * (.5 * m.tw + 1.8 * fast) - 3.4 * q) * q
        if fast < .5 and not m.hang:
            an += 1.5 * max(0.0, q - .45)
        x -= .040 * cos(an)
        y += .040 * sin(an)
        if not m.hang and y + m.air / 1.06 < .012 and m.air >= 0:
            y = .012
        pts.append(dot(x, y, .015))
    L.path(pts)

    # legs
    lw = .020
    if m.hang:
        for i, (px, py, z) in enumerate(((rx, ry, .03), (rx + .05, ry, -.03), (cx, cy, .03), (cx + .04, cy, -.03))):
            w = .035 * sin(t * 7 * m.hang + i * 1.9)
            L.path([dot(px, py - .04, lw, z), dot(px + w + (.05 if i > 1 else -.05), py - .15, lw, z)])
    elif fast > .3:
        for px, py, ph in ((rx, ry, .0), (rx + .03, ry, .6), (cx, cy, pi), (cx + .02, cy, pi + .6)):
            th = a + ph
            L.path([dot(px, py - .03, .028), dot(px + .13 * cos(th), max(.02, py - .10 + .03 * sin(th)), lw)])
    else:
        w = clamp(m.v * 4)
        bx = rx + .015 * up
        for ph, z in ((0, .045), (pi, -.045)):
            th = a + ph
            fx, fy = bx + .065 * cos(th) * w, .018 + max(0.0, -sin(th)) * .05 * w
            L.path([dot(bx, ry - .04, .03, z), dot(fx, fy, lw, z), dot(fx + .045, fy, lw, z)])
            # forepaws: on the ground on all fours, held at the chest upright
            gx, gy = cx + .02 + .05 * cos(th + 1.5) * w, .018 + max(0.0, -sin(th + 1.5)) * .04 * w
            ux, uy = cx + .10, cy - .02 + .16 * m.arms
            fx, fy = lerp(gx, ux, smooth(up * 2)), lerp(gy, uy, smooth(up * 2))
            L.path([dot(cx, cy - .02, .025, z), dot(fx, fy, lw, z)])

    # body: a pear with a pointed nose
    L.path([dot(rx, ry, .094 + .012 * m.sq), dot((rx + cx) / 2, (ry + cy) / 2, .086), dot(cx, cy, .066)])
    L.path([dot(cx, cy, .060), dot(hx, hy, .062)])
    face = .016 * cos(m.look * 1.25)
    yaw = m.look * 1.25
    sy, cyw = sin(yaw), cos(yaw)
    HX, HY, _ = dot(hx, hy, 0)

    def hd(ax, ay, r):
        return HX + ax * k, HY - ay * k, r * k

    na = -.30 + .25 * up
    L.path([hd(0, 0, .064 + face), hd(.075 * sy, .075 * na * .6, .040), hd(.165 * sy, .165 * na * .7, .014)])
    ears = Layer(L.h)
    for side in (-1, 1):
        ex, ey = side * (.002 + .088 * cyw) - sy * .034, .100 + .018 * abs(sy) - .026 * fast + side * sy * .008
        ears.disc(*hd(ex - sy * .03 * fast, ey, .062))
    L.add(ears)
    if k * .064 > 1.9:  # eye
        e = Layer(L.h)
        for side in (-1, 1):
            q = yaw + side * .55
            if cos(q) > .30:
                a_, b_, _ = hd(.058 * sin(q), .012, 0)
                e.disc(a_, b_, max(.4, .017 * k))
        L.cut(e)


# ------------------------------------------------------------------ props
def draw_cheese(L, x, y, u, Y0, k=1.0):
    X, Y, s = x * u, Y0 - y * u, u * .17 * k * max(1.0, min(1.25, 32 / u))
    L.poly([(X - s, Y), (X - s, Y - s * .55), (X + s * .75, Y - s * 1.25), (X + s, Y - s * .55), (X + s, Y)])
    if s > 4:
        h = Layer(L.h)
        h.disc(X - s * .15, Y - s * .34, s * .17)
        h.disc(X + s * .52, Y - s * .62, s * .15)
        L.cut(h)


def draw_hole(L, x, y, u, Y0, k):
    """A mouse hole that an invisible pen draws in one line, k = 0..1."""
    r, w = .27, .34
    path = [(-r - w, 0), (-r, 0), (-r, .20)]
    path += [(-r * cos(a * pi / 14), .20 + r * sin(a * pi / 14)) for a in range(1, 14)]
    path += [(r, .20), (r, 0), (r + w, 0)]
    left = k * sum(hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(path, path[1:], strict=False))
    for a, b in zip(path, path[1:], strict=False):
        d = hypot(b[0] - a[0], b[1] - a[1])
        if left <= 0:
            break
        q = min(1, left / d)
        left -= d
        e = (lerp(a[0], b[0], q), lerp(a[1], b[1], q))
        L.limb((x + a[0]) * u, Y0 - (y + a[1]) * u, max(.45, .010 * u), (x + e[0]) * u, Y0 - (y + e[1]) * u, max(.45, .010 * u))


# ------------------------------------------------------------------ the gags
# Each gag is f(t, W, H, r) -> scene dict.  W, H: page size in u.  r: a few
# seeded numbers for small variations.  All are written left to right and are
# mirrored at random.  Every one starts and ends with an empty page.
def vel(f, t):
    return (f(t + .04) - f(t - .04)) / .08


def cat_go(f, t, y, d=None, **kw):
    v = vel(f, t)
    return Cat(f(t), y, (1 if v >= 0 else -1) if d is None else d, gait(f(t), v), **kw)


def g_pounce(t, W, H, r):
    """The perfect stalk; the mouse leaves one moment too early."""
    F = H * .27
    mx = W * .60
    spot = mx - 1.85

    def fm(q):
        if q < 10.95:
            return trk(q, (0, -.8), (3.0, mx))
        return dash(q, 10.95, mx, 5.2, .22)

    v = vel(fm, t)
    look = trk(t, (6.0, 1), (6.25, -1), (7.7, -1), (8.0, 1))
    up = trk(t, (3.0, 0), (3.5, .8), (10.7, .8), (10.85, .1))
    nib = .02 * sin(t * 17) if 3.6 < t < 5.8 or 8.2 < t < 10.6 else 0
    m = Mouse(fm(t), F, 1, look, up=up + nib * 2, v=v if t < 3.4 or t > 10.9 else 0)
    ch = fm(t) + .42

    def fc(q):
        return trk(q, (2.6, -1.2), (4.4, spot - 1.5), (4.8, spot - 1.45), (6.12, spot - .62), (7.9, spot - .62), (9.0, spot))
    x, air, rot = fc(t), 0.0, 0.0
    p = stalk(x / STALK_L)
    p = mix(p, CROUCH, trk(t, (8.8, 0), (9.3, 1)))
    wig = smooth((t - 9.2) / .4) * (1 - smooth((t - 10.6) / .15))
    p = list(p)
    p[0] += .035 * wig * sin(t * TAU * 2.4)
    p[1] += .025 * wig * sin(t * TAU * 2.4 + 1)
    p = tuple(p)
    look_c, eye, nod, d = 1, 1, 0, 1
    if t > 10.6:
        k = clamp((t - 10.85) / .62)
        x = lerp(spot, mx - .35, k)
        back = pulse(t, 10.6, .4) * .10
        x -= back
        air = .78 * 4 * k * (1 - k)
        rot = .42 * (1 - 2 * k) * smooth(k * 6) * smooth((1 - k) * 6)
        p = mix(p, LEAP, smooth((t - 10.8) / .14))
        p = mix(p, LAND, smooth((t - 11.28) / .2))
        if t > 11.47:
            x = mx - .35 + .55 * (1 - exp(-(t - 11.47) * 5))
        p = mix(p, CROUCH, smooth((t - 11.75) / .35))
        nod = trk(t, (11.8, 0), (12.2, .5), (13.1, .5), (13.5, 0))
        p = mix(p, SIT, smooth((t - 13.0) / .55))
        look_c = trk(t, (13.3, 1), (13.7, 0), (15.3, 0), (15.7, 1))
        eye = blink(t, 14.2, 14.75)
        if t > 15.8:
            x0 = mx + .2

            def fo(q):
                return dash(q, 15.8, x0, (W - x0 + 1.2) / 2.6, .7)
            x = fo(t)
            p = mix(p, gait(x - x0, vel(fo, t)), smooth((t - 15.7) / .5))
    c = Cat(x, F, d, p, look_c, air=air, eye=eye, rot=rot, nod=nod, wag=26 if t < 10.6 or t > 13 else 0, wagf=.8)
    return dict(cat=c, mouse=m, cheese=(ch, F, 1))


def g_chase(t, W, H, r):
    """Three long passes; then the mouse has had enough."""
    lanes = (H * .60, H * .34, H * .13)
    v = (W + 3.2) / 2.0
    if t < 4.4:
        i = int(t // 2.2)
        q = t - i * 2.2
        s = 1 if i == 0 else -1

        def f(z):
            return (-.4 + v * z) if s > 0 else W + .4 - v * z
        F = lanes[i]
        return dict(cat=cat_go(lambda z: f(z) - s * 1.55, q, F, s), mouse=Mouse(f(q), F, s, v=v))
    q = t - 4.4
    F = lanes[2]
    X = W * .60

    def fm(z):
        if z < 5.1:
            return brake(z, 1.3, X, v, .5)
        return X - (z - 5.1) * 0

    def fc(z):
        return brake(z, 1.95, X - 1.22, v, .75)
    if q < 5.0:
        x = fc(q)
        p = gait(x, vel(fc, q))
        k = smooth((q - 1.2) / .15) * (1 - smooth((q - 2.1) / .4))
        p = mix(p, SKID, k)
        # nose to nose; the cat slowly leans back
        p = mix(p, mix(STAND, SKID, .55), smooth((q - 2.8) / .8))
        boo = smooth((q - 4.0) / .12)
        p = mix(p, ARCH, boo)
        air = .55 * max(0.0, sin(pi * clamp((q - 4.0) / .5)))
        c = Cat(x, F, 1, p, 1, air=air, eye=blink(q, 2.7, 3.3), wag=8, wagf=6 if boo else 1)
        d = trk(q, (1.45, 1), (1.75, -1))
        up = trk(q, (1.5, 0), (1.9, 1), (3.6, 1), (3.85, .55), (4.0, 1))
        hop = .24 * max(0.0, sin(pi * clamp((q - 3.95) / .32))) + .10 * max(0.0, sin(pi * clamp((q - 4.4) / .25)))
        m = Mouse(fm(q) - trk(q, (2.4, 0), (3.2, .10), (3.95, .10), (4.05, .2)), F, d, up=up, air=hop,
                  v=vel(fm, q) if q < 1.5 else 0, arms=trk(q, (3.85, 0), (4.0, 1)), sq=trk(q, (3.55, 0), (3.85, .8), (3.98, 0)))
        return dict(cat=c, mouse=m)
    # the tables turn
    z = q - 5.0
    x0 = X - 1.22
    if z < 1.75:
        def fb(w):
            return x0 - (dash(w, .22, 0, v, .4))
        d = trk(z, (0, 1), (.3, -1))
        p = mix(ARCH, gait(fb(z), vel(fb, z)), smooth((z - .1) / .25))
        mx0 = X - .2

        def fm2(w):
            return mx0 - dash(w, .45, 0, v, .35)
        m = Mouse(fm2(z), F, -1, up=trk(z, (.3, 1), (.55, 0)), v=vel(fm2, z), arms=1 - smooth(z / .4))
        return dict(cat=Cat(fb(z), F, d, p, air=0), mouse=m)
    z -= 1.75
    F = lanes[0]
    f = lambda w: -.9 + v * .92 * w
    return dict(cat=cat_go(f, z, F, 1, eye=1), mouse=Mouse(f(z) - 1.55, F, 1, v=v))


def g_hat(t, W, H, r):
    """The cat searches everywhere except on top of its own head."""
    F = H * .27
    X = W * .46

    def fc(q):
        if q < 11.6:
            return amble(q, 3.4, X)
        return dash(q, 11.95, X, 5.2, .4)
    x = fc(t)
    v = vel(fc, t)
    p = gait(x, v)
    sit = trk(t, (3.5, 0), (4.2, 1), (11.35, 1), (11.7, 0))
    p = mix(p, SIT, sit)
    look = trk(t, (.6, 1), (1.1, .3), (2.0, .3), (2.4, 1), (4.4, 1), (4.8, -1), (6.0, -1), (6.4, 1), (7.4, 1), (7.9, 0), (10.0, 0), (10.25, 1))
    nod = trk(t, (7.9, 0), (8.3, -.32), (9.1, -.32), (9.4, 0))
    c = Cat(x, F, 1, p, look, nod=nod, eye=blink(t, 3.8, 5.4, 8.1, 9.6, 10.8), wag=24 * sit, wagf=.6)
    hx, hy = cat_head(c)
    ry = hy + HEAD_R * .70
    rx = hx + .02 - .05 * look
    ml = -look if t < 7.3 else trk(t, (7.3, -1), (7.8, 0), (9.2, 0), (9.6, 1))
    dk = trk(t, (4.5, 0), (4.7, .9), (5.7, .9), (6.0, 0), (7.9, 0), (8.1, 1), (9.2, 1), (9.5, 0))
    up = .95
    if t < 9.75:
        md = 1 if t < 7.4 else 1
        m = Mouse(rx, ry - .16 * dk, md, ml, up=up, sq=.5 * dk, v=0, tail=.55)
    else:  # down it goes, right in front of the cat's nose
        k = clamp((t - 9.75) / .5)
        lx = X + 1.05
        ax, ay = lerp(rx, lx, k), lerp(ry - F, 0, k * k) + .30 * 4 * k * (1 - k) * .7
        if t < 11.5:
            m = Mouse(ax, F, 1 if t < 10.4 else trk(t, (10.35, 1), (10.6, -1), (11.25, -1), (11.4, 1)), air=max(0, ay),
                      up=trk(t, (9.7, .95), (9.95, 0), (10.25, 0), (10.6, 1), (11.25, 1), (11.45, 0)), v=0, tail=.5 * (1 - k),
                      arms=pulse(t, 10.7, .5))
        else:
            f = lambda q: dash(q, 11.45, lx, 5.4, .2)
            m = Mouse(f(t), F, 1, v=vel(f, t))
    return dict(cat=c, mouse=m, behind=t < 9.9)


def g_nap(t, W, H, r):
    """The cat gives up and naps; dinner tiptoes past carrying its own dinner."""
    F = H * .27
    X = W * .50

    def fc(q):
        return amble(q, 3.1, X) if q < 10 else dash(q, 17.4, X, (W - X + 1.7) / 2.3, .5)
    x = fc(t)
    p = gait(x, vel(fc, t))
    down = trk(t, (3.1, 0), (4.3, 1))
    if t < 10:
        p = mix(p, LOAF, down)
    else:
        p = mix(LOAF, BOW, smooth((t - 15.7) / .6))
        p = mix(p, gait(x, vel(fc, t)), smooth((t - 17.0) / .5))
    br = sin(t * TAU / 3.4) * down if t < 15.6 else 0
    p = list(p)
    p[4] += .014 * br
    p[1] += .006 * br
    p = tuple(p)
    eye = blink(t, 1.6)
    if t > 4:
        eye = trk(t, (4.0, 1), (4.7, 0), (11.6, 0), (11.9, .9), (12.9, .9), (13.2, 0), (15.5, 0), (15.8, 0), (16.8, 0), (17.1, 1))
    twl = pulse(t, 8.55, .3) + pulse(t, 8.95, .25) + pulse(t, 13.6, .3)
    look = trk(t, (3.4, 1), (4.2, .55), (16.8, .55), (17.2, 1))
    c = Cat(x, F, 1, p, look, eye=eye, wag=30 * trk(t, (4.5, 0), (5.5, 1), (15.5, 1), (15.8, 0)), wagf=.35, earl=twl,
            nod=.12 * down if t < 15.7 else trk(t, (15.7, .12), (16.2, -.1), (17.2, 0)))

    # the mouse walks upright on its toes, cheese held over its head
    def fm(q):
        return lin(q, (5.0, -.4), (8.6, X - .95)) if q < 8.6 else trk(q, (9.9, X - .95), (11.5, X + 1.15), (13.1, X + 1.15)) if q < 13.1 \
            else dash(q, 13.1, X + 1.15, (W - X) / 2.0, .5)
    if 4.6 < t < 16.5:
        v = vel(fm, t)
        look_m = trk(t, (8.5, 1), (8.7, .2), (9.6, .2), (9.9, 1), (11.5, 1), (11.8, -1), (12.8, -1), (13.1, 1))
        yy = F - .26  # it passes in front of the cat, a little nearer to us
        fz = 0 if 8.6 < t < 9.8 or 11.55 < t < 13.1 else 1
        mx = fm(t)
        m = Mouse(mx, yy, 1, look_m, up=.95, v=min(1.0, v) * fz + .001, ph=mx / .26, arms=1, tail=.3)
        hy = .585 * max(1.0, min(1.2, 34 / _U[0]))
        return dict(cat=c, mouse=m, cheese=(mx + .06, yy + hy + .012 * sin(TAU * mx / .26), .85), front=1)
    return dict(cat=c, mouse=None)


def g_thread(t, W, H, r):
    """A burglar on a thread, and a cat with excellent reflexes, slightly late."""
    F = H * .20
    X = W * .50

    def fc(q):
        return amble(q, 2.6, X) if q < 8 else dash(q, 15.2, X, (W - X + 1.4) / 2.4, .6)
    x = fc(t)
    p = gait(x, vel(fc, t))
    up1, _up2 = trk(t, (9.0, 0), (9.2, 1), (9.75, 1), (10.1, 0)), trk(t, (10.7, 0), (10.95, 1))
    air = 0.0
    if t < 8:
        p = mix(p, SIT, trk(t, (2.7, 0), (3.4, 1)))
    else:
        p = mix(SIT, REAR, up1)
        if up1 > 0:
            q = list(p)
            sw = sin((t - 9.1) * 13)
            q[8] += .16 * sw * up1
            q[9] += .10 * up1 * cos((t - 9.1) * 13)
            p = tuple(q)
        p = mix(p, CROUCH, trk(t, (10.35, 0), (10.75, 1), (11.0, 1), (11.1, 0)))
        if t > 11.0:
            k = clamp((t - 11.05) / .85)
            jump = mix(REAR, TUCK, smooth((k - .5) / .3))
            p = mix(CROUCH, jump, smooth((t - 11.0) / .12))
            top = min(1.35, H - F - 1.9)
            air = top * 4 * k * (1 - k)
            p = mix(p, LAND, smooth((k - .86) / .14))
            p = mix(p, SIT, smooth((t - 12.1) / .5))
            p = mix(p, gait(x, vel(fc, t)), smooth((t - 15.05) / .4))
    hy = 1.06  # height of the head when sitting
    down = H - F + .5
    low = hy + .22
    y = trk(t, (3.9, down), (6.0, low + .25), (6.5, low + .25), (6.9, low), (7.25, low + .03), (7.6, low + 1.0), (8.2, low + 1.0),
            (8.8, low + .28), (9.0, low + .28), (9.25, low + .78), (10.3, low + .55), (11.1, low + .6), (11.45, low + 1.45), (13.0, low + 1.35), (14.3, down))
    sway = .10 * sin(t * 1.9) + trk(t, (9.0, 0), (9.3, .35), (9.7, -.25), (10.2, .12), (10.6, 0)) + .28 * sin((t - 11.2) * 3.0) * exp(-max(0, t - 11.4)) * (t > 11.2)
    mx = X + .16 + sway * smooth((t - 3.9) / 1)
    tw = pulse(t, 6.95, .3) + pulse(t, 7.3, .3)
    look = trk(t, (3.0, 1), (4.6, 1), (5.0, 0), (7.4, 0), (7.6, .25), (8.2, 0), (9.0, .4), (12.1, .4), (12.6, 0), (14.8, 0), (15.2, 1))
    nod = trk(t, (7.35, 0), (7.6, -.35), (8.3, -.35), (8.6, 0), (9.0, -.3), (11.9, -.3), (12.4, 0), (12.9, 0))
    c = Cat(x, F, 1, p, look, air=air, eye=blink(t, 4.3, 5.7, 7.2, 13.2, 13.7), wag=26, wagf=.55, nod=nod, earl=tw * .8, earr=pulse(t, 6.95, .3))
    if 3.9 < t < 14.4:
        m = Mouse(mx, F + y, -1, trk(t, (11.6, -1), (12.0, 0)), hang=.45 if t < 8.9 else 1, tail=-.7)
        return dict(cat=c, mouse=m, thread=(mx, F + y + .19, mx - sway * .4))
    return dict(cat=c, mouse=None)


def g_shark(t, W, H, r):
    """Two ears cut along the bottom edge of the window like a pair of fins."""
    F = .10
    A = W * .34
    B = W * .60

    def fm(q):
        return trk(q, (0, -.4), (.01, -.4), (3.0, A)) if q < 4.6 else trk(q, (4.7, A), (7.2, B)) if q < 12 else dash(q, 13.4, B, (W - B + .8) / 1.7, .6)
    x = fm(t)
    walk_v = min(1.0, vel(fm, t))
    d = trk(t, (3.1, 1), (3.35, -1), (4.4, -1), (4.65, 1), (8.55, 1), (8.95, -1), (10.1, -1), (10.3, 1), (13.0, 1))
    up = trk(t, (0, .9), (9.45, .9), (9.6, .2), (10.9, .2), (11.3, 1))
    m = Mouse(x, F, d, trk(t, (11.3, d), (11.5, 0), (13.0, 0), (13.3, 1)) if t > 11.3 else d, up=up, v=walk_v, ph=x / .28,
              sq=trk(t, (9.4, 0), (9.6, 1), (10.6, 1), (11.0, 0)), arms=pulse(t, 12.0, .7), tail=.25)
    # sink: how far the cat is below the page edge
    sit_h = SIT[3] + SIT[6]
    if t < 9.45:
        cx = trk(t, (1.0, -.6), (3.0, A - 1.55), (4.6, A - 1.55), (7.3, B - 1.25), (8.4, B - 1.05))
        top = trk(t, (.6, -.1), (1.4, .24), (3.0, .24), (3.3, -.12), (4.9, -.12), (5.5, .26), (7.6, .26), (8.4, .52), (9.1, .52), (9.4, .02))
        top += .018 * sin(t * 3)
        y = top - sit_h - HEAD_R * 1.62
        c = Cat(cx, y, 1, SIT, trk(t, (7.6, 1), (8.0, .8)), eye=blink(t, 8.75), nod=0)
        return dict(cat=c, mouse=m)
    k = (t - 9.55) / 1.25
    if 0 <= k <= 1:
        cx = lerp(B - 1.5, B + 1.9, k)
        hgt = min(H * .62, 2.3)
        air = -1.25 + (hgt + .35) * 4 * k * (1 - k)
        rot = lerp(1.05, -1.15, k)
        p = mix(LEAP, TUCK, pulse(t, 9.55 + .25, .8) * .55)
        return dict(cat=Cat(cx, 0, 1, p, 1, air=air, rot=rot), mouse=m)
    if t > 13.6:  # the fins, sulking, follow at a respectful distance
        cx = trk(t, (13.6, B - .4), (16.2, W * .92))
        top = trk(t, (13.7, -.1), (14.3, .42), (15.4, .42), (16.0, -.1))
        return dict(cat=Cat(cx, top - sit_h - HEAD_R * 1.62, 1, SIT, .8, eye=blink(t, 14.8), earr=.5, earl=.5), mouse=m)
    return dict(cat=None, mouse=m)


def g_hole(t, W, H, r):
    """Two hunters watch one mouse hole.  One of them is the mouse."""
    F = H * .27
    X = W * .70
    S = X - 1.35
    v = (X + .5) / 1.35
    hole = trk(t, (0, 0), (.9, 1), (16.6, 1), (17.4, 0))
    tm = 2.2

    def fm(q):
        return brake(q, tm, X, v, .3)

    def fc(q):
        return brake(q - .55, tm + .1, S, v, .6)
    m = None
    x, d, p, look, eye, nod = fc(t), 1, None, 1, 1, 0
    p = gait(x, vel(fc, t))
    p = mix(p, SKID, smooth((t - 2.35) / .15) * (1 - smooth((t - 2.95) / .35)))
    p = mix(p, SIT, trk(t, (3.2, 0), (3.9, 1)))
    lean = trk(t, (9.7, 0), (10.3, 1), (10.9, 1), (11.3, 0))
    eye = blink(t, 4.8, 7.6, 11.9, 12.2)
    look = trk(t, (11.1, 1), (11.45, -1), (12.0, -1), (12.35, 1), (12.95, 1), (13.08, -1))
    q = list(p)
    q[2] += .07 * lean
    q[5] += .07 * lean
    q[6] -= .05 * lean
    p = tuple(q)
    M = S - 1.50
    air = 0.0
    if t < 2.75:
        k = smooth((t - 2.15) / .45)
        m = Mouse(fm(t), F, trk(t, (2.1, 1), (2.4, 0)), v=vel(fm, t), size=1 - .98 * k)
    elif t > 5.2:
        def fw(z):
            return trk(z, (5.4, -.4), (8.9, M)) if z < 12 else M - dash(z, 13.25, 0, 5.4, .22)
        mv = vel(fw, t)
        ml = trk(t, (11.35, 1), (11.6, .3), (12.1, .3), (12.4, 1), (13.0, 1), (13.12, -1))
        md = trk(t, (13.05, 1), (13.25, -1))
        m = Mouse(fw(t) + .05 * lean, F, md, ml, up=trk(t, (13.05, .9), (13.3, 0)), v=min(mv, .9) if t < 12 else mv, ph=None if t > 12 else fw(t) / .28,
                  tw=1)
    if t > 13.0:
        air = .22 * max(0.0, sin(pi * clamp((t - 13.02) / .32)))
        d = trk(t, (13.3, 1), (13.65, -1))

        def fo(z):
            return S - dash(z, 13.55, 0, 5.0, .45)
        x = fo(t)
        p = mix(p, ARCH, .7 * pulse(t, 13.0, .5))
        p = mix(p, gait(x, vel(fo, t)), smooth((t - 13.3) / .3))
    c = Cat(x, F, d, p, look, air=air, eye=eye, wag=26 if t < 13 else 0, wagf=.5, nod=nod)
    peek = t > 14.6
    return dict(cat=c, mouse=m, hole=(X, F, hole), eyes=(X, F, clamp(min((t - 15.1) * 4, (16.5 - t) * 5)) * blink(t, 15.8)) if peek else None)


def g_tail(t, W, H, r):
    """Role reversal: the mouse stalks the tip of the cat's tail."""
    F = H * .27
    X = W * .56

    def fc(q):
        return amble(q, 2.9, X) if q < 8 else dash(q, 11.65, X, 5.4, .35)
    x = fc(t)
    p = gait(x, vel(fc, t))
    tailtip = X - 1.10
    M = tailtip - .62
    if t < 8:
        p = mix(p, SIT, trk(t, (2.8, 0), (3.5, 1)))
    else:
        p = SIT
    boo = 10.72
    air = 0
    if t > boo:
        k = clamp((t - boo) / .62)
        air = min(1.15, H - F - 1.4) * 4 * k * (1 - k)
        p = mix(SIT, ARCH, smooth((t - boo) / .12))
        p = mix(p, gait(x, vel(fc, t)), smooth((t - 11.6) / .3))
    look = trk(t, (3.6, 1), (4.1, .35), (5.6, .35), (6.0, 1))
    tense = trk(t, (7.0, 1), (7.4, .25), (8.4, .25), (8.8, 1.2))
    c = Cat(x, F, 1, p, look, air=air, eye=blink(t, 3.4, 5.1, 7.7, 9.5), wag=34 * tense if t < boo else 6, wagf=.55 if t < boo else 7)

    def fm(q):
        if q < 10.35:
            return trk(q, (3.8, -.4), (5.6, M - .55), (6.9, M - .55), (8.4, M))
        return lerp(M, tailtip - .12, clamp((q - 10.35) / .35)) if q < 13.9 else dash(q, 13.9, tailtip - .12, (W - tailtip) / 1.9, .5)
    m = None
    if t > 3.7:
        mx = fm(t)
        wig = smooth((t - 8.6) / .3) * (1 - smooth((t - 10.1) / .15))
        k = clamp((t - 10.35) / .35)
        ma = .30 * 4 * k * (1 - k)
        cheer = 0
        if 11.9 < t < 13.6:
            cheer = .17 * abs(sin((t - 11.9) * pi / .425))
        m = Mouse(mx + .022 * wig * sin(t * TAU * 2.6), F, 1, up=trk(t, (3.8, 0), (5.7, .0), (6.0, .8), (6.7, .8), (7.0, 0), (11.2, 0), (11.7, 1), (13.6, 1), (13.9, .9)),
                  v=min(1.0, vel(fm, t)) if t < 8.6 or t > 13.8 else (2.0 if 0 < k < 1 else 0), air=ma + cheer, sq=.6 * wig + trk(t, (7, 0), (7.4, .7), (8.5, .7), (8.7, 0)),
                  arms=trk(t, (11.7, 0), (11.95, 1), (13.5, 1), (13.8, 0)), ph=mx / .3 if not 0 < k < 1 else .25, tail=.35 if wig else 0)
    return dict(cat=c, mouse=m)


# quiet interludes -----------------------------------------------------------
def i_sit(t, W, H, r):
    """The cat sits down and looks at the emptiness. The emptiness wins."""
    F = H * .27
    X = W * (.30 + .3 * r[0])

    def fc(q):
        return amble(q, 2.6, X) if q < 6 else dash(q, 9.7, X, (W - X + 1.4) / 2.2, .6)
    x = fc(t)
    s = trk(t, (2.6, 0), (3.3, 1), (9.5, 1), (10.0, 0))
    look = trk(t, (3.6, 1), (4.2, 0), (7.4, 0), (7.9, -.8), (8.7, -.8), (9.3, 1))
    c = Cat(x, F, 1, mix(gait(x, vel(fc, t)), SIT, s), look, eye=blink(t, 5.0, 6.9, 8.3), wag=26 * s, wagf=.45, earr=pulse(t, 6.0, .3) * .8)
    return dict(cat=c)


def i_peek(t, W, H, r):
    """Somebody checks whether you are back yet."""
    F = H * (.18 + .3 * r[0])
    x = trk(t, (.3, -1.0), (2.2, -.02), (7.9, -.02), (9.4, -1.1))
    look = trk(t, (2.3, 1), (2.8, .1), (5.2, .1), (5.7, .9), (7.0, .9), (7.4, .2))
    c = Cat(x, F, 1, mix(stalk(x / STALK_L), mix(STAND, CROUCH, .35), .6), look, eye=blink(t, 3.5, 4.9, 7.6), earl=pulse(t, 4.2, .3), earr=pulse(t, 6.4, .3),
            nod=trk(t, (2.6, 0), (3.1, .22), (5.2, .22), (5.7, 0)))
    f = lambda q: W * .72 + dash(q, 6.3, 0, 5.2, .25)
    g = lambda q: trk(q, (.0, W + .5), (1.9, W * .72)) if q < 5 else f(q)
    if t < 8.8:
        m = Mouse(g(t), F, trk(t, (6.1, -1), (6.3, 1)), trk(t, (2.4, -1), (2.7, 1), (4.0, 1), (4.3, -1), (6.0, -1), (6.2, 1)),
                  up=trk(t, (1.9, 0), (2.3, .95), (6.0, .95), (6.25, 0)), v=vel(g, t))
        return dict(cat=c, mouse=m)
    return dict(cat=c)


def i_mouse(t, W, H, r):
    """The mouse has the whole page to itself, and washes its face."""
    F = H * .27
    X = W * (.35 + .3 * r[0])
    f = lambda q: brake(q, 2.0, X, (X + .7) / 1.75, .5) if q < 5 else X + dash(q, 9.6, 0, max(4.6, (W - X + 1) / 1.9), .3)
    wash = 3.6 < t < 5.8
    m = Mouse(f(t), F, trk(t, (6.6, 1), (6.9, -1), (8.4, -1), (8.7, 1)), trk(t, (2.4, 1), (2.7, 0), (6.4, 0), (6.7, -1), (8.4, -1), (8.7, 1)),
              up=trk(t, (2.1, 0), (2.5, 1), (9.3, 1), (9.55, 0)), v=vel(f, t), arms=(.75 + .5 * sin(t * 13)) if wash else 0, sq=.12 * sin(t * 13) if wash else 0)
    return dict(mouse=m)


GAGS = ((g_pounce, 18.9), (g_chase, 13.6), (g_hat, 14.0), (g_nap, 20.0), (g_thread, 18.2), (g_shark, 16.4), (g_hole, 17.6), (g_tail, 16.4))
QUIET = ((i_sit, 12.6), (i_peek, 9.3), (i_mouse, 11.7))
PATTERN = (0, 1, 2, 0, 1, 2, 0, 1)  # one interlude after every gag
CYCLE = sum(g[1] for g in GAGS) + sum(QUIET[i][1] for i in PATTERN)
_U = [40.0]
_order_cache = {}


def _order(cycle):
    got = _order_cache.get(cycle)
    if got is None:
        rnd = random.Random(cycle * 7919 + 17)
        seq = list(range(len(GAGS)))
        rnd.shuffle(seq)
        # the last gag of the cycle before is known from its own seed
        if cycle > 0:
            prev = list(range(len(GAGS)))
            random.Random((cycle - 1) * 7919 + 17).shuffle(prev)
            if seq[0] in prev[-2:]:
                seq.append(seq.pop(0))
        k = rnd.randrange(8)
        got = [(g, PATTERN[(k + i) % 8], rnd.random() < .5, rnd.random() < .5, (rnd.random(), rnd.random())) for i, g in enumerate(seq)]
        if len(_order_cache) > 8:
            _order_cache.clear()
        _order_cache[cycle] = got
    return got


def locate(t):
    """-> (scene function, local time, duration, mirrored, seeded numbers)"""
    t = max(0.0, t)
    cycle = int(t // CYCLE)
    q = t - cycle * CYCLE
    for g, i, m1, m2, r in _order(cycle):
        f, dur = GAGS[g]
        if q < dur:
            return f, q, dur, m1, r
        q -= dur
        f, dur = QUIET[i]
        if q < dur:
            return f, q, dur, m2, r
        q -= dur
    return i_sit, 0.0, 12.6, False, (.5, .5)


def unit(width, height):
    return min(width * 2 * .125, height * 4 * .30)


# ------------------------------------------------------------------ putting it on the page
_BLANK = (" ", None, None)
# Bits of a cell, two dots wide and four high: the left column first, from the top
_LEFT, _RIGHT = 0x0F, 0xF0
_QUADS = " \u2598\u259d\u2580\u2596\u258c\u259e\u259b\u2597\u259a\u2590\u259c\u2584\u2599\u259f\u2588"


def _glyphs():
    """For every pattern of dots the solid shape that is closest to it."""
    shapes = {}
    for v, char in enumerate(_QUADS):
        shapes[(0x03 if v & 1 else 0) | (0x30 if v & 2 else 0) | (0x0C if v & 4 else 0) | (0xC0 if v & 8 else 0)] = char
    shapes[0x88], shapes[0xEE] = "\u2582", "\u2586"
    return [shapes[min(shapes, key=lambda m: ((m ^ v).bit_count(), -m.bit_count()))] for v in range(256)]


_GLYPHS = _glyphs()


def _dots(rows, s):
    v = 0
    for i, row in enumerate(rows):
        pair = row >> s & 3
        v |= (pair & 1) << i | (pair >> 1) << i + 4
    return v


def render(scene_f, t, mirror, r, width, height, light):
    W2, H4 = width * 2, height * 4
    u = unit(width, height)
    _U[0] = u
    W, H = W2 / u, H4 / u
    sc = scene_f(t, W, H, r)
    ink_c, ink_m, ink_a = INK[bool(light)]
    Y0 = H4 - 1.0

    def flip(a):
        if a is not None and mirror:
            a.x = W - a.x
            a.d = -a.d
            a.look = -a.look
            if isinstance(a, Cat):
                a.earl, a.earr = a.earr, a.earl
        return a
    fx = (lambda x: W - x) if mirror else (lambda x: x)

    A, B, C = Layer(H4), Layer(H4), Layer(H4)
    c, m = flip(sc.get("cat")), flip(sc.get("mouse"))
    if sc.get("hole"):
        x, y, k = sc["hole"]
        if k > 0:
            draw_hole(A, fx(x), y, u, Y0, k)
    if c is not None and -2.2 < c.x < W + 2.2:
        past = [c]
        for i in (1, 2, 3):
            q = scene_f(max(0.0, t - .075 * i), W, H, r).get("cat")
            past.append(q or past[-1])
        body = Layer(H4)
        head = draw_cat(body, c, past, t, u, Y0)
        body.cut(head, 0)
        body.add(head)
        A.add(body)
    if m is not None:
        draw_mouse(B, m, t, u, Y0)
        if sc.get("behind"):
            B.cut(A, 1)
    if sc.get("cheese"):
        x, y, k = sc["cheese"]
        draw_cheese(C, fx(x), y, u, Y0, k)
        B.cut(C, 0)
    if sc.get("eyes") and sc["eyes"][2] > .3:
        x, y, k = sc["eyes"]
        for s in (-1, 1):
            C.disc((fx(x) + s * .065) * u, Y0 - (y + .17) * u, max(.9, .028 * u))
    if sc.get("thread"):
        x, y, xt = sc["thread"]
        B.limb(fx(x) * u, Y0 - y * u, .4, fx(xt) * u, -2, .4)
    A.cut(B, 1)
    A.cut(C, 1)

    rows = []
    mask = (1 << W2) - 1
    ra, rb, rc = A.rows, B.rows, C.rows
    for cy in range(height):
        row = [_BLANK] * width
        rows.append(row)
        y = cy * 4
        a4 = [(ra[y + i] >> OFF) & mask for i in range(4)]
        b4 = [(rb[y + i] >> OFF) & mask for i in range(4)]
        c4 = [(rc[y + i] >> OFF) & mask for i in range(4)]
        bc = b4[0] | b4[1] | b4[2] | b4[3] | c4[0] | c4[1] | c4[2] | c4[3]
        al = a4[0] | a4[1] | a4[2] | a4[3] | bc
        if not al:
            continue
        lo = ((al & -al).bit_length() - 1) // 2
        hi = (al.bit_length() - 1) // 2
        for x in range(lo, hi + 1):
            s = x * 2
            if not (al >> s) & 3:
                continue
            va, vb, vc = _dots(a4, s), _dots(b4, s), _dots(c4, s)
            front, ink = (vc, ink_a) if vc.bit_count() > vb.bit_count() else (vb, ink_m)
            every = va | vb | vc
            char, back = _GLYPHS[every], None
            if front and va.bit_count() >= 2 and every.bit_count() >= 6:
                # One in front of the other: both colours in one cell
                char, back = _GLYPHS[front], ink_c
            elif front.bit_count() * 2 < va.bit_count():
                ink = ink_c
            if char == "\u2588":
                # The background fills the whole row, so no gaps show between rows
                char, back = " ", ink
            if char != " " or back:
                row[x] = (char, ink if char != " " else None, back)
    return rows


def draw(t, width, height, light):
    f, q, _, mirror, r = locate(float(t))
    return render(f, q, mirror, r, width, height, light)
