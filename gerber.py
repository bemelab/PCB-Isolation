"""RS-274X Gerber reader: converts a layer into Clipper integer polygons.

All lengths are converted to mm and handed to Clipper as integers using SCALE.
Warnings are stored as (key, args) tuples and translated when displayed (see i18n).
"""
import math
import re
from dataclasses import dataclass, field

import pyclipper as pc

SCALE = 1_000_000          # 1 Clipper unit = 1 nm
ARC_TOL = 0.002            # mm; chord error when splitting arcs/circles into segments
OFFSET_TOL = 0.0005        # mm; chord error of round joins in tool path offsets
# Clipper rounds the number of steps per join, so the real chord error can reach
# about 2.25 x OFFSET_TOL; rounding G-code to 3 decimals adds another ~0.7 um.
OFFSET_MARGIN = 0.003      # mm; safety margin added to the isolation offset


def S(v):
    return int(round(v * SCALE))


def to_int(pts):
    return [(S(x), S(y)) for x, y in pts]


def to_mm(path):
    return [(x / SCALE, y / SCALE) for x, y in path]


def arc_steps(r, sweep, tol=ARC_TOL):
    if r <= tol:
        return max(2, int(abs(sweep) / (math.pi / 4)) + 1)
    a = 2 * math.acos(max(-1.0, 1 - tol / r))
    return max(2, int(math.ceil(abs(sweep) / a)))


def circle(cx, cy, r):
    n = max(12, arc_steps(r, 2 * math.pi))
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n))
            for i in range(n)]


def rectangle(cx, cy, w, h):
    return [(cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2),
            (cx + w / 2, cy + h / 2), (cx - w / 2, cy + h / 2)]


def rotate(pts, degrees):
    if not degrees:
        return pts
    a = math.radians(degrees)
    c, s = math.cos(a), math.sin(a)
    return [(x * c - y * s, x * s + y * c) for x, y in pts]


def convex_hull(pts):
    pts = sorted(set(map(tuple, pts)))
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _add(c, paths, kind):
    n = 0
    for p in paths:
        if len(p) >= 3:
            try:
                c.AddPath(p, kind, True)
                n += 1
            except pc.ClipperException:
                pass
    return n


def boolean(op, subject, clip, tree=False):
    """Clipper boolean operation (NonZero fill). Returns a PolyTree if tree=True."""
    c = pc.Pyclipper()
    n = _add(c, subject, pc.PT_SUBJECT) + _add(c, clip, pc.PT_CLIP)
    if n == 0:
        return pc.PyPolyNode() if tree else []
    if tree:
        return c.Execute2(op, pc.PFT_NONZERO, pc.PFT_NONZERO)
    return c.Execute(op, pc.PFT_NONZERO, pc.PFT_NONZERO)


def union(paths, tree=False):
    return boolean(pc.CT_UNION, paths, [], tree)


def offset(paths, d_mm):
    """Offsets closed polygons by d_mm with round joins."""
    o = pc.PyclipperOffset(2.0, S(OFFSET_TOL))
    n = 0
    for p in paths:
        if len(p) >= 3:
            o.AddPath(p, pc.JT_ROUND, pc.ET_CLOSEDPOLYGON)
            n += 1
    return o.Execute(S(d_mm)) if n else []


def stroke(path, r_mm):
    """Sweeps an open integer path with a circle of radius r_mm (round ends)."""
    ip = []
    for p in path:
        if not ip or ip[-1] != p:
            ip.append(p)
    if len(ip) == 1:
        return [to_int(circle(ip[0][0] / SCALE, ip[0][1] / SCALE, r_mm))]
    o = pc.PyclipperOffset(2.0, S(ARC_TOL))
    o.AddPath(ip, pc.JT_ROUND, pc.ET_OPENROUND)
    return o.Execute(S(r_mm))


def positive(path):
    return path if pc.Area(path) >= 0 else path[::-1]


def translate(paths, dx, dy):
    return [[(x + dx, y + dy) for x, y in p] for p in paths]


class Aperture:
    def __init__(self, paths, circle_dia=None):
        self.paths = paths
        self.circle_dia = circle_dia         # diameter (mm) if a plain circle without hole
        self.hull = convex_hull([p for path in paths for p in path])


