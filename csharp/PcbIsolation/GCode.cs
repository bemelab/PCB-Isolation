// G-code writer with GRBL / Mach3 / LinuxCNC profiles. Units mm, absolute coordinates.
using System.Globalization;
using System.Text;

namespace PcbIsolation;

public sealed record ControllerProfile(string[] Header, string End, bool ToolChange);

public static class GCode
{
    // ToolChange true writes "Tn M6"; false writes M0 and waits for a manual change.
    public static readonly Dictionary<string, ControllerProfile> Profiles = new()
    {
        ["GRBL"] = new(new[] { "G21 G90 G17 G94" }, "M30", false),
        ["Mach3"] = new(new[] { "G21 G90 G17 G94", "G40 G49 G80" }, "M30", true),
        ["LinuxCNC"] = new(new[] { "G21 G90 G17 G94", "G40 G49 G80", "G64 P0.01" }, "M2", true),
    };

    static string F3(double v)
    {
        string s = v.ToString("F3", CultureInfo.InvariantCulture);
        return s == "-0.000" ? "0.000" : s;
    }

    static string G(double v) => v.ToString("0.###", CultureInfo.InvariantCulture);

    sealed class Writer
    {
        readonly Settings cfg;
        readonly ControllerProfile profile;
        public readonly List<string> Lines = new();
        public double CutLength, RapidLength;
        public Pt Pos = (0, 0);

        public Writer(Settings cfg, string title)
        {
            this.cfg = cfg;
            profile = Profiles.GetValueOrDefault(cfg.Profile) ?? Profiles["GRBL"];
            Lines.Add($"({title})");
            Lines.Add($"(Profile: {cfg.Profile}, units mm)");
        }

        public void Comment(string text) => Lines.Add($"({text})");

        public void Start()
        {
            Lines.AddRange(profile.Header);
            Lines.Add("G0 Z" + F3(cfg.SafeZ));
            Lines.Add("M3 S" + cfg.Rpm);
            Lines.Add("G4 P3");
        }

        public void Rapid(double x, double y)
        {
            Lines.Add($"G0 X{F3(x)} Y{F3(y)}");
            RapidLength += Math.Sqrt((x - Pos.X) * (x - Pos.X) + (y - Pos.Y) * (y - Pos.Y));
            Pos = (x, y);
        }

        /// <summary>Cuts a closed path once per Z level without retracting in between.</summary>
        public void ClosedPath(List<Pt> path, IEnumerable<double> zLevels, double feed, double plunge)
        {
            Rapid(path[0].X, path[0].Y);
            foreach (double z in zLevels)
            {
                Lines.Add($"G1 Z{F3(z)} F{F3(plunge)}");
                for (int i = 1; i <= path.Count; i++)
                {
                    var p = path[i % path.Count];
                    Lines.Add($"G1 X{F3(p.X)} Y{F3(p.Y)}" + (i == 1 ? " F" + F3(feed) : ""));
                }
                CutLength += Geo.PathLength(path);
            }
            Lines.Add("G0 Z" + F3(cfg.SafeZ));
        }

        public void Hole(double x, double y, double z, double plunge)
        {
            Rapid(x, y);
            Lines.Add($"G1 Z{F3(z)} F{F3(plunge)}");
            Lines.Add("G0 Z" + F3(cfg.SafeZ));
        }

        public void ChangeTool(int number, string description)
        {
            Lines.Add("M5");
            Comment("TOOL CHANGE: " + description);
            Lines.Add(profile.ToolChange ? $"T{number} M6" : "M0");
            Lines.Add("M3 S" + cfg.Rpm);
            Lines.Add("G4 P3");
        }

        public string Finish()
        {
            Lines.Add("G0 Z" + F3(cfg.SafeZ));
            Lines.Add("M5");
            Lines.Add("G0 X0.000 Y0.000");
            Lines.Add(profile.End);
            return string.Join("\n", Lines) + "\n";
        }
    }

