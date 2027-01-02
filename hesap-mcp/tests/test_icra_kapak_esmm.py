"""İcra kapak hesabı ve Serbest Meslek Makbuzu (e-SMM) testleri (ağsız).

    python -m unittest discover -s hesap-mcp/tests      # depo kökünden

Oranlar ve tutarlar kodda değil `veri/tarife_2026.json` içindedir; bu testler hem hesabı hem sıfır sabit oran
kuralını hem de tazelik kilidini sınar.
"""

import json
import os
import re
import sys
import unittest
from datetime import date, datetime

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, KOK)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import esmm  # noqa: E402
import icra_kapak  # noqa: E402
import server  # noqa: E402
import tazelik  # noqa: E402
from mcpcore import McpError  # noqa: E402
from test_tazelik import SahteRG, kur, sayfa  # noqa: E402

with open(os.path.join(KOK, "veri", "tarife_2026.json"), encoding="utf-8") as fh:
    VERI = json.load(fh)


def setUpModule():
    tazelik.kur(tazelik.Nobetci(VERI, getir=None))


def tearDownModule():
    tazelik.kur(None)


class VeriVeSifirSabit(unittest.TestCase):
    def test_icra_kapak_ve_esmm_verisi_tam(self):
        ik = VERI["icra_kapak"]
        self.assertEqual([a["kod"] for a in ik["asamalar"]],
                         ["haciz_oncesi", "haciz_sonrasi", "satis_sonrasi", "maas_haczi"])
        self.assertEqual(ik["cezaevi_harci"]["oran_yuzde"], 2.0)
        self.assertEqual(ik["pesin_harc"]["oran_binde"], 5.0)
        self.assertEqual(ik["vazgecme"]["carpan"], 0.5)
        self.assertEqual(ik["vazgecme"]["satis_sonrasi_carpan"], 1.0)

        e = VERI["esmm"]
        self.assertEqual(e["stopaj"]["oran_yuzde"], 20.0)
        self.assertEqual(e["kdv"]["genel"]["oran_yuzde"], 20.0)
        self.assertEqual(e["kdv"]["indirimli"]["oran_yuzde"], 10.0)
        self.assertEqual((e["tevkifat"]["pay"], e["tevkifat"]["payda"]), (9, 10))
        self.assertEqual((e["tevkifat"]["alt_sinir_yil"], e["tevkifat"]["alt_sinir_tl"]), (2027, 15000.0))

    def test_kodda_sabit_oran_ve_tutar_yok(self):
        """icra_kapak.py ve esmm.py içinde sabit tarife oranı ya da tutar görünmemeli."""
        yasakli = [
            "4.55", "9.1", "9.10", "11.38", "2.27", "68.31",
            "15000", "15.000", "935.7", "428.4", "12500", "78125",
            "36.75", "37.75", "29.4", "38.75", "39.75",
        ]
        for dosya in ("icra_kapak.py", "esmm.py"):
            with open(os.path.join(KOK, dosya), encoding="utf-8") as fh:
                kod = fh.read()
            for r in yasakli:
                self.assertNotRegex(kod, r"(?<![\w.])%s(?![\w])" % re.escape(r), (dosya, r))
            # Stopaj (%20), indirimli KDV (%10), cezaevi (%2) ve binde 5 kodda sayısal sabit olmamalı
            for oran in ("0.20", "0.2", "0.10", "0.1", "0.02", "0.005", "0.9", "9/10"):
                self.assertNotRegex(kod, r"(?<![\w.])%s(?![\w])" % re.escape(oran), (dosya, oran))


