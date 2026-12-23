# PCB İzolasyon Frezeleme (Gerber → G-code)

*English: [README.md](README.md)*

Bakır katman Gerber (RS-274X) dosyasını okur, bakırın çevresini kazıyan izolasyon
takım yollarını Clipper ile üretir ve G-code olarak kaydeder. İsteğe bağlı olarak
Excellon delik dosyasından delme, kart kenarı Gerber'inden dış kontur kesimi üretir.
Pencere ve bütün mesajlar İngilizce ve Türkçe olarak kullanılabilir.

## Kurulum

Python 3.13 ve tek bir paket gerekir:

```
python -m pip install pyclipper
```

## Pencereli kullanım

```
python pcb_isolation.py
```

1. **Bakır Gerber aç** (gerekirse **Delik** ve **Kontur** dosyalarını da aç).
2. Soldaki ayarları değiştir, **Hesapla**'ya bas. Önizlemede turuncu = bakır,
   mavi bant = takımın kazıdığı iz (gerçek genişlikte), ince çizgiler = takım merkezi,
   beyaz daireler = delikler, mor = kontur kesimi. Teker: yakınlaş, sürükle: kaydır.
3. **G-code kaydet** bir klasör sorar ve `ad_isolation.nc`, `ad_drill.nc`,
   `ad_outline.nc` dosyalarını yazar (üç iş ayrı takım istediği için ayrı dosya).

Dil sol üstteki kutudan seçilir; açılışta sistem diline göre gelir. Alttaki kutuda
**DİKKAT** ile başlayan satır çıkarsa bazı aralıklar takımdan dardır; oralarda yollar
birbirinden ayrılmaz. Takım çapını küçültün.

## Komut satırı

```
python pcb_isolation.py --copper examples/sample_copper.gbr --drill examples/sample_drill.drl --outline examples/sample_edge.gbr --out output --name sample --lang tr
```

Ayarlar aynı adlarla verilir: `--tool_dia 0.15 --cut_depth 0.05 --passes 3 --overlap 30
--feed 200 --plunge 60 --rpm 12000 --safe_z 2 --profile LinuxCNC --mirror 1
--zero_origin 1` (tam liste: `python pcb_isolation.py --help`).

Üretilen dosyaları bağımsız denetlemek için aynı argümanlarla `verify.py` çalıştırılır:

```
python verify.py --copper examples/sample_copper.gbr --drill examples/sample_drill.drl --outline examples/sample_edge.gbr --out output --name sample
```

## Ayarlar

| Ayar | Anlamı |
|---|---|
| Takım çapı | Düz uçta çap. V-uçta kesme derinliğindeki etkin genişlik: `uç genişliği + 2 × derinlik × tan(açı/2)` (ör. 30°, 0,1 mm uç, 0,05 mm derinlik → 0,127 mm) |
| Geçiş sayısı / bindirme | 1. geçiş bakırdan yarıçap kadar uzakta; sonrakiler `çap × (1 − bindirme)` kadar dışarıda |
| Kontrolcü | GRBL, Mach3, LinuxCNC (başlık, bitiş ve takım değişimi satırları değişir) |
| Ayna | Alt katmanı kartı çevirip işlemek için X aynası (delik ve kontura da uygulanır) |
| Sol-alt köşeyi X0 Y0 yap | Yüklenen her şeyin sol-alt köşesi sıfıra taşınır |

G-code: mm (G21), mutlak (G90), yalnız G0/G1. Delik dosyasında çap değişiminde GRBL için
`M0` (dur, elle değiştir), Mach3/LinuxCNC için `Tn M6` yazılır. G-code içindeki
açıklama satırları her zaman İngilizcedir.

## C# sürümü

`csharp/PcbIsolation`, aynı programın C# (.NET 10, WinForms) sürümüdür ve gerçek
**Clipper2** NuGet paketini kullanır. Pencere, diller, ayarlar, kontrolcü profilleri ve
çıktı dosya adları aynıdır.

```
dotnet build csharp/PcbIsolation -c Release
csharp\PcbIsolation\bin\Release\net10.0-windows\PcbIsolation.exe
```

