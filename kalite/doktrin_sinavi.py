#!/usr/bin/env python3
"""Doktrin aracının sınavı (A210): ``doktrin_sorulari.json`` sorularını canlı koşar, ham sonucu dosyaya yazar.

    python kalite/doktrin_sinavi.py --cikti sonuc.json              # yalnız arama (yaklaşık 2 dk)
    python kalite/doktrin_sinavi.py --cikti sonuc.json --getir 2    # her soruda metni denenebilir ilk 2 eseri de okur
    python kalite/doktrin_sinavi.py --cikti sonuc.json --soru d01 d02

CI'da koşmaz: canlı kaynaklara gider, hız ``sinir.py`` ile sınırlıdır. İsabet kararı insan ya da ayrı bir okuyucu
işidir; betik yalnız sayılabilen şeyi (sonuç sayısı, erişim, metnin açılması, pasaj bulunması, süre) özetler.
Ham çıktı eser pasajı taşır, depoya eklenmez.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(KOK, "arthur-tr-hukuk-mcp"))

from sources import doktrin  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--cikti", required=True)
    p.add_argument("--getir", type=int, default=0)
    p.add_argument("--soru", nargs="*", default=[])
    a = p.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    with open(os.path.join(KOK, "kalite", "doktrin_sorulari.json"), encoding="utf-8") as h:
        sorular = [s for s in json.load(h)["sorular"] if not a.soru or s["id"] in a.soru]
    out = []
    for s in sorular:
        t = time.monotonic()
        r = doktrin.ara({"ifadeler": s["ifadeler"]})
        satir = {"id": s["id"], "soru": s["soru"], "ilgili": s["ilgili"], "ara_s": round(time.monotonic() - t, 1),
                 "hata": r.get("error"), "eksik": r.get("eksik"), "taranan": r.get("taranan"),
                 "sonuclar": r.get("sonuclar") or [], "okunan": []}
        for k in [k for k in satir["sonuclar"] if k["okuma"].startswith("metin")][:a.getir]:
            t = time.monotonic()
            g = doktrin.getir({"id": k["id"], "find": s["pasaj"]})
            satir["okunan"].append({"id": k["id"], "tur": k["tur"], "sure_s": round(time.monotonic() - t, 1),
                                    "tam_metin": g.get("tam_metin"), "hata": g.get("error"),
                                    "lisans": (g.get("lisans") or {}).get("etiket"),
                                    "sayfa": [g.get("okunan_sayfa"), g.get("toplam_sayfa")],
                                    "pasajlar": g.get("pasajlar") or []})
        out.append(satir)
        with open(a.cikti, "w", encoding="utf-8") as h:
            json.dump(out, h, ensure_ascii=False, indent=1)
        ok = satir["okunan"]
        print("%s  sonuç %2d (okunur %d, tez %d)  arama %.1f sn  metin %d/%d %s" % (
            s["id"], len(satir["sonuclar"]), sum(k["okuma"].startswith("metin") for k in satir["sonuclar"]),
            sum("tez" in k["tur"] for k in satir["sonuclar"]), satir["ara_s"], sum(bool(o["tam_metin"]) for o in ok), len(ok),
            satir["hata"] or satir["eksik"] or ""), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
