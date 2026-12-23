"""PCB isolation milling: Gerber to G-code. Tkinter window and command line.

Window:        python pcb_isolation.py
Command line:  python pcb_isolation.py --copper board.gtl [--drill board.drl] [--outline board.gko] --out folder
"""
import argparse
import dataclasses
import os
import sys

import i18n
from i18n import tr, render
from toolpath import Settings, Project, path_length
from gcode import save_all, PROFILES
from gerber import union, SCALE

# (settings field or section key, is_section)
FIELDS = [
    ('sec_isolation', True),
    ('tool_dia', False), ('cut_depth', False), ('passes', False), ('overlap', False),
    ('feed', False), ('plunge', False),
    ('sec_general', True),
    ('safe_z', False), ('rpm', False),
    ('sec_drill', True),
    ('drill_depth', False), ('drill_plunge', False),
    ('sec_outline', True),
    ('outline_dia', False), ('outline_depth', False), ('outline_step', False), ('outline_feed', False),
]
TYPES = {f.name: f.type for f in dataclasses.fields(Settings)}


def validate(cfg):
    """Returns a list of translated error messages (empty if the settings are valid)."""
    errors = []
    if cfg.tool_dia <= 0 or cfg.outline_dia <= 0:
        errors.append(tr('v_dia'))
    if cfg.safe_z <= 0:
        errors.append(tr('v_safe_z'))
    if not 0 <= cfg.overlap < 100:
        errors.append(tr('v_overlap'))
    if cfg.passes < 1:
        errors.append(tr('v_passes'))
    if min(cfg.feed, cfg.plunge, cfg.drill_plunge, cfg.outline_feed) <= 0:
        errors.append(tr('v_feed'))
    if cfg.profile not in PROFILES:
        errors.append(tr('v_profile', cfg.profile))
    return errors


def summary(project, res):
    lines = []
    if project.copper:
        c = project.copper.counts
        lines.append(tr('s_copper', c['flash'], c['draw'], c['arc'], c['region'], len(res.copper)))
    x0, y0, x1, y1 = res.bbox
    lines.append(tr('s_size', x1 - x0, y1 - y0, x0, x1, y0, y1))
    for k, paths in enumerate(res.isolation):
        lines.append(tr('s_pass', k + 1, len(paths), sum(path_length(p) for p in paths)))
    if res.holes:
        diameters = sorted({round(d, 3) for d, _, _ in res.holes})
        lines.append(tr('s_holes', len(res.holes), ', '.join('%.2f' % d for d in diameters)))
    if res.outline:
        lines.append(tr('s_outline', len(res.outline)))
    return lines + [render(w) for w in res.warnings]


