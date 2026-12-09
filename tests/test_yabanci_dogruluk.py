"""Yabancı kaynak doğruluk kalemleri (T088): kalem dosyası kodla tutarlı, kayıtlı yanıtlarla geçer, iş akışı ayrı.

``kalite/yabanci_arama_kalemleri.json`` canlı ölçülür (.github/workflows/yabanci-dogruluk.yml). Bu test ağsızdır:
her kalemin aracı ve argümanları arka uçta var mı, her kaynağın en az bir kalemi var mı, ve fikstürü olan kalemler
arka ucun 07.12.2026'da kaydedilmiş yanıtıyla ``arama_dogrulugu.degerlendir``'den GECTI alıyor mu. Kod bir alanın
adını değiştirirse kalem burada düşer, günlük koşuyu beklemez.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KALEMLER = os.path.join(ROOT, "kalite", "yabanci_arama_kalemleri.json")
AKIS = os.path.join(ROOT, ".github", "workflows", "yabanci-dogruluk.yml")
ARKA_UCLAR = {"it": "it-normattiva-mcp", "echr": "echr-hudoc-mcp", "cz": "cz-esbirka-mcp",
              "kz": "kz-adilet-mcp", "us": "us-federal-mcp"}

sys.path.insert(0, os.path.join(ROOT, "arthur-tr-hukuk-mcp"))
import arama_dogrulugu as ad  # noqa: E402

# Kalem kimliği: (önek, kayıtlı yanıt rotaları). Rotalar arka ucun kendi testlerindekiyle aynı fikstürlerdir.
FIKSTURLU = {
    "it-legge-241-madde-2": ("it", [(("POST", "dettaglio-atto-urn", ";241~art2\""), "urn_legge_1990_241_art2.json")]),
    # T101: kayıt 09.12.2026; dizin bu testte yok, künye kaynağın kendi alanlarından.
    "it-s1-cc-2043-metin": ("it", [(("POST", "dettaglio-atto-urn", ";262:2~art2043\""), "urn_cc_2043.json")]),
    "it-s4-consumo-52-metin": ("it", [(("POST", "dettaglio-atto-urn", ";206~art52\""), "urn_consumo_52.json")]),
    "it-s3-l300-18-metin": ("it", [(("POST", "dettaglio-atto-urn", ";300~art18\""), "urn_l300_18.json")]),
    # T101 QA F1: madde metni "sistemi di protezione" der; Kalite'nin canlı ham yanıtı (09.12.2026).
    "it-pc-11-koruma-ifadesi-metin": ("it", [(("POST", "dettaglio-atto-urn", ";1~art11\""), "urn_pc_11.json")]),
    "echr-demirtas-2": ("echr", [(("app/query/results", 'appno:"14305/17"'), "query_appno_14305_17.json")]),
    "cz-obcansky-zakonik-2991": ("cz", [(("SELECT ?cit", "/sb/2012/89>"), "sparql_kunye_2012_89.json"),
                                       (("SELECT ?frag", "/sb/2012/89/", '"/par_2991/"'),
                                        "sparql_parcalar_2012_89_par2991.json")]),
    "cz-soud-2026-12-01-89-2012": ("cz", [(("/api/opendata/2026/12/01?page=1",), "opendata_2026_12_01_page1.json")]),
    "kz-gk-statya-2": ("kz", [(("GET https://adilet.zan.kz/api/documents/by-ngr/K940001000_",),
                               "by_ngr_K940001000_.json.gz")]),
    # T100: us_sahte serves the whole recording of 2026-12-09 by request (fixtures/canli_2026_12_09/index.json).
    "us-s1-fr-rekabet-yasagi-arama": ("us", []),
    "us-fr-2025-24127-metin": ("us", []),
    "us-s2-ecfr-gec-odeme-ucreti-arama": ("us", []),
    "us-cfr-1026-52-metin": ("us", []),
    "us-s3-uscode-1983-arama": ("us", []),
    "us-uscode-1983-metin": ("us", []),
}


def _yardimci(onek: str):
    """Arka ucun sahte istemci yardımcısı (``<önek>_sahte``), kendi dosyasından."""
    ad_ = onek + "_sahte"
    if ad_ not in sys.modules:
        yol = os.path.join(ROOT, ARKA_UCLAR[onek], "tests", ad_ + ".py")
        spec = importlib.util.spec_from_file_location(ad_, yol)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[ad_] = mod
        spec.loader.exec_module(mod)
    return sys.modules[ad_]


def _kalemler():
    with open(KALEMLER, encoding="utf-8") as fh:
        return json.load(fh)["kalemler"]


class KalemDosyasiTest(unittest.TestCase):
    def test_her_kaynagin_kalemi_var_ve_alanlar_tam(self) -> None:
        kalemler = _kalemler()
        self.assertEqual(len({k["id"] for k in kalemler}), len(kalemler))
        onekler = set()
        for k in kalemler:
            onek, _, arac = k["arac"].partition("_")
            self.assertIn(onek, ARKA_UCLAR, k["id"])
            onekler.add(onek)
            for alan in ("kaynak", "olcum", "beklenen"):
                self.assertTrue(k.get(alan), "%s: %s" % (k["id"], alan))
            self.assertRegex(k["olcum"], r"^2026-12-(07|09)", k["id"])
        self.assertEqual(onekler, set(ARKA_UCLAR))

    def test_arac_ve_argumanlar_arka_ucta_var(self) -> None:
        for k in _kalemler():
            onek, _, arac = k["arac"].partition("_")
            srv = _yardimci(onek).sunucu()
            arac_ = next((t for t in srv.TOOLS if t.name == arac), None)
            self.assertIsNotNone(arac_, k["id"])
            bilinmeyen = set(k["argumanlar"]) - set(arac_.input_schema.get("properties", {}))
            self.assertEqual(bilinmeyen, set(), k["id"])

    def test_bugune_bagli_surum_sabit_tarihle(self) -> None:
        for k in _kalemler():
            if k["arac"] == "cz_get_act":
                self.assertIn("in_force_on", k["argumanlar"], k["id"])


class ItalyaDizinKalemleriTest(unittest.TestCase):
    """T101: it-normattiva-mcp/arama_kalemleri.json, yerel dizinli uçta ölçülen madde araması kalemleri."""

    def test_kalemler_arka_ucta_var_ve_yerel_indeksli(self) -> None:
        with open(os.path.join(ROOT, "it-normattiva-mcp", "arama_kalemleri.json"), encoding="utf-8") as fh:
            kalemler = json.load(fh)["kalemler"]
        self.assertGreaterEqual(len(kalemler), 8)
        self.assertEqual(len({k["id"] for k in kalemler}), len(kalemler))
        araclar = {t.name: t for t in _yardimci("it").sunucu().TOOLS}
        for k in kalemler:
            self.assertTrue(k.get("yerel_indeks"), k["id"])
            self.assertIn(k["arac"], araclar, k["id"])
            self.assertEqual(set(k["argumanlar"]) - set(araclar[k["arac"]].input_schema["properties"]), set(), k["id"])
            for alan in ("kaynak", "olcum"):
                self.assertTrue(k.get(alan), "%s: %s" % (k["id"], alan))
            if k.get("en_az") == 0:
                # T101 QA F2: a negative item expects no article; what it measures is the answer's warning.
                self.assertEqual(k["beklenen"], [], k["id"])
                self.assertEqual(k["yanit_icerir"].get("match_quality"), "weak", k["id"])
                self.assertEqual(k["yanit_icermez"].get("match_quality"), "strong", k["id"])
            else:
                self.assertTrue(k.get("beklenen"), "%s: beklenen" % k["id"])
        olumsuz = [k["id"] for k in kalemler if k.get("en_az") == 0]
        self.assertGreaterEqual(len(olumsuz), 1)
        with open(AKIS, encoding="utf-8") as fh:
            akis = fh.read()
        self.assertIn("--kalemler ../it-normattiva-mcp/arama_kalemleri.json", akis)
        self.assertIn("python it_dizin.py build --ek ek --target data/index.db", akis)


class KayitliYanitlaTest(unittest.TestCase):
    def test_fiksturlu_kalemler_gecer(self) -> None:
        kalemler = {k["id"]: k for k in _kalemler()}
        for kimlik, (onek, rotalar) in FIKSTURLU.items():
            with self.subTest(kimlik):
                s = _yardimci(onek)
                s.kur(rotalar)
                try:
                    kalem = kalemler[kimlik]
                    sonuc = s.arac(s.sunucu(), kalem["arac"].partition("_")[2], **kalem["argumanlar"])
                finally:
                    s.birak()
                satir = ad.degerlendir(kalem, sonuc)
                self.assertEqual(satir["sinif"], "GECTI", satir)


class IsAkisiTest(unittest.TestCase):
    def test_ayri_gunluk_is_dagitim_kapisinda_degil(self) -> None:
        with open(AKIS, encoding="utf-8") as fh:
            akis = fh.read()
        self.assertIn("--kalemler ../kalite/yabanci_arama_kalemleri.json", akis)
        # Üst düzeyde yalnız okuma; issue yazma izni işte; checkout belirteci .git/config'te bırakmaz (güvenlik I6).
        self.assertIn("permissions:\n  contents: read\n\n", akis)
        self.assertIn("    permissions:\n      contents: read\n      issues: write", akis)
        self.assertIn("persist-credentials: false", akis)
        self.assertNotIn("pull_request_target", akis)
        # Tek sır govinfo arama anahtarıdır (T103) ve yalnız ağ geçidinin açıldığı adıma girer: yabancı yanıtı işleyen
        # doğruluk ve issue adımları onu görmez.
        self.assertEqual(re.findall(r"secrets\.\w+", akis), ["secrets.GOVINFO_API_KEY"])
        adimlar = akis.split("      - name: ")
        sirli = [a for a in adimlar if "secrets." in a]
        self.assertEqual(len(sirli), 1)
        self.assertTrue(sirli[0].startswith("Ağ geçidini başlat (127.0.0.1:8000)"), sirli[0][:80])
        self.assertIn('if [ -z "$GOVINFO_API_KEY" ]', sirli[0])
        self.assertNotIn("echo \"$GOVINFO_API_KEY", akis)
        # Issue metni kalemi kendi kalem dosyasından okur (yoksa varsayılan Türkiye dosyasında KeyError).
        self.assertIn("--kalemler ../fr-piste-mcp/arama_kalemleri.json --json \"$RUNNER_TEMP/fransa.json\" "
                      "--issue-govdesi", akis)
        self.assertEqual(akis.count("--issue-govdesi"), 2)
        self.assertEqual(akis.count("--kalemler ../kalite/yabanci_arama_kalemleri.json"), 2)
        for satir in akis.split("\n"):
            if "uses:" in satir:
                self.assertRegex(satir.split("uses:", 1)[1].split("#")[0].strip(), r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")
        with open(os.path.join(ROOT, ".github", "workflows", "fly-dagitim.yml"), encoding="utf-8") as fh:
            self.assertNotIn("yabanci_arama_kalemleri", fh.read())


if __name__ == "__main__":
    unittest.main()
