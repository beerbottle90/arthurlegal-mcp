"""Normlar hiyerarşisi: mevzuat kaydında kademe ve dayanak (T064). Ağsız.

    python -m unittest discover -s tests -p test_normlar_kademe.py -v      # arthur-tr-hukuk-mcp'den

Kayıtlı örnekler: tests/fixtures/normlar/bedesten_kayitlari.json, 28.12.2026'da Bedesten'den yakalandı (arama
kaydı ve alt kademedeki kayıtların metninin ilk 6000 karakteri); andlaşma örneği tests/fixtures/rg_20250724.htm
(Resmî Gazete 24.07.2025 fihristi).
"""

from __future__ import annotations

import base64
import json
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from sources import bedesten_mevzuat as mv, normlar, resmi_gazete as rg  # noqa: E402

FX = json.load(open(os.path.join(HERE, "fixtures", "normlar", "bedesten_kayitlari.json"), encoding="utf-8"))
RG_GUN = open(os.path.join(HERE, "fixtures", "rg_20250724.htm"), encoding="cp1254", errors="replace").read()
RG_URL = "https://www.resmigazete.gov.tr/eskiler/2025/07/20250724.htm"
TIRELER = ("-", "\u2013", "\u2014")


def _kayit(ad):
    return FX[ad]["kayit"]


