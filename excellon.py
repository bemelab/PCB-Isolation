"""Excellon drill file reader. Returns [(diameter_mm, x_mm, y_mm), ...] and warnings."""
import re


def read_excellon(filename):
    with open(filename, 'r', encoding='latin-1') as f:
        lines = f.read().replace('\r', '').split('\n')
    unit = 1.0
    zero = 'T'             # TZ: trailing zeros kept (leading omitted); LZ: the opposite
    fmt = None             # (integer, decimal) digits
    tools = {}
    tool = None
    x = y = 0.0
    holes, warnings = [], []

    def warn(key, *args):
        if (key, args) not in warnings:
            warnings.append((key, args))

    def number(s):
        if '.' in s:
            return float(s) * unit
        ni, nd = fmt or ((3, 3) if unit == 1.0 else (2, 4))
        negative = s.startswith('-')
        s = s.lstrip('+-')
        if zero == 'L':
            s = s.ljust(ni + nd, '0')
        v = int(s or '0') / 10 ** nd
        return (-v if negative else v) * unit

    for s in lines:
        s = s.strip()
        if not s or s[0] == ';':
            continue
        up = s.upper()
        if up.startswith(('METRIC', 'INCH')) or up in ('M71', 'M72'):
            unit = 1.0 if up.startswith('METRIC') or up == 'M71' else 25.4
            if ',LZ' in up:
                zero = 'L'
            elif ',TZ' in up:
                zero = 'T'
            m = re.search(r'(0+)\.(0+)', up)
            if m:
                fmt = (len(m.group(1)), len(m.group(2)))
            continue
        m = re.match(r'T(\d+)(.*)', up)
        if m:
            n = int(m.group(1))
            c = re.search(r'C([\d.]+)', m.group(2))
            if c:
                tools[n] = float(c.group(1)) * unit        # tool definition
            else:
                tool = n                                   # tool selection
            continue
        if up.startswith(('G00', 'G01', 'G02', 'G03', 'M15', 'M16')):
            warn('w_rout')
            continue
        if up[0] in 'XY':
            if 'G85' in up:
                warn('w_g85')
            for part in up.split('G85'):
                mx = re.search(r'X([+-]?[\d.]+)', part)
                my = re.search(r'Y([+-]?[\d.]+)', part)
                if mx:
                    x = number(mx.group(1))
                if my:
                    y = number(my.group(1))
                if tool in tools:
                    holes.append((tools[tool], x, y))
                else:
                    warn('w_no_tool')
        elif up == 'M30':
            break
    return holes, warnings
