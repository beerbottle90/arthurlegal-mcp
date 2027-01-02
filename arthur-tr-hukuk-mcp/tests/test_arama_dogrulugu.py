"""Arama doğruluk testi (arama_dogrulugu.py): değerlendirme kuralları ve kalem dosyası. Ağsız.

    python -m unittest discover -s tests -p test_arama_dogrulugu.py -v      # arthur-tr-hukuk-mcp'den

Karşı deneme: 18.11.2026'da aynı sorgu sort=yeni ile çalıştırıldığında kalemdeki üç 8. HD kararının hiçbiri
ilk 10'da değildi. test_tarih_sirasi_kalir o yanıtın biçimini taşır: kalem bu hatayı yakalamalı.
"""

from __future__ import annotations

import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import arama_dogrulugu as ad  # noqa: E402


def _karar(daire: str, esas: str) -> dict:
    return {"document_id": esas.replace("/", ""), "chamber": daire, "esas_no": esas, "karar_no": "x"}


KALEM = {
    "id": "ictihat-haciz-takas", "arac": "ictihat_ara", "argumanlar": {"query": "dosya alacağına haciz takas"},
    "ilk_n": 10, "en_az": 2,
    "beklenen": [{"chamber": "8. Hukuk Dairesi", "esas_no": "2014/14976"},
                 {"chamber": "8. Hukuk Dairesi", "esas_no": "2014/27629"},
                 {"chamber": "8. Hukuk Dairesi", "esas_no": "2017/10953"}],
}

# 18.11.2026 canlı ölçüm, ilgi sırası (ilk dört).
ILGI = {"results": [_karar("12. Hukuk Dairesi", "2016/25635"), _karar("8. Hukuk Dairesi", "2014/14976"),
                    _karar("8. Hukuk Dairesi", "2014/27629"), _karar("8. Hukuk Dairesi", "2017/10953")]}
# 18.11.2026 canlı ölçüm, sort=yeni: ilk 10 karar 2026 tarihli, beklenenlerin hiçbiri yok.
TARIH = {"results": [_karar("11. Hukuk Dairesi", "2026/1597"), _karar("1. Hukuk Dairesi", "2025/4822"),
                     _karar("11. Ceza Dairesi", "2021/32758"), _karar("Hukuk Genel Kurulu", "2025/651"),
                     _karar("5. Hukuk Dairesi", "2025/16175"), _karar("11. Hukuk Dairesi", "2025/5749"),
                     _karar("3. Hukuk Dairesi", "2025/5351"), _karar("3. Hukuk Dairesi", "2026/1510"),
                     _karar("3. Hukuk Dairesi", "2025/5556"), _karar("11. Hukuk Dairesi", "2025/5491")]}


