"""G-code writer with GRBL / Mach3 / LinuxCNC profiles. Units mm, absolute coordinates."""
import math
import os

from i18n import tr
from toolpath import order_paths, order_points, path_length

PROFILES = {
    # tool_change True writes "Tn M6"; False writes M0 and waits for a manual change.
    'GRBL':     {'header': ['G21 G90 G17 G94'], 'end': 'M30', 'tool_change': False},
    'Mach3':    {'header': ['G21 G90 G17 G94', 'G40 G49 G80'], 'end': 'M30', 'tool_change': True},
    'LinuxCNC': {'header': ['G21 G90 G17 G94', 'G40 G49 G80', 'G64 P0.01'], 'end': 'M2', 'tool_change': True},
}


def f3(v):
    s = '%.3f' % v
    return '0.000' if s == '-0.000' else s


class Writer:
    def __init__(self, cfg, title):
        self.cfg = cfg
        self.profile = PROFILES.get(cfg.profile, PROFILES['GRBL'])
        self.lines = ['(%s)' % title, '(Profile: %s, units mm)' % cfg.profile]
        self.cut_length = 0.0
        self.rapid_length = 0.0
        self.pos = (0.0, 0.0)

    def comment(self, text):
        self.lines.append('(%s)' % text)

    def start(self):
        c = self.cfg
        self.lines += self.profile['header']
        self.lines.append('G0 Z%s' % f3(c.safe_z))
        self.lines.append('M3 S%d' % c.rpm)
        self.lines.append('G4 P3')

    def rapid(self, x, y):
        self.lines.append('G0 X%s Y%s' % (f3(x), f3(y)))
        self.rapid_length += math.hypot(x - self.pos[0], y - self.pos[1])
        self.pos = (x, y)

    def closed_path(self, path, z_levels, feed, plunge):
        """Cuts a closed path once per Z level without retracting in between."""
        self.rapid(*path[0])
        for z in z_levels:
            self.lines.append('G1 Z%s F%s' % (f3(z), f3(plunge)))
            first = True
            for x, y in path[1:] + path[:1]:
                self.lines.append('G1 X%s Y%s%s' % (f3(x), f3(y), ' F' + f3(feed) if first else ''))
                first = False
            self.cut_length += path_length(path)
        self.lines.append('G0 Z%s' % f3(self.cfg.safe_z))

    def hole(self, x, y, z, plunge):
        self.rapid(x, y)
        self.lines.append('G1 Z%s F%s' % (f3(z), f3(plunge)))
        self.lines.append('G0 Z%s' % f3(self.cfg.safe_z))

    def change_tool(self, number, description):
        self.lines.append('M5')
        self.comment('TOOL CHANGE: ' + description)
        self.lines.append('T%d M6' % number if self.profile['tool_change'] else 'M0')
        self.lines.append('M3 S%d' % self.cfg.rpm)
        self.lines.append('G4 P3')

    def finish(self):
        self.lines.append('G0 Z%s' % f3(self.cfg.safe_z))
        self.lines.append('M5')
        self.lines.append('G0 X0.000 Y0.000')
        self.lines.append(self.profile['end'])
        return '\n'.join(self.lines) + '\n'


def isolation_gcode(res, cfg):
    w = Writer(cfg, 'PCB isolation milling')
    w.comment('Tool diameter %.3f mm, depth %.3f mm, %d passes, overlap %g%%'
              % (cfg.tool_dia, cfg.cut_depth, len(res.isolation), cfg.overlap))
    w.start()
    for k, paths in enumerate(res.isolation):
        w.comment('Pass %d: %.3f mm from copper' % (k + 1, res.offsets[k]))
        for path in order_paths(paths, w.pos):
            w.closed_path(path, [-abs(cfg.cut_depth)], cfg.feed, cfg.plunge)
    return w.finish(), w


def drill_gcode(res, cfg):
    w = Writer(cfg, 'PCB drilling')
    groups = {}
    for d, px, py in res.holes:
        groups.setdefault(round(d, 3), []).append((px, py))
    w.comment('Depth %.3f mm; %d holes, %d diameters' % (cfg.drill_depth, len(res.holes), len(groups)))
    w.comment('First tool: %.3f mm drill' % min(groups))
    w.start()
    for number, d in enumerate(sorted(groups), 1):
        if number > 1:
            w.lines.append('G0 Z%s' % f3(cfg.safe_z))
            w.change_tool(number, '%.3f mm drill' % d)
        w.comment('T%d: %.3f mm, %d holes' % (number, d, len(groups[d])))
        for px, py in order_points(groups[d], w.pos):
            w.hole(px, py, -abs(cfg.drill_depth), cfg.drill_plunge)
    return w.finish(), w


def outline_gcode(res, cfg):
    w = Writer(cfg, 'PCB board outline')
    w.comment('End mill %.3f mm, depth %.3f mm, %.3f mm per pass; NO HOLDING TABS'
              % (cfg.outline_dia, cfg.outline_depth, cfg.outline_step))
    w.start()
    depth = abs(cfg.outline_depth)
    n = max(1, int(math.ceil(depth / max(abs(cfg.outline_step), 1e-6) - 1e-9)))
    z_levels = [-depth * (k + 1) / n for k in range(n)]
    # Inner cutouts (small area) first, the board outline last
    for path in sorted(res.outline, key=lambda p: abs(_area(p))):
        b = min(range(len(path)), key=lambda t: (path[t][0] - w.pos[0]) ** 2 + (path[t][1] - w.pos[1]) ** 2)
        w.closed_path(path[b:] + path[:b], z_levels, cfg.outline_feed, cfg.plunge)
    return w.finish(), w


def _area(p):
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1])) / 2


def save_all(res, cfg, folder, name):
    """Writes every G-code file that can be produced; returns [(filename, summary)]."""
    os.makedirs(folder, exist_ok=True)
    jobs = []
    if any(res.isolation):
        jobs.append(('isolation', isolation_gcode, cfg.feed))
    if res.holes:
        jobs.append(('drill', drill_gcode, cfg.drill_plunge))
    if res.outline:
        jobs.append(('outline', outline_gcode, cfg.outline_feed))
    written = []
    for suffix, fn, speed in jobs:
        text, w = fn(res, cfg)
        filename = os.path.join(folder, '%s_%s.nc' % (name, suffix))
        with open(filename, 'w', encoding='ascii', newline='\n') as f:
            f.write(text)
        if suffix == 'drill':
            summary = tr('s_nholes', len(res.holes))
        else:
            summary = tr('s_cut', w.cut_length, w.cut_length / max(speed, 1e-6), w.rapid_length)
        written.append((filename, summary))
    return written
