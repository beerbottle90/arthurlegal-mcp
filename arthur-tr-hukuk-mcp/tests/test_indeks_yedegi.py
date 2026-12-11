"""Canlı ve dizinli kurumda site cevap vermezse yerel indeks yedeği (11.12.2026 denetimi).

Ağ yok. Etik Kurulu'nun sitesi Fly'dan zaman aşımına düşüyordu; indeks kararların tam metnini taşıdığı halde
araç yalnız hata dönüyordu. Artık cevap indeksten gelir: önce UYARI satırı, sonra "son tarama kopyası" uyarısı,
canlı hata `canli_hata` alanında korunur. Indekste karşılığı yoksa canlı hata aynen kalır (boş liste yok).

    python -m unittest discover -s tests -p "test_indeks_yedegi.py"
"""

from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import server  # noqa: E402
import sources  # noqa: E402

HATA = {"error": "Kamu Görevlileri Etik Kurulu kaynağına erişilemedi: HTTP 0 ... timed out",
        "error_code": "UPSTREAM_UNAVAILABLE", "unavailable": True, "retry": True,
        "source_url": "https://www.etik.gov.tr/kararlar/etik-ihlal-kararlari/",
        "uyari": "UYARI: veri çekilemedi, teyidiniz gerekli: https://www.etik.gov.tr/kararlar/etik-ihlal-kararlari/"}
BELGE = {"page": 1, "total_pages": 1, "chars": 40, "has_more": False, "text": "Etik Kurulu kararının tam metni.",
         "id": "etik_kurulu:ihlal:2022/72", "ref": "etik_kurulu:ihlal:2022/72",
         "citation": "Kamu Görevlileri Etik Kurulu, 2022/72 sayılı karar", "metin_kaynagi": "yerel indeks"}


class IndeksYedegi(unittest.TestCase):
    def setUp(self):
        self.src = sources.get("etik_kurulu")

    def test_getir_canli_hatada_indeksten_ve_uyariyla(self):
        with mock.patch.object(self.src, "get", return_value=dict(HATA)), \
                mock.patch.object(server, "_yerel_belge", return_value=dict(BELGE)):
            out = server.t_kurum_getir({"kurum": "etik_kurulu", "id": "etik_kurulu:ihlal:2022/72"})
        self.assertEqual(out["text"], BELGE["text"])
        self.assertIn("timed out", out["canli_hata"])
        self.assertIn("canlı kaynağa erişilemedi", out["metin_kaynagi"])
        self.assertTrue(out["uyari"].startswith("UYARI: veri çekilemedi"))
        self.assertIn("son tarama", out["uyari"])
        self.assertEqual(len(out["uyari_diller"]), 3)

    def test_arama_canli_hatada_indeksten(self):
        yerel = {"query": "hediye", "total": 1, "results": [{"ref": "etik_kurulu:ihlal:2022/72"}]}
        with mock.patch.object(self.src, "search", return_value=dict(HATA)), \
                mock.patch.object(server, "_yerel_kurum_ara", return_value=yerel):
            out = server.t_kurum_ara({"kurum": "etik_kurulu", "query": "hediye"})
        self.assertEqual(out["results"], yerel["results"])
        self.assertTrue(out["uyari"].startswith("UYARI: veri çekilemedi"))

    def test_indekste_yoksa_canli_hata_kalir(self):
        with mock.patch.object(self.src, "get", return_value=dict(HATA)), \
                mock.patch.object(server, "_yerel_belge", return_value=None):
            out = server.t_kurum_getir({"kurum": "etik_kurulu", "id": "yok"})
        self.assertEqual(out["error_code"], "UPSTREAM_UNAVAILABLE")

    def test_bos_indeks_aramasi_bos_liste_vermez(self):
        with mock.patch.object(self.src, "search", return_value=dict(HATA)), \
                mock.patch.object(server, "_yerel_kurum_ara", return_value={"results": [], "total": 0}):
            out = server.t_kurum_ara({"kurum": "etik_kurulu", "query": "hediye"})
        self.assertEqual(out["error_code"], "UPSTREAM_UNAVAILABLE")

    def test_dizinsiz_canli_kaynakta_yedek_yok(self):
        tbmm = sources.get("tbmm")
        with mock.patch.object(tbmm, "get", return_value=dict(HATA)):
            out = server.t_kurum_getir({"kurum": "tbmm", "id": "kanun:x"})
        self.assertEqual(out["error_code"], "UPSTREAM_UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