    static (string Text, Writer W) Isolation(Result res, Settings cfg)
    {
        var w = new Writer(cfg, "PCB isolation milling");
        w.Comment($"Tool diameter {F3(cfg.ToolDia)} mm, depth {F3(cfg.CutDepth)} mm, {res.Isolation.Count} passes, overlap {G(cfg.Overlap)}%");
        w.Start();
        for (int k = 0; k < res.Isolation.Count; k++)
        {
            w.Comment($"Pass {k + 1}: {F3(res.Offsets[k])} mm from copper");
            foreach (var path in Project.OrderPaths(res.Isolation[k], w.Pos))
                w.ClosedPath(path, new[] { -Math.Abs(cfg.CutDepth) }, cfg.Feed, cfg.Plunge);
        }
        return (w.Finish(), w);
    }

    static (string Text, Writer W) Drill(Result res, Settings cfg)
    {
        var w = new Writer(cfg, "PCB drilling");
        var groups = res.Holes.GroupBy(h => Math.Round(h.Dia, 3)).OrderBy(g => g.Key).ToList();
        w.Comment($"Depth {F3(cfg.DrillDepth)} mm; {res.Holes.Count} holes, {groups.Count} diameters");
        w.Comment($"First tool: {F3(groups[0].Key)} mm drill");
        w.Start();
        for (int n = 0; n < groups.Count; n++)
        {
            double d = groups[n].Key;
            if (n > 0)
            {
                w.Lines.Add("G0 Z" + F3(cfg.SafeZ));
                w.ChangeTool(n + 1, $"{F3(d)} mm drill");
            }
            w.Comment($"T{n + 1}: {F3(d)} mm, {groups[n].Count()} holes");
            foreach (var p in Project.OrderPoints(groups[n].Select(h => (h.X, h.Y)), w.Pos))
                w.Hole(p.X, p.Y, -Math.Abs(cfg.DrillDepth), cfg.DrillPlunge);
        }
        return (w.Finish(), w);
    }

    static double Area(List<Pt> p)
    {
        double sum = 0;
        for (int i = 0; i < p.Count; i++)
        {
            var a = p[i];
            var b = p[(i + 1) % p.Count];
            sum += a.X * b.Y - b.X * a.Y;
        }
        return sum / 2;
    }

    static (string Text, Writer W) Outline(Result res, Settings cfg)
    {
        var w = new Writer(cfg, "PCB board outline");
        w.Comment($"End mill {F3(cfg.OutlineDia)} mm, depth {F3(cfg.OutlineDepth)} mm, {F3(cfg.OutlineStep)} mm per pass; NO HOLDING TABS");
        w.Start();
        double depth = Math.Abs(cfg.OutlineDepth);
        int n = Math.Max(1, (int)Math.Ceiling(depth / Math.Max(Math.Abs(cfg.OutlineStep), 1e-6) - 1e-9));
        var zLevels = Enumerable.Range(1, n).Select(k => -depth * k / n).ToList();
        // Inner cutouts (small area) first, the board outline last
        foreach (var path in res.Outline.OrderBy(p => Math.Abs(Area(p))))
        {
            int b = Enumerable.Range(0, path.Count)
                .MinBy(t => (path[t].X - w.Pos.X) * (path[t].X - w.Pos.X) + (path[t].Y - w.Pos.Y) * (path[t].Y - w.Pos.Y));
            w.ClosedPath(path.Skip(b).Concat(path.Take(b)).ToList(), zLevels, cfg.OutlineFeed, cfg.Plunge);
        }
        return (w.Finish(), w);
    }

    /// <summary>Writes every G-code file that can be produced; returns (filename, summary) pairs.</summary>
    public static List<(string File, string Info)> SaveAll(Result res, Settings cfg, string folder, string name)
    {
        Directory.CreateDirectory(folder);
        var written = new List<(string, string)>();
        void Save(string suffix, (string Text, Writer W) job, double speed)
        {
            string file = Path.Combine(folder, $"{name}_{suffix}.nc");
            File.WriteAllText(file, job.Text, Encoding.ASCII);
            string info = suffix == "drill"
                ? I18n.Tr("s_nholes", res.Holes.Count)
                : I18n.Tr("s_cut", job.W.CutLength, job.W.CutLength / Math.Max(speed, 1e-6), job.W.RapidLength);
            written.Add((file, info));
        }
        if (res.Isolation.Any(p => p.Count > 0)) Save("isolation", Isolation(res, cfg), cfg.Feed);
        if (res.Holes.Count > 0) Save("drill", Drill(res, cfg), cfg.DrillPlunge);
        if (res.Outline.Count > 0) Save("outline", Outline(res, cfg), cfg.OutlineFeed);
        return written;
    }
}
