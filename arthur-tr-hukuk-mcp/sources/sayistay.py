"""Sayıştay Temyiz Kurulu kararları (sayistay.gov.tr).

The appeals page ``/KararlarTemyiz`` is a form with a request token; its table asks
``/KararlarTemyiz/DataTablesList`` (POST, DataTables fields plus the form's own fields and the token, with
the cookie the page set) and gets JSON: per decision the record id, the minutes date, the chamber whose
judgment was appealed and a passage around the searched words. ``KararlarTemyizAra.TEMYIZKARAR``
searches the decision text, ``ILAMDAIRESI`` (1 to 8) the chamber, ``YILI`` the audit year, ``DOSYANO``
and ``TEMYIZTUTANAKNO`` the file and minutes numbers. The adapter goes through exactly that flow: it
reads the page, takes the token and the cookie the page gives, and sends the form as the page does.
A decision is ``/KararlarTemyiz/Detay/<id>/``: labelled fields (Kamu İdaresi, Yılı, Daire, Dosya No,
Tutanak No, Tutanak Tarihi, Konu) and the text in ``<div id="metin">``.

Removed on 2026-09-06 when every DataTables POST answered 418; on 2026-12-05 the same flow answers from
the workstation and from a GitHub machine abroad. If 418 comes back, the tool reports it as unavailable.

Citation from the record: ``Sayıştay Temyiz Kurulu, 20.05.2026 tarihli ve 59354 sayılı tutanak (7. Daire,
Dosya No: 55299, Yılı: 2023)``. The list has no minutes number, so a search result's citation stops at
the date and the chamber.
"""

from __future__ import annotations

import html as _html
import json
import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from textx import excerpt, html_to_text, paginate
from sources import Source
from sources.kurum_ortak import HttpError, erisilemez, gecersiz, istemci, kunye, sayi, yapi_degisti

BASE = "https://www.sayistay.gov.tr"
SAYFA = "/KararlarTemyiz"
LISTE = "/KararlarTemyiz/DataTablesList"
DETAY = "/KararlarTemyiz/Detay/"
_http = istemci(BASE)

_JETON = re.compile(r'name="__RequestVerificationToken"\s+type="hidden"\s+value="([^"]+)"')
_ALAN = re.compile(r'<div class="col-3">\s*([^<]+?)\s*</div>\s*<div class="col-9">\s*([^<]*?)\s*</div>', re.S)
_METIN = re.compile(r'<div[^>]*id="metin"[^>]*>(.*?)</div>\s*<hr', re.S)
# The token and its cookie are kept for a while: one page read serves several searches.
_JETON_OMRU_SN = 600
_jeton: Dict[str, Any] = {"deger": "", "zaman": 0.0}
_kilit = threading.Lock()
_ETIKET = {"Kamu İdaresi": "kamu_idaresi", "Yılı": "yili", "Daire": "daire", "Dosya No": "dosya_no",
           "Tutanak No": "tutanak_no", "Tutanak Tarihi": "tutanak_tarihi", "Konu": "konu"}


def _jeton_al(yenile: bool = False) -> str:
    with _kilit:
        if yenile or not _jeton["deger"] or time.time() - _jeton["zaman"] > _JETON_OMRU_SN:
            m = _JETON.search(_http.get_text(SAYFA))
            if not m:
                raise ValueError("form jetonu yok")
            _jeton.update(deger=m.group(1), zaman=time.time())
        return _jeton["deger"]


def _form(args: Dict[str, Any], jeton: str, baslangic: int, uzunluk: int) -> List[Tuple[str, str]]:
    alanlar = ["TEMYIZTUTANAKTARIHI", "TEMYIZTUTANAKTARIHI", "ILAMDAIRESI", "TEMYIZKARAR", ""]
    form: List[Tuple[str, str]] = [("draw", "1")]
    for i, ad in enumerate(alanlar):
        form += [("columns[%d][data]" % i, ad), ("columns[%d][name]" % i, ""),
                 ("columns[%d][searchable]" % i, "true"), ("columns[%d][orderable]" % i, "false" if i in (0, 3, 4) else "true"),
                 ("columns[%d][search][value]" % i, ""), ("columns[%d][search][regex]" % i, "false")]
    form += [("order[0][column]", "1"), ("order[0][dir]", "desc"), ("start", str(baslangic)),
             ("length", str(uzunluk)), ("search[value]", ""), ("search[regex]", "false"),
             ("KararlarTemyizAra.ILAMNO", ""), ("KararlarTemyizAra.DOSYANO", str(args.get("dosya_no") or "")),
             ("KararlarTemyizAra.TEMYIZTUTANAKNO", str(args.get("tutanak_no") or "")),
             ("KararlarTemyizAra.TEMYIZKARAR", (args.get("query") or "").strip()),
             ("KararlarTemyizAra.ILAMDAIRESI", str(args.get("daire") or "")),
             ("KararlarTemyizAra.YILI", str(args.get("year") or "")),
             ("__RequestVerificationToken", jeton)]
    return form


def _kunye_liste(tarih: str, daire: Any) -> str:
    return kunye("Sayıştay Temyiz Kurulu", tarih and "%s tarihli karar" % tarih,
                 daire and "%s. Daire ilamı üzerine" % daire)