class IcraKapak(unittest.TestCase):
    def test_ilamsiz_basit_2027_kanuni(self):
        # 2027 ilk yarısı kanuni faiz: 36,75 * 0,80 = %29,40. 100.000 TL için 31 gün: 100000 * 29.4 / 100 * 31 / 365 = 2496.99
        o = icra_kapak.icra_kapak(
            asil_alacak=100_000,
            takip_tarihi=date(2027, 1, 1),
            hesap_tarihi=date(2027, 2, 1),
            takip_turu="ilamsiz",
            faiz_turu="kanuni",
            masraflar=1_500,
            asama="haciz_oncesi",
        )
        self.assertEqual(o["takip"]["takip_cikisi_tl"], 100000.0)
        self.assertEqual(o["faiz_dokumu"][0]["oran"], 29.4)
        self.assertEqual(o["faiz_dokumu"][0]["tutar_tl"], 2496.99)
        # AAÜT m. 11: 100.000 * %16 = 16.000 TL
        kalem = {k["kod"]: k["tutar_tl"] for k in o["kalemler"]}
        self.assertEqual(kalem["icra_vekalet"], 16000.0)
        # Tahsil matrahı = 100.000 + 2.496,99 = 102.496,99
        # Brüt tahsil harcı (%4,55) = 4.663,61; peşin harç mahsubu (binde 5 * 100.000 = 500) -> net 4.163,61
        id_ozet = o["icra_dairesi"]
        self.assertEqual(id_ozet["tahsil_harci_matrahi_tl"], 102496.99)
        self.assertEqual(id_ozet["tahsil_harci_brut_tl"], 4663.61)
        self.assertEqual(id_ozet["pesin_harc_mahsup_tl"], 500.0)
        self.assertEqual(id_ozet["odenecek_tahsil_harci_tl"], 4163.61)
        # Alacaklı toplamı = 100.000 + 2.496,99 + 1.500 + 16.000 = 119.996,99
        self.assertEqual(id_ozet["alacakli_toplam_tl"], 119996.99)
        self.assertEqual(id_ozet["borclunun_odeyecegi_toplam_tl"], 124160.60)
        self.assertEqual(o["toplam_tl"], 124160.60)
        # Cezaevi harcı (2548 m. 1, %2): 102.496,99 * 0,02 = 2.049,94 -> borçluya yükletilmez, alacaklıdan düşülür
        self.assertEqual(id_ozet["cezaevi_harci_tl"], 2049.94)
        self.assertEqual(id_ozet["alacakliya_net_gececek_tl"], 117947.05)
        self.assertEqual(o["ayrica"][0]["tutar_tl"], 2049.94)
        # Haricen anlaşma (492 m. 23): yarısı = 2.331,81; peşin 500 mahsup -> 1.831,81
        har = o["haricen_anlasma"]
        self.assertEqual(har["vazgecme_carpani"], 0.5)
        self.assertEqual(har["haricen_tahsil_harci_brut_tl"], 2331.81)
        self.assertEqual(har["odenecek_vazgecme_harci_tl"], 1831.81)
        self.assertEqual(har["borclunun_odeyecegi_toplam_tl"], 121828.80)
        self.assertEqual(har["cezaevi_harci_tl"], 0.0)

    def test_ilamli_ve_asama_oranlari(self):
        # İlamlı takipte varsayılan peşin harç mahsubu yok; satış sonrası harç %11,38 ve vazgeçme çarpanı 1,0 (tam)
        o = icra_kapak.icra_kapak(
            asil_alacak=200_000,
            takip_tarihi=date(2027, 1, 1),
            hesap_tarihi=date(2027, 1, 1),
            takip_turu="ilamli",
            faiz_turu="yok",
            asama="satis_sonrasi",
            odeme_suresinde=True,
        )
        self.assertEqual(o["icra_dairesi"]["pesin_harc_mahsup_tl"], 0.0)
        self.assertEqual(o["icra_dairesi"]["tahsil_harci_orani_yuzde"], 11.38)
        self.assertEqual(o["icra_dairesi"]["tahsil_harci_brut_tl"], 22760.0)
        self.assertEqual(o["haricen_anlasma"]["vazgecme_carpani"], 1.0)
        self.assertEqual(o["haricen_anlasma"]["odenecek_vazgecme_harci_tl"], 22760.0)
        # AAÜT m. 11/4 ödeme süresi indirimi: 200.000 * %16 = 32.000 * 3/4 = 24.000
        kalem = {k["kod"]: k["tutar_tl"] for k in o["kalemler"]}
        self.assertEqual(kalem["icra_vekalet"], 24000.0)

        # Haciz sonrası (%9,10) ve maaş haczi (%4,55)
        hs = icra_kapak.icra_kapak(100_000, date(2027, 1, 1), date(2027, 1, 1), takip_turu="ilamli", faiz_turu="yok",
                                   asama="haciz_sonrasi")
        self.assertEqual(hs["icra_dairesi"]["tahsil_harci_orani_yuzde"], 9.1)
        self.assertEqual(hs["icra_dairesi"]["tahsil_harci_brut_tl"], 9100.0)
        mh = icra_kapak.icra_kapak(100_000, date(2027, 1, 1), date(2027, 1, 1), takip_turu="ilamli", faiz_turu="yok",
                                   asama="maas_haczi")
        self.assertEqual(mh["icra_dairesi"]["tahsil_harci_orani_yuzde"], 4.55)
        self.assertEqual(mh["icra_dairesi"]["tahsil_harci_brut_tl"], 4550.0)

    def test_tbk_100_kronolojik_kismi_odeme_mahsubu(self):
        # 100.000 TL asıl, 2.000 TL masraf, %36,5 sabit faiz (günlük tam 100 TL)
        # 10 gün sonra (11.01.2027): 1.000 TL faiz işler. 13.000 TL ödeme -> 2.000 masrafa, 1.000 faize, 10.000 asıla -> kalan asıl 90.000 TL.
        # Sonraki 10 gün (21.01.2027): 90.000 * 36,5 / 100 * 10 / 365 = 900 TL faiz işler.
        o = icra_kapak.icra_kapak(
            asil_alacak=100_000,
            takip_tarihi=date(2027, 1, 1),
            hesap_tarihi=date(2027, 1, 21),
            takip_turu="ilamli",
            faiz_turu="sabit",
            faiz_orani=36.5,
            masraflar=2_000,
            kismi_odemeler=[{"tarih": "11.01.2027", "tutar": "13.000,00"}],
        )
        self.assertEqual(len(o["mahsup_dokumu"]), 1)
        m = o["mahsup_dokumu"][0]
        self.assertEqual((m["masrafa_mahsup_tl"], m["faize_mahsup_tl"], m["asil_alacaga_mahsup_tl"]),
                         (2000.0, 1000.0, 10000.0))
        self.assertEqual((m["kalan_masraf_tl"], m["kalan_faiz_tl"], m["kalan_asil_tl"]), (0.0, 0.0, 90000.0))
        kalem = {k["kod"]: k["tutar_tl"] for k in o["kalemler"]}
        self.assertEqual(kalem["asil_alacak"], 90000.0)
        self.assertEqual(kalem["faiz"], 900.0)
        self.assertEqual(kalem["masraflar"], 0.0)

    def test_kismi_odeme_binlik_ayrac_ve_fazla_odeme(self):
        o = icra_kapak.icra_kapak(
            asil_alacak=50_000,
            takip_tarihi=date(2027, 1, 1),
            hesap_tarihi=date(2027, 1, 10),
            takip_turu="ilamli",
            faiz_turu="yok",
            kismi_odemeler=[{"tarih": "2027-01-05", "tutar": "60.000"}],
        )
        m = o["mahsup_dokumu"][0]
        self.assertEqual(m["asil_alacaga_mahsup_tl"], 50000.0)
        self.assertEqual(m["fazla_odeme_tl"], 10000.0)
        self.assertEqual(o["icra_dairesi"]["tahsil_harci_matrahi_tl"], 0.0)

    def test_hatalar(self):
        H = icra_kapak.HesapHatasi
        with self.assertRaises(H):
            icra_kapak.icra_kapak(0, date(2027, 1, 1), date(2027, 2, 1))
        with self.assertRaises(H):
            icra_kapak.icra_kapak(10_000, date(2027, 2, 1), date(2027, 1, 1))
        with self.assertRaises(H):
            icra_kapak.icra_kapak(10_000, date(2027, 1, 1), date(2027, 2, 1), faiz_turu="sabit")
        with self.assertRaises(H):
            icra_kapak.icra_kapak(10_000, date(2027, 1, 1), date(2027, 2, 1), asama="uydurma")
        with self.assertRaises(H):
            icra_kapak.icra_kapak(10_000, date(2027, 1, 1), date(2027, 2, 1),
                                  kismi_odemeler=[{"tarih": "2026-12-31", "tutar": 100}])


