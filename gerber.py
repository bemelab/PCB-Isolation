"""RS-274X Gerber okuyucu: katmani Clipper tamsayi cokgenlerine cevirir.

Butun uzunluklar mm'ye cevrilir, Clipper'a OLCEK ile tamsayi olarak verilir.
"""
import math
import re
from dataclasses import dataclass, field

import pyclipper as pc

OLCEK = 1_000_000          # 1 Clipper birimi = 1 nm
YAY_TOL = 0.002            # mm; yay/daire -> dogru parcasi kiris hatasi
OFSET_TOL = 0.0005         # mm; takim yolu ofsetinde yuvarlak kose kiris hatasi
# Clipper kose basina adim sayisini yuvarladigi icin gercek kiris hatasi
# OFSET_TOL'un ~2.25 katina cikabilir; G-code 3 ondalik yuvarlamasi da ~0.7 um ekler.
OFSET_PAY = 0.003          # mm; izolasyon ofsetine eklenen guvenlik payi


def S(v):
    return int(round(v * OLCEK))


def tam(pts):
    return [(S(x), S(y)) for x, y in pts]


def mm(path):
    return [(x / OLCEK, y / OLCEK) for x, y in path]


def yay_adim(r, acilim, tol=YAY_TOL):
    if r <= tol:
        return max(2, int(abs(acilim) / (math.pi / 4)) + 1)
    a = 2 * math.acos(max(-1.0, 1 - tol / r))
    return max(2, int(math.ceil(abs(acilim) / a)))


def daire(cx, cy, r):
    n = max(12, yay_adim(r, 2 * math.pi))
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n))
            for i in range(n)]


def dikdortgen(cx, cy, w, h):
    return [(cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2),
            (cx + w / 2, cy + h / 2), (cx - w / 2, cy + h / 2)]


def dondur(pts, derece):
    if not derece:
        return pts
    a = math.radians(derece)
    c, s = math.cos(a), math.sin(a)
    return [(x * c - y * s, x * s + y * c) for x, y in pts]


