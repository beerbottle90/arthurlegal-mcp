"""Araç tanımı parmak izi: modelin okuduğu tanımlar değişince kayıt ve değişiklik satırı şart.

Tanımlar (ad, başlık, açıklama, girdi şeması, işaretler, uç talimatı) `docs/arac-parmak-izi.json`'daki özetlerle
karşılaştırılır. Bilerek yapılan değişiklikte:

    python kalite/arac_parmak_izi.py --yaz --not "neden"

Hesap sabit ortamlı ayrı bir süreçte yapılır (betiğin belgesine bakın); bu dosyadaki öteki testlerin kurduğu sunucudan
ve ortamdaki anahtarlardan etkilenmez.
"""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kalite"))

import arac_parmak_izi as api  # noqa: E402


class AracParmakIziTesti(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kayit = api.oku()
        cls.guncel = api.hesapla()

    def test_tanimlar_kayitla_ayni(self):
        fark = api.farklar(self.kayit["uclar"], self.guncel)
        self.assertEqual(fark, [], "Araç tanımları kayıttan farklı: %s\nBilerek yapıldıysa: "
                         'python kalite/arac_parmak_izi.py --yaz --not "neden"' % api.fark_metni(fark))

    def test_kayit_ozeti_icerikle_uyumlu(self):
        self.assertEqual(self.kayit["ozet"], api.genel_ozet(self.kayit["uclar"]),
                         "arac-parmak-izi.json elle düzenlenmiş; betikle yenileyin")

    def test_son_degisiklik_satiri_kayda_ait(self):
        with open(api.DEGISIKLIKLER, encoding="utf-8") as fh:
            satirlar = [s for s in fh.read().splitlines() if s.startswith("- ")]
        self.assertTrue(satirlar, "ARAC-DEGISIKLIKLERI.md boş")
        m = re.search(r"`([0-9a-f]{16})`", satirlar[-1])
        self.assertIsNotNone(m, "son satırda özet yok: %s" % satirlar[-1])
        self.assertEqual(m.group(1), self.kayit["ozet"][:16],
                         "parmak izi değişmiş ama değişiklik satırı yok; betiği --yaz --not ile çalıştırın")

    def test_uc_uc_ve_talimat_kayitta(self):
        for uc in api.UCLAR:
            self.assertIn(uc, self.guncel)
            self.assertIn(api.TALIMAT, self.guncel[uc])
            self.assertGreater(len(self.guncel[uc]), 1)

    def test_fark_turleri(self):
        eski = {"/mcp": {"a": "1", "b": "2", "c": "3"}}
        yeni = {"/mcp": {"a": "1", "b": "9", "d": "4"}}
        self.assertEqual(api.farklar(eski, yeni),
                         [("/mcp", "b", "değişti"), ("/mcp", "c", "çıktı"), ("/mcp", "d", "eklendi")])


if __name__ == "__main__":
    unittest.main()