class Esmm(unittest.TestCase):
    def test_sirket_brutten_genel(self):
        # 10.000 TL brüt: stopaj %20 = 2.000, net = 8.000, KDV %20 = 2.000, tahsil = 10.000
        o = esmm.esmm(10_000, hesap_yonu="brutten", musteri_turu="sirket", hizmet_turu="dava_icra", kdv_turu="genel")
        self.assertEqual((o["brut_ucret_tl"], o["stopaj_tl"], o["net_ucret_tl"], o["hesaplanan_kdv_tl"],
                          o["tahsil_edilen_tl"], o["kdv_dahil_toplam_tl"]),
                         (10000.0, 2000.0, 8000.0, 2000.0, 10000.0, 12000.0))
        self.assertFalse(o["kdv_tevkifati_uygulandi"])
        self.assertEqual(o["alici_vergi_dairesi_toplam_tl"], 2000.0)

    def test_sahis_stopajsiz_ve_indirimli_kdv(self):
        # Gerçek kişi (stopaj yok), aile/tüketici %10 KDV: 10.000 brüt -> KDV 1.000 -> tahsil 11.000
        o = esmm.esmm(10_000, hesap_yonu="brutten", musteri_turu="sahis", hizmet_turu="dava_icra", kdv_turu="indirimli")
        self.assertEqual((o["stopaj_orani_yuzde"], o["stopaj_tl"], o["kdv_orani_yuzde"], o["hesaplanan_kdv_tl"],
                          o["tahsil_edilen_tl"]),
                         (0.0, 0.0, 10.0, 1000.0, 11000.0))
        self.assertFalse(o["kdv_tevkifati_uygulandi"])

    def test_kurum_danismanlik_otomatik_tevkifat_sinir_ustu_ve_alti(self):
        # 20.000 TL brüt -> KDV dahil 24.000 > 15.000 TL sınır -> 9/10 tevkifat uygulanır
        # Stopaj 4.000, net 16.000, KDV 4.000, tevkif 3.600, ödenen KDV 400 -> tahsil 16.400
        ust = esmm.esmm(20_000, hesap_yonu="brutten", musteri_turu="kurum", hizmet_turu="danismanlik")
        self.assertTrue(ust["kdv_tevkifati_uygulandi"])
        self.assertEqual(ust["kdv_tevkifat_orani"], "9/10")
        self.assertEqual((ust["tevkif_edilen_kdv_tl"], ust["beyan_edilen_kdv_tl"], ust["tahsil_edilen_tl"],
                          ust["alici_vergi_dairesi_toplam_tl"]),
                         (3600.0, 400.0, 16400.0, 7600.0))

        # 10.000 TL brüt -> KDV dahil 12.000 <= 15.000 TL -> tevkifat uygulanmaz
        alt = esmm.esmm(10_000, hesap_yonu="brutten", musteri_turu="kurum", hizmet_turu="danismanlik")
        self.assertFalse(alt["kdv_tevkifati_uygulandi"])
        self.assertEqual(alt["tevkif_edilen_kdv_tl"], 0.0)
        self.assertTrue(any("15.000,00 TL" in n for n in alt["notlar"]))

    def test_kurum_dava_icra_tevkifatsiz(self):
        # KDV GUT I/C-2.1.3.2.2: yargı mercileri nezdindeki vekâlet hizmetleri (dava/icra) kurumda da tevkifatsız
        o = esmm.esmm(50_000, hesap_yonu="brutten", musteri_turu="kurum", hizmet_turu="dava_icra")
        self.assertFalse(o["kdv_tevkifati_uygulandi"])
        self.assertEqual(o["tahsil_edilen_tl"], 50000.0)

    def test_netten_ve_kdv_dahilden(self):
        # Kurum + danışmanlık, ele geçen 16.400 TL -> brüt 20.000 TL (0.8 + 0.02 = 0.82 -> 16400 / 0.82 = 20000)
        net = esmm.esmm(16_400, hesap_yonu="netten", musteri_turu="kurum", hizmet_turu="danismanlik")
        self.assertTrue(net["kdv_tevkifati_uygulandi"])
        self.assertEqual(net["brut_ucret_tl"], 20000.0)
        self.assertEqual(net["tahsil_edilen_tl"], 16400.0)

        # KDV dahilden: 12.000 TL (%20 KDV) -> brüt 10.000 TL
        kd = esmm.esmm(12_000, hesap_yonu="kdv_dahil", musteri_turu="sirket", hizmet_turu="dava_icra")
        self.assertEqual(kd["brut_ucret_tl"], 10000.0)
        self.assertEqual(kd["hesaplanan_kdv_tl"], 2000.0)

    def test_zorunlu_tevkifat_uyarisi(self):
        o = esmm.esmm(5_000, musteri_turu="sahis", hizmet_turu="dava_icra", kdv_tevkifati=True)
        self.assertTrue(o["kdv_tevkifati_uygulandi"])
        self.assertTrue(any("dava ve icra" in t for t in o["teyit_edin"]))
        self.assertTrue(any("belirlenmiş alıcılar" in t for t in o["teyit_edin"]))
        self.assertTrue(any("alt sınırının" in t for t in o["teyit_edin"]))

    def test_hatalar(self):
        H = esmm.HesapHatasi
        with self.assertRaises(H):
            esmm.esmm(0)
        with self.assertRaises(H):
            esmm.esmm(1000, hesap_yonu="uydurma")
        with self.assertRaises(H):
            esmm.esmm(1000, musteri_turu="uydurma")
        with self.assertRaises(H):
            esmm.esmm(1000, hizmet_turu="uydurma")
        with self.assertRaises(H):
            esmm.esmm(1000, kdv_turu="uydurma")


