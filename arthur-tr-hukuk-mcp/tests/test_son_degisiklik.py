"""T063 Kurgu 1: metne işlenmiş son değişiklik, Bedesten metninin sonundaki değişiklik tablosundan, ek istek olmadan.

Fikstürler iki gerçek kanun metninin kısaltılmış hâli (06.12.2026'da Bedesten'den alındı; baş ve tablo bölümü):
4857 (eski LİSTE ve yeni TABLO birlikte), 6098 (yalnız TABLO). Ağa çıkmaz.
"""

import io
import os
import sys
import unittest
from unittest import mock

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, KOK)

from sources import bedesten_mevzuat as bm  # noqa: E402


def _oku(ad):
    with io.open(os.path.join(KOK, "tests", "fixtures", ad), encoding="utf-8") as f:
        return f.read()


class Tablo(unittest.TestCase):
    def test_4857_son_satir(self):
        s = bm.son_degisiklik(_oku("mevzuat_4857_tablo.txt"))
        self.assertTrue(s["okundu"])
        self.assertEqual(s["degistiren"], "7578")
        self.assertIn("74", s["maddeler"])
        self.assertIn("Ek Madde 2", s["maddeler"])
        self.assertEqual(s["yururluk_tarihi"], "2026-05-01")
        self.assertGreaterEqual(s["satir_sayisi"], 30)
        self.assertIn("tablo", s["kaynak"])

    def test_6098_son_satir(self):
        s = bm.son_degisiklik(_oku("mevzuat_6098_tablo.txt"))
        self.assertTrue(s["okundu"])
        self.assertEqual(s["degistiren"], "7589")
        self.assertIn("55", s["maddeler"])
        self.assertEqual(s["yururluk_tarihi"], "2026-07-31")

    def test_tablo_yoksa_okunamadi_tahmin_yok(self):
        s = bm.son_degisiklik("İŞ GÜVENCESİ KANUNU\n\nMadde 1: Bu Kanun yayımı tarihinde yürürlüğe girer.\n")
        self.assertFalse(s["okundu"])
        self.assertIn("neden", s)
        self.assertNotIn("degistiren", s)

    def test_bozuk_tablo_okunamadi(self):
        bozuk = ("X KANUNU\n\n1 SAYILI KANUNA EK VE DEĞİŞİKLİK GETİREN MEVZUATIN YÜRÜRLÜĞE GİRİŞ TARİHLERİNİ "
                 "GÖSTERİR TABLO\n\nanlamsız satır\nbaşka bir satır\n")
        s = bm.son_degisiklik(bozuk)
        self.assertFalse(s["okundu"])
        self.assertNotIn("degistiren", s)

    def test_yururluk_hucresi_tarih_degilse_tarih_uydurulmaz(self):
        self.assertEqual(bm._yururluk_gunu("1/1/2019 tarihinden geçerli olmak üzere yayımı tarihinde"), "")
        self.assertEqual(bm._yururluk_gunu("1/5/2026"), "2026-05-01")


class AracAlani(unittest.TestCase):
    def test_get_alani_ek_istek_yok(self):
        c = {"text": _oku("mevzuat_6098_tablo.txt"), "mime": "text/html", "fetched_at": "2026-12-06T00:00:00+03:00"}
        with mock.patch.object(bm, "_icerik", return_value=(c, 0.0)) as ic, \
                mock.patch.object(bm, "_kayit_onbellekte", return_value=None), \
                mock.patch.object(bm, "_fetch", side_effect=AssertionError("ek istek atıldı")):
            out = bm.get({"mevzuat_id": "103273"})
        self.assertEqual(ic.call_count, 1)
        self.assertEqual(out["last_applied_change"]["degistiren"], "7589")

    def test_get_alani_tablosuz_metin(self):
        c = {"text": "KANUN\n\nMadde 1: metin\n", "mime": "text/html", "fetched_at": None}
        with mock.patch.object(bm, "_icerik", return_value=(c, 0.0)), \
                mock.patch.object(bm, "_kayit_onbellekte", return_value=None):
            out = bm.get({"mevzuat_id": "1"})
        self.assertFalse(out["last_applied_change"]["okundu"])
        self.assertIn("okunamadı", out["last_applied_change"]["neden"])


class GuncellikOnerisi(unittest.TestCase):
    def test_yakin_tarihli_degisiklikte_oneri(self):
        from datetime import datetime
        bugun = datetime(2026, 12, 6)
        s6098 = bm.son_degisiklik(_oku("mevzuat_6098_tablo.txt"))        # 31.07.2026: 128 gün
        s4857 = bm.son_degisiklik(_oku("mevzuat_4857_tablo.txt"))        # 01.05.2026: 219 gün
        self.assertIn("tr_mevzuat_guncellik", bm.guncellik_onerisi(s6098, bugun))
        self.assertIsNone(bm.guncellik_onerisi(s4857, bugun))
        self.assertIsNone(bm.guncellik_onerisi({"okundu": False}, bugun))

class BulunamadiSonrakiAdim(unittest.TestCase):
    def test_bos_sonucta_rg_ve_mevzuat_gov_tr_kaysis_yok(self):
        # T063 r2 (A98): KAYSİS adımı ve bağlantısı yok; RG ve teyit için mevzuat.gov.tr; uyarı üç dilde.
        with mock.patch.object(bm, "_call", return_value={"mevzuatList": [], "total": 0}):
            out = bm.search({"query": "Olmayan Bir Kanun Adı"})
        self.assertIn("Resmî Gazete", out["sonraki_adim"])
        self.assertIn("https://www.mevzuat.gov.tr/", out["sonraki_adim"])
        self.assertEqual(out["uyari"], "UYARI: veri çekilemedi, teyidiniz gerekli: https://www.mevzuat.gov.tr/")
        self.assertEqual(set(out["uyari_diller"]), {"tr", "az", "en"})
        self.assertEqual(out["uyari_diller"]["tr"], out["uyari"])
        for metin in out["uyari_diller"].values():
            self.assertTrue(metin.endswith("https://www.mevzuat.gov.tr/"))
        for alan in ("sonraki_adim", "uyari", "uyari_diller"):
            self.assertNotIn("kaysis", str(out[alan]).lower())
            self.assertNotIn("KAYSİS", str(out[alan]))

    def test_guncellik_bulunamadi_kaysis_yok(self):
        from sources import mevzuat_guncellik as mg
        with mock.patch.object(mg, "_kanunu_bul", return_value=(None, None)):
            out = mg.guncellik({"number": "9999"})
        self.assertEqual(out["error_code"], "NOT_FOUND")
        self.assertIn("https://www.mevzuat.gov.tr/", out["sonraki_adim"])
        self.assertNotIn("KAYSİS", out["sonraki_adim"])
        self.assertEqual(set(out["uyari_diller"]), {"tr", "az", "en"})

    def test_sonuc_varsa_not_yok(self):
        m = {"mevzuatId": 1, "mevzuatNo": 4857, "mevzuatAdi": "İŞ KANUNU", "mevzuatTur": {"name": "KANUN"}}
        with mock.patch.object(bm, "_call", return_value={"mevzuatList": [m], "total": 1}):
            out = bm.search({"number": "4857"})
        self.assertNotIn("sonraki_adim", out)
        self.assertNotIn("uyari", out)


if __name__ == "__main__":
    unittest.main()
