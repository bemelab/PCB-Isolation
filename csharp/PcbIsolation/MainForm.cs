// Main window: settings on the left, zoomable preview of copper and tool paths on the right.
using System.Drawing.Drawing2D;
using Clipper2Lib;

namespace PcbIsolation;

/// <summary>Draws copper, cut swath, tool paths, holes and outline with zoom and pan.</summary>
public sealed class PreviewPanel : Panel
{
    static readonly Color Background = Color.FromArgb(0x10, 0x24, 0x1a);
    static readonly Color CopperColor = Color.FromArgb(0xc9, 0x8a, 0x2b);
    static readonly Color[] PassColors =
    {
        Color.FromArgb(0x7f, 0xe9, 0xff), Color.FromArgb(0x9d, 0xff, 0x8a),
        Color.FromArgb(0xff, 0xe6, 0x6b), Color.FromArgb(0xff, 0x9f, 0xd0),
    };

    Result? result;
    Settings cfg = new();
    GraphicsPath? copper, outline;
    readonly List<GraphicsPath> passes = new();
    float scale = 1, tx, ty;            // screen = (x * scale + tx, -y * scale + ty)
    Point drag;
    bool fitted = true;                 // false once the user zooms or pans; a fitted view follows the window size

    public bool ShowCopper = true, ShowSwath = true, ShowPath = true, ShowHoles = true, ShowOutline = true;
    public event Action<double, double, double>? Hover;

    public PreviewPanel()
    {
        DoubleBuffered = true;
        ResizeRedraw = true;
        BackColor = Background;
    }

    static GraphicsPath ToPath(IEnumerable<List<Pt>> polygons)
    {
        var gp = new GraphicsPath(FillMode.Winding);
        foreach (var p in polygons)
            if (p.Count >= 3) gp.AddPolygon(p.Select(q => new PointF((float)q.X, (float)q.Y)).ToArray());
        return gp;
    }

    public void SetResult(Result res, Settings settings)
    {
        result = res;
        cfg = settings;
        copper?.Dispose();
        outline?.Dispose();
        foreach (var p in passes) p.Dispose();
        passes.Clear();
        // Union output has positive outers and negative holes, so Winding fill leaves holes empty
        copper = ToPath(res.Copper.Select(Geo.ToMm));
        foreach (var pass in res.Isolation) passes.Add(ToPath(pass));
        outline = ToPath(res.Outline);
        Fit();
    }

    public void Fit()
    {
        if (result == null) return;
        double x0 = double.MaxValue, y0 = double.MaxValue, x1 = double.MinValue, y1 = double.MinValue;
        void Extend(RectangleF r, double margin)
        {
            if (r.Width <= 0 && r.Height <= 0) return;
            x0 = Math.Min(x0, r.Left - margin);
            y0 = Math.Min(y0, r.Top - margin);
            x1 = Math.Max(x1, r.Right + margin);
            y1 = Math.Max(y1, r.Bottom + margin);
        }
        if (copper != null) Extend(copper.GetBounds(), 0);
        foreach (var p in passes) Extend(p.GetBounds(), cfg.ToolDia / 2);
        if (outline != null) Extend(outline.GetBounds(), cfg.OutlineDia / 2);
        foreach (var h in result.Holes)
            Extend(new RectangleF((float)(h.X - h.Dia / 2), (float)(h.Y - h.Dia / 2), (float)h.Dia, (float)h.Dia), 0);
        if (x0 > x1) return;
        double w = Math.Max(ClientSize.Width, 50), hgt = Math.Max(ClientSize.Height, 50);
        scale = (float)(0.92 * Math.Min(w / Math.Max(x1 - x0, 1e-6), hgt / Math.Max(y1 - y0, 1e-6)));
        tx = (float)(w / 2 - (x0 + x1) / 2 * scale);
        ty = (float)(hgt / 2 + (y0 + y1) / 2 * scale);
        fitted = true;
        Invalidate();
    }

    public void Zoom(float cx, float cy, float factor)
    {
        tx = cx + (tx - cx) * factor;
        ty = cy + (ty - cy) * factor;
        scale *= factor;
        fitted = false;
        Invalidate();
    }

