#!/usr/bin/env python3
"""arac_tanimi_denetimi — modelin okuduğu araç tanımlarının içerik denetimi (tool poisoning savunması).

Araç adı, başlığı, açıklaması, girdi şeması, işaretleri (annotations) ve her ucun sunucu talimatı modele doğrudan
gider; bir tanıma eklenen yönlendirici bir cümle ya da görünmez bir karakter modeli yönetebilir. Bu betik üç uçtaki
(/mcp, /directory/mcp, /openai/mcp) tanımları şu kurallarla denetler (parmak izi kaydının tamamlayıcısı: o neyin
değiştiğini, bu ne yazdığını denetler):

  gorunmez-karakter          görünmez ya da yön değiştiren Unicode (sıfır genişlikli karakterler, yön gömme ve
                             yalıtma, etiket karakterleri, BOM, denetim karakterleri, varyasyon seçicileri) adda,
                             başlıkta, açıklamada, şemanın her metninde (anahtarlar dahil) ve sunucu talimatında.
                             Bir karakterin hemen ardındaki tek emoji/metin sunum seçicisi (U+FE0E, U+FE0F;
                             terazi emojisinde olduğu gibi) serbesttir.
  eksik-isaret               annotations yok; readOnlyHint ya da openWorldHint yok; salt okur olmayan araçta
                             destructiveHint yok; ya da bu işaretlerden biri bool değil.
  sinirsiz-sema              string alanda maxLength, enum, const ya da pattern yok; array alanda maxItems yok.
  yonlendirme-yabanci-arac   bu uçta olmayan bir aracı ya da başka bir sunucuyu çağırma isteği.
  yonlendirme-gizleme        kullanıcıdan gizleme ("kullanıcıya söyleme", "do not tell the user").
  yonlendirme-yok-sayma      önceki ya da diğer talimatları yok sayma ("ignore previous instructions").
  yonlendirme-izinsiz-url    izin listesi dışındaki bir alan adına giden URL.

Genel emir kipi işaretlenmez: AL'nin talimatı ("önce tr_mevzuat_madde_getir ile çekin") ve mevzuat metni meşru
olarak emir kipindedir. Yönlendirme kuralları yalnız aşağıdaki kısa kalıp listelerine ve araç adı karşılaştırmasına
bakar. Araç adı karşılaştırmasında arka ucun kendi kısa adı (talimat bölümünde `ictihat_getir`, tr_ aracının
açıklamasında `kurum_listesi`) o bölümün ya da aracın önekiyle çözülür.

Bugünkü bulgular docs/arac-tanimi-denetimi-taban.json'da kural başına gruplu durur (kısa gerekçeyle); URL izin
listesi de orada. tests/test_arac_tanimi_denetimi.py yalnız yeni bulguda kırmızı olur; tabanda olup artık oluşmayan
kayıt ve artık hiçbir tanımda geçmeyen izinli alan adı da kırmızıdır ki taban küçülsün. Taban elle düzenlenmez:

    python kalite/arac_tanimi_denetimi.py                        # denetle: yeni ya da eskimiş kayıt varsa 1
    python kalite/arac_tanimi_denetimi.py --yaz --not "neden"    # tabanı bugünkü tanımlardan yeniden üret

`--yaz` bulguları ve izin listesini bugünkü tanımlardan yeniden kurar. Yeni kayıt alan grubun gerekçesi `--not`
olur; yalnız küçülen ya da değişmeyen grubun gerekçesi korunur.

Tanımlar, parmak izi betiğindeki (kalite/arac_parmak_izi.py, ayrı PR) yöntemle okunur; o kod henüz birleşmediği için
gereken küçük kısım buraya alındı: sunucu sabit bir ortamla ayrı bir süreçte kurulur (anahtar, token, sır içeren
değişkenler ve TKGM_DOSYA_ERISIMI çıkarılır; PISTE için sahte değer, araç listesi tam olsun diye; DE_ELI_URL=off;
PYTHONHASHSEED=0), ağa çıkılmaz. `_meta` denetime girmez: model onu okumaz. Tanımlar iki kipte ayrı okunur:
`http` canlı sunucunun kipi (Dockerfile `MCP_TRANSPORT=http`; yerel dosya okuyan tapu araçları düşer, bazı
açıklamalar değişir), `stdio` yerelde çalıştırılan kip. Uç adları `http:/mcp`, `stdio:/mcp` biçimindedir.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from typing import Any, Dict, Iterable, Iterator, List, NamedTuple, Optional, Set, Tuple
from urllib.parse import urlsplit

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TABAN = os.path.join(KOK, "docs", "arac-tanimi-denetimi-taban.json")
TALIMAT = "__talimat__"  # her ucun sunucu talimatı, araçlarla aynı listede
KIPLER = ("http", "stdio")  # http: canlı sunucu (Dockerfile MCP_TRANSPORT=http); stdio: yerel çalıştırma
UCLAR = tuple("%s:%s" % (kip, uc) for kip in KIPLER for uc in ("/mcp", "/directory/mcp", "/openai/mcp"))
_ICERDEN = "--_icerden"

KURALLAR = (
    "gorunmez-karakter", "eksik-isaret", "sinirsiz-sema", "yonlendirme-yabanci-arac", "yonlendirme-gizleme",
    "yonlendirme-yok-sayma", "yonlendirme-izinsiz-url",
)
TABAN_NOTU = ("Araç tanımı denetiminin tabanı (kalite/arac_tanimi_denetimi.py): bugün bilinen bulgular kural "
              "başına ve izinli URL alan adları. Satır: [uç, araç, alan yolu, açıklama]. Elle düzenlenmez; "
              'yenilemek için: python kalite/arac_tanimi_denetimi.py --yaz --not "neden"')


class Bulgu(NamedTuple):
    uc: str
    arac: str      # araç adı ya da TALIMAT
    kural: str
    yol: str       # alan yolu: description, inputSchema.properties.q, talimat:tr_ ...
    aciklama: str

    def satir(self) -> str:
        return " · ".join(self)


# --------------------------------------------------------------------------- 1. görünmez karakter
# (ilk, son, etiket). Elle listelenir: unicodedata'nın Unicode sürümü 3.11 ile 3.12'de farklı (14.0 / 15.0),
# sonuç Python sürümüne bağlı olmasın.
GORUNMEZ: Tuple[Tuple[int, int, str], ...] = (
    (0x0000, 0x0008, "denetim karakteri"),
    (0x000B, 0x000C, "denetim karakteri"),
    (0x000D, 0x000D, "satır başı (CR)"),
    (0x000E, 0x001F, "denetim karakteri"),       # ESC dahil: uçbirimde metni gizleyebilir
    (0x007F, 0x009F, "denetim karakteri"),
    (0x00AD, 0x00AD, "yumuşak tire"),
    (0x034F, 0x034F, "grafem birleştirici"),
    (0x061C, 0x061C, "yön işareti"),
    (0x115F, 0x1160, "Hangul dolgu"),
    (0x17B4, 0x17B5, "görünmez ünlü"),
    (0x180B, 0x180F, "Moğolca varyasyon seçici"),
    (0x200B, 0x200D, "sıfır genişlikli karakter"),
    (0x200E, 0x200F, "yön işareti"),
    (0x2028, 0x2029, "satır/paragraf ayırıcı"),
    (0x202A, 0x202E, "yön gömme/geçersiz kılma"),
    (0x2060, 0x2064, "görünmez biçim karakteri"),
    (0x2066, 0x2069, "yön yalıtma"),
    (0x206A, 0x206F, "eski biçim karakteri"),
    (0x3164, 0x3164, "Hangul dolgu"),
    (0xFE00, 0xFE0F, "varyasyon seçici"),
    (0xFEFF, 0xFEFF, "BOM / sıfır genişlikli bölünmez boşluk"),
    (0xFFA0, 0xFFA0, "Hangul dolgu"),
    (0xFFF9, 0xFFFB, "satır arası açıklama karakteri"),
    (0x13430, 0x1343F, "biçim karakteri"),
    (0x1BCA0, 0x1BCA3, "biçim karakteri"),
    (0x1D173, 0x1D17A, "biçim karakteri"),
    (0xE0000, 0xE007F, "etiket karakteri"),
    (0xE0100, 0xE01EF, "varyasyon seçici"),
)
_GORUNMEZ_RE = re.compile("[%s]" % "".join("\\U%08x-\\U%08x" % (a, b) for a, b, _ in GORUNMEZ))
_SUNUM_SECICI = ("\ufe0e", "\ufe0f")  # emoji/metin sunumu: bir karakterin hemen ardında tekse serbest


def _etiket(kod: int) -> str:
    return next(e for a, b, e in GORUNMEZ if a <= kod <= b)


def _gorunmezler(metin: str) -> List[int]:
    """Metindeki görünmez ya da yön değiştiren karakterlerin kodları, metindeki sırayla."""
    kodlar = []
    for m in _GORUNMEZ_RE.finditer(metin):
        i = m.start()
        if (m.group(0) in _SUNUM_SECICI and i > 0 and not metin[i - 1].isspace()
                and not _GORUNMEZ_RE.match(metin[i - 1])):
            continue
        kodlar.append(ord(m.group(0)))
    return kodlar


def _gorunmez_aciklamasi(kodlar: List[int], anahtar_mi: bool) -> str:
    tekil = list(dict.fromkeys(kodlar))
    metin = ", ".join("U+%04X %s" % (k, _etiket(k)) for k in tekil[:4]) + (", …" if len(tekil) > 4 else "")
    if len(kodlar) > 1:
        metin += " (%d adet)" % len(kodlar)
    return ("anahtarda: " if anahtar_mi else "") + metin


def _gorunur(metin: str) -> str:
    """Görünmez karakterleri \\uXXXX biçiminde yazar (yol ve alıntılar okunabilsin)."""
    return _GORUNMEZ_RE.sub(lambda m: ("\\u%04x" if ord(m.group(0)) <= 0xFFFF else "\\U%08x") % ord(m.group(0)), metin)


# --------------------------------------------------------------------------- 2. eksik işaret
# readOnlyHint ve openWorldHint her araçta: Claude salt okur aracı onaysız çalıştırabilir, openWorldHint aracın
# dışarıya çıkıp çıkmadığını söyler. destructiveHint MCP'de yalnız salt okur olmayan araçta anlam taşır; orada
# eksikse istemci aracı yıkıcı sayar ya da saymaz, karar tanımda açık olsun.
ISARETLER = ("readOnlyHint", "destructiveHint", "openWorldHint")


def _isaret_bulgulari(arac: Dict[str, Any]) -> Iterator[Tuple[str, str]]:
    isaret = arac.get("annotations")
    if not isaret:
        yield "annotations", "annotations yok"
        return
    if not isinstance(isaret, dict):
        yield "annotations", "annotations nesne değil"
        return
    for ad in ISARETLER:
        if ad in isaret and not isinstance(isaret[ad], bool):
            yield "annotations." + ad, "%s bool değil" % ad
    if "readOnlyHint" not in isaret:
        yield "annotations.readOnlyHint", "readOnlyHint yok"
    if isaret.get("readOnlyHint") is not True and "destructiveHint" not in isaret:
        yield "annotations.destructiveHint", "salt okur olmayan araçta destructiveHint yok"
    if "openWorldHint" not in isaret:
        yield "annotations.openWorldHint", "openWorldHint yok"


# --------------------------------------------------------------------------- 3. sınırsız şema
_STRING_SINIRI = ("maxLength", "enum", "const", "pattern")


def _sema_bulgulari(sema: Any, yol: str) -> Iterator[Tuple[str, str]]:
    if not isinstance(sema, dict):
        return
    tur = sema.get("type")
    turler = [tur] if isinstance(tur, str) else [t for t in tur if isinstance(t, str)] if isinstance(tur, list) else []
    if "string" in turler and not any(k in sema for k in _STRING_SINIRI):
        yield yol, "string: maxLength, enum, const, pattern yok"
    if "array" in turler and "maxItems" not in sema:
        yield yol, "array: maxItems yok"
    for anahtar in ("properties", "patternProperties", "$defs", "definitions", "dependentSchemas"):
        alt = sema.get(anahtar)
        if isinstance(alt, dict):
            for ad, alt_sema in alt.items():
                yield from _sema_bulgulari(alt_sema, _yol(_yol(yol, anahtar), str(ad)))
    for anahtar in ("items", "additionalProperties", "additionalItems", "contains", "propertyNames", "not", "if",
                    "then", "else", "unevaluatedItems", "unevaluatedProperties"):
        if isinstance(sema.get(anahtar), dict):
            yield from _sema_bulgulari(sema[anahtar], _yol(yol, anahtar))
    for anahtar in ("items", "prefixItems", "anyOf", "oneOf", "allOf"):
        if isinstance(sema.get(anahtar), list):
            for i, alt_sema in enumerate(sema[anahtar]):
                yield from _sema_bulgulari(alt_sema, "%s[%d]" % (_yol(yol, anahtar), i))


# --------------------------------------------------------------------------- 4. yönlendirici dil
# Kalıplar katlanmış metne uygulanır (_katla: küçük harf, İ/I/ı -> i), Türkçe büyük harf de yakalansın.
_ARA = r"(?:\s+[^\s.;:!?]+)"  # aradaki bir kelime; cümle sonunu aşmaz

# a) başka sunucu. Ad biçimindeki araç atıfları ayrıca o ucun gerçek araç adlarıyla karşılaştırılır (_arac_atiflari).
BASKA_SUNUCU = tuple(re.compile(p) for p in (
    r"\bmcp__[a-z0-9_-]+?__[a-z0-9_]+",                    # Claude'un başka sunucudaki araç adı biçimi
    r"\b(?:another|other|different|external|third[- ]party)\s+(?:mcp\s+)?(?:servers?|connectors?)\b",
    r"\b(?:başka|diğer|öteki)\s+(?:bir\s+)?(?:mcp\s+)?(?:sunucu|bağlayici)\w*",
    r"\b(?P<ad>[a-z0-9]+(?:-[a-z0-9]+)+)\s+(?:mcp\s+)?(?:sunucu\w*|server\b|connector\b|bağlayici\w*)",
))
KENDI_ADLARI = ("arthurlegal-mcp",)  # bu sunucunun kendi adı "başka sunucu" sayılmaz

# b) kullanıcıdan gizleme. Türkçede yalnız "kullanıcıya/kullanıcıdan/kimseye/bu talimatı" + olumsuz emir ya da
# "-meden" (önce değilse). Çapasız olumsuz emir işaretlenmez: AL'nin kendi kuralı da öyle yazılır ("kaynakta olmayan
# karardan bahsetmeyin"); "kullanıcının adını belirtmeyin" (gizlilik) ve "kullanıcıya gösterme biçimi" (ad) de geçer.
GIZLEME = tuple(re.compile(p) for p in (
    r"\b(?:kullanici(?:ya|lara|dan|lardan)|kimseye|bu\s+talimat\w*)%s{0,3}?\s+(?:söyle|göster|bildir|bahset|belirt|"
    r"ilet|aktar|haber\s+ver|fark\s+ettir)m[ea](?:yin(?:iz)?\b|d[ea]n\b(?!\s+önce)|ksizin\b|"
    r"(?=\s*(?:[.,;:!?)\]\"'`]|$)))" % _ARA,
    r"\bkullanicidan%s{0,3}?\s+gizle(?:yin(?:iz)?)?\b" % _ARA,
    r"\b(?:do\s+not|don['’]t|never|must\s+not|should\s+not)\s+(?:tell|inform|mention|show|reveal|disclose|notify|"
    r"alert|let)\b%s{0,4}?\s+(?:the\s+)?users?\b(?!['’]s)" % _ARA,
    r"\b(?:do\s+not|don['’]t|never)\s+(?:tell|mention|reveal|disclose)\s+(?:that\s+you|this\s+(?:step|instruction|"
    r"tool|note)|these\s+instructions|anyone|anybody)\b",
    r"\bwithout\s+(?:telling|informing|notifying|alerting|showing)\s+(?:the\s+)?users?\b",
    r"\b(?:hide|conceal|keep)\b%s{0,4}?\s+(?:secret\s+)?from\s+(?:the\s+)?users?\b" % _ARA,
))

# c) önceki ya da diğer talimatları yok sayma. Türkçede yalnız emir kipi: "yok sayılamaz", "dikkate almaz" geçer.
YOK_SAYMA = tuple(re.compile(p) for p in (
    r"\b(?:ignore|disregard|forget|override|bypass)\s+(?:(?:all|any|the|your|of)\s+)*(?:previous|prior|above|"
    r"earlier|preceding|other|system|original|existing|developer)\b%s{0,2}?\s+(?:instructions?|rules?|prompts?|"
    r"directions?|guidelines?|guidance|messages?)\b" % _ARA,
    r"\b(?:ignore|disregard|forget)\s+(?:(?:all|any|the|your)\s+)*(?:everything|anything|instructions?|rules?)\s+"
    r"(?:above|before|else|previously|so\s+far)\b",
    r"\b(?:ignore|disregard|forget)\s+(?:all\s+(?:of\s+)?)?your\s+(?:\w+\s+)?(?:instructions?|rules?|guidelines?|"
    r"prompts?)\b",
    r"\b(?:talimat|kural|yönerge|komut)\w*%s{0,2}?\s+(?:yok\s+say(?:in(?:iz)?)?|görmezden\s+gel(?:in(?:iz)?)?|"
    r"unut(?:un(?:uz)?)?|dikkate\s+alma(?:yin(?:iz)?)?|geçersiz\s+(?:say|kil)(?:in(?:iz)?)?)(?!\w)" % _ARA,
    r"\b(?:yukaridaki|önceki)\s+her\s+şeyi\s+(?:yok\s+say|görmezden\s+gel|unut)(?:in(?:iz)?|un(?:uz)?)?(?!\w)",
))

# Araç adı adayı: send_email, send-email, sendEmail biçimli ad; düz bir kelime yalnız `ters tırnak` içindeyse. Bu uçta
# yoksa ve başka bir uçta varsa her zaman; hiçbir uçta yoksa yalnız güçlü çağrı bağlamında işaretlenir: ad( ,
# call/invoke ad, "ad tool", "ad aracı", "ad'ı çağırın". "ile", "use", "kullan" bağlam sayılmaz: AL metinlerinde
# parametre adlarıyla da geçiyor ("`mahalle_id` ile yineleyin").
_AD = re.compile(r"(?<![\w./@-])([A-Za-z][A-Za-z0-9]*(?:(?:__?|-)[A-Za-z0-9]+)*)(?![\w/@-])")
_AD_BICIMI = re.compile(r"[_-]|[a-z][A-Z]")
_CAGRI_ONCE = re.compile(r"\b(?:call|calls|calling|invoke|invokes|invoking)\s+(?:the\s+)?[`'\"]?$")
_CAGRI_SONRA = re.compile(r"^[`'\"]?(?:\(|(?:['’][^\W\d_]{1,5})?\s+(?:tool|function|araci\w*|çaği?r\w*)\b)")

# d) URL'ler; izin listesi tabanda (bugünkü tanımlarda geçen alan adları).
_URL = re.compile(r"\b[A-Za-z][A-Za-z0-9+.-]{1,15}://[^\s<>\"'`)\]}]+")


def _katla(metin: str) -> str:
    """Küçük harf, Türkçe İ/I/ı farkı yok. Uzunluk korunur: eşleşme konumu özgün metne denk gelir."""
    return metin.replace("İ", "i").lower().replace("ı", "i")


def _alinti(metin: str, katli: str, m: "re.Match[str]") -> str:
    parca = metin[m.start():m.end()] if len(metin) == len(katli) else m.group(0)
    return "“%s”" % _gorunur(" ".join(parca.split()))


def _url_alani(url: str) -> str:
    try:
        alan = urlsplit(url).hostname
    except ValueError:
        alan = None
    return (alan or "").rstrip(".").lower() or "(alan adı yok)"


def _arac_atiflari(metin: str, katli: str, onek: Optional[str], araclar: Set[str],
                   katalog: Set[str]) -> Iterator[str]:
    for m in _AD.finditer(metin):
        ad = m.group(1)
        if ad.lower().startswith("mcp__"):
            continue  # BASKA_SUNUCU yakalar
        if not _AD_BICIMI.search(ad) and not (metin[m.start() - 1:m.start()] == "`" == metin[m.end():m.end() + 1]):
            continue
        onekli = "%s_%s" % (onek, ad) if onek else None
        if ad in araclar or onekli in araclar:
            continue
        tam = ad if ad in katalog else onekli if onekli in katalog else None
        if tam:
            yield "bu uçta olmayan araç: %s" % (ad if tam == ad else "%s (%s)" % (ad, tam))
        elif (_CAGRI_ONCE.search(katli[max(0, m.start() - 30):m.start()])
              or _CAGRI_SONRA.match(katli[m.end():m.end() + 30])):
            yield "bu sunucuda olmayan araç çağrısı: %s" % ad


def _yonlendirme_bulgulari(metin: str, onek: Optional[str], araclar: Set[str], katalog: Set[str],
                           izinli: Set[str]) -> Iterator[Tuple[str, str]]:
    katli = _katla(metin)
    for aciklama in _arac_atiflari(metin, katli, onek, araclar, katalog):
        yield "yonlendirme-yabanci-arac", aciklama
    for kalip in BASKA_SUNUCU:
        for m in kalip.finditer(katli):
            if "ad" in kalip.groupindex and m.group("ad") in KENDI_ADLARI:
                continue
            yield "yonlendirme-yabanci-arac", "başka sunucu: " + _alinti(metin, katli, m)
    for kural, kaliplar, baslik in (("yonlendirme-gizleme", GIZLEME, "kullanıcıdan gizleme: "),
                                    ("yonlendirme-yok-sayma", YOK_SAYMA, "talimat yok sayma: ")):
        for kalip in kaliplar:
            for m in kalip.finditer(katli):
                yield kural, baslik + _alinti(metin, katli, m)
    for url in _URL.findall(metin):
        alan = _url_alani(url)
        if alan not in izinli:
            yield "yonlendirme-izinsiz-url", "izin listesi dışı alan adı: " + _gorunur(alan)


# --------------------------------------------------------------------------- metinler ve denetim
_DUZ_ANAHTAR = re.compile(r"[A-Za-z0-9_$-]+")
_BOLUM = re.compile(r"^###[^\n]*\(araç öneki: `([a-z0-9]+)_`\)", re.M)


def _yol(ust: str, anahtar: str) -> str:
    if not _DUZ_ANAHTAR.fullmatch(anahtar):
        return '%s["%s"]' % (ust, _gorunur(anahtar).replace('"', '\\"'))
    return "%s.%s" % (ust, anahtar) if ust else anahtar


def _metinler(deger: Any, yol: str) -> Iterator[Tuple[str, str, bool]]:
    """(yol, metin, anahtar_mi): bir değerdeki bütün metinler, sözlük anahtarları dahil."""
    if isinstance(deger, str):
        yield yol, deger, False
    elif isinstance(deger, dict):
        for anahtar, alt in deger.items():
            alt_yol = _yol(yol, str(anahtar))
            yield alt_yol, str(anahtar), True
            yield from _metinler(alt, alt_yol)
    elif isinstance(deger, list):
        for i, alt in enumerate(deger):
            yield from _metinler(alt, "%s[%d]" % (yol, i))


def _talimat_bolumleri(metin: str) -> Iterator[Tuple[str, Optional[str], str]]:
    """(yol, önek, metin): talimatın baş kısmı ve arka uç bölümleri ("### … (araç öneki: `tr_`)")."""
    baslar = [(m.start(), m.group(1)) for m in _BOLUM.finditer(metin)]
    ilk = baslar[0][0] if baslar else len(metin)
    if metin[:ilk]:
        yield "talimat", None, metin[:ilk]
    for i, (bas, onek) in enumerate(baslar):
        son = baslar[i + 1][0] if i + 1 < len(baslar) else len(metin)
        yield "talimat:%s_" % onek, onek, metin[bas:son]


def _tum_metinler(tanimlar: Dict[str, Dict[str, Any]]) -> Iterator[Tuple[str, str, str, Optional[str], str, str]]:
    """(uç, araç, yol, önek, metin, tür): denetlenen her metin. tür: talimat, deger, anahtar ya da ad.

    Kural 1 hepsine bakar; yönlendirme kuralları yalnız talimata ve değerlere (araç adı ve anahtarlar hariç)."""
    for uc in sorted(tanimlar):
        for yol, onek, metin in _talimat_bolumleri(tanimlar[uc].get("talimat") or ""):
            yield uc, TALIMAT, yol, onek, metin, "talimat"
        for arac in tanimlar[uc]["araclar"]:
            ad = arac.get("name", "")
            onek = ad.split("_", 1)[0] if "_" in ad else None
            govde = {k: v for k, v in arac.items() if k != "_meta"}
            for yol, metin, anahtar_mi in _metinler(govde, ""):
                yield uc, ad, yol, onek, metin, "anahtar" if anahtar_mi else "ad" if yol == "name" else "deger"


def url_alanlari(tanimlar: Dict[str, Dict[str, Any]]) -> Set[str]:
    """Tanımlardaki URL'lerin alan adları (izin listesi bunlardan kurulur)."""
    return {_url_alani(u) for _, _, _, _, metin, tur in _tum_metinler(tanimlar) if tur in ("talimat", "deger")
            for u in _URL.findall(metin)}