class Degerlendir(unittest.TestCase):
    def test_ilgi_sirasi_gecer(self):
        s = ad.degerlendir(KALEM, ILGI)
        self.assertEqual(s["sinif"], "GECTI")
        self.assertEqual([x["sira"] for x in s["siralar"]], [2, 3, 4])

    def test_tarih_sirasi_kalir(self):
        s = ad.degerlendir(KALEM, TARIH)
        self.assertEqual((s["sinif"], s["bulunan"]), ("KALDI", 0))
        self.assertIn("0/3", s["ayrinti"])

    def test_ilk_n_disinda_kalan_sayilmaz(self):
        kalem = dict(KALEM, ilk_n=2)
        self.assertEqual(ad.degerlendir(kalem, ILGI)["sinif"], "KALDI")

    def test_bos_liste_kalir_erisim_sayilmaz(self):
        # "Unavailable ≠ empty": cevap gelmiş ama boşsa sıralama bozuk sayılır.
        self.assertEqual(ad.degerlendir(KALEM, {"results": []})["sinif"], "KALDI")

    def test_buyuk_harf_ve_bosluk_farki(self):
        sonuc = {"results": [_karar("8.  HUKUK DAİRESİ", "2014/14976"), _karar("8. hukuk dairesi", "2014/27629")]}
        self.assertEqual(ad.degerlendir(KALEM, sonuc)["sinif"], "GECTI")

    def test_erisim_ve_hata(self):
        self.assertEqual(ad.degerlendir(KALEM, {"error": "HTTP 503 Service Unavailable"})["sinif"], "ERISIM")
        self.assertEqual(ad.degerlendir(KALEM, {"error": "x", "unavailable": True})["sinif"], "ERISIM")
        self.assertEqual(ad.degerlendir(KALEM, {"error": "Unknown tool: ictihat_ara"})["sinif"], "HATA")
        self.assertEqual(ad.degerlendir(KALEM, {"_metin": "düz metin"})["sinif"], "HATA")

    def test_hiz_siniri_erisim(self):
        # 16.12.2026: Bedesten 429'u (Retry-After yolundaki yedek cevap) unavailable taşımıyordu; kalem HATA oluyordu.
        yedek = {"error": "Bedesten hız sınırı (HTTP 429). Arthur yeniden denemiyor; bir süre sonra tekrar deneyin.",
                 "error_code": "RATE_LIMITED", "retry": True}
        self.assertEqual(ad.degerlendir(KALEM, yedek)["sinif"], "ERISIM")
        self.assertEqual(ad.degerlendir(KALEM, {"error": "Bedesten hız sınırı (HTTP 429)."})["sinif"], "ERISIM")
        self.assertEqual(ad.degerlendir(KALEM, {"error": "HTTP 403", "error_code": "UPSTREAM_REFUSED"})["sinif"], "ERISIM")
        self.assertEqual(ad.degerlendir(KALEM, {"error": "UPSTREAM_RATE_LIMIT: art arda 3 hata, durma",
                                                "error_code": "UPSTREAM_RATE_LIMIT"})["sinif"], "ERISIM")

    def test_ic_kaynak_erisilemezse_erisim(self):
        # mcp #186: iç kaynak o an cevap vermedi, parça erişilemez döndü; kalem HATA değil ERISIM olmalı.
        kalem = {"id": "ic-kaynak", "liste": "oda.sonuclar", "ilk_n": 1, "beklenen": [{"sicil_no": "31177"}]}
        sonuc = {"kimlik": {"sonuclar": []}, "oda": {"error": "Kaynak erişilemedi: timed out",
                                                     "error_code": "UPSTREAM_UNAVAILABLE", "unavailable": True}}
        self.assertEqual(ad.degerlendir(kalem, sonuc)["sinif"], "ERISIM")
        # Biçim bozulması (iç kaynakta liste yok, hata da yok) yine HATA.
        self.assertEqual(ad.degerlendir(kalem, {"oda": {"kaynak": "ornek"}})["sinif"], "HATA")
        # Başka bir parçadaki hata (ör. kimlik) oda ölçümünü bozmaz.
        sonuc = {"kimlik": {"error": "x", "unavailable": True}, "oda": {"sonuclar": [{"sicil_no": "31177"}]}}
        self.assertEqual(ad.degerlendir(kalem, sonuc)["sinif"], "GECTI")

    def test_bicim_degisti_hata_kalir(self):
        # Sayfa yapısı değişti (yapi_degisti, UPSTREAM_FORMAT): unavailable taşısa da kalem HATA, kapı kapanır.
        bicim = {"error": "Sayfa beklenen biçimde değil", "error_code": "UPSTREAM_FORMAT", "unavailable": True}
        kalem = {"id": "ic-kaynak", "liste": "oda.sonuclar", "ilk_n": 1, "beklenen": [{"sicil_no": "31177"}]}
        self.assertEqual(ad.degerlendir(kalem, {"oda": dict(bicim)})["sinif"], "HATA")
        self.assertEqual(ad.degerlendir(KALEM, dict(bicim))["sinif"], "HATA")

    def test_madde_kalemi(self):
        kalem = {"id": "m", "arac": "mevzuat_icinde_ara", "argumanlar": {}, "ilk_n": 3, "en_az": 1,
                 "beklenen": [{"madde_no": "120"}]}
        self.assertEqual(ad.degerlendir(kalem, {"results": [{"madde_no": "120"}]})["sinif"], "GECTI")
        dort = {"results": [{"madde_no": n} for n in ("115", "117", "36", "120")]}
        self.assertEqual(ad.degerlendir(kalem, dort)["sinif"], "KALDI")


