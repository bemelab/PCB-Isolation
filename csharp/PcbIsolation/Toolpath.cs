// Excellon reader, settings and tool path computation (isolation passes, holes, outline).
using System.Globalization;
using System.Reflection;
using System.Text;
using System.Text.RegularExpressions;
using Clipper2Lib;
using static PcbIsolation.Geo;

namespace PcbIsolation;

public readonly record struct Hole(double Dia, double X, double Y);

public static class Excellon
{
    /// <summary>Reads an Excellon drill file; lengths are returned in mm.</summary>
    public static (List<Hole> Holes, List<Warning> Warnings) Read(string filename)
    {
        var inv = CultureInfo.InvariantCulture;
        double unit = 1.0;
        char zero = 'T';            // TZ: trailing zeros kept (leading omitted); LZ: the opposite
        (int I, int D)? fmt = null;
        var tools = new Dictionary<int, double>();
        int? tool = null;
        double x = 0, y = 0;
        var holes = new List<Hole>();
        var warnings = new List<Warning>();

        void Warn(string key)
        {
            if (!warnings.Any(w => w.Key == key)) warnings.Add(new Warning(null, key, Array.Empty<object>()));
        }

        double Number(string s)
        {
            if (s.Contains('.')) return double.Parse(s, inv) * unit;
            var (ni, nd) = fmt ?? (unit == 1.0 ? (3, 3) : (2, 4));
            bool negative = s.StartsWith('-');
            s = s.TrimStart('+', '-');
            if (zero == 'L') s = s.PadRight(ni + nd, '0');
            double v = (s.Length == 0 ? 0 : long.Parse(s, inv)) / Math.Pow(10, nd);
            return (negative ? -v : v) * unit;
        }

        foreach (var rawLine in File.ReadAllText(filename, Encoding.Latin1).Replace("\r", "").Split('\n'))
        {
            string s = rawLine.Trim();
            if (s.Length == 0 || s[0] == ';') continue;
            string up = s.ToUpperInvariant();
            if (up.StartsWith("METRIC") || up.StartsWith("INCH") || up is "M71" or "M72")
            {
                unit = up.StartsWith("METRIC") || up == "M71" ? 1.0 : 25.4;
                if (up.Contains(",LZ")) zero = 'L';
                else if (up.Contains(",TZ")) zero = 'T';
                var f = Regex.Match(up, @"(0+)\.(0+)");
                if (f.Success) fmt = (f.Groups[1].Length, f.Groups[2].Length);
                continue;
            }
            var t = Regex.Match(up, @"^T(\d+)(.*)");
            if (t.Success)
            {
                int n = int.Parse(t.Groups[1].Value);
                var c = Regex.Match(t.Groups[2].Value, @"C([\d.]+)");
                if (c.Success) tools[n] = double.Parse(c.Groups[1].Value, inv) * unit;      // definition
                else tool = n;                                                             // selection
                continue;
            }
            if (Regex.IsMatch(up, @"^(G00|G01|G02|G03|M15|M16)"))
            {
                Warn("w_rout");
                continue;
            }
            if (up[0] is 'X' or 'Y')
            {
                if (up.Contains("G85")) Warn("w_g85");
                foreach (var part in up.Split("G85"))
                {
                    var mx = Regex.Match(part, @"X([+-]?[\d.]+)");
                    var my = Regex.Match(part, @"Y([+-]?[\d.]+)");
                    if (mx.Success) x = Number(mx.Groups[1].Value);
                    if (my.Success) y = Number(my.Groups[1].Value);
                    if (tool is int n && tools.TryGetValue(n, out double d)) holes.Add(new Hole(d, x, y));
                    else Warn("w_no_tool");
                }
            }
            else if (up == "M30") break;
        }
        return (holes, warnings);
    }
}