    protected override void OnResize(EventArgs e)
    {
        base.OnResize(e);
        if (fitted) Fit();                  // keep the whole board visible when the window changes size
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        var g = e.Graphics;
        g.Clear(Background);
        if (result == null) return;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        g.TranslateTransform(tx, ty);
        g.ScaleTransform(scale, -scale);        // world Y points up
        float px = 1f / scale;                  // one screen pixel in mm

        if (ShowCopper && copper != null)
        {
            using var brush = new SolidBrush(CopperColor);
            g.FillPath(brush, copper);
        }
        if (ShowSwath)
        {
            // Swath: the tool path drawn at the real tool width
            using var iso = new Pen(Color.FromArgb(0x2f, 0x6f, 0x8f), Math.Max((float)cfg.ToolDia, px)) { LineJoin = LineJoin.Round };
            foreach (var p in passes) g.DrawPath(iso, p);
            using var cut = new Pen(Color.FromArgb(0x5a, 0x3f, 0x6b), Math.Max((float)cfg.OutlineDia, px)) { LineJoin = LineJoin.Round };
            if (outline != null) g.DrawPath(cut, outline);
        }
        if (ShowPath)
            for (int k = 0; k < passes.Count; k++)
            {
                using var pen = new Pen(PassColors[k % PassColors.Length], px);
                g.DrawPath(pen, passes[k]);
            }
        if (ShowOutline && outline != null)
        {
            using var pen = new Pen(Color.FromArgb(0xff, 0x5c, 0xf4), px);
            g.DrawPath(pen, outline);
        }
        if (ShowHoles)
        {
            using var edge = new Pen(Color.FromArgb(0xff, 0x30, 0x30), px);
            foreach (var h in result.Holes)
            {
                var r = new RectangleF((float)(h.X - h.Dia / 2), (float)(h.Y - h.Dia / 2), (float)h.Dia, (float)h.Dia);
                g.FillEllipse(Brushes.White, r);
                g.DrawEllipse(edge, r);
            }
        }
        // Origin axes: X red, Y green
        using var xAxis = new Pen(Color.FromArgb(0xff, 0x40, 0x40), px * 1.5f);
        using var yAxis = new Pen(Color.FromArgb(0x40, 0xff, 0x40), px * 1.5f);
        g.DrawLine(xAxis, 0, 0, 3, 0);
        g.DrawLine(yAxis, 0, 0, 0, 3);
    }

    protected override void OnMouseEnter(EventArgs e)
    {
        Focus();                                // the wheel goes to the focused control
        base.OnMouseEnter(e);
    }

    protected override void OnMouseWheel(MouseEventArgs e)
    {
        Zoom(e.X, e.Y, e.Delta > 0 ? 1.25f : 0.8f);
        base.OnMouseWheel(e);
    }

    protected override void OnMouseDown(MouseEventArgs e)
    {
        drag = e.Location;
        base.OnMouseDown(e);
    }

    protected override void OnMouseMove(MouseEventArgs e)
    {
        if (e.Button == MouseButtons.Left)
        {
            tx += e.X - drag.X;
            ty += e.Y - drag.Y;
            drag = e.Location;
            fitted = false;
            Invalidate();
        }
        Hover?.Invoke((e.X - tx) / scale, -(e.Y - ty) / scale, scale);
        base.OnMouseMove(e);
    }
}

public sealed class MainForm : Form
{
    // Settings fields in display order; names starting with "sec_" are section headings
    static readonly string[] Fields =
    {
        "sec_isolation", "tool_dia", "cut_depth", "passes", "overlap", "feed", "plunge",
        "sec_general", "safe_z", "rpm",
        "sec_drill", "drill_depth", "drill_plunge",
        "sec_outline", "outline_dia", "outline_depth", "outline_step", "outline_feed",
    };

    readonly Project project = new();
    Result? result;
    Settings cfg = new();
    readonly List<(Control Control, string Key)> texts = new();     // updated on language change
    readonly Dictionary<string, TextBox> inputs = new();
    readonly Dictionary<string, Label> fileLabels = new();
    readonly List<string> written = new();
    readonly ComboBox languageBox = new() { DropDownStyle = ComboBoxStyle.DropDownList, Width = 100 };
    readonly ComboBox profileBox = new() { DropDownStyle = ComboBoxStyle.DropDownList, Width = 90 };
    readonly CheckBox mirrorBox = new() { AutoSize = true };
    readonly CheckBox zeroBox = new() { AutoSize = true, Checked = true };
    readonly TextBox log = new() { Multiline = true, ReadOnly = true, ScrollBars = ScrollBars.Vertical, Font = new Font("Consolas", 8f) };
    readonly PreviewPanel preview = new() { Dock = DockStyle.Fill };
    readonly Label status = new() { Dock = DockStyle.Bottom, Height = 22, TextAlign = ContentAlignment.MiddleLeft };