def search(args: Dict[str, Any]) -> Dict[str, Any]:
    q = (args.get("query") or "").strip()
    limit = sayi(args.get("limit") or args.get("page_size"), 20)
    sayfa = sayi(args.get("page"), 1, en_cok=2000)
    for alan in ("daire", "year", "dosya_no", "tutanak_no"):
        if args.get(alan) not in (None, "") and not str(args[alan]).isdigit():
            return gecersiz("%s rakam olmalı." % alan)
    if args.get("daire") and not 1 <= int(args["daire"]) <= 8:
        return gecersiz("daire 1 ile 8 arasında olmalı.")
    url = BASE + SAYFA
    veri: Optional[Dict[str, Any]] = None
    try:
        for deneme in (0, 1):
            jeton = _jeton_al(yenile=bool(deneme))
            try:
                metin, _, _ = _http.post_form(LISTE, _form(args, jeton, (sayfa - 1) * limit, limit),
                                              headers={"X-Requested-With": "XMLHttpRequest", "Referer": url,
                                                       "Accept": "application/json, text/javascript, */*"})
            except HttpError as exc:
                if exc.status == 400 and not deneme:   # token expired: read the page once more
                    continue
                raise
            veri = json.loads(metin)
            break
    except HttpError as exc:
        return erisilemez("Sayıştay", exc, url)
    except ValueError:
        return yapi_degisti("Sayıştay", url)
    if not isinstance(veri, dict) or not isinstance(veri.get("data"), list):
        return yapi_degisti("Sayıştay", url)
    sonuclar = []
    for r in veri["data"]:
        kimlik = str(r.get("Id") or "")
        if not kimlik:
            continue
        tarih, daire = str(r.get("TEMYIZTUTANAKTARIHI") or ""), r.get("ILAMDAIRESI") or ""
        sonuclar.append({"id": kimlik, "tutanak_tarihi": tarih, "daire": daire,
                         "excerpt": re.sub(r"\s+", " ", _html.unescape(str(r.get("TEMYIZKARAR") or ""))).strip(),
                         "source_url": "%s%s%s/" % (BASE, DETAY, kimlik), "citation": _kunye_liste(tarih, daire)})
    return {"query": q, "total": int(veri.get("recordsFiltered") or 0), "page": sayfa, "results": sonuclar,
            "source_url": url,
            "note": "query karar metninde aranır (kurumun kendi süzgeci); en yeni tutanak önce. Listede tutanak "
                    "numarası yok: tam künye ve metin kurum_karari_getir(kurum='sayistay', id=id) ile gelir."}


def _ayristir(html: str) -> Optional[Dict[str, str]]:
    m = _METIN.search(html)
    if not m:
        return None
    alan = {}
    for etiket, deger in _ALAN.findall(html):
        anahtar = _ETIKET.get(_html.unescape(etiket).strip())
        if anahtar and anahtar not in alan:
            alan[anahtar] = _html.unescape(deger).strip()
    alan["text"] = html_to_text(m.group(1)).strip()
    return alan


def get(args: Dict[str, Any]) -> Dict[str, Any]:
    kimlik = str(args.get("id") or "").strip().rstrip("/")
    if kimlik.startswith(BASE + DETAY):
        kimlik = kimlik[len(BASE + DETAY):].split("/")[0]
    if not kimlik.isdigit() or len(kimlik) > 8:
        return gecersiz("id, kurum_karari_ara sonucundaki kayıt kimliğidir (ör. 32630).")
    url = "%s%s%s/" % (BASE, DETAY, kimlik)
    try:
        html = _http.get_text("%s%s/" % (DETAY, kimlik))
    except HttpError as exc:
        return erisilemez("Sayıştay", exc, url)
    alan = _ayristir(html)
    if not alan or not alan["text"]:
        return yapi_degisti("Sayıştay", url)
    out = paginate(alan.pop("text"), args.get("page") or 1, int(args.get("page_chars") or 8000))
    out.update({"id": kimlik, "source_url": url, **alan, "citation": _kunye_detay(alan)})
    return out


def _kunye_detay(alan: Dict[str, str]) -> str:
    tarih, no = alan.get("tutanak_tarihi", ""), alan.get("tutanak_no", "")
    if tarih and no:
        tutanak = "%s tarihli ve %s sayılı tutanak" % (tarih, no)
    else:
        tutanak = (tarih and "%s tarihli tutanak" % tarih) or (no and "%s sayılı tutanak" % no)
    ek = kunye(alan.get("daire") and "%s. Daire" % alan["daire"],
               alan.get("dosya_no") and "Dosya No: %s" % alan["dosya_no"],
               alan.get("yili") and "Yılı: %s" % alan["yili"])
    return kunye("Sayıştay Temyiz Kurulu", tutanak) + (" (%s)" % ek if ek else "")


SEARCH_SCHEMA = {"type": "object", "properties": {
    "query": {"type": "string", "description": "Karar metninde aranır"},
    "daire": {"type": "integer", "minimum": 1, "maximum": 8, "description": "İlamı veren daire"},
    "year": {"type": "integer", "description": "Denetim (hesap) yılı"},
    "dosya_no": {"type": "integer"}, "tutanak_no": {"type": "integer"},
    "page": {"type": "integer", "default": 1}, "limit": {"type": "integer", "default": 20, "maximum": 50}}}
GET_SCHEMA = {"type": "object", "properties": {
    "id": {"type": "string", "description": "Kayıt kimliği (kurum_karari_ara sonucundan) ya da tam adresi"},
    "page": {"type": "integer", "default": 1}, "page_chars": {"type": "integer", "default": 8000}},
    "required": ["id"]}

SOURCE = Source(
    key="sayistay", label="Sayıştay: Temyiz Kurulu kararları", kind="kurum",
    notes="Canlı. Daire ilamlarına karşı temyiz kararları: kamu zararı, ihale, harcırah, belediye harcamaları. "
          "Arama karar metninde; liste tutanak numarası vermez, künye getir ile tamamlanır. Daire ve Genel "
          "Kurul kararları bu araçta yok.",
    search=search, get=get, search_schema=SEARCH_SCHEMA, get_schema=GET_SCHEMA, homepage=BASE + SAYFA,
)
