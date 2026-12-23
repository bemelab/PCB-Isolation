# PCB Isolation Milling (Gerber to G-code)

*Türkçe: [README.tr.md](README.tr.md)*

Reads a copper layer Gerber (RS-274X) file, builds isolation tool paths around the
copper with Clipper and saves them as G-code. Optionally produces drilling G-code from
an Excellon file and a board outline cut from an edge Gerber. The window and all
messages are available in English and Turkish.

## Install

Python 3.13 and one package:

```
python -m pip install pyclipper
```

## Window

```
python pcb_isolation.py
```

1. **Open copper Gerber** (and the **drill** and **outline** files if needed).
2. Change the settings on the left and press **Compute**. In the preview orange is
   copper, the blue band is what the tool removes (drawn at real width), thin lines are
   the tool centre, white circles are holes and purple is the outline cut.
   Mouse wheel zooms, dragging pans.
3. **Save G-code** asks for a folder and writes `name_isolation.nc`, `name_drill.nc`
   and `name_outline.nc` (separate files because each job needs a different tool).

The language is chosen in the box at the top left; it follows the system language at
start-up. If a line starting with **WARNING** appears, some gaps are narrower than the
tool and those traces will not be separated. Use a smaller tool.

## Command line

```
python pcb_isolation.py --copper examples/sample_copper.gbr --drill examples/sample_drill.drl --outline examples/sample_edge.gbr --out output --name sample
```

Settings use the same names: `--tool_dia 0.15 --cut_depth 0.05 --passes 3 --overlap 30
--feed 200 --plunge 60 --rpm 12000 --safe_z 2 --profile LinuxCNC --mirror 1
--zero_origin 1 --lang tr` (full list: `python pcb_isolation.py --help`).

To check the generated files independently, run `verify.py` with the same arguments:

```
python verify.py --copper examples/sample_copper.gbr --drill examples/sample_drill.drl --outline examples/sample_edge.gbr --out output --name sample
```

## Settings

| Setting | Meaning |
|---|---|
| Tool diameter | Diameter of a flat tool. For a V-bit, the effective width at cut depth: `tip width + 2 x depth x tan(angle/2)` (30 degrees, 0.1 mm tip, 0.05 mm depth gives 0.127 mm) |
| Passes / overlap | The first pass is one tool radius from copper; each next one is `diameter x (1 - overlap)` further out |
| Controller | GRBL, Mach3 or LinuxCNC (header, program end and tool change lines differ) |
| Mirror | Mirrors X to mill the bottom layer with the board flipped (also applied to holes and outline) |
| Move lower-left corner to X0 Y0 | Moves the lower-left corner of everything loaded to the origin |

G-code is in mm (G21), absolute (G90) and uses only G0/G1. When the drill diameter
changes, GRBL gets `M0` (pause, change by hand) and Mach3/LinuxCNC get `Tn M6`.

## C# version

`csharp/PcbIsolation` is the same program in C# (.NET 10, WinForms) built on the real
**Clipper2** NuGet package. It has the same window, languages, settings, controller
profiles and output file names.

```
dotnet build csharp/PcbIsolation -c Release
csharp\PcbIsolation\bin\Release\net10.0-windows\PcbIsolation.exe
```

With arguments it runs on the command line, using the same option names as the Python
version (`--copper`, `--drill`, `--outline`, `--out`, `--name`, `--lang`, `--tool_dia` ...).
Its G-code for all three test boards passed `verify.py`, which recomputes the copper
with the independent Python code. It has no arc output either, and the limits below
apply to it as well (except the Clipper version note).

## How it was verified

Three boards were processed and `verify.py` passed on all of them: the sample in
`examples/sample_*` and the top and (mirrored) bottom layer of the example board from
the `curtacircuitos/pcb-tools` repository (`examples/github_pcb-tools`, Eagle output,
inch units, 2522 draws). The check parses the G-code from scratch and confirms that
G21/G90 come before motion, rapids happen only at safe Z, G0 never moves down, every
cut is a closed contour, and the tool centre never gets closer to copper than the tool
radius (for example radius 0.100 mm, shortest measured distance 0.1023 mm).

The clearance on the GitHub board is about 0.203 mm, so a 0.2 mm tool triggers the
warning; it mills cleanly with 0.15 mm.

## Known limits

- **Clipper version:** the Python package `pyclipper` wraps Clipper 6.4, the predecessor
  of Clipper2 by the same author. The operations used (union, difference, offset) are the same.
- **No arc output:** G-code contains only line segments (G1); no G2/G3. Arcs are split
  with about 2 um chord error, so the files are long.
- **Tolerance:** the tool path is kept at radius + 3 um from copper; circles in the
  Gerber become polygons, so the real copper edge can differ by up to 2 um.
- **Unsupported Gerber features:** step and repeat (SR), block apertures (AB), LM/LR/LS
  transforms, negative image (IPNEG), macro primitive 6 (moire). They produce a warning
  line and are never skipped silently. Draws with a non-circular aperture are
  approximated by sweeping the aperture's convex hull.
- **Excellon:** routed slots are skipped and G85 slots become two end holes. If the
  number format cannot be read from the header, metric 3.3 and inch 2.4 are assumed.
- **Outline:** no holding tabs; the board comes loose on the last pass, so fix it with
  tape or glue it to a spoil board. Inner cutouts are cut first. The outline cut was
  tested only with the sample file (the GitHub board has no edge file).
- **Origin:** the edge line width is part of the bounding box, so X0 Y0 lies half a
  line width outside the board corner.
- No height map (auto-level), copper clearing (rub-out), tool wear compensation or
  ramped entry; the plunge is a straight Z move.
- **Not tested on a real machine.** Check the G-code in a simulator (CAMotics,
  NC Viewer) and with a dry run in the air before the first cut.

## Files

| File | Contents |
|---|---|
| `pcb_isolation.py` | Window and command line |
| `gerber.py` | RS-274X parser and Clipper helpers |
| `excellon.py` | Drill file reader |
| `toolpath.py` | Isolation passes, outline, settings |
| `gcode.py` | G-code writer and controller profiles |
| `i18n.py` | English and Turkish texts |
| `verify.py` | Independent check of the generated G-code |
| `csharp/PcbIsolation/` | C# (WinForms, Clipper2) version |
| `examples/`, `output/` | Input files and the G-code generated from them |

## License

MIT, see [LICENSE](LICENSE). The files in `examples/github_pcb-tools` come from another project under Apache License 2.0 (see `SOURCE.txt` there).
The boards in `examples/tracespace_arduino-uno` and `examples/tracespace_clockblock` are larger test boards under Creative Commons Attribution-ShareAlike (see `SOURCE.txt` and `LICENSE` in each folder); they are not covered by the MIT license.
