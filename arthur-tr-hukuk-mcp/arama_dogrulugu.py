"""Arama doğruluk testi: cevabı önceden bilinen sorularda doğru kayıt ilk sıralarda mı?

Duman testi (duman_testi.py) "kaynak cevap veriyor mu" sorusuna bakar; bu test "doğru kaydı getiriyor mu"
sorusuna. 0.8.0'a kadar içtihat araması kaynağa tarihe göre sıralatıyordu: duman testi her gün yeşildi,
konuyu çözen kararlar ise ilk sayfaya hiç gelmiyordu (mcp #70). Kalemler arama_kalemleri.json'da; her biri bir araç
çağrısı ve ilk_n sonuçta görünmesi gereken kayıtlar. Her kalemin sonucu:

  GECTI    beklenen kayıtlardan en az en_az kadarı ilk_n sonuçta
  KALDI    kaynak cevap verdi ama beklenen kayıtlar ilk_n sonuçta yok (boş liste dahil)
  ERISIM   kaynak o an cevap vermedi (zaman aşımı, bağlantı, 5xx, unavailable): sıralama ölçülemedi
  HATA     diğer her şey (araç yok, yanıt ayrıştırılamadı)

Yalnız standart kütüphane; istemci duman_testi.Istemci. Bedesten hız sınırı (10 istek / 30 sn) için
çağrılar sırayla ve arada bekleyerek yapılır. Dil modeli kullanılmaz.

  python arama_dogrulugu.py --url http://127.0.0.1:8000/mcp            # arka uç tek başına (CI)
  python arama_dogrulugu.py ... --json sonuc.json --kalem ictihat-haciz-takas

Çıkış kodu: hepsi GECTI ise 0; yalnız ERISIM varsa 2; KALDI ya da HATA varsa 1.

``"yerel_indeks": true`` taşıyan kalem yerel indeksi olan bir uçta ölçülür (Reklam Kurulu gibi canlı araması
olmayan kurumlar); CI'da açılan arka ucun indeksi boştur, bu kalemler ``--yerel-indeks`` verilmedikçe koşmaz.
Günlük koşu: .github/workflows/arama-dogrulugu.yml. Dağıtım kapısı: .github/workflows/fly-dagitim.yml.

``"arka_uc"`` kalemin hangi arka uçta ölçüldüğünü söyler (ağ geçidindeki önekiyle: ``ch`` İsviçre, ``us`` ABD);
alan yoksa ``tr``. Varsayılan koşu yalnız TR kalemlerini seçer; öteki arka uç kendi ucunda ``--arka-uc`` ile
koşar (T090). Ağ geçidinde ``--gecit --arka-uc hepsi`` her kalemin aracına kendi arka ucunun önekini koyar:

  python arama_dogrulugu.py --url http://127.0.0.1:8072/mcp --arka-uc ch       # ch-fedlex-mcp tek başına
  python arama_dogrulugu.py --url https://…/mcp --gecit --arka-uc hepsi        # ağ geçidi, bütün kalemler
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import time
import urllib.error
from typing import Any, Dict, List, Optional

from duman_testi import Istemci, _sinif

KALEMLER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "arama_kalemleri.json")
BEKLEME_SN = 3.5  # Bedesten: 10 istek / 30 sn, kova mevzuatla ortak


def _norm(deger: Any) -> str:
    metin = str(deger if deger is not None else "").replace("İ", "i").replace("I", "ı").lower()
    return " ".join(metin.split())


def _adim(deger: Any, parca: str) -> Any:
    """Noktalı yolun bir adımı: sözlükte anahtar, listede sıra (``items.0.iptal``)."""
    if isinstance(deger, dict):
        return deger.get(parca)
    if isinstance(deger, list) and parca.isdigit() and int(parca) < len(deger):
        return deger[int(parca)]
    return None


def _liste(sonuc: Dict[str, Any], yol: Optional[str] = None) -> Optional[List[Dict[str, Any]]]:
    """Sonuç listesi: kalem ``liste`` verdiyse o alan (noktalı yol, ör. ``taranan.aym.metinde_anilan``), yoksa
    results, items ya da adaylar (tr_mevzuat_guncellik). Yolda sayı listede sıradır (``items.0.iptal``)."""
    if yol:
        deger: Any = sonuc
        if yol == ".":                       # tek kayıt dönen araç (uk get_provision): satır yanıtın kendisi
            return [sonuc]
        for parca in yol.split("."):
            deger = _adim(deger, parca)
        return [s for s in deger if isinstance(s, dict)] if isinstance(deger, list) else None
    for anahtar in ("results", "items", "adaylar"):
        liste = sonuc.get(anahtar)
        if isinstance(liste, list):
            return [s for s in liste if isinstance(s, dict)]
    return None


def _hata_yeri(sonuc: Dict[str, Any], yol: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Hata taşıyan yanıt parçası: üst düzey ya da ``liste`` yolundaki iç kaynak (ör. ``oda``). 15.12.2026 (mcp #186):
    bir aracın iç kaynağı o an cevap vermeyince parça erişilemez döndü; değerlendirme yalnız üst düzeye baktığı
    için kalem ERISIM yerine HATA oldu ve dağıtım kapısı kapandı."""
    adaylar: List[Any] = [sonuc]
    if yol:
        deger: Any = sonuc
        for parca in yol.split(".")[:-1]:
            deger = _adim(deger, parca)
            adaylar.append(deger)
    for parca in adaylar:
        if isinstance(parca, dict) and (parca.get("error") or parca.get("unavailable")):
            return parca
    return None


