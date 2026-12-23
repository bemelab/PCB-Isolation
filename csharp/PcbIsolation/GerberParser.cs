// RS-274X Gerber reader: converts a layer into Clipper integer polygons.
using System.Globalization;
using System.Text;
using System.Text.RegularExpressions;
using Clipper2Lib;
using static PcbIsolation.Geo;

namespace PcbIsolation;

public sealed class Aperture
{
    public Paths64 Paths;
    public double? CircleDia;       // diameter (mm) if a plain circle without hole
    public Path64 Hull;

    public Aperture(Paths64 paths, double? circleDia)
    {
        Paths = paths;
        CircleDia = circleDia;
        Hull = ConvexHull(paths.SelectMany(p => p));
    }
}

public sealed class Layer
{
    public Paths64 Paths = new();                       // merged copper (Clipper integers)
    public List<Warning> Warnings = new();
    public Dictionary<double, double> DrawWidths = new();   // diameter (mm) -> total drawn length
    public int Flashes, Draws, Arcs, Regions;
}

public sealed class GerberParser
{
    static readonly CultureInfo Inv = CultureInfo.InvariantCulture;
    static readonly Regex TokenRx = new(@"([GDMXYIJ])([+-]?[0-9.]+)", RegexOptions.Compiled);
    static readonly Regex ExprRx = new(@"\$\d+|\d+\.?\d*|\.\d+|[-+xX/()]", RegexOptions.Compiled);

    double unit = 1.0;                  // file unit in mm
    int fmtInt = 4, fmtDec = 6;
    char zero = 'L';                    // L: leading zeros omitted, T: trailing
    bool incremental;
    readonly Dictionary<string, List<string>> macros = new();
    readonly Dictionary<int, Aperture> apertures = new();
    Aperture? ap;
    double x, y;
    int interp = 1;                     // 1 linear, 2 CW arc, 3 CCW arc
    bool multiQuadrant = true, region, dark = true, done;
    int? lastOp;
    Paths64 result = new();
    Paths64 pending = new();
    List<Pt> line = new();
    Aperture? lineAp;
    List<Pt> contour = new();
    readonly Layer layer = new();

    void Warn(string key, params object[] args)
    {
        var w = new Warning(null, key, args);
        if (!layer.Warnings.Any(o => o.Id == w.Id)) layer.Warnings.Add(w);
    }

    public static Layer Read(string filename) =>
        new GerberParser().Parse(File.ReadAllText(filename, Encoding.Latin1));

    // ------------------------------------------------------------------ main loop
    public Layer Parse(string text)
    {
        text = text.Replace("\r", "").Replace("\n", "");
        var parts = text.Split('%');
        for (int k = 0; k < parts.Length; k++)
        {
            var commands = parts[k].Split('*').Where(c => c.Trim().Length > 0).ToList();
            if (commands.Count == 0) continue;
            if (k % 2 == 1) Extended(commands);
            else
                foreach (var c in commands)
                {
                    if (done) break;
                    Function(c.Trim());
                }
        }
        Flush();
        layer.Paths = result;
        return layer;
    }

    // --------------------------------------------------- extended commands (%..%)
    void Extended(List<string> commands)
    {
        string first = commands[0].Trim();
        if (first.StartsWith("AM"))
        {
            macros[first[2..].Trim()] = commands.Skip(1).ToList();
            return;
        }
        foreach (var raw in commands)
        {
            string c = raw.Trim();
            string code = c.Length >= 2 ? c[..2] : c;
            switch (code)
            {
                case "FS":
                    var m = Regex.Match(c, @"^FS([LT]?)([AI]?)X(\d)(\d)Y(\d)(\d)");
                    if (m.Success)
                    {
                        zero = m.Groups[1].Value == "T" ? 'T' : 'L';
                        incremental = m.Groups[2].Value == "I";
                        fmtInt = int.Parse(m.Groups[3].Value);
                        fmtDec = int.Parse(m.Groups[4].Value);
                    }
                    break;
                case "MO":
                    unit = c.Length >= 4 && c.Substring(2, 2) == "IN" ? 25.4 : 1.0;
                    break;
                case "AD":
                    ApertureDefinition(c);
                    break;
                case "LP":
                    Flush();
                    dark = !(c.Length > 2 && c[2] == 'C');
                    break;
                case "IP":
                    if (c.Contains("NEG")) Warn("w_ipneg");
                    break;
                case "SR":
                    var sr = Regex.Match(c, @"^SRX(\d+)Y(\d+)");
                    if (sr.Success && (int.Parse(sr.Groups[1].Value) > 1 || int.Parse(sr.Groups[2].Value) > 1))
                        Warn("w_sr");
                    break;
                case "AB":
                    Warn("w_ab");
                    break;
                case "LM" or "LR" or "LS":
                    if (c is not ("LMN" or "LR0" or "LR0.0" or "LS1" or "LS1.0")) Warn("w_xform", code);
                    break;
                case "MI" or "SF" or "OF" or "AS" or "IR":
                    if (!Regex.IsMatch(c, @"^(MIA0B0|SFA1(\.0+)?B1(\.0+)?|OFA0(\.0+)?B0(\.0+)?|ASAXBY|IR0)$"))
                        Warn("w_old", code);
                    break;
                    // LN, TF, TA, TO, TD, IN are ignored
            }
        }
    }

