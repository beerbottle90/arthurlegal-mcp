"""T093: Kamu İhale Kurumu (KİK) yalnız bağlantı kaynağı. Ağsız: kaynağın istemcisi yok, hiçbir istek gönderilmez.

EKAP sorguları 07.12.2026'da Cloudflare Turnstile insan doğrulaması ve girişe yönlendiren isimsiz kota arkasındaydı
(A123: bağlantı şimdi, köprü sonra). Düzenleyici kurul kararları Resmî Gazete'den okunur; çağrının sözcükleri
07.12.2026'da canlı denenen künyeyle (RG 23.08.2024, S. 32641) ölçülür.

    PYTHONIOENCODING=utf-8 python -m unittest tests.test_kik
"""

from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import server  # noqa: E402
import sources  # noqa: E402
from sources import kik  # noqa: E402
from sources.resmi_gazete import count_hits  # noqa: E402

DILLER = ("tr", "az", "en")
EKAP = "https://ekapv2.kik.gov.tr"
BEKLENEN = [EKAP + "/sorgulamalar/kurul-kararlari", EKAP + "/sorgulamalar/kurul-karar-tutanaklari",
            EKAP + "/sorgulamalar/itirazen-sikayet-basvurusu-sorgulama", EKAP + "/sorgulamalar/yasak-sorgulama",
            EKAP + "/ekap/search", "https://www.ihale.gov.tr/"]


class Cevap(unittest.TestCase):
    def test_arama_ve_getir_resmi_sayfa_ve_neden_doner(self):
        for out in (server.t_kurum_ara({"kurum": "kik", "query": "itirazen şikâyet"}),
                    server.t_kurum_getir({"kurum": "kik", "id": "2024/UH.II-1"}),
                    server.t_kurum_ara({"kurum": "kik", "params": {"query": "yasaklı"}})):
            self.assertEqual(out["tur"], "yalnız bağlantı")
            self.assertNotIn("results", out)          # "karar yok" gibi okunamaz
            self.assertNotIn("unavailable", out)
            self.assertEqual(out["kurum"], "kik")
            self.assertEqual([b["url"] for b in out["baglantilar"]], BEKLENEN)
            self.assertEqual(out["source_url"], BEKLENEN[0])
            self.assertIn("Turnstile", out["neden"])
            self.assertIn("karar yok", out["not"])
            self.assertTrue(out["query"])

    def test_uyarilar_uc_dilde(self):
        out = server.t_kurum_ara({"kurum": "kik"})
        self.assertEqual([u["kod"] for u in out["uyarilar"]], ["S8", "KIK1"])
        for u in out["uyarilar"]:
            self.assertEqual(len({u[d] for d in DILLER}), 3, u["kod"])   # üç ayrı metin
        for d in DILLER:
            metin = out["uyari_diller"][d]
            self.assertIn(BEKLENEN[0], metin, d)                          # S8: resmî sayfa
            self.assertIn(BEKLENEN[2], metin, d)                          # KIK1: itirazen şikâyet sorgusu
            self.assertIn('tr_resmi_gazete_tara(query="Kamu İhale Kurulu"', metin, d)
        self.assertEqual(out["uyari"], out["uyari_diller"]["tr"])
        self.assertNotIn("query", out)                                    # soru yoksa yankı da yok

    def test_metinlerde_tire_yok(self):
        out = server.t_kurum_ara({"kurum": "kik"})
        metinler = [out["neden"], out["not"], out["ilgili"], kik.SOURCE.label, kik.SOURCE.notes]
        metinler += [u[d] for u in out["uyarilar"] for d in DILLER] + [b["ad"] for b in out["baglantilar"]]
        for m in metinler:
            for tire in ("–", "—", " - "):
                self.assertNotIn(tire, m, m)


class ResmiGazeteYolu(unittest.TestCase):
    def test_cagri(self):
        out = server.t_kurum_ara({"kurum": "kik"})
        self.assertEqual(out["resmi_gazete_cagrisi"], {"arac": "tr_resmi_gazete_tara", "query": "Kamu İhale Kurulu"})
        self.assertIn("resmi_gazete_getir", out["ilgili"])

    def test_sorgu_kurul_kararini_bulur_tebligi_bulmaz(self):
        """resmi_gazete fihristinin harfi harfine süzgeci (her sözcük başlık ve bölümde geçmeli); 23.08.2024 fihristi."""
        sorgu = kik.RG_CAGRISI["query"].split()
        karar = "Kamu İhale Kurulunun 12/06/2024 Tarihli ve 2024/DK.D-105 Sayılı Kararı KURUL KARARLARI"
        teblig = "Kamu İhale Genel Tebliğinde Değişiklik Yapılmasına Dair Tebliğ TEBLİĞLER"
        self.assertTrue(all(count_hits(karar, t) for t in sorgu))
        self.assertFalse(all(count_hits(teblig, t) for t in sorgu))


class Kayit(unittest.TestCase):
    def test_istek_gondermez(self):
        src = sources.get("kik")
        self.assertIsNone(src.search)
        self.assertIsNone(src.get)
        self.assertFalse(src.crawlable)
        self.assertFalse(src.live)
        self.assertFalse(src.karar_verir())
        self.assertFalse(hasattr(kik, "_http"))
        self.assertEqual(sources.failed(), {})

    def test_kurum_listesi_ve_sayilar(self):
        liste = server.t_kurum_listesi({})
        k = {x["key"]: x for x in liste["kurumlar"]}["kik"]
        self.assertEqual(k["tur"], "yalnız bağlantı")
        self.assertEqual(k["search_params"], [])
        self.assertEqual(k["homepage"], BEKLENEN[0])
        self.assertNotIn("nitelik", k)                                    # devlet kurumu: nitelik satırı yok
        # 29 karar veren, 11 yalnız bağlantı (T071'in 10 spor kurumu ve KİK).
        self.assertEqual(liste["total"], 40)
        self.assertEqual(sum(1 for s in server.KURUM if s.karar_verir()), 29)
        self.assertEqual(sum(1 for s in server.KURUM if s.tur() == "yalnız bağlantı"), 11)

    def test_talimat_ve_rehber(self):
        for metin in (server.INSTRUCTIONS, server.GUIDE):
            self.assertIn("kik", metin)
            self.assertIn('resmi_gazete_tara(query="Kamu İhale Kurulu"', metin)
            self.assertNotIn("KİK, TÜRKPATENT", metin)                    # eski "KİK YOK" cümlesi kalktı
            self.assertIn("TÜRKPATENT, İSTAÇ ve Kamu Denetçiliği Kurumu", metin)
        self.assertIn("uyari_diller", server.INSTRUCTIONS)
        self.assertIn("29 kurumun", server.INSTRUCTIONS)


if __name__ == "__main__":
    unittest.main()
