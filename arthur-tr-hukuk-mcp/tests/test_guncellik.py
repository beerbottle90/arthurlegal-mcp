"""T063 Kurgu 2: güncellik denetimi (sources/mevzuat_guncellik.py). Ağa çıkmaz.

Fikstürler: iki gerçek AYM kararının kısaltılmış metni (06.12.2026'da AYM Kararlar Bilgi Bankası'ndan):
E. 2025/149, K. 2026/159 (1475 m. 14, ret; karşıoy gerekçesinde "iptaline" geçer) ve E. 2025/164, K. 2026/105
(2942 geçici m. 6, iptal, dokuz ay ertelemeli; RG 02.12.2026, S. 33448). Kanun metinleri tests/fixtures'tan.
"""

import io
import os
import sys
import unittest
from datetime import date
from unittest import mock

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, KOK)

from sources import bedesten_mevzuat as bm  # noqa: E402
from sources import mevzuat_guncellik as g  # noqa: E402

BUGUN = date(2026, 12, 6)


def _oku(ad):
    with io.open(os.path.join(KOK, "tests", "fixtures", ad), encoding="utf-8") as f:
        return f.read()


def _kayit(mid, no, ad, rg_tarih, rg_sayi, tur="KANUN"):
    return {"mevzuatId": mid, "mevzuatNo": no, "mevzuatAdi": ad, "mevzuatTur": {"name": tur},
            "resmiGazeteTarihi": rg_tarih, "resmiGazeteSayisi": rg_sayi, "mukerrer": "HAYIR", "mevzuatTertip": "5"}


def _satir(m):
    return bm._satir(m)


class _Ortam:
    """Bedesten, AYM ve RG taklitleri; her senaryo kendi verisini verir."""

    def __init__(self, kanunlar, metinler, atif_listesi, aym_sonuclari, aym_metinleri, fihrist, kapsam):
        self.kanunlar, self.metinler, self.atif = kanunlar, metinler, atif_listesi
        self.aym, self.aym_metin, self.fihrist, self.kapsam = aym_sonuclari, aym_metinleri, fihrist, kapsam
        self.fihrist_cagri = []

    def search(self, args):
        no = str(args.get("number"))
        return {"results": [_satir(m) for m in self.kanunlar if str(m["mevzuatNo"]) == no]}

    def icerik(self, tur, mid):
        return {"text": self.metinler[str(mid)], "mime": "text/html"}, 0.0

    def fetch(self, path, data, paging=False):
        return {"mevzuatList": self.atif if data.get("pageNumber") == 1 else [], "total": len(self.atif)}

    def aym_sayfa(self, number, sayfa):
        return {"results": self.aym if sayfa == 1 else [], "total": len(self.aym)}

    def fihrist_oku(self, d, muk, timeout):
        self.fihrist_cagri.append((d.isoformat(), muk))
        v = self.fihrist.get((d.isoformat(), muk))
        if v is None:
            return {"yok": True, "url": "x"}
        return v

    def calistir(self, args):
        with mock.patch.object(bm, "search", self.search), \
                mock.patch.object(bm, "_icerik", self.icerik), \
                mock.patch.object(bm, "_fetch", self.fetch), \
                mock.patch.object(bm, "_kapsam_siniri", lambda: self.kapsam), \
                mock.patch.object(g, "_aym_sayfa", self.aym_sayfa), \
                mock.patch.object(g, "_aym_metni", lambda uid: self.aym_metin[uid]), \
                mock.patch.object(g, "_fihrist_oku", self.fihrist_oku), \
                mock.patch.object(g, "_bugun", lambda: BUGUN):
            return g.guncellik(args)


def _aym(uid, esas, karar, rg, konu):
    it = {"id": uid, "kind": "norm", "karar_no": karar, "esas_no": esas, "karar_tarihi": "2026-05-13", "rg": rg,
          "subject": konu, "source_url": "https://normkararlarbilgibankasi.anayasa.gov.tr/x/" + uid}
    it["citation"] = "AYM, E. %s, K. %s (RG %s)" % (esas, karar, rg)
    return it