public sealed class Settings
{
    public double ToolDia { get; set; } = 0.2;          // mm; for a V-bit, the effective width at cut depth
    public double CutDepth { get; set; } = 0.05;        // mm; entered as a positive number
    public double SafeZ { get; set; } = 2.0;            // mm
    public double Feed { get; set; } = 200;             // mm/min
    public double Plunge { get; set; } = 60;            // mm/min
    public int Rpm { get; set; } = 12000;
    public int Passes { get; set; } = 2;                // number of isolation passes
    public double Overlap { get; set; } = 25;           // %; overlap between passes
    public double DrillDepth { get; set; } = 1.8;       // mm
    public double DrillPlunge { get; set; } = 80;       // mm/min
    public double OutlineDia { get; set; } = 2.0;       // mm; end mill diameter for the outline
    public double OutlineDepth { get; set; } = 1.8;     // mm
    public double OutlineStep { get; set; } = 0.6;      // mm; depth per outline pass
    public double OutlineFeed { get; set; } = 150;      // mm/min
    public string Profile { get; set; } = "GRBL";       // GRBL | Mach3 | LinuxCNC
    public bool Mirror { get; set; }                    // mirror X for the bottom layer
    public bool ZeroOrigin { get; set; } = true;        // move the lower-left corner to X0 Y0

    /// <summary>Finds a property by its snake_case name (tool_dia -> ToolDia).</summary>
    public static PropertyInfo? Property(string snake)
    {
        string pascal = string.Concat(snake.Split('_').Select(p => p.Length == 0 ? "" : char.ToUpperInvariant(p[0]) + p[1..]));
        return typeof(Settings).GetProperty(pascal);
    }

    public string Get(string snake) =>
        Convert.ToString(Property(snake)!.GetValue(this), CultureInfo.InvariantCulture) ?? "";

    /// <summary>Sets a property from text; returns false if the text is not a valid value.</summary>
    public bool Set(string snake, string text)
    {
        var p = Property(snake);
        if (p == null) return false;
        text = text.Trim().Replace(',', '.');
        var inv = CultureInfo.InvariantCulture;
        if (p.PropertyType == typeof(string)) p.SetValue(this, text);
        else if (p.PropertyType == typeof(bool)) p.SetValue(this, text is "1" or "true" or "True");
        else
        {
            if (!double.TryParse(text, NumberStyles.Float, inv, out double v)) return false;
            if (p.PropertyType == typeof(int)) p.SetValue(this, (int)v);
            else p.SetValue(this, v);
        }
        return true;
    }

    /// <summary>Returns the translation keys (with arguments) of every invalid setting.</summary>
    public List<string> Validate()
    {
        var errors = new List<string>();
        if (ToolDia <= 0 || OutlineDia <= 0) errors.Add(I18n.Tr("v_dia"));
        if (SafeZ <= 0) errors.Add(I18n.Tr("v_safe_z"));
        if (Overlap < 0 || Overlap >= 100) errors.Add(I18n.Tr("v_overlap"));
        if (Passes < 1) errors.Add(I18n.Tr("v_passes"));
        if (Math.Min(Math.Min(Feed, Plunge), Math.Min(DrillPlunge, OutlineFeed)) <= 0) errors.Add(I18n.Tr("v_feed"));
        if (!GCode.Profiles.ContainsKey(Profile)) errors.Add(I18n.Tr("v_profile", Profile));
        return errors;
    }
}

public sealed class Result
{
    public Paths64 Copper = new();                      // transformed copper (integers)
    public List<List<List<Pt>>> Isolation = new();      // [pass][path] -> closed path in mm
    public List<List<Pt>> Outline = new();              // closed paths in mm
    public List<Hole> Holes = new();
    public List<Warning> Warnings = new();
    public (double X0, double Y0, double X1, double Y1) BBox;
    public List<double> Offsets = new();                // offset distance of each pass (mm)
}

public sealed class Project
{
    public Layer? Copper, Edge;
    public List<Hole> Holes = new();
    public List<Warning> HoleWarnings = new();
    public readonly Dictionary<string, string> Files = new() { ["copper"] = "", ["edge"] = "", ["drill"] = "" };

    public void LoadCopper(string filename)
    {
        Copper = GerberParser.Read(filename);
        Files["copper"] = filename;
    }

    public void LoadEdge(string filename)
    {
        Edge = GerberParser.Read(filename);
        Files["edge"] = filename;
    }

    public void LoadDrill(string filename)
    {
        (Holes, HoleWarnings) = Excellon.Read(filename);
        Files["drill"] = filename;
    }

    public string FirstFile => Files["copper"] != "" ? Files["copper"] : Files["edge"] != "" ? Files["edge"] : Files["drill"];

