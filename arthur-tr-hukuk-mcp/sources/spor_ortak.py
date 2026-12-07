"""Shared pieces of the sports law sources (T071): TFF boards, CAS, FIBA BAT and the link only sports bodies.

Rules every sports source keeps:

* only the decision the user asked for is read, live, at question time; no index, no list crawl, no backfill, and
  no copy is kept on the server (no cache of decisions or of lists: names in them are shown live only);
* every request goes through ``kurum_ortak.istemci`` and ``sinir.py`` (at least 2 s, one at a time, daily cap,
  Retry-After, stop after three errors in a row) with the open client name;
* a source reads only its own host and only the paths listed in its module (``izinli``); paths a robots.txt
  disallows and undocumented interfaces are not in those lists;
* every answer says what the body is (``nitelik``: not a state source) and carries the user facing warnings in the
  three languages of AL (``uyari_alanlari``), the same shape as BDDK (T085): ``uyarilar``, ``uyari``,
  ``uyari_diller``.

Not a source module: it is not listed in ``sources.MODULES``.
"""

from __future__ import annotations

import re
import urllib.parse
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from textx import tr_fold

DILLER = ("tr", "az", "en")

# The article calls the finality notes point at; the model reads the text with this tool before quoting it.
DAYANAK_5894 = {"arac": "tr_mevzuat_madde_getir", "number": "5894", "madde_no": ["5", "6"]}

