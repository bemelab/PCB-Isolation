"""PCB izolasyon frezeleme: Gerber -> G-code. Pencereli (Tkinter) ve komut satiri.

Pencere:        python pcb_izolasyon.py
Komut satiri:   python pcb_izolasyon.py --bakir kart.gtl [--delik kart.drl] [--kontur kart.gko] --cikis klasor
"""
import argparse
import dataclasses
import os
import sys

from takimyolu import Ayar, Proje, yol_boyu
from gcode import kaydet, PROFILLER
from gerber import birlesim, OLCEK

ALANLAR = [
    ('Izolasyon', None),
    ('takim_cap', 'Takim capi / V-uc etkin genislik (mm)'),
    ('derinlik', 'Kesme derinligi (mm)'),
    ('gecis', 'Gecis sayisi'),
    ('bindirme', 'Bindirme (%)'),
    ('ilerleme', 'Ilerleme (mm/dk)'),
    ('dalma', 'Dalma hizi (mm/dk)'),
    ('Genel', None),
    ('guvenli_z', 'Guvenli Z (mm)'),
    ('devir', 'Mil devri (dev/dk)'),
    ('Delik', None),
    ('delik_derinlik', 'Delik derinligi (mm)'),
    ('delik_dalma', 'Delme hizi (mm/dk)'),
    ('Dis kontur', None),
    ('kontur_cap', 'Freze capi (mm)'),
    ('kontur_derinlik', 'Kesim derinligi (mm)'),
    ('kontur_adim', 'Paso derinligi (mm)'),
    ('kontur_ilerleme', 'Ilerleme (mm/dk)'),
]
TIPLER = {f.name: f.type for f in dataclasses.fields(Ayar)}


def ayar_dogrula(a):
    hata = []
    if a.takim_cap <= 0 or a.kontur_cap <= 0:
        hata.append('Takim caplari sifirdan buyuk olmali')
    if a.guvenli_z <= 0:
        hata.append('Guvenli Z sifirdan buyuk olmali')
    if not 0 <= a.bindirme < 100:
        hata.append('Bindirme 0 ile 100 arasinda olmali')
    if a.gecis < 1:
        hata.append('Gecis sayisi en az 1 olmali')
    if min(a.ilerleme, a.dalma, a.delik_dalma, a.kontur_ilerleme) <= 0:
        hata.append('Hizlar sifirdan buyuk olmali')
    if a.profil not in PROFILLER:
        hata.append('Bilinmeyen profil: ' + a.profil)
    return hata


def ozet(proje, sonuc):
    s = []
    if proje.bakir:
        c = proje.bakir.sayac
        s.append('Bakir: %d flash, %d cizim (%d yay), %d bolge -> %d cokgen' %
                 (c['flash'], c['cizim'], c['yay'], c['bolge'], len(sonuc.bakir)))
    x0, y0, x1, y1 = sonuc.kutu
    s.append('Boyut: %.2f x %.2f mm (X %.2f..%.2f, Y %.2f..%.2f)' % (x1 - x0, y1 - y0, x0, x1, y0, y1))
    for k, g in enumerate(sonuc.izolasyon):
        s.append('Gecis %d: %d kapali yol, %.0f mm' % (k + 1, len(g), sum(yol_boyu(p) for p in g)))
    if sonuc.delikler:
        s.append('Delik: %d adet, caplar: %s' % (
            len(sonuc.delikler), ', '.join('%.2f' % d for d in sorted({round(d, 3) for d, _, _ in sonuc.delikler}))))
    if sonuc.kontur:
        s.append('Kontur: %d kapali yol' % len(sonuc.kontur))
    return s + sonuc.uyarilar


