"""uk-legislation-mcp araçları, 24.12.2026'da kaynaktan alınmış kayıtlı yanıtlarla (ağa çıkmaz)."""

from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import uk_sahte as s  # noqa: E402
import ukcases  # noqa: E402
import uklaw  # noqa: E402

BOS = b'<feed xmlns="http://www.w3.org/2005/Atom"><title>x</title></feed>'
MISREP = [(("data.feed", "title="), BOS), (("data.feed",), "uk_feed_misrep.xml"),
          (("ukpga/1967/7/contents",), "uk_ma_contents.xml"), (("apni/1967/14/contents",), "uk_ma_ni_contents.xml")]

UNFAIR = [(("data.feed",), "uk_feed_unfair.xml"), (("ukpga/1992/52/contents",), "uk_1992_52_contents.xml"),
          (("ukpga/1998/8/contents",), "uk_1998_8_contents.xml"), (("ukpga/1978/44/contents",), "uk_1978_44_contents.xml"),
          (("ukpga/1996/18/contents",), "uk_1996_18_contents.xml")]

class Temel(unittest.TestCase):
    def tearDown(self) -> None:
        s.birak()

    def arac(self, ad, **args):
        return s.arac(s.sunucu(), ad, **args)


class Mevzuat(Temel):
    def test_arama_maddeyi_bulur_genel_kanun_once(self) -> None:
        s.kur(MISREP)
        r = self.arac("search_legislation", query="damages for misrepresentation")
        self.assertEqual((r["results"][0]["legislation_id"], r["results"][0]["provision"]), ("ukpga/1967/7", "section/2"))
        self.assertIn("Northern Ireland", r["results"][1]["title"])

    def test_bir_kanun_okunamazsa_oteki_gelir_ve_soylenir(self) -> None:
        s.kur([(("apni/1967/14/contents",), 500)] + MISREP)
        r = self.arac("search_legislation", query="damages for misrepresentation")
        self.assertEqual(r["results"][0]["provision"], "section/2")
        self.assertEqual(r["acts_not_read"][0]["legislation_id"], "apni/1967/14")
        self.assertIn("UYARI", r["uyari"])

    def test_hicbiri_okunamazsa_hata_bos_sonuc_degil(self) -> None:
        s.kur([(("contents",), 500)] + MISREP)
        r = self.arac("search_legislation", query="damages for misrepresentation")
        self.assertIn("error", r)
        self.assertNotIn("results", r)
        self.assertIn("UYARI: veri çekilemedi", r["uyari"])

    def test_yururlukteki_kanun_eskisinin_arkasinda_kalmaz(self) -> None:
        """"unfair dismissal": 1978 tarihli eski kanun, yerini alan 1996 kanunundan önce sıralanır; ikisi de okunmalı."""
        s.kur(UNFAIR)
        r = self.arac("search_legislation", query="unfair dismissal")
        self.assertIn("ukpga/1996/18", r["acts_read"])
        self.assertIn("ukpga/1996/18", [x["legislation_id"] for x in r["results"][:3]])

    def test_kaldirildi_isaretli_madde_sona_iner_ve_soylenir(self) -> None:
        s.kur(UNFAIR)
        r = self.arac("search_legislation", query="unfair dismissal", limit=50)
        isaret = [bool(x.get("repealed")) for x in r["results"]]
        self.assertIn(True, isaret)
        self.assertEqual(isaret, sorted(isaret))
        self.assertTrue(all(x["legislation_id"] == "ukpga/1978/44" for x in r["results"] if x.get("repealed")))

    def test_madde_metni_ve_islenmemis_degisiklik(self) -> None:
        s.kur([(("ukpga/1967/7/section/2/data.xml",), "uk_ma_s2.xml.gz")])
        r = self.arac("get_provision", act="ukpga/1967/7", provision="s 2")
        self.assertEqual(r["citation"], "Misrepresentation Act 1967, s 2")
        self.assertIn("fraudulently", r["text"])
        self.assertIs(r["in_force"], True)
        self.assertEqual(r["amendments_not_in_text"][0]["status"], "not in force yet")

    def test_yonlendirme_ilk_metne_gider_yururluk_iddia_edilmez(self) -> None:
        sahte = s.kur([(("section/1/data.xml",), 307), (("section/1/enacted/data.xml",), "uk_ca1948_s1.xml")])
        r = self.arac("get_provision", act="ukpga/Geo6/11-12/38", provision="s 1")
        self.assertEqual(len(sahte.istekler), 2)
        self.assertIsNone(r["in_force"])               # Companies Act 1948 mülga; site bunu söylemiyor
        self.assertEqual(r["uyarilar"][0]["kod"], "YALNIZ_ILK_METIN")
        self.assertIn("ilk yayımlanan", r["uyari"])

    def test_olmayan_madde(self) -> None:
        s.kur([(("section/999/data.xml",), 404)])
        r = self.arac("get_provision", act="ukpga/1967/7", provision="s 999")
        self.assertEqual(r["error_code"], "NOT_FOUND")

    def test_web_sayfasi_veri_sayilmaz(self) -> None:
        s.kur([(("section/2/data.xml",), b"<html><body>x</body></html>")])
        self.assertIn("error", self.arac("get_provision", act="ukpga/1967/7", provision="s 2"))

    def test_madde_yazimlari(self) -> None:
        self.assertEqual(uklaw.parca_yolu("ukpga/1996/18", "s 98")[0], "section/98")
        self.assertEqual(uklaw.parca_yolu("uksi/1998/1833", "reg 4")[0], "regulation/4")
        self.assertEqual(uklaw.parca_yolu("eur/2016/679", "art 6")[0], "article/6")
        self.assertEqual(uklaw.parca_yolu("ukpga/2018/12", "Sch 1 para 1")[0], "schedule/1/paragraph/1")


