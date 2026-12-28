#!/usr/bin/env python3
"""arthur-tr-hukuk-mcp (eski adı ArthurLegalTR) — Türk hukuku MCP sunucusu: içtihat, mevzuat, düzenleyici kurum
kararları ve semantik arama tek uçta.

    python server.py                                  # stdio (Claude Desktop, Claude Code)
    python server.py --transport http --port 8080     # http://127.0.0.1:8080/mcp

Why this exists
---------------
Turkish public law lives on seventeen different websites with seventeen
different ideas of what an API is. Said Sürücü's yargi-mcp / mevzuat-mcp
(MIT) proved the upstream endpoints; this server takes that knowledge, drops
the framework and the paid search keys (Brave, Tavily, OpenRouter), adds the
sector regulators the energy / finance practice actually cites — EPDK, SPK,
BDDK, Sigorta Tahkim — and puts a local FTS5 + vector index behind them
so a question asked in plain Turkish finds a decision that shares none of its
words.

Standard library only. Optional: ``pypdf`` (PDF text) and ``pypdfium2`` (scanned Official
Gazette annex pages that are not plain JPEG).

Tool families
-------------
``ictihat_*``      Yargıtay, Danıştay, BAM, yerel mahkeme, KYB   (Bedesten, live)
``aym_*``          Anayasa Mahkemesi                              (KBB API, live)
``uyusmazlik_*``   Uyuşmazlık Mahkemesi                           (live)
``mevzuat_*``      kanun … tebliğ, madde ağacı, gerekçe            (Bedesten, live)
``resmi_gazete_*`` günlük fihrist + belge                          (live)
``kurum_karari_*`` karar veren kurumlar (düzenleyici, denetim, disiplin, yasama, spor) (live + local);
                   sayılar `kurum_listesi`'nde
``semantik_ara``   yerel indeks: hibrit (BM25 + trigram + vektör)  (local)
``status``         hangi kaynak ayakta, indeks ne kadar dolu
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import sys
import time
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from mcpcore import McpError, Tool, run  # noqa: E402
import retrieval  # noqa: E402
import sources  # noqa: E402
from sources import bedesten_ictihat, bedesten_mevzuat, anayasa, uyusmazlik, resmi_gazete, spk  # noqa: E402
from sources import normlar  # noqa: E402
from sources import aihm_ceviri  # noqa: E402
from sources import sirket  # noqa: E402
from sources import mevzuat_guncellik  # noqa: E402
from sources import uc_dil  # noqa: E402
from sources import titck  # noqa: E402  (A171: the circular page for the removed answer)
import rg_onbellek  # noqa: E402
import mevzuat_onbellek  # noqa: E402  (kanun metinlerinin kalıcı kaydı)
import ictihat_onbellek  # noqa: E402  (T113: learning cache of decisions read through Bedesten)
from textx import HAS_PYPDF  # noqa: E402

__version__ = "0.10.0"
INDEX_PATH = os.environ.get("INDEX_PATH") or os.path.join(HERE, "data", "index.db")

_index: Optional[retrieval.Index] = None


def index() -> retrieval.Index:
    global _index
    if _index is None:
        os.makedirs(os.path.dirname(INDEX_PATH), exist_ok=True)
        _index = retrieval.Index(INDEX_PATH)
    return _index


def _wrap(fn):
    """Turn adapter exceptions into readable tool errors instead of crashes."""
    def handler(args: Dict[str, Any]) -> Any:
        try:
            return fn(args or {})
        except McpError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise McpError("%s: %s" % (type(exc).__name__, exc)) from exc
    return handler


# --------------------------------------------------------------------------- #
# Kurum (regulator) tools — one interface over every regulator adapter          #
# --------------------------------------------------------------------------- #
KURUM = sources.kurum_sources()
KURUM_KEYS = [s.key for s in KURUM]


# T099 (A137, 09.12.2026): keys taken out of sources.MODULES because no decision was read from them in the live
# probe. A desk released before the change still sends them; it gets this answer instead of a schema error. The
# answer carries no data: the official page, the reason and, where one exists, the live path Arthur does read.
KALDIRILAN_KURUMLAR = {
    "epdk_sicil": "epdk_sicil", "kik": "kik", "ibk": "ibk",
    **{k: "spor_baglanti" for k in ("fifa", "uefa", "isvicre_federal", "tff_uck", "tff_etik", "tff_kulup_lisans",
                                    "tff_doping", "gsb_tahkim", "wada", "tdmk")},
    # A171 (11.12.2026): not in Arthur's source claim; two subpages of the KGK decisions page were not read.
    "kgk": "kgk",
}
KALDIRILAN_MESAJ = {
    "tr": "Arthur bu kaynağı okumuyor: {0} listeden kaldırıldı, çünkü karar metni getirmiyordu. Bu cevap 'karar yok' "
          "demek değildir; resmî sayfayı açınız: {1}",
    "az": "Arthur bu mənbəni oxumur: {0} siyahıdan çıxarıldı, çünki qərar mətnini gətirmirdi. Bu cavab 'qərar yoxdur' "
          "demək deyil; rəsmi səhifəni açın: {1}",
    "en": "Arthur does not read this source: {0} was removed from the list because it returned no decision text. This "
          "answer does not mean there is no decision; open the official page: {1}",
}
KALDIRILAN_CANLI_YOL = {
    "ibk": ("resmi_gazete_tara(tur='ibk', date_from, date_to)", {
        "tr": "İçtihadı birleştirme kararları Resmî Gazete'den canlı okunur: tr_resmi_gazete_tara(tur=\"ibk\", "
              "date_from, date_to) ya da tek gün için tr_resmi_gazete_fihrist(date, tur=\"ibk\").",
        "az": "Qanunvericiliyi vahidləşdirən qərarlar Rəsmi Qəzetdən canlı oxunur: tr_resmi_gazete_tara(tur=\"ibk\", "
              "date_from, date_to) və ya bir gün üçün tr_resmi_gazete_fihrist(date, tur=\"ibk\").",
        "en": "Decisions unifying case law (İBK) are read live from the Official Gazette: "
              "tr_resmi_gazete_tara(tur=\"ibk\", date_from, date_to), or tr_resmi_gazete_fihrist(date, tur=\"ibk\") "
              "for one day."}),
    "kik": ("resmi_gazete_tara(query='Kamu İhale Kurulu', date_from, date_to)", {
        "tr": "Kamu İhale Kurulunun düzenleyici kararları Resmî Gazete'den okunur: "
              "tr_resmi_gazete_tara(query=\"Kamu İhale Kurulu\", date_from, date_to).",
        "az": "KİK-in (Kamu İhale Kurulu) tənzimləyici qərarları Rəsmi Qəzetdən oxunur: "
              "tr_resmi_gazete_tara(query=\"Kamu İhale Kurulu\", date_from, date_to).",
        "en": "The regulatory decisions of KİK's Board (Kamu İhale Kurulu) are read from the Official Gazette: "
              "tr_resmi_gazete_tara(query=\"Kamu İhale Kurulu\", date_from, date_to)."}),
}


# A171: KGK and the TİTCK circulars did return text, only not all of it; their answer says that instead.
KALDIRILAN_MESAJ_KISMI = {
    "tr": "Arthur bu kaynağı okumuyor: {0} listeden kaldırıldı, çünkü metni tam okunamıyordu. Bu cevap 'karar yok' "
          "demek değildir; resmî sayfayı açınız: {1}",
    "az": "Arthur bu mənbəni oxumur: {0} siyahıdan çıxarıldı, çünki mətni tam oxunmurdu. Bu cavab 'qərar yoxdur' "
          "demək deyil; rəsmi səhifəni açın: {1}",
    "en": "Arthur does not read this source: {0} was removed from the list because its text could not be read in full. "
          "This answer does not mean there is no decision; open the official page: {1}",
}
KISMI_KALDIRILAN = {"kgk"}
# A171 (11.12.2026): TİTCK's circulars are out (most attachments are scanned PDFs with no text layer). titck stays for
# its three registry lists; the circular code stays in sources/titck.py and its own tests.
TITCK_KALDIRILAN_TUR = "genelge"
TITCK_TURLER = ("ruhsat_iptal", "kozmetik_guvensiz", "referans_fiyat")


def _kaldirilan_govde(key: str, ad: str, adres: str, mesaj: Dict[str, str]) -> Dict[str, Any]:
    diller = {d: mesaj[d].format(ad, adres or "-").replace(": -", "") for d in uc_dil.DILLER}
    return {"kurum": key, "kaynak": ad, "error_code": "SOURCE_REMOVED", "unavailable": True,
            "source_url": adres, "error": diller["tr"], "error_diller": diller,
            "uyari": diller["tr"], "uyari_diller": diller}


def _titck_genelge_cevap(args: Dict[str, Any], getir: bool) -> Optional[Dict[str, Any]]:
    """The answer for a TİTCK circular (tur genelge, its default, or an id genelge:...), or None for the lists."""
    if (args.get("kurum") or "").strip().lower() != "titck":
        return None
    if getir:
        kimlik = str(args.get("id") or "").strip()
        if kimlik.startswith("titck:"):
            kimlik = kimlik[len("titck:"):]
        if not kimlik.startswith(TITCK_KALDIRILAN_TUR + ":"):
            return None
    else:
        tur = str(args.get("tur") or (args.get("params") or {}).get("tur") or "").strip().lower()
        if tur in TITCK_TURLER:
            return None
    out = _kaldirilan_govde("titck", "TİTCK genelgeleri", titck.BASE + titck.GENELGE, KALDIRILAN_MESAJ_KISMI)
    out["turler"] = list(TITCK_TURLER)
    return out


def _kaldirilan_cevap(args: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The answer for a removed key, or None when the key is not one of them."""
    key = (args.get("kurum") or "").strip().lower()
    modul = KALDIRILAN_KURUMLAR.get(key)
    if not modul:
        return None
    ad, adres = key, ""
    try:   # the module stays in the repository; only its label and official page are read
        mod = importlib.import_module("sources." + modul)
        for src in (getattr(mod, "SOURCES", None) or [getattr(mod, "SOURCE")]):
            if src.key == key:
                ad, adres = src.label, src.homepage or ""
    except Exception:  # noqa: BLE001, the answer stands without the label
        pass
    out = _kaldirilan_govde(key, ad, adres, KALDIRILAN_MESAJ_KISMI if key in KISMI_KALDIRILAN else KALDIRILAN_MESAJ)
    canli = KALDIRILAN_CANLI_YOL.get(key)
    if canli:
        out["canli_yol"] = canli[0]
        out["canli_yol_diller"] = canli[1]
    return out


def _kurum(args: Dict[str, Any]) -> sources.Source:
    key = (args.get("kurum") or "").strip().lower()
    src = sources.get(key)
    if not src or src.kind not in ("kurum", "kurallar"):
        raise McpError("kurum şu değerlerden biri olmalı: %s" % ", ".join(KURUM_KEYS))
    return src


def _baglanti(src: sources.Source, args: Dict[str, Any]) -> Dict[str, Any]:
    """A link only source (T071): the official pages and the reason, never an empty result list."""
    merged = dict(args.get("params") or {})
    merged.update({k: v for k, v in args.items() if k != "params" and v not in (None, "")})
    out = src.baglanti(merged)
    out.setdefault("kurum", src.key)
    out.setdefault("kaynak", src.label)
    return out


def t_kurum_ara(args: Dict[str, Any]) -> Any:
    kaldirilan = _kaldirilan_cevap(args) or _titck_genelge_cevap(args, getir=False)
    if kaldirilan is not None:
        return kaldirilan
    src = _kurum(args)
    if src.baglanti is not None and not src.search:
        return _baglanti(src, args)
    if not src.search and src.crawlable:
        return _yerel_kurum_ara(src, args)
    if not src.search:
        raise McpError("%s için arama yok." % src.key)
    merged = dict(args.get("params") or {})
    for k, v in args.items():
        if k not in ("kurum", "params") and v not in (None, ""):
            merged[k] = v
    out = src.search(merged)
    if _canli_erisilemedi(src, out) and str(merged.get("query") or "").strip():
        yedek = _indeks_yedegi(src, out, _yerel_kurum_ara(src, args))
        if yedek is not None:
            return yedek
    if (isinstance(out, dict) and src.key in TAM_METIN_KAYNAKLARI and not out.get("error_code")
            # TİTCK's lists (ruhsat iptal, kozmetik, fiyat) are registries: only its circulars are indexed.
            and not (src.key == "titck" and out.get("tur") != "genelge")):
        _tam_metinle(src, out, str(merged.get("query") or "").strip())
        if src.key == "aihm_ceviri":
            aihm_ceviri.alanlari_tamamla(out)
    if isinstance(out, dict):
        out.setdefault("kurum", src.key)
        out.setdefault("kaynak", src.label)
        if not src.live:
            out.setdefault("unavailable", True)
    return out


