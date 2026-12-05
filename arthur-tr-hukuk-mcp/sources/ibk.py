"""İçtihadı birleştirme kararları dizini (Yargıtay ve Danıştay), Resmî Gazete'den.

İçtihadı birleştirme kararları Resmî Gazete'de yayımlanır ve yayımla bağlayıcı olur. This source is a local
index built only from the Gazette: the crawl reads the daily fihrist (``resmi_gazete._kalemler``), keeps the
items ``resmi_gazete.ibk_alanlari`` recognises (court, board, E and K as the title prints them), downloads the
decision's own page and indexes it with the RG citation. A decision the fihrist does not show is not in the
index and is never filled in from anywhere else.

Live, the same filter is ``resmi_gazete_tara(tur="ibk")`` / ``resmi_gazete_fihrist(tur="ibk")``.

Which days a run reads (``tarama_gunleri``): the last two weeks, plus one window of the past chosen from the
run's ISO week and weekday, so consecutive scheduled runs walk the archive window by window without keeping
state; ``crawl.py --source ibk --days A:B`` reads any range by hand.
"""

from __future__ import annotations

import datetime
import re
from typing import Any, Dict, List, Optional, Sequence

from net import HttpError, decode
from textx import html_to_text, paginate, pdf_to_text
from sources import Source, resmi_gazete as rg
from sources.kurum_ortak import erisilemez, gecersiz, istemci

KURUM = "Resmî Gazete (içtihadı birleştirme kararları)"
# The fihrist archive the crawl walks back to; the window count follows from it.
ARSIV_BASI = datetime.date(2000, 1, 1)
SON_GUNLER = 14
PENCERE = 120

_http = istemci(rg.BASE, ("www.resmigazete.gov.tr", "resmigazete.gov.tr"), accept="text/html,application/pdf,*/*",
                timeout=90.0)
_KIMLIK = re.compile(r"^(?:ibk:)?(\d{8})-(\d{1,3})$")
_DOSYA = re.compile(r"/eskiler/\d{4}/\d{2}/(\d{8})-(\d{1,3})\.(?:htm|html|pdf)$", re.I)


