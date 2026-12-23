// User-facing texts in English and Turkish. Warnings are stored untranslated
// (see Warning) and translated only when shown, so switching language re-translates them.
using System.Globalization;

namespace PcbIsolation;

public static class I18n
{
    public static readonly (string Code, string Name)[] Languages = { ("en", "English"), ("tr", "Türkçe") };

    static readonly Dictionary<string, (string En, string Tr)> Strings = new()
    {
        // window
        ["title"] = ("PCB Isolation - Gerber to G-code", "PCB İzolasyon - Gerber > G-code"),
        ["language"] = ("Language", "Dil"),
        ["open_copper"] = ("Open copper Gerber...", "Bakır Gerber aç..."),
        ["open_drill"] = ("Open drill (Excellon)...", "Delik (Excellon) aç..."),
        ["open_edge"] = ("Open outline Gerber...", "Kontur Gerber aç..."),
        ["none"] = ("(none)", "(yok)"),
        ["sec_isolation"] = ("Isolation", "İzolasyon"),
        ["sec_general"] = ("General", "Genel"),
        ["sec_drill"] = ("Drilling", "Delik"),
        ["sec_outline"] = ("Board outline", "Dış kontur"),
        ["f_tool_dia"] = ("Tool dia. / V-bit effective width (mm)", "Takım çapı / V-uç etkin genişlik (mm)"),
        ["f_cut_depth"] = ("Cut depth (mm)", "Kesme derinliği (mm)"),
        ["f_passes"] = ("Number of passes", "Geçiş sayısı"),
        ["f_overlap"] = ("Overlap (%)", "Bindirme (%)"),
        ["f_feed"] = ("Feed rate (mm/min)", "İlerleme (mm/dk)"),
        ["f_plunge"] = ("Plunge rate (mm/min)", "Dalma hızı (mm/dk)"),
        ["f_safe_z"] = ("Safe Z (mm)", "Güvenli Z (mm)"),
        ["f_rpm"] = ("Spindle speed (rpm)", "Mil devri (dev/dk)"),
        ["f_drill_depth"] = ("Drill depth (mm)", "Delik derinliği (mm)"),
        ["f_drill_plunge"] = ("Drill feed (mm/min)", "Delme hızı (mm/dk)"),
        ["f_outline_dia"] = ("End mill diameter (mm)", "Freze çapı (mm)"),
        ["f_outline_depth"] = ("Cut depth (mm)", "Kesim derinliği (mm)"),
        ["f_outline_step"] = ("Depth per pass (mm)", "Paso derinliği (mm)"),
        ["f_outline_feed"] = ("Feed rate (mm/min)", "İlerleme (mm/dk)"),
        ["controller"] = ("Controller", "Kontrolcü"),
        ["mirror"] = ("Mirror (bottom layer, X axis)", "Ayna (alt katman, X ekseni)"),
        ["zero_origin"] = ("Move lower-left corner to X0 Y0", "Sol-alt köşeyi X0 Y0 yap"),
        ["compute"] = ("Compute", "Hesapla"),
        ["save"] = ("Save G-code...", "G-code kaydet..."),
        ["fit"] = ("Fit to window", "Pencereye sığdır"),
        ["l_copper"] = ("Copper", "Bakır"),
        ["l_swath"] = ("Cut swath", "Kesim izi"),
        ["l_path"] = ("Tool path", "Takım yolu"),
        ["l_holes"] = ("Holes", "Delik"),
        ["l_outline"] = ("Outline", "Kontur"),
        ["status_hint"] = ("Mouse wheel: zoom, drag: pan", "Fare tekeri: yakınlaş, sürükle: kaydır"),
        ["status_pos"] = ("X {0:F3}  Y {1:F3} mm     scale {2:F1} px/mm", "X {0:F3}  Y {1:F3} mm     ölçek {2:F1} px/mm"),
        ["dlg_copper"] = ("Copper layer Gerber file", "Bakır katman Gerber dosyası"),
        ["dlg_drill"] = ("Excellon drill file", "Excellon delik dosyası"),
        ["dlg_edge"] = ("Board outline Gerber file", "Kart kenarı (kontur) Gerber dosyası"),
        ["dlg_folder"] = ("G-code folder", "G-code klasörü"),
        ["all_files"] = ("All files", "Tüm dosyalar"),
        ["err_file"] = ("Cannot read file", "Dosya okunamadı"),
        ["err_settings"] = ("Invalid settings", "Geçersiz ayar"),
        ["err_nan"] = ("\"{0}\" is not a number: {1}", "\"{0}\" sayı değil: {1}"),
        ["err_no_input"] = ("Give at least one input file (--copper / --drill / --outline)",
            "En az bir giriş dosyası verin (--copper / --drill / --outline)"),
        ["err_option"] = ("Unknown or incomplete option: {0}", "Bilinmeyen ya da eksik seçenek: {0}"),
        // validation
        ["v_dia"] = ("Tool diameters must be greater than zero", "Takım çapları sıfırdan büyük olmalı"),
        ["v_safe_z"] = ("Safe Z must be greater than zero", "Güvenli Z sıfırdan büyük olmalı"),
        ["v_overlap"] = ("Overlap must be between 0 and 100", "Bindirme 0 ile 100 arasında olmalı"),
        ["v_passes"] = ("Number of passes must be at least 1", "Geçiş sayısı en az 1 olmalı"),
        ["v_feed"] = ("Feed rates must be greater than zero", "Hızlar sıfırdan büyük olmalı"),
        ["v_profile"] = ("Unknown controller profile: {0}", "Bilinmeyen kontrolcü profili: {0}"),
        // summary
        ["s_copper"] = ("Copper: {0} flashes, {1} draws ({2} arcs), {3} regions -> {4} polygons",
            "Bakır: {0} flash, {1} çizim ({2} yay), {3} bölge -> {4} çokgen"),
        ["s_size"] = ("Size: {0:F2} x {1:F2} mm (X {2:F2}..{3:F2}, Y {4:F2}..{5:F2})",
            "Boyut: {0:F2} x {1:F2} mm (X {2:F2}..{3:F2}, Y {4:F2}..{5:F2})"),
        ["s_pass"] = ("Pass {0}: {1} closed paths, {2:F0} mm", "Geçiş {0}: {1} kapalı yol, {2:F0} mm"),
        ["s_holes"] = ("Holes: {0}, diameters: {1}", "Delik: {0} adet, çaplar: {1}"),
        ["s_outline"] = ("Outline: {0} closed paths", "Kontur: {0} kapalı yol"),
        ["s_written"] = ("Written: {0} ({1})", "Yazıldı: {0} ({1})"),
        ["s_cut"] = ("cutting {0:F0} mm (~{1:F1} min), rapids {2:F0} mm", "kesme {0:F0} mm (~{1:F1} dk), boş hareket {2:F0} mm"),
        ["s_nholes"] = ("{0} holes", "{0} delik"),
        ["p_copper"] = ("Copper", "Bakır"),
        ["p_drill"] = ("Drill", "Delik"),
        ["p_outline"] = ("Outline", "Kontur"),
        // warnings
        ["w_ipneg"] = ("IPNEG (negative image) is not supported; read as positive", "IPNEG (negatif görüntü) desteklenmiyor; pozitif okundu"),
        ["w_sr"] = ("SR (step and repeat) is not supported; only the first copy was read", "SR (adım-tekrar) desteklenmiyor; yalnız ilk kopya okundu"),
        ["w_ab"] = ("AB (block aperture) is not supported", "AB (blok açıklık) desteklenmiyor"),
        ["w_xform"] = ("{0} (mirror/rotate/scale) is not supported", "{0} (ayna/dönme/ölçek) desteklenmiyor"),
        ["w_old"] = ("{0} (deprecated transform command) is not supported", "{0} (eski dönüşüm komutu) desteklenmiyor"),
        ["w_bad_ad"] = ("Unreadable aperture definition: {0}", "Okunamayan açıklık tanımı: {0}"),
        ["w_unknown_template"] = ("Unknown aperture template: {0}", "Bilinmeyen açıklık şablonu: {0}"),
        ["w_macro_prim"] = ("Unsupported macro primitive: {0}", "Desteklenmeyen makro ilkeli: {0}"),
        ["w_macro_missing"] = ("Macro primitive with missing parameters: {0}", "Eksik parametreli makro ilkeli: {0}"),
        ["w_undef_ap"] = ("Undefined aperture D{0}", "Tanımsız açıklık D{0}"),
        ["w_flash_region"] = ("Flash (D03) inside a region was ignored", "Bölge içindeki flash (D03) yok sayıldı"),
        ["w_rout"] = ("Routed slots are not supported; skipped", "Frezeli (rout) yuvalar desteklenmiyor; atlandı"),
        ["w_g85"] = ("G85 slots were taken as two end holes", "G85 yuvaları iki uç delik olarak alındı"),
        ["w_no_tool"] = ("Hole without a tool definition was skipped", "Takım tanımı olmayan delik atlandı"),
        ["w_narrow"] = ("WARNING: only {1} of {0} copper islands can be separated; some gaps are narrower than the tool ({2:F3} mm) and will not be isolated (they stay shorted).",
            "DİKKAT: {0} bakır adasından yalnız {1} tanesi ayrılabiliyor; bazı aralıklar takımdan ({2:F3} mm) dar, oralarda izolasyon oluşmaz (kısa devre kalır)."),
        ["w_open_outline"] = ("an outline that is not closed was skipped", "kapalı olmayan kontur atlandı"),
        ["w_no_outline"] = ("no closed outline found to cut", "kesilecek kapalı kontur bulunamadı"),
    };

    public static string Language { get; private set; } = "en";

    /// <summary>Turkish if the system UI language is Turkish, otherwise English.</summary>
    public static string DefaultLanguage() =>
        CultureInfo.InstalledUICulture.TwoLetterISOLanguageName == "tr" ? "tr" : "en";

    public static void SetLanguage(string code) => Language = code == "tr" ? "tr" : "en";

    public static string Tr(string key, params object[] args)
    {
        if (!Strings.TryGetValue(key, out var pair)) return key;
        string text = Language == "tr" ? pair.Tr : pair.En;
        return args.Length == 0 ? text : string.Format(CultureInfo.InvariantCulture, text, args);
    }

    public static string Render(Warning w)
    {
        string text = Tr(w.Key, w.Args);
        return w.Prefix == null ? text : Tr(w.Prefix) + ": " + text;
    }
}
