"""Kurum sayıları elle yazılmaz (T087): üç ucun başlığındaki sayı Türkçe arka ucun kurum listesinden üretilir.

`tr_kurum_listesi`'nin döndürdüğü liste esastır: bir kaynak ya karar döndürür ya yalnız resmî bağlantıdır.
`server.build()` başlıklardaki <TR_...> işaretlerini bu listeden doldurur. Düzyazıda kalan sayılar (README'ler,
Türkçe sunucunun talimatı) bu testle aynı listeye bağlıdır; liste değişince burası kırmızıya döner.
"""
import json
import os
import re
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["DE_ELI_URL"] = "off"

import server  # noqa: E402

if not server._tools:   # one gateway per process: build() appends, a second call doubles tools and views
    server.build()
MAIN_TEXT = server.INSTRUCTIONS_HEADER + "\n\n" + "\n\n".join(server._instructions)
_, DIRECTORY_TEXT, _ = server.build_directory()
_, OPENAI_TEXT, _ = server.build_openai()
TEXTS = {"/mcp": MAIN_TEXT, "/directory/mcp": DIRECTORY_TEXT, "/openai/mcp": OPENAI_TEXT}
TR_DIR = os.path.join(ROOT, "arthur-tr-hukuk-mcp")


def _oku(*parca):
    with open(os.path.join(*parca), encoding="utf-8") as fh:
        return fh.read()


def _liste():
    out = {t.name: t for t in server._tools}["tr_kurum_listesi"].handler({})
    if isinstance(out, dict) and "content" in out:
        out = json.loads(out["content"][0]["text"])
    return out


@unittest.skipIf("srv_tr" not in sys.modules, "Türkçe arka uç yüklenmedi")
class KurumSayisi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        liste = _liste()
        cls.toplam = liste["total"]
        cls.baglanti = sum(1 for k in liste["kurumlar"] if k["tur"] == "yalnız bağlantı")
        cls.karar = cls.toplam - cls.baglanti

    def test_sayilar_kurum_listesinden(self):
        self.assertEqual(server._tr_kurum_sayilari(), (self.karar, self.baglanti, self.toplam))
        self.assertGreater(self.karar, 0)

    def test_baslikta_isaret_ve_eski_sayi_kalmaz(self):
        for uc, metin in TEXTS.items():
            with self.subTest(uc=uc):
                self.assertNotIn("<TR_", metin)
                self.assertNotIn("nineteen regulators", metin)

    def test_ingilizce_basliklar_listeden(self):
        for uc in ("/directory/mcp", "/openai/mcp"):
            metin = TEXTS[uc]
            with self.subTest(uc=uc):
                self.assertIn("decisions of %d regulators and public bodies" % self.karar, metin)
                if self.baglanti:
                    self.assertIn("official links to %d more" % self.baglanti, metin)
                else:   # T099: no link only source left, so no "links to 0 more"
                    self.assertNotIn("official links to", metin)
                self.assertIn("lists all %d regulators and public bodies" % self.toplam, metin)

    def test_turkce_baslik_listeden(self):
        if self.baglanti:
            self.assertIn("%d kurum: karar veren %d, yalnız bağlantı %d" % (self.toplam, self.karar, self.baglanti),
                          MAIN_TEXT)
        else:   # T099: "yalnız bağlantı 0" is not written
            self.assertIn("%d kurum, hepsi karar getirir" % self.toplam, MAIN_TEXT)
            self.assertNotIn("yalnız bağlantı 0", MAIN_TEXT)

    def test_uclardaki_her_sayi_listeyle_ayni(self):
        # Backend sections included (the Turkish server's own instructions say "N kurumun kararları").
        for uc, metin in TEXTS.items():
            with self.subTest(uc=uc):
                for sayi in re.findall(r"(\d+) kurumun\b", metin):
                    self.assertEqual(int(sayi), self.karar)
                for sayi in re.findall(r"decisions of (\w+) regulators and public bodies", metin):
                    self.assertEqual(sayi, str(self.karar))
                for sayi in re.findall(r"lists all (\w+) regulators and public bodies", metin):
                    self.assertEqual(sayi, str(self.toplam))

    def test_duzyazidaki_sayilar_listeye_bagli(self):
        kok = _oku(ROOT, "README.md")
        self.assertEqual(re.findall(r"decisions of (\d+) regulators and public bodies", kok), [str(self.karar)])
        self.assertEqual(re.findall(r"official links to (\d+) more", kok), [str(self.baglanti)] if self.baglanti else [])
        self.assertEqual(re.findall(r"`tr_kurum_listesi` lists all (\d+)", kok), [str(self.toplam)])
        self.assertNotIn("eight regulators", kok)
        tr_readme = re.findall(r"(\d+) kurum(?:un)?\b", _oku(TR_DIR, "README.md"))
        self.assertTrue(tr_readme)
        for sayi in tr_readme:
            self.assertEqual(int(sayi), self.karar)
        talimat = re.findall(r"(\d+) kurumun\b", sys.modules["srv_tr"].INSTRUCTIONS)
        self.assertTrue(talimat)
        for sayi in talimat:
            self.assertEqual(int(sayi), self.karar)

    def test_turkce_arka_uc_yoksa_sayi_yazilmaz(self):
        sayili = server._kurum_metinleri()
        with mock.patch.dict(sys.modules, {"srv_tr": None}):
            self.assertIsNone(server._tr_kurum_sayilari())
            sayisiz = server._kurum_metinleri()
        self.assertEqual(set(sayisiz), set(sayili))
        for metin in sayisiz.values():
            self.assertIsNone(re.search(r"\d", metin), metin)


if __name__ == "__main__":
    unittest.main()