_2942_METNI = ("KAMULAŞTIRMA KANUNU\n\nKanun Numarası : 2942\n\nMADDE 1 – metin\n\nGeçici Madde 6 – metin\n\n"
               "2942 SAYILI KANUNA EK VE DEĞİŞİKLİK GETİREN MEVZUATIN VEYA ANAYASA MAHKEMESİ KARARLARININ "
               "YÜRÜRLÜĞE GİRİŞ TARİHLERİNİ GÖSTERİR TABLO\n\n"
               "Değiştiren Kanunun/ KHK’nin veya İptal Eden Anayasa Mahkemesi Kararının Numarası\n\n"
               "2942 sayılı Kanunun değişen veya iptal edilen maddeleri\n\nYürürlüğe Giriş Tarihi\n\n"
               "Anayasa Mahkemesinin 13/5/2026 tarihli ve E.:2026/24, K.: 2026/106 sayılı Kararı\n\nGeçici Madde 6\n\n"
               "1/7/2026\n\n[1] dipnot\n")


class AdayBulur(unittest.TestCase):
    def setUp(self):
        konu = ("İTİRAZIN KONUSU: 4/11/1983 tarihli ve 2942 sayılı Kamulaştırma Kanunu’nun geçici 6. maddesinin "
                "iptaline karar verilmesi talebidir.")
        self.o = _Ortam(
            kanunlar=[_kayit(1, 2942, "KAMULAŞTIRMA KANUNU", "1983-11-08T00:00:00", "18215")],
            metinler={"1": _2942_METNI}, atif_listesi=[],
            aym_sonuclari=[_aym("yeni", "2025/164", "2026/105", "2026-12-02/33448", konu),
                           _aym("islenmis", "2026/24", "2026/106", "2026-07-15/33310", konu),
                           _aym("ret", "2025/149", "2026/159", "2026-11-30/33446", konu),
                           _aym("baska", "2026/9", "2026/9", "2026-11-01/33400",
                                "İTİRAZIN KONUSU: 6100 sayılı Kanun’un 2942 ile ilgisi olmayan ...")],
            aym_metinleri={"yeni": _oku("aym_2025_164_iptal.txt"), "ret": _oku("aym_2025_149_ret.txt")},
            fihrist={("2026-09-18", 0): {"items": [], "number": "33374", "citation": "RG 18.09.2026, S. 33374",
                                         "url": "u"}},
            kapsam={"rg_date": "2026-09-17", "rg_number": "33373"})

    def test_islenmemis_iptal_aday_olur(self):
        r = self.o.calistir({"number": "2942", "rg_gun": 1})
        self.assertEqual(len(r["adaylar"]), 1, r["adaylar"])
        a = r["adaylar"][0]
        self.assertEqual(a["rg"], "RG 02.12.2026, S. 33448")
        self.assertEqual(a["not"], g.NOT_ISLENMEMIS)
        self.assertIn("normkararlarbilgibankasi", a["baglanti"])
        self.assertEqual(a["hukum"]["sonuc"], "iptal")
        self.assertIn("hesaplanan tarih 02.09.2027", a["yururluk"]["durum"])
        self.assertIn("bugün yürürlükte değil", a["yururluk"]["durum"])
        self.assertFalse(a["yururluk"]["bugun_yururlukte"])

    def test_tablodaki_ret_ve_baska_konu_ayiklanir(self):
        r = self.o.calistir({"number": "2942", "rg_gun": 1})
        aym = r["taranan"]["aym"]
        self.assertEqual(len(aym["metinde_anilan"]), 1)                 # K. 2026/106 tabloda
        self.assertEqual([x["sonuc"] for x in aym["metni_degistirmeyen"]], ["ret"])
        self.assertNotIn("2026/9", str(r["adaylar"]))                     # konusu başka kanun

    def test_devam_alani_ve_taranan_aralik(self):
        r = self.o.calistir({"number": "2942", "rg_gun": 1})
        self.assertEqual(r["devam"]["rg_date_from"], "2026-09-19")
        self.assertEqual(r["taranan"]["rg_fihristi"]["aralik"], ["2026-09-18", "2026-12-06"])
        self.assertIn("taranmadı", " ".join(r["eksik"]))

    def test_devam_cagrisi_yalniz_rg_tarar(self):
        r = self.o.calistir({"number": "2942", "rg_gun": 1, "rg_date_from": "2026-09-19"})
        self.assertIn("devam_cagrisi", r["taranan"])
        self.assertNotIn("aym", r["taranan"])
        self.assertEqual(self.o.fihrist_cagri[0], ("2026-09-19", 0))