# ------------------------------------------------------------------ pencere
def pencere():
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox

    ZEMIN, BAKIR = '#10241a', '#c98a2b'

    class Uyg(tk.Tk):
        def __init__(self):
            super().__init__()
            self.title('PCB Izolasyon - Gerber > G-code')
            self.geometry('1280x900')
            self.proje = Proje()
            self.sonuc = None
            self.olcek, self.tx, self.ty = 1.0, 0.0, 0.0
            self.deg = {}
            sol = ttk.Frame(self, padding=6)
            sol.pack(side='left', fill='y')
            self.etiket = {}
            for anahtar, yazi, fn in (('bakir', 'Bakir Gerber ac...', self.ac_bakir),
                                      ('delik', 'Delik (Excellon) ac...', self.ac_delik),
                                      ('kenar', 'Kontur Gerber ac...', self.ac_kenar)):
                ttk.Button(sol, text=yazi, command=fn).pack(fill='x', pady=1)
                self.etiket[anahtar] = ttk.Label(sol, text='(yok)', foreground='#666', width=38)
                self.etiket[anahtar].pack(fill='x')
            izgara = ttk.Frame(sol)
            izgara.pack(fill='x', pady=4)
            varsayilan = Ayar()
            for r, (ad, yazi) in enumerate(ALANLAR):
                if yazi is None:
                    ttk.Label(izgara, text=ad, font=('Segoe UI', 9, 'bold')).grid(row=r, column=0, sticky='w', pady=(5, 0))
                    continue
                ttk.Label(izgara, text=yazi).grid(row=r, column=0, sticky='w')
                v = tk.StringVar(value=str(getattr(varsayilan, ad)))
                ttk.Entry(izgara, textvariable=v, width=9).grid(row=r, column=1, padx=4)
                self.deg[ad] = v
            r = len(ALANLAR)
            ttk.Label(izgara, text='Kontrolcu').grid(row=r, column=0, sticky='w', pady=(5, 0))
            self.profil = tk.StringVar(value='GRBL')
            ttk.Combobox(izgara, textvariable=self.profil, values=list(PROFILLER), width=9,
                         state='readonly').grid(row=r, column=1, pady=(5, 0))
            self.ayna = tk.BooleanVar(value=False)
            self.sifirla = tk.BooleanVar(value=True)
            ttk.Checkbutton(sol, text='Ayna (alt katman, X ekseni)', variable=self.ayna).pack(anchor='w')
            ttk.Checkbutton(sol, text='Sol-alt koseyi X0 Y0 yap', variable=self.sifirla).pack(anchor='w')
            ttk.Button(sol, text='Hesapla', command=self.hesapla).pack(fill='x', pady=(6, 1))
            ttk.Button(sol, text='G-code kaydet...', command=self.kaydet).pack(fill='x', pady=1)
            ttk.Button(sol, text='Sigdir', command=self.sigdir).pack(fill='x', pady=1)
            gor = ttk.Frame(sol)
            gor.pack(fill='x', pady=4)
            self.gorunur = {}
            for k, (etiket, yazi) in enumerate((('bakir', 'Bakir'), ('iz', 'Kesim izi'), ('yol', 'Takim yolu'),
                                                ('delik', 'Delik'), ('kontur', 'Kontur'))):
                v = tk.BooleanVar(value=True)
                ttk.Checkbutton(gor, text=yazi, variable=v, command=self.gorunurluk).grid(
                    row=k // 3, column=k % 3, sticky='w')
                self.gorunur[etiket] = v
            self.gunluk = tk.Text(sol, width=44, height=10, wrap='word', font=('Consolas', 8))
            self.gunluk.pack(fill='both', expand=True)
            sag = ttk.Frame(self)
            sag.pack(side='left', fill='both', expand=True)
            self.tuval = tk.Canvas(sag, bg=ZEMIN, highlightthickness=0)
            self.tuval.pack(fill='both', expand=True)
            self.durum = ttk.Label(sag, text='Fare tekeri: yakinlas, surukle: kaydir', anchor='w')
            self.durum.pack(fill='x')
            t = self.tuval
            t.bind('<MouseWheel>', self.teker)
            t.bind('<ButtonPress-1>', lambda e: setattr(self, '_surukle', (e.x, e.y)))
            t.bind('<B1-Motion>', self.surukle)
            t.bind('<Motion>', self.fare)

        # -------------------------------------------------------------- dosyalar
        def yaz(self, satirlar, temizle=False):
            if temizle:
                self.gunluk.delete('1.0', 'end')
            for s in satirlar:
                self.gunluk.insert('end', s + '\n')
            self.gunluk.see('end')

        def _ac(self, anahtar, baslik, tipler, yukle):
            dosya = filedialog.askopenfilename(title=baslik, filetypes=tipler)
            if dosya:
                self.yukle(anahtar, dosya, yukle)

        def yukle(self, anahtar, dosya, fn=None):
            fn = fn or {'bakir': self.proje.yukle_bakir, 'delik': self.proje.yukle_delik,
                        'kenar': self.proje.yukle_kenar}[anahtar]
            try:
                fn(dosya)
            except Exception as e:      # bozuk dosya vb.
                messagebox.showerror('Dosya okunamadi', '%s\n\n%s' % (dosya, e))
                return
            self.etiket[anahtar].config(text=os.path.basename(dosya), foreground='#000')
            self.hesapla()

        def ac_bakir(self):
            self._ac('bakir', 'Bakir katman Gerber dosyasi',
                     [('Gerber', '*.gbr *.gtl *.gbl *.cmp *.sol *.top *.bot *.g*'), ('Tum dosyalar', '*.*')],
                     self.proje.yukle_bakir)

        def ac_delik(self):
            self._ac('delik', 'Excellon delik dosyasi',
                     [('Excellon', '*.drl *.drd *.xln *.txt *.nc'), ('Tum dosyalar', '*.*')],
                     self.proje.yukle_delik)

        def ac_kenar(self):
            self._ac('kenar', 'Kart kenari (kontur) Gerber dosyasi',
                     [('Gerber', '*.gbr *.gko *.gm1 *.gml *.g*'), ('Tum dosyalar', '*.*')],
                     self.proje.yukle_kenar)

        # --------------------------------------------------------------- hesap
        def ayar_oku(self):
            a = Ayar()
            for ad, v in self.deg.items():
                metin = v.get().strip().replace(',', '.')
                try:
                    setattr(a, ad, int(float(metin)) if TIPLER[ad] in (int, 'int') else float(metin))
                except ValueError:
                    raise ValueError('"%s" sayi degil: %s' % (dict(ALANLAR)[ad], metin))
            a.profil, a.ayna, a.sifirla = self.profil.get(), self.ayna.get(), self.sifirla.get()
            hata = ayar_dogrula(a)
            if hata:
                raise ValueError('\n'.join(hata))
            return a

        def hesapla(self):
            if not (self.proje.bakir or self.proje.kenar or self.proje.delikler):
                return False
            try:
                self.ayar = self.ayar_oku()
            except ValueError as e:
                messagebox.showerror('Gecersiz ayar', str(e))
                return False
            self.config(cursor='watch')
            self.update_idletasks()
            try:
                self.sonuc = self.proje.hesapla(self.ayar)
            finally:
                self.config(cursor='')
            self.yaz(ozet(self.proje, self.sonuc), temizle=True)
            self.ciz()
            return True

        def kaydet(self):
            if not self.hesapla():
                return
            ilk = self.proje.dosya['bakir'] or self.proje.dosya['kenar'] or self.proje.dosya['delik']
            klasor = filedialog.askdirectory(title='G-code klasoru', initialdir=os.path.dirname(ilk))
            if not klasor:
                return
            ad = os.path.splitext(os.path.basename(ilk))[0]
            for dosya, bilgi in kaydet(self.sonuc, self.ayar, klasor, ad):
                self.yaz(['Yazildi: %s (%s)' % (os.path.basename(dosya), bilgi)])

        # --------------------------------------------------------------- cizim
        def ciz(self):
            t, s = self.tuval, self.sonuc
            t.delete('all')
            self.olcek, self.tx, self.ty = 1.0, 0.0, 0.0

            def duz(yol, bol=1.0):
                return [k for x, y in yol for k in (x / bol, -y / bol)]

            def dugum(n):
                for c in n.Childs:
                    if len(c.Contour) >= 3:
                        t.create_polygon(duz(c.Contour, OLCEK), fill=ZEMIN if c.IsHole else BAKIR,
                                         outline='', tags='bakir')
                    dugum(c)
            if s.bakir:
                dugum(birlesim(s.bakir, agac=True))
            for g in s.izolasyon:
                for yol in g:
                    t.create_line(duz(yol + yol[:1]), fill='#2f6f8f', width=1, capstyle='round',
                                  joinstyle='round', tags=('iz', 'iz_iso'))
            for yol in s.kontur:
                t.create_line(duz(yol + yol[:1]), fill='#5a3f6b', width=1, capstyle='round',
                              joinstyle='round', tags=('iz', 'iz_kontur'))
            renkler = ['#7fe9ff', '#9dff8a', '#ffe66b', '#ff9fd0']
            for k, g in enumerate(s.izolasyon):
                for yol in g:
                    t.create_line(duz(yol + yol[:1]), fill=renkler[k % 4], width=1, tags='yol')
            for yol in s.kontur:
                t.create_line(duz(yol + yol[:1]), fill='#ff5cf4', width=1, tags='kontur')
            for d, x, y in s.delikler:
                t.create_oval(x - d / 2, -y - d / 2, x + d / 2, -y + d / 2, fill='#ffffff', outline='#ff3030',
                              tags='delik')
            t.create_line(0, 0, 3, 0, fill='#ff4040', arrow='last', tags='eksen')
            t.create_line(0, 0, 0, -3, fill='#40ff40', arrow='last', tags='eksen')
            self.gorunurluk()
            self.sigdir()

        def gorunurluk(self):
            for etiket, v in self.gorunur.items():
                self.tuval.itemconfigure(etiket, state='normal' if v.get() else 'hidden')

        def iz_kalinlik(self):
            if self.sonuc is None:
                return
            self.tuval.itemconfigure('iz_iso', width=max(1.0, self.ayar.takim_cap * self.olcek))
            self.tuval.itemconfigure('iz_kontur', width=max(1.0, self.ayar.kontur_cap * self.olcek))

        def buyut(self, cx, cy, f):
            self.tuval.scale('all', cx, cy, f, f)
            self.olcek *= f
            self.tx = cx + (self.tx - cx) * f
            self.ty = cy + (self.ty - cy) * f
            self.iz_kalinlik()

        def kaydir(self, dx, dy):
            self.tuval.move('all', dx, dy)
            self.tx += dx
            self.ty += dy

        def sigdir(self):
            t = self.tuval
            self.update_idletasks()
            self.tuval.itemconfigure('iz', width=1)
            kutu = t.bbox('all')
            if not kutu:
                return
            w, h = max(t.winfo_width(), 50), max(t.winfo_height(), 50)
            f = 0.92 * min(w / max(kutu[2] - kutu[0], 1e-6), h / max(kutu[3] - kutu[1], 1e-6))
            self.buyut(0, 0, f)
            kutu = t.bbox('all')
            self.kaydir((w - kutu[0] - kutu[2]) / 2, (h - kutu[1] - kutu[3]) / 2)

        def teker(self, e):
            self.buyut(e.x, e.y, 1.25 if e.delta > 0 else 0.8)

        def surukle(self, e):
            x0, y0 = self._surukle
            self.kaydir(e.x - x0, e.y - y0)
            self._surukle = (e.x, e.y)

        def fare(self, e):
            self.durum.config(text='X %.3f  Y %.3f mm     olcek %.1f px/mm' % (
                (e.x - self.tx) / self.olcek, -(e.y - self.ty) / self.olcek, self.olcek))

    return Uyg()


# ------------------------------------------------------------ komut satiri
def hazirla(argv):
    """Argumanlari okur, dosyalari yukler, hesaplar: (a, ayar, proje, sonuc, ad)."""
    p = argparse.ArgumentParser(description='PCB izolasyon frezeleme: Gerber -> G-code')
    p.add_argument('--bakir', help='Bakir katman Gerber dosyasi')
    p.add_argument('--delik', help='Excellon delik dosyasi')
    p.add_argument('--kontur', help='Kart kenari Gerber dosyasi')
    p.add_argument('--cikis', default='.', help='G-code klasoru')
    p.add_argument('--ad', help='Cikis dosya adi oneki')
    for f in dataclasses.fields(Ayar):
        if f.type in (bool, 'bool'):
            p.add_argument('--' + f.name, type=int, choices=(0, 1), default=int(f.default))
        else:
            tip = {int: int, 'int': int, float: float, 'float': float}.get(f.type, str)
            p.add_argument('--' + f.name, type=tip, default=f.default)
    a = p.parse_args(argv)
    ayar = Ayar(**{f.name: (bool(getattr(a, f.name)) if f.type in (bool, 'bool') else getattr(a, f.name))
                   for f in dataclasses.fields(Ayar)})
    hata = ayar_dogrula(ayar)
    if hata or not (a.bakir or a.delik or a.kontur):
        sys.exit('\n'.join(hata) or 'En az bir giris dosyasi verin (--bakir / --delik / --kontur)')
    proje = Proje()
    if a.bakir:
        proje.yukle_bakir(a.bakir)
    if a.kontur:
        proje.yukle_kenar(a.kontur)
    if a.delik:
        proje.yukle_delik(a.delik)
    sonuc = proje.hesapla(ayar)
    ilk = a.bakir or a.kontur or a.delik
    return a, ayar, proje, sonuc, a.ad or os.path.splitext(os.path.basename(ilk))[0]


def komut_satiri(argv):
    a, ayar, proje, sonuc, ad = hazirla(argv)
    print('\n'.join(ozet(proje, sonuc)))
    for dosya, bilgi in kaydet(sonuc, ayar, a.cikis, ad):
        print('Yazildi: %s (%s)' % (dosya, bilgi))


if __name__ == '__main__':
    if len(sys.argv) > 1:
        komut_satiri(sys.argv[1:])
    else:
        pencere().mainloop()