    public MainForm()
    {
        ClientSize = new Size(1280, 860);
        StartPosition = FormStartPosition.CenterScreen;
        Font = new Font("Segoe UI", 9f);

        const int width = 330, pad = 8, inner = width - 2 * pad;
        var left = new Panel { Dock = DockStyle.Left, Width = width + SystemInformation.VerticalScrollBarWidth, AutoScroll = true };
        MinimumSize = new Size(760, 480);
        Padding = new Padding(0, 6, 8, 6);      // frame around the dark preview so it does not run into the window edge
        int y = pad;
        T Add<T>(T control, int x, int w, int h, bool advance = true) where T : Control
        {
            control.SetBounds(pad + x, y, w, h);
            left.Controls.Add(control);
            if (advance) y += h + 3;
            return control;
        }
        T Text<T>(T control, string key) where T : Control
        {
            texts.Add((control, key));
            return control;
        }

        Add(Text(new Label(), "language"), 0, 120, 22, false);
        Add(languageBox, inner - 100, 100, 24);
        foreach (var (_, name) in I18n.Languages) languageBox.Items.Add(name);
        languageBox.SelectedIndex = I18n.Language == "tr" ? 1 : 0;
        languageBox.SelectedIndexChanged += (_, _) =>
        {
            I18n.SetLanguage(I18n.Languages[languageBox.SelectedIndex].Code);
            Retranslate();
        };

        foreach (var (key, textKey, filter, loader) in new (string, string, string, Action<string>)[]
        {
            ("copper", "open_copper", "Gerber|*.gbr;*.gtl;*.gbl;*.cmp;*.sol;*.top;*.bot;*.g*", project.LoadCopper),
            ("drill", "open_drill", "Excellon|*.drl;*.drd;*.xln;*.txt;*.nc", project.LoadDrill),
            ("edge", "open_edge", "Gerber|*.gbr;*.gko;*.gm1;*.gml;*.g*", project.LoadEdge),
        })
        {
            var button = Add(Text(new Button(), textKey), 0, inner, 26);
            string dialogKey = "dlg_" + key, k = key, f = filter;
            button.Click += (_, _) =>
            {
                using var dlg = new OpenFileDialog { Title = I18n.Tr(dialogKey), Filter = f + "|" + I18n.Tr("all_files") + "|*.*" };
                if (dlg.ShowDialog(this) == DialogResult.OK) LoadFile(k, dlg.FileName);
            };
            fileLabels[key] = Add(new Label { ForeColor = Color.DimGray }, 0, inner, 18);
        }

        var bold = new Font(Font, FontStyle.Bold);
        var defaults = new Settings();
        foreach (string name in Fields)
        {
            if (name.StartsWith("sec_"))
            {
                y += 4;
                Add(Text(new Label { Font = bold }, name), 0, inner, 18);
                continue;
            }
            Add(Text(new Label(), "f_" + name), 0, inner - 78, 20, false);
            inputs[name] = Add(new TextBox { Text = defaults.Get(name) }, inner - 72, 72, 23);
        }
        y += 4;
        Add(Text(new Label(), "controller"), 0, inner - 96, 22, false);
        Add(profileBox, inner - 90, 90, 24);
        foreach (string p in GCode.Profiles.Keys) profileBox.Items.Add(p);
        profileBox.SelectedIndex = 0;
        Add(Text(mirrorBox, "mirror"), 0, inner, 22);
        Add(Text(zeroBox, "zero_origin"), 0, inner, 22);
        y += 4;
        Add(Text(new Button(), "compute"), 0, inner, 28).Click += (_, _) => Compute();
        Add(Text(new Button(), "save"), 0, inner, 28).Click += (_, _) => Save();
        Add(Text(new Button(), "fit"), 0, inner, 28).Click += (_, _) => preview.Fit();

        // Layer switches and the summary sit under the preview so the left panel fits the screen
        var layerBar = new FlowLayoutPanel { Dock = DockStyle.Top, Height = 28, Padding = new Padding(4, 2, 0, 0) };
        foreach (var (key, setter) in new (string, Action<bool>)[]
        {
            ("l_copper", v => preview.ShowCopper = v), ("l_swath", v => preview.ShowSwath = v),
            ("l_path", v => preview.ShowPath = v), ("l_holes", v => preview.ShowHoles = v),
            ("l_outline", v => preview.ShowOutline = v),
        })
        {
            var box = Text(new CheckBox { Checked = true, AutoSize = true, Margin = new Padding(3, 3, 14, 0) }, key);
            var set = setter;
            box.CheckedChanged += (_, _) =>
            {
                set(box.Checked);
                preview.Invalidate();
            };
            layerBar.Controls.Add(box);
        }
        log.Dock = DockStyle.Fill;
        var bottom = new Panel { Dock = DockStyle.Bottom, Height = 150 };
        bottom.Controls.Add(log);           // added first so it fills what the bars leave
        bottom.Controls.Add(layerBar);
        bottom.Controls.Add(status);

        preview.Hover += (px, py, s) => status.Text = I18n.Tr("status_pos", px, py, s);
        Controls.Add(preview);
        Controls.Add(bottom);
        Controls.Add(left);
        Retranslate();
    }