# Live list sources whose documents the crawl also indexes (T062): the live search reads the institution's list
# (title, subject, case name), the index holds the full text. A search result the index already holds gets the
# fields read from the document itself (AİHM: application number, Section, the translation's own note), and a
# query also returns the best full text matches, so a word that appears only in the reasoning is found too.
TAM_METIN_KAYNAKLARI = {"ysk", "etik_kurulu", "hsk", "aihm_ceviri"}
# T070: TİTCK's circulars and ÇSGB's collective agreement opinions are indexed the same way.
TAM_METIN_KAYNAKLARI |= {"titck", "csgb_tsg"}
_BELGE_ALANLARI = ("basvuru_no", "bolum", "karar_turu", "ceviri_notu", "kaynak")


def _tam_metinle(src: sources.Source, out: Dict[str, Any], q: str) -> None:
    try:
        idx = index()
        for r in out.get("results") or []:
            doc = idx.get("%s:%s" % (src.key, r.get("id"))) if r.get("id") else None
            if not doc:
                continue
            r["citation"] = doc.get("citation") or r.get("citation")
            meta = doc.get("meta") or {}
            r.update({k: meta[k] for k in _BELGE_ALANLARI if meta.get(k)})
            r["tam_metin_indekste"] = True
        if q and idx.db.execute("SELECT 1 FROM docs WHERE subject = ? LIMIT 1", (src.key,)).fetchone():
            bulunan = idx.search(q, mode="hybrid", limit=5, filters={"subject": src.key}, snippet_chars=300)
            out["tam_metin_sonuclari"] = bulunan.get("results") or []
            out["tam_metin_notu"] = ("Kararın metninde eşleşenler (yerel indeks, taranmış kadarıyla). Tam metin: "
                                     "kurum_karari_getir(kurum='%s', id=ref) ya da belge_getir(ref)." % src.key)
    except Exception:  # noqa: BLE001 - no index on this machine: the live list result stands on its own
        return


def t_kurum_getir(args: Dict[str, Any]) -> Any:
    kaldirilan = _kaldirilan_cevap(args) or _titck_genelge_cevap(args, getir=True)
    if kaldirilan is not None:
        return kaldirilan
    src = _kurum(args)
    if src.baglanti is not None and not src.get:
        return _baglanti(src, args)
    if not src.get:
        raise McpError("%s için belge getirme yok (kaynak canlı değil)." % src.key)
    if src.key == "kvkk":
        args = _kvkk_adresi(args)
    if not src.live:
        yerel = _yerel_belge(src, args)
        if yerel is not None:
            return yerel
    out = src.get(args)
    if _canli_erisilemedi(src, out):
        yedek = _indeks_yedegi(src, out, _yerel_belge(src, args))
        if yedek is not None:
            return yedek
    if src.key == "epdk" and isinstance(out, dict) and len((out.get("text") or "").strip()) < 200:
        out = _epdk_arsivden(args, out)
    return out


# T087 C2: an empty index is said in the three languages, in a sentence that does not repeat the label's own words
# (BEDK's label ends in "ilke kararları"; "%s kararları" read "ilke kararları kararları"). {0} is the label.
BOS_INDEKS = {
    "tr": "{0} için bu sunucunun yerel indeksinde henüz kayıt yok; zamanlanmış tarama ekler.",
    "az": "{0} üçün bu serverin yerli indeksində hələ qeyd yoxdur; planlaşdırılmış tarama əlavə edəcək.",
    "en": "{0}: this server's local index holds no records yet; the scheduled crawl adds them.",
}
BOS_INDEKS_ELLE = {  # A65: the İBK index is filled by hand, not by the scheduled crawl
    "tr": "{0} için bu sunucunun yerel indeksinde henüz kayıt yok.",
    "az": "{0} üçün bu serverin yerli indeksində hələ qeyd yoxdur.",
    "en": "{0}: this server's local index holds no records yet.",
}
BOS_INDEKS_UYARI = {"VERI_CEKILEMEDI": uc_dil.VERI_CEKILEMEDI}


def _yerel_kurum_ara(src: sources.Source, args: Dict[str, Any]) -> Dict[str, Any]:
    """A source with no live search (Reklam Kurulu) is searched in the local index, filtered to that source.

    An index without a single record of the source is said so with the source's own page: that is
    "not indexed yet", never "no decision".
    """
    merged = dict(args.get("params") or {})
    merged.update({k: v for k, v in args.items() if k != "params" and v not in (None, "")})
    q = str(merged.get("query") or "").strip()
    if not q:
        raise McpError("%s yerel indeksten aranır: query gerekli." % src.key)
    idx = index()
    try:
        var = idx.db.execute("SELECT 1 FROM docs WHERE subject = ? LIMIT 1", (src.key,)).fetchone()
    except Exception:  # noqa: BLE001 - no index file: same answer as an empty one
        var = None
    if not var:
        cumle = BOS_INDEKS_ELLE if src.key == "ibk" else BOS_INDEKS
        out = {"query": q, "kurum": src.key, "kaynak": src.label, "error_code": "INDEX_EMPTY",
               "unavailable": True, "source_url": src.homepage,
               "error": cumle["tr"].format(src.label),
               "error_diller": {d: cumle[d].format(src.label) for d in uc_dil.DILLER}}
        # The UYARI line first, in the three languages; the source's own scope warning follows.
        out = uc_dil.ekle(out, BOS_INDEKS_UYARI, ["VERI_CEKILEMEDI"], src.homepage)
        if src.key == "ibk":
            # A65: the live path needs no index.
            out["canli_yol"] = ("resmi_gazete_tara(tur='ibk', date_from, date_to) Resmî Gazete fihristini canlı tarar "
                                "(en çok 60 gün); tek gün için resmi_gazete_fihrist(date, tur='ibk').")
        return uc_dil.birlestir(out, src.uyari)
    out = t_semantik_ara({"query": q, "kurum": src.key, "limit": merged.get("limit") or 10,
                          "date_from": merged.get("date_from"), "date_to": merged.get("date_to")})
    out.update({"kurum": src.key, "kaynak": src.label, "tur": src.tur(),
                "note": "Yerel indeks araması (%s). Tam metin: kurum_karari_getir(kurum='%s', id=ref) ya da "
                        "belge_getir(ref). citation alanı birebir alıntılanır." % (src.tur(), src.key)})
    # T070: the source's own scope warning (BEDK: a selection from a book, not the full archive), three languages.
    return uc_dil.birlestir(out, src.uyari)


# 11.12.2026 check: a live and indexed source whose site does not answer (Etik Kurulu from Fly timed out every call,
# then the per host breaker answered 429) returned only an error although the index held the documents' full text.
# Such an answer now comes from the index, the UYARI line first and the live error kept: the copy is the last crawl's,
# not the site's present state. Only for a source the crawl indexes; never an empty list in place of an error.
_CANLI_HATA_KODLARI = {"UPSTREAM_UNAVAILABLE", "UPSTREAM_RATE_LIMIT"}
INDEKS_YEDEGI = {
    "INDEKS_YEDEGI": {
        "tr": "Kurumun sitesine şu an ulaşılamadı; sonuç bu sunucunun yerel indeksindeki son tarama kopyasından "
              "verildi, sitedeki güncel hâli farklı olabilir. Teyit: {0}",
        "az": "Qurumun saytına hazırda çatmaq olmadı; nəticə bu serverin yerli indeksindəki son tarama nüsxəsindən "
              "verildi, saytdakı cari vəziyyət fərqli ola bilər. Təsdiq: {0}",
        "en": "The institution's site could not be reached just now; this answer comes from the last crawl's copy in "
              "this server's local index and may differ from the site's present state. Verify at: {0}",
    },
}


def _canli_erisilemedi(src: sources.Source, out: Any) -> bool:
    return (isinstance(out, dict) and out.get("error_code") in _CANLI_HATA_KODLARI
            and src.crawlable and src.key in TAM_METIN_KAYNAKLARI)