class BedestenKademesi(unittest.TestCase):
    """Her kademe, Bedesten'in tür alanından ya da resmî addan (kayıtlı örnekle)."""

    def _satir(self, ad):
        return mv._satir(_kayit(ad))

    def test_anayasa_resmi_addan(self):
        r = self._satir("anayasa")
        self.assertEqual((r["type"], r["kademe"], r["kademe_sira"]), ("KANUN", "Anayasa", 1))
        self.assertIn("resmî ad", r["kademe_kaynagi"])
        self.assertEqual(r["kademe_atfi"], "Anayasa m. 11")

    def test_kanun_ve_khk(self):
        for ad in ("kanun", "khk"):
            r = self._satir(ad)
            self.assertEqual((r["kademe"], r["kademe_sira"]), ("kanun", 3), ad)
            self.assertIn("kanun hükmündeki normlar", r["kademe_aciklamasi"]["tr"])

    def test_olagan_cbk_104_17_iki_kural(self):
        r = self._satir("olagan_cbk")
        self.assertEqual((r["kademe"], r["kademe_sira"], r["kademe_atfi"]), ("olağan CBK", 4, "Anayasa m. 104/17"))
        notu = r["kademe_notu"]["tr"]
        self.assertIn("farklı hükümler bulunması halinde, kanun hükümleri uygulanır", notu)
        self.assertIn("aynı konuda kanun çıkarması durumunda, Cumhurbaşkanlığı kararnamesi hükümsüz hale gelir", notu)
        for d in normlar.DILLER:
            self.assertTrue(r["kademe_notu"][d])

    def test_tuzuk_kendi_kademesinde_m115_notuyla(self):
        r = self._satir("tuzuk")
        self.assertEqual((r["kademe"], r["kademe_sira"]), ("tüzük", 5))
        self.assertLess(normlar.SIRA["olağan CBK"], r["kademe_sira"])
        self.assertLess(r["kademe_sira"], normlar.SIRA["yönetmelik"])
        self.assertIn("m. 115", r["kademe_notu"]["tr"])
        self.assertIn("mülga", r["kademe_notu"]["tr"])

    def test_yonetmelik_teblig_cb_karari(self):
        self.assertEqual(self._satir("yonetmelik")["kademe"], "yönetmelik")
        self.assertEqual(self._satir("teblig")["kademe"], "adsız düzenleyici işlem")
        cb = self._satir("cb_karar")
        self.assertEqual((cb["type"], cb["kademe"], cb["kademe_sira"]), ("CB_KARAR", "adsız düzenleyici işlem", 7))

    def test_mulga_resmi_addan_ve_yururlukte_degil(self):
        k = normlar.kademe_bedesten("MULGA", "Bankaların Kredi İşlemlerine İlişkin Yönetmelik")
        self.assertEqual((k["kademe"], k["uyari_kodlari"]), ("yönetmelik", ["YD"]))
        k = normlar.kademe_bedesten("MULGA", "Ad türü söylemiyor")
        self.assertEqual((k["kademe"], k["uyari_kodlari"]), ("belirsiz", ["KB", "YD"]))

    def test_ad_turu_sonda(self):
        self.assertEqual(normlar.kademe_bedesten("", "Katma Değer Vergisi Genel Uygulama Tebliği (Seri No: 1)")
                         ["kademe"], "adsız düzenleyici işlem")
        self.assertEqual(normlar.kademe_bedesten("", "Gelir Vergisi Kanununun Uygulanmasına İlişkin Yönetmelik")
                         ["kademe"], "yönetmelik")
        self.assertEqual(normlar.kademe_bedesten("", "Bazı Kanunlarda Değişiklik Yapılmasına Dair Kanun")["kademe"],
                         "kanun")

    def test_belirsiz_ve_uyari(self):
        k = normlar.kademe_bedesten("", "Kurul Kararı")
        self.assertEqual((k["kademe"], k["kademe_sira"], k["uyari_kodlari"]), ("belirsiz", None, ["KB"]))

    def test_olaganustu_hal_kararnamesi_tahmin_edilmez(self):
        k = normlar.kademe_bedesten("CB_KARARNAME", "Olağanüstü Hal Kapsamında Alınan Tedbirlere İlişkin "
                                                    "Cumhurbaşkanlığı Kararnamesi")
        self.assertEqual(k["kademe"], "belirsiz")
        self.assertIn("m. 119", k["kademe_notu"]["tr"])

    def test_anayasa_degisikligi_kanunu(self):
        k = normlar.kademe_bedesten("KANUN", "Türkiye Cumhuriyeti Anayasasında Değişiklik Yapılmasına Dair Kanun")
        self.assertEqual(k["kademe"], "Anayasa")

    def test_andlasma_onay_kanunu(self):
        rec = dict(_kayit("kanun"), mevzuatAdi="Medeni ve Siyasi Haklara İlişkin Uluslararası Sözleşmenin "
                                                 "Onaylanmasının Uygun Bulunduğuna Dair Kanun")
        r = mv._satir(rec)
        self.assertEqual(r["kademe"], "kanun")
        self.assertEqual(r["onaylanan_andlasma"]["kademe"], "milletlerarası andlaşma")
        self.assertEqual(r["onaylanan_andlasma"]["temel_hak_niteligi"], "temel hak ve özgürlüklere ilişkin")
        self.assertNotIn("TH", r.get("uyari_kodlari") or [])
        listede_yok = dict(_kayit("kanun"), mevzuatAdi="Türkiye ile Gürcistan Arasında Hava Ulaştırma Anlaşmasının "
                                                       "Onaylanmasının Uygun Bulunduğuna Dair Kanun")
        r = mv._satir(listede_yok)
        self.assertEqual(r["onaylanan_andlasma"]["temel_hak_niteligi"], "belirsiz")
        self.assertIn("TH", r["uyari_kodlari"])


