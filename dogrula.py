"""Uretilen G-code'u bagimsiz olarak dogrular.

Kullanim (pcb_izolasyon.py ile ayni argumanlar; once o calistirilmis olmali):
    python dogrula.py --bakir kart.gtl --delik kart.drl --kontur kart.gko --cikis cikti --ad kart [ayarlar]

G-code dosyasi bastan ayristirilir (programin ic verisi kullanilmaz) ve su sorulara bakilir:
  - G21 (mm) ve G90 (mutlak) hareketten once var mi, mil kesmeden once aciliyor mu?
  - Hizli (G0) XY hareketlerinin hepsi guvenli Z'de mi, G0 ile asagi inis var mi?
  - Her kesim kapali kontur mu (baslangic = bitis)?
  - Kesim merkez hattinin bakira en kisa uzakligi takim yaricapindan kucuk mu?
"""
import math
import os
import re
import sys

import pyclipper as pc

from gerber import OLCEK, S, boole, kalinlastir
from pcb_izolasyon import hazirla

EPS = 1e-6


def gcode_oku(dosya):
    """Dosyayi yorumlar: kesimler [[(x,y,z)...]], bulgular [str], bilgi dict."""
    x = y = 0.0
    z = None
    mod = None
    f = None
    birim = mutlak = mil = False
    hata, kesimler, kesim = [], [], None
    zmin, guvenli = 0.0, None
    son = ''
    with open(dosya, 'rb') as fh:
        ham = fh.read()
    if any(b > 126 for b in ham):
        hata.append('ASCII olmayan karakter var')
    for no, satir in enumerate(ham.decode('ascii', 'replace').split('\n'), 1):
        satir = re.sub(r'\(.*?\)', '', satir).split(';')[0].strip().upper()
        if not satir:
            continue
        son = satir
        nx, ny, nz = x, y, z
        hareket = False
        for harf, deger in re.findall(r'([A-Z])\s*([+-]?\d*\.?\d+)', satir):
            v = float(deger)
            if harf == 'G':
                if v in (0, 1):
                    mod = int(v)
                elif v == 21:
                    birim = True
                elif v == 20:
                    hata.append('%d: G20 (inc) kullanilmis' % no)
                elif v == 90:
                    mutlak = True
                elif v == 91:
                    hata.append('%d: G91 (artimli) kullanilmis' % no)
                elif v in (2, 3):
                    hata.append('%d: beklenmeyen yay komutu' % no)
            elif harf == 'M':
                if v == 3:
                    mil = True
                elif v == 5:
                    mil = False
            elif harf == 'F':
                f = v
            elif harf == 'X':
                nx, hareket = v, True
            elif harf == 'Y':
                ny, hareket = v, True
            elif harf == 'Z':
                nz, hareket = v, True
        if not hareket:
            continue
        if not (birim and mutlak):
            hata.append('%d: G21/G90 verilmeden hareket' % no)
        if z is None:
            if nz is None or (nx, ny) != (x, y):
                hata.append('%d: ilk hareket guvenli Z yukselisi degil' % no)
            guvenli = nz
            z = nz if nz is not None else 0.0
            continue
        xy = abs(nx - x) > EPS or abs(ny - y) > EPS
        if mod == 0:
            if xy and z < guvenli - EPS:
                hata.append('%d: guvenli Z altinda (Z=%.3f) hizli XY hareketi' % (no, z))
            if nz < z - EPS:
                hata.append('%d: G0 ile asagi inis' % no)
            if nz < guvenli - EPS:
                hata.append('%d: G0 hedefi guvenli Z altinda' % no)
            if kesim:
                kesimler.append(kesim)
                kesim = None
        elif mod == 1:
            if f is None or f <= 0:
                hata.append('%d: ilerleme (F) verilmeden G1' % no)
            if nz < -EPS and not mil:
                hata.append('%d: mil kapaliyken kesme' % no)
            if xy and z > -EPS:
                hata.append('%d: malzeme ustunde G1 XY hareketi' % no)
            if xy and abs(nz - z) > EPS:
                hata.append('%d: egik (XY+Z birlikte) hareket' % no)
            if nz < -EPS:
                if kesim is None:
                    kesim = [(x, y, nz)]
                if xy:
                    kesim.append((nx, ny, nz))
        else:
            hata.append('%d: G0/G1 secilmeden hareket' % no)
        x, y, z = nx, ny, nz
        zmin = min(zmin, z)
    if kesim:
        hata.append('Dosya, takim malzemedeyken bitiyor')
    if mil:
        hata.append('Mil kapatilmadan (M5) bitiyor')
    if son not in ('M30', 'M2'):
        hata.append('Program sonu (M30/M2) yok')
    if z is not None and guvenli is not None and z < guvenli - EPS:
        hata.append('Program guvenli Z altinda bitiyor')
    return kesimler, hata, {'zmin': zmin, 'guvenli': guvenli}