def _indeks_yedegi(src: sources.Source, canli: Dict[str, Any],
                   yerel: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The index answer for a live failure, or None (the live error then stands)."""
    if not yerel or yerel.get("error_code") or not (yerel.get("results") or yerel.get("text")):
        return None
    yerel = dict(yerel)
    yerel["canli_hata"] = canli.get("error")
    yerel["metin_kaynagi"] = "yerel indeks (canlı kaynağa erişilemedi)"
    yerel["kurum"], yerel["kaynak"] = src.key, src.label
    adres = canli.get("source_url") or src.homepage
    yerel = uc_dil.ekle(yerel, BOS_INDEKS_UYARI, ["VERI_CEKILEMEDI"], adres)
    return uc_dil.ekle(yerel, INDEKS_YEDEGI, ["INDEKS_YEDEGI"], adres)


def _yerel_belge(src: sources.Source, args: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The indexed copy of a local index source's document, if the index holds it; None sends the caller live."""
    ref = str(args.get("id") or "").strip()
    if not ref:
        return None
    if not ref.startswith(src.key + ":"):
        ref = "%s:%s" % (src.key, ref)
    try:
        doc = index().get(ref)
    except Exception:  # noqa: BLE001 - no index: the source reads it live
        doc = None
    if not doc or (doc.get("meta") or {}).get("metin") == "yok":
        return None
    from textx import paginate
    out = paginate(doc.pop("body", "") or "", args.get("page") or 1, int(args.get("page_chars") or 8000))
    out.update({"id": ref, "ref": ref, "source_url": doc.get("url"), "citation": doc.get("citation"),
                "title": doc.get("title"), "date": doc.get("date"), "metin_kaynagi": "yerel indeks"})
    return uc_dil.birlestir(out, src.uyari)


def _epdk_arsivden(args: Dict[str, Any], canli: Dict[str, Any]) -> Dict[str, Any]:
    """Canlı belgeden metin çıkmadıysa (taranmış PDF, eski Word) metni yerel indeksten verir.

    Taranmış altı kararda canlı PDF yalnız kaşeyi ya da Resmî Gazete başlığını verir (200 karakterden
    kısa); indeksteki okunmuş metin daha uzunsa o gelir.

    Bu kararların metni tarama makinesinde okundu: .doc'lar Word dosyasından, taranmış PDF'ler
    OCR ile. OCR metni rakam ve özel isimde okuma hatası taşıyabilir; cevap bunu söyler.
    """
    from sources import epdk
    kimlik = str(args.get("id") or "").strip()
    cid = kimlik.split("id=", 1)[1] if "id=" in kimlik else kimlik.rsplit(":", 1)[-1]
    if not cid:
        return canli
    try:
        doc = index().db.execute(
            "SELECT ref, body, citation, meta FROM docs WHERE subject = 'epdk' "
            "AND (url = ? OR substr(ref, -?) = ?) LIMIT 1",
            ("%s/Detay/DownloadDocument?id=%s" % (epdk.BASE, cid), len(cid) + 1, ":" + cid)).fetchone()
    except Exception:  # noqa: BLE001 - indeks yoksa canlı hata kalır
        doc = None
    meta = json.loads(doc["meta"] or "{}") if doc else {}
    if not doc or not meta.get("metin") or len(doc["body"] or "") <= len(canli.get("text") or ""):
        return canli
    from textx import paginate
    out = paginate(doc["body"], args.get("page") or 1, int(args.get("page_chars") or 8000))
    out.update({"source_url": canli.get("source_url"), "citation": doc["citation"], "ref": doc["ref"],
                "metin_kaynagi": "yerel indeks (%s)" % meta["metin"]})
    if meta["metin"] == "ocr":
        out["uyari"] = ("Kaynak belge taranmış; metin OCR ile okundu, rakam ve özel isimlerde okuma hatası "
                        "olabilir. Alıntıdan önce belgeyle karşılaştırın: %s" % canli.get("source_url"))
    return out


def _kvkk_adresi(args: Dict[str, Any]) -> Dict[str, Any]:
    """Yalnız numarasıyla (8887) istenen KVKK kararına indeksteki adresi verir.

    Sayfa adresi karar numarasını da taşımak zorunda (/Icerik/8887/2026-1183);
    indekste yoksa kaynak kendi liste sayfalarına bakar.
    """
    kimlik = str(args.get("id") or "").strip()
    if not kimlik.isdigit():
        return args
    try:
        doc = index().get("kvkk:%s" % kimlik)
    except Exception:  # noqa: BLE001 - indeks yoksa kaynak kendi listesine bakar
        doc = None
    return dict(args, id=doc["url"]) if doc and doc.get("url") else args


def t_kurum_listesi(args: Dict[str, Any]) -> Any:
    out = []
    for s in KURUM:
        out.append({**s.describe(), "notes": s.notes,
                    "search_params": list((s.search_schema or {}).get("properties", {}).keys()),
                    "get_params": list((s.get_schema or {}).get("properties", {}).keys())})
    return {"total": len(out), "kurumlar": out,
            "note": "kurum_karari_ara(kurum=<key>, query=…, params={…}) — params kuruma özel filtreleri taşır."}


# --------------------------------------------------------------------------- #
# Local index / semantic                                                       #
# --------------------------------------------------------------------------- #
def t_semantik_ara(args: Dict[str, Any]) -> Any:
    q = (args.get("query") or "").strip()
    if not q:
        raise McpError("query gerekli.")
    if (args.get("kaynak") or "indeks").strip().lower() == ictihat_onbellek.KONU:
        return _onbellekte_ara(q, args)
    idx = index()
    if idx.count() == 0:
        return {"query": q, "total": 0, "results": [],
                "error": "Yerel indeks boş. `python crawl.py --source kvkk,bddk,epdk,... --embed` ile doldurun. "
                         "Canlı kaynaklar (ictihat_ara, mevzuat_ara, kurum_karari_ara) bundan etkilenmez."}
    filters: Dict[str, Any] = {}
    kurum = (args.get("kurum") or "").strip().lower()
    if kurum:
        filters["subject"] = kurum
    if args.get("date_from"):
        filters["date_from"] = args["date_from"]
    if args.get("date_to"):
        filters["date_to"] = args["date_to"]
    limit = max(1, min(int(args.get("limit") or 10), 50))
    # A177: rows of a closed source stay in the built index until the next full rebuild; ask for a margin and drop them.
    out = idx.search(q, mode=args.get("mode") or "hybrid", limit=limit + 20,
                     filters=filters, snippet_chars=int(args.get("snippet_chars") or 400))
    sonuclar = [r for r in out.get("results") or [] if not _kapali_ref(r.get("ref") or "", r.get("subject") or "")]
    if len(sonuclar) != len(out.get("results") or []) or len(sonuclar) > limit:
        out["results"] = sonuclar[:limit]
        out["total"] = len(out["results"])
    out["note"] = ("Yerel indeks yalnız taranmış (crawl) kaynakları kapsar; kapsam için status. "
                   "Tam belge: belge_getir(ref). Sonuçtaki citation alanı verbatim alıntılanır.")
    return out


def _onbellek_uyarisi(out: Dict[str, Any]) -> Dict[str, Any]:
    """T113: every cache answer says it covers only decisions read before, in the three languages."""
    out["kapsam_uyarisi"] = ictihat_onbellek.KAPSAM_UYARISI["tr"]
    out["uyari_diller"] = dict(ictihat_onbellek.KAPSAM_UYARISI)
    return out


def _onbellek_baglayiciligi(on, out: Dict[str, Any], limit: int) -> None:
    """T064: önbellek aramasında her karara bağlayıcılık (künyedeki mahkeme ve daireden). Arama sınırın üç katı
    genişlikte yapılır; sınırın altında kalan bağlayıcı karar (soruya uyan İBK) listeye eklenir, düşmez."""
    satirlar = out.get("results") or []
    for r in satirlar:
        k = on.kunye(r.get("document_id")) if r.get("document_id") else {}
        alan = normlar.baglayicilik_ictihat(k.get("court_type") or r.get("court_type"), k.get("court") or r.get("court"),
                                            k.get("chamber") or r.get("chamber"))
        alan.pop("uyari_kodlari", None)
        r.update(alan)
    out["results"] = normlar.baglayicilari_koru(satirlar, satirlar[:limit])
    out["total"] = len(out["results"])
    normlar.baglayicilik_ozeti(out, out["results"])   # uyari_diller kapsam uyarısının; belirsiz satır rehberde


def _onbellekte_ara(q: str, args: Dict[str, Any]) -> Any:
    """semantik_ara(kaynak="ictihat_onbellek"): hybrid search over the decisions Arthur has read from Bedesten.
    No Bedesten request; embedding tokens only for the query and for decisions still without a vector."""
    sayac = ictihat_onbellek.sayac_sifirla()
    on = ictihat_onbellek.ac()
    if on is None:
        return _onbellek_uyarisi({"query": q, "kaynak": ictihat_onbellek.KONU, "total": 0, "results": [],
                                  "error": "İçtihat önbelleği bu sunucuda kapalı. İçtihat için tr_ictihat_ara."})
    mode = args.get("mode") or "hybrid"
    if mode not in ("hybrid", "lexical", "semantic", "fuzzy"):
        mode = "hybrid"
    limit = max(1, min(int(args.get("limit") or 10), 50))
    out = on.ara(q, mode=mode, limit=min(limit * 3, 150), date_from=args.get("date_from") or "",
                 date_to=args.get("date_to") or "", snippet_chars=int(args.get("snippet_chars") or 400))
    _onbellek_baglayiciligi(on, out, limit)
    out["kaynak"] = ictihat_onbellek.KONU
    out["onbellek"] = on.ozet()
    out["gomme"] = dict(sayac)
    out["note"] = ("Önbellekteki kararlar: Arthur'un daha önce Bedesten'den okuduğu kararlar. Tam metin "
                   "ictihat_getir(document_id) ile (önbellekten, Bedesten'e gitmeden). citation alanı verbatim alıntılanır.")
    if not out.get("results"):
        out["sonuc_notu"] = ("Önbellekte bu soruya uyan karar yok. Bu, konuda karar olmadığını göstermez: "
                             "tr_ictihat_ara ile mahkemenin diliyle arayın.")
    return _onbellek_uyarisi(out)


def _kapali_ref(ref: str, subject: str = "") -> bool:
    """A177: an index row of a closed source (TİTCK circulars since A171, a key in KALDIRILAN_KURUMLAR)."""
    anahtar = subject or ref.split(":", 1)[0]
    return ref.startswith("titck:" + TITCK_KALDIRILAN_TUR + ":") or anahtar in KALDIRILAN_KURUMLAR


def t_belge_getir(args: Dict[str, Any]) -> Any:
    ref = (args.get("ref") or "").strip()
    if not ref:
        raise McpError("ref gerekli (semantik_ara sonucundaki ref).")
    if _kapali_ref(ref):
        if ref.startswith("titck:"):
            return _titck_genelge_cevap({"kurum": "titck", "id": ref}, getir=True)
        return _kaldirilan_cevap({"kurum": ref.split(":", 1)[0]})
    doc = index().get(ref)
    if not doc:
        raise McpError("İndekste yok: %s" % ref)
    from textx import paginate
    out = paginate(doc.pop("body", ""), args.get("page") or 1, int(args.get("page_chars") or 8000))
    out.update(doc)
    return out


def _bedesten_istek(res: Dict[str, Any]) -> int:
    """Requests one bedesten_ictihat.search made: one per step of its phrase ladder, at least one; none when the
    rolling budget refused it before sending (T113)."""
    if bedesten_ictihat.butce_dolu_mu(res) or res.get("onbellek_arama"):
        return 0          # refused before sending, or answered from the search cache
    return len(res.get("denenenler") or []) or 1


def t_ictihat_ara(args: Dict[str, Any]) -> Any:
    """ictihat_ara, plus (T113) the result rows' citation fields kept for the learning cache and a mark on rows
    whose text is already cached (reading them costs no Bedesten request)."""
    res = bedesten_ictihat.search(args)
    if isinstance(res, dict) and not res.get("error"):
        res["bedesten_butce"] = bedesten_ictihat.butce_durumu()
    on = ictihat_onbellek.ac()
    if on is not None and res.get("results"):
        try:
            on.kunye_kaydet(res["results"])
            var = on.onbellekte(r.get("document_id") for r in res["results"])
            for r in res["results"]:
                if str(r.get("document_id")) in var:
                    r["onbellekte"] = True
        except Exception as exc:  # noqa: BLE001: the cache never breaks a search
            sys.stderr.write("ictihat_onbellek: kunye yazilamadi: %s\n" % exc)
    return res


def _onbellege_yaz(on, document_id: str, g: Dict[str, Any], satir: Optional[Dict[str, Any]] = None) -> Optional[int]:
    try:
        return on.kaydet(document_id, g.get("text") or "", g.get("mime_type") or "", satir)
    except Exception as exc:  # noqa: BLE001
        sys.stderr.write("ictihat_onbellek: yazilamadi (%s): %s\n" % (document_id, exc))
        return None


def t_ictihat_getir(args: Dict[str, Any]) -> Any:
    """ictihat_getir through the learning cache (T113): a decision read once is served from the cache and never
    fetched again; a new one is read whole in one Bedesten request, kept with its vector, then paginated."""
    on = ictihat_onbellek.ac()
    doc_id = str(args.get("document_id") or "").strip()
    if on is None or not doc_id:
        return bedesten_ictihat.get(args)
    from textx import paginate
    page, page_chars = args.get("page") or 1, int(args.get("page_chars") or 6000)
    k = on.karar(doc_id)
    if k is not None:
        out = paginate(k["text"], page, page_chars)
        out.update({"document_id": doc_id, "mime_type": k["meta"].get("mime_type", ""), "source_url": k["source_url"]})
        if k["citation"]:
            out["citation"] = k["citation"]
        bedesten_ictihat.karar_baglayiciligi(out, k["text"], {**(k.get("meta") or {}), **on.kunye(doc_id)})
        out["onbellek"] = True
        out["onbellek_notu"] = ("Bu metin daha önce Bedesten'den okunup Arthur'un yerel önbelleğine alındı; "
                                "Bedesten'e yeniden gidilmedi.")
        return out
    g = bedesten_ictihat.get({"document_id": doc_id, "page": 1, "page_chars": ictihat_onbellek.TAM_METIN})
    if g.get("error"):
        return g
    yeni = _onbellege_yaz(on, doc_id, g)
    if yeni and retrieval.embeddings_available():
        try:
            on.vektorler([yeni])
        except Exception as exc:  # noqa: BLE001: the vector is filled by the next cache search
            sys.stderr.write("ictihat_onbellek: vektor yazilamadi (%s): %s\n" % (doc_id, exc))
    out = paginate(g.get("text") or "", page, page_chars)
    out.update({"document_id": doc_id, "mime_type": g.get("mime_type") or "",
                "source_url": g.get("source_url") or "https://mevzuat.adalet.gov.tr/ictihat/%s" % doc_id})
    kunye = on.kunye(doc_id)
    if kunye.get("citation"):
        out["citation"] = kunye["citation"]
    bedesten_ictihat.karar_baglayiciligi(out, g.get("text") or "", kunye)
    return out


ICTIHAT_IFADE_SINIRI = 3


def _ifadeler(args: Dict[str, Any]) -> List[str]:
    out: List[str] = []
    ham = args.get("ifadeler") or []
    if isinstance(ham, str):
        ham = [ham]
    for ifade in [args.get("initial_keyword")] + list(ham):
        ifade = str(ifade or "").strip()
        if ifade and ifade not in out:
            out.append(ifade)
    return out


def _harmanla(listeler: List[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """Union of the phrasings' first pages, rank by rank (first of each, then second of each ...), no repeats."""
    out, gorulen = [], set()
    for sira in range(max((len(x) for x in listeler), default=0)):
        for liste in listeler:
            if sira < len(liste):
                did = str(liste[sira].get("document_id") or "")
                if did and did not in gorulen:
                    gorulen.add(did)
                    out.append(liste[sira])
    return out


def t_ictihat_semantik(args: Dict[str, Any]) -> Any:
    """Keyword-recall from Bedesten, then meaning-rank the read texts.

    Bedesten allows ~1 request / 3.5 s, and result rows carry no text, so each
    candidate costs a fetch. ``max_docs`` therefore defaults to 5 (≈20 s) and
    caps at 10. This is a precision tool for a shortlist, not a discovery tool,
    and the answer says so whenever candidates were left unread: a caller that
    sees ranked decisions and a similarity score otherwise takes "nothing
    relevant here" for "no such decision".

    T113: up to three court language phrasings (``initial_keyword`` and ``ifadeler``) are searched one after
    another inside the shared Bedesten bucket, never in parallel. A candidate already in the learning cache is
    read from it at no Bedesten request and no embedding token. New fetches stop once ``max_docs`` decisions are
    read (cached ones count); cached candidates further down are still ranked, free.
    """
    q = (args.get("query") or "").strip()
    ifadeler = _ifadeler(args)
    if not q or not ifadeler:
        raise McpError("query (doğal dil) ve initial_keyword ya da ifadeler (mahkemenin diliyle en çok 3 ifade) gerekli.")
    kesilen = ifadeler[ICTIHAT_IFADE_SINIRI:]
    ifadeler = ifadeler[:ICTIHAT_IFADE_SINIRI]
    max_docs = max(1, min(int(args.get("max_docs") or 5), 10))
    sayac = ictihat_onbellek.sayac_sifirla()
    on = ictihat_onbellek.ac()
    istek, aramalar, listeler, ilk_hata, toplam = 0, [], [], None, 0
    for ifade in ifadeler:                       # sequential: one shared bucket, no fan out
        res = bedesten_ictihat.search({"query": ifade, "courts": args.get("courts"), "chamber": args.get("chamber"),
                                       "date_from": args.get("date_from"), "date_to": args.get("date_to"),
                                       "page_size": 10})
        istek += _bedesten_istek(res)
        if res.get("error"):
            ilk_hata = ilk_hata or res
            aramalar.append({"ifade": ifade, "error": res["error"]})
            continue
        satirlar = res.get("results") or []
        aramalar.append({"ifade": ifade, "uygulanan_sorgu": res.get("uygulanan_sorgu") or res.get("query") or ifade,
                         "total": res.get("total") or 0, "ilk_sayfa": len(satirlar)})
        toplam += res.get("total") or 0
        listeler.append(satirlar)
        if on is not None and satirlar:
            try:
                on.kunye_kaydet(satirlar)
            except Exception as exc:  # noqa: BLE001
                sys.stderr.write("ictihat_onbellek: kunye yazilamadi: %s\n" % exc)
    if not listeler:                              # unavailable is not empty: the upstream error goes back
        if len(ifadeler) == 1:
            return ilk_hata
        return {**ilk_hata, "aramalar": aramalar, "bedesten_istek": istek}
    adaylar = _harmanla(listeler)
    # T064: bağlayıcı karar (İBK) okuma sırasında öne alınır, max_docs kesiminde düşmez.
    adaylar = [r for r in adaylar if normlar.baglayici_mi(r)] + [r for r in adaylar if not normlar.baglayici_mi(r)]
    docs, fetched, onbellekten, okunamayan, butce_hatasi = [], 0, 0, [], None
    for row in adaylar:
        did = str(row.get("document_id"))
        k = on.karar(did) if on is not None else None
        if k is not None:
            docs.append({**row, "title": row.get("citation", ""), "body": k["text"], "_onbellek_id": k["id"],
                         "onbellekten": True})
            onbellekten += 1
            continue
        if (len(docs) >= max_docs and not normlar.baglayici_mi(row)) or butce_hatasi:
            continue                      # a repeated question reads its cached head and fetches nothing
        g = bedesten_ictihat.get({"document_id": did, "page_chars": ictihat_onbellek.TAM_METIN if on is not None
                                  else 12000})
        if bedesten_ictihat.butce_dolu_mu(g):  # T113: budget full; nothing was sent, cached candidates still rank
            butce_hatasi = g
            continue
        istek += 1
        fetched += 1
        if g.get("error"):
            okunamayan.append({"document_id": did, "error": g["error"]})
            continue
        yeni = _onbellege_yaz(on, did, g, row) if on is not None else None
        docs.append({**row, "title": row.get("citation", ""), "body": g.get("text") or "", "_onbellek_id": yeni})
    limit = min(max(max_docs, onbellekten + fetched), 10)
    if on is not None:
        ranked = ictihat_onbellek.sirala(on, q, docs, limit)
    else:
        ranked = retrieval.semantic_rerank(q, docs, fields=("title", "body"), limit=limit)
    results = ranked.get("results") if isinstance(ranked, dict) else ranked
    results = normlar.baglayicilari_koru(docs, list(results or []))
    for r in results or []:
        body = r.pop("body", "")
        r.pop("_onbellek_id", None)
        r["snippet"] = body[:500]
    method = ranked.get("method") if isinstance(ranked, dict) else "none"
    out = {"query": q, "initial_keyword": ifadeler[0], "ifadeler": ifadeler, "candidates_total": toplam,
           "fetched": fetched, "onbellekten": onbellekten, "bedesten_istek": istek,
           "bedesten_butce": bedesten_ictihat.butce_durumu(), "results": results,
           "retrieval": {"method": method,
                         "semantic": "on" if method == "semantic" else "off",
                         **{k: v for k, v in (ranked.items() if isinstance(ranked, dict) else []) if k not in ("results", "method")}},
           "gomme": dict(sayac),
           "note": "Adaylar Bedesten anahtar kelime aramasının ilgiye göre ilk sayfasından; anlamsal sıralama yalnız "
                   "okunan metinler üzerinde. Daha önce okunmuş kararlar önbellekten gelir (Bedesten isteği yok)."}
    normlar.baglayicilik_ozeti(out, results or [])
    normlar.belirsiz_baglayicilik_uyarisi(out, results or [], "https://mevzuat.adalet.gov.tr/")
    if len(ifadeler) > 1:
        out["aramalar"] = aramalar
    if kesilen:
        out["ifade_notu"] = "En çok %d ifade aranır; aranmayanlar: %s" % (ICTIHAT_IFADE_SINIRI, "; ".join(kesilen))
    if okunamayan:
        out["okunamayan"] = okunamayan
    if butce_hatasi:
        out["butce_notu"] = butce_hatasi["error"]
        out["butce_notu_diller"] = butce_hatasi["hata_diller"]
        out["yeniden_saat"] = butce_hatasi["yeniden_saat"]
    if ilk_hata:
        out["arama_hatasi"] = ("Bazı ifadeler Bedesten'den cevap almadı (aramalar alanı); sonuç yalnız cevap alan "
                               "ifadelerden.")
    okunan = len(docs)
    if toplam > okunan:
        if len(ifadeler) == 1:
            out["uyari"] = ("%d adaydan yalnız ilk %d karar okundu. Bu araç külliyatın tamamını aramaz: burada çıkmaması "
                            "karar olmadığını göstermez. Keşif için ictihat_ara'yı farklı ifadelerle kullanın."
                            % (toplam, okunan))
        else:
            out["uyari"] = ("%d ifadenin toplam %d adayından (iki ifadede çıkan karar iki kez sayılır) yalnız %d karar "
                            "okundu. Bu araç külliyatın tamamını aramaz: burada çıkmaması karar olmadığını göstermez. "
                            "Keşif için ictihat_ara'yı farklı ifadelerle kullanın." % (len(ifadeler), toplam, okunan))
    return out


# --------------------------------------------------------------------------- #
# Status and guide                                                             #
# --------------------------------------------------------------------------- #
def _triyaj_durum() -> Dict[str, Any]:
    """resmi_gazete_tara(konu=…) süzgecinin durumu ve ÖLÇÜLMÜŞ sınırı.

    status'ta yer alması gerekiyor: model dosyası eksikse konu süzgeci hata
    verir ve kullanıcı bunu ancak çağırınca öğrenir. Ayrıca duyarlılık
    rakamları burada durmalı — bir ön elemenin ne kadar kaçırdığı, onu
    kullanmaya karar vermeden önce bilinmesi gereken şeydir.
    """
    try:
        import triyaj
    except Exception as exc:  # noqa: BLE001
        return {"var": False, "neden": "triyaj modülü yüklenemedi: %s" % exc}
    return triyaj.kunye()


def _ek_durumu(idx) -> Optional[Dict[str, Any]]:
    """Açılışta gömülü indeksin üstüne işlenen ekler (kök indeks_ek.py, start.sh): dosya ve belge sayısı,
    en yeni ekin tarihi, atlanan dosya. Ek yoksa None: status bugünkü gibi kalır."""
    try:
        deger = json.loads(idx.get_state("ek", "") or "null")
    except ValueError:
        return None
    return deger if isinstance(deger, dict) else None


def _onbellek_durumu() -> Dict[str, Any]:
    on = ictihat_onbellek.ac()
    if on is None:
        return {"acik": False}
    try:
        return {**ictihat_onbellek.konum(), **on.ozet()}
    except Exception as exc:  # noqa: BLE001
        return {"acik": True, "error": str(exc)}


def t_status(args: Dict[str, Any]) -> Any:
    idx = index()
    by_kurum = {}
    try:
        # NULLIF: a record with no date (EPDK 8, KVKK 1; the source gives none) sorts first and
        # made the whole range start at "".
        for row in idx.db.execute("SELECT subject, COUNT(*) AS n, COALESCE(MIN(NULLIF(date, '')), '') AS d0, "
                                  "MAX(date) AS d1 FROM docs GROUP BY subject"):
            by_kurum[row["subject"] or "?"] = {"docs": row["n"], "from": row["d0"], "to": row["d1"]}
    except Exception:  # noqa: BLE001
        pass
    out = {
        "server": "arthur-tr-hukuk-mcp", "version": __version__, "pypdf": HAS_PYPDF,
        "sources": [s.describe() for s in sources.load_all().values()],
        "sources_failed": sources.failed(),
        "local_index": {"path": INDEX_PATH, "documents": idx.count(), "vectorised": idx.vector_count(),
                        "by_kurum": by_kurum, "last_crawl": idx.get_state("last_crawl", "")},
        "semantic": retrieval.embeddings_status(),
        "triyaj": _triyaj_durum(),
        "ictihat_onbellek": _onbellek_durumu(),
        "rg_fihrist_kaydi": rg_onbellek.durum(),
        "mevzuat_kaydi": mevzuat_onbellek.durum(),
        "rate_limits": {"bedesten": "IP başına yaklaşık 40 istek / 10 dk (ölçüm 2026-12-14) ve 10 istek / 30 sn "
                                    "(yerel kova: %s sn/istek). Bu süreç kendi IP adresinden en çok %d istek / 10 dk "
                                    "gönderir; bir oturum %d isteği aşınca yalnız %d yer başkalarına boş kaldıkça "
                                    "sürer; aynı arama 24 saat (en yeni sıralıda 1 saat) bellekten cevaplanır."
                                    % (os.environ.get("BEDESTEN_RATE_REFILL_S", "3.5"), bedesten_ictihat.PENCERE_ISTEK,
                                       bedesten_ictihat.OTURUM_ISTEK, bedesten_ictihat.ORTAK_PAY),
                        "bedesten_arama_onbellegi": bedesten_ictihat.ARAMA_ONBELLEGI.boyut(),
                        # geri_cevrilen: refusals since this process started, by event (bedesten_ictihat).
                        "bedesten_butce": {**bedesten_ictihat.butce_durumu(),
                                           "geri_cevrilen": bedesten_ictihat.geri_cevrilenler()}},
        "note": "Yüklenememiş kaynak = ERİŞİLEMEZ, boş değil. status'u sonuçlar ince göründüğünde çağırın.",
    }
    ek = _ek_durumu(idx)
    if ek:
        out["local_index"]["index_updates"] = ek
    return out


GUIDE = """arthur-tr-hukuk-mcp — hangi soru için hangi araç

1. MEVZUAT (kanun, KHK, CBK, yönetmelik, tebliğ)
   mevzuat_ara(query="Elektrik Piyasası", types=["KANUN"]) → mevzuat_id
   Madde okuma (tek çağrı): tr_mevzuat_madde_getir(number="6769", madde_no=["115","120","geçici 1"])  → başlık + metin + citation
   Madde ağacı: tr_mevzuat_icindekiler(number="6769", compact=true, heading_query="önalım")
   Konu araması (madde numarası araması DEĞİL): tr_mevzuat_icinde_ara(number="6769", query="önalım")
   Güncellik (sonuca bağlanan cevapta: görüş, dilekçe, "güncel mi" sorusu, son değişiklik 180 günden yeniyse):
     tr_mevzuat_guncellik(number="2942"). mevzuat_getir ve madde_getir yanıtındaki last_applied_change metne
     işlenmiş son değişikliktir; araç ondan sonrasına bakar. Her aday "metne henüz işlenmemiş olabilir":
     RG metnini esas alın, yürürlük tarihini yazın ("yayımlandı, yürürlük tarihi X; bugün yürürlükte değil").
     Aday yoksa taranan aralığı yazın; 'eksik' doluysa "değişiklik yok" demeyin, UYARI satırı yazın.
   Okuma sırası: metin Bedesten'den; Bedesten'de yoksa Resmî Gazete, teyit için mevzuat.gov.tr bağlantısı.
     Çelişkide önce RG, sonra Bedesten; çelişkiyi cevapta söyleyin. Bulunamadı yanıtındaki uyarıyı
     kullanıcının dilinde yazın (uyari_diller: tr, az, en).
   Gerekçe: mevzuat_gerekce(gerekce_id); gerekce_id boşsa mevzuat_gerekce(kanun_no="7429") TBMM'den
     sıra sayısını (komisyon raporu, teklif ve gerekçesi) getirir
   Sektörel düzenleme: types=["KKY","TEBLIGLER"] + query="Enerji Piyasası" / "Sermaye Piyasası" / "Bankacılık"
   Konu taraması: mevzuat_ara(types=["KANUN"], rg_date_from="2024-09-01", konu="icra", max_pages=3)
     Sorgu kelimesi gerekmez. Torba kanunlarda ("Bazı Kanunlarda Değişiklik…") değiştirilen kanun
     ADLARINA bakar: 7531 sayılı Kanun İİK'yı değiştirir ama başlığı bunu söylemez. Adları okunamayan
     torba kanun ELENMEZ, konu_kaynak="belirsiz" ile döner.
     SINIR: eğitimde görülmemiş 60 başlıkta vergi 4/4, icra 2/2, enerji 0/3. Enerji taramasında
     konu'ya güvenmeyin; query ile birlikte kullanın. Sayfa başı en çok 20 kayıt (Bedesten sınırı).

2. İÇTİHAT
   Yargıtay/Danıştay/BAM/yerel/KYB: ictihat_ara(query, courts, chamber, date_from) → ictihat_getir(document_id)
   AYM: aym_ara(query, kind="norm"|"bireysel") → aym_getir
   Görev uyuşmazlığı: uyusmazlik_ara
   Kısa listeyi soruya göre yeniden sıralama: ictihat_semantik_ara(query, initial_keyword, ifadeler=[...]).
     Keşif aracı DEĞİLDİR: mahkemenin diliyle en çok 3 ifadenin ilk sayfalarını sırayla okur, külliyatı aramaz.
   Daha önce okunmuş kararlarda anlamla arama: semantik_ara(query, kaynak="ictihat_onbellek"). Yalnız daha önce
     okunmuş kararlardır (kapsam_uyarisi); burada çıkmaması karar olmadığını göstermez. Okunmuş karar ictihat_getir
     ile önbellekten gelir, Bedesten'e yeniden gidilmez.
   ARAMA YÖNTEMİ (bir hukuki soruya içtihatla cevap verirken):
     a) ictihat_ara ilgiye göre sıralar (sort="ilgi"). Güncel uygulama için aynı sorguyu sort="yeni" ile de çalıştırın.
     b) Soruyu mahkemenin kendi diliyle kurun, en az üç farklı ifadeyle arayın. Kullanıcı "haciz takası engeller mi"
        der; Yargıtay "takas mahsup talebinden önce" yazar. İlgili ilk kararı bulunca kalıp cümlesini tırnak içinde
        yeniden aratın: aynı kuralı söyleyen öteki kararlar öyle gelir.
     c) İstenen sonucu destekleyen kararla yetinmeyin; aksi yöndeki kararı ayrıca arayın ve bulduğunuzu yazın.
        Karşı sonucu ima eden tek cümle bile (onanan hükümdeki bir kayıt) okunup peşine düşülecek bir izdir.
     d) İcra ve iflas işlerine 12. Hukuk Dairesi yanında bir dönem 8. Hukuk Dairesi de baktı; daireye
        daraltırken konunun geçmişte hangi dairelerde görüldüğünü hesaba katın ya da daire süzgecini bırakın.
     e) "Karar bulunamadı" derken kaç sorgu, hangi ifadeler, kaç adaydan kaçının okunduğunu yazın. Bulunamaması
        kararın olmadığını göstermez. Kıyasla ya da genel hükümden varılan sonuç yerleşik içtihat gibi sunulmaz.

3. KURUM KARARLARI: kurum_karari_ara(kurum=…)
   Düzenleyici: rekabet · epdk · spk · bddk · kvkk · btk · gib · sigorta_tahkim · rtuk
   İnsan hakları ve eşitlik: tihek (Kurul ve Daire kararları, ayrımcılık)
   Avukatlık disiplini: tbb_disiplin (baro kararlarına itirazda TBB Disiplin Kurulu; reklam yasağı, meslek kuralları)
   Kamu zararı ve harcama: sayistay (Temyiz Kurulu; listede tutanak no yok, künye kurum_karari_getir'de)
   Reklam ve haksız ticari uygulama: reklam_kurulu (yerel indeks: bültenler dosya dosya; kurum_karari_ara
     indekste arar, 'Dosya No' künyesi bültenden)
   Seçim: ysk (Yüksek Seçim Kurulu kararları ve ilke kararları; tur=karar|ilke, karar_no='2026/461')
   Kamu görevlisi etiği: etik_kurulu (etik ihlal ve ilke kararları; yayımlanan seçki, tam arşiv değil)
   Hâkim ve savcı disiplini: hsk (anonimleştirilmiş örnek disiplin kararları ve ilke kararları; seçki)
   AİHM: aihm_ceviri (Adalet Bakanlığı Türkçe çevirileri, kendi nitelemesiyle 'gayri resmî çeviri', 'resmî çeviri'
     yazmayın; bağlayıcı metin HUDOC'ta (ağ geçidinde echr_search, echr_get_document), 'kaynak' satırını aktarın;
     başvuru numarası ve çevirinin kendi notu karar metninden)
   Yasama: tbmm (tur=teklif|rapor|kanun; kanun teklifi, komisyon raporu ve sıra sayısı, kabul edilen kanun).
     Yürürlük YALNIZ Resmî Gazete'den: teklif ve rapor yürürlükte değildir; Resmî Gazete'de yayımlanmamış kanun
     yürürlükte değildir, TBMM kabul tarihi yürürlük tarihi değildir. Her sonuçtaki 'yururluk' satırını aktarın.
   Bilgi edinme: bedk (Bilgi Edinme Değerlendirme Kurulu; Adalet Bakanlığının kitabındaki örnek kararlar, yerel
     indeks; seçkidir, tam arşiv değildir; künyede kitabın baskısı ve sayfası)
   İlaç ve kozmetik: titck (tur=ruhsat_iptal|kozmetik_guvensiz|referans_fiyat; canlı sicil, liste tarihiyle gelir).
     TİTCK genelgeleri ve KGK Kurul kararları Arthur'da okunmuyor: resmî sayfayı verin, "karar yok" demeyin
   Kamu görevlileri toplu sözleşmesi: csgb_tsg (Çalışma Genel Müdürlüğünün idari görüş yazıları; yargı kararı
     değildir; tarih ve sayı görüş yazısının PDF'inden)
   Kamu ihale: Kamu İhale Kurumunun Kurul kararları Arthur'da okunmuyor (EKAP sorguları insan doğrulaması
     arkasında); düzenleyici kurul kararları Resmî Gazete'de:
     resmi_gazete_tara(query="Kamu İhale Kurulu", date_from, date_to), metin resmi_gazete_getir(url)
   İçtihadı birleştirme: resmi_gazete_tara(tur="ibk", date_from, date_to) / resmi_gazete_fihrist(date, tur="ibk")
     (Yargıtay ve Danıştay İBK kararları Resmî Gazete'den canlı)
   Spor hukuku (devlet kaynağı DEĞİL; her sonuçtaki 'nitelik' ve 'uyari' satırını aktarın):
     tff_tahkim · tff_pfdk · tff_afdk (TFF kurulları; canlı, dizinsiz: liste son toplantıları gösterir, kişi, kulüp
       ya da esas no ile arama kurum_karari_getir(kurum, id=<toplantı>, query=<ifade>) ile toplantının içinde;
       kesinlik için 5894 m. 5 ve m. 6'yı tr_mevzuat_madde_getir ile okuyun, 'dayanak_cagrisi')
     cas (Spor Tahkim Mahkemesi, 'Recent decisions' sayfası) · fiba_bat (FIBA Basketbol Tahkim Mahkemesi, en yeni
       kararlar; eskisi PDF adresiyle): yalnız sorulan karar canlı okunur, metin özgün dilde
     FIFA, UEFA, İsviçre Federal Mahkemesi, öteki TFF kurulları, GSB Tahkim Kurulu, WADA ve TDMK kararları
       Arthur'da okunmuyor: kurumun resmî sayfasını verin, "karar yok" demeyin
   (EPDK lisans sicili, TÜRKPATENT, İSTAÇ ve Kamu Denetçiliği Kurumu bu sunucuda YOK: resmi uçları buradan güvenilir
   cevap vermiyor; bkz. status)
   Kuruma özel filtreler: kurum_listesi. Metin: kurum_karari_getir(kurum, id)
   SPK bülteni içinde: spk_bulten_icinde_ara(bulten="2026/27", query)
   Yayım teyidi ve RG künyesi: resmi_gazete_fihrist(date) / resmi_gazete_tara(query, date_from, date_to)
   Ekler (tarife, cetvel, form): resmi_gazete_getir(url) sayfadaki ek bağlantılarını 'ekler' olarak verir;
     ek PDF'inde 'taranmis_sayfalar' metin katmanı olmayan sayfalardır, tutarları metinde YOKTUR.
   Konu taraması: resmi_gazete_tara(konu="enerji"|"rekabet"|"vergi"|"icra", date_from, date_to)
     Yerel, ağsız, ücretsiz bir ön eleme. Başlıkta konu adı geçmese de yakalar —
     "Konkordato Gider Avansı Tarifesi" icradır ama 'icra' yazmaz. Etiketli gövdede
     konu adı, icra kalemlerinin yalnız %10'unda geçiyor; bu yüzden query yetmez.
     SINIR: ön elemedir, duyarlılık %92-100. YAYIM TEYİDİNDE KULLANMAYIN — orada
     eksiksizlik gerekir; query kullanın ya da esik=0 ile tam listeyi alın.

4. NORMLAR HİYERARŞİSİ (mevzuat_ara, mevzuat_getir, mevzuat_madde_getir, resmi_gazete_fihrist/tara/getir)
   Her mevzuat kaydı 'kademe' ve 'kademe_sira' taşır: 1 Anayasa (m. 11) · 2 milletlerarası andlaşma (m. 90/5)
     · 3 kanun ve kanun hükmündeki normlar (kanun, KHK, olağanüstü hal CBK'sı; m. 119) · 4 olağan CBK (m. 104/17)
     · 5 tüzük (2017 öncesi, m. 115 mülga) · 6 yönetmelik (m. 124) · 7 adsız düzenleyici işlem (tebliğ, genelge,
     yönerge, Cumhurbaşkanı kararı) · 8 birel işlem · çıkarılamazsa "belirsiz" (KB uyarısı).
   Kademe resmî kaynaktan okunur: Bedesten tür alanı, kaydın resmî adı (Anayasa KANUN türünde 2709), RG bölüm
     başlığı ('kademe_kaynagi'). Kaynaklar çelişirse önce RG, sonra Bedesten ('kademe_celiskisi').
   Cevap üst kademeden başlar; alt norm (CBK, tüzük, yönetmelik, düzenleyici işlem) 'dayanak' alanındaki üst
     normla birlikte gösterilir. 'dayanak' boşsa "dayanak okunamadı" yazın (DO); madde_getir dayanağı ek istek
     açmadan okur, okuyamazsa 'dayanak_notu' hangi maddeyle okunacağını söyler.
   Alt norm üst normu daraltıyor ya da genişletiyor görünürse kesin hüküm değil "aykırılık şüphesi" (AS); alt norm
     kişi lehine ek güvence getiriyorsa ayrıca not edin (LG), norm kendiliğinden geçersiz sayılmaz.
   Aynı kademede çatışma: 'sonraki_hukum' işareti yalnız RG tarihindendir. "Özel hüküm" kodda belirlenmez: kendi
     değerlendirmeniz diye işaretleyin. İki ölçüt ters yöne gidiyorsa seçim yapmayın, iki hükmü yan yana koyun ve
     "karar avukatındır" deyin (AK).
   Olağan CBK: 'kademe_notu' m. 104/17'nin iki kuralını taşır (kanunla farklı hüküm varsa kanun uygulanır; aynı
     konuda kanun çıkınca CBK hükümsüz hale gelir); cevapta aktarın.
   Andlaşma: temel hak ve özgürlüklere ilişkin olduğu resmî künyesiyle listelenmiş andlaşmalardan gelir
     ('temel_hak_niteligi', 19 kayıt, künyesi 'temel_hak_andlasmasi'nda); listede yoksa "temel hak niteliği:
     belirsiz" (TH). Onay kanunu kanun kademesindedir,
     onayladığı andlaşma 'onaylanan_andlasma' alanında.
   Mülga kayıt "yürürlükte değil" (YD) ile döner. Uyarı metinleri üç dilde bu rehberin 'normlar_uyarilari'
     alanında (kod: tr, az, en); kullanıcının dilindeki metni aynen kullanın.
   İçtihat (ictihat_ara/getir/semantik_ara, aym_ara/getir, uyusmazlik_ara/getir, RG Yargı Bölümü kalemleri):
     her karar 'baglayicilik' taşır: "bağlayıcı" (AYM, Anayasa m. 153/6; Yargıtay İBK, 2797 m. 45/5; Danıştay
     İBK, 2575 m. 40/4; Uyuşmazlık Mahkemesi, 2247 m. 28/2 ve m. 29, Anayasa m. 158/1: verildiği uyuşmazlıkta
     bağlayıcı, 'baglayicilik_notu' benzer başka işlerde yol gösterici olduğunu söyler, aktarın;
     'baglayicilik_atfi' ve 'baglayicilik_dayanagi'), "yol gösterici" (öteki daire ve kurullar) ya da
     "belirsiz" (BB; Yargıtay Büyük Genel Kurulu İBK dışında da karar verir). AYM kararında 'karar_sonucu' (ret, iptal, ihlal)
     varsa aktarın; ret kararını uygunluk kararı gibi sunmayın. Bağlayıcı karar kısaltılmış, eşikle süzülmüş ya da anlamca daraltılmış
     listeden düşmez ('baglayici_korundu'). Cevapta bağlayıcı kararı yol gösterici kararların önüne koyun.
   AYM iptali: madde_getir maddenin dipnotundaki iptali 'iptal' alanında verir. İptal yürürlüğe girdiyse
     iptal edilen kısım yürürlükte değildir (IP); ertelenmiş iptalde "iptal edildi, yürürlükten kalkacağı
     tarih X" (IE), tarih okunamazsa ya da karar yeni ve erteleme bilgisi yoksa IT; dipnot AYM kararını anıp
     iptali açıkça yazmıyorsa IA. mevzuat_guncellik AYM adayında aynı satır 'iptal_durumu'nda.
     İptal edilmiş hükmü yürürlükteki hüküm gibi göstermeyin.

5. SEMANTİK / ARŞİV
   semantik_ara(query, kurum=?): yerel indeks (crawl edilmiş kurum kararları, SPK bültenleri, Sigorta Tahkim dergileri,
     Reklam Kurulu bültenleri)
   status → hangi kurum kaç belge, vektör var mı. Boş indeks ≠ karar yok.

6. ŞİRKET
   sirket_ara(unvan, mersis_no, lei, il): GLEIF kimliği ve MERSİS no,
     TTSG, MERSİS, İTO, İZTO resmî sorgu bağlantıları. TTSG Resmî Gazete değildir: resmi_gazete_* ile aranmaz.
     İlanı, ortağı ve yetkiliyi avukat kendi girişiyle açtığı sayfadan okur (yerel tr_ticaret_sicili_*).

ALINTI DİSİPLİNİ
   Her sonuçtaki `citation` alanını birebir kullanın; esas/karar numarası, tarih, RG künyesi ezberden yazılmaz.
   source_url olmayan belgeler (madde metni) için URL uydurmayın; belge adı + madde numarası ile atıf yapın.
   Özelge bağlayıcı değildir. Rekabet/EPDK/BDDK kararlarının RG'de yayımlandığını fihristle teyit edin.
   Madde atfı: yazılan her kanun maddesi (sözleşme ve dilekçe gövdesi dâhil) tr_mevzuat_madde_getir ile çekilir;
   başlık ve metin, maddeye yüklenen içerikle karşılaştırılır. Çekilemeyen madde ezberden yazılmaz; yerine
   "UYARI: veri çekilemedi, teyidiniz gerekli: https://www.mevzuat.gov.tr/" yazılır.
   Bedesten hız sınırı: IP başına yaklaşık 40 istek / 10 dk (bütçe dolunca yanıt 'yeniden_saat' verir) ve 10 istek / 30 sn; aynı turda 5'ten fazla çağrı göndermeyin, bu bir tempo kuralıdır, doğrulanacak madde sayısına sınır değildir; 429 alınca birkaç saniye bekleyin.
"""


def t_gerekce(args: Dict[str, Any]) -> Any:
    """mevzuat.gov.tr's gerekçe, and the Assembly's when there is none (T062)."""
    from sources import tbmm
    gid = str(args.get("gerekce_id") or "").strip()
    no = str(args.get("kanun_no") or "").strip()
    if gid:
        out = bedesten_mevzuat.gerekce(args)
        if no and isinstance(out, dict) and (out.get("error") or not (out.get("text") or "").strip()):
            tb = tbmm.gerekce_yolu(no, args.get("page"), args.get("page_chars"))
            tb["mevzuat_gov_tr"] = out.get("error") or "gerekçe metni boş"
            return tb
        if no and isinstance(out, dict) and "madde" not in (out.get("contains") or []):
            out["tbmm_yolu"] = ("Madde gerekçeleri TBMM sıra sayısında: mevzuat_gerekce(kanun_no='%s') ya da "
                                "kurum_karari_ara(kurum='tbmm', tur='kanun', kanun_no=%s)." % (no, no))
        return out
    if no:
        return tbmm.gerekce_yolu(no, args.get("page"), args.get("page_chars"))
    raise McpError("gerekce_id ya da kanun_no gerekli (gerekce_id mevzuat_ara sonucundan; boşsa kanun_no ile TBMM).")


def t_rehber(args: Dict[str, Any]) -> Any:
    from sources import normlar
    return {"guide": GUIDE, "normlar_uyarilari": normlar.UYARILAR,
            "baglayicilik": {"degerler": normlar.BAGLAYICILIK_DEGERLERI, "dayanaklar": normlar.BAGLAYICILIK_DAYANAGI,
                             "notlar": normlar.BAGLAYICILIK_NOTU},
            "kademeler": [{"kademe": k["tr"], "kademe_sira": k["sira"], "kademe_atfi": k["atif"],
                           "diller": {d: k[d] for d in normlar.DILLER}, "aciklama": k["aciklama"]}
                          for k in normlar.KADEMELER]}


# --------------------------------------------------------------------------- #
# Tool table                                                                   #
# --------------------------------------------------------------------------- #
def build_tools() -> List[Tool]:
    ic, mv, ay, uy, rg = bedesten_ictihat, bedesten_mevzuat, anayasa, uyusmazlik, resmi_gazete
    common_kurum_props = {
        "kurum": {"type": "string", "enum": KURUM_KEYS, "description": "Kurum anahtarı (kurum_listesi)"},
        "query": {"type": "string", "description": "Arama ifadesi (kuruma göre başlık / metin / konu)"},
        "page": {"type": "integer", "minimum": 1},
        "page_size": {"type": "integer"},
        "limit": {"type": "integer"},
        "date_from": {"type": "string", "description": "YYYY-MM-DD (kurum destekliyorsa)"},
        "date_to": {"type": "string"},
        "year": {"type": "integer", "description": "spk: bülten yılı; epdk/bddk/tihek/tbb_disiplin: karar yılı; sayistay: hesap yılı"},
        "decision_type": {"type": "string", "description": "rekabet: birlesme_devralma|rekabet_ihlali|muafiyet_menfi_tespit|ozellestirme|diger"},
        "decision_no": {"type": "string", "description": "rtuk: toplantı içindeki karar sırası; tbb_disiplin: karar ya da esas no"},
        "market": {"type": "string", "description": "epdk: elektrik|dogalgaz|petrol|lpg"},
        "issue": {"type": "integer", "description": "sigorta_tahkim: dergi sayısı"},
        "number": {"type": "integer", "description": "spk: bülten sayısı"},
        "tur": {"type": "string", "description": "ysk: karar|ilke; etik_kurulu: ihlal|ilke; hsk: disiplin|ilke; "
                                                 "tbmm: teklif|rapor|kanun; bddk: kurul_rg|kurul_diger (verilmezse "
                                                 "ikisi), genelge|rehber|hesap_plani|duzenleme|taslak|mulga (BDDK'nın "
                                                 "RG'de yayımlanmayan kendi belgeleri)"
                                                 # T070
                                                 "; titck: "
                                                 "ruhsat_iptal|kozmetik_guvensiz|referans_fiyat"},
        "kanun_no": {"type": "integer", "description": "tbmm (tur=kanun): kanun numarası"},
        "params": {"type": "object", "additionalProperties": True,
                   "description": "Kuruma özel diğer filtreler (kurum_listesi.search_params)"},
    }
    tools = [
        Tool("ictihat_ara", "Yargıtay, Danıştay, BAM (istinaf), yerel hukuk mahkemesi ve KYB kararlarını Bedesten'de arar; "
             "sonuçlar ilgiye göre sıralanır (en yeni için sort='yeni'). Soruyu mahkemenin kendi diliyle ve birkaç farklı "
             "ifadeyle arayın; aksi yöndeki kararı da arayın. İlk sayfada çıkmaması karar olmadığını göstermez. "
             "Liste metin içermez; ictihat_getir ile okuyun (onbellekte=true satırın metni önbellekte, Bedesten'e "
             "gidilmez). Hız sınırı yaklaşık 40 istek / 10 dk; kalan bütçe bedesten_butce alanında.", ic.SEARCH_SCHEMA, _wrap(t_ictihat_ara)),
        Tool("ictihat_getir", "Bedesten karar metnini getirir (sayfalı). document_id ictihat_ara'dan. Daha önce okunmuş "
             "karar yerel önbellekten gelir (onbellek=true), Bedesten'e yeniden gidilmez.", ic.GET_SCHEMA,
             _wrap(t_ictihat_getir)),
        Tool("ictihat_semantik_ara", "KEŞİF ARACI DEĞİLDİR: külliyatı aramaz. Her ifadenin ilgiye göre ilk sayfasındaki "
             "kararları okuyup doğal dil sorusuna göre yeniden sıralar. Soruyu mahkemenin kendi diliyle en çok 3 farklı "
             "ifadeyle gönderin (initial_keyword ve ifadeler; ör. 'işe iade', '\"geçerli neden\" fesih', "
             "'\"son çare\" ilkesi'): ifadeler sırayla aranır. Daha önce okunmuş kararlar önbellekten gelir (Bedesten "
             "isteği yok; aynı soru ikinci kez sorulunca yalnız aramalar Bedesten'e gider). Burada sonuç çıkmaması karar olmadığını "
             "göstermez; keşif için ictihat_ara. Yavaştır (~4 sn/yeni karar). Sorguyu müvekkil adı ve dosya bilgisi olmadan, hukuki sorunun genel hâliyle yazmanız yeterli.",
             {"type": "object", "properties": {
                 "query": {"type": "string", "description": "Doğal dil soru"},
                 "initial_keyword": {"type": "string", "description": "Bedesten'e gidecek ilk ifade (mahkemenin diliyle)"},
                 "ifadeler": {"type": "array", "items": {"type": "string"}, "maxItems": 3,
                              "description": "Mahkemenin diliyle başka ifadeler; initial_keyword ile birlikte en çok 3. "
                                             "Sırayla aranır, ilk sayfaların birleşimi okunur."},
                 "courts": {"type": "array", "items": {"type": "string", "enum": list(ic.COURT_TYPES)}},
                 "chamber": {"type": "string"}, "date_from": {"type": "string"}, "date_to": {"type": "string"},
                 "max_docs": {"type": "integer", "default": 5, "maximum": 10,
                              "description": "Okunacak karar sayısı; önbellektekiler de sayılır ama Bedesten isteği "
                                             "harcamaz. Listede daha aşağıdaki önbellek kararları ayrıca, ücretsiz sıralanır."}},
              "required": ["query"]}, _wrap(t_ictihat_semantik)),
        Tool("aym_ara", "Anayasa Mahkemesi norm denetimi (kind=norm) veya bireysel başvuru (kind=bireysel) kararlarını arar.",
             ay.SEARCH_SCHEMA, _wrap(ay.search)),
        Tool("aym_getir", "AYM karar tam metni (sayfalı).", ay.GET_SCHEMA, _wrap(ay.get)),
        Tool("uyusmazlik_ara", "Uyuşmazlık Mahkemesi kararlarını arar (adli–idari görev uyuşmazlıkları).", uy.SEARCH_SCHEMA, _wrap(uy.search)),
        Tool("uyusmazlik_getir", "Uyuşmazlık Mahkemesi karar PDF metni.", uy.GET_SCHEMA, _wrap(uy.get)),
        Tool("mevzuat_ara", "Mevzuat arar: kanun, KHK, CB kararnamesi/kararı/yönetmeliği/genelgesi, tüzük, kurum yönetmeliği, tebliğ, mülga. "
             "Varsayılan başlıkta; search_in='fulltext' ile metinde. Sorgu kelimesi olmadan da listeler "
             "(types ve/veya rg_date_from/rg_date_to). konu=… yerel bir ön elemedir: başlıkta konu adı "
             "geçmeyen mevzuatı ve torba kanunları (değiştirilen kanun adlarından) yakalar; sınırı şemada yazar.",
             mv.SEARCH_SCHEMA, _wrap(mv.search)),
        Tool("mevzuat_getir", "Mevzuat tam metni (sayfalı).", mv.GET_SCHEMA, _wrap(mv.get)),
        Tool("mevzuat_icindekiler", "Mevzuatın madde ağacı (madde başlıkları, madde_id'ler). number ile de çağrılır; "
             "compact=true, madde_from/madde_to ve heading_query çıktıyı küçültür. Tek madde için tr_mevzuat_madde_getir yeter.",
             mv.TOC_SCHEMA, _wrap(mv.toc)),
        Tool("mevzuat_madde_getir", "Madde metni + başlık + hazır atıf TEK ÇAĞRIDA: number=\"6769\", madde_no=\"120\" "
             "(ya da en çok 10 maddelik liste; \"geçici 1\", \"ek 3\", \"169/a\"). Bir maddeye atıf yapmadan ÖNCE bununla "
             "doğrulayın; olmayan madde NOT_FOUND döner, komşu madde değil. Eski madde_id kullanımı geçerli.",
             mv.MADDE_SCHEMA, _wrap(mv.article)),
        Tool("mevzuat_gerekce", "Kanun gerekçesi (genel gerekçe, komisyon raporları, madde gerekçeleri). gerekce_id "
             "mevzuat_ara sonucundan; boşsa ya da mevzuat.gov.tr gerekçe yayımlamamışsa kanun_no ile TBMM sıra "
             "sayısı (komisyon raporu, teklif ve gerekçesi) ya da teklif metni gelir.",
             {"type": "object", "properties": {"gerekce_id": {"type": "string"},
                                               "kanun_no": {"type": "string", "description": "Kanun numarası (ör. 7429): "
                                                            "gerekçe TBMM'den"},
                                               "page": {"type": "integer", "default": 1},
                                               "page_chars": {"type": "integer", "default": 8000}}},
             _wrap(t_gerekce)),
        Tool("mevzuat_icinde_ara", "Bir mevzuatın maddelerinde anahtar kelime arar (konu araması; madde numarasıyla madde "
             "bulmak için değil). Her sonuç kendi madde_no ve başlığını taşır; başlığı eşleşen madde önce gelir.",
             mv.WITHIN_SCHEMA, _wrap(mv.search_within)),
        Tool("mevzuat_guncellik", "Bir kanunun metnine henüz işlenmemiş değişikliği arar: Bedesten'de tabandan sonraki "
             "değiştiren mevzuat, AYM'nin RG'de yayımlanmış iptalleri (ertelemeli yürürlükle) ve Bedesten kapsam "
             "sınırından sonraki RG fihristi. Sonuca bağlanan cevapta çağrılır (görüş, dilekçe, 'güncel mi' sorusu, "
             "son değişiklik 180 günden yeniyse); her madde getirmede değil. 30 ile 80 sn sürer; bitmezse 'devam' "
             "alanındaki rg_date_from ile sürer.",
             mevzuat_guncellik.SCHEMA, _wrap(mevzuat_guncellik.guncellik)),
        Tool("resmi_gazete_fihrist", "Bir günün Resmî Gazete fihristi (bölüm + başlık + link). Kurul kararlarının yayım teyidi.",
             rg.SOURCE.search_schema, _wrap(rg.fihrist)),
        Tool("resmi_gazete_getir", "Resmî Gazete belge metni (fihrist url'sinden). HTML sayfada ek bağlantıları "
             "'ekler' olarak döner; ek PDF'inde sayfa sayısını ve metin katmanı olmayan (taranmış) sayfaları "
             "'taranmis_sayfalar' olarak bildirir.", rg.SOURCE.get_schema, _wrap(rg.get)),
        Tool("resmi_gazete_ek_sayfa", "Resmî Gazete ek PDF'inin TEK sayfası (tarife, cetvel, form). Metni olan "
             "sayfa metin döner; taranmış sayfa görüntü olarak döner, tutarları görüntüden siz okursunuz. "
             "Yalnız www.resmigazete.gov.tr adresleri.", rg.EK_SAYFA_SCHEMA, _wrap(rg.ek_sayfa)),
        Tool("resmi_gazete_tara", "Tarih aralığında (≤60 gün) fihrist tarar; gün başına bir istek. "
             "query harfi harfine arar; konu ise yerel bir ön eleme ile başlıkta konu adı geçmeyen "
             "kalemleri de yakalar ('Katı Yakıtların Kontrolü Yönetmeliği' -> enerji). En az biri gerekir.",
             {"type": "object", "properties": {
                 "query": {"type": "string", "description": "Harfi harfine terim araması"},
                 "konu": {"type": "string", "enum": ["enerji", "rekabet", "vergi", "icra"],
                          "description": "Konu ön elemesi (yerel, ağsız, ücretsiz). ÖN ELEMEDİR: "
                                         "ölçülen duyarlılık enerji %97, rekabet %100, vergi %93, "
                                         "icra %92 — yayım teyidi için kullanmayın."},
                 "esik": {"type": "number", "description": "Konu eşiği (varsayılan 0.20, ölçülmüştür); "
                                                           "0 süzgeci kapatır, skorlar yine döner"},
                 "tur": {"type": "string", "enum": ["ibk"],
                         "description": "ibk: yalnız Yargıtay ve Danıştay içtihadı birleştirme kararları (bölüm ve "
                                        "başlıktan; mahkeme, kurul, esas ve karar numarasıyla)"},
                 "date_from": {"type": "string"}, "date_to": {"type": "string"}}}, _wrap(rg.scan)),
        Tool("kurum_karari_ara", "Düzenleyici kurum kararlarında arama — tek arayüz: " + ", ".join(KURUM_KEYS) +
             ". Kuruma özel filtreler için kurum_listesi. kurum=\"aihm_ceviri\" AİHM kararlarının Adalet Bakanlığı "
             "Türkçe çevirileridir; Mahkemenin bağlayıcı metni ve künyesi (ECLI) ağ geçidinde echr_search ve "
             "echr_get_document ile HUDOC'tan okunur.", {"type": "object", "properties": common_kurum_props,
                                                             "required": ["kurum"]}, _wrap(t_kurum_ara)),
        Tool("kurum_karari_getir", "Kurum kararı / belgesi tam metni (sayfalı). id kurum_karari_ara sonucundan.",
             {"type": "object", "properties": {"kurum": {"type": "string", "enum": KURUM_KEYS}, "id": {"type": "string"},
                                               "page": {"type": "integer", "default": 1},
                                               "page_chars": {"type": "integer", "default": 8000}},
              "required": ["kurum", "id"]}, _wrap(t_kurum_getir)),
        Tool("kurum_listesi", "Desteklenen kurumlar, her birinin kapsamı, canlı/yerel durumu ve arama parametreleri.",
             {"type": "object", "properties": {}}, _wrap(t_kurum_listesi)),
        Tool("spk_bulten_icinde_ara", "Bir SPK haftalık bülteni içinde arar (bölüm bazında). bulten='2026/27'.",
             spk.WITHIN_SCHEMA, _wrap(spk.search_within)),
        Tool("semantik_ara", "Yerel indekste hibrit arama (BM25 + trigram + vektör). Kurum kararları, SPK bültenleri, "
             "Sigorta Tahkim dergileri — crawl edilmiş kadarıyla (status). kaynak='ictihat_onbellek': Arthur'un daha "
             "önce Bedesten'den okuduğu Yargıtay, Danıştay ve öteki mahkeme kararlarında anlamla arar; yalnız daha önce "
             "okunmuş kararlardır, külliyat değildir (içtihat araması için ictihat_ara). Sorguyu müvekkil adı ve dosya bilgisi olmadan, hukuki sorunun genel hâliyle yazmanız yeterli.",
             {"type": "object", "properties": {
                 "query": {"type": "string"},
                 "kaynak": {"type": "string", "enum": ["indeks", "ictihat_onbellek"], "default": "indeks",
                            "description": "indeks: kurum kararları indeksi; ictihat_onbellek: yalnız daha önce okunmuş "
                                           "mahkeme kararları"},
                 "kurum": {"type": "string", "enum": KURUM_KEYS, "description": "Tek kuruma daralt"},
                 "mode": {"type": "string", "enum": ["hybrid", "lexical", "semantic", "fuzzy"], "default": "hybrid"},
                 "limit": {"type": "integer", "default": 10, "maximum": 50},
                 "date_from": {"type": "string"}, "date_to": {"type": "string"},
                 "snippet_chars": {"type": "integer", "default": 400}},
              "required": ["query"]}, _wrap(t_semantik_ara)),
        Tool("belge_getir", "Yerel indeksteki belgenin tam metni (ref semantik_ara sonucundan).",
             {"type": "object", "properties": {"ref": {"type": "string"}, "page": {"type": "integer", "default": 1},
                                               "page_chars": {"type": "integer", "default": 8000}}, "required": ["ref"]},
             _wrap(t_belge_getir)),
        Tool("sirket_ara", "Türkiye Ticaret Sicili Gazetesi (TTSG) Resmî Gazete değildir: sicil ilanı tr_resmi_gazete_* "
             "araçlarıyla aranmaz. Şirket kimliği: GLEIF LEI kaydı ve MERSİS numarası (devlet sicil kaydı "
             "değildir), TTSG, MERSİS, İTO ve İZTO resmî sorgu bağlantıları ve sayfaya ne yazılacağı. İlan, ortak ya da yetkili getirmez: avukat "
             "TTSG'yi kendi e-Devlet girişiyle açar, yerel köprü (tr_ticaret_sicili_*) o sayfayı okur. Sorguya müvekkil adı "
             "yazmayın.",
             sirket.SCHEMA, _wrap(sirket.ara)),
        Tool("hukuk_arastirma_rehberi", "Hangi soru için hangi araç: mevzuat → içtihat → kurum kararı → RG teyidi akışı ve alıntı kuralları.",
             {"type": "object", "properties": {}}, _wrap(t_rehber)),
        Tool("status", "Kaynak sağlığı, yerel indeks doluluğu (kurum bazında), semantik arama durumu, hız sınırları.",
             {"type": "object", "properties": {}}, _wrap(t_status)),
    ]
    return tools


INSTRUCTIONS = """MADDE ATFI KURALI: Bir kanun maddesini (not, sözleşme, protokol, dilekçe veya karar gövdesi dâhil) yazmadan önce tr_mevzuat_madde_getir(number="6769", madde_no="120") ile metnini ve başlığını çekin; yanıttaki citation alanını birebir kullanın ve maddeye yüklediğiniz içeriğin (hakkın sahibi, şart, süre, sonuç) başlık ve metinle örtüştüğünü kontrol edin. Çekilemeyen maddeyi ezberden yazmayın; yerine açıkça "UYARI: veri çekilemedi, teyidiniz gerekli: https://www.mevzuat.gov.tr/" yazın.

arthur-tr-hukuk-mcp: Türk hukuku araştırma sunucusu (içtihat + mevzuat + 26 kurumun kararları + semantik arama).

ARAÇ AİLELERİ. `ictihat_*` Yargıtay/Danıştay/BAM/yerel/KYB · `aym_*` Anayasa Mahkemesi · `uyusmazlik_*` ·
`mevzuat_*` kanun–tebliğ, madde ağacı, gerekçe · `resmi_gazete_*` · `kurum_karari_*` (rekabet, epdk, spk, bddk,
kvkk, btk, gib, sigorta_tahkim, rtuk, tihek, tbb_disiplin, sayistay, reklam_kurulu, ysk, etik_kurulu, hsk, aihm_ceviri,
tbmm, bedk, titck, csgb_tsg; spor: tff_tahkim, tff_pfdk, tff_afdk, cas, fiba_bat; içtihadı birleştirme kararları
`resmi_gazete_tara(tur="ibk")` ile Resmî Gazete'den) · `semantik_ara` yerel indeks · `status`.
Spor kaynakları devlet kaynağı değildir: her sonuçtaki `nitelik` ve `uyari` satırı aktarılır; TFF kurul kararlarında
kesinlik 5894 sayılı Kanun m. 5 ve m. 6'dan `tr_mevzuat_madde_getir` ile okunur, ezberden yazılmaz. FIFA, UEFA,
İsviçre Federal Mahkemesi, öteki TFF kurulları, GSB Tahkim Kurulu, WADA ve TDMK kararları Arthur'da okunmaz: resmî
sayfayı verin, "karar yok" demeyin. `aihm_ceviri` Adalet Bakanlığının Türkçe çevirisidir: çevirinin
kendi nitelemesi ("gayri resmî çeviri") aynen aktarılır, "resmî çeviri" yazılmaz; bağlayıcı metin HUDOC'tadır (ağ
geçidinde `echr_search` ve `echr_get_document`), sonuçtaki
`kaynak` satırı aktarılır. `tbmm` yasama belgesidir: yürürlük yalnız Resmî Gazete'den
okunur, teklif ve rapor yürürlükte değildir, Resmî Gazete'de yayımlanmamış kanun yürürlükte değildir (`yururluk` alanı).
`etik_kurulu` ve `hsk` kurulların yayımladığı seçkidir, tam arşiv değildir (`kapsam`).
`sayistay` Temyiz Kurulu kararlarıdır (Daire ve Genel Kurul kararları yok). `reklam_kurulu` yerel indekstir: toplantı
bültenleri dosya dosya taranır. Kamu İhale Kurumunun kararları Arthur'da okunmaz (EKAP sorguları insan doğrulaması
ve girişe yönlendiren kota arkasındadır, Arthur doğrulamayı ve girişi kullanıcı adına yapmaz); düzenleyici kurul
kararları Resmî Gazete'dedir: `resmi_gazete_tara(query="Kamu İhale Kurulu", date_from, date_to)`.
EPDK lisans sicili, TÜRKPATENT, İSTAÇ ve Kamu Denetçiliği Kurumu bilinçli olarak YOK: resmi uçları buradan çalışmıyor (reCAPTCHA, DNS,
yurt dışından zaman aşımı). Bu kurumlar sorulursa bunu söyleyin; sonuç uydurmayın.
`bedk` Bilgi Edinme Değerlendirme Kurulu kararlarının kitaptaki seçkisidir, tam arşiv değildir. `titck`
listeleri sicil kaydıdır, kurum kararı değildir; TİTCK genelgeleri ve KGK Kurul kararları Arthur'da okunmuyor (resmî
sayfayı verin, "karar yok" demeyin). `csgb_tsg` idari görüş yazısıdır, yargı kararı değildir. Bu kaynakların her
yanıtındaki `uyari` satırı (üç dilde `uyari_diller`) aynen aktarılır.

İLK ÇAĞRI. Karmaşık soruda önce `hukuk_arastirma_rehberi`; sonuçlar ince göründüğünde `status`. Yüklenememiş
kaynak ERİŞİLEMEZ demektir, "karar yok" demek değildir. `unavailable: true`, `upstream_blocked: true` ya da `error` / `error_code`
taşıyan yanıtı boş sonuç gibi yorumlamayın; bilginin ardından "UYARI: veri çekilemedi, teyidiniz gerekli: <bağlantı>" yazın.

TEYİT BAĞLANTISI. Araç o belge için `source_url` döndürdüyse o adres; döndürmediyse kaynağın resmî giriş sayfası:
mevzuat https://www.mevzuat.gov.tr/ · Resmî Gazete https://www.resmigazete.gov.tr/ · Yargıtay
https://karararama.yargitay.gov.tr/ · Danıştay https://karararama.danistay.gov.tr/ · BAM ve yerel mahkeme
https://emsal.uyap.gov.tr/ · AYM https://kararlarbilgibankasi.anayasa.gov.tr/ (norm denetimi
https://normkararlarbilgibankasi.anayasa.gov.tr/) · Uyuşmazlık https://www.uyusmazlik.gov.tr/ · Rekabet
https://www.rekabet.gov.tr/ · EPDK https://www.epdk.gov.tr/ · SPK https://www.spk.gov.tr/ · BDDK
https://www.bddk.org.tr/ · KVKK https://www.kvkk.gov.tr/ · BTK https://www.btk.gov.tr/ · GİB https://www.gib.gov.tr/ ·
Sigorta Tahkim https://www.sigortatahkim.org.tr/ · RTÜK https://www.rtuk.gov.tr/ust-kurul-kararlari · TİHEK
https://www.tihek.gov.tr/kategori/pages/kararlar · TBB Disiplin Kurulu https://www.barobirlik.org.tr/disiplin-kararlari ·
Sayıştay https://www.sayistay.gov.tr/KararlarTemyiz · Reklam Kurulu
https://ticaret.gov.tr/tuketici/ticari-reklamlar/reklam-kurulu-kararlari · YSK https://www.ysk.gov.tr/tr/karar/listesi ·
Etik Kurulu https://www.etik.gov.tr/kararlar/etik-ihlal-kararlari/ · HSK https://www.hsk.gov.tr/disiplin-kararlari_4242 ·
BEDK https://bedk.adalet.gov.tr/ · EPDK sicili https://www.epdk.gov.tr/Detay/Icerik/3-0-226/web-servisler ·
TİTCK https://www.titck.gov.tr/ · KGK https://www.kgk.gov.tr/DynamicContentDetail/5115/Kurul-Kararlar%C4%B1 ·
ÇSGB https://www.csgb.gov.tr/cgm/yayinlar/toplu-sozlesme-gorusleri/ ·
AİHM çevirileri https://inhak.adalet.gov.tr/Home/TumHaberler/3 (bağlayıcı metin https://hudoc.echr.coe.int) · TBMM
https://www.tbmm.gov.tr/yasama/kanun-teklifleri · İBK kararları Resmî Gazete https://www.resmigazete.gov.tr/ · TFF
kurulları https://www.tff.org/default.aspx?pageID=445 (PFDK pageID=238, AFDK pageID=623) · CAS
https://www.tas-cas.org/en/jurisprudence/recent-decisions · FIBA BAT
https://about.fiba.basketball/en/services/basketball-arbitral-tribunal/bat-awards. Derin bağlantı tahminle kurulmaz; "[doğrulayın]" türü etiket kullanılmaz.

ALINTI. Her sonuçtaki `citation` alanı birebir kullanılır; esas/karar numarası, tarih ve RG künyesi ezberden
yazılmaz. `source_url` olmayan belgeler için URL uydurulmaz. Özelge bağlayıcı değildir. Karar listeleri metin
içermez: yorum yapmadan önce `*_getir` ile metni okuyun.

İÇTİHAT ARAMASI. `ictihat_ara` ilgiye göre sıralar; güncel uygulama için aynı sorguyu sort="yeni" ile de çalıştırın.
Soruyu mahkemenin kendi diliyle kurun ve en az üç farklı ifadeyle arayın; bulduğunuz ilgili kararın kalıp cümlesini
tırnak içinde yeniden aratın. İstenen sonucu destekleyen kararla yetinmeyin, aksi yöndeki kararı da arayın ve yazın.
`ictihat_semantik_ara` keşif aracı değildir; mahkemenin diliyle en çok 3 ifade alır, her birinin ilk sayfasını sırayla okur.
`semantik_ara(kaynak="ictihat_onbellek")` yalnız daha önce okunmuş kararlarda arar; `kapsam_uyarisi` satırını kullanıcının dilinde aktarın. "Karar bulunamadı" derken kaç sorgu, hangi
ifadeler ve kaç adaydan kaçının okunduğunu yazın: bulunamaması kararın olmadığını göstermez. Kıyasla ya da genel
hükümden varılan sonucu yerleşik içtihat gibi sunmayın. Ayrıntı: `hukuk_arastirma_rehberi`.

MEVZUAT GÜNCELLİĞİ. Metin Bedesten'den okunur; Bedesten'de yoksa Resmî Gazete, teyit için mevzuat.gov.tr
bağlantısı; bulunamadı uyarısı kullanıcının dilinde yazılır (`uyari_diller`: tr, az, en). Kaynaklar çelişirse önce
RG, sonra Bedesten; çelişki cevapta söylenir. Sonuca bağlanan
cevapta (görüş, dilekçe, "güncel mi" sorusu ya da `last_applied_change` 180 günden yeniyse) `mevzuat_guncellik`
çağrılır; adaylar "metne henüz işlenmemiş olabilir" diye, RG künyesi ve yürürlük tarihiyle yazılır. `eksik` alanı
doluysa "değişiklik yok" denmez.

NORMLAR HİYERARŞİSİ. Mevzuat ve Resmî Gazete yanıtlarındaki her mevzuat kaydı `kademe` taşır (1 Anayasa, 2 milletlerarası
andlaşma, 3 kanun ve kanun hükmündeki normlar, 4 olağan CBK, 5 tüzük, 6 yönetmelik, 7 adsız düzenleyici işlem, 8 birel
işlem; çıkarılamazsa "belirsiz"); kademe resmî kaynaktan okunur, tahmin edilmez. Birden çok kademeden norm dönen soruda
cevap üst kademeden başlar; alt norm `dayanak` alanındaki üst normla birlikte gösterilir. Alt norm üst normu daraltıyor ya
da genişletiyor görünürse bunu kesin hüküm olarak değil "aykırılık şüphesi" uyarısıyla yazın; alt norm kişi lehine ek
güvence getiriyorsa ayrıca not edin, norm kendiliğinden geçersiz sayılmaz. Aynı kademedeki çatışmada `sonraki_hukum`
işareti yalnız RG tarihindendir; "özel hüküm" değerlendirmesini kendi değerlendirmeniz diye işaretleyin; iki ölçüt ters
yöne gidiyorsa seçim yapmayın, iki hükmü yan yana koyup "karar avukatındır" deyin. Olağan CBK'da `kademe_notu`ndaki
m. 104/17 kurallarını, temel hak andlaşmasında m. 90/5 son cümlesini aktarın; `temel_hak_niteligi: belirsiz` ise bunu
söyleyin. Uyarıların üç dilli metni `hukuk_arastirma_rehberi` yanıtında (`normlar_uyarilari`); kullanıcının dilinde aynen
kullanın. Her karar `baglayicilik` taşır: AYM kararı (Anayasa m. 153/6) ile Yargıtay ve Danıştay içtihadı birleştirme
kararları (2797 m. 45/5, 2575 m. 40/4) bağlayıcıdır; Uyuşmazlık Mahkemesi kararı verildiği uyuşmazlıkta bağlayıcı,
benzer başka işlerde yol göstericidir (2247 m. 28/2 ve m. 29, Anayasa m. 158/1); öteki kararlar yol göstericidir,
çıkarılamazsa "belirsiz"; bağlayıcı kararı öne koyun, kısaltılmış listede de düşmez. Madde dipnotundaki AYM iptali `iptal` alanındadır: iptal yürürlüğe
girdiyse o kısım yürürlükte değildir; ertelenmişse "iptal edildi, yürürlükten kalkacağı tarih X" yazın; iptal edilmiş
hükmü yürürlükte gibi göstermeyin.

ŞİRKET VE TİCARET SİCİLİ. `sirket_ara` şirket kimliğini (GLEIF LEI, MERSİS no) ve
TTSG, MERSİS, İTO, İZTO resmî sorgu bağlantılarını verir. Ticaret Sicili Gazetesi (TTSG) Resmî Gazete değildir:
sicil ilanı `resmi_gazete_*` ile aranmaz. İlan, ortak ve yetkili bu sunucudan gelmez: avukat TTSG, MERSİS ya da İTO
sayfasını kendi girişiyle açar, yerel köprü (`tr_ticaret_sicili_*`, arthur-uyap) yalnız o sayfayı okur; köprü yoksa
resmî sorgu bağlantısı verilir. LEI kaydı devlet sicil kaydı değildir; `etiket` alanı aynen aktarılır. Teyit:
TTSG https://www.ticaretsicil.gov.tr/ · MERSİS https://mersis.ticaret.gov.tr/ · GLEIF https://search.gleif.org/.

HIZ. Bedesten (içtihat + mevzuat) IP başına yaklaşık 40 istek / 10 dk ve 10 istek / 30 sn; aynı turda 5'ten fazla çağrı göndermeyin, bu bir tempo kuralıdır, doğrulanacak madde sayısına sınır değildir; `retry: true`
gelirse birkaç saniye bekleyip yineleyin. `kaynak_butcesi: "dolu"` gelirse yeniden denemeyin: `hata_diller` metnini kullanıcının dilinde
ve `yeniden_saat` ile aktarın, UYARI satırını yazın; daha önce okunmuş kararlar (ictihat_getir, semantik_ara(kaynak="ictihat_onbellek"))
bu sürede de okunur. Kalan bütçe `bedesten_butce` alanında (status, ictihat_ara, ictihat_semantik_ara). ictihat_semantik_ara yeni okunan karar başına ~4 sn sürer; önbellekteki karar beklemez.

SEMANTİK. `semantik_ara` yalnız yerel indekse (crawl edilmiş kurum kararları, SPK bültenleri, Sigorta Tahkim
dergileri, Reklam Kurulu bültenleri) bakar ve `retrieval.semantic` alanıyla vektör kanalının açık olup olmadığını söyler;
"off" ise sonuçlar anahtar kelime eşleşmesidir.
"""


# Module-level tool table so an aggregator (arthurlegal-mcp) can import this
# file, adopt every tool under a `tr_` prefix and fold `status` into its own.
TOOLS = build_tools()
_t_status = t_status   # the aggregator looks for this name when composing its status


if __name__ == "__main__":
    tools = TOOLS
    sys.stderr.write("arthur-tr-hukuk-mcp %s: %d araç, %d kaynak (%d yüklenemedi), indeks %s\n" % (
        __version__, len(tools), len(sources.load_all()), len(sources.failed()), INDEX_PATH))
    run(tools, name="arthur-tr-hukuk-mcp", version=__version__, instructions=INSTRUCTIONS)