def eslesir(satir: Dict[str, Any], beklenen: Dict[str, Any]) -> bool:
    return all(_norm(satir.get(alan)) == _norm(deger) for alan, deger in beklenen.items())


def degerlendir(kalem: Dict[str, Any], sonuc: Dict[str, Any]) -> Dict[str, Any]:
    """Bir araç yanıtını kalemin beklentisiyle karşılaştırır (ağsız; testler bunu çağırır)."""
    satir: Dict[str, Any] = {"id": kalem["id"]}
    hata_yeri = _hata_yeri(sonuc, kalem.get("liste"))
    if hata_yeri is not None:
        hata = str(hata_yeri.get("error") or hata_yeri.get("unavailable"))
        sinif = _sinif(hata)
        # RATE_LIMITED: Bedesten 429; UPSTREAM_REFUSED: 403; UPSTREAM_RATE_LIMIT: canli_kaynak/sinir 3 hata durmasi.
        if hata_yeri.get("unavailable") or hata_yeri.get("error_code") in ("unavailable", "upstream_blocked",
                                                                            "RATE_LIMITED", "UPSTREAM_REFUSED",
                                                                            "UPSTREAM_RATE_LIMIT"):
            sinif = "ERISIM"
        if hata_yeri.get("error_code") == "UPSTREAM_FORMAT":
            # Kaynak cevap verdi ama sayfa yapısı değişti: ölçülemedi değil, araç bozuk. Kapıyı kapatır.
            sinif = "HATA"
        satir.update(sinif=sinif, ayrinti=hata[:300])
        return satir
    liste = _liste(sonuc, kalem.get("liste"))
    if liste is None:
        satir.update(sinif="HATA", ayrinti="yanıtta %s listesi yok" % (kalem.get("liste") or "results/items/adaylar"))
        return satir
    ilk_n = int(kalem.get("ilk_n", 10))
    if kalem.get("bos_liste"):
        # Bulunamadı kalemi: liste boş beklenir, ölçülen şey yanıtın yönlendirmesidir (T063 r2).
        if liste:
            satir.update(sinif="KALDI", donen=len(liste), ayrinti="boş liste beklenirken %d sonuç" % len(liste))
            return satir
        satir.update(sinif="GECTI", donen=0)
        return _yanit_metni(kalem, sonuc, satir)
    en_az = int(kalem.get("en_az", 1))
    siralar = []
    for beklenen in kalem["beklenen"]:
        sira = next((i + 1 for i, s in enumerate(liste[:ilk_n]) if eslesir(s, beklenen)), None)
        siralar.append({"beklenen": beklenen, "sira": sira})
    bulunan = sum(1 for s in siralar if s["sira"])
    satir.update(sinif="GECTI" if bulunan >= en_az else "KALDI", bulunan=bulunan, en_az=en_az, ilk_n=ilk_n,
                 siralar=siralar, donen=len(liste))
    if satir["sinif"] == "KALDI":
        satir["ayrinti"] = "%d/%d beklenen kayıt ilk %d sonuçta (en az %d gerekiyordu)" % (
            bulunan, len(siralar), ilk_n, en_az)
        return satir
    return _yanit_metni(kalem, sonuc, satir)