Argüman verilirse komut satırında çalışır; seçenek adları Python sürümüyle aynıdır
(`--copper`, `--drill`, `--outline`, `--out`, `--name`, `--lang`, `--tool_dia` ...).
Üç deneme kartı için ürettiği G-code, bakırı bağımsız Python koduyla yeniden hesaplayan
`verify.py` denetiminden geçti. Bunda da yay çıktısı yoktur ve aşağıdaki sınırlar
(Clipper sürümü notu dışında) bunun için de geçerlidir.

## Doğrulama sonucu

Üç kart işlendi ve `verify.py` hepsinde geçti: `examples/sample_*` örneği ve
GitHub'daki `curtacircuitos/pcb-tools` deposunun örnek kartının üst ve alt (aynalı)
katmanı (`examples/github_pcb-tools`, Eagle çıktısı, inç, 2522 çizim).
Denetlenenler: G21/G90 hareketten önce, hızlı hareketler yalnız güvenli Z'de, G0 ile
aşağı iniş yok, her kesim kapalı kontur, takım merkezinin bakıra en kısa uzaklığı
yarıçaptan küçük değil (ör. yarıçap 0,100 mm → ölçülen en kısa 0,1023 mm).

GitHub kartında yalıtım aralığı ~0,203 mm olduğu için 0,2 mm takımla uyarı çıkar;
0,15 mm ile temiz işlenir.

## Bilinen sınırlar

- **Clipper sürümü:** Python paketi `pyclipper`, Clipper2'yi değil aynı yazarın önceki
  Clipper 6.4 kütüphanesini sarar. Kullanılan işlemler (birleşim, fark, ofset) aynıdır.
- **Yay çıktısı yok:** G-code yalnız doğru parçalarından (G1) oluşur; G2/G3 üretilmez.
  Yaylar ~2 µm kiriş hatasıyla bölünür, dosyalar bu yüzden uzundur.
- **Tolerans:** takım yolu, bakırdan yarıçap + 3 µm uzakta tutulur; Gerber'deki
  daireler çokgene çevrildiği için gerçek bakır kenarı 2 µm'ye kadar farklı olabilir.
- **Desteklenmeyen Gerber özellikleri:** adım-tekrar (SR), blok açıklık (AB),
  LM/LR/LS dönüşümleri, negatif görüntü (IPNEG), makro ilkeli 6 (moiré). Bunlar
  görülürse uyarı satırı yazılır, sessizce atlanmaz. Daire dışı açıklıkla çizim,
  açıklığın dışbükey zarfıyla süpürülerek yaklaşık alınır.
- **Excellon:** frezeli (rout) yuvalar atlanır, G85 yuvaları iki uç delik olarak alınır.
  Ondalık noktasız koordinatlarda biçim başlıktan okunamazsa metrik 3.3, inç 2.4 varsayılır.
- **Dış kontur:** tutucu köprü (tab) bırakılmaz; kart son pasoda serbest kalır, bantla
  ya da kurban tablaya yapıştırarak sabitleyin. İç boşaltmalar önce kesilir. Kontur
  denemesi yalnız örnek dosyayla yapıldı (GitHub kartında kenar dosyası yoktu).
- **Sıfır noktası:** kenar çizgisinin kalınlığı da kutuya dahil olduğundan X0 Y0, kart
  köşesinden çizgi kalınlığının yarısı kadar dışarıdadır.
- Yükseklik haritası (auto-level), bakır temizleme (rubout), takım aşınması ve giriş
  rampası yoktur; dalma düz Z hareketidir.
- **Gerçek makinede denenmedi.** İlk kullanımda G-code'u bir simülatörde (ör. CAMotics,
  NC Viewer) ve havada kuru çalıştırarak kontrol edin.

## Lisans

MIT, bkz. [LICENSE](LICENSE). `examples/github_pcb-tools` klasöründeki dosyalar başka bir projeden, Apache License 2.0 ile alınmıştır (oradaki `SOURCE.txt` dosyasına bakın).
`examples/tracespace_arduino-uno` ve `examples/tracespace_clockblock` klasörlerindeki kartlar daha büyük deneme kartlarıdır ve Creative Commons Attribution-ShareAlike ile lisanslıdır (her klasördeki `SOURCE.txt` ve `LICENSE` dosyalarına bakın); MIT lisansı bunları kapsamaz.
