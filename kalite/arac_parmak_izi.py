#!/usr/bin/env python3
"""arac_parmak_izi — modelin okuduğu araç tanımlarının parmak izi ve değişiklik kaydı.

Modelin gördüğü metin (araç adı, başlığı, açıklaması, girdi şeması, işaretleri ve her ucun sunucu talimatı) üç uçta
(/mcp, /directory/mcp, /openai/mcp) araç başına sha256 ile özetlenir ve `docs/arac-parmak-izi.json`'da tutulur.
`tests/test_arac_parmak_izi.py` güncel tanımları bu dosyayla karşılaştırır: bir açıklama ya da şema değişince test
kırmızı olur ve hangi araçların değiştiğini yazar. Değişiklik bilerek yapıldıysa dosya bu betikle yenilenir; betik
`docs/ARAC-DEGISIKLIKLERI.md`'ye tarihli bir satır ekler (ne değişti, neden, yeni özet). Test kayıttaki son özetin
dosyadakiyle aynı olduğunu da denetler; böylece tanım değişikliği kayda girmeden birleşmez.

`_meta` (arayüz bağlantısı, dizin kartı) özete girmez: model onu okumaz.

Tanım listesi ortamdan etkilenir (PISTE anahtarı varsa iki Fransız içtihat aracı eklenir; MCP_TRANSPORT=http iken
yerel dosya okuyan tapu araçları düşer ve bazı açıklamalar değişir). Betik bu yüzden kendini sabit bir ortamla ayrı bir
süreçte çalıştırır: anahtarlar ve TKGM_DOSYA_ERISIMI çıkarılır, PISTE için sahte değer verilir (araç listesi canlıdaki
gibi tam olsun diye; ağa çıkılmaz), DE_ELI_URL=off. İki kip ayrı ayrı kaydedilir: `http` canlı sunucunun kipi
(Dockerfile), `stdio` yerelde çalıştırılan kip. Kayıttaki uç adları `http:/mcp`, `stdio:/mcp` biçimindedir.

    python kalite/arac_parmak_izi.py                       # denetle: fark varsa yazar, 1 ile çıkar
    python kalite/arac_parmak_izi.py --yaz --not "neden"   # kaydı yenile, değişiklik satırı ekle
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from datetime import date
from typing import Any, Dict, List, Tuple

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KAYIT = os.path.join(KOK, "docs", "arac-parmak-izi.json")
DEGISIKLIKLER = os.path.join(KOK, "docs", "ARAC-DEGISIKLIKLERI.md")
TALIMAT = "__talimat__"  # her ucun sunucu talimatı, araçlarla aynı sözlükte
KIPLER = ("http", "stdio")  # http: canlı sunucu (Dockerfile MCP_TRANSPORT=http); stdio: yerel çalıştırma
UCLAR = tuple("%s:%s" % (kip, uc) for kip in KIPLER for uc in ("/mcp", "/directory/mcp", "/openai/mcp"))
_ICERDEN = "--_icerden"


def _ozet(deger: Any) -> str:
    veri = json.dumps(deger, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(veri.encode("utf-8")).hexdigest()


def _icerden_hesapla() -> Dict[str, Dict[str, str]]:
    """Sunucuyu bu süreçte kurar ve uç başına {araç: özet} döndürür. Yalnız sabit ortamlı alt süreçte çağrılır."""
    sys.path.insert(0, KOK)
    import server  # noqa: E402

    server.build()
    ana_metin = server.INSTRUCTIONS_HEADER + "\n\n" + "\n\n".join(server._instructions)
    dizin, dizin_metin, _ = server.build_directory()
    openai, openai_metin, _ = server.build_openai()
    sonuc: Dict[str, Dict[str, str]] = {}
    for uc, araclar, metin in (("/mcp", server._tools, ana_metin), ("/directory/mcp", dizin, dizin_metin),
                               ("/openai/mcp", openai, openai_metin)):
        ozetler = {t.name: _ozet({k: v for k, v in t.public().items() if k != "_meta"}) for t in araclar}
        if len(ozetler) != len(araclar):
            raise SystemExit("aynı adda iki araç: %s" % uc)
        ozetler[TALIMAT] = _ozet(metin)
        sonuc[uc] = dict(sorted(ozetler.items()))
    return sonuc


def sabit_ortam(kip: str = "stdio") -> Dict[str, str]:
    ortam = {k: v for k, v in os.environ.items()
             if not any(s in k.upper() for s in ("KEY", "TOKEN", "SECRET", "PASSWORD", "CLIENT_ID"))
             and k != "TKGM_DOSYA_ERISIMI"}
    ortam.update({"DE_ELI_URL": "off", "PISTE_CLIENT_ID": "parmak-izi", "PISTE_CLIENT_SECRET": "parmak-izi",
                  "PYTHONHASHSEED": "0", "MCP_TRANSPORT": kip})
    return ortam


def hesapla() -> Dict[str, Dict[str, str]]:
    """Güncel parmak izi, her kip için sabit ortamlı ayrı bir süreçte."""
    sonuc: Dict[str, Dict[str, str]] = {}
    for kip in KIPLER:
        cikti = subprocess.run([sys.executable, os.path.abspath(__file__), _ICERDEN], cwd=KOK, env=sabit_ortam(kip),
                               capture_output=True, text=True, timeout=300)
        if cikti.returncode != 0:
            raise RuntimeError("parmak izi hesaplanamadı (%s):\n%s" % (kip, cikti.stderr[-3000:]))
        for uc, izler in json.loads(cikti.stdout.strip().splitlines()[-1]).items():
            sonuc["%s:%s" % (kip, uc)] = izler
    return dict(sorted(sonuc.items()))


def genel_ozet(izler: Dict[str, Dict[str, str]]) -> str:
    return _ozet(izler)


def oku() -> Dict[str, Any]:
    with open(KAYIT, encoding="utf-8") as fh:
        return json.load(fh)


def farklar(eski: Dict[str, Dict[str, str]], yeni: Dict[str, Dict[str, str]]) -> List[Tuple[str, str, str]]:
    """(uç, araç, 'eklendi'|'çıktı'|'değişti') listesi, sıralı."""
    sonuc = []
    for uc in sorted(set(eski) | set(yeni)):
        e, y = eski.get(uc, {}), yeni.get(uc, {})
        for ad in sorted(set(e) | set(y)):
            if ad not in e:
                sonuc.append((uc, ad, "eklendi"))
            elif ad not in y:
                sonuc.append((uc, ad, "çıktı"))
            elif e[ad] != y[ad]:
                sonuc.append((uc, ad, "değişti"))
    return sonuc


def fark_metni(fark: List[Tuple[str, str, str]]) -> str:
    araclar: Dict[Tuple[str, str], List[str]] = {}
    for uc, ad, tur in fark:
        araclar.setdefault((ad, tur), []).append(uc)
    return "; ".join("%s %s (%s)" % (ad, tur, ", ".join(uclar)) for (ad, tur), uclar in sorted(araclar.items()))


def yaz(not_: str) -> int:
    yeni = hesapla()
    eski = oku()["uclar"] if os.path.exists(KAYIT) else {}
    fark = farklar(eski, yeni)
    if eski and not fark:
        print("Değişiklik yok; kayıt aynı kaldı.")
        return 0
    ozet = genel_ozet(yeni)
    with open(KAYIT, "w", encoding="utf-8") as fh:
        json.dump({"ozet": ozet, "uclar": yeni}, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    neler = fark_metni(fark) if eski else "ilk kayıt (%s araç)" % ", ".join(
        "%s: %d" % (uc, len(yeni[uc]) - 1) for uc in UCLAR)
    with open(DEGISIKLIKLER, "a", encoding="utf-8") as fh:
        fh.write("- %s · `%s` · %s · %s\n" % (date.today().isoformat(), ozet[:16], not_.strip(), neler))
    print("Kayıt yenilendi: %s\n%s" % (ozet[:16], neler))
    return 0


def denetle() -> int:
    kayit = oku()
    fark = farklar(kayit["uclar"], hesapla())
    if fark:
        print("Araç tanımları kayıttan farklı: " + fark_metni(fark))
        print('Bilerek yapıldıysa: python kalite/arac_parmak_izi.py --yaz --not "neden"')
        return 1
    print("Araç tanımları kayıtla aynı (%s)." % kayit["ozet"][:16])
    return 0


def main(argv: List[str]) -> int:
    if argv == [_ICERDEN]:
        print(json.dumps(_icerden_hesapla(), sort_keys=True))
        return 0
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--yaz", action="store_true", help="kaydı yenile ve değişiklik satırı ekle")
    ap.add_argument("--not", dest="not_", default="", help="değişikliğin nedeni (--yaz ile zorunlu)")
    a = ap.parse_args(argv)
    if a.yaz:
        if not a.not_.strip():
            ap.error("--yaz için --not gerekli: değişikliğin nedenini bir cümleyle yazın")
        return yaz(a.not_)
    return denetle()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