def kapali_mi(kesimler):
    acik = 0
    for k in kesimler:
        if len(k) < 3 or math.hypot(k[0][0] - k[-1][0], k[0][1] - k[-1][1]) > 1e-6:
            acik += 1
    return acik


def alan(paths):
    return sum(pc.Area(p) for p in paths) / OLCEK ** 2


def kesisim_alani(kesimler, bakir, r):
    """Kesim hatlari r yaricapli takimla supurulunce bakirla ortusen alan (mm2)."""
    iz = []
    for k in kesimler:
        iz += kalinlastir([(S(px), S(py)) for px, py, _ in k], r)
    iz = boole(pc.CT_UNION, iz, [])
    return alan(boole(pc.CT_INTERSECTION, iz, bakir))


def en_kisa_uzaklik(kesimler, bakir, r, adim=0.02):
    """Clipper kullanmadan: kesim hattindan orneklenen noktalarin bakir kenarlarina en kisa uzakligi."""
    hucre = max(1.0, 4 * r)
    izgara = {}
    for p in bakir:
        pts = [(px / OLCEK, py / OLCEK) for px, py in p]
        for a, b in zip(pts, pts[1:] + pts[:1]):
            for i in range(int(math.floor(min(a[0], b[0]) / hucre)), int(math.floor(max(a[0], b[0]) / hucre)) + 1):
                for j in range(int(math.floor(min(a[1], b[1]) / hucre)), int(math.floor(max(a[1], b[1]) / hucre)) + 1):
                    izgara.setdefault((i, j), []).append((a, b))
    en, yer, sayi = float('inf'), None, 0
    for k in kesimler:
        for (x0, y0, _), (x1, y1, _) in zip(k, k[1:]):
            n = max(1, int(math.hypot(x1 - x0, y1 - y0) / adim))
            for t in range(n + 1):
                px, py = x0 + (x1 - x0) * t / n, y0 + (y1 - y0) * t / n
                sayi += 1
                ci, cj = int(math.floor(px / hucre)), int(math.floor(py / hucre))
                for i in (ci - 1, ci, ci + 1):
                    for j in (cj - 1, cj, cj + 1):
                        for (ax, ay), (bx, by) in izgara.get((i, j), ()):
                            dx, dy = bx - ax, by - ay
                            L2 = dx * dx + dy * dy
                            u = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
                            d = math.hypot(px - ax - u * dx, py - ay - u * dy)
                            if d < en:
                                en, yer = d, (px, py)
    return en, yer, sayi


