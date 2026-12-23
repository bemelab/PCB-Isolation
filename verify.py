"""Independent check of the generated G-code.

Usage (same arguments as pcb_isolation.py, which must have been run first):
    python verify.py --copper board.gtl --drill board.drl --outline board.gko --out output --name board [settings]

The G-code file is parsed from scratch (the program's internal data is not used) and
the following is checked:
  - G21 (mm) and G90 (absolute) come before any motion, the spindle is on before cutting
  - every rapid (G0) XY move happens at safe Z, and G0 never moves down
  - every cut is a closed contour (start = end)
  - the cut centre line never gets closer to copper than the tool radius
"""
import math
import os
import re
import sys

import pyclipper as pc

from gerber import SCALE, S, boolean, stroke
from pcb_isolation import prepare

EPS = 1e-6


def read_gcode(filename):
    """Interprets the file: cuts [[(x, y, z)...]], errors [str], info dict."""
    x = y = 0.0
    z = None
    mode = None
    feed = None
    units = absolute = spindle = False
    errors, cuts, cut = [], [], None
    zmin, safe = 0.0, None
    last = ''
    with open(filename, 'rb') as fh:
        raw = fh.read()
    if any(b > 126 for b in raw):
        errors.append('non-ASCII character in file')
    for no, line in enumerate(raw.decode('ascii', 'replace').split('\n'), 1):
        line = re.sub(r'\(.*?\)', '', line).split(';')[0].strip().upper()
        if not line:
            continue
        last = line
        nx, ny, nz = x, y, z
        motion = False
        for letter, value in re.findall(r'([A-Z])\s*([+-]?\d*\.?\d+)', line):
            v = float(value)
            if letter == 'G':
                if v in (0, 1):
                    mode = int(v)
                elif v == 21:
                    units = True
                elif v == 20:
                    errors.append('%d: G20 (inch) used' % no)
                elif v == 90:
                    absolute = True
                elif v == 91:
                    errors.append('%d: G91 (incremental) used' % no)
                elif v in (2, 3):
                    errors.append('%d: unexpected arc command' % no)
            elif letter == 'M':
                if v == 3:
                    spindle = True
                elif v == 5:
                    spindle = False
            elif letter == 'F':
                feed = v
            elif letter == 'X':
                nx, motion = v, True
            elif letter == 'Y':
                ny, motion = v, True
            elif letter == 'Z':
                nz, motion = v, True
        if not motion:
            continue
        if not (units and absolute):
            errors.append('%d: motion before G21/G90' % no)
        if z is None:
            if nz is None or (nx, ny) != (x, y):
                errors.append('%d: first move is not a retract to safe Z' % no)
            safe = nz
            z = nz if nz is not None else 0.0
            continue
        xy = abs(nx - x) > EPS or abs(ny - y) > EPS
        if mode == 0:
            if xy and z < safe - EPS:
                errors.append('%d: rapid XY move below safe Z (Z=%.3f)' % (no, z))
            if nz < z - EPS:
                errors.append('%d: G0 moving down' % no)
            if nz < safe - EPS:
                errors.append('%d: G0 target below safe Z' % no)
            if cut:
                cuts.append(cut)
                cut = None
        elif mode == 1:
            if feed is None or feed <= 0:
                errors.append('%d: G1 without feed rate (F)' % no)
            if nz < -EPS and not spindle:
                errors.append('%d: cutting with the spindle off' % no)
            if xy and z > -EPS:
                errors.append('%d: G1 XY move above the material' % no)
            if xy and abs(nz - z) > EPS:
                errors.append('%d: combined XY+Z move' % no)
            if nz < -EPS:
                if cut is None:
                    cut = [(x, y, nz)]
                if xy:
                    cut.append((nx, ny, nz))
        else:
            errors.append('%d: motion before G0/G1 was selected' % no)
        x, y, z = nx, ny, nz
        zmin = min(zmin, z)
    if cut:
        errors.append('file ends with the tool in the material')
    if spindle:
        errors.append('file ends without stopping the spindle (M5)')
    if last not in ('M30', 'M2'):
        errors.append('no program end (M30/M2)')
    if z is not None and safe is not None and z < safe - EPS:
        errors.append('program ends below safe Z')
    return cuts, errors, {'zmin': zmin, 'safe': safe}


def count_open(cuts):
    return sum(1 for k in cuts
               if len(k) < 3 or math.hypot(k[0][0] - k[-1][0], k[0][1] - k[-1][1]) > 1e-6)


def area(paths):
    return sum(pc.Area(p) for p in paths) / SCALE ** 2


def overlap_area(cuts, copper, r):
    """Area (mm2) where the cuts, swept with a tool of radius r, overlap copper."""
    swath = []
    for k in cuts:
        swath += stroke([(S(px), S(py)) for px, py, _ in k], r)
    swath = boolean(pc.CT_UNION, swath, [])
    return area(boolean(pc.CT_INTERSECTION, swath, copper))


