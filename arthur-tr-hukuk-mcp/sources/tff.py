"""TFF Tahkim Kurulu, PFDK and AFDK: decisions of three Turkish Football Federation boards (tff.org), live only.

Each board has a list page that shows only its latest meetings (Tahkim and AFDK 20, PFDK 40; no paging, no
counter): ``/default.aspx?pageID=<list>``. A row is a table ``class="marginB mhsiTable"`` whose links go to the
meeting page ``/default.aspx?pageID=<detail>&ftxtID=<id>``: the title ("Tahkim Kurulu Kararları - 04.12.2026"), the
date and a summary sentence that carries the meeting number ("(66) sayılı toplantısında", "27 sayılı"). The meeting
page holds every decision of the meeting inside ``<div class="haberDetailsFont">``, numbered "1. E.2026/449 –
K.2026/938" (Tahkim) or "1- ..." (PFDK, AFDK); the page continues with "Diğer Haberler", which is cut off.

Live and without an index (A72): a search reads the list page once; a get reads one meeting page once and, with a
``query``, returns only the decisions of that meeting that hold it. Nothing is cached: names in the decisions are
shown live only. The page is windows-1254; ``net.decode`` reads the charset from the header.

Citation from the record: ``TFF Tahkim Kurulu, 04.12.2026 tarihli 66 sayılı toplantı, E.2026/449, K.2026/938``.
"""

from __future__ import annotations

import html as _html
import re
import urllib.parse
from typing import Any, Dict, List, Optional

from sources import Source
from sources import spor_ortak as so
from sources.kurum_ortak import HttpError, erisilemez, gecersiz, istemci, kunye, liste_suz, sayi, yapi_degisti
from textx import html_to_text, paginate, tr_fold

BASE = "https://www.tff.org"
HOST = "www.tff.org"
_http = istemci(BASE, [HOST])

NITELIK = "devlet kaynağı değil, federasyon kurulu (Türkiye Futbol Federasyonu)"

# board key → list page, meeting page, name, the word its meeting titles start with, finality warning, list size.
KURULLAR: Dict[str, Dict[str, Any]] = {
    "tff_tahkim": {"liste": 445, "detay": 247, "ad": "TFF Tahkim Kurulu", "baslik": "Tahkim Kurulu",
                   "kesinlik": "S3", "pencere": 20},
    "tff_pfdk": {"liste": 238, "detay": 246, "ad": "TFF Profesyonel Futbol Disiplin Kurulu (PFDK)",
                 "baslik": "PFDK", "kesinlik": "S2", "pencere": 40},
    "tff_afdk": {"liste": 623, "detay": 1272, "ad": "TFF Amatör Futbol Disiplin Kurulu (AFDK)",
                 "baslik": "AFDK", "kesinlik": "S2", "pencere": 20},
}

_SATIR_AYIR = re.compile(r'class="marginB mhsiTable"', re.I)
_LINK = re.compile(r"""href=['"]/?default\.aspx\?pageID=(\d+)&(?:amp;)?ftxtID=(\d+)['"]""", re.I)
_BASLIK = re.compile(r'class="[^"]*\byaziTre\b[^"]*"[^>]*>\s*<a[^>]*>(.*?)</a>', re.S | re.I)
_TARIH = re.compile(r'class="griTxt[^"]*"[^>]*>\s*([0-9]{1,2}\.[0-9]{1,2}\.[0-9]{4})\s*<', re.S | re.I)
_OZET = re.compile(r'<div class="siyah"[^>]*>\s*<a[^>]*>(.*?)</a>', re.S | re.I)
_TOPLANTI = re.compile(r"\(?(\d{1,4})\)?\s*say[ıi]l[ıi]\s+toplant", re.I)
_DETAY_BASLIK = re.compile(r'class="[^"]*\bdetayBaslik\b[^"]*"[^>]*>(.*?)</span>', re.S | re.I)
_GOVDE = '<div class="haberDetailsFont">'
_GOVDE_SONU = re.compile(r"Di(?:ğ|&#287;|&gbreve;)er Haberler|</article>", re.I)
_MADDE = re.compile(r"(?m)^[ \t]*(\d{1,3})[ \t]*[.\-][ \t]+")
_ESAS_KARAR = re.compile(r"E\.?\s*(\d{4}/\d{1,6})\s*\S{0,3}\s*K\.?\s*(\d{4}/\d{1,6})")
_KIMLIK = re.compile(r"^\d{1,9}$")
_TR_TARIH = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4})")


