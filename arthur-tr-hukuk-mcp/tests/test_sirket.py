"""tr_sirket_ara (T089): şirket kimliği (GLEIF, MERSİS no), ATO oda kaydı ve resmî sorgu bağlantıları.

Ağ yok. ``sirket._gleif_http`` ve ``sirket._ato_http`` sahte istemciyle değiştirilir; örnekler ``fixtures/sirket`` altında,
07.12.2026'da okunan canlı yanıtlardan kısaltılmıştır. ``ato_aselsan.html`` içindeki ``ORNEKAD ORNEKSOYAD`` kaydı
sentetiktir (gerçek kişi tacir biçimi; ad uydurmadır), geri kalanı gözlenen işaretlemedir.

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
        self._eski = (sirket._gleif_http, sirket._ato_http)

    def tearDown(self):
        sirket._gleif_http, sirket._ato_http = self._eski

    def kur(self, gleif, ato):
        sirket._gleif_http = Sahte(gleif)
        sirket._ato_http = Sahte(ato)
        return sirket._gleif_http, sirket._ato_http

    # -- GLEIF -------------------------------------------------------------- #
    def test_gleif_kimlik_ve_mersis(self):
        g, a = self.kur(lambda p, q: ornek("gleif_aselsan.json"), lambda p, q: ornek("ato_aselsan.html"))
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
        self.kur(lambda p, q: veri, lambda p, q: ornek("ato_aselsan.html"))
        k = sirket.ara({"unvan": "ASELSAN ELEKTRONİK"})["kimlik"]["sonuclar"][0]
        self.assertEqual(k["mersis_no"], "")
        self.assertEqual(k["sicil_kayit_no"], "0086004225000018")

    def test_mersis_no_ile_registeredas_suzgeci(self):
        g, _ = self.kur(lambda p, q: ornek("gleif_aselsan.json"), lambda p, q: ornek("ato_aselsan.html"))
        sirket.ara({"mersis_no": "0086-0042-2500-0018"})
        self.assertEqual(g.cagrilar[0][1]["filter[entity.registeredAs]"], "0086004225000018")

    def test_turkce_harfsiz_ikinci_deneme(self):
        g, _ = self.kur(lambda p, q: BOS_GLEIF, lambda p, q: ornek("ato_bos.html"))
        r = sirket.ara({"unvan": "örnek şirket", "il": "İzmir"})
        self.assertEqual([c[1]["filter[fulltext]"] for c in g.cagrilar], ["ÖRNEK ŞİRKET", "ORNEK SIRKET"])
        self.assertIn("bu, şirketin olmadığını göstermez", r["kimlik"]["bulunamadi"]["tr"])

    def test_lei_ile_kayit(self):
        veri = json.loads(ornek("gleif_aselsan.json"))
        g, a = self.kur(lambda p, q: {"data": veri["data"][0]}, lambda p, q: ornek("ato_aselsan.html"))
        r = sirket.ara({"lei": "7890008xt4m710mu8714"})
        self.assertEqual(g.cagrilar[0][0], sirket.GLEIF_YOL + "/7890008XT4M710MU8714")
        self.assertEqual(r["kimlik"]["toplam"], 1)
        # Yalnız LEI verildi: ATO, GLEIF'in tam unvanıyla ve tam eşleşme kipinde sorulur.
        self.assertEqual(a.cagrilar[0][1], {"q": "ASELSAN ELEKTRONİK SANAYİ VE TİCARET ANONİM ŞİRKETİ"})

    # -- ATO ---------------------------------------------------------------- #
    def test_ato_ayiklama(self):
        toplam, isabetler = sirket.ato_ayikla(ornek("ato_aselsan.html"))
        self.assertEqual(toplam, 26)
        ilk = {h["sicil_no"]: h for h in isabetler}["31177"]
        self.assertEqual(ilk["unvan"], "ASELSAN ELEKTRONİK SANAYİ VE TİCARET ANONİM ŞİRKETİ")
        self.assertIn("Meslek Komitesi", ilk["meslek_komitesi"])
        self.assertTrue(ilk["adres"].endswith("ANKARA"))
        self.assertEqual(ilk["source_url"], "https://www.atonet.org.tr/uye-sorgulama/?q=31177")
        self.assertEqual(sirket.ato_ayikla(ornek("ato_bos.html")), (0, []))
        self.assertIsNone(sirket.ato_ayikla("<html>bakım</html>"))

    def test_ato_etiket_ve_gercek_kisi_gizlenir(self):
        _, a = self.kur(lambda p, q: ornek("gleif_aselsan.json"), lambda p, q: ornek("ato_aselsan.html"))
        oda = sirket.ara({"unvan": "aselsan"})["oda"]
        self.assertEqual(a.cagrilar, [(sirket.ATO_YOL, {"q": "ASELSAN"})])     # tek istek, ilk sayfa
        self.assertIn("oda üye kaydıdır", oda["etiket"]["tr"])
        self.assertIn("Devlet sicil kaydı değildir", oda["etiket"]["tr"])
        adlar = [h["unvan"] for h in oda["sonuclar"]]
        # ATO iştiraki önce listeler; GLEIF'in tam unvanıyla eşleşen kayıt (sorulan şirket) öne alınır.
        self.assertEqual(adlar[0], "ASELSAN ELEKTRONİK SANAYİ VE TİCARET ANONİM ŞİRKETİ")
        self.assertEqual(oda["sonuclar"][0]["sicil_no"], "31177")
        self.assertNotIn("ORNEKAD ORNEKSOYAD", adlar)
        self.assertNotIn("ORNEKAD", json.dumps(oda, ensure_ascii=False))
        self.assertEqual(oda["gizlenen_kayit"], 1)
        self.assertEqual(set(oda["gizlilik"]), {"tr", "az", "en"})
        self.assertLessEqual(len(oda["sonuclar"]), 5)
        self.assertTrue(all(h["citation"].startswith("Ankara Ticaret Odası üye kaydı") for h in oda["sonuclar"]))

    def test_gercek_kisi_tam_eslesmede_ya_da_sicil_noyla_gosterilir(self):
        self.kur(lambda p, q: BOS_GLEIF, lambda p, q: ornek("ato_aselsan.html"))
        oda = sirket.ara({"unvan": "ornekad orneksoyad", "il": "Ankara"})["oda"]
        self.assertEqual(oda["sonuclar"][0]["unvan"], "ORNEKAD ORNEKSOYAD")      # adı geçen kayıt başta
        oda = sirket.ara({"sicil_no": "999001"})["oda"]
        self.assertNotIn("gizlenen_kayit", oda)

    def test_ankara_disi_il_ato_sorulmaz(self):
        _, a = self.kur(lambda p, q: ornek("gleif_aselsan.json"), lambda p, q: ornek("ato_aselsan.html"))
        r = sirket.ara({"unvan": "aselsan", "il": "İstanbul"})
        self.assertEqual(a.cagrilar, [])
        self.assertIn("İstanbul", r["oda"]["sorgulanmadi"]["tr"])

    def test_kesin_gleif_kaydi_ankara_disindaysa_ato_sorulmaz(self):
        veri = json.loads(ornek("gleif_aselsan.json"))
        veri["data"][0]["attributes"]["entity"]["legalAddress"]["city"] = "İZMİR"
        _, a = self.kur(lambda p, q: veri, lambda p, q: ornek("ato_aselsan.html"))
        r = sirket.ara({"unvan": "ASELSAN ELEKTRONİK SANAYİ VE TİCARET ANONİM ŞİRKETİ"})
        self.assertEqual(a.cagrilar, [])
        self.assertIn("İZMİR", r["oda"]["sorgulanmadi"]["tr"])
        # Kısmi ad isabeti Ankara dışında olsa da ATO sorulur (LEI'siz Ankara şirketi gizlenmesin).
        sirket.ara({"unvan": "aselsan"})
        self.assertEqual(len(a.cagrilar), 1)

    # -- Hatalar ve sınırlar ------------------------------------------------ #
    def test_erisilemez_bos_sonuc_degil(self):
        hata = net.HttpError(503, "https://api.gleif.org/x", b"")
        self.kur(lambda p, q: hata, lambda p, q: net.HttpError(503, "https://www.atonet.org.tr/x", b""))
        r = sirket.ara({"unvan": "aselsan"})
        self.assertTrue(r["kimlik"]["unavailable"])
        self.assertTrue(r["oda"]["unavailable"])
        self.assertTrue(r["unavailable"])
        self.assertIn("UYARI: veri çekilemedi, teyidiniz gerekli: ", r["uyari"])
        self.assertTrue(r["resmi_sorgu"])                         # bağlantılar yine verilir

    def test_bicim_degisti(self):
        self.kur(lambda p, q: {"beklenmeyen": 1}, lambda p, q: "<html>bakım</html>")
        r = sirket.ara({"unvan": "aselsan"})
        self.assertEqual(r["kimlik"]["error_code"], "UPSTREAM_FORMAT")
        self.assertEqual(r["oda"]["error_code"], "UPSTREAM_FORMAT")

    def test_gecersiz_girdi(self):
        self.kur(lambda p, q: BOS_GLEIF, lambda p, q: ornek("ato_bos.html"))
        for args in ({}, {"unvan": "ab"}, {"mersis_no": "123"}, {"vergi_no": "12"}, {"lei": "XYZ"}):
            self.assertEqual(sirket.ara(args)["error_code"], "INVALID_ARGUMENT", args)
        self.assertEqual(sirket._gleif_http.cagrilar, [])

    def test_istemciler_nazik_ve_alanla_sinirli(self):
        for h, alan in ((self._eski[0], "api.gleif.org"), (self._eski[1], "www.atonet.org.tr")):
            self.assertEqual(h.headers["User-Agent"], net.ACIK_UA)
            self.assertEqual(h.bucket.capacity, 1)
            self.assertTrue(h.allowed("https://%s/x" % alan))
            self.assertFalse(h.allowed("https://www.ticaretsicil.gov.tr/x"))
            self.assertFalse(h.allowed("https://www.turkiye.gov.tr/x"))
        for alan in ("www.atonet.org.tr", "api.gleif.org"):
            a = sinir.ayar(alan)
            self.assertGreaterEqual(a["aralik_s"], 2.0)
            self.assertNotEqual(a["gerekce"], "varsayılan (kamu kurumu, düşük hacim)", alan)

    # -- Metin ve araç ------------------------------------------------------ #
    def test_resmi_sorgu_ve_yazilacak(self):
        self.kur(lambda p, q: ornek("gleif_aselsan.json"), lambda p, q: ornek("ato_aselsan.html"))
        r = sirket.ara({"unvan": "aselsan elektronik"})
        urller = [x["url"] for x in r["resmi_sorgu"]]
        for parca in ("ticaretsicil.gov.tr", "mersis.ticaret.gov.tr", "bilgibankasi.ito.org.tr", "izto.org.tr",
                      "atonet.org.tr"):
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
        self.assertIn("oda üye kaydıdır", arac.description)


if __name__ == "__main__":
    unittest.main()
