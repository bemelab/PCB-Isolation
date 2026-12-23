"""G-code yazici: GRBL / Mach3 / LinuxCNC profilleri. Birim mm, mutlak koordinat."""
import math
import os

from takimyolu import sirala, nokta_sirala, yol_boyu

PROFILLER = {
    # takim: True ise "Tn M6" yazilir; False ise M0 ile durup elle degisim beklenir.
    'GRBL':     {'bas': ['G21 G90 G17 G94'], 'son': 'M30', 'takim': False},
    'Mach3':    {'bas': ['G21 G90 G17 G94', 'G40 G49 G80'], 'son': 'M30', 'takim': True},
    'LinuxCNC': {'bas': ['G21 G90 G17 G94', 'G40 G49 G80', 'G64 P0.01'], 'son': 'M2', 'takim': True},
}


def f3(v):
    s = '%.3f' % v
    return '0.000' if s == '-0.000' else s


class Yazici:
    def __init__(self, ayar, baslik):
        self.a = ayar
        self.p = PROFILLER.get(ayar.profil, PROFILLER['GRBL'])
        self.s = ['(%s)' % baslik, '(Profil: %s, birim mm)' % ayar.profil]
        self.kesme = 0.0
        self.bos = 0.0
        self.konum = (0.0, 0.0)

    def yorum(self, m):
        self.s.append('(%s)' % m)

    def basla(self):
        a = self.a
        self.s += self.p['bas']
        self.s.append('G0 Z%s' % f3(a.guvenli_z))
        self.s.append('M3 S%d' % a.devir)
        self.s.append('G4 P3')

    def hizli(self, x, y):
        self.s.append('G0 X%s Y%s' % (f3(x), f3(y)))
        self.bos += math.hypot(x - self.konum[0], y - self.konum[1])
        self.konum = (x, y)

    def kapali_yol(self, yol, z_listesi, ilerleme, dalma):
        """Kapali yolu her z seviyesinde bir tur keser; turlar arasinda kalkmaz."""
        self.hizli(*yol[0])
        for z in z_listesi:
            self.s.append('G1 Z%s F%s' % (f3(z), f3(dalma)))
            ilk = True
            for x, y in yol[1:] + yol[:1]:
                self.s.append('G1 X%s Y%s%s' % (f3(x), f3(y), ' F' + f3(ilerleme) if ilk else ''))
                ilk = False
            self.kesme += yol_boyu(yol)
        self.s.append('G0 Z%s' % f3(self.a.guvenli_z))

    def delik(self, x, y, z, dalma):
        self.hizli(x, y)
        self.s.append('G1 Z%s F%s' % (f3(z), f3(dalma)))
        self.s.append('G0 Z%s' % f3(self.a.guvenli_z))

    def takim_degistir(self, no, aciklama):
        self.s.append('M5')
        self.yorum('TAKIM DEGISIMI: ' + aciklama)
        self.s.append('T%d M6' % no if self.p['takim'] else 'M0')
        self.s.append('M3 S%d' % self.a.devir)
        self.s.append('G4 P3')

    def bitir(self):
        self.s.append('G0 Z%s' % f3(self.a.guvenli_z))
        self.s.append('M5')
        self.s.append('G0 X0.000 Y0.000')
        self.s.append(self.p['son'])
        return '\n'.join(self.s) + '\n'


def izolasyon_gcode(sonuc, ayar):
    y = Yazici(ayar, 'PCB izolasyon frezeleme')
    y.yorum('Takim capi %.3f mm, derinlik %.3f mm, %d gecis, bindirme %%%g'
            % (ayar.takim_cap, ayar.derinlik, len(sonuc.izolasyon), ayar.bindirme))
    y.basla()
    for k, gecis in enumerate(sonuc.izolasyon):
        y.yorum('Gecis %d: bakirdan %.3f mm' % (k + 1, sonuc.ofsetler[k]))
        for yol in sirala(gecis, y.konum):
            y.kapali_yol(yol, [-abs(ayar.derinlik)], ayar.ilerleme, ayar.dalma)
    return y.bitir(), y


def delik_gcode(sonuc, ayar):
    y = Yazici(ayar, 'PCB delik delme')
    gruplar = {}
    for d, px, py in sonuc.delikler:
        gruplar.setdefault(round(d, 3), []).append((px, py))
    y.yorum('Derinlik %.3f mm; %d delik, %d farkli cap' %
            (ayar.delik_derinlik, len(sonuc.delikler), len(gruplar)))
    y.yorum('Ilk takim: %.3f mm matkap' % min(gruplar))
    y.basla()
    for no, d in enumerate(sorted(gruplar), 1):
        if no > 1:
            y.s.append('G0 Z%s' % f3(ayar.guvenli_z))
            y.takim_degistir(no, '%.3f mm matkap' % d)
        y.yorum('T%d: %.3f mm, %d delik' % (no, d, len(gruplar[d])))
        for px, py in nokta_sirala(gruplar[d], y.konum):
            y.delik(px, py, -abs(ayar.delik_derinlik), ayar.delik_dalma)
    return y.bitir(), y


def kontur_gcode(sonuc, ayar):
    y = Yazici(ayar, 'PCB dis kontur kesimi')
    y.yorum('Freze capi %.3f mm, derinlik %.3f mm, paso %.3f mm; TUTUCU KOPRU YOK'
            % (ayar.kontur_cap, ayar.kontur_derinlik, ayar.kontur_adim))
    y.basla()
    derin = abs(ayar.kontur_derinlik)
    n = max(1, int(math.ceil(derin / max(abs(ayar.kontur_adim), 1e-6) - 1e-9)))
    zler = [-derin * (k + 1) / n for k in range(n)]
    # Once ic bosaltmalar (kucuk alanli), en son kartin dis konturu
    yollar = sorted(sonuc.kontur, key=lambda p: abs(_alan(p)))
    for yol in yollar:
        b = min(range(len(yol)), key=lambda t: (yol[t][0] - y.konum[0]) ** 2 + (yol[t][1] - y.konum[1]) ** 2)
        y.kapali_yol(yol[b:] + yol[:b], zler, ayar.kontur_ilerleme, ayar.dalma)
    return y.bitir(), y


def _alan(p):
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1])) / 2


def kaydet(sonuc, ayar, klasor, ad):
    """Uretilebilen butun G-code dosyalarini yazar; [(dosya, ozet)] doner."""
    os.makedirs(klasor, exist_ok=True)
    cikti = []
    isler = []
    if any(sonuc.izolasyon):
        isler.append(('izolasyon', izolasyon_gcode, ayar.ilerleme))
    if sonuc.delikler:
        isler.append(('delik', delik_gcode, ayar.delik_dalma))
    if sonuc.kontur:
        isler.append(('kontur', kontur_gcode, ayar.kontur_ilerleme))
    for ek, fn, hiz in isler:
        metin, y = fn(sonuc, ayar)
        dosya = os.path.join(klasor, '%s_%s.nc' % (ad, ek))
        with open(dosya, 'w', encoding='ascii', newline='\n') as f:
            f.write(metin)
        if ek == 'delik':
            ozet = '%d delik' % len(sonuc.delikler)
        else:
            ozet = 'kesme %.0f mm (~%.1f dk), bos hareket %.0f mm' % (y.kesme, y.kesme / max(hiz, 1e-6), y.bos)
        cikti.append((dosya, ozet))
    return cikti