    void ApertureDefinition(string c)
    {
        var m = Regex.Match(c, @"^ADD(\d+)([A-Za-z_.$][\w.$\-]*)(?:,(.*))?$");
        string shortText = c.Length > 30 ? c[..30] : c;
        if (!m.Success)
        {
            Warn("w_bad_ad", shortText);
            return;
        }
        int number = int.Parse(m.Groups[1].Value);
        string name = m.Groups[2].Value;
        var par = new List<double>();
        if (m.Groups[3].Success && m.Groups[3].Value.Length > 0)
            foreach (var v in m.Groups[3].Value.Split('X'))
            {
                if (!double.TryParse(v, NumberStyles.Float, Inv, out double d))
                {
                    Warn("w_bad_ad", shortText);
                    return;
                }
                par.Add(d);
            }
        double u = unit, hole = 0;
        double? circleDia = null;
        Paths64 shape;
        if (name == "C" && par.Count >= 1)
        {
            shape = par[0] > 0 ? new Paths64 { ToInt(Circle(0, 0, par[0] * u / 2)) } : new Paths64();
            hole = par.Count > 1 ? par[1] * u : 0;
            if (hole == 0) circleDia = par[0] * u;
        }
        else if (name == "R" && par.Count >= 2)
        {
            shape = new Paths64 { ToInt(Rect(0, 0, par[0] * u, par[1] * u)) };
            hole = par.Count > 2 ? par[2] * u : 0;
        }
        else if (name == "O" && par.Count >= 2)
        {
            double w = par[0] * u, h = par[1] * u, r = Math.Min(w, h) / 2;
            Pt a = w >= h ? (-(w - h) / 2, 0) : (0, -(h - w) / 2);
            Pt b = w >= h ? ((w - h) / 2, 0) : (0, (h - w) / 2);
            shape = Stroke(ToInt(new[] { a, b }), r);
            hole = par.Count > 2 ? par[2] * u : 0;
        }
        else if (name == "P" && par.Count >= 2)
        {
            double r = par[0] * u / 2;
            int n = Math.Max(3, (int)par[1]);
            var pts = new List<Pt>();
            for (int i = 0; i < n; i++) pts.Add((r * Math.Cos(2 * Math.PI * i / n), r * Math.Sin(2 * Math.PI * i / n)));
            shape = new Paths64 { ToInt(Rotate(pts, par.Count > 2 ? par[2] : 0)) };
            hole = par.Count > 3 ? par[3] * u : 0;
        }
        else if (macros.TryGetValue(name, out var primitives))
        {
            shape = Macro(primitives, par);
        }
        else
        {
            Warn("w_unknown_template", name);
            return;
        }
        if (hole > 0)
            shape = Geo.Boolean(ClipType.Difference, shape, new Paths64 { ToInt(Circle(0, 0, hole / 2)) });
        apertures[number] = new Aperture(shape, circleDia);
    }

    /// <summary>Aperture macro arithmetic: + - x / ( ) and $n variables.</summary>
    static double Eval(string s, Dictionary<int, double> vars)
    {
        var tok = ExprRx.Matches(s).Select(m => m.Value).ToList();
        int pos = 0;
        double Atom()
        {
            if (pos >= tok.Count) return 0;
            string t = tok[pos++];
            if (t == "(")
            {
                double v = Add();
                pos++;
                return v;
            }
            if (t == "-") return -Atom();
            if (t == "+") return Atom();
            if (t[0] == '$') return vars.TryGetValue(int.Parse(t[1..]), out double val) ? val : 0;
            return double.Parse(t, Inv);
        }
        double Mul()
        {
            double v = Atom();
            while (pos < tok.Count && tok[pos] is "x" or "X" or "/")
            {
                string op = tok[pos++];
                double r = Atom();
                v = op == "/" ? v / r : v * r;
            }
            return v;
        }
        double Add()
        {
            double v = Mul();
            while (pos < tok.Count && tok[pos] is "+" or "-")
            {
                string op = tok[pos++];
                double r = Mul();
                v = op == "+" ? v + r : v - r;
            }
            return v;
        }
        return Add();
    }