    const double MinPathSize = 0.002;   // mm; offset leftovers smaller than this are dropped (they would be a bare plunge)

    /// <summary>True for a path so small that every point rounds to (almost) one G-code coordinate.</summary>
    static bool IsSpeck(List<Pt> p) =>
        p.Max(q => q.X) - p.Min(q => q.X) < MinPathSize && p.Max(q => q.Y) - p.Min(q => q.Y) < MinPathSize;

    static int CountOuters(Paths64 paths) => paths.Count(p => Clipper.Area(p) > 0);

    public Result Compute(Settings cfg)
    {
        var res = new Result();
        // Transform: x' = sign*x + dx, y' = y + dy (integers)
        int sign = cfg.Mirror ? -1 : 1;
        long minX = long.MaxValue, minY = long.MaxValue, maxX = long.MinValue, maxY = long.MinValue;
        void Extend(long px, long py)
        {
            minX = Math.Min(minX, px);
            maxX = Math.Max(maxX, px);
            minY = Math.Min(minY, py);
            maxY = Math.Max(maxY, py);
        }
        foreach (var layer in new[] { Copper, Edge })
            if (layer != null)
                foreach (var p in layer.Paths)
                    foreach (var pt in p) Extend(sign * pt.X, pt.Y);
        foreach (var h in Holes)
        {
            Extend(sign * S(h.X - h.Dia / 2), S(h.Y - h.Dia / 2));
            Extend(sign * S(h.X + h.Dia / 2), S(h.Y + h.Dia / 2));
        }
        long dx = 0, dy = 0;
        if (minX != long.MaxValue)
        {
            if (cfg.ZeroOrigin)
            {
                dx = -minX;
                dy = -minY;
            }
            res.BBox = ((minX + dx) / Scale, (minY + dy) / Scale, (maxX + dx) / Scale, (maxY + dy) / Scale);
        }

        Paths64 Transform(Paths64 paths)
        {
            var result = new Paths64(paths.Count);
            foreach (var p in paths)
            {
                var q = new Path64(p.Count);
                foreach (var pt in p) q.Add(new Point64(sign * pt.X + dx, pt.Y + dy));
                if (sign < 0) q.Reverse();      // mirroring flips the winding; keep outers positive
                result.Add(q);
            }
            return result;
        }

        if (Copper != null)
        {
            res.Warnings.AddRange(Copper.Warnings.Select(w => w with { Prefix = "p_copper" }));
            res.Copper = Transform(Copper.Paths);
            double r = cfg.ToolDia / 2;
            double step = cfg.ToolDia * (1 - cfg.Overlap / 100.0);
            // Round joins are drawn with chords inside the true circle;
            // OffsetMargin keeps the path from getting closer to copper than r.
            for (int k = 0; k < Math.Max(1, cfg.Passes); k++)
            {
                double d = r + OffsetMargin + k * step;
                res.Offsets.Add(d);
                res.Isolation.Add(Offset(res.Copper, d).Select(ToMm).Where(p => !IsSpeck(p)).ToList());
            }
            // Closing test: islands that merge after +d/-d cannot be separated by this tool
            int islands = CountOuters(res.Copper);
            double d0 = r + OffsetMargin;
            int separable = CountOuters(Offset(Offset(res.Copper, d0), -d0));
            if (separable < islands)
                res.Warnings.Add(new Warning(null, "w_narrow", new object[] { islands, separable, cfg.ToolDia }));
        }
        if (Edge != null)
        {
            res.Warnings.AddRange(Edge.Warnings.Select(w => w with { Prefix = "p_outline" }));
            res.Outline = OutlinePaths(Transform(Edge.Paths), cfg, res.Warnings);
        }
        if (Holes.Count > 0)
        {
            res.Warnings.AddRange(HoleWarnings.Select(w => w with { Prefix = "p_drill" }));
            res.Holes = Holes.Select(h => new Hole(h.Dia, (sign * S(h.X) + dx) / Scale, (S(h.Y) + dy) / Scale)).ToList();
        }
        return res;
    }