def min_distance(cuts, copper, r, step=0.02):
    """Without Clipper: shortest distance from sampled cut points to the copper edges."""
    cell = max(1.0, 4 * r)
    grid = {}
    for p in copper:
        pts = [(px / SCALE, py / SCALE) for px, py in p]
        for a, b in zip(pts, pts[1:] + pts[:1]):
            for i in range(int(math.floor(min(a[0], b[0]) / cell)), int(math.floor(max(a[0], b[0]) / cell)) + 1):
                for j in range(int(math.floor(min(a[1], b[1]) / cell)), int(math.floor(max(a[1], b[1]) / cell)) + 1):
                    grid.setdefault((i, j), []).append((a, b))
    best, where, count = float('inf'), None, 0
    for k in cuts:
        for (x0, y0, _), (x1, y1, _) in zip(k, k[1:]):
            n = max(1, int(math.hypot(x1 - x0, y1 - y0) / step))
            for t in range(n + 1):
                px, py = x0 + (x1 - x0) * t / n, y0 + (y1 - y0) * t / n
                count += 1
                ci, cj = int(math.floor(px / cell)), int(math.floor(py / cell))
                for i in (ci - 1, ci, ci + 1):
                    for j in (cj - 1, cj, cj + 1):
                        for (ax, ay), (bx, by) in grid.get((i, j), ()):
                            dx, dy = bx - ax, by - ay
                            len2 = dx * dx + dy * dy
                            u = 0.0 if len2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / len2))
                            d = math.hypot(px - ax - u * dx, py - ay - u * dy)
                            if d < best:
                                best, where = d, (px, py)
    return best, where, count


def main(argv):
    a, cfg, project, result, name = prepare(argv)
    ok = True

    def report(title, condition, detail=''):
        nonlocal ok
        ok = ok and condition
        print('  [%s] %s %s' % ('PASS' if condition else 'FAIL', title, detail))

    def common(filename, depth, closed=True):
        cuts, errors, info = read_gcode(filename)
        report('Syntax, G21/G90 and safe Z rules', not errors,
               '' if not errors else '\n      ' + '\n      '.join(errors[:8]))
        report('Safe Z = %.3f mm' % cfg.safe_z, abs((info['safe'] or 0) - cfg.safe_z) < 1e-6)
        report('Deepest Z = -%.3f mm' % depth, abs(info['zmin'] + depth) < 1e-6, '(file has %.3f)' % info['zmin'])
        if closed:
            n_open = count_open(cuts)
            report('All %d cuts are closed contours' % len(cuts), n_open == 0 and len(cuts) > 0,
                   '' if not n_open else '(%d open)' % n_open)
        return cuts

    r = cfg.tool_dia / 2
    filename = os.path.join(a.out, name + '_isolation.nc')
    if a.copper and os.path.exists(filename):
        print(filename)
        cuts = common(filename, abs(cfg.cut_depth))
        expected = sum(len(g) for g in result.isolation)
        report('Number of cuts equals number of computed paths', len(cuts) == expected,
               '(%d / %d)' % (len(cuts), expected))
        inside = overlap_area(cuts, result.copper, r - 0.001)
        report('Tool (r=%.3f, 1 um slack) does not enter copper' % r, inside < 1e-9,
               '(overlap %.3g mm2)' % inside)
        outside = overlap_area(cuts, result.copper, r + 0.010)
        report('Path is adjacent to copper (overlap with r+10 um)', outside > 0, '(%.4f mm2)' % outside)
        best, where, count = min_distance(cuts, result.copper, r)
        report('Sampled shortest centre-to-copper distance >= r', best >= r - 0.001,
               '(shortest %.4f mm, r = %.4f mm, %d points, at X%.3f Y%.3f)' % ((best, r, count) + where))
    filename = os.path.join(a.out, name + '_drill.nc')
    if a.drill and os.path.exists(filename):
        print(filename)
        cuts = common(filename, abs(cfg.drill_depth), closed=False)
        found = sorted((round(k[0][0], 3), round(k[0][1], 3)) for k in cuts)
        expected = sorted((round(px, 3), round(py, 3)) for _, px, py in result.holes)
        report('Hole positions match the Excellon file', found == expected, '(%d / %d)' % (len(found), len(expected)))
    filename = os.path.join(a.out, name + '_outline.nc')
    if a.outline and os.path.exists(filename):
        print(filename)
        cuts = common(filename, abs(cfg.outline_depth))
        rk = cfg.outline_dia / 2
        widths = project.edge.draw_widths
        w = max(widths, key=widths.get) if widths else 0.0
        xs = [x / SCALE for p in project.edge.paths for x, _ in p]
        ys = [y / SCALE for p in project.edge.paths for _, y in p]
        board_w, board_h = max(xs) - min(xs) - w, max(ys) - min(ys) - w
        outer = max(cuts, key=lambda k: max(p[0] for p in k) - min(p[0] for p in k))
        path_w = max(p[0] for p in outer) - min(p[0] for p in outer)
        path_h = max(p[1] for p in outer) - min(p[1] for p in outer)
        report('Outline path = board size + end mill diameter',
               abs(path_w - board_w - 2 * rk) < 0.01 and abs(path_h - board_h - 2 * rk) < 0.01,
               '(board %.3f x %.3f, path %.3f x %.3f, mill %.3f)' % (board_w, board_h, path_w, path_h, 2 * rk))
    print('RESULT: ' + ('ALL PASSED' if ok else 'ERRORS FOUND'))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
