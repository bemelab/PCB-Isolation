"""Tool path computation: isolation passes, holes and board outline."""
import math
from dataclasses import dataclass, field

import pyclipper as pc

from gerber import SCALE, OFFSET_MARGIN, S, to_mm, offset, union, read_gerber
from excellon import read_excellon


@dataclass
class Settings:
    tool_dia: float = 0.2           # mm; for a V-bit, the effective width at cut depth
    cut_depth: float = 0.05         # mm; isolation cut depth (entered as a positive number)
    safe_z: float = 2.0             # mm
    feed: float = 200.0             # mm/min
    plunge: float = 60.0            # mm/min
    rpm: int = 12000                # spindle speed
    passes: int = 2                 # number of isolation passes
    overlap: float = 25.0           # %; overlap between passes
    drill_depth: float = 1.8        # mm
    drill_plunge: float = 80.0      # mm/min
    outline_dia: float = 2.0        # mm; end mill diameter for the outline
    outline_depth: float = 1.8      # mm
    outline_step: float = 0.6       # mm; depth per outline pass
    outline_feed: float = 150.0     # mm/min
    profile: str = 'GRBL'           # GRBL | Mach3 | LinuxCNC
    mirror: bool = False            # mirror X for the bottom layer
    zero_origin: bool = True        # move the lower-left corner to X0 Y0


@dataclass
class Result:
    copper: list = field(default_factory=list)      # transformed copper (integers)
    isolation: list = field(default_factory=list)   # [pass][path] -> [(x, y) mm], closed
    outline: list = field(default_factory=list)     # [(x, y) mm] closed paths
    holes: list = field(default_factory=list)       # [(diameter, x, y)] mm
    warnings: list = field(default_factory=list)    # [(prefix_key, key, args)]
    bbox: tuple = (0, 0, 0, 0)                      # mm
    offsets: list = field(default_factory=list)     # offset distance of each pass (mm)


MIN_PATH_SIZE = 0.002   # mm; offset leftovers smaller than this are dropped (they would be a bare plunge)

def order_paths(paths, start=(0.0, 0.0)):
    """Nearest-neighbour ordering of closed paths; each starts at its nearest vertex."""
    remaining = list(paths)
    ordered = []
    px, py = start
    while remaining:
        k = min(range(len(remaining)),
                key=lambda t: (remaining[t][0][0] - px) ** 2 + (remaining[t][0][1] - py) ** 2)
        p = remaining.pop(k)
        b = min(range(len(p)), key=lambda t: (p[t][0] - px) ** 2 + (p[t][1] - py) ** 2)
        p = p[b:] + p[:b]
        ordered.append(p)
        px, py = p[0]
    return ordered


def order_points(points, start=(0.0, 0.0)):
    remaining = list(points)
    ordered = []
    px, py = start
    while remaining:
        k = min(range(len(remaining)), key=lambda t: (remaining[t][0] - px) ** 2 + (remaining[t][1] - py) ** 2)
        px, py = remaining.pop(k)
        ordered.append((px, py))
    return ordered


def count_outers(paths):
    return sum(1 for p in paths if pc.Area(p) > 0)


def is_speck(path):
    """True for a path so small that every point rounds to (almost) one G-code coordinate."""
    xs = [p[0] for p in path]
    ys = [p[1] for p in path]
    return max(xs) - min(xs) < MIN_PATH_SIZE and max(ys) - min(ys) < MIN_PATH_SIZE


def path_length(path):
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(path, path[1:] + path[:1]))