def tarama_gunleri(bugun: datetime.date, son: int = SON_GUNLER, pencere: int = PENCERE) -> List[str]:
    """The days one scheduled run reads: the last ``son`` days and one ``pencere``-day window of the archive.

    The windows sit on a fixed grid from ``ARSIV_BASI``; the run's sequence number (two runs a week: ISO week
    times two, plus one from Thursday on) picks one, newest first, so consecutive runs read adjacent windows."""
    gunler = [bugun - datetime.timedelta(days=i) for i in range(son)]
    if pencere <= 0:
        return sorted(g.isoformat() for g in gunler)
    ust = bugun - datetime.timedelta(days=son)
    adet = max(1, (ust - ARSIV_BASI).days // pencere + 1)
    yil, hafta, gun = bugun.isocalendar()
    sira = (yil * 53 + hafta) * 2 + (1 if gun >= 4 else 0)
    bas = ARSIV_BASI + datetime.timedelta(days=(adet - 1 - sira % adet) * pencere)
    gunler += [bas + datetime.timedelta(days=i) for i in range(pencere) if bas + datetime.timedelta(days=i) < ust]
    return sorted({g.isoformat() for g in gunler if g >= ARSIV_BASI})


def _gun_url(gun: datetime.date) -> str:
    return rg._day_url(gun)


def gun_kalemleri(html: str, url: str) -> Dict[str, Any]:
    """İBK items of one day's fihrist with their citation (number of the issue from the page itself)."""
    govde = re.sub(r"<script.*?</script>", "", html, flags=re.S)
    m = re.search(r"Tarihli ve (\d+) Sayılı", govde)
    sayi = m.group(1) if m else ""
    gun = re.search(r"/(\d{4})(\d{2})(\d{2})\.htm", url)
    tarih = "%s.%s.%s" % (gun.group(3), gun.group(2), gun.group(1)) if gun else ""
    rg_kunye = "RG %s, S. %s" % (tarih, sayi) if sayi else "RG %s" % tarih
    kalemler = []
    for i in rg._kalemler(govde, url):
        alan = rg.ibk_alanlari(i)
        if not alan:
            continue
        d = _DOSYA.search(i.get("url") or "")
        kalemler.append(dict(i, **alan, rg_tarih=tarih, rg_sayi=sayi, citation=rg.ibk_kunyesi(alan, rg_kunye),
                             id="%s-%s" % (d.group(1), d.group(2)) if d else ""))
    return {"tarih": tarih, "sayi": sayi, "kalemler": kalemler}


def _belge(url: str) -> Any:
    try:
        govde, basliklar, _ = _http.get(url)
    except HttpError as exc:
        return erisilemez(KURUM, exc, url)
    if url.lower().endswith(".pdf") or govde.startswith(b"%PDF"):
        metin = pdf_to_text(govde)[0]
    else:
        metin = html_to_text(decode(govde, basliklar))
    if len(metin.strip()) < 200:
        return {"error": "Resmî Gazete sayfasından metin çıkmadı.", "error_code": "UPSTREAM_FORMAT",
                "unavailable": True, "source_url": url}
    return metin


def get(args: Dict[str, Any]) -> Dict[str, Any]:
    """An İBK decision read live from its Gazette page (the index copy comes first in kurum_karari_getir)."""
    kimlik = str(args.get("id") or args.get("ref") or "").strip()
    m = _KIMLIK.match(kimlik)
    if not m:
        return gecersiz("id, kurum_karari_ara(kurum='ibk') sonucundaki kimliktir (ör. ibk:20250115-3).")
    gun, sira = m.group(1), m.group(2)
    url = "%s/eskiler/%s/%s/%s-%s.htm" % (rg.BASE, gun[:4], gun[4:6], gun, sira)
    metin = _belge(url)
    if isinstance(metin, dict):
        return metin
    out = paginate(metin, args.get("page") or 1, int(args.get("page_chars") or 8000))
    out.update({"id": "ibk:%s-%s" % (gun, sira), "source_url": url,
                "note": "Künye için resmi_gazete_fihrist(date='%s-%s-%s', tur='ibk')." % (gun[:4], gun[4:6], gun[6:])})
    return out


def crawl(index, days: Optional[Sequence[str]] = None, log=print, **_: Any) -> Dict[str, Any]:
    bugun = datetime.date.today()
    gunler = list(days) if days else [(bugun - datetime.timedelta(days=i)).isoformat() for i in range(SON_GUNLER)]
    yeni = okunan = bos = 0
    son_hata: Optional[HttpError] = None
    for g in gunler:
        gun = datetime.date.fromisoformat(g)
        url = _gun_url(gun)
        try:
            html = _http.get_text(url)
        except HttpError as exc:
            if exc.status == 404:
                bos += 1
                continue
            son_hata = exc
            log("ibk: %s fihrist okunamadı: %s" % (g, exc))
            continue
        okunan += 1
        for k in gun_kalemleri(html, url)["kalemler"]:
            if not k["id"]:
                log("ibk: %s kalemin adresi beklenen biçimde değil: %s" % (g, k.get("url")))
                continue
            ref = "ibk:" + k["id"]
            if getattr(index, "exists", lambda r: False)(ref):
                continue
            metin = _belge(k["url"])
            if isinstance(metin, dict):
                log("ibk: %s metin okunamadı: %s" % (ref, metin.get("error")))
                continue
            index.upsert({"ref": ref, "url": k["url"], "lang": "tr",
                          "date": "%s-%s-%s" % (k["rg_tarih"][6:], k["rg_tarih"][3:5], k["rg_tarih"][:2]),
                          "status": "ibk", "court": k.get("mahkeme") or "",
                          "title": k["title"][:300], "body": metin, "citation": k["citation"],
                          "meta": {"kurum": "ibk", "metin": "rg", "mahkeme": k.get("mahkeme", ""),
                                   "kurul": k.get("kurul", ""), "esas_no": k.get("esas_no", ""),
                                   "karar_no": k.get("karar_no", ""), "rg_tarih": k["rg_tarih"],
                                   "rg_sayi": k["rg_sayi"]}})
            yeni += 1
    if not okunan and son_hata is not None:
        raise son_hata
    return {"indexed": yeni, "okunan_sayfa": okunan, "yayim_yok": bos, "gun": len(gunler)}


GET_SCHEMA = {"type": "object", "properties": {
    "id": {"type": "string", "description": "kurum_karari_ara(kurum='ibk') sonucundaki ref (ibk:<yyyymmdd>-<sıra>)"},
    "page": {"type": "integer", "default": 1}, "page_chars": {"type": "integer", "default": 8000}},
    "required": ["id"]}

SOURCE = Source(
    key="ibk", label="İçtihadı birleştirme kararları (Yargıtay ve Danıştay), Resmî Gazete dizini", kind="kurum",
    notes="Yerel indeks. Yalnız Resmî Gazete'de yayımlanmış İBK kararları: fihristten süzülür, metin RG sayfasından, "
          "künye fihristteki başlıkla ve RG tarih ve sayısıyla. Dizin tarama ilerledikçe geriye doğru dolar; dizinde "
          "olmaması kararın olmadığı demek değildir: resmi_gazete_tara(tur='ibk', date_from, date_to) canlı bakar.",
    get=get, crawl=crawl, live=False, get_schema=GET_SCHEMA, homepage=rg.BASE + "/",
)

__all__ = ["SOURCE", "tarama_gunleri", "gun_kalemleri"]
