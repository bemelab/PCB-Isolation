"""Excellon delik dosyasi okuyucu. Sonuc: [(cap_mm, x_mm, y_mm), ...] ve uyarilar."""
import re


def excellon_oku(dosya):
    with open(dosya, 'r', encoding='latin-1') as f:
        satirlar = f.read().replace('\r', '').split('\n')
    birim = 1.0
    sifir = 'T'            # TZ: sondaki sifirlar var (bastakiler atilmis); LZ: tersi
    fmt = None             # (tam, ondalik) hane
    takimlar = {}
    takim = None
    x = y = 0.0
    delikler, uyarilar = [], []

    def uyar(m):
        if m not in uyarilar:
            uyarilar.append(m)

    def sayi(s):
        if '.' in s:
            return float(s) * birim
        ni, nd = fmt or ((3, 3) if birim == 1.0 else (2, 4))
        eksi = s.startswith('-')
        s = s.lstrip('+-')
        if sifir == 'L':
            s = s.ljust(ni + nd, '0')
        v = int(s or '0') / 10 ** nd
        return (-v if eksi else v) * birim

    for s in satirlar:
        s = s.strip()
        if not s or s[0] == ';':
            continue
        ust = s.upper()
        if ust.startswith(('METRIC', 'INCH')) or ust in ('M71', 'M72'):
            birim = 1.0 if ust.startswith('METRIC') or ust == 'M71' else 25.4
            if ',LZ' in ust:
                sifir = 'L'
            elif ',TZ' in ust:
                sifir = 'T'
            m = re.search(r'(0+)\.(0+)', ust)
            if m:
                fmt = (len(m.group(1)), len(m.group(2)))
            continue
        m = re.match(r'T(\d+)(.*)', ust)
        if m:
            no = int(m.group(1))
            c = re.search(r'C([\d.]+)', m.group(2))
            if c:
                takimlar[no] = float(c.group(1)) * birim
            else:
                takim = no
            continue
        if ust.startswith(('G00', 'G01', 'G02', 'G03', 'M15', 'M16')):
            uyar('Frezeli (rout) yuvalar desteklenmiyor; atlandi')
            continue
        if ust[0] in 'XY':
            if 'G85' in ust:
                uyar('G85 yuvalari iki uc delik olarak alindi')
            for parca in ust.split('G85'):
                mx = re.search(r'X([+-]?[\d.]+)', parca)
                my = re.search(r'Y([+-]?[\d.]+)', parca)
                if mx:
                    x = sayi(mx.group(1))
                if my:
                    y = sayi(my.group(1))
                if takim in takimlar:
                    delikler.append((takimlar[takim], x, y))
                else:
                    uyar('Takim tanimi olmayan delik atlandi')
        elif ust == 'M30':
            break
    return delikler, uyarilar