def _temiz(parca: str) -> str:
    return " ".join(_html.unescape(re.sub(r"<[^>]+>", " ", parca or "")).split())


def _tarih(metin: str) -> str:
    m = _TR_TARIH.search(metin or "")
    return "%02d.%02d.%s" % (int(m.group(1)), int(m.group(2)), m.group(3)) if m else ""


def liste_adresi(kurul: Dict[str, Any]) -> str:
    return "%s/default.aspx?pageID=%d" % (BASE, kurul["liste"])


def karar_adresi(kurul: Dict[str, Any], kimlik: str) -> str:
    return "%s/default.aspx?pageID=%d&ftxtID=%s" % (BASE, kurul["detay"], kimlik)


def _toplanti_kunyesi(kurul: Dict[str, Any], tarih: str, no: str) -> str:
    return kunye(kurul["ad"], tarih and "%s tarihli" % tarih, no and "%s sayılı toplantı" % no)


def liste_cozumle(kurul: Dict[str, Any], sayfa: str) -> List[Dict[str, Any]]:
    """Meeting rows of a list page, in the page's order (newest first). Only links to this board's meeting page."""
    out: List[Dict[str, Any]] = []
    gorulen = set()
    for parca in _SATIR_AYIR.split(sayfa)[1:]:
        link = _LINK.search(parca)
        if not link or int(link.group(1)) != kurul["detay"]:
            continue
        kimlik = link.group(2)
        if kimlik in gorulen:
            continue
        gorulen.add(kimlik)
        b = _BASLIK.search(parca)
        baslik = _temiz(b.group(1)) if b else ""
        t = _TARIH.search(parca)
        o = _OZET.search(parca)
        ozet = _temiz(o.group(1)) if o else ""
        # The title carries the meeting date ("PFDK Kararları - 26.11.2026"); the grey date is the publication day.
        yayim = _tarih(t.group(1) if t else "")
        tarih = _tarih(baslik) or yayim
        n = _TOPLANTI.search(ozet)
        no = n.group(1) if n else ""
        out.append({"id": kimlik, "baslik": baslik, "tarih": tarih, "yayim_tarihi": yayim, "toplanti_no": no,
                    "ozet": ozet,
                    "source_url": karar_adresi(kurul, kimlik), "citation": _toplanti_kunyesi(kurul, tarih, no),
                    "nitelik": NITELIK})
    return out


def _uyarilar(kurul: Dict[str, Any], adres: str, liste_sayisi: Optional[int] = None) -> Dict[str, Any]:
    liste = [so.uyari("S1", adres=adres), so.uyari(kurul["kesinlik"])]
    if liste_sayisi is not None:
        liste.append(so.uyari("S9", adet=liste_sayisi, adres=liste_adresi(kurul)))
    return so.uyari_alanlari(liste)


def _ara(kurum: str, args: Dict[str, Any]) -> Dict[str, Any]:
    kurul = KURULLAR[kurum]
    q = str(args.get("query") or "").strip()
    no = str(args.get("toplanti_no") or "").strip()
    bas, son = so.iso_tarih(str(args.get("date_from") or "")), so.iso_tarih(str(args.get("date_to") or ""))
    if (args.get("date_from") and not bas) or (args.get("date_to") and not son):
        return gecersiz("date_from ve date_to YYYY-AA-GG biçiminde olmalı (ör. 2026-12-01).")
    url = liste_adresi(kurul)
    try:
        sayfa = _http.get_text("/default.aspx", params=[("pageID", str(kurul["liste"]))])
    except HttpError as exc:
        return so.okunamadi(erisilemez(kurul["ad"], exc, url), url)
    satirlar = liste_cozumle(kurul, sayfa)
    if not satirlar:
        return so.okunamadi(yapi_degisti(kurul["ad"], url), url)
    secilen = satirlar
    if no:
        secilen = [s for s in secilen if s["toplanti_no"] == no.lstrip("0")]
    if bas or son:
        secilen = [s for s in secilen if so.iso_tarih(s["tarih"])
                   and (not bas or so.iso_tarih(s["tarih"]) >= bas)
                   and (not son or so.iso_tarih(s["tarih"]) <= son)]
    out: Dict[str, Any] = {"query": q, "kurum_adi": kurul["ad"], "nitelik": NITELIK, "source_url": url,
                           "listede": len(satirlar), "dayanak_cagrisi": dict(so.DAYANAK_5894)}
    sonraki = ("Kişi, kulüp ya da esas numarasıyla arama toplantının kararları içinde yapılır: en yakın tarihli "
               "toplantıyı kurum_karari_getir(kurum='%s', id=<id>, query=<ifade>) ile açın; listedeki bütün "
               "toplantıları tek tek açmayın." % kurum)
    if q:
        eslesen = liste_suz(secilen, q, ("baslik", "ozet", "tarih", "toplanti_no"))
        if eslesen:
            secilen = eslesen
        else:
            out["sorgu_listede_yok"] = True
            out["not_listede"] = ("Sorgu toplantı başlıklarında geçmiyor; liste toplantı başlığı, tarih ve sayısını "
                                  "taşır, karar metnini taşımaz. Aşağıdaki toplantılar listenin tamamıdır.")
    out["results"] = secilen[:sayi(args.get("limit"), 40, 1, 40)]
    out["total"] = len(secilen)
    out["note"] = sonraki
    out.update(_uyarilar(kurul, url, len(satirlar)))
    return out


