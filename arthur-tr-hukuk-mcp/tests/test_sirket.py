"""tr_sirket_ara (T089): şirket kimliği (GLEIF, MERSİS no) ve resmî sorgu bağlantıları.

Ağ yok. ``sirket._gleif_http`` sahte istemciyle değiştirilir; örnek ``fixtures/sirket`` altında, 07.12.2026'da okunan
canlı yanıttan kısaltılmıştır. Ankara Ticaret Odası üye sorgusu 16.12.2026'da kaldırıldı; test_ato_yok bunu sabitler.

    python -m unittest discover -s tests -p "test_sirket.py"
"""

from __future__ import annotations

import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import net  # noqa: E402
import server  # noqa: E402
import sinir  # noqa: E402
from sources import sirket  # noqa: E402

FIX = os.path.join(HERE, "fixtures", "sirket")


def ornek(ad: str) -> str:
    with open(os.path.join(FIX, ad), encoding="utf-8") as h:
        return h.read()


class Sahte:
    """``net.Http``'nin bu modülün kullandığı iki yöntemi; çağrıları kaydeder."""

    def __init__(self, yanit):
        self.yanit = yanit
        self.cagrilar = []

    def get_text(self, path, params=None, headers=None, timeout=None):
        self.cagrilar.append((path, params))
        v = self.yanit(path, params)
        if isinstance(v, Exception):
            raise v
        return v

    def get_json(self, path, params=None, headers=None, timeout=None):
        self.cagrilar.append((path, params))
        v = self.yanit(path, params)
        if isinstance(v, Exception):
            raise v
        return json.loads(v) if isinstance(v, str) else v


BOS_GLEIF = {"meta": {"pagination": {"total": 0}}, "data": []}