UYARILAR: Dict[str, Dict[str, str]] = {
    # A TFF board's decision.
    "S1": {"tr": "Bu karar bir Türkiye Futbol Federasyonu (TFF) kurulunun kararıdır; devlet kaynağı değil, federasyon "
                 "kuruludur. Metin TFF'nin kendi sayfasından o an okunmuştur, Arthur'da saklanmaz: {adres}",
           "az": "Bu qərar Türkiyə Futbol Federasiyasının (TFF) qurumunun qərarıdır; dövlət mənbəyi deyil, federasiya "
                 "qurumudur. Mətn TFF-nin öz səhifəsindən elə həmin an oxunub, Arthur-da saxlanılmır: {adres}",
           "en": "This is a decision of a board of the Turkish Football Federation (TFF); it is not a state source but "
                 "a federation board. The text was read live from TFF's own page and is not stored in Arthur: {adres}"},
    # Finality of a first instance board (PFDK, AFDK): Law No. 5894 Art. 5/3, read live on 07.12.2026.
    "S2": {"tr": "Kesinlik: ilk derece hukuk kurullarının futbol faaliyetlerinin yönetimi ve disiplinine ilişkin "
                 "kararlarına karşı tebliğden itibaren yedi gün içinde Tahkim Kurulu nezdinde itiraz edilmezse kararlar "
                 "kesinleşir ve yargı yoluna başvurulamaz (5894 sayılı Kanun m. 5/3). Madde metnini mevzuat.gov.tr'den "
                 "teyit ediniz.",
           "az": "Qətilik: birinci instansiya hüquq qurumlarının futbol fəaliyyətinin idarə edilməsi və intizamı ilə "
                 "bağlı qərarlarına qarşı bildirildiyi gündən yeddi gün ərzində Arbitraj Şurasına (Tahkim Kurulu) "
                 "etiraz edilməzsə, qərarlar qətiləşir və məhkəməyə müraciət edilə bilməz (5894 saylı Qanun, m. 5/3). "
                 "Maddənin mətnini mevzuat.gov.tr-dən təsdiq edin.",
           "en": "Finality: a first instance legal board's decision on the management and discipline of football "
                 "activities becomes final, with no recourse to the courts, unless it is appealed to the Arbitration "
                 "Board (Tahkim Kurulu) within seven days of notification (Law No. 5894, Art. 5/3). Confirm the "
                 "article text on mevzuat.gov.tr."},
    # Finality of the Arbitration Board: Law No. 5894 Art. 6/6, read live on 07.12.2026.
    "S3": {"tr": "Kesinlik: Tahkim Kurulu'nun futbol faaliyetlerinin yönetimi ve disiplinine ilişkin kararları "
                 "kesindir; bunun dışındaki kararlarına karşı tebliğden itibaren bir ay içinde 6100 sayılı Hukuk "
                 "Muhakemeleri Kanunu m. 439'a göre iptal davası açılabilir (5894 sayılı Kanun m. 6/6). Madde metnini "
                 "mevzuat.gov.tr'den teyit ediniz.",
           "az": "Qətilik: Arbitraj Şurasının (Tahkim Kurulu) futbol fəaliyyətinin idarə edilməsi və intizamı ilə "
                 "bağlı qərarları qətidir; digər qərarlarına qarşı bildirildiyi gündən bir ay ərzində 6100 saylı "
                 "Mülki Prosessual Qanunun 439-cu maddəsinə əsasən ləğv iddiası qaldırıla bilər (5894 saylı Qanun, "
                 "m. 6/6). Maddənin mətnini mevzuat.gov.tr-dən təsdiq edin.",
           "en": "Finality: the Arbitration Board's (Tahkim Kurulu) decisions on the management and discipline of "
                 "football activities are final; its other decisions may be challenged by an action for annulment "
                 "under Art. 439 of the Code of Civil Procedure No. 6100 within one month of notification (Law "
                 "No. 5894, Art. 6/6). Confirm the article text on mevzuat.gov.tr."},
    # An international sports body's decision.
    "S4": {"tr": "Bu karar {kurum_tr} tarafından yayımlanmıştır; devlet kaynağı değildir. Metin kurumun kendi "
                 "sayfasından o an okunmuştur, Arthur'da saklanmaz; atıfta kurumun sayfasını gösteriniz: {adres}",
           "az": "Bu qərar {kurum_az} tərəfindən dərc edilib; dövlət mənbəyi deyil. Mətn qurumun öz səhifəsindən elə "
                 "həmin an oxunub, Arthur-da saxlanılmır; istinadda qurumun səhifəsini göstərin: {adres}",
           "en": "This decision is published by {kurum_en}; it is not a state source. The text was read live from the "
                 "body's own page and is not stored in Arthur; cite the body's page: {adres}"},
    # Original language; a translation is never presented as the official text.
    "S5": {"tr": "Metin kurumun yayımladığı özgün dildedir; çeviri resmî metin yerine geçmez.",
           "az": "Mətn qurumun dərc etdiyi orijinal dildədir; tərcümə rəsmi mətnin yerini tutmur.",
           "en": "The text is in the original language the body published; a translation does not replace the "
                 "official text."},
    # The data could not be read: the UYARI line of AL.
    "S6": {"tr": "UYARI: veri çekilemedi, teyidiniz gerekli: {adres}",
           "az": "XƏBƏRDARLIQ: məlumat əldə edilmədi, təsdiqiniz tələb olunur: {adres}",
           "en": "WARNING: data could not be retrieved, please verify: {adres}"},
    # Swiss Federal Supreme Court: connector recommendation (A73). ChatGPT facts from opencaselaw.ch/mcp/en/ (07.12.2026).
    "S7": {"tr": "İsviçre Federal Mahkemesi'nin CAS kararlarına karşı verdiği kararlar için OpenCaseLaw.ch "
                 "bağlayıcısı, İsviçre federal mevzuatı için Fedlex bağlayıcısı önerilir; bu bir tavsiyedir, uyulması "
                 "zorunlu değildir. Claude'da ikisi de bağlayıcı olarak eklenebilir. ChatGPT'de OpenCaseLaw.ch, kendi "
                 "kurulum sayfasına göre Geliştirici modunda özel uygulama olarak eklenir "
                 "(https://opencaselaw.ch/mcp/en/); Fedlex için ChatGPT'de hazır bir bağlayıcı bulunamadı.",
           "az": "İsveçrə Federal Məhkəməsinin CAS qərarlarına qarşı verdiyi qərarlar üçün OpenCaseLaw.ch konnektoru, "
                 "İsveçrə federal qanunvericiliyi üçün Fedlex konnektoru tövsiyə olunur; bu, sadəcə tövsiyədir, "
                 "məcburi deyil. Claude-da hər ikisi konnektor kimi əlavə edilə bilər. ChatGPT-də OpenCaseLaw.ch öz "
                 "quraşdırma səhifəsinə görə Developer mode-da xüsusi tətbiq kimi əlavə edilir "
                 "(https://opencaselaw.ch/mcp/en/); Fedlex üçün ChatGPT-də hazır konnektor tapılmadı.",
           "en": "For the Swiss Federal Supreme Court's decisions on challenges to CAS awards the OpenCaseLaw.ch "
                 "connector is recommended, and for Swiss federal legislation the Fedlex connector; this is a "
                 "recommendation, not a requirement. Both can be added as connectors in Claude. In ChatGPT, "
                 "OpenCaseLaw.ch is added as a custom app in Developer mode according to its own setup page "
                 "(https://opencaselaw.ch/mcp/en/); no ready Fedlex connector was found for ChatGPT."},
    # A link only source.
    "S8": {"tr": "Bu kaynağın kararları Arthur'da okunmuyor: {neden_tr} Resmî sayfa: {adres}",
           "az": "Bu mənbənin qərarları Arthur-da oxunmur: {neden_az} Rəsmi səhifə: {adres}",
           "en": "This source's decisions are not read in Arthur: {neden_en} Official page: {adres}"},
    # Search covers only what the body's own list page shows.
    "S9": {"tr": "Arama yalnız kurumun kendi liste sayfasında görünen kararları kapsar ({adet} kayıt); listede "
                 "olmayan karar için kurumun sayfasına bakınız: {adres}",
           "az": "Axtarış yalnız qurumun öz siyahı səhifəsində görünən qərarları əhatə edir ({adet} qeyd); siyahıda "
                 "olmayan qərar üçün qurumun səhifəsinə baxın: {adres}",
           "en": "The search covers only the decisions shown on the body's own list page ({adet} entries); for a "
                 "decision not on the list, see the body's page: {adres}"},
}