class Project:
    def __init__(self):
        self.copper = None       # Layer
        self.edge = None         # Layer
        self.holes = []          # [(diameter, x, y)]
        self.hole_warnings = []
        self.files = {'copper': '', 'edge': '', 'drill': ''}

    def load_copper(self, filename):
        self.copper = read_gerber(filename)
        self.files['copper'] = filename

    def load_edge(self, filename):
        self.edge = read_gerber(filename)
        self.files['edge'] = filename

    def load_drill(self, filename):
        self.holes, self.hole_warnings = read_excellon(filename)
        self.files['drill'] = filename

    def _transform(self, cfg):
        """Returns (sign, dx, dy, bbox): x' = sign*x + dx, y' = y + dy (integers)."""
        sign = -1 if cfg.mirror else 1
        xs, ys = [], []
        for layer in (self.copper, self.edge):
            if layer:
                for p in layer.paths:
                    xs += [sign * x for x, _ in p]
                    ys += [y for _, y in p]
        for d, x, y in self.holes:
            xs += [sign * S(x - d / 2), sign * S(x + d / 2)]
            ys += [S(y - d / 2), S(y + d / 2)]
        if not xs:
            return sign, 0, 0, (0, 0, 0, 0)
        dx, dy = (-min(xs), -min(ys)) if cfg.zero_origin else (0, 0)
        bbox = ((min(xs) + dx) / SCALE, (min(ys) + dy) / SCALE,
                (max(xs) + dx) / SCALE, (max(ys) + dy) / SCALE)
        return sign, dx, dy, bbox

    def compute(self, cfg):
        res = Result()
        sign, dx, dy, res.bbox = self._transform(cfg)

        def transform(paths):
            out = [[(sign * x + dx, y + dy) for x, y in p] for p in paths]
            # Mirroring flips the winding direction; reverse to keep outers positive
            return [p[::-1] for p in out] if sign < 0 else out

        if self.copper:
            res.warnings += [('p_copper', k, a) for k, a in self.copper.warnings]
            res.copper = transform(self.copper.paths)
            r = cfg.tool_dia / 2
            step = cfg.tool_dia * (1 - cfg.overlap / 100.0)
            # Clipper draws round joins with chords lying inside the true circle;
            # OFFSET_MARGIN keeps the path from getting closer to copper than r.
            for k in range(max(1, int(cfg.passes))):
                d = r + OFFSET_MARGIN + k * step
                res.offsets.append(d)
                paths = [to_mm(p) for p in offset(res.copper, d)]
                res.isolation.append([p for p in paths if not is_speck(p)])
            # Closing test: islands that merge after +d/-d cannot be separated by this tool
            islands = count_outers(res.copper)
            d = r + OFFSET_MARGIN
            separable = count_outers(offset(offset(res.copper, d), -d))
            if separable < islands:
                res.warnings.append((None, 'w_narrow', (islands, separable, cfg.tool_dia)))
        if self.edge:
            res.warnings += [('p_outline', k, a) for k, a in self.edge.warnings]
            res.outline = self._outline(transform(self.edge.paths), cfg, res.warnings)
        if self.holes:
            res.warnings += [('p_drill', k, a) for k, a in self.hole_warnings]
            res.holes = [(d, (sign * S(x) + dx) / SCALE, (S(y) + dy) / SCALE)
                         for d, x, y in self.holes]
        return res

    def _outline(self, paths, cfg, warnings):
        r = cfg.outline_dia / 2
        widths = self.edge.draw_widths
        w = max(widths, key=widths.get) if widths else 0.0     # outline line width
        tree = union(paths, tree=True)
        result = []
        for node in tree.Childs:
            if w > 0 and node.Childs:
                # Closed outline drawn with a line: outer edge of the ring = board edge + w/2
                result += offset([node.Contour], r - w / 2)
                for hole in node.Childs:
                    for inner in hole.Childs:           # cutouts inside the board
                        result += offset([inner.Contour], -(w / 2 + r))
            elif w > 0:
                warnings.append(('p_outline', 'w_open_outline', ()))
            else:
                # Board shape given as a filled region
                result += offset([node.Contour], r)
                for hole in node.Childs:
                    result += offset([hole.Contour[::-1]], -r)
        if not result:
            warnings.append(('p_outline', 'w_no_outline', ()))
        return [to_mm(p) for p in result]