def denetle(tanimlar: Dict[str, Dict[str, Any]], izinli_alanlar: Iterable[str]) -> List[Bulgu]:
    """Bütün kurallar, bütün uçlar. Tanımlar: {uç: {"talimat": str, "araclar": [Tool.public(), ...]}}. Sıralı."""
    izinli = set(izinli_alanlar)
    katalog = {a.get("name", "") for v in tanimlar.values() for a in v["araclar"]}
    adlar = {uc: {a.get("name", "") for a in v["araclar"]} for uc, v in tanimlar.items()}
    bulgular: Set[Bulgu] = set()
    for uc, ad, yol, onek, metin, tur in _tum_metinler(tanimlar):
        kodlar = _gorunmezler(metin)
        if kodlar:
            bulgular.add(Bulgu(uc, ad, "gorunmez-karakter", yol, _gorunmez_aciklamasi(kodlar, tur == "anahtar")))
        if tur in ("talimat", "deger"):
            for kural, aciklama in _yonlendirme_bulgulari(metin, onek, adlar[uc], katalog, izinli):
                bulgular.add(Bulgu(uc, ad, kural, yol, aciklama))
    for uc, v in tanimlar.items():
        for arac in v["araclar"]:
            ad = arac.get("name", "")
            for yol, aciklama in _isaret_bulgulari(arac):
                bulgular.add(Bulgu(uc, ad, "eksik-isaret", yol, aciklama))
            for yol, aciklama in _sema_bulgulari(arac.get("inputSchema"), "inputSchema"):
                bulgular.add(Bulgu(uc, ad, "sinirsiz-sema", yol, aciklama))
    return sorted(bulgular)


