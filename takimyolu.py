"""Takim yolu hesabi: izolasyon gecisleri, delikler, dis kontur."""
import math
from dataclasses import dataclass, field

import pyclipper as pc

from gerber import OLCEK, OFSET_PAY, S, mm, ofset, birlesim, gerber_oku
from excellon import excellon_oku


@dataclass
class Ayar:
    takim_cap: float = 0.2          # mm; V-uc icin kesme derinligindeki etkin genislik
    derinlik: float = 0.05          # mm; izolasyon kesme derinligi (pozitif yazilir)
    guvenli_z: float = 2.0          # mm
    ilerleme: float = 200.0         # mm/dk
    dalma: float = 60.0             # mm/dk
    devir: int = 12000              # dev/dk
    gecis: int = 2                  # izolasyon gecis sayisi
    bindirme: float = 25.0          # %; gecisler arasi bindirme
    delik_derinlik: float = 1.8     # mm
    delik_dalma: float = 80.0       # mm/dk
    kontur_cap: float = 2.0         # mm; kontur frezesi capi
    kontur_derinlik: float = 1.8    # mm
    kontur_adim: float = 0.6        # mm; kontur paso derinligi
    kontur_ilerleme: float = 150.0  # mm/dk
    profil: str = 'GRBL'            # GRBL | Mach3 | LinuxCNC
    ayna: bool = False              # alt katman icin X aynasi
    sifirla: bool = True            # sol-alt koseyi X0 Y0'a tasi


@dataclass
class Sonuc:
    bakir: list = field(default_factory=list)       # donusturulmus bakir (tamsayi)
    izolasyon: list = field(default_factory=list)   # [gecis][yol] -> [(x,y) mm] kapali
    kontur: list = field(default_factory=list)      # [(x,y) mm] kapali yollar
    delikler: list = field(default_factory=list)    # [(cap, x, y)] mm
    uyarilar: list = field(default_factory=list)
    kutu: tuple = (0, 0, 0, 0)                      # mm
    ofsetler: list = field(default_factory=list)    # her gecisin ofset mesafesi (mm)


def sirala(yollar, bas=(0.0, 0.0)):
    """Kapali yollari en yakin komsu sirasiyla dizer; her yolu en yakin kosesinden baslatir."""
    kalan = list(yollar)
    sirali = []
    px, py = bas
    while kalan:
        k = min(range(len(kalan)),
                key=lambda t: (kalan[t][0][0] - px) ** 2 + (kalan[t][0][1] - py) ** 2)
        y = kalan.pop(k)
        b = min(range(len(y)), key=lambda t: (y[t][0] - px) ** 2 + (y[t][1] - py) ** 2)
        y = y[b:] + y[:b]
        sirali.append(y)
        px, py = y[0]
    return sirali


def nokta_sirala(noktalar, bas=(0.0, 0.0)):
    kalan = list(noktalar)
    sirali = []
    px, py = bas
    while kalan:
        k = min(range(len(kalan)), key=lambda t: (kalan[t][0] - px) ** 2 + (kalan[t][1] - py) ** 2)
        px, py = kalan.pop(k)
        sirali.append((px, py))
    return sirali


def dis_sayisi(paths):
    return sum(1 for p in paths if pc.Area(p) > 0)