def disbukey_zarf(pts):
    pts = sorted(set(map(tuple, pts)))
    if len(pts) <= 2:
        return pts

    def cap(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    alt, ust = [], []
    for p in pts:
        while len(alt) >= 2 and cap(alt[-2], alt[-1], p) <= 0:
            alt.pop()
        alt.append(p)
    for p in reversed(pts):
        while len(ust) >= 2 and cap(ust[-2], ust[-1], p) <= 0:
            ust.pop()
        ust.append(p)
    return alt[:-1] + ust[:-1]


def _ekle(c, paths, tur):
    n = 0
    for p in paths:
        if len(p) >= 3:
            try:
                c.AddPath(p, tur, True)
                n += 1
            except pc.ClipperException:
                pass
    return n


def boole(islem, ozne, kesen, agac=False):
    """Clipper boole islemi (NonZero dolgu). agac=True ise PolyTree doner."""
    c = pc.Pyclipper()
    n = _ekle(c, ozne, pc.PT_SUBJECT) + _ekle(c, kesen, pc.PT_CLIP)
    if n == 0:
        return pc.PyPolyNode() if agac else []
    if agac:
        return c.Execute2(islem, pc.PFT_NONZERO, pc.PFT_NONZERO)
    return c.Execute(islem, pc.PFT_NONZERO, pc.PFT_NONZERO)


def birlesim(paths, agac=False):
    return boole(pc.CT_UNION, paths, [], agac)


def ofset(paths, d_mm):
    """Kapali cokgenleri d_mm kadar (yuvarlak koseli) ofsetler."""
    o = pc.PyclipperOffset(2.0, S(OFSET_TOL))
    n = 0
    for p in paths:
        if len(p) >= 3:
            o.AddPath(p, pc.JT_ROUND, pc.ET_CLOSEDPOLYGON)
            n += 1
    return o.Execute(S(d_mm)) if n else []


def kalinlastir(yol, r_mm):
    """Acik yolu r_mm yaricapli daireyle supurur (yuvarlak uclu)."""
    ip = []
    for p in yol:
        if not ip or ip[-1] != p:
            ip.append(p)
    if len(ip) == 1:
        return [tam(daire(ip[0][0] / OLCEK, ip[0][1] / OLCEK, r_mm))]
    o = pc.PyclipperOffset(2.0, S(YAY_TOL))
    o.AddPath(ip, pc.JT_ROUND, pc.ET_OPENROUND)
    return o.Execute(S(r_mm))


def pozitif(path):
    return path if pc.Area(path) >= 0 else path[::-1]


def tasi(paths, dx, dy):
    return [[(x + dx, y + dy) for x, y in p] for p in paths]


class Aciklik:
    def __init__(self, paths, daire_cap=None):
        self.paths = paths
        self.daire_cap = daire_cap           # deliksiz duz daire ise capi (mm)
        self.zarf = disbukey_zarf([p for path in paths for p in path])


@dataclass
class Katman:
    paths: list = field(default_factory=list)      # birlesik bakir (Clipper tamsayi)
    uyarilar: list = field(default_factory=list)
    cizgi_caplari: dict = field(default_factory=dict)   # cap(mm) -> toplam cizim boyu
    sayac: dict = field(default_factory=dict)


def ifade(s, deg):
    """Makro aritmetik ifadesi: + - x / ( ) ve $n degiskenleri."""
    tok = re.findall(r'\$\d+|\d+\.?\d*|\.\d+|[-+xX/()]', s)
    pos = 0

    def atom():
        nonlocal pos
        if pos >= len(tok):
            return 0.0
        t = tok[pos]
        pos += 1
        if t == '(':
            v = topla()
            pos += 1
            return v
        if t == '-':
            return -atom()
        if t == '+':
            return atom()
        if t[0] == '$':
            return deg.get(int(t[1:]), 0.0)
        return float(t)

    def carp():
        nonlocal pos
        v = atom()
        while pos < len(tok) and tok[pos] in 'xX/':
            op = tok[pos]
            pos += 1
            r = atom()
            v = v / r if op == '/' else v * r
        return v

    def topla():
        nonlocal pos
        v = carp()
        while pos < len(tok) and tok[pos] in '+-':
            op = tok[pos]
            pos += 1
            r = carp()
            v = v + r if op == '+' else v - r
        return v
    return topla()


class GerberOkuyucu:
    def __init__(self):
        self.birim = 1.0
        self.fmt = (4, 6)
        self.sifir = 'L'
        self.artimli = False
        self.makrolar = {}
        self.acikliklar = {}
        self.ap = None
        self.x = self.y = 0.0
        self.mod = 1
        self.cok_ceyrek = True
        self.bolge = False
        self.koyu = True
        self.son_op = None
        self.sonuc = []
        self.bekleyen = []
        self.cizgi = []
        self.cizgi_ap = None
        self.kontur = []
        self.bitti = False
        self.uyari = []
        self.caplar = {}
        self.sayac = {'flash': 0, 'cizim': 0, 'yay': 0, 'bolge': 0}

    def uyar(self, m):
        if m not in self.uyari:
            self.uyari.append(m)

    # ---------------------------------------------------------------- ana dongu
    def oku(self, metin):
        metin = metin.replace('\r', '').replace('\n', '')
        for k, parca in enumerate(metin.split('%')):
            komutlar = [c for c in parca.split('*') if c.strip()]
            if not komutlar:
                continue
            if k % 2 == 1:
                self._genisletilmis(komutlar)
            else:
                for c in komutlar:
                    if self.bitti:
                        break
                    self._islev(c.strip())
        self._bosalt()
        return Katman(self.sonuc, self.uyari, self.caplar, self.sayac)

    # ------------------------------------------------------- genisletilmis (%..%)
    def _genisletilmis(self, komutlar):
        ilk = komutlar[0].strip()
        if ilk.startswith('AM'):
            self.makrolar[ilk[2:].strip()] = komutlar[1:]
            return
        for c in komutlar:
            c = c.strip()
            kod = c[:2]
            if kod == 'FS':
                m = re.match(r'FS([LT]?)([AI]?)X(\d)(\d)Y(\d)(\d)', c)
                if m:
                    self.sifir = m.group(1) or 'L'
                    self.artimli = m.group(2) == 'I'
                    self.fmt = (int(m.group(3)), int(m.group(4)))
            elif kod == 'MO':
                self.birim = 25.4 if c[2:4] == 'IN' else 1.0
            elif kod == 'AD':
                self._aciklik_tanimi(c)
            elif kod == 'LP':
                self._bosalt()
                self.koyu = c[2:3] != 'C'
            elif kod == 'IP':
                if 'NEG' in c:
                    self.uyar('IPNEG (negatif goruntu) desteklenmiyor; pozitif okundu')
            elif kod == 'SR':
                m = re.match(r'SRX(\d+)Y(\d+)', c)
                if m and (int(m.group(1)) > 1 or int(m.group(2)) > 1):
                    self.uyar('SR (adim-tekrar) desteklenmiyor; yalniz ilk kopya okundu')
            elif kod == 'AB':
                self.uyar('AB (blok aciklik) desteklenmiyor')
            elif kod in ('LM', 'LR', 'LS'):
                if c not in ('LMN', 'LR0', 'LR0.0', 'LS1', 'LS1.0'):
                    self.uyar(kod + ' (ayna/donme/olcek) desteklenmiyor')
            elif kod in ('MI', 'SF', 'OF', 'AS', 'IR'):
                if not re.fullmatch(r'MIA0B0|SFA1(\.0+)?B1(\.0+)?|OFA0(\.0+)?B0(\.0+)?|ASAXBY|IR0', c):
                    self.uyar(kod + ' (eski donusum komutu) desteklenmiyor')
            # LN, TF, TA, TO, TD, IN: yok sayilir

    def _aciklik_tanimi(self, c):
        m = re.match(r'ADD(\d+)([A-Za-z_.$][\w.$\-]*)(?:,(.*))?$', c)
        if not m:
            self.uyar('Okunamayan aciklik tanimi: ' + c[:30])
            return
        no, ad = int(m.group(1)), m.group(2)
        try:
            par = [float(v) for v in m.group(3).split('X')] if m.group(3) else []
        except ValueError:
            self.uyar('Okunamayan aciklik parametresi: ' + c[:30])
            return
        u = self.birim
        delik = 0.0
        daire_cap = None
        if ad == 'C' and par:
            sekil = [tam(daire(0, 0, par[0] * u / 2))] if par[0] > 0 else []
            delik = par[1] * u if len(par) > 1 else 0
            if not delik:
                daire_cap = par[0] * u
        elif ad == 'R' and len(par) >= 2:
            sekil = [tam(dikdortgen(0, 0, par[0] * u, par[1] * u))]
            delik = par[2] * u if len(par) > 2 else 0
        elif ad == 'O' and len(par) >= 2:
            w, h = par[0] * u, par[1] * u
            r = min(w, h) / 2
            if w >= h:
                a, b = (-(w - h) / 2, 0), ((w - h) / 2, 0)
            else:
                a, b = (0, -(h - w) / 2), (0, (h - w) / 2)
            sekil = kalinlastir(tam([a, b]), r)
            delik = par[2] * u if len(par) > 2 else 0
        elif ad == 'P' and len(par) >= 2:
            r, n = par[0] * u / 2, max(3, int(par[1]))
            pts = [(r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n))
                   for i in range(n)]
            sekil = [tam(dondur(pts, par[2] if len(par) > 2 else 0))]
            delik = par[3] * u if len(par) > 3 else 0
        elif ad in self.makrolar:
            sekil = self._makro(self.makrolar[ad], par)
        else:
            self.uyar('Bilinmeyen aciklik sablonu: ' + ad)
            return
        if delik > 0:
            sekil = boole(pc.CT_DIFFERENCE, sekil, [tam(daire(0, 0, delik / 2))])
        self.acikliklar[no] = Aciklik(sekil, daire_cap)

    def _makro(self, ilkeller, par):
        deg = {i + 1: v for i, v in enumerate(par)}
        u = self.birim
        geo = []

        def uygula(sekiller, acik):
            nonlocal geo
            sekiller = [pozitif(tam(s)) for s in sekiller]
            if acik:
                geo = boole(pc.CT_UNION, geo, sekiller)
            else:
                geo = boole(pc.CT_DIFFERENCE, geo, sekiller)

        for ham in ilkeller:
            ham = ham.strip()
            if not ham or re.match(r'0(\s|$)', ham):
                continue
            ham = ham.replace(' ', '')
            if ham.startswith('$'):
                m = re.match(r'\$(\d+)=(.*)', ham)
                if m:
                    deg[int(m.group(1))] = ifade(m.group(2), deg)
                continue
            v = [ifade(f, deg) for f in ham.split(',')]
            kod = int(v[0])
            v = v[1:]
            try:
                if kod == 1:
                    rot = v[4] if len(v) > 4 else 0
                    cx, cy = dondur([(v[2] * u, v[3] * u)], rot)[0]
                    uygula([daire(cx, cy, v[1] * u / 2)], v[0] != 0)
                elif kod in (2, 20):
                    w = v[1] * u
                    x1, y1, x2, y2 = (t * u for t in v[2:6])
                    L = math.hypot(x2 - x1, y2 - y1) or 1e-12
                    nx, ny = -(y2 - y1) / L * w / 2, (x2 - x1) / L * w / 2
                    pts = [(x1 + nx, y1 + ny), (x1 - nx, y1 - ny), (x2 - nx, y2 - ny), (x2 + nx, y2 + ny)]
                    uygula([dondur(pts, v[6] if len(v) > 6 else 0)], v[0] != 0)
                elif kod == 21:
                    pts = dikdortgen(v[3] * u, v[4] * u, v[1] * u, v[2] * u)
                    uygula([dondur(pts, v[5] if len(v) > 5 else 0)], v[0] != 0)
                elif kod == 22:
                    w, h, x, y = (t * u for t in v[1:5])
                    pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
                    uygula([dondur(pts, v[5] if len(v) > 5 else 0)], v[0] != 0)
                elif kod == 4:
                    n = int(v[1])
                    pts = [(v[2 + 2 * i] * u, v[3 + 2 * i] * u) for i in range(n + 1)]
                    rot = v[4 + 2 * n] if len(v) > 4 + 2 * n else 0
                    uygula([dondur(pts, rot)], v[0] != 0)
                elif kod == 5:
                    n, cx, cy, r = int(v[1]), v[2] * u, v[3] * u, v[4] * u / 2
                    pts = [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n))
                           for i in range(n)]
                    uygula([dondur(pts, v[5] if len(v) > 5 else 0)], v[0] != 0)
                elif kod == 7:
                    cx, cy, od, idc, bosluk = (t * u for t in v[0:5])
                    rot = v[5] if len(v) > 5 else 0
                    halka = boole(pc.CT_DIFFERENCE, [tam(daire(cx, cy, od / 2))],
                                  [tam(daire(cx, cy, idc / 2))])
                    arti = [pozitif(tam(dikdortgen(cx, cy, od * 1.1, bosluk))),
                            pozitif(tam(dikdortgen(cx, cy, bosluk, od * 1.1)))]
                    termal = boole(pc.CT_DIFFERENCE, halka, arti)
                    a = math.radians(rot)
                    c_, s_ = math.cos(a), math.sin(a)
                    termal = [[(int(round(x * c_ - y * s_)), int(round(x * s_ + y * c_))) for x, y in p]
                              for p in termal]
                    geo = boole(pc.CT_UNION, geo, termal)
                else:
                    self.uyar('Desteklenmeyen makro ilkeli: %d' % kod)
            except (IndexError, ValueError):
                self.uyar('Eksik parametreli makro ilkeli: ' + ham[:30])
        return geo

    # ------------------------------------------------------------ islev kodlari
    def _koordinat(self, s):
        ni, nd = self.fmt
        eksi = s.startswith('-')
        s = s.lstrip('+-')
        if '.' in s:
            v = float(s)
        else:
            if self.sifir == 'T':
                s = s.ljust(ni + nd, '0')
            v = int(s or '0') / 10 ** nd
        return (-v if eksi else v) * self.birim

    def _islev(self, c):
        if re.match(r'G0*4(\D|$)', c):
            return
        x = y = None
        i = j = 0.0
        op = None
        for harf, deger in re.findall(r'([GDMXYIJ])([+-]?[0-9.]+)', c):
            if harf == 'G':
                g = int(float(deger))
                if g in (1, 2, 3):
                    self.mod = g
                elif g == 36:
                    self._cizgi_bosalt()
                    self.bolge = True
                    self.kontur = []
                elif g == 37:
                    self._kontur_kapat()
                    self.bolge = False
                    self.sayac['bolge'] += 1
                elif g == 74:
                    self.cok_ceyrek = False
                elif g == 75:
                    self.cok_ceyrek = True
                elif g == 70:
                    self.birim = 25.4
                elif g == 71:
                    self.birim = 1.0
                elif g == 90:
                    self.artimli = False
                elif g == 91:
                    self.artimli = True
            elif harf == 'D':
                d = int(float(deger))
                if d >= 10:
                    self._cizgi_bosalt()
                    self.ap = self.acikliklar.get(d)
                    if self.ap is None:
                        self.uyar('Tanimsiz aciklik D%d' % d)
                else:
                    op = d
            elif harf == 'M':
                if int(float(deger)) in (0, 2):
                    self.bitti = True
            elif harf == 'X':
                x = self._koordinat(deger)
            elif harf == 'Y':
                y = self._koordinat(deger)
            elif harf == 'I':
                i = self._koordinat(deger)
            elif harf == 'J':
                j = self._koordinat(deger)
        if op is None and x is None and y is None:
            return
        if op is None:
            op = self.son_op
            if op is None:
                return
        self.son_op = op
        if self.artimli:
            nx = self.x + (x or 0.0)
            ny = self.y + (y or 0.0)
        else:
            nx = self.x if x is None else x
            ny = self.y if y is None else y
        if op == 1:
            if self.mod == 1:
                pts = [(nx, ny)]
            else:
                pts = self._yay(self.x, self.y, nx, ny, i, j, self.mod == 2)
                self.sayac['yay'] += 1
            if self.bolge:
                if not self.kontur:
                    self.kontur = [(self.x, self.y)]
                self.kontur += pts
            elif self.ap is not None:
                if not self.cizgi:
                    self.cizgi = [(self.x, self.y)]
                    self.cizgi_ap = self.ap
                self.cizgi += pts
                self.sayac['cizim'] += 1
                if self.ap.daire_cap is not None:
                    onceki = [(self.x, self.y)] + pts
                    boy = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(onceki, pts))
                    self.caplar[self.ap.daire_cap] = self.caplar.get(self.ap.daire_cap, 0) + boy
        elif op == 2:
            if self.bolge:
                self._kontur_kapat()
            else:
                self._cizgi_bosalt()
        elif op == 3:
            self._cizgi_bosalt()
            if self.bolge:
                self.uyar('Bolge icinde flash (D03) yok sayildi')
            elif self.ap is not None:
                self.bekleyen += tasi(self.ap.paths, S(nx), S(ny))
                self.sayac['flash'] += 1
        self.x, self.y = nx, ny

    def _yay(self, x0, y0, x1, y1, i, j, saat_yonu):
        iki_pi = 2 * math.pi
        if self.cok_ceyrek:
            cx, cy = x0 + i, y0 + j
            a0 = math.atan2(y0 - cy, x0 - cx)
            a1 = math.atan2(y1 - cy, x1 - cx)
            if abs(x1 - x0) < 1e-9 and abs(y1 - y0) < 1e-9:
                acilim = -iki_pi if saat_yonu else iki_pi
            elif saat_yonu:
                acilim = -((a0 - a1) % iki_pi)
            else:
                acilim = (a1 - a0) % iki_pi
        else:
            en_iyi = None
            for si in (1, -1):
                for sj in (1, -1):
                    cx, cy = x0 + si * abs(i), y0 + sj * abs(j)
                    a0 = math.atan2(y0 - cy, x0 - cx)
                    a1 = math.atan2(y1 - cy, x1 - cx)
                    ac = -((a0 - a1) % iki_pi) if saat_yonu else (a1 - a0) % iki_pi
                    hata = abs(math.hypot(x0 - cx, y0 - cy) - math.hypot(x1 - cx, y1 - cy))
                    if abs(ac) > math.pi / 2 + 1e-6:
                        hata += 1e9
                    if en_iyi is None or hata < en_iyi[0]:
                        en_iyi = (hata, cx, cy, a0, ac)
            _, cx, cy, a0, acilim = en_iyi
        r0 = math.hypot(x0 - cx, y0 - cy)
        r1 = math.hypot(x1 - cx, y1 - cy)
        n = yay_adim(max(r0, r1), acilim)
        pts = []
        for k in range(1, n):
            t = k / n
            r = r0 + (r1 - r0) * t
            a = a0 + acilim * t
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        pts.append((x1, y1))
        return pts

    # ------------------------------------------------------------ biriktirme
    def _cizgi_bosalt(self):
        pts, ap = self.cizgi, self.cizgi_ap
        self.cizgi = []
        if not pts or ap is None or not ap.paths:
            return
        ip = tam(pts)
        if ap.daire_cap is not None:
            self.bekleyen += kalinlastir(ip, ap.daire_cap / 2)
        else:
            if len(ip) == 1:
                ip = ip * 2
            for a, b in zip(ip, ip[1:]):
                z = disbukey_zarf([(x + a[0], y + a[1]) for x, y in ap.zarf] +
                                  [(x + b[0], y + b[1]) for x, y in ap.zarf])
                if len(z) >= 3:
                    self.bekleyen.append(z)

    def _kontur_kapat(self):
        c = self.kontur
        self.kontur = []
        if len(c) >= 3:
            self.bekleyen.append(pozitif(tam(c)))

    def _bosalt(self):
        self._cizgi_bosalt()
        if self.bolge:
            self._kontur_kapat()
        if not self.bekleyen:
            return
        islem = pc.CT_UNION if self.koyu else pc.CT_DIFFERENCE
        self.sonuc = boole(islem, self.sonuc, self.bekleyen)
        self.bekleyen = []


def gerber_oku(dosya):
    with open(dosya, 'r', encoding='latin-1') as f:
        return GerberOkuyucu().oku(f.read())