    Paths64 Macro(List<string> primitives, List<double> par)
    {
        var vars = new Dictionary<int, double>();
        for (int i = 0; i < par.Count; i++) vars[i + 1] = par[i];
        double u = unit;
        var geo = new Paths64();

        void Apply(List<Pt> shape, bool exposureOn)
        {
            var s = new Paths64 { Positive(ToInt(shape)) };
            geo = Geo.Boolean(exposureOn ? ClipType.Union : ClipType.Difference, geo, s);
        }

        foreach (var rawPrimitive in primitives)
        {
            string raw = rawPrimitive.Trim();
            if (raw.Length == 0 || Regex.IsMatch(raw, @"^0(\s|$)")) continue;      // comment primitive
            raw = raw.Replace(" ", "");
            if (raw.StartsWith('$'))                                                // variable assignment
            {
                var m = Regex.Match(raw, @"^\$(\d+)=(.*)");
                if (m.Success) vars[int.Parse(m.Groups[1].Value)] = Eval(m.Groups[2].Value, vars);
                continue;
            }
            var all = raw.Split(',').Select(f => Eval(f, vars)).ToList();
            int code = (int)all[0];
            var v = all.Skip(1).ToList();
            double At(int i) => i < v.Count ? v[i] : 0;
            try
            {
                switch (code)
                {
                    case 1:                                 // circle
                    {
                        var c = Rotate(new List<Pt> { (v[2] * u, v[3] * u) }, At(4))[0];
                        Apply(Circle(c.X, c.Y, v[1] * u / 2), v[0] != 0);
                        break;
                    }
                    case 2 or 20:                           // vector line
                    {
                        double w = v[1] * u, x1 = v[2] * u, y1 = v[3] * u, x2 = v[4] * u, y2 = v[5] * u;
                        double len = Math.Sqrt((x2 - x1) * (x2 - x1) + (y2 - y1) * (y2 - y1));
                        if (len == 0) len = 1e-12;
                        double nx = -(y2 - y1) / len * w / 2, ny = (x2 - x1) / len * w / 2;
                        var pts = new List<Pt> { (x1 + nx, y1 + ny), (x1 - nx, y1 - ny), (x2 - nx, y2 - ny), (x2 + nx, y2 + ny) };
                        Apply(Rotate(pts, At(6)), v[0] != 0);
                        break;
                    }
                    case 21:                                // center line (rectangle)
                        Apply(Rotate(Rect(v[3] * u, v[4] * u, v[1] * u, v[2] * u), At(5)), v[0] != 0);
                        break;
                    case 22:                                // lower-left line (deprecated)
                    {
                        double w = v[1] * u, h = v[2] * u, px = v[3] * u, py = v[4] * u;
                        var pts = new List<Pt> { (px, py), (px + w, py), (px + w, py + h), (px, py + h) };
                        Apply(Rotate(pts, At(5)), v[0] != 0);
                        break;
                    }
                    case 4:                                 // outline
                    {
                        int n = (int)v[1];
                        var pts = new List<Pt>();
                        for (int i = 0; i <= n; i++) pts.Add((v[2 + 2 * i] * u, v[3 + 2 * i] * u));
                        Apply(Rotate(pts, At(4 + 2 * n)), v[0] != 0);
                        break;
                    }
                    case 5:                                 // regular polygon
                    {
                        int n = (int)v[1];
                        double cx = v[2] * u, cy = v[3] * u, r = v[4] * u / 2;
                        var pts = new List<Pt>();
                        for (int i = 0; i < n; i++)
                            pts.Add((cx + r * Math.Cos(2 * Math.PI * i / n), cy + r * Math.Sin(2 * Math.PI * i / n)));
                        Apply(Rotate(pts, At(5)), v[0] != 0);
                        break;
                    }
                    case 7:                                 // thermal
                    {
                        double cx = v[0] * u, cy = v[1] * u, od = v[2] * u, inner = v[3] * u, gap = v[4] * u;
                        var ring = Geo.Boolean(ClipType.Difference,
                            new Paths64 { ToInt(Circle(cx, cy, od / 2)) }, new Paths64 { ToInt(Circle(cx, cy, inner / 2)) });
                        var cross = new Paths64 { ToInt(Rect(cx, cy, od * 1.1, gap)), ToInt(Rect(cx, cy, gap, od * 1.1)) };
                        var thermal = Geo.Boolean(ClipType.Difference, ring, cross);
                        double a = At(5) * Math.PI / 180, cs = Math.Cos(a), sn = Math.Sin(a);
                        var rotated = new Paths64();
                        foreach (var p in thermal)
                        {
                            var q = new Path64();
                            foreach (var pt in p)
                                q.Add(new Point64((long)Math.Round(pt.X * cs - pt.Y * sn), (long)Math.Round(pt.X * sn + pt.Y * cs)));
                            rotated.Add(q);
                        }
                        geo = Geo.Boolean(ClipType.Union, geo, rotated);
                        break;
                    }
                    default:
                        Warn("w_macro_prim", code);
                        break;
                }
            }
            catch (ArgumentOutOfRangeException)
            {
                Warn("w_macro_missing", raw.Length > 30 ? raw[..30] : raw);
            }
        }
        return geo;
    }

