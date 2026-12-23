"""User-facing texts in English and Turkish.

Warnings are produced as (key, args) tuples and translated only when shown,
so switching the language also re-translates what is already on screen.
"""
import locale

LANGUAGES = {'en': 'English', 'tr': 'Türkçe'}

STRINGS = {
    'en': {
        # window
        'title': 'PCB Isolation - Gerber to G-code',
        'language': 'Language',
        'open_copper': 'Open copper Gerber...',
        'open_drill': 'Open drill (Excellon)...',
        'open_edge': 'Open outline Gerber...',
        'none': '(none)',
        'sec_isolation': 'Isolation',
        'sec_general': 'General',
        'sec_drill': 'Drilling',
        'sec_outline': 'Board outline',
        'f_tool_dia': 'Tool dia. / V-bit effective width (mm)',
        'f_cut_depth': 'Cut depth (mm)',
        'f_passes': 'Number of passes',
        'f_overlap': 'Overlap (%)',
        'f_feed': 'Feed rate (mm/min)',
        'f_plunge': 'Plunge rate (mm/min)',
        'f_safe_z': 'Safe Z (mm)',
        'f_rpm': 'Spindle speed (rpm)',
        'f_drill_depth': 'Drill depth (mm)',
        'f_drill_plunge': 'Drill feed (mm/min)',
        'f_outline_dia': 'End mill diameter (mm)',
        'f_outline_depth': 'Cut depth (mm)',
        'f_outline_step': 'Depth per pass (mm)',
        'f_outline_feed': 'Feed rate (mm/min)',
        'controller': 'Controller',
        'mirror': 'Mirror (bottom layer, X axis)',
        'zero_origin': 'Move lower-left corner to X0 Y0',
        'compute': 'Compute',
        'save': 'Save G-code...',
        'fit': 'Fit to window',
        'l_copper': 'Copper',
        'l_swath': 'Cut swath',
        'l_path': 'Tool path',
        'l_holes': 'Holes',
        'l_outline': 'Outline',
        'status_hint': 'Mouse wheel: zoom, drag: pan',
        'status_pos': 'X {:.3f}  Y {:.3f} mm     scale {:.1f} px/mm',
        'dlg_copper': 'Copper layer Gerber file',
        'dlg_drill': 'Excellon drill file',
        'dlg_edge': 'Board outline Gerber file',
        'dlg_folder': 'G-code folder',
        'all_files': 'All files',
        'err_file': 'Cannot read file',
        'err_settings': 'Invalid settings',
        'err_nan': '"{}" is not a number: {}',
        'err_no_input': 'Give at least one input file (--copper / --drill / --outline)',
        # validation
        'v_dia': 'Tool diameters must be greater than zero',
        'v_safe_z': 'Safe Z must be greater than zero',
        'v_overlap': 'Overlap must be between 0 and 100',
        'v_passes': 'Number of passes must be at least 1',
        'v_feed': 'Feed rates must be greater than zero',
        'v_profile': 'Unknown controller profile: {}',
        # summary
        's_copper': 'Copper: {} flashes, {} draws ({} arcs), {} regions -> {} polygons',
        's_size': 'Size: {:.2f} x {:.2f} mm (X {:.2f}..{:.2f}, Y {:.2f}..{:.2f})',
        's_pass': 'Pass {}: {} closed paths, {:.0f} mm',
        's_holes': 'Holes: {}, diameters: {}',
        's_outline': 'Outline: {} closed paths',
        's_written': 'Written: {} ({})',
        's_cut': 'cutting {:.0f} mm (~{:.1f} min), rapids {:.0f} mm',
        's_nholes': '{} holes',
        'p_copper': 'Copper',
        'p_drill': 'Drill',
        'p_outline': 'Outline',
        # warnings
        'w_ipneg': 'IPNEG (negative image) is not supported; read as positive',
        'w_sr': 'SR (step and repeat) is not supported; only the first copy was read',
        'w_ab': 'AB (block aperture) is not supported',
        'w_xform': '{} (mirror/rotate/scale) is not supported',
        'w_old': '{} (deprecated transform command) is not supported',
        'w_bad_ad': 'Unreadable aperture definition: {}',
        'w_unknown_template': 'Unknown aperture template: {}',
        'w_macro_prim': 'Unsupported macro primitive: {}',
        'w_macro_missing': 'Macro primitive with missing parameters: {}',
        'w_undef_ap': 'Undefined aperture D{}',
        'w_flash_region': 'Flash (D03) inside a region was ignored',
        'w_rout': 'Routed slots are not supported; skipped',
        'w_g85': 'G85 slots were taken as two end holes',
        'w_no_tool': 'Hole without a tool definition was skipped',
        'w_narrow': ('WARNING: only {1} of {0} copper islands can be separated; some gaps are '
                     'narrower than the tool ({2:.3f} mm) and will not be isolated (they stay shorted).'),
        'w_open_outline': 'an outline that is not closed was skipped',
        'w_no_outline': 'no closed outline found to cut',
    },
    'tr': {
        'title': 'PCB İzolasyon - Gerber > G-code',
        'language': 'Dil',
        'open_copper': 'Bakır Gerber aç...',
        'open_drill': 'Delik (Excellon) aç...',
        'open_edge': 'Kontur Gerber aç...',
        'none': '(yok)',
        'sec_isolation': 'İzolasyon',
        'sec_general': 'Genel',
        'sec_drill': 'Delik',
        'sec_outline': 'Dış kontur',
        'f_tool_dia': 'Takım çapı / V-uç etkin genişlik (mm)',
        'f_cut_depth': 'Kesme derinliği (mm)',
        'f_passes': 'Geçiş sayısı',
        'f_overlap': 'Bindirme (%)',
        'f_feed': 'İlerleme (mm/dk)',
        'f_plunge': 'Dalma hızı (mm/dk)',
        'f_safe_z': 'Güvenli Z (mm)',
        'f_rpm': 'Mil devri (dev/dk)',
        'f_drill_depth': 'Delik derinliği (mm)',
        'f_drill_plunge': 'Delme hızı (mm/dk)',
        'f_outline_dia': 'Freze çapı (mm)',
        'f_outline_depth': 'Kesim derinliği (mm)',
        'f_outline_step': 'Paso derinliği (mm)',
        'f_outline_feed': 'İlerleme (mm/dk)',
        'controller': 'Kontrolcü',
        'mirror': 'Ayna (alt katman, X ekseni)',
        'zero_origin': 'Sol-alt köşeyi X0 Y0 yap',
        'compute': 'Hesapla',
        'save': 'G-code kaydet...',
        'fit': 'Pencereye sığdır',
        'l_copper': 'Bakır',
        'l_swath': 'Kesim izi',
        'l_path': 'Takım yolu',
        'l_holes': 'Delik',
        'l_outline': 'Kontur',
        'status_hint': 'Fare tekeri: yakınlaş, sürükle: kaydır',
        'status_pos': 'X {:.3f}  Y {:.3f} mm     ölçek {:.1f} px/mm',
        'dlg_copper': 'Bakır katman Gerber dosyası',
        'dlg_drill': 'Excellon delik dosyası',
        'dlg_edge': 'Kart kenarı (kontur) Gerber dosyası',
        'dlg_folder': 'G-code klasörü',
        'all_files': 'Tüm dosyalar',
        'err_file': 'Dosya okunamadı',
        'err_settings': 'Geçersiz ayar',
        'err_nan': '"{}" sayı değil: {}',
        'err_no_input': 'En az bir giriş dosyası verin (--copper / --drill / --outline)',
        'v_dia': 'Takım çapları sıfırdan büyük olmalı',
        'v_safe_z': 'Güvenli Z sıfırdan büyük olmalı',
        'v_overlap': 'Bindirme 0 ile 100 arasında olmalı',
        'v_passes': 'Geçiş sayısı en az 1 olmalı',
        'v_feed': 'Hızlar sıfırdan büyük olmalı',
        'v_profile': 'Bilinmeyen kontrolcü profili: {}',
        's_copper': 'Bakır: {} flash, {} çizim ({} yay), {} bölge -> {} çokgen',
        's_size': 'Boyut: {:.2f} x {:.2f} mm (X {:.2f}..{:.2f}, Y {:.2f}..{:.2f})',
        's_pass': 'Geçiş {}: {} kapalı yol, {:.0f} mm',
        's_holes': 'Delik: {} adet, çaplar: {}',
        's_outline': 'Kontur: {} kapalı yol',
        's_written': 'Yazıldı: {} ({})',
        's_cut': 'kesme {:.0f} mm (~{:.1f} dk), boş hareket {:.0f} mm',
        's_nholes': '{} delik',
        'p_copper': 'Bakır',
        'p_drill': 'Delik',
        'p_outline': 'Kontur',
        'w_ipneg': 'IPNEG (negatif görüntü) desteklenmiyor; pozitif okundu',
        'w_sr': 'SR (adım-tekrar) desteklenmiyor; yalnız ilk kopya okundu',
        'w_ab': 'AB (blok açıklık) desteklenmiyor',
        'w_xform': '{} (ayna/dönme/ölçek) desteklenmiyor',
        'w_old': '{} (eski dönüşüm komutu) desteklenmiyor',
        'w_bad_ad': 'Okunamayan açıklık tanımı: {}',
        'w_unknown_template': 'Bilinmeyen açıklık şablonu: {}',
        'w_macro_prim': 'Desteklenmeyen makro ilkeli: {}',
        'w_macro_missing': 'Eksik parametreli makro ilkeli: {}',
        'w_undef_ap': 'Tanımsız açıklık D{}',
        'w_flash_region': 'Bölge içindeki flash (D03) yok sayıldı',
        'w_rout': 'Frezeli (rout) yuvalar desteklenmiyor; atlandı',
        'w_g85': 'G85 yuvaları iki uç delik olarak alındı',
        'w_no_tool': 'Takım tanımı olmayan delik atlandı',
        'w_narrow': ('DİKKAT: {0} bakır adasından yalnız {1} tanesi ayrılabiliyor; bazı aralıklar '
                     'takımdan ({2:.3f} mm) dar, oralarda izolasyon oluşmaz (kısa devre kalır).'),
        'w_open_outline': 'kapalı olmayan kontur atlandı',
        'w_no_outline': 'kesilecek kapalı kontur bulunamadı',
    },
}

_lang = 'en'


def default_language():
    """Turkish if the system locale is Turkish, otherwise English."""
    try:
        name = (locale.getlocale()[0] or '').lower()
    except ValueError:
        name = ''
    return 'tr' if name.startswith(('tr', 'turkish')) else 'en'


def set_language(lang):
    global _lang
    _lang = lang if lang in STRINGS else 'en'


def get_language():
    return _lang


def tr(key, *args):
    text = STRINGS[_lang].get(key) or STRINGS['en'].get(key, key)
    return text.format(*args) if args else text


def render(warning):
    """Translates a stored warning: (prefix_key or None, key, args)."""
    prefix, key, args = warning
    text = tr(key, *args)
    return '%s: %s' % (tr(prefix), text) if prefix else text