def _kimlik(kurul: Dict[str, Any], deger: Any) -> Optional[str]:
    """A meeting id from ``id``: the number, or the meeting address on tff.org with this board's page id."""
    deger = str(deger or "").strip()
    if _KIMLIK.match(deger):
        return deger
    if so.izinli(deger, HOST, ("/default.aspx", "/Default.aspx")):
        p = urllib.parse.parse_qs(urllib.parse.urlsplit(deger).query)
        sayfa = (p.get("pageID") or p.get("pageid") or [""])[0]
        kimlik = (p.get("ftxtID") or p.get("ftxtid") or [""])[0]
        if sayfa == str(kurul["detay"]) and _KIMLIK.match(kimlik):
            return kimlik
    return None


def kararlari_bol(metin: str) -> List[Dict[str, Any]]:
    """The numbered decisions of a meeting text. A number counts only when it follows the previous one (1, 2, 3 …),
    so a line that starts with an article number ("5. maddesi") is not taken for a new decision."""
    konumlar = []
    beklenen = 1
    for m in _MADDE.finditer(metin):
        if int(m.group(1)) == beklenen:
            konumlar.append((beklenen, m.start(), m.end()))
            beklenen += 1
    out = []
    for i, (sira, bas, govde_bas) in enumerate(konumlar):
        son = konumlar[i + 1][1] if i + 1 < len(konumlar) else len(metin)
        govde = metin[govde_bas:son].strip()
        govde = re.split(r"\n\s*Karar verilmiştir\.", govde)[0].strip()
        kayit: Dict[str, Any] = {"sira": str(sira), "metin": govde}
        ek = _ESAS_KARAR.search(govde[:80])
        if ek:
            kayit["esas_no"], kayit["karar_no"] = ek.group(1), ek.group(2)
        out.append(kayit)
    return out


def _getir(kurum: str, args: Dict[str, Any]) -> Dict[str, Any]:
    kurul = KURULLAR[kurum]
    kimlik = _kimlik(kurul, args.get("id"))
    if not kimlik:
        return gecersiz("id, kurum_karari_ara sonucundaki toplantı kimliğidir (ör. 52107) ya da %s toplantı "
                        "sayfasının adresi (pageID=%d)." % (kurul["ad"], kurul["detay"]))
    url = karar_adresi(kurul, kimlik)
    try:
        sayfa = _http.get_text("/default.aspx", params=[("pageID", str(kurul["detay"])), ("ftxtID", kimlik)])
    except HttpError as exc:
        if exc.status == 404:
            return {"error": "%s sayfasında %s kimlikli toplantı yok." % (kurul["ad"], kimlik),
                    "error_code": "NOT_FOUND", "retry": False, "source_url": url}
        return so.okunamadi(erisilemez(kurul["ad"], exc, url), url)
    bas = sayfa.find(_GOVDE)
    db = _DETAY_BASLIK.search(sayfa)
    baslik = _temiz(db.group(1)) if db else ""
    if bas < 0 or not baslik:
        return so.okunamadi(yapi_degisti(kurul["ad"], url), url)
    if not tr_fold(baslik).startswith(tr_fold(kurul["baslik"])):
        return {"error": "%s kimlikli sayfa bir %s toplantısı değil (başlık: %s)." % (kimlik, kurul["ad"], baslik[:120]),
                "error_code": "NOT_FOUND", "retry": False, "source_url": url}
    son = _GOVDE_SONU.search(sayfa, bas)
    metin = html_to_text(sayfa[bas:son.start() if son else len(sayfa)]).strip()
    ilk = metin.split("\n", 1)[0]
    tarih = _tarih(baslik) or _tarih(ilk)
    n = _TOPLANTI.search(ilk)
    no = n.group(1) if n else ""
    toplanti_kunyesi = _toplanti_kunyesi(kurul, tarih, no)
    kararlar = kararlari_bol(metin)
    for k in kararlar:
        k["citation"] = kunye(toplanti_kunyesi, k.get("esas_no") and "E.%s" % k["esas_no"],
                              k.get("karar_no") and "K.%s" % k["karar_no"],
                              not k.get("esas_no") and "%s numaralı karar" % k["sira"])
    boy = so.sayfa_boyu(args.get("page_chars"))
    q = str(args.get("query") or "").strip()
    if q:
        eslesen = [k for k in kararlar if all(w in tr_fold(k["metin"]) for w in
                                              (tr_fold(x) for x in q.split() if x.strip()))]
        out: Dict[str, Any] = {"query": q, "kararlar": eslesen[:20], "eslesen": len(eslesen),
                               "karar_sayisi": len(kararlar)}
        if not eslesen:
            out["not_eslesme"] = ("Bu toplantının %d kararında sorgu geçmiyor. Başka bir toplantıya bakın; bulunamaması "
                                  "kararın olmadığını göstermez." % len(kararlar))
    else:
        out = paginate(metin, args.get("page") or 1, boy)
        out["karar_sayisi"] = len(kararlar)
    out.update({"id": kimlik, "baslik": baslik, "tarih": tarih, "toplanti_no": no, "kurum_adi": kurul["ad"],
                "nitelik": NITELIK, "citation": toplanti_kunyesi, "source_url": url,
                "dayanak_cagrisi": dict(so.DAYANAK_5894)})
    out.update(_uyarilar(kurul, url))
    return out


