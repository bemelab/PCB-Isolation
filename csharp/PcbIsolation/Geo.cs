// Geometry helpers on top of Clipper2. Lengths are in mm; Clipper works on integers (Scale).
global using Pt = (double X, double Y);
using Clipper2Lib;

namespace PcbIsolation;

public static class Geo
{
    public const double Scale = 1_000_000;      // 1 Clipper unit = 1 nm
    public const double ArcTol = 0.002;         // mm; chord error when splitting arcs/circles
    public const double OffsetTol = 0.0005;     // mm; chord error of round joins in tool path offsets
    // Covers the chord error of round joins plus rounding G-code to 3 decimals (~0.7 um).
    public const double OffsetMargin = 0.003;   // mm; safety margin added to the isolation offset

    public static long S(double v) => (long)Math.Round(v * Scale);

    public static Path64 ToInt(IEnumerable<Pt> pts)
    {
        var p = new Path64();
        foreach (var (x, y) in pts) p.Add(new Point64(S(x), S(y)));
        return p;
    }

    public static List<Pt> ToMm(Path64 path) => path.Select(q => (q.X / Scale, q.Y / Scale)).ToList();

    public static int ArcSteps(double r, double sweep, double tol = ArcTol)
    {
        if (r <= tol) return Math.Max(2, (int)(Math.Abs(sweep) / (Math.PI / 4)) + 1);
        double a = 2 * Math.Acos(Math.Max(-1.0, 1 - tol / r));
        return Math.Max(2, (int)Math.Ceiling(Math.Abs(sweep) / a));
    }

    public static List<Pt> Circle(double cx, double cy, double r)
    {
        int n = Math.Max(12, ArcSteps(r, 2 * Math.PI));
        var pts = new List<Pt>(n);
        for (int i = 0; i < n; i++)
            pts.Add((cx + r * Math.Cos(2 * Math.PI * i / n), cy + r * Math.Sin(2 * Math.PI * i / n)));
        return pts;
    }

    public static List<Pt> Rect(double cx, double cy, double w, double h) => new()
    {
        (cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2), (cx + w / 2, cy + h / 2), (cx - w / 2, cy + h / 2),
    };

    public static List<Pt> Rotate(List<Pt> pts, double degrees)
    {
        if (degrees == 0) return pts;
        double a = degrees * Math.PI / 180, c = Math.Cos(a), s = Math.Sin(a);
        return pts.Select(p => (p.X * c - p.Y * s, p.X * s + p.Y * c)).ToList();
    }

    public static Path64 ConvexHull(IEnumerable<Point64> points)
    {
        var pts = points.Select(p => (p.X, p.Y)).Distinct().OrderBy(p => p.X).ThenBy(p => p.Y).ToList();
        var hull = new Path64();
        if (pts.Count <= 2)
        {
            foreach (var p in pts) hull.Add(new Point64(p.X, p.Y));
            return hull;
        }
        // Cross products of nm coordinates can exceed 64 bits, so use doubles
        static double Cross((long X, long Y) o, (long X, long Y) a, (long X, long Y) b) =>
            (double)(a.X - o.X) * (b.Y - o.Y) - (double)(a.Y - o.Y) * (b.X - o.X);
        var lower = new List<(long X, long Y)>();
        var upper = new List<(long X, long Y)>();
        foreach (var p in pts)
        {
            while (lower.Count >= 2 && Cross(lower[^2], lower[^1], p) <= 0) lower.RemoveAt(lower.Count - 1);
            lower.Add(p);
        }
        for (int i = pts.Count - 1; i >= 0; i--)
        {
            while (upper.Count >= 2 && Cross(upper[^2], upper[^1], pts[i]) <= 0) upper.RemoveAt(upper.Count - 1);
            upper.Add(pts[i]);
        }
        foreach (var p in lower.Take(lower.Count - 1).Concat(upper.Take(upper.Count - 1)))
            hull.Add(new Point64(p.X, p.Y));
        return hull;
    }

    /// <summary>Clipper boolean operation with the NonZero fill rule.</summary>
    public static Paths64 Boolean(ClipType op, Paths64 subject, Paths64 clip)
    {
        var c = new Clipper64();
        c.AddSubject(subject);
        c.AddClip(clip);
        var solution = new Paths64();
        c.Execute(op, FillRule.NonZero, solution);
        return solution;
    }

    public static Paths64 Union(Paths64 paths) => Boolean(ClipType.Union, paths, new Paths64());

    public static PolyTree64 UnionTree(Paths64 paths)
    {
        var c = new Clipper64();
        c.AddSubject(paths);
        var tree = new PolyTree64();
        c.Execute(ClipType.Union, FillRule.NonZero, tree);
        return tree;
    }

    /// <summary>Offsets closed polygons by dMm with round joins.</summary>
    public static Paths64 Offset(Paths64 paths, double dMm)
    {
        var solution = new Paths64();
        if (paths.Count == 0) return solution;
        var co = new ClipperOffset(2.0, S(OffsetTol));
        co.AddPaths(paths, JoinType.Round, EndType.Polygon);
        co.Execute(S(dMm), solution);
        return solution;
    }

    /// <summary>Sweeps an open integer path with a circle of radius rMm (round ends).</summary>
    public static Paths64 Stroke(Path64 path, double rMm)
    {
        var ip = new Path64();
        foreach (var p in path)
            if (ip.Count == 0 || ip[^1].X != p.X || ip[^1].Y != p.Y) ip.Add(p);
        if (ip.Count == 1)
            return new Paths64 { ToInt(Circle(ip[0].X / Scale, ip[0].Y / Scale, rMm)) };
        var solution = new Paths64();
        var co = new ClipperOffset(2.0, S(ArcTol));
        co.AddPath(ip, JoinType.Round, EndType.Round);
        co.Execute(S(rMm), solution);
        return solution;
    }

    public static Path64 Positive(Path64 path)
    {
        if (Clipper.Area(path) >= 0) return path;
        var r = new Path64(path);
        r.Reverse();
        return r;
    }

    public static Paths64 Translate(Paths64 paths, long dx, long dy)
    {
        var result = new Paths64(paths.Count);
        foreach (var p in paths)
        {
            var q = new Path64(p.Count);
            foreach (var pt in p) q.Add(new Point64(pt.X + dx, pt.Y + dy));
            result.Add(q);
        }
        return result;
    }

    public static double PathLength(List<Pt> path)
    {
        double sum = 0;
        for (int i = 0; i < path.Count; i++)
        {
            var a = path[i];
            var b = path[(i + 1) % path.Count];
            sum += Math.Sqrt((b.X - a.X) * (b.X - a.X) + (b.Y - a.Y) * (b.Y - a.Y));
        }
        return sum;
    }
}

/// <summary>A message stored untranslated so it can be shown in the current language.</summary>
public sealed record Warning(string? Prefix, string Key, object[] Args)
{
    public string Id => Prefix + "|" + Key + "|" + string.Join("|", Args);
}