def uyari(kod: str, **alan: Any) -> Dict[str, str]:
    """One warning in the three languages; ``alan`` fills the placeholders (``*_tr``, ``*_az``, ``*_en`` per language)."""
    out = {"kod": kod}
    for d in DILLER:
        out[d] = UYARILAR[kod][d].format(**alan)
    return out


def dil_uyarisi() -> Dict[str, str]:
    """S5. The language is not named: one list holds awards in English, French and Spanish, and naming it would be
    a guess."""
    return uyari("S5")


def uyari_alanlari(liste: Sequence[Dict[str, str]]) -> Dict[str, Any]:
    """``uyarilar`` (one entry per warning, three languages), ``uyari`` (the Turkish lines joined) and
    ``uyari_diller`` (the same per language); the BDDK shape (T085)."""
    liste = [u for u in liste if u]
    if not liste:
        return {}
    return {"uyarilar": list(liste), "uyari": " ".join(u["tr"] for u in liste),
            "uyari_diller": {d: " ".join(u[d] for u in liste) for d in DILLER}}


def okunamadi(cevap: Dict[str, Any], adres: str) -> Dict[str, Any]:
    """An ``erisilemez`` or ``yapi_degisti`` answer with the UYARI line in the three languages as well."""
    cevap = dict(cevap)
    cevap.update(uyari_alanlari([uyari("S6", adres=adres)]))
    return cevap


def izinli(url: str, host: str, yollar: Iterable[str]) -> bool:
    """True when ``url`` is https on exactly ``host`` and its path starts with one of ``yollar``.

    The lists in the source modules hold only the pages the adapter reads; robots.txt disallowed paths and
    undocumented interfaces are not in them, so a user supplied address cannot make the adapter read them."""
    try:
        p = urllib.parse.urlsplit((url or "").strip())
    except ValueError:
        return False
    if p.scheme != "https" or (p.hostname or "").lower() != host or p.port not in (None, 443):
        return False
    if p.username or p.password:
        return False
    yol = urllib.parse.unquote(p.path or "")
    # A backslash or a control character is refused: some servers read a backslash as "/", which would reopen "..".
    if "\\" in yol or any(ord(ch) < 32 for ch in yol) or ".." in yol.split("/"):
        return False
    return any(yol.startswith(y) for y in yollar)


def belge_icinde_ara(metin: str, q: str, sayfa_boyu: int, en_cok: int = 10,
                     genislik: int = 300) -> List[Dict[str, Any]]:
    """Paragraphs of a document that hold every word of ``q`` (Turkish letters folded), with the page number the
    same ``page_chars`` would give, at most ``en_cok``. Reads only the text already fetched."""
    kelimeler = [tr_fold(k) for k in (q or "").split() if k.strip()]
    if not kelimeler or not metin:
        return []
    out: List[Dict[str, Any]] = []
    konum = 0
    for paragraf in re.split(r"\n\s*\n", metin):
        bas = metin.find(paragraf, konum)
        konum = bas + len(paragraf) if bas >= 0 else konum
        katli = tr_fold(paragraf)
        if paragraf.strip() and all(w in katli for w in kelimeler):
            parca = " ".join(paragraf.split())
            if len(parca) > genislik:
                i = max(0, katli.find(kelimeler[0]) - genislik // 3)
                parca = ("…" if i else "") + " ".join(paragraf.split())[i:i + genislik] + "…"
            out.append({"bolum": (max(bas, 0) // sayfa_boyu) + 1, "metin": parca})
            if len(out) >= en_cok:
                break
    return out


def sayfa_boyu(deger: Any, varsayilan: int = 8000) -> int:
    try:
        n = int(deger)
    except (TypeError, ValueError):
        n = varsayilan
    return max(1000, min(n, 20000))


def iso_tarih(deger: str) -> Optional[Tuple[int, int, int]]:
    """``2026-12-04`` or ``04.12.2026`` → (2026, 12, 4); anything else None."""
    deger = (deger or "").strip()
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", deger)
    if m:
        return int(m.group(1)), int(m.group(2)), int(m.group(3))
    m = re.match(r"^(\d{1,2})[./](\d{1,2})[./](\d{4})", deger)
    if m:
        return int(m.group(3)), int(m.group(2)), int(m.group(1))
    return None


__all__ = ["DILLER", "DAYANAK_5894", "UYARILAR", "uyari", "dil_uyarisi", "uyari_alanlari", "okunamadi", "izinli",
           "belge_icinde_ara", "sayfa_boyu", "iso_tarih"]
