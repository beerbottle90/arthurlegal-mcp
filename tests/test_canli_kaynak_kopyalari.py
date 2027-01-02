"""T088 yabancı resmî kaynak arka uçları: ortak istemci kopyaları aynı, ağa yalnız o istemci çıkar.

``canli_kaynak.py``'nin asıl kopyası ``it-normattiva-mcp``'dedir; öteki arka uçlardaki kopyalar bayt bayt aynı
olmalı (mcpcore.py gibi). Arka ucun kendi modülleri ağa doğrudan çıkmaz: her istek ``canli_kaynak.istek`` üzerinden
``arthur-tr-hukuk-mcp/sinir.py`` sınır katmanından geçer.
"""

from __future__ import annotations

import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASIL = os.path.join(ROOT, "it-normattiva-mcp", "canli_kaynak.py")
ARKA_UCLAR = ("it-normattiva-mcp", "echr-hudoc-mcp", "cz-esbirka-mcp", "kz-adilet-mcp", "il-knesset-mcp",
              "uk-legislation-mcp", "turkic-states-mcp")
# Ağa hiç çıkmayan modüller (ortak istemciyi içe aktarmaları gerekmez) ve kendi bağlantısını sınır katmanından açan
# tek koleksiyon yapıcısı (T101).
AGSIZ = {"it-normattiva-mcp": ("it_dizin.py",), "turkic-states-mcp": ("registry.py", "pdf_oku.py")}
KOLEKSIYON_YAPICILARI = (("it-normattiva-mcp", "it_koleksiyon.py"),)
_AG = re.compile(r"\b(urllib\.request|http\.client|requests|httpx|socket|urlopen|aiohttp)\b")


class KopyaTest(unittest.TestCase):
    def test_kopyalar_ayni(self) -> None:
        with open(ASIL, "rb") as fh:
            asil = fh.read()
        bulunan = []
        for ad in sorted(os.listdir(ROOT)):
            kopya = os.path.join(ROOT, ad, "canli_kaynak.py")
            if os.path.isfile(kopya):
                bulunan.append(ad)
                with open(kopya, "rb") as fh:
                    self.assertEqual(fh.read(), asil, "%s/canli_kaynak.py asıl kopyadan farklı" % ad)
        self.assertEqual(sorted(bulunan), sorted(ARKA_UCLAR))

    def test_ag_yalniz_canli_kaynaktan(self) -> None:
        for ad in ARKA_UCLAR:
            dizin = os.path.join(ROOT, ad)
            for kok, alt, dosyalar in os.walk(dizin):
                alt[:] = [d for d in sorted(alt) if d not in ("tests", "__pycache__") and not d.startswith(".")]
                for dosya in sorted(dosyalar):
                    if not dosya.endswith(".py") or dosya in ("canli_kaynak.py", "mcpcore.py"):
                        continue
                    tam = os.path.join(kok, dosya)
                    goreli = os.path.relpath(tam, dizin).replace("\\", "/")
                    with open(tam, encoding="utf-8") as fh:
                        kod = fh.read()
                    if (ad, goreli) in KOLEKSIYON_YAPICILARI:
                        continue
                    self.assertIsNone(_AG.search(kod), "%s/%s ağa canli_kaynak dışından çıkıyor" % (ad, goreli))
                    if dosya == "__init__.py" and not any(
                        s.strip() and not s.strip().startswith(("#", '"""', "'''")) for s in kod.splitlines()
                    ):
                        continue
                    if goreli not in ("server.py",) + AGSIZ.get(ad, ()):
                        self.assertIn("import canli_kaynak as ck", kod, "%s/%s" % (ad, goreli))

    def test_koleksiyon_yapicisi_ayni_kapidan_gecer(self) -> None:
        """T101: it_koleksiyon.py sunucuda değil, koşucuda çalışır; 10 MB arşivi diske akıtır ve yönlendirme
        izlemez, bu yüzden kendi bağlantısını açar. Yine de her istek aynı sınır katmanından ve tek hosta gider."""
        for ad, dosya in KOLEKSIYON_YAPICILARI:
            with open(os.path.join(ROOT, ad, dosya), encoding="utf-8") as fh:
                kod = fh.read()
            self.assertIn("import canli_kaynak as ck", kod)
            self.assertIn("kapi = sinir.al(url)", kod)
            self.assertIn("sinir = ck.sinir_modulu()", kod)
            self.assertIn("kapi.cik(", kod)
            self.assertIn('HOST = "api.normattiva.it"', kod)
            self.assertIn("!= HOST", kod)
            self.assertIn("build_opener(_Yonlendirmesiz)", kod)
            self.assertNotIn("from server import", kod)
        with open(os.path.join(ROOT, "it-normattiva-mcp", "server.py"), encoding="utf-8") as fh:
            self.assertNotIn("it_koleksiyon", fh.read())       # the server never downloads a collection
        with open(os.path.join(ROOT, "it-normattiva-mcp", "it_dizin.py"), encoding="utf-8") as fh:
            self.assertIsNone(_AG.search(fh.read()))             # the index is read and built offline

    def test_aihm_araclari_birbirini_adiyla_anar(self) -> None:
        with open(os.path.join(ROOT, "arthur-tr-hukuk-mcp", "server.py"), encoding="utf-8") as fh:
            tr = fh.read()
        with open(os.path.join(ROOT, "echr-hudoc-mcp", "server.py"), encoding="utf-8") as fh:
            echr = fh.read()
        for ad in ("echr_search", "echr_get_document"):
            self.assertIn(ad, tr)
        self.assertIn('tr_kurum_karari_ara(kurum=\\"aihm_ceviri\\")', echr)


if __name__ == "__main__":
    unittest.main()