class YanitIcerir(unittest.TestCase):
    """T061 qa r2: kalem, satırların yanında yanıtın üst düzey alanında metin de isteyebilir (uyarı notu)."""
    K = {"id": "n", "arac": "mevzuat_ara", "argumanlar": {}, "ilk_n": 1, "en_az": 1,
         "beklenen": [{"type": "TEBLIGLER"}], "yanit_icerir": {"title_match_note": "types=['KANUN']"}}

    def test_not_varsa_gecer(self):
        sonuc = {"results": [{"type": "TEBLIGLER"}], "title_match_note": "... types=['KANUN'] ya da number ..."}
        self.assertEqual(ad.degerlendir(self.K, sonuc)["sinif"], "GECTI")

    def test_not_yoksa_kalir(self):
        s = ad.degerlendir(self.K, {"results": [{"type": "TEBLIGLER"}]})
        self.assertEqual(s["sinif"], "KALDI")
        self.assertIn("title_match_note", s["ayrinti"])

    def test_alan_yoksa_eski_davranis(self):
        k = dict(self.K)
        del k["yanit_icerir"]
        self.assertEqual(ad.degerlendir(k, {"results": [{"type": "TEBLIGLER"}]})["sinif"], "GECTI")


class Secim(unittest.TestCase):
    def test_yerel_indeks_kalemi_yalniz_istenince(self):
        kalemler = [{"id": "a"}, {"id": "b", "yerel_indeks": True}]
        self.assertEqual([k["id"] for k in ad.secilenler(kalemler)], ["a"])
        self.assertEqual([k["id"] for k in ad.secilenler(kalemler, yerel_indeks=True)], ["a", "b"])
        self.assertEqual([k["id"] for k in ad.secilenler(kalemler, ["b"], True)], ["b"])

    def test_arka_uc_secimi(self):
        # T090: kalemin arka_uc alanı yoksa tr; öteki arka uç yalnız kendi ucunda ya da ağ geçidinde (hepsi) koşar.
        kalemler = [{"id": "a"}, {"id": "c", "arka_uc": "ch"}, {"id": "u", "arka_uc": "us"}]
        self.assertEqual([k["id"] for k in ad.secilenler(kalemler)], ["a"])
        self.assertEqual([k["id"] for k in ad.secilenler(kalemler, arka_uc="ch")], ["c"])
        self.assertEqual([k["id"] for k in ad.secilenler(kalemler, arka_uc="hepsi")], ["a", "c", "u"])
        self.assertEqual([ad.kalem_arka_ucu(k) for k in kalemler], ["tr", "ch", "us"])


class Cikis(unittest.TestCase):
    def test_kodlar(self):
        self.assertEqual(ad.cikis_kodu([{"sinif": "GECTI"}]), 0)
        self.assertEqual(ad.cikis_kodu([{"sinif": "GECTI"}, {"sinif": "ERISIM"}]), 2)
        self.assertEqual(ad.cikis_kodu([{"sinif": "ERISIM"}, {"sinif": "KALDI"}]), 1)
        self.assertEqual(ad.cikis_kodu([{"sinif": "HATA"}]), 1)

    def test_issue_govdesi(self):
        metin = ad.issue_govdesi(ad.degerlendir(KALEM, TARIH), KALEM, "https://ornek/kosu")
        self.assertIn("ictihat-haciz-takas", metin)
        self.assertIn("ilk 10 sonuçta yok", metin)
        self.assertIn("https://ornek/kosu", metin)


