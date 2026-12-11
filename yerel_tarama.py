"""Beş yerel indeksin haftalık taraması (Hollanda, Finlandiya, İspanya, Polonya, İrlanda).

Bu indeksler imaja gömülüdür (``baked/<ad>.db``); GitHub'ın makinelerinde yoktur. Türk kurum taramasındaki
gibi küçük bir kayıt onların yerini tutar: ``<ad>/ek/parmak.json.gz``, bilinen her ref ve o belgenin tarama
biçimindeki parmak izi (``indeks_ek._parmak``, ilk 16 hane). Tarama kaynağı boş bir geçici indekse tarar,
parmağı kayıttakinden farklı ya da kayıtta olmayan belgeleri bir ek dosyasına yazar
(``<ad>/ek/YYYY-MM-DD[-N].jsonl.gz``, ``indeks_ek.py`` biçimi), kaydı günceller. Sunucu açılışta eki gömülü
indeksin üstüne işler (``start.sh``). Dağıtım yalnız ``*.jsonl.gz`` ve ``kayit.json.gz`` alır; bu kayıt
imaja girmez, yalnız taramanın işine yarar.

Her indeks kendi yoluyla taranır (README "Indexes" tablosundaki kapsam):

* ``nl-rechtspraak-mcp``: kararlar eklemelidir (ECLI tekil). Kayıttaki kapsamın son gününden 14 gün geri
  (geç yayımlanan kararlar için) bugüne kadar gün gün, özetler.
* ``fi-finlex-mcp``: güncel (konsolide) metinler yerinde değişir. 2025'ten bu yıla bütün ``statute-consolidated``
  listesi; parmak değişen metin değişmiştir.
* ``es-boe-mcp``: konsolide mevzuatın üst verisi (~13 istek). Kayıttaki parmak, metin başı olmadan üst
  verinin parmağıdır; yeni ya da üst verisi değişen her kanunun metin başı (ilk 8.000 karakter) ayrıca okunur.
  Metin başı okunamayan kanun bu ekte yer almaz, kaydı değişmez: sonraki koşu yeniden dener.
* ``pl-sejm-mcp``: Dziennik Ustaw 2015'ten bu yıla, başlık, tür, kurum, anahtar sözcükler ve yürürlük bayrağı
  (eski kanunların bayrağı da değişir).
* ``ie-statutebook-mcp``: kanunlar kabul edildiği hâliyle durur; geçen yıl ve bu yıl taranır.

Nazik: aynı sunucuya iki istek arası en az 1 sn (``--aralik``). Hiçbir indekste belge silinmez.

Değişiklik olmasa da her başarılı koşu bir ek dosyası yazar (0 belge, yalnız ``durum.last_crawl``): ``status``
``last_crawl``'ı en yeni ekten okur, denetim de onu. Bir koşu yarıda kalırsa hiçbir şey yazılmaz.

    python yerel_tarama.py kayit --indeks canli/pl-sejm-mcp.db --ad pl-sejm-mcp --cikti VERI
    python yerel_tarama.py tara --ad pl-sejm-mcp --veri VERI --cikti CIKTI [--kuru]
    python yerel_tarama.py dogrula VERI/pl-sejm-mcp/ek/parmak.json.gz

Bir komut bir indeks: arka uçların modül adları aynı (``crawl``, ``retrieval``), aynı süreçte ikisi yüklenmez.
Yalnız standart kütüphane.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import importlib
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import indeks_ek

KOK = os.path.dirname(os.path.abspath(__file__))
PARMAK_ADI = "parmak.json.gz"
PARMAK_SURUM = 1
PARMAK_SINIRI = 16 * 1024 * 1024          # sıkışık bayt
PARMAK_ACIK_SINIRI = 128 * 1024 * 1024    # açılmış bayt
PARMAK_BELGE_SINIRI = 2_000_000
_PARMAK_ALANLARI = frozenset(("parmak", "indeks", "guncelleme", "belge", "kapsam", "ozet"))
_HEX16 = re.compile(r"^[0-9a-f]{16}$")
_GUN = re.compile(r"^\d{4}-\d{2}-\d{2}$")

INDEKSLER = ("nl-rechtspraak-mcp", "fi-finlex-mcp", "es-boe-mcp", "pl-sejm-mcp", "ie-statutebook-mcp")
NL_GERI_GUN = 14          # geç yayımlanan kararlar için kapsamın sonundan geri
FI_ILK_YIL = 2025
PL_ILK_YIL = 2015
# es-boe-mcp/crawl.py ile aynı (orada modül sabiti; burada kayıt kurarken modülü yüklemeden de lazım).
ES_METIN_IMI = "\n\n[texto consolidado, inicio]\n"
_ES_DURUMLAR = ("vigente", "derogada", "anulada")


class TaramaHatasi(RuntimeError):
    """Tarama tamamlanamadı: hiçbir şey yazılmaz."""


# --------------------------------------------------------------------------- #
# Tarama biçimi ve parmak                                                       #
# --------------------------------------------------------------------------- #
def tarama_bicimi(ad: str, belge: Dict[str, Any]) -> Dict[str, Any]:
    """Belgenin, haftalık taramanın boş indekste kuracağı hâli.

    İspanya dışında indeksteki belgeyle aynıdır. İspanya'da tarama yalnız üst veriyi okur: metin başı
    (``ES_METIN_IMI`` sonrası) ve ``text_chars`` yoktur; durum, metin başına bakılmadan BOE'nin liste
    bayrağıdır (crawl.act_status boş metinle: 'vigente', 'derogada', 'anulada' hep 'vigente')."""
    if ad != "es-boe-mcp":
        return belge
    b = dict(belge)
    b["body"] = (b.get("body") or "").split(ES_METIN_IMI, 1)[0]
    meta = dict(b.get("meta") or {})
    meta.pop("text_chars", None)
    b["meta"] = meta
    if (b.get("status") or "") in _ES_DURUMLAR:
        b["status"] = "vigente"
    return b


def parmak(ad: str, belge: Dict[str, Any]) -> str:
    b = tarama_bicimi(ad, belge)
    degerler = [json.dumps(b.get("meta") or {}, ensure_ascii=False) if alan == "meta" else b.get(alan, "")
                for alan in indeks_ek.ALANLAR]
    return indeks_ek._parmak(degerler)[:16]


def _belgeler(db: sqlite3.Connection) -> List[Dict[str, Any]]:
    satirlar = db.execute("SELECT %s FROM docs ORDER BY id" % ", ".join(indeks_ek.ALANLAR)).fetchall()
    return [indeks_ek._satirdan(s) for s in satirlar]


# --------------------------------------------------------------------------- #
# Kayıt (parmak.json.gz)                                                        #
# --------------------------------------------------------------------------- #
def parmak_oku(yol: str, ad: Optional[str] = None) -> Dict[str, Any]:
    kayit = indeks_ek._json(indeks_ek._gz_oku(yol, PARMAK_SINIRI, PARMAK_ACIK_SINIRI))
    if not isinstance(kayit, dict) or set(kayit) != _PARMAK_ALANLARI or kayit.get("parmak") != PARMAK_SURUM:
        raise indeks_ek.EkHatasi("parmak kaydının biçimi bilinmiyor")
    if kayit["indeks"] not in INDEKSLER or (ad and kayit["indeks"] != ad):
        raise indeks_ek.EkHatasi("parmak kaydı başka indeksin (%r)" % kayit.get("indeks"))
    if not isinstance(kayit["guncelleme"], str) or len(kayit["guncelleme"]) > 40:
        raise indeks_ek.EkHatasi("parmak kaydında güncelleme zamanı geçersiz")
    kapsam = kayit["kapsam"]
    if not isinstance(kapsam, dict) or set(kapsam) - {"bas", "son"} or any(
            not isinstance(v, str) or not _GUN.match(v) for v in kapsam.values()):
        raise indeks_ek.EkHatasi("parmak kaydında kapsam geçersiz")
    ozet = kayit["ozet"]
    if not isinstance(ozet, dict) or len(ozet) > PARMAK_BELGE_SINIRI:
        raise indeks_ek.EkHatasi("parmak kaydında özet geçersiz")
    for ref, iz in ozet.items():
        if not ref or len(ref) > indeks_ek._SINIR["ref"] or not isinstance(iz, str) or not _HEX16.match(iz):
            raise indeks_ek.EkHatasi("parmak kaydında geçersiz girdi")
    if not indeks_ek._tamsayi(kayit["belge"]) or kayit["belge"] != len(ozet):
        raise indeks_ek.EkHatasi("parmak kaydı %r belge diyor, %d ref var" % (kayit.get("belge"), len(ozet)))
    return kayit


def parmak_yaz(yol: str, kayit: Dict[str, Any]) -> None:
    kayit = dict(kayit, belge=len(kayit["ozet"]))
    os.makedirs(os.path.dirname(yol) or ".", exist_ok=True)
    indeks_ek._gz_yaz(yol, [json.dumps(kayit, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                             .encode("utf-8")])
    parmak_oku(yol, kayit["indeks"])


def _nl_kapsam(metin: str) -> Dict[str, str]:
    """``2026-10-05..2026-10-25 (summaries) | ...`` → en erken ve en geç gün."""
    gunler = re.findall(r"(\d{4}-\d{2}-\d{2})\.\.(\d{4}-\d{2}-\d{2})", metin or "")
    if not gunler:
        return {}
    return {"bas": min(g[0] for g in gunler), "son": max(g[1] for g in gunler)}


def kayit_kur(indeks: str, ad: str) -> Dict[str, Any]:
    """Bir indeksin (canlıdaki hâli: gömülü taban + uygulanmış ekler) parmak kaydı."""
    if ad not in INDEKSLER:
        raise indeks_ek.EkHatasi("bilinmeyen indeks: %s" % ad)
    db = indeks_ek.salt_okunur(indeks)
    try:
        ozet = {b["ref"]: parmak(ad, b) for b in _belgeler(db)}
        durum = indeks_ek._durum(db)
    finally:
        db.close()
    kapsam = _nl_kapsam(durum.get("coverage", "")) if ad == "nl-rechtspraak-mcp" else {}
    return {"parmak": PARMAK_SURUM, "indeks": ad, "guncelleme": durum.get("last_crawl", ""),
            "belge": len(ozet), "kapsam": kapsam, "ozet": ozet}


# --------------------------------------------------------------------------- #
# Tarama                                                                        #
# --------------------------------------------------------------------------- #
def _arka_uc(ad: str):
    """Arka ucun crawl modülü (kendi klasöründen)."""
    klasor = os.path.join(KOK, ad)
    if klasor not in sys.path:
        sys.path.insert(0, klasor)
    for modul in ("crawl", "retrieval"):
        yuklu = sys.modules.get(modul)
        if yuklu is not None and not os.path.abspath(getattr(yuklu, "__file__", "")).startswith(klasor):
            raise TaramaHatasi("aynı süreçte başka arka ucun %s modülü yüklü" % modul)
    return importlib.import_module("crawl")


def _gun(t: float) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(t))


def kapsam_plani(ad: str, kayit: Dict[str, Any], simdi: float) -> Dict[str, Any]:
    """Bu koşuda neyin taranacağı (yan etkisiz; testler de kullanır)."""
    yil = time.gmtime(simdi).tm_year
    if ad == "nl-rechtspraak-mcp":
        son = kayit["kapsam"].get("son") or _gun(simdi - 7 * 86400)
        bas = (_dt.date.fromisoformat(son) - _dt.timedelta(days=NL_GERI_GUN)).isoformat()
        return {"bas": bas, "son": _gun(simdi)}
    if ad == "fi-finlex-mcp":
        return {"yil_bas": FI_ILK_YIL, "yil_son": yil}
    if ad == "pl-sejm-mcp":
        return {"yil_bas": PL_ILK_YIL, "yil_son": yil}
    if ad == "ie-statutebook-mcp":
        return {"yil_bas": yil - 1, "yil_son": yil}
    return {}


def _tara_bos_indekse(ad: str, crawl, idx, plan: Dict[str, Any], aralik: float) -> None:
    if ad == "nl-rechtspraak-mcp":
        crawl.crawl(idx, plan["bas"], plan["son"], pause=aralik)
    elif ad == "fi-finlex-mcp":
        crawl.crawl(idx, "statute-consolidated", plan["yil_bas"], plan["yil_son"], pause=aralik)
    elif ad == "es-boe-mcp":
        crawl.crawl(idx, pause=aralik)
    elif ad == "pl-sejm-mcp":
        crawl.crawl(idx, "DU", plan["yil_bas"], plan["yil_son"], pause=aralik)
    elif ad == "ie-statutebook-mcp":
        crawl.crawl(idx, plan["yil_bas"], plan["yil_son"], pace=aralik)


def secilenler(ad: str, taranan: Sequence[Dict[str, Any]], ozet: Dict[str, str]) -> List[Dict[str, Any]]:
    """Kayıtta olmayan ya da parmağı değişmiş belgeler, taramadaki sırayla."""
    return [b for b in taranan if ozet.get(b["ref"]) != parmak(ad, b)]


def es_tamamla(belgeler: Sequence[Dict[str, Any]], metin_basi: Callable[[str], str],
               durum_hesapla: Callable[[str, str], str], aralik: float,
               uyu: Callable[[float], None] = time.sleep) -> Tuple[List[Dict[str, Any]], List[str]]:
    """İspanya: seçilen her kanuna metin başını ekler (crawl.backfill_text ile aynı biçim).
    Okunamayanlar ikinci listede döner; ekte yer almazlar."""
    tamam, olmayan = [], []
    for i, belge in enumerate(belgeler):
        if i:
            uyu(aralik)
        try:
            bas = metin_basi(belge["ref"])
        except Exception as exc:  # noqa: BLE001 - bir kanun ötekileri durdurmasın
            olmayan.append("%s: %s" % (belge["ref"], str(exc)[:200]))
            continue
        b = dict(belge)
        meta = dict(b["meta"])
        meta["text_chars"] = len(bas)
        b["meta"] = meta
        if bas:
            b["body"] = b["body"].split(ES_METIN_IMI, 1)[0] + ES_METIN_IMI + bas
            b["status"] = durum_hesapla(b["status"], bas)
        tamam.append(b)
    return tamam, olmayan


def tara(ad: str, veri: str, cikti: str, kuru: bool = False, tarih: Optional[str] = None,
         aralik: float = 1.0, simdi: Optional[float] = None, crawl=None) -> Dict[str, Any]:
    if ad not in INDEKSLER:
        raise TaramaHatasi("bilinmeyen indeks: %s" % ad)
    t0 = time.time()
    simdi = simdi if simdi is not None else t0
    tarih = tarih or _gun(simdi)
    ek_klasoru = os.path.join(veri, ad, "ek")
    kayit_yolu = os.path.join(ek_klasoru, PARMAK_ADI)
    if not os.path.isfile(kayit_yolu):
        raise TaramaHatasi("parmak kaydı yok: %s/ek/%s (README 'Index updates')" % (ad, PARMAK_ADI))
    kayit = parmak_oku(kayit_yolu, ad)
    crawl = crawl or _arka_uc(ad)
    plan = kapsam_plani(ad, kayit, simdi)
    is_klasoru = tempfile.mkdtemp(prefix="yerel-tarama-")
    try:
        idx = crawl.Index(os.path.join(is_klasoru, "tarama.db"))
        _tara_bos_indekse(ad, crawl, idx, plan, aralik)
        taranan = _belgeler(idx.db)
        idx.db.close()
    finally:
        shutil.rmtree(is_klasoru, ignore_errors=True)
    if not taranan:
        raise TaramaHatasi("kaynak hiç kayıt döndürmedi (erişim engeli ya da sayfa yapısı değişti?)")

    secilen = secilenler(ad, taranan, kayit["ozet"])
    okunamayan: List[str] = []
    if ad == "es-boe-mcp" and secilen:
        client = crawl.BoeClient()
        secilen, okunamayan = es_tamamla(secilen, lambda ref: crawl.text_head(client, ref),
                                         crawl.act_status, aralik)
    yeni_n = sum(1 for b in secilen if b["ref"] not in kayit["ozet"])
    durum = {"last_crawl": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(simdi))}
    kapsam = dict(kayit["kapsam"])
    if ad == "nl-rechtspraak-mcp":
        kapsam = {"bas": min(kapsam.get("bas") or plan["bas"], plan["bas"]), "son": plan["son"]}
        durum["coverage"] = "%s..%s (summaries)" % (kapsam["bas"], kapsam["son"])
    baslik = {"ek": indeks_ek.SURUM, "indeks": ad, "tarih": tarih,
              "uretim": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              "belge": len(secilen), "yeni": yeni_n, "degisen": len(secilen) - yeni_n, "durum": durum}
    yeni_ozet = dict(kayit["ozet"])
    for b in secilen:
        yeni_ozet[b["ref"]] = parmak(ad, b)
    ozet = {"indeks": ad, "taranan": len(taranan), "belge": len(secilen), "yeni": yeni_n,
            "degisen": len(secilen) - yeni_n, "okunamayan": okunamayan[:20], "kapsam": plan, "dosya": "",
            "sure_sn": round(time.time() - t0, 1), "kuru": kuru}
    if kuru:
        return ozet
    mevcut = indeks_ek.ek_dosyalari(ek_klasoru) if os.path.isdir(ek_klasoru) else []
    dosya_adi = indeks_ek.sonraki_ad([os.path.basename(m) for m in mevcut], tarih)
    hedef = os.path.join(cikti, ad, "ek")
    os.makedirs(hedef, exist_ok=True)
    indeks_ek.dosya_yaz(os.path.join(hedef, dosya_adi), baslik, secilen)
    indeks_ek.dosya_oku(os.path.join(hedef, dosya_adi), ad)
    parmak_yaz(os.path.join(hedef, PARMAK_ADI), {
        "parmak": PARMAK_SURUM, "indeks": ad, "guncelleme": durum["last_crawl"], "belge": len(yeni_ozet),
        "kapsam": kapsam, "ozet": yeni_ozet})
    ozet["dosya"] = dosya_adi
    return ozet


# --------------------------------------------------------------------------- #
# Komut satırı                                                                  #
# --------------------------------------------------------------------------- #
def _github_cikti(ozet: Dict[str, Any]) -> None:
    yol = os.environ.get("GITHUB_OUTPUT")
    if yol:
        with open(yol, "a", encoding="utf-8") as fh:
            fh.write("dosya=%s\nbelge=%s\n" % (ozet.get("dosya", ""), ozet.get("belge", 0)))
    ozet_yolu = os.environ.get("GITHUB_STEP_SUMMARY")
    if ozet_yolu:
        with open(ozet_yolu, "a", encoding="utf-8") as fh:
            fh.write("### %s\n\n```json\n%s\n```\n" % (ozet["indeks"], json.dumps(ozet, ensure_ascii=False,
                                                                                  indent=1)))


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    alt = ap.add_subparsers(dest="komut", required=True)
    k = alt.add_parser("kayit", help="bir indeksin parmak kaydını kurar")
    k.add_argument("--indeks", required=True)
    k.add_argument("--ad", required=True, choices=INDEKSLER)
    k.add_argument("--cikti", required=True, help="kök klasör; kayıt <cikti>/<ad>/ek/ altına yazılır")
    t = alt.add_parser("tara", help="kaynağı tarar, ek dosyası ve güncel kaydı yazar")
    t.add_argument("--ad", required=True, choices=INDEKSLER)
    t.add_argument("--veri", required=True, help="veri/ek dalının kopyası")
    t.add_argument("--cikti", required=True)
    t.add_argument("--kuru", action="store_true", help="hiçbir şey yazmadan yalnız rapor")
    t.add_argument("--tarih", help="YYYY-MM-DD (varsayılan bugün, UTC)")
    t.add_argument("--aralik", type=float, default=1.0, help="aynı sunucuya iki istek arası en az sn")
    d = alt.add_parser("dogrula", help="parmak kayıtlarını denetler, yazmaz")
    d.add_argument("dosyalar", nargs="+")
    d.add_argument("--ad", choices=INDEKSLER)
    args = ap.parse_args(argv)
    try:
        if args.komut == "kayit":
            kayit = kayit_kur(args.indeks, args.ad)
            yol = os.path.join(args.cikti, args.ad, "ek", PARMAK_ADI)
            parmak_yaz(yol, kayit)
            print(json.dumps({"indeks": args.ad, "belge": kayit["belge"], "kapsam": kayit["kapsam"],
                              "yol": yol}, ensure_ascii=False))
        elif args.komut == "tara":
            ozet = tara(args.ad, args.veri, args.cikti, kuru=args.kuru, tarih=args.tarih, aralik=args.aralik)
            _github_cikti(ozet)
            print(json.dumps(ozet, ensure_ascii=False, indent=1))
        else:
            for yol in args.dosyalar:
                kayit = parmak_oku(yol, args.ad)
                print("%s: %s, %d belge" % (yol, kayit["indeks"], kayit["belge"]))
    except (indeks_ek.EkHatasi, TaramaHatasi, OSError) as exc:
        sys.stderr.write("hata: %s\n" % exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
