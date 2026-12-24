// Entry point. Without arguments the window opens; with arguments it runs on the command line:
//   PcbIsolation --copper board.gtl [--drill board.drl] [--outline board.gko] --out folder [--name n] [--lang tr]
// Settings use the same names as the Python version: --tool_dia 0.15 --passes 3 --profile LinuxCNC ...
using System.Globalization;
using System.Runtime.InteropServices;
using System.Text;

namespace PcbIsolation;

static class Program
{
    [DllImport("kernel32.dll")]
    static extern bool AttachConsole(int processId);

    [STAThread]
    static int Main(string[] args)
    {
        // Numbers are always read and written with a decimal point, whatever the system locale
        CultureInfo.DefaultThreadCurrentCulture = CultureInfo.InvariantCulture;
        CultureInfo.CurrentCulture = CultureInfo.InvariantCulture;
        I18n.SetLanguage(I18n.DefaultLanguage());
        ApplicationConfiguration.Initialize();
        if (args.Length == 0)
        {
            Application.Run(new MainForm());
            return 0;
        }
        AttachConsole(-1);          // a GUI program has no console of its own; use the caller's
        Console.OutputEncoding = Encoding.UTF8;
        return CommandLine(args);
    }

    static int CommandLine(string[] args)
    {
        var files = new Dictionary<string, string>();
        var cfg = new Settings();
        string outFolder = ".", name = "", screenshot = "";
        bool gui = false;
        for (int i = 0; i < args.Length; i++)
        {
            string option = args[i].TrimStart('-');
            string value = i + 1 < args.Length ? args[i + 1] : "";
            bool ok = args[i].StartsWith("--") && i + 1 < args.Length;
            if (ok)
            {
                switch (option)
                {
                    case "copper" or "drill" or "outline": files[option] = value; break;
                    case "out": outFolder = value; break;
                    case "name": name = value; break;
                    case "lang": I18n.SetLanguage(value); break;
                    case "screenshot": screenshot = value; break;
                    case "gui": gui = value == "1"; break;
                    default: ok = Settings.Property(option) != null && cfg.Set(option, value); break;
                }
            }
            if (!ok)
            {
                Console.Error.WriteLine(I18n.Tr("err_option", args[i]));
                return 2;
            }
            i++;
        }
        var errors = cfg.Validate();
        if (errors.Count == 0 && files.Count == 0) errors.Add(I18n.Tr("err_no_input"));
        if (errors.Count > 0)
        {
            Console.Error.WriteLine(string.Join(Environment.NewLine, errors));
            return 2;
        }

        if (gui)
        {
            // Opens the window with the given files already loaded
            var window = new MainForm();
            window.Shown += (_, _) =>
            {
                if (files.TryGetValue("copper", out var c)) window.LoadFile("copper", c);
                if (files.TryGetValue("drill", out var d)) window.LoadFile("drill", d);
                if (files.TryGetValue("outline", out var e)) window.LoadFile("edge", e);
            };
            Application.Run(window);
            return 0;
        }
        if (screenshot != "")
        {
            // Opens the window with the given files and saves a picture of it
            using var form = new MainForm();
            form.Show();
            if (files.TryGetValue("copper", out var c)) form.LoadFile("copper", c);
            if (files.TryGetValue("drill", out var d)) form.LoadFile("drill", d);
            if (files.TryGetValue("outline", out var e)) form.LoadFile("edge", e);
            Application.DoEvents();
            form.SaveScreenshot(screenshot);
            return 0;
        }

        var project = new Project();
        if (files.TryGetValue("copper", out var copper)) project.LoadCopper(copper);
        if (files.TryGetValue("outline", out var edge)) project.LoadEdge(edge);
        if (files.TryGetValue("drill", out var drill)) project.LoadDrill(drill);
        var result = project.Compute(cfg);
        foreach (string line in project.Summary(result)) Console.WriteLine(line);
        if (name == "") name = Path.GetFileNameWithoutExtension(project.FirstFile);
        foreach (var (file, info) in GCode.SaveAll(result, cfg, outFolder, name))
            Console.WriteLine(I18n.Tr("s_written", file, info));
        return 0;
    }
}