SEARCH_SCHEMA = {"type": "object", "properties": {
    "query": {"type": "string", "description": "Toplantı başlığı, tarih ya da sayı (liste karar metnini taşımaz)"},
    "toplanti_no": {"type": "string", "description": "Toplantı sayısı (ör. 66)"},
    "date_from": {"type": "string", "description": "YYYY-AA-GG"},
    "date_to": {"type": "string", "description": "YYYY-AA-GG"}}}
GET_SCHEMA = {"type": "object", "properties": {
    "id": {"type": "string", "description": "Toplantı kimliği (kurum_karari_ara sonucundan) ya da toplantı sayfası adresi"},
    "query": {"type": "string", "description": "Toplantının kararları içinde arama (kişi, kulüp, esas no)"},
    "page": {"type": "integer", "default": 1}, "page_chars": {"type": "integer", "default": 8000}},
    "required": ["id"]}


def _kaynak(kurum: str, label: str, notes: str) -> Source:
    kurul = KURULLAR[kurum]
    return Source(key=kurum, label=label, kind="kurum", notes=notes,
                  search=lambda a, k=kurum: _ara(k, a), get=lambda a, k=kurum: _getir(k, a),
                  search_schema=SEARCH_SCHEMA, get_schema=GET_SCHEMA, homepage=liste_adresi(kurul), nitelik=NITELIK)


_ORTAK_NOT = (" Canlı, dizinsiz: liste sayfası yalnız son toplantıları gösterir; kişi, kulüp ya da esas no ile arama "
              "kurum_karari_getir(id, query) ile toplantının kararları içinde yapılır. Devlet kaynağı değil, "
              "federasyon kurulu; her sonuçta kesinlik notu ve 5894 m. 5 ile m. 6 için tr_mevzuat_madde_getir çağrısı.")

SOURCES = [
    _kaynak("tff_tahkim", "TFF Tahkim Kurulu: Türkiye Futbol Federasyonu'nun en üst hukuk kurulu kararları",
            "Futbolda ilk derece kurul kararlarına (disiplin, uyuşmazlık, lisans, etik) itirazlarda verilen kararlar; "
            "toplantı başına numaralı karar maddeleri, esas ve karar numarasıyla." + _ORTAK_NOT),
    _kaynak("tff_pfdk", "TFF PFDK: Profesyonel Futbol Disiplin Kurulu kararları",
            "Profesyonel liglerde kulüp, futbolcu ve yönetici disiplin cezaları; toplantı başına numaralı kararlar."
            + _ORTAK_NOT),
    _kaynak("tff_afdk", "TFF AFDK: Amatör Futbol Disiplin Kurulu kararları",
            "Amatör liglerde ve hakem, gözlemci hakkında disiplin kararları; toplantı başına numaralı kararlar."
            + _ORTAK_NOT),
]