def main(argv):
    a, ayar, proje, sonuc, ad = hazirla(argv)
    tamam = True

    def rapor(baslik, kosul, ayrinti=''):
        nonlocal tamam
        tamam = tamam and kosul
        print('  [%s] %s %s' % ('GECTI' if kosul else 'KALDI', baslik, ayrinti))

    def ortak(dosya, derinlik, kapali=True):
        kesimler, hata, bilgi = gcode_oku(dosya)
        rapor('Soz dizimi, G21/G90, guvenli Z kurallari', not hata, '' if not hata else '\n      ' + '\n      '.join(hata[:8]))
        rapor('Guvenli Z = %.3f mm' % ayar.guvenli_z, abs((bilgi['guvenli'] or 0) - ayar.guvenli_z) < 1e-6)
        rapor('En derin Z = -%.3f mm' % derinlik, abs(bilgi['zmin'] + derinlik) < 1e-6, '(dosyada %.3f)' % bilgi['zmin'])
        if kapali:
            acik = kapali_mi(kesimler)
            rapor('%d kesimin hepsi kapali kontur' % len(kesimler), acik == 0 and len(kesimler) > 0,
                  '' if not acik else '(%d acik)' % acik)
        return kesimler

    r = ayar.takim_cap / 2
    dosya = os.path.join(a.cikis, ad + '_izolasyon.nc')
    if a.bakir and os.path.exists(dosya):
        print(dosya)
        kesimler = ortak(dosya, abs(ayar.derinlik))
        beklenen = sum(len(g) for g in sonuc.izolasyon)
        rapor('Kesim sayisi hesaplanan yol sayisina esit', len(kesimler) == beklenen, '(%d / %d)' % (len(kesimler), beklenen))
        ic = kesisim_alani(kesimler, sonuc.bakir, r - 0.001)
        rapor('Takim (r=%.3f, -1 um pay) bakira girmiyor' % r, ic < 1e-9, '(ortusen alan %.3g mm2)' % ic)
        dis = kesisim_alani(kesimler, sonuc.bakir, r + 0.010)
        rapor('Yol bakira bitisik (r+10 um ile ortusme var)', dis > 0, '(%.4f mm2)' % dis)
        en, yer, sayi = en_kisa_uzaklik(kesimler, sonuc.bakir, r)
        rapor('Orneklemeyle en kisa merkez-bakir uzakligi >= r', en >= r - 0.001,
              '(en kisa %.4f mm, r = %.4f mm, %d nokta, yer X%.3f Y%.3f)' % ((en, r, sayi) + yer))
    dosya = os.path.join(a.cikis, ad + '_delik.nc')
    if a.delik and os.path.exists(dosya):
        print(dosya)
        kesimler = ortak(dosya, abs(ayar.delik_derinlik), kapali=False)
        gcode_nokta = sorted((round(k[0][0], 3), round(k[0][1], 3)) for k in kesimler)
        beklenen = sorted((round(px, 3), round(py, 3)) for _, px, py in sonuc.delikler)
        rapor('Delik konumlari Excellon ile ayni', gcode_nokta == beklenen, '(%d / %d)' % (len(gcode_nokta), len(beklenen)))
    dosya = os.path.join(a.cikis, ad + '_kontur.nc')
    if a.kontur and os.path.exists(dosya):
        print(dosya)
        kesimler = ortak(dosya, abs(ayar.kontur_derinlik))
        rk = ayar.kontur_cap / 2
        caplar = proje.kenar.cizgi_caplari
        w = max(caplar, key=caplar.get) if caplar else 0.0
        kenar = sonuc and [[(x, y) for x, y in p] for p in proje.kenar.paths]
        xs = [x / OLCEK for p in kenar for x, _ in p]
        ys = [y / OLCEK for p in kenar for _, y in p]
        en_b, boy_b = max(xs) - min(xs) - w, max(ys) - min(ys) - w
        dis = max(kesimler, key=lambda k: max(p[0] for p in k) - min(p[0] for p in k))
        en_y = max(p[0] for p in dis) - min(p[0] for p in dis)
        boy_y = max(p[1] for p in dis) - min(p[1] for p in dis)
        rapor('Dis kontur yolu = kart boyutu + freze capi',
              abs(en_y - en_b - 2 * rk) < 0.01 and abs(boy_y - boy_b - 2 * rk) < 0.01,
              '(kart %.3f x %.3f, yol %.3f x %.3f, freze %.3f)' % (en_b, boy_b, en_y, boy_y, 2 * rk))
    print('SONUC: ' + ('HEPSI GECTI' if tamam else 'HATA VAR'))
    return 0 if tamam else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