class Proje:
    def __init__(self):
        self.bakir = None        # Katman
        self.kenar = None        # Katman
        self.delikler = []       # [(cap, x, y)]
        self.dosya = {'bakir': '', 'kenar': '', 'delik': ''}
        self.yukleme_uyarilari = []

    def yukle_bakir(self, dosya):
        self.bakir = gerber_oku(dosya)
        self.dosya['bakir'] = dosya
        return self.bakir

    def yukle_kenar(self, dosya):
        self.kenar = gerber_oku(dosya)
        self.dosya['kenar'] = dosya
        return self.kenar

    def yukle_delik(self, dosya):
        self.delikler, u = excellon_oku(dosya)
        self.dosya['delik'] = dosya
        self.delik_uyarilari = u
        return self.delikler

    def _donusum(self, ayar):
        """(isaret, dx, dy) tamsayi: x' = isaret*x + dx, y' = y + dy."""
        isaret = -1 if ayar.ayna else 1
        xs, ys = [], []
        for kat in (self.bakir, self.kenar):
            if kat:
                for p in kat.paths:
                    xs += [isaret * x for x, _ in p]
                    ys += [y for _, y in p]
        for d, x, y in self.delikler:
            xs += [isaret * S(x - d / 2), isaret * S(x + d / 2)]
            ys += [S(y - d / 2), S(y + d / 2)]
        if not xs:
            return isaret, 0, 0, (0, 0, 0, 0)
        dx, dy = (-min(xs), -min(ys)) if ayar.sifirla else (0, 0)
        kutu = ((min(xs) + dx) / OLCEK, (min(ys) + dy) / OLCEK,
                (max(xs) + dx) / OLCEK, (max(ys) + dy) / OLCEK)
        return isaret, dx, dy, kutu

    def hesapla(self, ayar):
        s = Sonuc()
        isaret, dx, dy, s.kutu = self._donusum(ayar)

        def don(paths):
            cikti = [[(isaret * x + dx, y + dy) for x, y in p] for p in paths]
            return [p[::-1] for p in cikti] if isaret < 0 else cikti

        if self.bakir:
            s.uyarilar += ['Bakir: ' + u for u in self.bakir.uyarilar]
            s.bakir = don(self.bakir.paths)
            r = ayar.takim_cap / 2
            adim = ayar.takim_cap * (1 - ayar.bindirme / 100.0)
            # Clipper yuvarlak ofseti koseleri cemberin icinde kalan kirislerle
            # cizer; OFSET_PAY payi, yolun bakira r'den fazla yaklasmamasini saglar.
            for k in range(max(1, int(ayar.gecis))):
                d = r + OFSET_PAY + k * adim
                s.ofsetler.append(d)
                s.izolasyon.append([mm(p) for p in ofset(s.bakir, d)])
            ada = dis_sayisi(s.bakir)
            kalan = dis_sayisi(ofset(ofset(s.bakir, r + OFSET_PAY), -(r + OFSET_PAY)))
            if kalan < ada:
                s.uyarilar.append(
                    'DIKKAT: %d bakir adasindan %d tanesi ayrilabiliyor; bazi araliklar '
                    'takim capindan (%.3f mm) dar, oralarda izolasyon olusmaz (kisa devre kalir).'
                    % (ada, kalan, ayar.takim_cap))
        if self.kenar:
            s.uyarilar += ['Kontur: ' + u for u in self.kenar.uyarilar]
            s.kontur = self._kontur(don(self.kenar.paths), ayar, s.uyarilar)
        if self.delikler:
            s.uyarilar += ['Delik: ' + u for u in getattr(self, 'delik_uyarilari', [])]
            s.delikler = [(d, (isaret * S(x) + dx) / OLCEK, (S(y) + dy) / OLCEK)
                          for d, x, y in self.delikler]
        return s

    def _kontur(self, paths, ayar, uyarilar):
        r = ayar.kontur_cap / 2
        caplar = self.kenar.cizgi_caplari
        w = max(caplar, key=caplar.get) if caplar else 0.0
        agac = birlesim(paths, agac=True)
        yollar = []
        for n in agac.Childs:
            if w > 0 and n.Childs:
                # Cizgiyle cizilmis kapali kontur: halkanin dis kenari = kart kenari + w/2
                yollar += ofset([n.Contour], r - w / 2)
                for h in n.Childs:
                    for ic in h.Childs:             # kart icindeki bosaltmalar
                        yollar += ofset([ic.Contour], -(w / 2 + r))
            elif w > 0:
                uyarilar.append('Kontur: kapali olmayan cizgi atlandi')
            else:
                # Dolu bolge olarak verilmis kart sekli
                yollar += ofset([n.Contour], r)
                for h in n.Childs:
                    yollar += ofset([h.Contour[::-1]], -r)
        if not yollar:
            uyarilar.append('Kontur: kesilecek kapali kontur bulunamadi')
        return [mm(p) for p in yollar]


def yol_boyu(yol):
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(yol, yol[1:] + yol[:1]))