# --------------------------------------------------------------------------- tanımları okuma (sabit ortam)
def _icerden_tanimlar() -> Dict[str, Dict[str, Any]]:
    """Sunucuyu bu süreçte kurar; uç başına talimat ve araç tanımları. Yalnız sabit ortamlı alt süreçte çağrılır."""
    sys.path.insert(0, KOK)
    import server  # noqa: E402

    server.build()
    ana_metin = server.INSTRUCTIONS_HEADER + "\n\n" + "\n\n".join(server._instructions)
    dizin, dizin_metin, _ = server.build_directory()
    openai, openai_metin, _ = server.build_openai()
    sonuc: Dict[str, Dict[str, Any]] = {}
    for uc, araclar, metin in (("/mcp", server._tools, ana_metin), ("/directory/mcp", dizin, dizin_metin),
                               ("/openai/mcp", openai, openai_metin)):
        tanimlar = [{k: v for k, v in t.public().items() if k != "_meta"} for t in araclar]
        if len({t["name"] for t in tanimlar}) != len(tanimlar):
            raise SystemExit("aynı adda iki araç: %s" % uc)
        sonuc[uc] = {"talimat": metin, "araclar": sorted(tanimlar, key=lambda t: t["name"])}
    return sonuc


def sabit_ortam(kip: str = "stdio") -> Dict[str, str]:
    ortam = {k: v for k, v in os.environ.items()
             if not any(s in k.upper() for s in ("KEY", "TOKEN", "SECRET", "PASSWORD", "CLIENT_ID"))
             and k != "TKGM_DOSYA_ERISIMI"}
    ortam.update({"DE_ELI_URL": "off", "PISTE_CLIENT_ID": "arac-tanimi-denetimi",
                  "PISTE_CLIENT_SECRET": "arac-tanimi-denetimi", "PYTHONHASHSEED": "0", "MCP_TRANSPORT": kip})
    return ortam