    // -------------------------------------------------------------- function codes
    double Coordinate(string s)
    {
        bool negative = s.StartsWith('-');
        s = s.TrimStart('+', '-');
        double v;
        if (s.Contains('.')) v = double.Parse(s, Inv);
        else
        {
            if (zero == 'T') s = s.PadRight(fmtInt + fmtDec, '0');
            v = (s.Length == 0 ? 0 : long.Parse(s, Inv)) / Math.Pow(10, fmtDec);
        }
        return (negative ? -v : v) * unit;
    }

    void Function(string c)
    {
        if (Regex.IsMatch(c, @"^G0*4(\D|$)")) return;              // comment
        double? nxIn = null, nyIn = null;
        double i = 0, j = 0;
        int? op = null;
        foreach (Match m in TokenRx.Matches(c))
        {
            char letter = m.Groups[1].Value[0];
            string value = m.Groups[2].Value;
            switch (letter)
            {
                case 'G':
                    int g = (int)double.Parse(value, Inv);
                    if (g is 1 or 2 or 3) interp = g;
                    else if (g == 36)
                    {
                        FlushLine();
                        region = true;
                        contour = new();
                    }
                    else if (g == 37)
                    {
                        CloseContour();
                        region = false;
                        layer.Regions++;
                    }
                    else if (g == 74) multiQuadrant = false;
                    else if (g == 75) multiQuadrant = true;
                    else if (g == 70) unit = 25.4;
                    else if (g == 71) unit = 1.0;
                    else if (g == 90) incremental = false;
                    else if (g == 91) incremental = true;
                    break;
                case 'D':
                    int d = (int)double.Parse(value, Inv);
                    if (d >= 10)
                    {
                        FlushLine();
                        ap = apertures.GetValueOrDefault(d);
                        if (ap == null) Warn("w_undef_ap", d);
                    }
                    else op = d;
                    break;
                case 'M':
                    if ((int)double.Parse(value, Inv) is 0 or 2) done = true;
                    break;
                case 'X': nxIn = Coordinate(value); break;
                case 'Y': nyIn = Coordinate(value); break;
                case 'I': i = Coordinate(value); break;
                case 'J': j = Coordinate(value); break;
            }
        }
        if (op == null && nxIn == null && nyIn == null) return;
        op ??= lastOp;                                             // deprecated modal D code
        if (op == null) return;
        lastOp = op;
        double nx = incremental ? x + (nxIn ?? 0) : nxIn ?? x;
        double ny = incremental ? y + (nyIn ?? 0) : nyIn ?? y;
        if (op == 1)
        {
            List<Pt> pts;
            if (interp == 1) pts = new List<Pt> { (nx, ny) };
            else
            {
                pts = Arc(x, y, nx, ny, i, j, interp == 2);
                layer.Arcs++;
            }
            if (region)
            {
                if (contour.Count == 0) contour.Add((x, y));
                contour.AddRange(pts);
            }
            else if (ap != null)
            {
                if (line.Count == 0)
                {
                    line.Add((x, y));
                    lineAp = ap;
                }
                line.AddRange(pts);
                layer.Draws++;
                if (ap.CircleDia is double dia)
                {
                    double length = 0;
                    Pt prev = (x, y);
                    foreach (var p in pts)
                    {
                        length += Math.Sqrt((p.X - prev.X) * (p.X - prev.X) + (p.Y - prev.Y) * (p.Y - prev.Y));
                        prev = p;
                    }
                    layer.DrawWidths[dia] = layer.DrawWidths.GetValueOrDefault(dia) + length;
                }
            }
        }
        else if (op == 2)
        {
            if (region) CloseContour();
            else FlushLine();
        }
        else if (op == 3)
        {
            FlushLine();
            if (region) Warn("w_flash_region");
            else if (ap != null)
            {
                pending.AddRange(Translate(ap.Paths, S(nx), S(ny)));
                layer.Flashes++;
            }
        }
        x = nx;
        y = ny;
    }