# -------------------------------------------------------------------- window
def window():
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox

    BACKGROUND, COPPER = '#10241a', '#c98a2b'

    class App(tk.Tk):
        def __init__(self):
            super().__init__()
            self.geometry('1280x900')
            self.project = Project()
            self.result = None
            self.cfg = Settings()
            self.scale, self.tx, self.ty = 1.0, 0.0, 0.0
            self.vars = {}
            self.texts = []          # (widget, translation key) pairs, updated on language change
            self.log_lines = []      # callables returning text, so the log can be re-translated
            left = ttk.Frame(self, padding=6)
            left.pack(side='left', fill='y')

            row = ttk.Frame(left)
            row.pack(fill='x', pady=(0, 4))
            self.text(ttk.Label(row), 'language').pack(side='left')
            self.language = tk.StringVar(value=i18n.LANGUAGES[i18n.get_language()])
            box = ttk.Combobox(row, textvariable=self.language, values=list(i18n.LANGUAGES.values()),
                               width=10, state='readonly')
            box.pack(side='right')
            box.bind('<<ComboboxSelected>>', self.change_language)

            self.file_labels = {}
            for key, text_key, fn in (('copper', 'open_copper', self.open_copper),
                                      ('drill', 'open_drill', self.open_drill),
                                      ('edge', 'open_edge', self.open_edge)):
                self.text(ttk.Button(left, command=fn), text_key).pack(fill='x', pady=1)
                self.file_labels[key] = ttk.Label(left, foreground='#666', width=38)
                self.file_labels[key].pack(fill='x')
            grid = ttk.Frame(left)
            grid.pack(fill='x', pady=4)
            defaults = Settings()
            for r, (name, is_section) in enumerate(FIELDS):
                if is_section:
                    self.text(ttk.Label(grid, font=('Segoe UI', 9, 'bold')), name).grid(
                        row=r, column=0, sticky='w', pady=(5, 0))
                    continue
                self.text(ttk.Label(grid), 'f_' + name).grid(row=r, column=0, sticky='w')
                v = tk.StringVar(value=str(getattr(defaults, name)))
                ttk.Entry(grid, textvariable=v, width=9).grid(row=r, column=1, padx=4)
                self.vars[name] = v
            r = len(FIELDS)
            self.text(ttk.Label(grid), 'controller').grid(row=r, column=0, sticky='w', pady=(5, 0))
            self.profile = tk.StringVar(value='GRBL')
            ttk.Combobox(grid, textvariable=self.profile, values=list(PROFILES), width=9,
                         state='readonly').grid(row=r, column=1, pady=(5, 0))
            self.mirror = tk.BooleanVar(value=False)
            self.zero_origin = tk.BooleanVar(value=True)
            self.text(ttk.Checkbutton(left, variable=self.mirror), 'mirror').pack(anchor='w')
            self.text(ttk.Checkbutton(left, variable=self.zero_origin), 'zero_origin').pack(anchor='w')
            self.text(ttk.Button(left, command=self.compute), 'compute').pack(fill='x', pady=(6, 1))
            self.text(ttk.Button(left, command=self.save), 'save').pack(fill='x', pady=1)
            self.text(ttk.Button(left, command=self.fit), 'fit').pack(fill='x', pady=1)
            layers = ttk.Frame(left)
            layers.pack(fill='x', pady=4)
            self.visible = {}
            for k, (tag, key) in enumerate((('copper', 'l_copper'), ('swath', 'l_swath'), ('path', 'l_path'),
                                            ('holes', 'l_holes'), ('outline', 'l_outline'))):
                v = tk.BooleanVar(value=True)
                self.text(ttk.Checkbutton(layers, variable=v, command=self.apply_visibility), key).grid(
                    row=k // 3, column=k % 3, sticky='w')
                self.visible[tag] = v
            self.log = tk.Text(left, width=44, height=10, wrap='word', font=('Consolas', 8))
            self.log.pack(fill='both', expand=True)
            right = ttk.Frame(self)
            right.pack(side='left', fill='both', expand=True)
            self.canvas = tk.Canvas(right, bg=BACKGROUND, highlightthickness=0)
            self.canvas.pack(fill='both', expand=True)
            self.status = ttk.Label(right, anchor='w')
            self.status.pack(fill='x')
            c = self.canvas
            c.bind('<MouseWheel>', self.on_wheel)
            c.bind('<ButtonPress-1>', lambda e: setattr(self, '_drag', (e.x, e.y)))
            c.bind('<B1-Motion>', self.on_drag)
            c.bind('<Motion>', self.on_motion)
            self.retranslate()

        # ------------------------------------------------------------ language
        def text(self, widget, key):
            self.texts.append((widget, key))
            return widget

        def retranslate(self):
            self.title(tr('title'))
            for widget, key in self.texts:
                widget.config(text=tr(key))
            for key, label in self.file_labels.items():
                name = self.project.files[key]
                label.config(text=os.path.basename(name) if name else tr('none'))
            self.status.config(text=tr('status_hint'))
            self.refresh_log()

        def change_language(self, _event=None):
            code = next(k for k, v in i18n.LANGUAGES.items() if v == self.language.get())
            i18n.set_language(code)
            self.retranslate()

        def refresh_log(self):
            self.log.delete('1.0', 'end')
            for line in self.log_lines:
                self.log.insert('end', line() + '\n')
            self.log.see('end')

        # --------------------------------------------------------------- files
        def _open(self, key, title_key, types, loader):
            filename = filedialog.askopenfilename(title=tr(title_key),
                                                  filetypes=types + [(tr('all_files'), '*.*')])
            if filename:
                self.load(key, filename, loader)

        def load(self, key, filename, loader=None):
            loader = loader or {'copper': self.project.load_copper, 'drill': self.project.load_drill,
                                'edge': self.project.load_edge}[key]
            try:
                loader(filename)
            except Exception as e:      # damaged file etc.
                messagebox.showerror(tr('err_file'), '%s\n\n%s' % (filename, e))
                return
            self.file_labels[key].config(text=os.path.basename(filename), foreground='#000')
            self.compute()

        def open_copper(self):
            self._open('copper', 'dlg_copper', [('Gerber', '*.gbr *.gtl *.gbl *.cmp *.sol *.top *.bot *.g*')],
                       self.project.load_copper)

        def open_drill(self):
            self._open('drill', 'dlg_drill', [('Excellon', '*.drl *.drd *.xln *.txt *.nc')],
                       self.project.load_drill)

        def open_edge(self):
            self._open('edge', 'dlg_edge', [('Gerber', '*.gbr *.gko *.gm1 *.gml *.g*')],
                       self.project.load_edge)

        # ------------------------------------------------------------- compute
        def read_settings(self):
            cfg = Settings()
            for name, v in self.vars.items():
                text = v.get().strip().replace(',', '.')
                try:
                    setattr(cfg, name, int(float(text)) if TYPES[name] is int else float(text))
                except ValueError:
                    raise ValueError(tr('err_nan', tr('f_' + name), text))
            cfg.profile, cfg.mirror, cfg.zero_origin = self.profile.get(), self.mirror.get(), self.zero_origin.get()
            errors = validate(cfg)
            if errors:
                raise ValueError('\n'.join(errors))
            return cfg

        def compute(self):
            if not (self.project.copper or self.project.edge or self.project.holes):
                return False
            try:
                self.cfg = self.read_settings()
            except ValueError as e:
                messagebox.showerror(tr('err_settings'), str(e))
                return False
            self.config(cursor='watch')
            self.update_idletasks()
            try:
                self.result = self.project.compute(self.cfg)
            finally:
                self.config(cursor='')
            self.log_lines = [lambda: '\n'.join(summary(self.project, self.result))]
            self.refresh_log()
            self.draw()
            return True

        def save(self):
            if not self.compute():
                return
            first = self.project.files['copper'] or self.project.files['edge'] or self.project.files['drill']
            folder = filedialog.askdirectory(title=tr('dlg_folder'), initialdir=os.path.dirname(first))
            if not folder:
                return
            name = os.path.splitext(os.path.basename(first))[0]
            for filename, info in save_all(self.result, self.cfg, folder, name):
                line = tr('s_written', os.path.basename(filename), info)
                self.log_lines.append(lambda line=line: line)
            self.refresh_log()

        # ---------------------------------------------------------------- draw
        def draw(self):
            c, res = self.canvas, self.result
            c.delete('all')
            self.scale, self.tx, self.ty = 1.0, 0.0, 0.0

            def flat(path, div=1.0):
                return [k for x, y in path for k in (x / div, -y / div)]     # screen Y points down

            def node(n):
                # Paint by tree depth: outers in copper colour, holes in background colour
                for child in n.Childs:
                    if len(child.Contour) >= 3:
                        c.create_polygon(flat(child.Contour, SCALE), outline='', tags='copper',
                                         fill=BACKGROUND if child.IsHole else COPPER)
                    node(child)
            if res.copper:
                node(union(res.copper, tree=True))
            # Swath: the tool path drawn at the real tool width
            for paths in res.isolation:
                for p in paths:
                    c.create_line(flat(p + p[:1]), fill='#2f6f8f', width=1, capstyle='round',
                                  joinstyle='round', tags=('swath', 'swath_iso'))
            for p in res.outline:
                c.create_line(flat(p + p[:1]), fill='#5a3f6b', width=1, capstyle='round',
                              joinstyle='round', tags=('swath', 'swath_outline'))
            colours = ['#7fe9ff', '#9dff8a', '#ffe66b', '#ff9fd0']
            for k, paths in enumerate(res.isolation):
                for p in paths:
                    c.create_line(flat(p + p[:1]), fill=colours[k % 4], width=1, tags='path')
            for p in res.outline:
                c.create_line(flat(p + p[:1]), fill='#ff5cf4', width=1, tags='outline')
            for d, x, y in res.holes:
                c.create_oval(x - d / 2, -y - d / 2, x + d / 2, -y + d / 2, fill='#ffffff', outline='#ff3030',
                              tags='holes')
            c.create_line(0, 0, 3, 0, fill='#ff4040', arrow='last', tags='axes')
            c.create_line(0, 0, 0, -3, fill='#40ff40', arrow='last', tags='axes')
            self.apply_visibility()
            self.fit()

        def apply_visibility(self):
            for tag, v in self.visible.items():
                self.canvas.itemconfigure(tag, state='normal' if v.get() else 'hidden')

        def update_swath_width(self):
            if self.result is None:
                return
            self.canvas.itemconfigure('swath_iso', width=max(1.0, self.cfg.tool_dia * self.scale))
            self.canvas.itemconfigure('swath_outline', width=max(1.0, self.cfg.outline_dia * self.scale))

        def zoom(self, cx, cy, f):
            self.canvas.scale('all', cx, cy, f, f)
            self.scale *= f
            self.tx = cx + (self.tx - cx) * f
            self.ty = cy + (self.ty - cy) * f
            self.update_swath_width()

        def pan(self, dx, dy):
            self.canvas.move('all', dx, dy)
            self.tx += dx
            self.ty += dy

        def fit(self):
            c = self.canvas
            self.update_idletasks()
            c.itemconfigure('swath', width=1)
            box = c.bbox('all')
            if not box:
                return
            w, h = max(c.winfo_width(), 50), max(c.winfo_height(), 50)
            f = 0.92 * min(w / max(box[2] - box[0], 1e-6), h / max(box[3] - box[1], 1e-6))
            self.zoom(0, 0, f)
            box = c.bbox('all')
            self.pan((w - box[0] - box[2]) / 2, (h - box[1] - box[3]) / 2)

        def on_wheel(self, e):
            self.zoom(e.x, e.y, 1.25 if e.delta > 0 else 0.8)

        def on_drag(self, e):
            x0, y0 = self._drag
            self.pan(e.x - x0, e.y - y0)
            self._drag = (e.x, e.y)

        def on_motion(self, e):
            self.status.config(text=tr('status_pos', (e.x - self.tx) / self.scale,
                                       -(e.y - self.ty) / self.scale, self.scale))

    return App()


# --------------------------------------------------------------- command line
def prepare(argv):
    """Parses arguments, loads the files and computes: (args, cfg, project, result, name)."""
    p = argparse.ArgumentParser(description='PCB isolation milling: Gerber to G-code')
    p.add_argument('--copper', help='copper layer Gerber file')
    p.add_argument('--drill', help='Excellon drill file')
    p.add_argument('--outline', help='board outline Gerber file')
    p.add_argument('--out', default='.', help='output folder for G-code')
    p.add_argument('--name', help='output file name prefix')
    p.add_argument('--lang', choices=list(i18n.LANGUAGES), help='message language (default: system)')
    for f in dataclasses.fields(Settings):
        if f.type is bool:
            p.add_argument('--' + f.name, type=int, choices=(0, 1), default=int(f.default))
        else:
            p.add_argument('--' + f.name, type=f.type, default=f.default)
    a = p.parse_args(argv)
    if a.lang:
        i18n.set_language(a.lang)
    cfg = Settings(**{f.name: (bool(getattr(a, f.name)) if f.type is bool else getattr(a, f.name))
                      for f in dataclasses.fields(Settings)})
    errors = validate(cfg)
    if errors or not (a.copper or a.drill or a.outline):
        sys.exit('\n'.join(errors) or tr('err_no_input'))
    project = Project()
    if a.copper:
        project.load_copper(a.copper)
    if a.outline:
        project.load_edge(a.outline)
    if a.drill:
        project.load_drill(a.drill)
    result = project.compute(cfg)
    first = a.copper or a.outline or a.drill
    return a, cfg, project, result, a.name or os.path.splitext(os.path.basename(first))[0]


def command_line(argv):
    a, cfg, project, result, name = prepare(argv)
    print('\n'.join(summary(project, result)))
    for filename, info in save_all(result, cfg, a.out, name):
        print(tr('s_written', filename, info))


if __name__ == '__main__':
    i18n.set_language(i18n.default_language())
    try:
        sys.stdout.reconfigure(errors='replace')    # consoles without Turkish characters
    except AttributeError:
        pass
    if len(sys.argv) > 1:
        command_line(sys.argv[1:])
    else:
        window().mainloop()