def _yanit_metni(kalem: Dict[str, Any], sonuc: Dict[str, Any], satir: Dict[str, Any]) -> Dict[str, Any]:
    # İsteğe bağlı: yanıtın üst düzey alanlarında bulunması gereken metin (ör. yanıltıcı sonuçta uyarı notu).
    eksik = [alan for alan, parca in (kalem.get("yanit_icerir") or {}).items()
             if _norm(parca) not in _norm(sonuc.get(alan))]
    if eksik:
        satir.update(sinif="KALDI", ayrinti="yanıtta beklenen alan ya da metin yok: %s" % ", ".join(eksik))
        return satir
    # İsteğe bağlı: bulunmaması gereken metin (ör. ölü adrese yönlendirme).
    fazla = [alan for alan, parca in (kalem.get("yanit_icermez") or {}).items()
             if _norm(parca) in _norm(sonuc.get(alan))]
    if fazla:
        satir.update(sinif="KALDI", ayrinti="yanıtta olmaması gereken metin var: %s" % ", ".join(fazla))
    return satir


def kalem_arka_ucu(kalem: Dict[str, Any]) -> str:
    """Kalemin arka ucu, ağ geçidindeki önekiyle (tr, ch, us); alan yoksa tr."""
    return str(kalem.get("arka_uc") or "tr")


def secilenler(kalemler: List[Dict[str, Any]], adlar: Optional[List[str]] = None,
                yerel_indeks: bool = False, arka_uc: str = "tr") -> List[Dict[str, Any]]:
    """Koşacak kalemler: adı verilmişse yalnız onlar; yerel indeks isteyen kalem yalnız ``yerel_indeks`` ile;
    yalnız ``arka_uc`` arka ucunun kalemleri (``hepsi``: ağ geçidinde bütün arka uçlar)."""
    return [k for k in kalemler if (not adlar or k["id"] in adlar) and (yerel_indeks or not k.get("yerel_indeks"))
            and (arka_uc == "hepsi" or kalem_arka_ucu(k) == arka_uc)]


def kalem_calistir(istemci: Istemci, kalem: Dict[str, Any]) -> Dict[str, Any]:
    bas = time.monotonic()
    try:
        satir = degerlendir(kalem, istemci.cagir(kalem["arac"], dict(kalem["argumanlar"])))
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
        satir = {"id": kalem["id"], "sinif": "ERISIM", "ayrinti": str(exc)[:300]}
    except (KeyError, TypeError, ValueError) as exc:
        satir = {"id": kalem["id"], "sinif": "HATA", "ayrinti": "%s: %s" % (type(exc).__name__, exc)}
    satir["sure_sn"] = round(time.monotonic() - bas, 1)
    return satir


def cikis_kodu(satirlar: List[Dict[str, Any]]) -> int:
    siniflar = {s["sinif"] for s in satirlar}
    if siniflar & {"KALDI", "HATA"}:
        return 1
    return 2 if "ERISIM" in siniflar else 0