    // -------------------------------------------------------------------- language
    void Retranslate()
    {
        Text = I18n.Tr("title");
        foreach (var (control, key) in texts) control.Text = I18n.Tr(key);
        foreach (var (key, label) in fileLabels)
        {
            string file = project.Files[key];
            label.Text = file == "" ? I18n.Tr("none") : Path.GetFileName(file);
        }
        status.Text = I18n.Tr("status_hint");
        RefreshLog();
    }

    void RefreshLog()
    {
        var lines = result == null ? new List<string>() : project.Summary(result);
        lines.AddRange(written);
        log.Text = string.Join(Environment.NewLine, lines);
    }

    // ----------------------------------------------------------------------- files
    public void LoadFile(string key, string filename)
    {
        try
        {
            if (key == "copper") project.LoadCopper(filename);
            else if (key == "drill") project.LoadDrill(filename);
            else project.LoadEdge(filename);
        }
        catch (Exception e)         // damaged file etc.
        {
            MessageBox.Show(this, filename + "\n\n" + e.Message, I18n.Tr("err_file"), MessageBoxButtons.OK, MessageBoxIcon.Error);
            return;
        }
        fileLabels[key].Text = Path.GetFileName(filename);
        fileLabels[key].ForeColor = Color.Black;
        Compute();
    }

    // --------------------------------------------------------------------- compute
    Settings? ReadSettings()
    {
        var s = new Settings();
        var errors = new List<string>();
        foreach (var (name, box) in inputs)
            if (!s.Set(name, box.Text))
                errors.Add(I18n.Tr("err_nan", I18n.Tr("f_" + name), box.Text));
        s.Profile = (string)profileBox.SelectedItem!;
        s.Mirror = mirrorBox.Checked;
        s.ZeroOrigin = zeroBox.Checked;
        if (errors.Count == 0) errors = s.Validate();
        if (errors.Count == 0) return s;
        MessageBox.Show(this, string.Join("\n", errors), I18n.Tr("err_settings"), MessageBoxButtons.OK, MessageBoxIcon.Error);
        return null;
    }

    public bool Compute()
    {
        if (project.Copper == null && project.Edge == null && project.Holes.Count == 0) return false;
        var s = ReadSettings();
        if (s == null) return false;
        cfg = s;
        Cursor = Cursors.WaitCursor;
        try
        {
            result = project.Compute(cfg);
        }
        finally
        {
            Cursor = Cursors.Default;
        }
        written.Clear();
        RefreshLog();
        preview.SetResult(result, cfg);
        return true;
    }

    void Save()
    {
        if (!Compute()) return;
        string first = project.FirstFile;
        using var dlg = new FolderBrowserDialog { Description = I18n.Tr("dlg_folder"), UseDescriptionForTitle = true,
            SelectedPath = Path.GetDirectoryName(first) ?? "" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        foreach (var (file, info) in GCode.SaveAll(result!, cfg, dlg.SelectedPath, Path.GetFileNameWithoutExtension(first)))
            written.Add(I18n.Tr("s_written", Path.GetFileName(file), info));
        RefreshLog();
    }

    /// <summary>Renders the window to an image file (used to check the preview without a person).</summary>
    public void SaveScreenshot(string filename)
    {
        using var bmp = new Bitmap(ClientSize.Width, ClientSize.Height);
        DrawToBitmap(bmp, new Rectangle(Point.Empty, ClientSize));
        bmp.Save(filename);
    }
}