class RgKademesi(unittest.TestCase):
    def setUp(self):
        self._p = mock.patch.object(rg, "gun_sayfasi", lambda d, u, f: (RG_GUN, ""))
        self._p.start()

    def tearDown(self):
        self._p.stop()

    def test_fihrist_bolum_basligindan(self):
        out = rg.fihrist({"date": "2025-07-24"})
        bolum = {i["section"]: i.get("kademe") for i in out["items"]}
        self.assertEqual(bolum["KANUNLAR"], "kanun")
        self.assertEqual(bolum["MİLLETLERARASI ANDLAŞMA"], "milletlerarası andlaşma")
        self.assertEqual(bolum["CUMHURBAŞKANI KARARLARI"], "adsız düzenleyici işlem")
        self.assertEqual(bolum["ATAMA KARARLARI"], "birel işlem")
        self.assertEqual(bolum["YÖNETMELİKLER"], "yönetmelik")
        self.assertEqual(bolum["GENELGE"], "adsız düzenleyici işlem")
        self.assertEqual(bolum["TEBLİĞ"], "adsız düzenleyici işlem")
        self.assertIsNone(bolum["İLÂN BÖLÜMÜ"])          # ilan mevzuat kaydı değildir
        self.assertIn("RG bölüm başlığı", out["items"][0]["kademe_kaynagi"])

    def test_andlasma_rg_ornegi_temel_hak_belirsiz(self):
        out = rg.fihrist({"date": "2025-07-24"})
        a = next(i for i in out["items"] if i["section"] == "MİLLETLERARASI ANDLAŞMA")
        self.assertEqual((a["kademe"], a["kademe_sira"], a["temel_hak_niteligi"]),
                         ("milletlerarası andlaşma", 2, "belirsiz"))
        self.assertIn("kanun hükmündedir", out["kademe_notlari"][a["kademe_not"] - 1]["tr"])
        th = [u for u in out["uyarilar"] if u["kod"] == "TH"][0]
        self.assertTrue(th["tr"].startswith("UYARI: temel hak niteliği: belirsiz."))
        self.assertTrue(th["az"].startswith("XƏBƏRDARLIQ"))
        self.assertTrue(th["en"].startswith("WARNING"))

    def test_liste_satirlari_hafif(self):
        out = rg.fihrist({"date": "2025-07-24"})
        for i in out["items"]:
            self.assertNotIn("kademe_diller", i)
            self.assertNotIn("kademe_notu", i)
        self.assertEqual(out["kademe_sozlugu"]["birel işlem"]["diller"]["en"], "individual act")

    def test_yargi_bolumu_kademe_almaz(self):
        self.assertIsNone(normlar.kademe_rg("YARGI BÖLÜMÜ"))
        self.assertIsNone(normlar.kademe_rg("ANAYASA MAHKEMESİ KARARI"))
        self.assertIsNone(normlar.kademe_rg("YARGITAY KARARLARI"))

    def test_bilinmeyen_bolum_belirsiz(self):
        k = normlar.kademe_rg("KURUL KARARI", "Enerji Piyasası Düzenleme Kurulunun 12/06/2025 Tarihli Kararı")
        self.assertEqual((k["kademe"], k["uyari_kodlari"]), ("belirsiz", ["KB"]))


class RgBelgesi(unittest.TestCase):
    def _getir(self, html):
        sahte = mock.Mock(return_value=(html.encode("windows-1254"), {"Content-Type": "text/html; charset=windows-1254"},
                                        None))
        with mock.patch.object(rg._http, "get", sahte):
            return rg.get({"url": "https://www.resmigazete.gov.tr/eskiler/2025/07/20250724-13.htm"})

    def test_yonetmelik_tur_basligi_ve_dayanak(self):
        html = ("<html><body><p>24 Temmuz 2025 PERŞEMBE</p><p>Resmî Gazete</p><p>Sayı : 32965</p>"
                "<p>YÖNETMELİK</p><p>Örnek Bakanlığından:</p><p>ÖRNEK YÖNETMELİK</p><p>Dayanak</p>"
                "<p>MADDE 2 – (1) Bu Yönetmelik, 6698 sayılı Kanunun 22 nci maddesine dayanılarak "
                "hazırlanmıştır.</p><p>Tanımlar</p><p>MADDE 3 – (1) Bu Yönetmelikte geçen;</p></body></html>")
        out = self._getir(html)
        self.assertEqual(out["kademe"], "yönetmelik")
        self.assertIn("RG belgesinin tür başlığı: YÖNETMELİK", out["kademe_kaynagi"])
        self.assertIn("6698 sayılı Kanunun 22 nci maddesine dayanılarak", out["dayanak"])
        self.assertEqual(out["dayanak_normlar"][0]["numara"], "6698")

    def test_yargi_belgesi_kademe_almaz(self):
        html = ("<html><body><p>Resmî Gazete</p><p>Sayı : 32965</p><p>ANAYASA MAHKEMESİ KARARI</p>"
                "<p>Esas Sayısı: 2024/1</p></body></html>")
        self.assertNotIn("kademe", self._getir(html))


