"""kz-adilet-mcp çevrimdışı: yalnız numarayla getirme, madde kesme, kayıtlı Adilet yanıtıyla (T088).

Fikstür 07.12.2026'da ``/api/documents/by-ngr/K940001000_``'dan alınan yanıttır; metni ilk üç maddeye kısaltıldı
(özgünü 653 bin karakter), öteki alanlar aynen.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import kz_sahte as s  # noqa: E402

SRV = s.sunucu()
BELGE = (("GET https://adilet.zan.kz/api/documents/by-ngr/K940001000_",), "by_ngr_K940001000_.json.gz")


class GetirTest(unittest.TestCase):
    def tearDown(self) -> None:
        s.birak()

    def test_madde(self) -> None:
        sahte = s.kur([BELGE])
        out = s.arac(SRV, "get_document", registration_number="K940001000_", article="2")
        self.assertEqual(len(sahte.istekler), 1)
        self.assertEqual(out["citation"], "Гражданский кодекс Республики Казахстан (Общая часть) (Кодекс Республики "
                                          "Казахстан от 27 декабря 1994 года № 268-XIII), статья 2")
        self.assertTrue(out["text"].startswith("Статья 2. Основные начала гражданского законодательства"))
        self.assertNotIn("Статья 3.", out["text"])
        self.assertEqual(out["source_url"], "https://adilet.zan.kz/rus/docs/K940001000_")
        self.assertEqual(out["other_language_urls"], {"kaz": "https://adilet.zan.kz/kaz/docs/K940001000_",
                                                      "eng": "https://adilet.zan.kz/eng/docs/K940001000_"})
        self.assertIn("НЦПС «Әділет»", out["notes"][0]["tr"])
        self.assertTrue(out["is_actual"])

    def test_tum_metin(self) -> None:
        s.kur([BELGE])
        out = s.arac(SRV, "get_document", registration_number="K940001000_")
        self.assertIn("Статья 1. Отношения, регулируемые гражданским законодательством", out["text"])
        self.assertIn("Статья 3.", out["text"])

    def test_olmayan_madde(self) -> None:
        s.kur([BELGE])
        out = s.arac(SRV, "get_document", registration_number="K940001000_", article="7-1")
        self.assertFalse(out["found"])
        self.assertEqual(out["uyarilar"][0]["kod"], "MADDE_YOK")

    def test_kayit_yok(self) -> None:
        s.kur([(("by-ngr",), 404)])
        out = s.arac(SRV, "get_document", registration_number="Z9999999999")
        self.assertFalse(out["found"])
        self.assertEqual(out["uyarilar"][0]["kod"], "NOT_FOUND")

    def test_gecersiz_girdi_istek_gondermez(self) -> None:
        sahte = s.kur([])
        for args in ({"registration_number": "../search?q=x"}, {"registration_number": "K1"},
                     {"registration_number": "K940001000_", "article": "2a"}):
            self.assertEqual(s.arac(SRV, "get_document", **args)["error_code"], "BAD_REQUEST", args)
        self.assertEqual(sahte.istekler, [])


class KapsamTest(unittest.TestCase):
    def test_arama_araci_yok_ve_yalniz_by_ngr(self) -> None:
        self.assertEqual([t.name for t in SRV.TOOLS], ["get_document"])
        with open(os.path.join(s.BACKEND, "adilet.py"), encoding="utf-8") as fh:
            kaynak = fh.read()
        self.assertIn('"api/documents/by-ngr/"', kaynak)
        self.assertNotIn("search", kaynak.split('"""', 2)[2])


if __name__ == "__main__":
    unittest.main()