    List<List<Pt>> OutlinePaths(Paths64 paths, Settings cfg, List<Warning> warnings)
    {
        double r = cfg.OutlineDia / 2;
        var widths = Edge!.DrawWidths;
        double w = widths.Count > 0 ? widths.MaxBy(kv => kv.Value).Key : 0;     // outline line width
        var result = new Paths64();
        foreach (PolyPath64 node in UnionTree(paths))
        {
            if (w > 0 && node.Count > 0)
            {
                // Closed outline drawn with a line: outer edge of the ring = board edge + w/2
                result.AddRange(Offset(new Paths64 { node.Polygon! }, r - w / 2));
                foreach (PolyPath64 hole in node)
                    foreach (PolyPath64 inner in hole)                         // cutouts inside the board
                        result.AddRange(Offset(new Paths64 { inner.Polygon! }, -(w / 2 + r)));
            }
            else if (w > 0)
            {
                warnings.Add(new Warning("p_outline", "w_open_outline", Array.Empty<object>()));
            }
            else
            {
                // Board shape given as a filled region
                result.AddRange(Offset(new Paths64 { node.Polygon! }, r));
                foreach (PolyPath64 hole in node)
                {
                    var reversed = new Path64(hole.Polygon!);
                    reversed.Reverse();
                    result.AddRange(Offset(new Paths64 { reversed }, -r));
                }
            }
        }
        if (result.Count == 0) warnings.Add(new Warning("p_outline", "w_no_outline", Array.Empty<object>()));
        return result.Select(ToMm).ToList();
    }

    /// <summary>Nearest-neighbour ordering of closed paths; each starts at its nearest vertex.</summary>
    public static List<List<Pt>> OrderPaths(IEnumerable<List<Pt>> paths, Pt start)
    {
        var remaining = paths.ToList();
        var ordered = new List<List<Pt>>();
        var (px, py) = start;
        double D2(Pt p) => (p.X - px) * (p.X - px) + (p.Y - py) * (p.Y - py);
        while (remaining.Count > 0)
        {
            int k = Enumerable.Range(0, remaining.Count).MinBy(t => D2(remaining[t][0]));
            var p = remaining[k];
            remaining.RemoveAt(k);
            int b = Enumerable.Range(0, p.Count).MinBy(t => D2(p[t]));
            p = p.Skip(b).Concat(p.Take(b)).ToList();
            ordered.Add(p);
            (px, py) = p[0];
        }
        return ordered;
    }

    public static List<Pt> OrderPoints(IEnumerable<Pt> points, Pt start)
    {
        var remaining = points.ToList();
        var ordered = new List<Pt>();
        var (px, py) = start;
        while (remaining.Count > 0)
        {
            int k = Enumerable.Range(0, remaining.Count)
                .MinBy(t => (remaining[t].X - px) * (remaining[t].X - px) + (remaining[t].Y - py) * (remaining[t].Y - py));
            (px, py) = remaining[k];
            remaining.RemoveAt(k);
            ordered.Add((px, py));
        }
        return ordered;
    }

    /// <summary>Translated summary lines followed by the warnings.</summary>
    public List<string> Summary(Result res)
    {
        var lines = new List<string>();
        if (Copper != null)
            lines.Add(I18n.Tr("s_copper", Copper.Flashes, Copper.Draws, Copper.Arcs, Copper.Regions, res.Copper.Count));
        var b = res.BBox;
        lines.Add(I18n.Tr("s_size", b.X1 - b.X0, b.Y1 - b.Y0, b.X0, b.X1, b.Y0, b.Y1));
        for (int k = 0; k < res.Isolation.Count; k++)
            lines.Add(I18n.Tr("s_pass", k + 1, res.Isolation[k].Count, res.Isolation[k].Sum(PathLength)));
        if (res.Holes.Count > 0)
        {
            var dias = res.Holes.Select(h => Math.Round(h.Dia, 3)).Distinct().OrderBy(d => d)
                .Select(d => d.ToString("F2", CultureInfo.InvariantCulture));
            lines.Add(I18n.Tr("s_holes", res.Holes.Count, string.Join(", ", dias)));
        }
        if (res.Outline.Count > 0) lines.Add(I18n.Tr("s_outline", res.Outline.Count));
        lines.AddRange(res.Warnings.Select(I18n.Render));
        return lines;
    }
}