class Dayanak(unittest.TestCase):
    def test_dayanak_maddesinden(self):
        d = normlar.dayanak_oku(FX["yonetmelik"]["metin"])
        self.assertEqual(d["dayanak_kaynagi"], "Dayanak maddesi (m. 3)")
        self.assertIn("6698 sayılı Kanunun 7 nci maddesinin üçüncü fıkrası", d["dayanak"])
        d = normlar.dayanak_oku(FX["teblig"]["metin"])
        self.assertEqual(d["dayanak_kaynagi"], "Dayanak maddesi (m. 2)")
        self.assertEqual(d["dayanak_normlar"][0]["ifade"], "6698 sayılı Kişisel Verilerin Korunması Kanununun")

    def test_tuzuk_kunyesinden(self):
        d = normlar.dayanak_oku(FX["tuzuk"]["metin"])
        self.assertEqual(d["dayanak"], "22/9/1983 tarihli ve 2893 sayılı Kanun")

    def test_cb_karari_dayanak_cumlesi(self):
        d = normlar.dayanak_oku("Ekli Kararın yürürlüğe konulmasına, 4760 sayılı Özel Tüketim Vergisi Kanununun 12 "
                                "nci maddesi gereğince karar verilmiştir.")
        self.assertEqual(d["dayanak_normlar"], [{"tur": "Kanun", "numara": "4760",
                                                 "ifade": "4760 sayılı Özel Tüketim Vergisi Kanununun"}])

    def test_alt_normu_anlatan_cumle_dayanak_degil(self):
        # İthalat Rejimi Kararı m. 4: "bu Karara dayanılarak çıkarılacak tebliğler" dayanak değildir.
        d = normlar.dayanak_oku(FX["cb_karar"]["metin"])
        self.assertEqual((d["dayanak"], d["dayanak_notu"], d["uyari_kodlari"]), ("", "dayanak okunamadı", ["DO"]))

    def test_cbk_anayasa_dayanagi(self):
        d = normlar.dayanak_oku("MADDE 2- (1) Bu Cumhurbaşkanlığı Kararnamesi, Anayasanın 104 üncü ve 106 ncı "
                                "maddelerine dayanılarak hazırlanmıştır.")
        self.assertEqual(d["dayanak_normlar"][0]["tur"], "Anayasa")


def _icerik(metin):
    return {"content": base64.b64encode(("<p>" + metin.replace("\n\n", "</p><p>") + "</p>").encode("utf-8"))
            .decode(), "mimeType": "text/html"}