@dataclass
class Layer:
    paths: list = field(default_factory=list)        # merged copper (Clipper integers)
    warnings: list = field(default_factory=list)     # [(key, args)]
    draw_widths: dict = field(default_factory=dict)  # diameter (mm) -> total drawn length
    counts: dict = field(default_factory=dict)


def eval_expr(s, variables):
    """Aperture macro arithmetic: + - x / ( ) and $n variables."""
    tok = re.findall(r'\$\d+|\d+\.?\d*|\.\d+|[-+xX/()]', s)
    pos = 0

    def atom():
        nonlocal pos
        if pos >= len(tok):
            return 0.0
        t = tok[pos]
        pos += 1
        if t == '(':
            v = add()
            pos += 1
            return v
        if t == '-':
            return -atom()
        if t == '+':
            return atom()
        if t[0] == '$':
            return variables.get(int(t[1:]), 0.0)
        return float(t)

    def mul():
        nonlocal pos
        v = atom()
        while pos < len(tok) and tok[pos] in 'xX/':
            op = tok[pos]
            pos += 1
            r = atom()
            v = v / r if op == '/' else v * r
        return v

    def add():
        nonlocal pos
        v = mul()
        while pos < len(tok) and tok[pos] in '+-':
            op = tok[pos]
            pos += 1
            r = mul()
            v = v + r if op == '+' else v - r
        return v
    return add()