class KalemDosyasi(unittest.TestCase):
    def test_kalemler_tutarli(self):
        with open(ad.KALEMLER, encoding="utf-8") as f:
            kalemler = json.load(f)["kalemler"]
        self.assertGreaterEqual(len(kalemler), 6)
        idler = [k["id"] for k in kalemler]
        self.assertEqual(len(idler), len(set(idler)))
        for k in kalemler:
            with self.subTest(k["id"]):
                araclar = {
                    "tr": ("ictihat_ara", "mevzuat_icinde_ara", "mevzuat_ara", "aym_ara", "uyusmazlik_ara",
                           "kurum_karari_ara", "resmi_gazete_tara", "mevzuat_guncellik",
                           # T071: spor kaynaklarında arama toplantının ya da kararın içinde yapılır.
                           "kurum_karari_getir",
                           "sirket_ara",   # T089: şirket kimliği
                           "mevzuat_getir",  # T064: kademe ve dayanak tek kayıtta
                           "mevzuat_madde_getir"),  # T064: madde dipnotundaki AYM iptali
                    "ch": ("search_laws",                                     # T090, ch-fedlex-mcp
                           "search_articles", "get_article", "search_decisions"),  # T115: madde ve içtihat
                    "us": ("search_federal_register", "search_cfr"),          # T090, us-federal-mcp
                    "at": ("search_legislation", "get_provision", "search_caselaw"),  # T115, at-ris-mcp
                    "nl": ("search_legislation", "get_provision", "search_caselaw"),  # T115, nl-rechtspraak-mcp
                    "uk": ("search_legislation", "get_provision", "search_caselaw", "get_decision"),  # T112
                    "turkic": ("guide", "search_legislation", "get_provision", "search_caselaw", "get_decision"),  # T122
                }
                self.assertIn(ad.kalem_arka_ucu(k), araclar)
                self.assertIn(k["arac"], araclar[ad.kalem_arka_ucu(k)])
                if k.get("bos_liste"):
                    # Bulunamadı kalemi: satır beklenmez, yönlendirme metni ölçülür.
                    self.assertEqual(k["beklenen"], [])
                    self.assertTrue(k.get("yanit_icerir") or k.get("yanit_icermez"))
                else:
                    self.assertTrue(k["beklenen"] and all(isinstance(b, dict) and b for b in k["beklenen"]))
                    self.assertTrue(1 <= k["en_az"] <= len(k["beklenen"]))
                self.assertGreaterEqual(k["ilk_n"], 1)
                # Beklenen kayıt ölçülmeden yazılmaz.
                self.assertTrue(k.get("olcum") and k.get("kaynak"))
                self.assertTrue(all(isinstance(v, str) and v for v in (k.get("yanit_icerir") or {}).values()))
                self.assertTrue(all(isinstance(v, str) and v for v in (k.get("yanit_icermez") or {}).values()))


class BosListe(unittest.TestCase):
    """T063 r2: bulunamadı kalemi boş liste bekler ve yanıtın yönlendirmesini ölçer (KAYSİS'e gitmemeli)."""
    K = {"id": "b", "arac": "mevzuat_ara", "argumanlar": {}, "ilk_n": 1, "en_az": 0, "beklenen": [],
         "bos_liste": True, "yanit_icerir": {"uyari": "https://www.mevzuat.gov.tr/"},
         "yanit_icermez": {"uyari": "kaysis", "sonraki_adim": "KAYSİS"}}

    def test_dogru_yonlendirme_gecer(self):
        sonuc = {"results": [], "sonraki_adim": "Resmî Gazete; teyit için https://www.mevzuat.gov.tr/",
                 "uyari": "UYARI: veri çekilemedi, teyidiniz gerekli: https://www.mevzuat.gov.tr/"}
        self.assertEqual(ad.degerlendir(self.K, sonuc)["sinif"], "GECTI")

    def test_kaysis_yonlendirmesi_kalir(self):
        sonuc = {"results": [], "sonraki_adim": "önce Resmî Gazete, sonra KAYSİS",
                 "uyari": "UYARI: veri çekilemedi, teyidiniz gerekli: https://www.mevzuat.gov.tr/ https://www.kaysis.gov.tr/"}
        s = ad.degerlendir(self.K, sonuc)
        self.assertEqual(s["sinif"], "KALDI")
        self.assertIn("olmaması gereken", s["ayrinti"])

    def test_sonuc_donerse_kalir(self):
        self.assertEqual(ad.degerlendir(self.K, {"results": [{"number": "1"}]})["sinif"], "KALDI")


if __name__ == "__main__":
    unittest.main()