class MevzuatAraclari(unittest.TestCase):
    def setUp(self):
        self._eski = mv._call
        mv._CACHE.clear()

    def tearDown(self):
        mv._call = self._eski
        mv._CACHE.clear()

    def _sahte(self, kayitlar, icerikler=None):
        icerikler = icerikler or {}

        def call(path, data, paging=False):
            if path == "/searchDocuments":
                return {"mevzuatList": kayitlar, "total": len(kayitlar)}
            if path == "/getDocumentContent" and str(data.get("id")) in icerikler:
                return icerikler[str(data["id"])]
            raise mv.HttpError(404, "sahte" + path, b"Record not found")
        mv._call = call

    def test_ara_satirlari_ve_ozet(self):
        self._sahte([_kayit("anayasa"), _kayit("teblig"), _kayit("yonetmelik")])
        out = mv.search({"query": "örnek"})
        kd = {r["mevzuat_id"]: (r["kademe"], r["kademe_sira"]) for r in out["results"]}
        self.assertEqual(kd["103165"], ("Anayasa", 1))
        self.assertEqual(kd["108729"], ("adsız düzenleyici işlem", 7))
        self.assertIn("üst kademeden", out["kademe_rehberi"])
        self.assertIn("Anayasa", out["kademe_sozlugu"])

    def test_ayni_kademede_sonraki_hukum_rg_tarihinden(self):
        eski = dict(_kayit("teblig"), mevzuatId="1", resmiGazeteTarihi="2010-01-05T00:00:00")
        yeni = dict(_kayit("teblig"), mevzuatId="2", resmiGazeteTarihi="2018-03-10T00:00:00")
        self._sahte([eski, yeni])
        out = mv.search({"query": "örnek"})
        isaret = {r["mevzuat_id"]: r.get("sonraki_hukum") for r in out["results"]}
        self.assertEqual(isaret, {"1": None, "2": True})

    def test_sonraki_hukum_esit_ya_da_tarihsiz_konmaz(self):
        a = {"kademe": "kanun", "rg_date": "2020-01-01"}
        b = {"kademe": "kanun", "rg_date": "2020-01-01"}
        c = {"kademe": "kanun", "rg_date": ""}
        self.assertFalse(normlar.sonraki_hukum_isaretle([a, b, c]))
        self.assertNotIn("sonraki_hukum", c)

    def test_getir_yonetmelik_dayanakli(self):
        rec = _kayit("yonetmelik")
        self._sahte([rec], {"106248": _icerik(FX["yonetmelik"]["metin"])})
        mv._kayit_hatirla(rec)
        out = mv.get({"mevzuat_id": "106248", "page_chars": 1000})
        self.assertEqual((out["kademe"], out["kademe_kaynagi"]), ("yönetmelik", "Bedesten tür alanı: KKY"))
        self.assertIn("6698 sayılı Kanunun 7 nci maddesinin", out["dayanak"])
        self.assertEqual(out["dayanak_kaynagi"], "Dayanak maddesi (m. 3)")

    def test_getir_dayanak_okunamadi_uc_dilde(self):
        rec = _kayit("cb_karar")
        self._sahte([rec], {"117306": _icerik(FX["cb_karar"]["metin"])})
        mv._kayit_hatirla(rec)
        out = mv.get({"mevzuat_id": "117306"})
        self.assertEqual((out["dayanak"], out["dayanak_notu"]), ("", "dayanak okunamadı"))
        do = [u for u in out["uyarilar"] if u["kod"] == "DO"][0]
        self.assertTrue(do["tr"].startswith("UYARI: dayanak okunamadı."))
        self.assertEqual(set(out["uyari_diller"]), set(normlar.DILLER))

    def test_getir_kunyesiz_kayit_resmi_addan(self):
        self._sahte([], {"103165": _icerik("TÜRKİYE CUMHURİYETİ ANAYASASI\n\nMadde 1 – Türkiye Devleti bir "
                                           "Cumhuriyettir.")})
        out = mv.get({"mevzuat_id": "103165"})
        self.assertEqual(out["kademe"], "Anayasa")
        self.assertNotIn("dayanak", out)

    def test_getir_iki_satirli_baslik(self):
        # Bedesten başlığı iki satıra böler; künye kaydı önbellekte yoksa kademe bu addan okunur.
        self._sahte([], {"106248": _icerik(FX["yonetmelik"]["metin"])})
        out = mv.get({"mevzuat_id": "106248"})
        self.assertEqual((out["kademe"], out["kademe_kaynagi"]), ("yönetmelik", "resmî ad (Bedesten tür alanı boş)"))
        self.assertIn("6698 sayılı Kanunun", out["dayanak"])

    def test_madde_getir_dayanak_istenen_maddeden(self):
        out = {"law": mv._kanun_blogu(_kayit("teblig"))}
        agac = {"idx": {"ana": [{"no": 2, "heading": "Dayanak", "madde_id": "9"}]}}
        items = [{"ok": True, "heading": "Dayanak", "text": "MADDE 2 – (1) Bu Tebliğ, 6698 sayılı Kişisel Verilerin "
                  "Korunması Kanununun 22 nci maddesine dayanılarak hazırlanmıştır."}]
        mv._madde_dayanagi(out, _kayit("teblig"), agac, items, None)
        self.assertIn("6698 sayılı", out["law"]["dayanak"])
        self.assertNotIn("uyarilar", out)

    def test_madde_getir_dayanak_ek_istek_acmaz(self):
        out = {"law": mv._kanun_blogu(_kayit("teblig"))}
        agac = {"idx": {"ana": [{"no": 2, "heading": "Dayanak", "madde_id": "9"}]}}
        mv._call = mock.Mock(side_effect=AssertionError("ek istek açılmamalı"))
        mv._madde_dayanagi(out, _kayit("teblig"), agac, [{"ok": True, "heading": "Amaç", "text": "x"}], None)
        self.assertEqual(out["law"]["dayanak"], "")
        self.assertIn("m. 2", out["law"]["dayanak_notu"])
        self.assertIn("dayanak okunamadı", out["law"]["dayanak_notu"])
        self.assertEqual([u["kod"] for u in out["uyarilar"]], ["DO"])

    def test_madde_getir_kanunda_dayanak_yok(self):
        out = {"law": mv._kanun_blogu(_kayit("kanun"))}
        mv._madde_dayanagi(out, _kayit("kanun"), {"idx": {"ana": []}}, [], None)
        self.assertNotIn("dayanak", out["law"])
        self.assertEqual(out["law"]["kademe"], "kanun")


