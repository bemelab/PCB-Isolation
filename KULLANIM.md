# PCB İzolasyon Frezeleme (Gerber → G-code)

Bakır katman Gerber (RS-274X) dosyasını okur, bakırın çevresini kazıyan izolasyon
takım yollarını Clipper ile üretir ve G-code olarak kaydeder. İsteğe bağlı olarak
Excellon delik dosyasından delme, kart kenarı Gerber'inden dış kontur kesimi üretir.

## Kurulum

Python 3.13 ve tek bir paket gerekir:

```powershell
python -m pip install pyclipper
```

## Pencereli kullanım

```powershell
python pcb_izolasyon.py
```

1. **Bakır Gerber aç** (gerekirse **Delik** ve **Kontur** dosyalarını da aç).
2. Soldaki ayarları değiştir, **Hesapla**'ya bas. Önizlemede turuncu = bakır,
   mavi bant = takımın kazıdığı iz (gerçek genişlikte), ince çizgiler = takım merkezi,
   beyaz daireler = delikler, mor = kontur kesimi. Teker: yakınlaş, sürükle: kaydır.
3. **G-code kaydet** bir klasör sorar ve `ad_izolasyon.nc`, `ad_delik.nc`,
   `ad_kontur.nc` dosyalarını yazar (üç iş ayrı takım istediği için ayrı dosya).

Alttaki kutuda **DIKKAT** ile başlayan satır çıkarsa bazı aralıklar takımdan dardır;
oralarda yollar birbirinden ayrılmaz. Takım çapını küçültün.

## Komut satırı

```powershell
python pcb_izolasyon.py --bakir ornekler\ornek_bakir.gbr --delik ornekler\ornek_delik.drl --kontur ornekler\ornek_kenar.gbr --cikis cikti --ad ornek
```

Ayarlar aynı adlarla verilir: `--takim_cap 0.15 --derinlik 0.05 --gecis 3 --bindirme 30
--ilerleme 200 --dalma 60 --devir 12000 --guvenli_z 2 --profil LinuxCNC --ayna 1 --sifirla 1`
(tam liste: `python pcb_izolasyon.py --help`).

Üretilen dosyaları bağımsız denetlemek için aynı argümanlarla:

```powershell
python dogrula.py --bakir ornekler\ornek_bakir.gbr --delik ornekler\ornek_delik.drl --kontur ornekler\ornek_kenar.gbr --cikis cikti --ad ornek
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
`M0` (dur, elle değiştir), Mach3/LinuxCNC için `Tn M6` yazılır.

## Doğrulama sonucu

Üç kart işlendi ve `dogrula.py` hepsinde geçti: kendi örneğim (`ornekler\ornek_*`) ve
GitHub'daki `curtacircuitos/pcb-tools` deposunun örnek kartının üst ve alt (aynalı)
katmanı (`ornekler\github_pcb-tools`, Eagle çıktısı, inç, 2522 çizim).
Denetlenenler: G21/G90 hareketten önce, hızlı hareketler yalnız güvenli Z'de, G0 ile
aşağı iniş yok, her kesim kapalı kontur, takım merkezinin bakıra en kısa uzaklığı
yarıçaptan küçük değil (ör. yarıçap 0,100 mm → ölçülen en kısa 0,1023 mm).

GitHub kartında yalıtım aralığı ~0,203 mm olduğu için 0,2 mm takımla "DIKKAT" uyarısı
çıkar; 0,15 mm ile temiz işlenir.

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
  denemesi yalnız kendi örnek dosyamla yapıldı (GitHub kartında kenar dosyası yoktu).
- **Sıfır noktası:** kenar çizgisinin kalınlığı da kutuya dahil olduğundan X0 Y0, kart
  köşesinden çizgi kalınlığının yarısı kadar dışarıdadır.
- Yükseklik haritası (auto-level), bakır temizleme (rubout), takım aşınması ve giriş
  rampası yoktur; dalma düz Z hareketidir.
- **Gerçek makinede denenmedi.** İlk kullanımda G-code'u bir simülatörde (ör. CAMotics,
  NC Viewer) ve havada kuru çalıştırarak kontrol edin.