class GerberParser:
    def __init__(self):
        self.unit = 1.0                  # file unit in mm
        self.fmt = (4, 6)                # integer, decimal digits
        self.zero = 'L'                  # L: leading zeros omitted, T: trailing
        self.incremental = False
        self.macros = {}
        self.apertures = {}
        self.ap = None
        self.x = self.y = 0.0
        self.interp = 1                  # 1 linear, 2 CW arc, 3 CCW arc
        self.multi_quadrant = True
        self.region = False
        self.dark = True
        self.last_op = None
        self.result = []
        self.pending = []
        self.line = []
        self.line_ap = None
        self.contour = []
        self.done = False
        self.warnings = []
        self.widths = {}
        self.counts = {'flash': 0, 'draw': 0, 'arc': 0, 'region': 0}

    def warn(self, key, *args):
        if (key, args) not in self.warnings:
            self.warnings.append((key, args))

    # ---------------------------------------------------------------- main loop
    def parse(self, text):
        text = text.replace('\r', '').replace('\n', '')
        for k, part in enumerate(text.split('%')):
            commands = [c for c in part.split('*') if c.strip()]
            if not commands:
                continue
            if k % 2 == 1:
                self._extended(commands)
            else:
                for c in commands:
                    if self.done:
                        break
                    self._function(c.strip())
        self._flush()
        return Layer(self.result, self.warnings, self.widths, self.counts)

    # ------------------------------------------------- extended commands (%..%)
    def _extended(self, commands):
        first = commands[0].strip()
        if first.startswith('AM'):
            self.macros[first[2:].strip()] = commands[1:]
            return
        for c in commands:
            c = c.strip()
            code = c[:2]
            if code == 'FS':
                m = re.match(r'FS([LT]?)([AI]?)X(\d)(\d)Y(\d)(\d)', c)
                if m:
                    self.zero = m.group(1) or 'L'
                    self.incremental = m.group(2) == 'I'
                    self.fmt = (int(m.group(3)), int(m.group(4)))
            elif code == 'MO':
                self.unit = 25.4 if c[2:4] == 'IN' else 1.0
            elif code == 'AD':
                self._aperture_definition(c)
            elif code == 'LP':
                self._flush()
                self.dark = c[2:3] != 'C'
            elif code == 'IP':
                if 'NEG' in c:
                    self.warn('w_ipneg')
            elif code == 'SR':
                m = re.match(r'SRX(\d+)Y(\d+)', c)
                if m and (int(m.group(1)) > 1 or int(m.group(2)) > 1):
                    self.warn('w_sr')
            elif code == 'AB':
                self.warn('w_ab')
            elif code in ('LM', 'LR', 'LS'):
                if c not in ('LMN', 'LR0', 'LR0.0', 'LS1', 'LS1.0'):
                    self.warn('w_xform', code)
            elif code in ('MI', 'SF', 'OF', 'AS', 'IR'):
                if not re.fullmatch(r'MIA0B0|SFA1(\.0+)?B1(\.0+)?|OFA0(\.0+)?B0(\.0+)?|ASAXBY|IR0', c):
                    self.warn('w_old', code)
            # LN, TF, TA, TO, TD, IN are ignored

    def _aperture_definition(self, c):
        m = re.match(r'ADD(\d+)([A-Za-z_.$][\w.$\-]*)(?:,(.*))?$', c)
        if not m:
            self.warn('w_bad_ad', c[:30])
            return
        number, name = int(m.group(1)), m.group(2)
        try:
            par = [float(v) for v in m.group(3).split('X')] if m.group(3) else []
        except ValueError:
            self.warn('w_bad_ad', c[:30])
            return
        u = self.unit
        hole = 0.0
        circle_dia = None
        if name == 'C' and par:
            shape = [to_int(circle(0, 0, par[0] * u / 2))] if par[0] > 0 else []
            hole = par[1] * u if len(par) > 1 else 0
            if not hole:
                circle_dia = par[0] * u
        elif name == 'R' and len(par) >= 2:
            shape = [to_int(rectangle(0, 0, par[0] * u, par[1] * u))]
            hole = par[2] * u if len(par) > 2 else 0
        elif name == 'O' and len(par) >= 2:
            w, h = par[0] * u, par[1] * u
            r = min(w, h) / 2
            if w >= h:
                a, b = (-(w - h) / 2, 0), ((w - h) / 2, 0)
            else:
                a, b = (0, -(h - w) / 2), (0, (h - w) / 2)
            shape = stroke(to_int([a, b]), r)
            hole = par[2] * u if len(par) > 2 else 0
        elif name == 'P' and len(par) >= 2:
            r, n = par[0] * u / 2, max(3, int(par[1]))
            pts = [(r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n))
                   for i in range(n)]
            shape = [to_int(rotate(pts, par[2] if len(par) > 2 else 0))]
            hole = par[3] * u if len(par) > 3 else 0
        elif name in self.macros:
            shape = self._macro(self.macros[name], par)
        else:
            self.warn('w_unknown_template', name)
            return
        if hole > 0:
            shape = boolean(pc.CT_DIFFERENCE, shape, [to_int(circle(0, 0, hole / 2))])
        self.apertures[number] = Aperture(shape, circle_dia)

    def _macro(self, primitives, par):
        variables = {i + 1: v for i, v in enumerate(par)}
        u = self.unit
        geo = []

        def apply(shapes, exposure_on):
            nonlocal geo
            shapes = [positive(to_int(s)) for s in shapes]
            geo = boolean(pc.CT_UNION if exposure_on else pc.CT_DIFFERENCE, geo, shapes)

        for raw in primitives:
            raw = raw.strip()
            if not raw or re.match(r'0(\s|$)', raw):       # comment primitive
                continue
            raw = raw.replace(' ', '')
            if raw.startswith('$'):                        # variable assignment
                m = re.match(r'\$(\d+)=(.*)', raw)
                if m:
                    variables[int(m.group(1))] = eval_expr(m.group(2), variables)
                continue
            v = [eval_expr(f, variables) for f in raw.split(',')]
            code = int(v[0])
            v = v[1:]
            try:
                if code == 1:                              # circle
                    rot = v[4] if len(v) > 4 else 0
                    cx, cy = rotate([(v[2] * u, v[3] * u)], rot)[0]
                    apply([circle(cx, cy, v[1] * u / 2)], v[0] != 0)
                elif code in (2, 20):                      # vector line
                    w = v[1] * u
                    x1, y1, x2, y2 = (t * u for t in v[2:6])
                    length = math.hypot(x2 - x1, y2 - y1) or 1e-12
                    nx, ny = -(y2 - y1) / length * w / 2, (x2 - x1) / length * w / 2
                    pts = [(x1 + nx, y1 + ny), (x1 - nx, y1 - ny), (x2 - nx, y2 - ny), (x2 + nx, y2 + ny)]
                    apply([rotate(pts, v[6] if len(v) > 6 else 0)], v[0] != 0)
                elif code == 21:                           # center line (rectangle)
                    pts = rectangle(v[3] * u, v[4] * u, v[1] * u, v[2] * u)
                    apply([rotate(pts, v[5] if len(v) > 5 else 0)], v[0] != 0)
                elif code == 22:                           # lower-left line (deprecated)
                    w, h, x, y = (t * u for t in v[1:5])
                    pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
                    apply([rotate(pts, v[5] if len(v) > 5 else 0)], v[0] != 0)
                elif code == 4:                            # outline
                    n = int(v[1])
                    pts = [(v[2 + 2 * i] * u, v[3 + 2 * i] * u) for i in range(n + 1)]
                    rot = v[4 + 2 * n] if len(v) > 4 + 2 * n else 0
                    apply([rotate(pts, rot)], v[0] != 0)
                elif code == 5:                            # regular polygon
                    n, cx, cy, r = int(v[1]), v[2] * u, v[3] * u, v[4] * u / 2
                    pts = [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n))
                           for i in range(n)]
                    apply([rotate(pts, v[5] if len(v) > 5 else 0)], v[0] != 0)
                elif code == 7:                            # thermal
                    cx, cy, od, inner, gap = (t * u for t in v[0:5])
                    rot = v[5] if len(v) > 5 else 0
                    ring = boolean(pc.CT_DIFFERENCE, [to_int(circle(cx, cy, od / 2))],
                                   [to_int(circle(cx, cy, inner / 2))])
                    cross = [positive(to_int(rectangle(cx, cy, od * 1.1, gap))),
                             positive(to_int(rectangle(cx, cy, gap, od * 1.1)))]
                    thermal = boolean(pc.CT_DIFFERENCE, ring, cross)
                    a = math.radians(rot)
                    c_, s_ = math.cos(a), math.sin(a)
                    thermal = [[(int(round(x * c_ - y * s_)), int(round(x * s_ + y * c_))) for x, y in p]
                               for p in thermal]
                    geo = boolean(pc.CT_UNION, geo, thermal)
                else:
                    self.warn('w_macro_prim', code)
            except (IndexError, ValueError):
                self.warn('w_macro_missing', raw[:30])
        return geo

    # ------------------------------------------------------------ function codes
    def _coordinate(self, s):
        ni, nd = self.fmt
        negative = s.startswith('-')
        s = s.lstrip('+-')
        if '.' in s:
            v = float(s)
        else:
            if self.zero == 'T':
                s = s.ljust(ni + nd, '0')
            v = int(s or '0') / 10 ** nd
        return (-v if negative else v) * self.unit

    def _function(self, c):
        if re.match(r'G0*4(\D|$)', c):                     # comment
            return
        x = y = None
        i = j = 0.0
        op = None
        for letter, value in re.findall(r'([GDMXYIJ])([+-]?[0-9.]+)', c):
            if letter == 'G':
                g = int(float(value))
                if g in (1, 2, 3):
                    self.interp = g
                elif g == 36:
                    self._flush_line()
                    self.region = True
                    self.contour = []
                elif g == 37:
                    self._close_contour()
                    self.region = False
                    self.counts['region'] += 1
                elif g == 74:
                    self.multi_quadrant = False
                elif g == 75:
                    self.multi_quadrant = True
                elif g == 70:
                    self.unit = 25.4
                elif g == 71:
                    self.unit = 1.0
                elif g == 90:
                    self.incremental = False
                elif g == 91:
                    self.incremental = True
            elif letter == 'D':
                d = int(float(value))
                if d >= 10:
                    self._flush_line()
                    self.ap = self.apertures.get(d)
                    if self.ap is None:
                        self.warn('w_undef_ap', d)
                else:
                    op = d
            elif letter == 'M':
                if int(float(value)) in (0, 2):
                    self.done = True
            elif letter == 'X':
                x = self._coordinate(value)
            elif letter == 'Y':
                y = self._coordinate(value)
            elif letter == 'I':
                i = self._coordinate(value)
            elif letter == 'J':
                j = self._coordinate(value)
        if op is None and x is None and y is None:
            return
        if op is None:                                     # deprecated modal D code
            op = self.last_op
            if op is None:
                return
        self.last_op = op
        if self.incremental:
            nx = self.x + (x or 0.0)
            ny = self.y + (y or 0.0)
        else:
            nx = self.x if x is None else x
            ny = self.y if y is None else y
        if op == 1:
            if self.interp == 1:
                pts = [(nx, ny)]
            else:
                pts = self._arc(self.x, self.y, nx, ny, i, j, self.interp == 2)
                self.counts['arc'] += 1
            if self.region:
                if not self.contour:
                    self.contour = [(self.x, self.y)]
                self.contour += pts
            elif self.ap is not None:
                if not self.line:
                    self.line = [(self.x, self.y)]
                    self.line_ap = self.ap
                self.line += pts
                self.counts['draw'] += 1
                if self.ap.circle_dia is not None:
                    previous = [(self.x, self.y)] + pts
                    length = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(previous, pts))
                    self.widths[self.ap.circle_dia] = self.widths.get(self.ap.circle_dia, 0) + length
        elif op == 2:
            if self.region:
                self._close_contour()
            else:
                self._flush_line()
        elif op == 3:
            self._flush_line()
            if self.region:
                self.warn('w_flash_region')
            elif self.ap is not None:
                self.pending += translate(self.ap.paths, S(nx), S(ny))
                self.counts['flash'] += 1
        self.x, self.y = nx, ny

    def _arc(self, x0, y0, x1, y1, i, j, clockwise):
        """Splits an arc into points (start excluded, end included)."""
        two_pi = 2 * math.pi
        if self.multi_quadrant:
            cx, cy = x0 + i, y0 + j
            a0 = math.atan2(y0 - cy, x0 - cx)
            a1 = math.atan2(y1 - cy, x1 - cx)
            if abs(x1 - x0) < 1e-9 and abs(y1 - y0) < 1e-9:
                sweep = -two_pi if clockwise else two_pi   # start = end: full circle
            elif clockwise:
                sweep = -((a0 - a1) % two_pi)
            else:
                sweep = (a1 - a0) % two_pi
        else:
            # Single quadrant: I/J are unsigned, pick the center giving an arc <= 90 degrees
            best = None
            for si in (1, -1):
                for sj in (1, -1):
                    cx, cy = x0 + si * abs(i), y0 + sj * abs(j)
                    a0 = math.atan2(y0 - cy, x0 - cx)
                    a1 = math.atan2(y1 - cy, x1 - cx)
                    sw = -((a0 - a1) % two_pi) if clockwise else (a1 - a0) % two_pi
                    err = abs(math.hypot(x0 - cx, y0 - cy) - math.hypot(x1 - cx, y1 - cy))
                    if abs(sw) > math.pi / 2 + 1e-6:
                        err += 1e9
                    if best is None or err < best[0]:
                        best = (err, cx, cy, a0, sw)
            _, cx, cy, a0, sweep = best
        r0 = math.hypot(x0 - cx, y0 - cy)
        r1 = math.hypot(x1 - cx, y1 - cy)
        n = arc_steps(max(r0, r1), sweep)
        pts = []
        for k in range(1, n):
            t = k / n
            r = r0 + (r1 - r0) * t
            a = a0 + sweep * t
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        pts.append((x1, y1))
        return pts

    # -------------------------------------------------------------- accumulation
    def _flush_line(self):
        pts, ap = self.line, self.line_ap
        self.line = []
        if not pts or ap is None or not ap.paths:
            return
        ip = to_int(pts)
        if ap.circle_dia is not None:
            self.pending += stroke(ip, ap.circle_dia / 2)
        else:
            # Non-circular aperture: sweep its convex hull along each segment
            if len(ip) == 1:
                ip = ip * 2
            for a, b in zip(ip, ip[1:]):
                hull = convex_hull([(x + a[0], y + a[1]) for x, y in ap.hull] +
                                   [(x + b[0], y + b[1]) for x, y in ap.hull])
                if len(hull) >= 3:
                    self.pending.append(hull)

    def _close_contour(self):
        c = self.contour
        self.contour = []
        if len(c) >= 3:
            self.pending.append(positive(to_int(c)))

    def _flush(self):
        """Merges pending objects into the result with the current polarity."""
        self._flush_line()
        if self.region:
            self._close_contour()
        if not self.pending:
            return
        op = pc.CT_UNION if self.dark else pc.CT_DIFFERENCE
        self.result = boolean(op, self.result, self.pending)
        self.pending = []


def read_gerber(filename):
    with open(filename, 'r', encoding='latin-1') as f:
        return GerberParser().parse(f.read())