class SirketTest(unittest.TestCase):
    def setUp(self):
        self._eski = sirket._gleif_http

    def tearDown(self):
        sirket._gleif_http = self._eski

    def kur(self, gleif):
        sirket._gleif_http = Sahte(gleif)
        return sirket._gleif_http

    # -- GLEIF -------------------------------------------------------------- #
    def test_gleif_kimlik_ve_mersis(self):
        g = self.kur(lambda p, q: ornek("gleif_aselsan.json"))
        r = sirket.ara({"unvan": "aselsan elektronik"})
        k = r["kimlik"]["sonuclar"][0]
        self.assertEqual(k["lei"], "7890008XT4M710MU8714")
        self.assertEqual(k["unvan"], "ASELSAN ELEKTRONİK SANAYİ VE TİCARET ANONİM ŞİRKETİ")
        self.assertEqual(k["mersis_no"], "0086004225000018")          # registeredAt RA000560 = MERSİS
        self.assertEqual(k["sicil_otoritesi"], sirket.MERSIS_RA)
        self.assertEqual(k["il"], "ANKARA")
        self.assertTrue(k["source_url"].startswith("https://api.gleif.org/api/v1/lei-records/"))
        self.assertIn("GLEIF LEI kaydı, 7890008XT4M710MU8714", k["citation"])
        # GLEIF Türkçe büyük harf bilmez: sorgu Türkçe büyük harfle, yalnız TR yargı çevresinde gider.
        yol, params = g.cagrilar[0]
        self.assertEqual(yol, sirket.GLEIF_YOL)
        self.assertEqual(params["filter[fulltext]"], "ASELSAN ELEKTRONİK")
        self.assertEqual(params["filter[entity.jurisdiction]"], "TR")
        self.assertIn("devlet sicil kaydı değildir", r["kimlik"]["etiket"]["tr"])
        self.assertEqual(set(r["kimlik"]["etiket"]), {"tr", "az", "en"})

    def test_mersis_ra_disinda_mersis_alani_bos(self):
        veri = json.loads(ornek("gleif_aselsan.json"))
        veri["data"][0]["attributes"]["entity"]["registeredAt"]["id"] = "RA999999"
        self.kur(lambda p, q: veri)
        k = sirket.ara({"unvan": "ASELSAN ELEKTRONİK"})["kimlik"]["sonuclar"][0]
        self.assertEqual(k["mersis_no"], "")
        self.assertEqual(k["sicil_kayit_no"], "0086004225000018")

    def test_mersis_no_ile_registeredas_suzgeci(self):
        g = self.kur(lambda p, q: ornek("gleif_aselsan.json"))
        sirket.ara({"mersis_no": "0086-0042-2500-0018"})
        self.assertEqual(g.cagrilar[0][1]["filter[entity.registeredAs]"], "0086004225000018")

    def test_turkce_harfsiz_ikinci_deneme(self):
        g = self.kur(lambda p, q: BOS_GLEIF)
        r = sirket.ara({"unvan": "örnek şirket", "il": "İzmir"})
        self.assertEqual([c[1]["filter[fulltext]"] for c in g.cagrilar], ["ÖRNEK ŞİRKET", "ORNEK SIRKET"])
        self.assertIn("bu, şirketin olmadığını göstermez", r["kimlik"]["bulunamadi"]["tr"])

    def test_lei_ile_kayit(self):
        veri = json.loads(ornek("gleif_aselsan.json"))
        g = self.kur(lambda p, q: {"data": veri["data"][0]})
        r = sirket.ara({"lei": "7890008xt4m710mu8714"})
        self.assertEqual(g.cagrilar[0][0], sirket.GLEIF_YOL + "/7890008XT4M710MU8714")
        self.assertEqual(r["kimlik"]["toplam"], 1)

    # -- Hatalar ve sınırlar ------------------------------------------------ #
    def test_erisilemez_bos_sonuc_degil(self):
        hata = net.HttpError(503, "https://api.gleif.org/x", b"")
        self.kur(lambda p, q: hata)
        r = sirket.ara({"unvan": "aselsan"})
        self.assertTrue(r["kimlik"]["unavailable"])
        self.assertTrue(r["unavailable"])
        self.assertIn("UYARI: veri çekilemedi, teyidiniz gerekli: ", r["uyari"])
        self.assertTrue(r["resmi_sorgu"])                         # bağlantılar yine verilir

    def test_bicim_degisti(self):
        self.kur(lambda p, q: {"beklenmeyen": 1})
        r = sirket.ara({"unvan": "aselsan"})
        self.assertEqual(r["kimlik"]["error_code"], "UPSTREAM_FORMAT")

    def test_gecersiz_girdi(self):
        self.kur(lambda p, q: BOS_GLEIF)
        for args in ({}, {"unvan": "ab"}, {"mersis_no": "123"}, {"vergi_no": "1234567890"},
                     {"sicil_no": "31177"}, {"lei": "XYZ"}):
            self.assertEqual(sirket.ara(args)["error_code"], "INVALID_ARGUMENT", args)
        self.assertEqual(sirket._gleif_http.cagrilar, [])

    def test_istemciler_nazik_ve_alanla_sinirli(self):
        for h, alan in ((self._eski, "api.gleif.org"),):
            self.assertEqual(h.headers["User-Agent"], net.ACIK_UA)
            self.assertEqual(h.bucket.capacity, 1)
            self.assertTrue(h.allowed("https://%s/x" % alan))
            self.assertFalse(h.allowed("https://www.ticaretsicil.gov.tr/x"))
            self.assertFalse(h.allowed("https://www.turkiye.gov.tr/x"))
        for alan in ("api.gleif.org",):
            a = sinir.ayar(alan)
            self.assertGreaterEqual(a["aralik_s"], 2.0)
            self.assertNotEqual(a["gerekce"], "varsayılan (kamu kurumu, düşük hacim)", alan)

    # -- Metin ve araç ------------------------------------------------------ #
    def test_resmi_sorgu_ve_yazilacak(self):
        self.kur(lambda p, q: ornek("gleif_aselsan.json"))
        r = sirket.ara({"unvan": "aselsan elektronik"})
        urller = [x["url"] for x in r["resmi_sorgu"]]
        for parca in ("ticaretsicil.gov.tr", "mersis.ticaret.gov.tr", "bilgibankasi.ito.org.tr", "izto.org.tr"):
            self.assertTrue(any(parca in u for u in urller), parca)
        for x in r["resmi_sorgu"]:
            self.assertEqual(set(x["ne_yazilir"]), {"tr", "az", "en"})
            self.assertTrue(x["url"].startswith("https://"))
        self.assertEqual(r["sayfaya_yazilacak"]["mersis_no"], "0086004225000018")
        self.assertEqual(r["sayfaya_yazilacak"]["unvan"], "ASELSAN ELEKTRONİK SANAYİ VE TİCARET ANONİM ŞİRKETİ")
        self.assertIn("Resmî Gazete değildir", r["ttsg_notu"]["tr"])
        self.assertEqual(r["yerel_kopru"]["araclar"], ["tr_ticaret_sicili_sayfa_oku", "tr_ticaret_sicili_pdf_oku"])

    def test_metinlerde_tire_yok_ve_uc_dil(self):
        tire = re.compile("[%s-%s]| - " % (chr(0x2010), chr(0x2015)))
        for anahtar, d in sirket.METIN.items():
            self.assertEqual(set(d), {"tr", "az", "en"}, anahtar)
            for v in d.values():
                self.assertIsNone(tire.search(v), v)
        for x in sirket.RESMI_SORGU:
            for v in list(x["ne_yazilir"].values()) + list(x["ad"].values()):
                self.assertIsNone(tire.search(v), v)
        arac = {t.name: t for t in server.TOOLS}["sirket_ara"]
        self.assertIsNone(tire.search(arac.description))
        self.assertTrue(arac.description.startswith("Türkiye Ticaret Sicili Gazetesi (TTSG) Resmî Gazete değildir"))
        self.assertIn("devlet sicil kaydı değildir", arac.description)

    def test_ato_yok(self):
        # 16.12.2026: ATO üye sorgusu, bağlantısı, sınırı ve ATO'ya özgü girdiler kaldırıldı.
        self.assertFalse(hasattr(sirket, "_ato_http"))
        self.assertNotIn("vergi_no", sirket.SCHEMA["properties"])
        self.assertNotIn("sicil_no", sirket.SCHEMA["properties"])
        self.assertNotIn("atonet.org.tr", sinir.SINIRLAR)
        self.kur(lambda p, q: ornek("gleif_aselsan.json"))
        r = sirket.ara({"unvan": "aselsan", "il": "Ankara"})
        self.assertNotIn("oda", r)
        metin = json.dumps(r, ensure_ascii=False) + {t.name: t for t in server.TOOLS}["sirket_ara"].description
        for parca in ("atonet", "ATO ", "Ankara Ticaret"):
            self.assertNotIn(parca, metin)


if __name__ == "__main__":
    unittest.main()
