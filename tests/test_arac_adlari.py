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

if not server._tools:   # one gateway per process: build() appends, a second call doubles tools and views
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
        for p in ("it", "echr", "ch", "at", "nl", "uk"):  # T088, v3.7.0 entegrasyonunda birleşti; ch, at ve nl T115, uk T112 ile döndü
            self.assertEqual(ONEKLER.get(p), "etkin", p)
        for p in ("pl", "il", "cz", "kz",             # T099 (A137), T103, T105: uçtan kalktı, kod yerinde
                  "ie", "gleif", "scholar", "contracts"):  # A171 (11.12.2026)
            self.assertEqual(ONEKLER.get(p), "ayrılmış", p)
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


def _kurum_tablosu():
    """Rows of '## Kurum kodları' as {kod: durum} (codes are written without a trailing underscore)."""
    with open(TABLE_PATH, encoding="utf-8") as fh:
        bolum = fh.read().split("## Kurum kodları", 1)[1].split("\n## ", 1)[0]
    satirlar = {}
    for satir in bolum.splitlines():
        m = re.match(r"^\|\s*`([a-z0-9_]+)`\s*\|\s*([^|]+?)\s*\|", satir)
        if m:
            if m.group(1) in satirlar:
                raise AssertionError("kurum tablosunda iki kez: %s" % m.group(1))
            satirlar[m.group(1)] = m.group(2)
    return satirlar


class KurumKodlari(unittest.TestCase):
    """Kurum ve kurul kararları önek açmaz, tr_kurum_karari_ara içinde kod olur (KİK için yer, 07.12.2026)."""

    def _kodlar(self, tools, ad):
        arac = next((t for t in tools if t.name == ad), None)
        if arac is None:
            return None
        return list(arac.input_schema["properties"]["kurum"].get("enum") or [])

    def test_tablo_okunur(self):
        for kod, durum in _kurum_tablosu().items():
            self.assertIn(durum, {"ayrılmış", "yapımda"}, kod)
            self.assertRegex(kod, AD_BICIMI)

    def test_kaldirilan_kodlar_canlida_yok(self):
        # T099 (A137): 13 kod canlıdan çıktı ve tabloda ayrılmış; hiçbir profilde şemada görünmez.
        kaldirilan = {"epdk_sicil", "kik", "ibk", "fifa", "uefa", "isvicre_federal", "tff_uck", "tff_etik",
                      "tff_kulup_lisans", "tff_doping", "gsb_tahkim", "wada", "tdmk",
                      "kgk"}   # A171 (11.12.2026)
        tablo = _kurum_tablosu()
        self.assertEqual({k for k, d in tablo.items() if d == "ayrılmış"} & kaldirilan, kaldirilan)
        for profil, tools in PROFILES.items():
            ara = self._kodlar(tools, "tr_kurum_karari_ara")
            if ara is None:
                continue  # TR backend not loaded here
            with self.subTest(profil=profil):
                self.assertFalse(kaldirilan & set(ara))
                self.assertFalse(kaldirilan & set(self._kodlar(tools, "tr_kurum_karari_getir") or []))

    def test_kodlar_benzersiz_bicimli_ve_iki_aracta_ayni(self):
        for profil, tools in PROFILES.items():
            ara = self._kodlar(tools, "tr_kurum_karari_ara")
            getir = self._kodlar(tools, "tr_kurum_karari_getir")
            if ara is None:
                continue  # TR backend not loaded here
            with self.subTest(profil=profil):
                self.assertTrue(ara)
                self.assertEqual(len(ara), len(set(ara)))
                for kod in ara:
                    self.assertRegex(kod, AD_BICIMI)
                self.assertEqual(sorted(ara), sorted(getir or []))

    def test_ayrilmis_kod_canlida_degil(self):
        canli = set(self._kodlar(MCP_TOOLS, "tr_kurum_karari_ara") or [])
        for kod in _kurum_tablosu():
            self.assertNotIn(kod, canli, "%s canlıda: docs/ONEKLER.md kurum kodları tablosundan satırı silin" % kod)


if __name__ == "__main__":
    unittest.main()
