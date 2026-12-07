"""Araç adı denetimi (T090): her uçta adlar benzersiz, kayıtlı önekle, önekler birbirinin öneki değil.

Önek tablosu tek yerdedir: docs/ONEKLER.md. Bu test o tabloyu okur; yeni önek önce tabloya yazılır.
"""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["DE_ELI_URL"] = "off"

import server  # noqa: E402
import tool_titles  # noqa: E402

server.build()
MCP_TOOLS = list(server._tools)
DIRECTORY_TOOLS, _, _ = server.build_directory()
OPENAI_TOOLS, _, _ = server.build_openai()
PROFILES = {"/mcp": MCP_TOOLS, "/directory/mcp": DIRECTORY_TOOLS, "/openai/mcp": OPENAI_TOOLS}

TABLE_PATH = os.path.join(ROOT, "docs", "ONEKLER.md")
DURUMLAR = {"etkin", "yapımda", "yerel", "ayrılmış"}
# The one tool without a prefix: the health report belongs to the endpoint, not to a source.
ONEKSIZ = {"status"}
AD_BICIMI = re.compile(r"^[a-z][a-z0-9_]*$")


def _tablo(baslik):
    """Rows of the markdown table under '## <baslik>' as {key: durum}, in file order."""
    with open(TABLE_PATH, encoding="utf-8") as fh:
        metin = fh.read()
    bolum = metin.split("## " + baslik, 1)[1].split("\n## ", 1)[0]
    satirlar = {}
    for satir in bolum.splitlines():
        m = re.match(r"^\|\s*`([a-z0-9_]+)_`\s*\|\s*([^|]+?)\s*\|", satir)
        if m:
            anahtar = m.group(1)
            if anahtar in satirlar:
                raise AssertionError("tabloda iki kez: %s_" % anahtar)
            satirlar[anahtar] = m.group(2)
    return satirlar


ONEKLER = _tablo("Önekler")
AILELER = _tablo("Alt aileler")


def _onekler(*durumlar):
    return [p for p, d in ONEKLER.items() if d in durumlar]


def _onek_of(ad):
    for p in ONEKLER:
        if ad.startswith(p + "_"):
            return p
    return None


class OnekTablosu(unittest.TestCase):
    def test_tablo_okunur(self):
        self.assertGreaterEqual(len(ONEKLER), 20)
        for p, d in ONEKLER.items():
            self.assertIn(d, DURUMLAR, p)
        for p in ("it", "echr", "cz", "kz", "il"):          # T088
            self.assertEqual(ONEKLER.get(p), "yapımda", p)
        self.assertEqual(ONEKLER.get("fr"), "etkin")         # T092 DILA aynı fr_ adları (A115)
        self.assertEqual(AILELER.get("tr_resmi_gazete"), "etkin")
        self.assertEqual(AILELER.get("tr_ticaret_sicili"), "yerel")   # T089

    def test_onekler_birbirinin_oneki_degil(self):
        hepsi = sorted(ONEKLER)
        for p in hepsi:
            for q in hepsi:
                if p != q:
                    self.assertFalse((q + "_").startswith(p + "_"), "%s_ önek %s_ ile çakışıyor" % (p, q))

    def test_aileler_kayitli_onekte(self):
        for aile in AILELER:
            self.assertIsNotNone(_onek_of(aile + "_x"), aile)

    def test_arka_uclar_tabloda_etkin(self):
        arka = {p for p, _, _, _ in server.STDLIB_BACKENDS} | {p for p, _, _, _ in server.LEGACY_BACKENDS}
        arka.add("de")   # de-eli is proxied under the same prefix
        for p in arka:
            self.assertEqual(ONEKLER.get(p), "etkin", "%s_ arka ucu tabloda etkin değil" % p)
        for p in _onekler("etkin"):
            if p != "al":
                self.assertIn(p, arka, "%s_ etkin ama arka ucu yok" % p)

    def test_her_yuklenen_arka_uc_etkin_onekte(self):
        for entry in server._loaded:
            p = entry.get("prefix")
            if p:
                self.assertEqual(ONEKLER.get(p), "etkin", p)