    static double Mod(double a, double m) => ((a % m) + m) % m;

    /// <summary>Splits an arc into points (start excluded, end included).</summary>
    List<Pt> Arc(double x0, double y0, double x1, double y1, double i, double j, bool clockwise)
    {
        const double TwoPi = 2 * Math.PI;
        double cx, cy, a0, sweep;
        if (multiQuadrant)
        {
            cx = x0 + i;
            cy = y0 + j;
            a0 = Math.Atan2(y0 - cy, x0 - cx);
            double a1 = Math.Atan2(y1 - cy, x1 - cx);
            if (Math.Abs(x1 - x0) < 1e-9 && Math.Abs(y1 - y0) < 1e-9)
                sweep = clockwise ? -TwoPi : TwoPi;                // start = end: full circle
            else if (clockwise) sweep = -Mod(a0 - a1, TwoPi);
            else sweep = Mod(a1 - a0, TwoPi);
        }
        else
        {
            // Single quadrant: I/J are unsigned, pick the center giving an arc <= 90 degrees
            double bestErr = double.MaxValue;
            cx = cy = a0 = sweep = 0;
            foreach (int si in new[] { 1, -1 })
                foreach (int sj in new[] { 1, -1 })
                {
                    double tx = x0 + si * Math.Abs(i), ty = y0 + sj * Math.Abs(j);
                    double b0 = Math.Atan2(y0 - ty, x0 - tx), b1 = Math.Atan2(y1 - ty, x1 - tx);
                    double sw = clockwise ? -Mod(b0 - b1, TwoPi) : Mod(b1 - b0, TwoPi);
                    double err = Math.Abs(Math.Sqrt((x0 - tx) * (x0 - tx) + (y0 - ty) * (y0 - ty)) -
                                          Math.Sqrt((x1 - tx) * (x1 - tx) + (y1 - ty) * (y1 - ty)));
                    if (Math.Abs(sw) > Math.PI / 2 + 1e-6) err += 1e9;
                    if (err < bestErr)
                    {
                        bestErr = err;
                        cx = tx;
                        cy = ty;
                        a0 = b0;
                        sweep = sw;
                    }
                }
        }
        double r0 = Math.Sqrt((x0 - cx) * (x0 - cx) + (y0 - cy) * (y0 - cy));
        double r1 = Math.Sqrt((x1 - cx) * (x1 - cx) + (y1 - cy) * (y1 - cy));
        int n = ArcSteps(Math.Max(r0, r1), sweep);
        var pts = new List<Pt>(n);
        for (int k = 1; k < n; k++)
        {
            double t = (double)k / n, r = r0 + (r1 - r0) * t, a = a0 + sweep * t;
            pts.Add((cx + r * Math.Cos(a), cy + r * Math.Sin(a)));
        }
        pts.Add((x1, y1));
        return pts;
    }

    // ---------------------------------------------------------------- accumulation
    void FlushLine()
    {
        var pts = line;
        var a = lineAp;
        line = new();
        if (pts.Count == 0 || a == null || a.Paths.Count == 0) return;
        var ip = ToInt(pts);
        if (a.CircleDia is double dia)
        {
            pending.AddRange(Stroke(ip, dia / 2));
            return;
        }
        // Non-circular aperture: sweep its convex hull along each segment
        if (ip.Count == 1) ip.Add(ip[0]);
        for (int k = 0; k + 1 < ip.Count; k++)
        {
            var p = ip[k];
            var q = ip[k + 1];
            var hull = ConvexHull(a.Hull.Select(h => new Point64(h.X + p.X, h.Y + p.Y))
                .Concat(a.Hull.Select(h => new Point64(h.X + q.X, h.Y + q.Y))));
            if (hull.Count >= 3) pending.Add(hull);
        }
    }

    void CloseContour()
    {
        var c = contour;
        contour = new();
        if (c.Count >= 3) pending.Add(Positive(ToInt(c)));
    }

    /// <summary>Merges pending objects into the result with the current polarity.</summary>
    void Flush()
    {
        FlushLine();
        if (region) CloseContour();
        if (pending.Count == 0) return;
        result = Geo.Boolean(dark ? ClipType.Union : ClipType.Difference, result, pending);
        pending = new();
    }
}