class KaynakOnceligi(unittest.TestCase):
    def test_rg_bedestenden_once(self):
        rg_k = normlar.kademe_rg("YÖNETMELİKLER")
        be_k = normlar.kademe_bedesten("TEBLIGLER", "x")
        k = normlar.birlestir(rg_k, be_k)
        self.assertEqual(k["kademe"], "yönetmelik")
        self.assertEqual(k["kademe_celiskisi"], {"rg": "yönetmelik", "bedesten": "adsız düzenleyici işlem",
                                                 "uygulanan": "RG (kaynak önceliği: RG, Bedesten, KAYSİS)"})

    def test_belirsiz_rg_bedesteni_ezmez(self):
        k = normlar.birlestir(normlar.kademe_rg("KURUL KARARI"), normlar.kademe_bedesten("KKY", "x"))
        self.assertEqual(k["kademe"], "yönetmelik")


class UcDil(unittest.TestCase):
    def test_her_uyari_uc_dilde_ve_tiresiz(self):
        for kod in ("KB", "YD", "TH", "DO", "AS", "LG", "AK"):
            u = normlar.UYARILAR[kod]
            self.assertEqual(set(u), set(normlar.DILLER), kod)
            for d in normlar.DILLER:
                metin = u[d].format("https://www.mevzuat.gov.tr/")
                self.assertTrue(metin.startswith((normlar.UYARI[d], normlar.NOT[d])), (kod, d))
                govde = metin.replace("https://www.mevzuat.gov.tr/", "")
                self.assertFalse(any(t in govde for t in TIRELER), (kod, d, govde))

    def test_kademe_adlari_ve_notlari_tiresiz(self):
        for k in normlar.KADEMELER:
            for d in normlar.DILLER:
                self.assertFalse(any(t in k[d] + k["aciklama"][d] for t in TIRELER), (k["kod"], d))
        for kod, n in normlar.KADEME_NOTU.items():
            for d in normlar.DILLER:
                self.assertFalse(any(t in n[d] for t in TIRELER), (kod, d))

    def test_temel_hak_listesi_kapatilirsa_isaretlemez(self):
        # Liste 28.12.2026'da açıldı (Ertuğ'un kararı); kapatılırsa hiçbir andlaşma işaretlenmez.
        ad = "İnsan Haklarını ve Ana Hürriyetleri Korumaya Dair Sözleşme"
        self.assertTrue(normlar.TEMEL_HAK_LISTESI_ONAYLI)
        self.assertEqual(normlar.temel_hak_niteligi(ad)["temel_hak_niteligi"], "temel hak ve özgürlüklere ilişkin")
        with mock.patch.object(normlar, "TEMEL_HAK_LISTESI_ONAYLI", False):
            self.assertEqual(normlar.temel_hak_niteligi(ad)["temel_hak_niteligi"], "belirsiz")

    def test_temel_hak_listesi_isaretler(self):
        t = normlar.temel_hak_niteligi("Çocuk Haklarına Dair Sözleşmenin Onaylanmasının Uygun Bulunduğuna Dair Kanun")
        self.assertEqual(t["temel_hak_niteligi"], "temel hak ve özgürlüklere ilişkin")
        self.assertEqual(t["temel_hak_andlasmasi"]["kunye"], "4058 sayılı onay kanunu, RG 11.12.1994, sayı 22138")
        self.assertIn("esas alınır", t["temel_hak_notu"]["tr"])
        self.assertNotIn("uyari_kodlari", t)


if __name__ == "__main__":
    unittest.main()