class AracVeTazelik(unittest.TestCase):
    def tearDown(self):
        tazelik.kur(tazelik.Nobetci(VERI, getir=None))

    def test_arac_cagrilari_ve_menu(self):
        m = json.loads(server._t_kalemler({}))
        self.assertIn("icra_kapak", m)
        self.assertIn("esmm", m)
        k_ik = json.loads(server._t_kalemler({"kart": "icra_kapak"}))
        self.assertEqual(list(k_ik), ["UYARI", "tazelik", "surum", "icra_kapak", "veri"])
        k_e = json.loads(server._t_kalemler({"kart": "esmm"}))
        self.assertEqual(list(k_e), ["UYARI", "tazelik", "surum", "esmm", "veri"])

        ik = json.loads(server._t_icra_kapak({
            "asil_alacak": "100.000,00", "takip_tarihi": "01.01.2027", "hesap_tarihi": "01.02.2027",
        }))
        self.assertEqual(ik["toplam_tl"], 122660.60)
        e = json.loads(server._t_esmm({"tutar": "10.000,00", "musteri_turu": "sirket"}))
        self.assertEqual(e["toplam_tl"], 10000.0)

        with self.assertRaises(McpError):
            server._t_icra_kapak({"asil_alacak": "-10", "takip_tarihi": "01.01.2027", "hesap_tarihi": "01.02.2027"})
        with self.assertRaises(McpError):
            server._t_esmm({"tutar": "-5"})

    def test_yeni_duzenleme_kilitleri(self):
        g = date(2027, 1, 5)
        n, _ = kur(SahteRG({tazelik.gun_url(g): (200, sayfa(g, [
            ("CUMHURBAŞKANI KARARI", "Mal ve Hizmetlere Uygulanacak Katma Değer Vergisi Oranlarının Tespitine İlişkin Karar",
             "20270105-2.pdf")]))}), an=datetime(2027, 1, 5, 10, 0, tzinfo=tazelik.TR))
        tazelik.kur(n)
        e = json.loads(server._t_esmm({"tutar": 10000}))
        self.assertEqual(e["tazelik"]["durum"], "yeni_duzenleme")
        self.assertIsNone(e["toplam_tl"])
        self.assertIsInstance(e["teyit_bekleyen_tutarlar"]["toplam_tl"], float)
        # KDV oranı değişikliği icra_kapak kartını kilitlemez
        ik = json.loads(server._t_icra_kapak({
            "asil_alacak": 10000, "takip_tarihi": "01.01.2027", "hesap_tarihi": "05.01.2027",
        }))
        self.assertEqual(ik["tazelik"]["durum"], "guncel")
        self.assertIsInstance(ik["toplam_tl"], float)

        # Harç tebliği icra_kapak kartını kilitler, esmm kartını kilitlemez
        n2, _ = kur(SahteRG({tazelik.gun_url(g): (200, sayfa(g, [
            ("TEBLİĞLER", "Harçlar Kanunu Genel Tebliği (Seri No: 102)", "20270105-3.pdf")]))}),
            an=datetime(2027, 1, 5, 10, 0, tzinfo=tazelik.TR))
        tazelik.kur(n2)
        ik2 = json.loads(server._t_icra_kapak({
            "asil_alacak": 10000, "takip_tarihi": "01.01.2027", "hesap_tarihi": "05.01.2027",
        }))
        self.assertEqual(ik2["tazelik"]["durum"], "yeni_duzenleme")
        self.assertIsNone(ik2["toplam_tl"])
        e2 = json.loads(server._t_esmm({"tutar": 10000}))
        self.assertEqual(e2["tazelik"]["durum"], "guncel")

    def test_vuk602_bilinen_esmm_kilitlemez(self):
        g = date(2026, 12, 31)
        rg = SahteRG({
            tazelik.gun_url(g): (200, sayfa(g, [("TEBLİĞLER", "Sıradan Tebliğ", "20261231-1.htm")], mukerrerler=[5], sayi="33477")),
            tazelik.gun_url(g, 5): (200, sayfa(g, [
                ("TEBLİĞLER", "Vergi Usul Kanunu Genel Tebliği (Sıra No: 602)", "20261231M5-22.pdf"),
                ("TEBLİĞLER", "Katma Değer Vergisi Genel Uygulama Tebliğinde Değişiklik Yapılmasına Dair Tebliğ (Seri No: 59)",
                 "20261231M5-14.pdf"),
            ], mukerrer=5, sayi="33477")),
        })
        n, _ = kur(rg, an=datetime(2027, 1, 1, 10, 0, tzinfo=tazelik.TR))
        tazelik.kur(n)
        e = json.loads(server._t_esmm({"tutar": 20000, "musteri_turu": "kurum", "hizmet_turu": "danismanlik"}))
        self.assertEqual(e["tazelik"]["durum"], "guncel")
        self.assertIsInstance(e["toplam_tl"], float)


if __name__ == "__main__":
    unittest.main()