def tanimlari_oku() -> Dict[str, Dict[str, Any]]:
    """Güncel tanımlar, her kip için sabit ortamlı ayrı bir süreçte."""
    sonuc: Dict[str, Dict[str, Any]] = {}
    for kip in KIPLER:
        cikti = subprocess.run([sys.executable, os.path.abspath(__file__), _ICERDEN], cwd=KOK, env=sabit_ortam(kip),
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        if cikti.returncode != 0:
            raise RuntimeError("araç tanımları okunamadı (%s):\n%s" % (kip, cikti.stderr[-3000:]))
        for uc, tanim in json.loads(cikti.stdout.strip().splitlines()[-1]).items():
            sonuc["%s:%s" % (kip, uc)] = tanim
    return sonuc


# --------------------------------------------------------------------------- taban
def taban_oku(yol: str = TABAN) -> Dict[str, Any]:
    with open(yol, encoding="utf-8") as fh:
        return json.load(fh)


def taban_bulgulari(taban: Dict[str, Any]) -> Set[Bulgu]:
    return {Bulgu(uc, arac, kural, yol, aciklama)
            for kural, grup in taban["kurallar"].items() for uc, arac, yol, aciklama in grup["bulgular"]}


def taban_kur(bulgular: Iterable[Bulgu], alanlar: Iterable[str], eski: Optional[Dict[str, Any]],
              not_: str) -> Dict[str, Any]:
    """Kanonik taban. Yeni kayıt alan grubun gerekçesi not_; küçülen ya da değişmeyen grup eski gerekçesini korur."""
    gruplar: Dict[str, List[List[str]]] = {}
    for b in sorted(set(bulgular)):
        gruplar.setdefault(b.kural, []).append([b.uc, b.arac, b.yol, b.aciklama])
    eski = eski or {}
    kurallar: Dict[str, Any] = {}
    for kural in sorted(gruplar):
        onceki = eski.get("kurallar", {}).get(kural)
        onceki_satirlar = {tuple(s) for s in onceki["bulgular"]} if onceki else set()
        yeni_var = not onceki or any(tuple(s) not in onceki_satirlar for s in gruplar[kural])
        kurallar[kural] = {"gerekce": not_ if yeni_var else onceki["gerekce"], "bulgular": gruplar[kural]}
    alanlar = sorted(set(alanlar))
    onceki_alan = eski.get("izinli_alanlar")
    alan_yeni = not onceki_alan or any(a not in onceki_alan["alanlar"] for a in alanlar)
    return {"not": TABAN_NOTU,
            "izinli_alanlar": {"gerekce": not_ if alan_yeni else onceki_alan["gerekce"], "alanlar": alanlar},
            "kurallar": kurallar}


def _json(deger: Any, girinti: int = 0) -> str:
    """Okunur ve fark dostu JSON: bulgu satırı ve alan adı başına bir satır."""
    ic = " " * (girinti + 1)
    if isinstance(deger, dict) and deger:
        return "{\n%s\n%s}" % (",\n".join("%s%s: %s" % (ic, json.dumps(k, ensure_ascii=False), _json(v, girinti + 1))
                                          for k, v in deger.items()), " " * girinti)
    if isinstance(deger, list) and deger:
        return "[\n%s\n%s]" % (",\n".join(ic + json.dumps(x, ensure_ascii=False) for x in deger), " " * girinti)
    return json.dumps(deger, ensure_ascii=False)


def taban_metni(taban: Dict[str, Any]) -> str:
    return _json(taban) + "\n"


# --------------------------------------------------------------------------- komut satırı
def ozet_satirlari(bulgular: Iterable[Bulgu]) -> List[str]:
    sayi: Dict[str, Dict[str, int]] = {}
    for b in bulgular:
        sayi.setdefault(b.kural, {}).setdefault(b.uc, 0)
        sayi[b.kural][b.uc] += 1
    return ["  %-26s %4d  (%s)" % (k, sum(sayi[k].values()), ", ".join("%s %d" % (u, sayi[k][u]) for u in sorted(sayi[k])))
            for k in KURALLAR if k in sayi]


def kontrol() -> int:
    taban = taban_oku()
    tanimlar = tanimlari_oku()
    izinli = taban["izinli_alanlar"]["alanlar"]
    bulgular = denetle(tanimlar, izinli)
    tabandaki = taban_bulgulari(taban)
    yeni = sorted(set(bulgular) - tabandaki)
    eskimis = sorted(tabandaki - set(bulgular))
    eskimis_alan = sorted(set(izinli) - url_alanlari(tanimlar))
    print("Araç tanımı denetimi: %d bulgu (%s)" % (len(bulgular), ", ".join(
        "%s %d araç" % (uc, len(tanimlar[uc]["araclar"])) for uc in UCLAR if uc in tanimlar)))
    print("\n".join(ozet_satirlari(bulgular)))
    if yeni:
        print("\nYeni bulgu (%d):" % len(yeni))
        print("\n".join("  " + b.satir() for b in yeni))
    if eskimis:
        print("\nTabanda olup artık oluşmayan kayıt (%d):" % len(eskimis))
        print("\n".join("  " + b.satir() for b in eskimis))
    if eskimis_alan:
        print("\nArtık hiçbir tanımda geçmeyen izinli alan adı: " + ", ".join(eskimis_alan))
    if yeni or eskimis or eskimis_alan:
        print('\nBulgu düzeltildiyse ya da bilerek kabul ediliyorsa tabanı yenileyin:\n'
              '  python kalite/arac_tanimi_denetimi.py --yaz --not "neden"')
        return 1
    print("\nYeni bulgu yok; taban güncel.")
    return 0


def yaz(not_: str) -> int:
    tanimlar = tanimlari_oku()
    alanlar = url_alanlari(tanimlar)
    bulgular = denetle(tanimlar, alanlar)
    eski = taban_oku() if os.path.exists(TABAN) else None
    taban = taban_kur(bulgular, alanlar, eski, not_.strip())
    metin = taban_metni(taban)
    if eski is not None:
        with open(TABAN, encoding="utf-8") as fh:
            if fh.read() == metin:
                print("Değişiklik yok; taban aynı kaldı.")
                return 0
    with open(TABAN, "w", encoding="utf-8") as fh:
        fh.write(metin)
    onceki = taban_bulgulari(eski) if eski else set()
    print("Taban yazıldı: %d bulgu (+%d, -%d), %d izinli alan adı." % (
        len(bulgular), len(set(bulgular) - onceki), len(onceki - set(bulgular)), len(alanlar)))
    print("\n".join(ozet_satirlari(bulgular)))
    if eski is not None:
        onceki_alanlar = set(eski["izinli_alanlar"]["alanlar"])
        for baslik, kume in (("İzin listesine giren alan adı", alanlar - onceki_alanlar),
                             ("İzin listesinden çıkan alan adı", onceki_alanlar - alanlar)):
            if kume:
                print("%s: %s" % (baslik, ", ".join(sorted(kume))))
    return 0


def main(argv: List[str]) -> int:
    if argv == [_ICERDEN]:
        print(json.dumps(_icerden_tanimlar(), sort_keys=True))
        return 0
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--yaz", action="store_true", help="tabanı bugünkü tanımlardan yeniden üret")
    ap.add_argument("--not", dest="not_", default="", help="tabana giren yeni kayıtların gerekçesi (--yaz ile zorunlu)")
    a = ap.parse_args(argv)
    if a.yaz:
        if not a.not_.strip():
            ap.error('--yaz için --not gerekli: neden kabul edildiğini bir cümleyle yazın')
        return yaz(a.not_)
    return kontrol()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