class AracAdlari(unittest.TestCase):
    def test_adlar_benzersiz(self):
        for uc, tools in PROFILES.items():
            adlar = [t.name for t in tools]
            ciftler = sorted({a for a in adlar if adlar.count(a) > 1})
            self.assertEqual(ciftler, [], uc)

    def test_ad_bicimi(self):
        for uc, tools in PROFILES.items():
            for t in tools:
                self.assertRegex(t.name, AD_BICIMI, "%s %s" % (uc, t.name))
                self.assertLessEqual(len(t.name), 64, "%s %s" % (uc, t.name))

    def test_kayitli_onekle_baslar(self):
        etkin = set(_onekler("etkin"))
        for uc, tools in PROFILES.items():
            for t in tools:
                if t.name in ONEKSIZ:
                    continue
                p = _onek_of(t.name)
                self.assertIn(p, etkin, "%s: %s kayıtlı etkin önekle başlamıyor" % (uc, t.name))

    def test_yerel_onek_bu_ucta_yok(self):
        yerel = _onekler("yerel")
        yerel_aile = [a for a, d in AILELER.items() if d == "yerel"]
        for uc, tools in PROFILES.items():
            for t in tools:
                for p in yerel + yerel_aile:
                    self.assertFalse(t.name.startswith(p + "_"), "%s: %s yalnız yerel sunucuda olur" % (uc, t.name))

    def test_basliklar_kayitli_onekle(self):
        izinli = set(_onekler("etkin", "yapımda"))
        for ad in tool_titles.TITLES:
            if ad in ONEKSIZ:
                continue
            self.assertIn(_onek_of(ad), izinli, ad)


class AileKurallari(unittest.TestCase):
    """tr_resmi_gazete_* ile Ticaret Sicili Gazetesi araçları (T089) adıyla ve açıklamasıyla ayrılır."""

    def _tr(self):
        for uc, tools in PROFILES.items():
            for t in tools:
                if t.name.startswith("tr_"):
                    yield uc, t

    def test_gazete_adi_aileye_ait(self):
        for uc, t in self._tr():
            if "gazete" in t.name:
                self.assertTrue(t.name.startswith(("tr_resmi_gazete_", "tr_ticaret_sicili_")), "%s %s" % (uc, t.name))
            if "ticaret_sicil" in t.name:
                self.assertTrue(t.name.startswith("tr_ticaret_sicili_"), "%s %s" % (uc, t.name))

    def test_resmi_gazete_aciklamasi(self):
        sayi = 0
        for uc, t in self._tr():
            if t.name.startswith("tr_resmi_gazete_"):
                sayi += 1
                d = t.description or ""
                self.assertTrue("Resmî Gazete" in d or "Official Gazette" in d, "%s %s" % (uc, t.name))
        self.assertGreater(sayi, 0)

    def test_ticaret_sicili_aciklamasi(self):
        # Local today (arthur-uyap bridge); if the family ever comes to this endpoint, the rule holds here too.
        for uc, t in self._tr():
            if t.name.startswith("tr_ticaret_sicili_"):
                d = t.description or ""
                self.assertIn("Ticaret Sicili Gazetesi", d, t.name)
                self.assertTrue("Resmî Gazete değildir" in d or "not the Official Gazette" in d, t.name)

    def test_aihm_iki_arac_birbirini_anar(self):
        # T088: echr_ (HUDOC originals) and tr_kurum_karari_ara(kurum="aihm_ceviri") name each other.
        tools = {t.name: t for t in MCP_TOOLS}
        echr = [t for n, t in tools.items() if n.startswith("echr_")]
        for t in echr:
            self.assertIn("aihm_ceviri", t.description or "", t.name)
        if echr:
            self.assertIn("echr_", tools["tr_kurum_karari_ara"].description or "")


if __name__ == "__main__":
    unittest.main()