class AdayYok(unittest.TestCase):
    def _ortam(self, fihrist):
        metin = _oku("mevzuat_6098_tablo.txt")
        return _Ortam(
            kanunlar=[_kayit(10, 6098, "TÜRK BORÇLAR KANUNU", "2011-02-04T00:00:00", "27836"),
                      _kayit(11, 7589, "BAZI KANUNLARDA DEĞİŞİKLİK YAPILMASINA DAİR KANUN", "2026-07-24T00:00:00",
                             "33320")],
            metinler={"10": metin},
            atif_listesi=[_kayit(11, 7589, "BAZI KANUNLARDA DEĞİŞİKLİK YAPILMASINA DAİR KANUN",
                                 "2026-07-24T00:00:00", "33320"),
                          _kayit(12, 7500, "ESKİ KANUN", "2024-01-01T00:00:00", "32000")],
            aym_sonuclari=[], aym_metinleri={}, fihrist=fihrist,
            kapsam={"rg_date": "2026-12-03", "rg_number": "33449"})

    def test_temiz_tarama_araligi_soyler(self):
        bos = {"items": [], "number": "1", "citation": "RG", "url": "u"}
        o = self._ortam({("2026-12-04", 0): bos, ("2026-12-05", 0): bos, ("2026-12-06", 0): bos})
        r = o.calistir({"number": "6098"})
        self.assertEqual(r["adaylar"], [])
        self.assertIn("bulunmadı", r["sonuc"])
        self.assertIn("2026-12-04 ile 2026-12-06", r["sonuc"])
        self.assertNotIn("uyari", r)
        self.assertEqual(r["last_applied_change"]["degistiren"], "7589")
        self.assertIn("33320", r["taban"])

    def test_okunamayan_gun_degisiklik_yok_demez(self):
        bos = {"items": [], "number": "1", "citation": "RG", "url": "u"}
        hata = {"error": "HTTP 0 from https://www.resmigazete.gov.tr/x: timed out", "url": "u"}
        o = self._ortam({("2026-12-04", 0): bos, ("2026-12-05", 0): hata, ("2026-12-06", 0): hata})
        r = o.calistir({"number": "6098"})
        self.assertEqual(r["adaylar"], [])
        self.assertIn("denemez", r["sonuc"])
        self.assertTrue(r["sonuc"].startswith("Taranan kısımda aday çıkmadı"))
        self.assertEqual(len(r["taranan"]["rg_fihristi"]["okunamayan_gunler"]), 2)
        self.assertIn("durma", r["taranan"]["rg_fihristi"])
        self.assertTrue(r["uyari"].startswith("UYARI: veri çekilemedi, teyidiniz gerekli: https://www.resmigazete"))


class BedestenAdayi(unittest.TestCase):
    def test_degistiren_aday_yalniz_anan_ayri(self):
        degistiren = ("BAZI KANUNLARDA DEĞİŞİKLİK\n\nYayımlandığı Resmî Gazete : Tarih : 30/10/2026 Sayı : 33410\n\n"
                      "MADDE 1 – 22/5/2003 tarihli ve 4857 sayılı İş Kanununun 5 inci maddesinin birinci fıkrası "
                      "aşağıdaki şekilde değiştirilmiştir.\n\nMADDE 2 – (1) Bu Kanun 1/1/2027 tarihinde yürürlüğe "
                      "girer.\n\nMADDE 3 – Yürütme\n")
        anan = ("BAŞKA KANUN\n\nMADDE 1 – Personel 4857 sayılı Kanun hükümlerine tabidir.\n\nMADDE 2 – Bu Kanun "
                "yayımı tarihinde yürürlüğe girer.\n")
        o = _Ortam(
            kanunlar=[_kayit(20, 4857, "İŞ KANUNU", None, "25134"),
                      _kayit(21, 7578, "SOSYAL HİZMETLER KANUNU VE BAZI KANUNLARDA DEĞİŞİKLİK", None, "33240")],
            metinler={"20": _oku("mevzuat_4857_tablo.txt"), "22": degistiren, "23": anan},
            atif_listesi=[_kayit(22, 7600, "BAZI KANUNLARDA DEĞİŞİKLİK YAPILMASINA DAİR KANUN", None, "33410"),
                          _kayit(23, 7599, "BAŞKA KANUN", "2026-10-20T00:00:00", "33400"),
                          _kayit(21, 7578, "SOSYAL HİZMETLER KANUNU", None, "33240")],
            aym_sonuclari=[], aym_metinleri={}, fihrist={},
            kapsam={"rg_date": "2026-12-06", "rg_number": "33452"})
        r = o.calistir({"number": "4857"})
        self.assertEqual([a["numara"] for a in r["adaylar"]], ["7600"])
        a = r["adaylar"][0]
        self.assertEqual(a["rg"], "RG 30.10.2026, S. 33410")                 # tarih metindeki künyeden
        self.assertTrue(a["degistirme_ifadesi"])
        self.assertIn("yayımlandı, yürürlük tarihi 01.01.2027; bugün yürürlükte değil", a["yururluk"]["durum"])
        self.assertEqual([x["numara"] for x in r["taranan"]["bedesten"]["yalniz_anan"]], ["7599"])
        self.assertNotIn("7578", [x.get("numara") for x in r["adaylar"]])  # tabloda: uygulanmış