class Ictihat(Temel):
    def test_supreme_court_taraf_adi_ve_kapsam_notu(self) -> None:
        s.kur([(("POST", "supremecourt.uk/cases"), "uk_uksc_makdessi.txt")])
        r = self.arac("search_caselaw", query="Makdessi", court="uksc")
        self.assertEqual(r["results"][0]["citation"], "[2015] UKSC 67")
        for dil in ("tr", "az", "en"):
            self.assertIn("caselaw.nationalarchives.gov.uk/search?query=Makdessi", r["not_covered"][dil])

    def test_bir_kaynak_duserse_oteki_gelir_ve_soylenir(self) -> None:
        s.kur([(("supremecourt.uk",), 503), (("search.json",), "uk_govuk_ara.json")])
        r = self.arac("search_caselaw", query="last straw")
        self.assertEqual(r["results"][0]["court"], "eat")
        self.assertEqual(r["errors"][0]["court"], "uksc")
        self.assertIn("UYARI", r["uyari"])

    def test_tam_metin_tarafsiz_atifla(self) -> None:
        s.kur([(("search.json",), "uk_govuk_eat19.json"), (("api/content",), "uk_eat19.json")])
        with mock.patch.object(ukcases, "_pdf_metni", lambda url, izinli: ""):   # fikstürün metni kısaltılmış
            r = self.arac("get_decision", case="[2024] EAT 19", find="Rolls Building")
        self.assertTrue(r["found"])
        self.assertIn("EMPLOYMENT APPEAL TRIBUNAL", r["text"])
        self.assertTrue(r["passages"])

    def test_tek_haneli_kunye_uzun_numaralarin_arasinda_bulunur(self) -> None:
        """Site künyenin başını eşler: "[2021] UKSC 5" 50 ile 58'i de getirir ve bir sayfa 15 satırdır."""
        def satir(no: int) -> dict:
            return {"caseId": "UKSC/2020/%04d" % no, "neutralCitationListing": "[2021]  UKSC %d" % no, "caseName": "X"}
        sayfalar = {1: [satir(n) for n in range(50, 59)], 2: [satir(54), satir(5)]}
        istenen = []

        def istek(sorgu, bas, son, sira, sayfa=1):
            istenen.append(sayfa)
            return 11, sayfalar.get(sayfa, [])

        with mock.patch.object(ukcases, "_uksc_istek", istek):
            self.assertEqual([c["case_id"] for c in ukcases._uksc_atifla("[2021] UKSC 5")], ["UKSC/2020/0005"])
            self.assertEqual(istenen, [1, 2])
            self.assertEqual(ukcases._uksc_atifla("[2021] UKSC 9"), [])
            satirlar, nasil, _ = ukcases.uksc_ara("Uber v Aslam [2021] UKSC 5")
            self.assertEqual((satirlar[0]["case_id"], nasil), ("UKSC/2020/0005", "citation"))

    def test_kisa_sayfa_metni_kararin_dosyasiyla_tamamlanir(self) -> None:
        """[2024] UKUT 60 (AAC): sayfada yalnız kararın başı vardı (1.520 karakter), gerekçe dosyadaydı."""
        yol = "administrative-appeals-tribunal-decisions/x-2024-ukut-60-aac"
        veri = {"base_path": "/" + yol, "document_type": "utaac_decision", "title": "JA v DBS: [2024] UKUT 60 (AAC)",
                "details": {"metadata": {"hidden_indexable_content": "bas " * 300},
                            "attachments": [{"url": "https://assets.publishing.service.gov.uk/media/1/x.pdf"}]}}
        tam = "bas " * 300 + "gerekce " * 900
        with mock.patch.object(ukcases.ck, "json_al", lambda *a, **k: veri):
            with mock.patch.object(ukcases, "_pdf_metni", lambda url, izinli: tam):
                r = ukcases.karar(yol)
                self.assertIn("gerekce", r["text"])
                self.assertTrue(r["text_from"].endswith("x.pdf"))
            with mock.patch.object(ukcases, "_pdf_metni", side_effect=ukcases.UkError("UPSTREAM_ERROR", "x", "u")):
                r = ukcases.karar(yol)
                self.assertTrue(r["found"])
                self.assertIn("only a part", r["note"])

    def test_pdf_sayfa_metni_iki_okuyucuyla(self) -> None:
        """PDFium varsa o okur (uzun karar saniyeler sürmesin), yoksa pypdf; ikisi de sayfanın metnini verir."""
        akis = b"BT /F1 12 Tf 72 700 Td (The penalty rule) Tj ET"
        nesneler = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
                    b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
                    b"<</Length %d>>stream\n%s\nendstream" % (len(akis), akis),
                    b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
        pdf, yerler = b"%PDF-1.4\n", []
        for i, n in enumerate(nesneler, 1):
            yerler.append(len(pdf))
            pdf += b"%d 0 obj%s endobj\n" % (i, n)
        xref = len(pdf)
        pdf += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % y for y in yerler)
        pdf += b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % xref
        denenen = 0
        for gizle in ({}, {"pypdfium2": None}):
            with mock.patch.dict(sys.modules, gizle):
                try:
                    self.assertEqual([x.strip() for x in ukcases._pdf_sayfalari(pdf)], ["The penalty rule"])
                    denenen += 1
                except ImportError:
                    pass
        if not denenen:
            self.skipTest("bu makinede PDF okuyucu yok")

    def test_supreme_court_karar_sayfasi_kararin_kendi_dosyasini_secer(self) -> None:
        s.kur([(("cases/uksc-2013-0280",), "uk_uksc_case.html.gz")])
        eski, ukcases._pdf_metni = ukcases._pdf_metni, lambda url, izinli: "metin " + url
        try:
            r = self.arac("get_decision", case="UKSC/2013/0280")
        finally:
            ukcases._pdf_metni = eski
        self.assertEqual(r["citation"], "[2015] UKSC 67")
        self.assertIn("_judgment_", r["text"])
        self.assertIn("press_summary", r["press_summary_url"])

    def test_court_of_appeal_icin_hic_istek_gitmez(self) -> None:
        sahte = s.kur([])
        for atif in ("[2020] EWCA Civ 1234", "[2021] EWHC 100 (Comm)"):
            r = self.arac("get_decision", case=atif)
            self.assertEqual(r["error_code"], "NOT_COVERED")
            self.assertIn("UYARI: veri çekilemedi", r["uyari"])
        self.assertEqual(sahte.istekler, [])

    def test_ukut_numarasi_sifirla_yazilmis_olabilir(self) -> None:
        sahte = s.kur([(("search.json",), b'{"results": [], "total": 0}')])
        r = self.arac("get_decision", case="[2016] UKUT 121 (TCC)")
        self.assertEqual(r["error_code"], "NOT_FOUND")
        self.assertEqual(len(sahte.istekler), 3)
        self.assertTrue(ukcases._ayni_atif("[2016] UKUT 121", "X v Y: [2016] UKUT 0121 (TCC)"))
        self.assertFalse(ukcases._ayni_atif("[2016] UKUT 121", "X v Y: [2016] UKUT 1210 (TCC)"))


class Sinirlar(unittest.TestCase):
    def test_find_case_law_istek_adresleri_arasinda_yok(self) -> None:
        for izinli in (uklaw.IZINLI, ukcases.UKSC_IZINLI, ukcases.GOVUK_IZINLI):
            self.assertNotIn("caselaw.nationalarchives.gov.uk", izinli)

    def test_kaynaklarin_kendi_sinir_satiri_var(self) -> None:
        sinir = s.ck.sinir_modulu()
        for host, alan in (("www.legislation.gov.uk", "legislation.gov.uk"), ("supremecourt.uk", "supremecourt.uk"),
                           ("www.gov.uk", "gov.uk"), ("assets.publishing.service.gov.uk", "gov.uk")):
            self.assertEqual(sinir.ayar(host)["alan"], alan)

    def test_gecersiz_girdi_hata_doner(self) -> None:
        self.assertEqual(s.arac(s.sunucu(), "search_caselaw", query="")["error_code"], "BAD_REQUEST")


if __name__ == "__main__":
    unittest.main()