def issue_govdesi(satir: Dict[str, Any], kalem: Dict[str, Any], kosu: str = "") -> str:
    """Düşen kalem için Türkçe issue metni (günlük iş kullanır)."""
    satirlar = ["Arama doğruluk testinde `%s` kalemi **%s**." % (satir["id"], satir["sinif"]), "",
                "- Araç: `%s` %s" % (kalem["arac"], json.dumps(kalem["argumanlar"], ensure_ascii=False)),
                "- Neden bu kalem var: %s" % kalem.get("kaynak", ""),
                "- Son ölçüm: %s" % kalem.get("olcum", "")]
    if satir.get("ayrinti"):
        satirlar.append("- Bugün: %s" % satir["ayrinti"])
    for s in satir.get("siralar", []):
        satirlar.append("  - %s → %s" % (json.dumps(s["beklenen"], ensure_ascii=False),
                                         "sıra %d" % s["sira"] if s["sira"] else "ilk %d sonuçta yok" % satir["ilk_n"]))
    satirlar += ["", "Ne yapılır: kaynağın sıralaması ya da yanıt biçimi değişmiş olabilir; sorguyu elle çalıştırıp "
                 "beklenen kaydın nerede olduğuna bakın. Kod düzeltilir ya da kalem gerekçeyle güncellenir. Bu düşüş "
                 "sürerken Fly dağıtımı durur; bilerek dağıtmak için Run workflow > arama_kabul alanına gerekçe."]
    if kosu:
        satirlar += ["", "Koşu: %s" % kosu]
    return "\n".join(satirlar)


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Arama doğruluk testi")
    p.add_argument("--url", default="http://127.0.0.1:8000/mcp", help="MCP ucu (…/mcp)")
    p.add_argument("--onek", default="", help="araç adı öneki; ağ geçidinde tr_")
    p.add_argument("--arka-uc", default="tr", help="yalnız bu arka ucun kalemleri: tr (varsayılan), ch, us ya da hepsi")
    p.add_argument("--gecit", action="store_true",
                   help="uç ağ geçidi: her kalemin aracına kendi arka ucunun öneki konur (tr_, ch_, us_); --onek yok sayılır")
    p.add_argument("--kalemler", default=KALEMLER)
    p.add_argument("--kalem", action="append", help="yalnız bu kalem(ler)")
    p.add_argument("--json", help="sonucu bu dosyaya yaz")
    p.add_argument("--bekleme", type=float, default=BEKLEME_SN)
    p.add_argument("--yerel-indeks", action="store_true",
                   help="yerel indeks isteyen kalemleri de koş (uçta dolu indeks olmalı)")
    p.add_argument("--issue-govdesi", metavar="ID", help="--json dosyasından bu kalemin issue metnini yaz ve çık")
    p.add_argument("--kosu", default="", help="issue metnine eklenecek koşu bağlantısı")
    a = p.parse_args(argv)
    with open(a.kalemler, encoding="utf-8") as f:
        kalemler = {k["id"]: k for k in json.load(f)["kalemler"]}
    if a.issue_govdesi:
        with open(a.json, encoding="utf-8") as f:
            satir = next(s for s in json.load(f)["sonuclar"] if s["id"] == a.issue_govdesi)
        print(issue_govdesi(satir, kalemler[a.issue_govdesi], a.kosu))
        return 0
    istemci = Istemci(a.url, a.onek)
    satirlar: List[Dict[str, Any]] = []
    for kalem in secilenler(list(kalemler.values()), a.kalem, a.yerel_indeks, a.arka_uc):
        if satirlar and a.bekleme:
            time.sleep(a.bekleme)
        istemci.onek = kalem_arka_ucu(kalem) + "_" if a.gecit else a.onek
        s = kalem_calistir(istemci, kalem)
        satirlar.append(s)
        siralar = ",".join(str(x["sira"] or "-") for x in s.get("siralar", []))
        print("%-22s %-6s %5.1fs  sıra[%s] %s" % (s["id"], s["sinif"], s["sure_sn"], siralar, s.get("ayrinti", "")),
              flush=True)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"url": a.url, "zaman": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                       "sonuclar": satirlar}, f, ensure_ascii=False, indent=1)
    return cikis_kodu(satirlar)


if __name__ == "__main__":
    sys.exit(main())