class Parcalar(unittest.TestCase):
    def test_hukum_karsioy_sayilmaz(self):
        t = _oku("aym_2025_149_ret.txt")
        self.assertEqual(g.aym_hukmu(t)["sonuc"], "ret")
        self.assertEqual(g.aym_hukmu("gerekçe metni, hüküm başlığı yok, İPTALİNE")["sonuc"], "okunamadı")

    def test_hukum_cogul_iptal(self):
        # Birden çok hüküm iptal edilince fıkra "İPTALLERİNE" der; metinler kurmaca, biçim AYM hüküm fıkrası.
        def h(fikra):
            return g.aym_hukmu("gerekçe\n\nIV. HÜKÜM\n\n" + fikra)["sonuc"]
        self.assertEqual(h("A. 5. maddesinin (1) ve (2) numaralı fıkralarının Anayasa'ya aykırı olduklarına ve "
                           "İPTALLERİNE,"), "iptal")
        self.assertEqual(h("A. 5. ve 6. maddelerinin İPTALLERİNE,\nB. 7. maddesinin Anayasa'ya aykırı olmadığına ve "
                           "iptal talebinin REDDİNE,"), "kısmen iptal")
        # Reddedilen talep iptal sayılmaz.
        for ret in ("iptal talebinin REDDİNE,", "iptallerine ilişkin taleplerin REDDİNE,",
                    "İPTAL TALEBİNİN REDDİNE,", "İPTAL TALEPLERİNİN REDDİNE,", "İPTALLERİ TALEBİNİN REDDİNE,"):
            self.assertEqual(h("A. 5. ve 6. maddelerinin " + ret), "ret", ret)

    def test_iptal_ertelemesi(self):
        h = g.aym_hukmu(_oku("aym_2025_164_iptal.txt"))
        self.assertEqual(h["sonuc"], "iptal")
        y = g.iptal_yururlugu(h["erteleme"], date(2026, 12, 2), BUGUN)
        self.assertEqual(y["iptal_yururluk_tarihi"], "2027-09-02")
        y2 = g.iptal_yururlugu("bir süre sonra", date(2026, 12, 2), BUGUN)
        self.assertFalse(y2["okundu"])

    def test_yururluk_maddesi(self):
        self.assertIn("yayımı tarihinde yürürlüğe girdi (RG 02.12.2026)",
                      g.yururluk_oku("MADDE 9 – (1) Bu Kanun yayımı tarihinde yürürlüğe girer.",
                                     date(2026, 12, 2), BUGUN)["durum"])
        self.assertIn("süreli yürürlük", g.yururluk_oku(
            "MADDE 9 – Bu Kanun yayımını izleyen altıncı ayın sonunda yürürlüğe girer.", date(2026, 12, 2),
            BUGUN)["durum"])
        self.assertFalse(g.yururluk_oku("yürürlük maddesi yok", None, BUGUN)["okundu"])

    def test_degistirir_mi(self):
        self.assertTrue(g.degistirir_mi("4857 sayılı İş Kanununun 5 inci maddesi yürürlükten kaldırılmıştır.", "4857"))
        self.assertFalse(g.degistirir_mi("Personel 4857 sayılı Kanuna tabidir. Bu madde değiştirilmiştir.", "4857"))
        self.assertFalse(g.degistirir_mi("14857 sayılı Kanunun 2 nci maddesi değiştirilmiştir.", "4857"))

    def test_rg_kunyesi_mukerrer(self):
        self.assertEqual(g._rg_kunye("2018-07-07", "30471 (Mükerrer)"), "RG 07.07.2018, S. 30471 (Mükerrer)")
        self.assertEqual(g._rg_kunye("", "33240", "HAYIR"), "RG S. 33240 (tarih kayıtta yok)")

    def test_gecersiz_arguman(self):
        self.assertEqual(g.guncellik({"number": "abc"})["error_code"], "INVALID_ARGUMENT")
        self.assertEqual(g.guncellik({"number": "4857", "rg_date_from": "06.12.2026"})["error_code"],
                         "INVALID_ARGUMENT")


if __name__ == "__main__":
    unittest.main()
