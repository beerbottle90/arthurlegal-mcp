"""T064 ikinci yarı: içtihadın bağlayıcılığı ve AYM iptali (ağsız).

Bağlayıcılık kaynağın kendi alanından okunur: Bedesten mahkeme ve daire alanı, karar metninin ilk satırı, Resmî
Gazete bölüm ve fihrist başlığı, AYM ve Uyuşmazlık kaynağı. Bağlayıcı karar kısaltılmış, eşikle süzülmüş ya da
anlamca daraltılmış listeden düşmez. AYM iptali madde dipnotundan okunur; ertelenmiş iptal "iptal edildi,
yürürlükten kalkacağı tarih X" der. Dipnot ve madde metinleri 28.12.2026'da Bedesten'den canlı alındı.

Çalıştırma: python -m unittest tests.test_baglayicilik
"""
from __future__ import annotations

import json
import os
import sys
import unittest
from datetime import date
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import server  # noqa: E402
from sources import anayasa, bedesten_ictihat as bic, bedesten_mevzuat as mv, mevzuat_guncellik as mg  # noqa: E402
from sources import normlar, resmi_gazete as rg, uyusmazlik  # noqa: E402

FX = json.load(open(os.path.join(HERE, "fixtures", "normlar", "iptal_iik_287.json"), encoding="utf-8"))
BUGUN = date(2026, 12, 28)

# Canlı dipnotlar (Bedesten, 28.12.2026).
D_4857_42 = ("Anayasa Mahkemesinin 8/11/2023 tarihli ve E.: 2020/75; K.: 2023/188 sayılı Kararı ile bu fıkranın "
             "birinci cümlesinde yer alan “…13/5/2014 tarihinde meydana gelen maden ocağı kazası sonrasında…” "
             "ibaresi iptal edilmiştir.")
D_2004_88 = ("Anayasa Mahkemesinin 25/6/2026 tarihli ve E.: 2026/48, K.: 2026/149 sayılı Kararı ile bu fıkrada yer "
             "alan “tedbirlere” ve “ve” ibareleri iptal edilmiştir. Bu Kararın Resmî Gazete’de yayımlanmasından "
             "başlayarak dokuz ay sonra (30/8/2027) yürürlüğe gireceği hüküm altına alınmıştır.")
D_6100_1 = ("Anayasa Mahkemesi’nin 10/2/2016 tarihli ve E:2015/96, K:2016/9 sayılı Kararı ile, bu maddenin birinci "
            "fıkrasının birinci cümlesinde yer alan “…bu karar verildiği anda kesin ise bu tarihten…” ibaresi iptal "
            "edilmiş olup, kararın Resmi Gazete’de yayımlandığı 23/2/2016 tarihinden başlayarak dokuz ay sonra "
            "yürürlüğe girmesi hüküm altına alınmıştır.")


def _satir(n, ad, chamber, court="Yargıtay Kararı", tur="YARGITAYKARARI"):
    return {"document_id": str(n), "court_type": tur, "court": court, "chamber": chamber,
            "citation": "%s %s, E. 2020/%d" % (ad, chamber, n)}


class IctihatBaglayiciligi(unittest.TestCase):
    def test_yargitay_ibk_baglayici_atfi_ve_metni(self):
        a = normlar.baglayicilik_ictihat("YARGITAYKARARI", "Yargıtay Kararı",
                                         "Yargıtay İçtihadı Birleştirme Büyük Genel Kurulu")
        self.assertEqual(a["baglayicilik"], "bağlayıcı")
        self.assertEqual(a["baglayicilik_atfi"], "2797 sayılı Yargıtay Kanunu m. 45/5")
        self.assertIn("Yargıtay Genel Kurullarını, dairelerini ve adliye mahkemelerini bağlar",
                      a["baglayicilik_dayanagi"])
        self.assertEqual(a["baglayicilik_diller"], {"tr": "bağlayıcı", "az": "məcburi", "en": "binding"})

    def test_danistay_ibk_baglayici(self):
        a = normlar.baglayicilik_ictihat("DANISTAYKARAR", "Danıştay Kararı", "İçtihatları Birleştirme Kurulu")
        self.assertEqual((a["baglayicilik"], a["baglayicilik_atfi"]),
                         ("bağlayıcı", "2575 sayılı Danıştay Kanunu m. 40/4"))
        self.assertIn("idari mahkemeler ve idare uymak zorundadır", a["baglayicilik_dayanagi"])

    def test_daire_karari_yol_gosterici(self):
        a = normlar.baglayicilik_ictihat("YARGITAYKARARI", "Yargıtay Kararı", "22. Hukuk Dairesi")
        self.assertEqual(a["baglayicilik"], "yol gösterici")
        self.assertNotIn("uyari_kodlari", a)
        self.assertEqual(a["baglayicilik_notu"]["en"].split(":")[0], "Persuasive")

    def test_buyuk_genel_kurul_belirsiz_notlu(self):
        a = normlar.baglayicilik_ictihat("YARGITAYKARARI", "Yargıtay Kararı", "Büyük Genel Kurulu")
        self.assertEqual((a["baglayicilik"], a["uyari_kodlari"]), ("belirsiz", ["BB"]))
        self.assertIn("metninden teyit", a["baglayicilik_notu"]["tr"])

    def test_mahkeme_alani_yoksa_belirsiz(self):
        self.assertEqual(normlar.baglayicilik_ictihat()["baglayicilik"], "belirsiz")

    def test_arama_yaniti_sozluk_dayanak_ve_belirsiz_uyarisi(self):
        cevap = {"results": [_satir(1, "Yargıtay", "Yargıtay İçtihadı Birleştirme Büyük Genel Kurulu"),
                             _satir(2, "Yargıtay", "9. Hukuk Dairesi"),
                             {"document_id": "3", "court_type": "", "court": "", "chamber": ""}]}
        with mock.patch.object(bic, "_search_onbellekli", lambda a: cevap):
            out = bic.search({"query": "x"})
        deger = {r["document_id"]: r["baglayicilik"] for r in out["results"]}
        self.assertEqual(deger, {"1": "bağlayıcı", "2": "yol gösterici", "3": "belirsiz"})
        self.assertIn("2797 sayılı Yargıtay Kanunu m. 45/5", out["baglayicilik_dayanaklari"])
        self.assertEqual(set(out["baglayicilik_sozlugu"]), {"bağlayıcı", "yol gösterici", "belirsiz"})
        self.assertNotIn("baglayicilik_diller", out["results"][0])        # üç dilli metin yanıtın başında
        self.assertEqual([u["kod"] for u in out["uyarilar"]], ["BB"])
        self.assertTrue(out["uyari_diller"]["az"].startswith("XƏBƏRDARLIQ: məcburilik"))

    def test_getir_metnin_ilk_satirindan(self):
        bgk = 'Büyük Genel Kurulu 2017/1 E. , 2017/9 K.\n\n"İçtihat Metni"\nMAHKEMESİ : Yargıtay Hukuk Genel Kurulu'
        daire = '22. Hukuk Dairesi 2013/2801 E. , 2013/3617 K.\n\n"İçtihat Metni"\n\nY A R G I T A Y K A R A R I'
        ibk = "İçtihatları Birleştirme Kurulu 2019/1 E. , 2020/2 K.\n\nT.C. DANIŞTAY"
        self.assertEqual(normlar.baglayicilik_metin(bgk)["baglayicilik"], "belirsiz")
        self.assertEqual(normlar.baglayicilik_metin(daire)["baglayicilik"], "yol gösterici")
        self.assertEqual(normlar.baglayicilik_metin(ibk)["baglayicilik_atfi"], "2575 sayılı Danıştay Kanunu m. 40/4")
        govdede = "22. Hukuk Dairesi 2013/1 E. , 2013/2 K.\n\nYargıtay İçtihadı Birleştirme Kurulu kararına göre..."
        self.assertEqual(normlar.baglayicilik_metin(govdede)["baglayicilik"], "yol gösterici")   # atıf sayılmaz
        self.assertIsNone(normlar.baglayicilik_metin("serbest metin"))

    def test_getir_kunyeden_ve_okunamazsa_uyari(self):
        out = bic.karar_baglayiciligi({}, "metin", {"court": "Yargıtay Kararı", "court_type": "YARGITAYKARARI",
                                                    "chamber": "Yargıtay İçtihadı Birleştirme Büyük Genel Kurulu"})
        self.assertEqual(out["baglayicilik"], "bağlayıcı")
        self.assertIn("baglayicilik_dayanagi", out)
        bos = bic.karar_baglayiciligi({"source_url": "https://mevzuat.adalet.gov.tr/ictihat/9"}, "biçimsiz metin")
        self.assertEqual((bos["baglayicilik"], bos["baglayicilik_kaynagi"]), ("belirsiz", "okunamadı"))
        self.assertEqual(bos["uyarilar"][0]["kod"], "BB")


class AymVeUyusmazlik(unittest.TestCase):
    def test_aym_arama_ve_getir_baglayici_153_6(self):
        satir = {"id": "u1", "kararNo": "2023/188", "esasNo": "2020/75", "kararTarihi": "2023-11-08",
                 "resmiGazeteTarihi": "2024-01-10", "resmiGazeteSayisi": "32425", "kararKonusu": "4857 sayılı"}
        with mock.patch.object(anayasa._http, "post_json", lambda url, body: {"data": [satir], "total": 1}):
            ara = anayasa.search({"query": "4857"})
            getir = anayasa.get({"id": "u1"})
        self.assertEqual(ara["results"][0]["baglayicilik"], "bağlayıcı")
        self.assertEqual(ara["results"][0]["baglayicilik_atfi"], "Anayasa m. 153/6")
        self.assertIn("Anayasa m. 153/6", ara["baglayicilik_dayanaklari"])
        self.assertNotIn("uyarilar", ara)
        self.assertIn("yasama, yürütme ve yargı organlarını", getir["baglayicilik_dayanagi"])

    def test_uyusmazlik_baglayici(self):
        # Ertuğ'un kararı (28.12.2026): verildiği uyuşmazlıkta bağlayıcı, başka işlerde yol gösterici notu.
        with mock.patch.object(uyusmazlik._http, "get", lambda url, **k: (b"<p>Karar</p>", {}, None)):
            out = uyusmazlik.get({"document_url": uyusmazlik.BASE + "/x"})
        self.assertEqual(out["baglayicilik"], "bağlayıcı")
        self.assertEqual(out["baglayicilik_atfi"], "2247 sayılı Kanun m. 28/2 ve m. 29; Anayasa m. 158/1")
        self.assertNotIn("uyarilar", out)


class ResmiGazeteYargiKalemleri(unittest.TestCase):
    KALEMLER = [
        {"section": "YARGITAY KARARI", "title": "Yargıtay İçtihatları Birleştirme Büyük Genel Kurulunun 22/11/2024 "
                                                "Tarihli ve E: 2023/2, K: 2024/3 Sayılı Kararı"},
        {"section": "DANIŞTAY KARARI", "title": "Danıştay İçtihatları Birleştirme Kurulunun E: 2024/1, K: 2024/2 "
                                                "Sayılı Kararı"},
        {"section": "ANAYASA MAHKEMESİ KARARI", "title": "Anayasa Mahkemesinin E: 2025/1, K: 2025/9 Sayılı Kararı"},
        {"section": "UYUŞMAZLIK MAHKEMESİ KARARI", "title": "Uyuşmazlık Mahkemesinin E: 2025/3 Sayılı Kararı"},
        {"section": "YÖNETMELİKLER", "title": "Bir Kurumun Personel Yönetmeliği"},
    ]

    def kalemler(self):
        items = [dict(k) for k in self.KALEMLER]
        rg._kademe_yaz(items)
        return items

    def test_ibk_aym_ve_uyusmazlik_baglayici_mevzuat_kademeli(self):
        i = self.kalemler()
        self.assertEqual([x.get("baglayicilik") for x in i],
                         ["bağlayıcı", "bağlayıcı", "bağlayıcı", "bağlayıcı", None])
        self.assertEqual(i[0]["baglayicilik_atfi"], "2797 sayılı Yargıtay Kanunu m. 45/5")
        self.assertEqual(i[1]["baglayicilik_atfi"], "2575 sayılı Danıştay Kanunu m. 40/4")
        self.assertEqual(i[2]["baglayicilik_atfi"], "Anayasa m. 153/6")
        self.assertEqual(i[4]["kademe"], "yönetmelik")
        self.assertNotIn("kademe", i[0])

    def test_konu_esiginde_baglayici_dusmez(self):
        class Motor:
            def p(self, konu, metin):
                return 0.9 if "Yönetmeliği" in metin else 0.01
        with mock.patch.object(rg, "_triyaj", mock.Mock(hazirla=lambda konu, esik: (Motor(), 0.2))):
            suz = rg._konu_suz(self.kalemler(), "vergi", None)
        tutulan = [(x["section"], x.get("baglayici_korundu")) for x in suz["items"]]
        self.assertIn(("YARGITAY KARARI", True), tutulan)
        self.assertIn(("ANAYASA MAHKEMESİ KARARI", True), tutulan)
        self.assertIn(("YÖNETMELİKLER", None), tutulan)
        self.assertIn(("UYUŞMAZLIK MAHKEMESİ KARARI", True), tutulan)   # 28.12.2026'dan beri bağlayıcı
        self.assertEqual(suz["elenen"], 0)

    def test_belge_sayfasi_ibk(self):
        metin = ("Resmî Gazete\nSayı : 32773\nYARGITAY KARARI\nYargıtay İçtihatları Birleştirme Büyük Genel "
                 "Kurulunun 22/11/2024 Tarihli ve E: 2023/2, K: 2024/3 Sayılı Kararı\nKararın metni")
        out = {"source_url": "https://www.resmigazete.gov.tr/eskiler/2025/01/20250105-7.htm"}
        rg._belge_kademesi(out, metin)
        self.assertEqual(out["baglayicilik"], "bağlayıcı")
        self.assertEqual(out["baglayicilik_kaynagi"], "RG belgesinin tür başlığı: YARGITAY KARARI")
        self.assertNotIn("kademe", out)


class DaraltmadaKoruma(unittest.TestCase):
    def setUp(self):
        self._onbellek = os.environ.get("ICTIHAT_ONBELLEK_PATH")
        os.environ["ICTIHAT_ONBELLEK_PATH"] = "off"
        bic.ARAMA_ONBELLEGI.acik = False

    def tearDown(self):
        bic.ARAMA_ONBELLEGI.acik = True
        if self._onbellek is None:
            os.environ.pop("ICTIHAT_ONBELLEK_PATH", None)
        else:
            os.environ["ICTIHAT_ONBELLEK_PATH"] = self._onbellek

    def test_anlamsal_siralamada_dusuk_ilgili_ibk_korunur(self):
        satirlar = [_satir(1, "Yargıtay", "9. Hukuk Dairesi"), _satir(2, "Yargıtay", "22. Hukuk Dairesi"),
                    _satir(3, "Yargıtay", "Yargıtay İçtihadı Birleştirme Büyük Genel Kurulu")]
        okunan = []

        def getir(a):
            okunan.append(a["document_id"])
            return {"text": "karar metni %s" % a["document_id"]}

        def sirala(q, docs, fields, limit):           # anlamca daraltma: yalnız ilk daire kararı kalır
            return {"results": [dict(d) for d in docs if d["document_id"] == "1"][:limit], "method": "semantic"}

        with mock.patch.object(bic, "_search_onbellekli", lambda a: {"total": 3, "results": [dict(s) for s in satirlar]}), \
                mock.patch.object(bic, "get", getir), \
                mock.patch.object(server.retrieval, "semantic_rerank", sirala):
            out = server.t_ictihat_semantik({"query": "fesih", "initial_keyword": "fesih", "max_docs": 2})
        self.assertEqual(okunan, ["3", "1"])                 # bağlayıcı aday önce okunur, max_docs kesiminde düşmez
        ids = {r["document_id"]: r for r in out["results"]}
        self.assertIn("3", ids)
        self.assertTrue(ids["3"]["baglayici_korundu"])
        self.assertEqual(ids["3"]["baglayicilik"], "bağlayıcı")
        self.assertNotIn("baglayici_korundu", ids["1"])
        self.assertIn("baglayicilik_rehberi", out)

    def test_onbellek_aramasinda_sinirin_altindaki_ibk_korunur(self):
        class On:
            def kunye(self, did):
                return {"5": {"court": "Danıştay Kararı", "court_type": "DANISTAYKARAR",
                              "chamber": "İçtihatları Birleştirme Kurulu"}}.get(str(did),
                                                                              {"court": "Yargıtay Kararı",
                                                                               "court_type": "YARGITAYKARARI",
                                                                               "chamber": "3. Hukuk Dairesi"})
        out = {"results": [{"document_id": str(i), "ref": "ictihat:%d" % i} for i in range(1, 6)]}
        server._onbellek_baglayiciligi(On(), out, 2)
        self.assertEqual([r["document_id"] for r in out["results"]], ["1", "2", "5"])
        self.assertTrue(out["results"][-1]["baglayici_korundu"])
        self.assertEqual(out["total"], 3)

    def test_koru_yardimcisi_tekrar_eklemez(self):
        tam = [{"document_id": "1", "baglayicilik": "bağlayıcı"}, {"document_id": "2", "baglayicilik": "yol gösterici"}]
        self.assertEqual(normlar.baglayicilari_koru(tam, [tam[0]]), [tam[0]])
        self.assertEqual(normlar.baglayicilari_koru(tam, [tam[1]])[1]["document_id"], "1")


class Iptal(unittest.TestCase):
    def test_iptal_yururlukte(self):
        ip = normlar.iptal_dipnotu(D_4857_42, BUGUN)
        self.assertEqual((ip["esas_no"], ip["karar_no"], ip["kunye"]),
                         ("2020/75", "2023/188", "AYM, E. 2020/75, K. 2023/188, 8.11.2023"))
        self.assertEqual((ip["durum"], ip["hukum_bugun_yururlukte"], ip["uyari_kodlari"]),
                         ("iptal edildi, yürürlükte değil", False, ["IP"]))

    def test_ertelenmis_iptal_tarihi_metinde(self):
        ip = normlar.iptal_dipnotu(D_2004_88, BUGUN)
        self.assertEqual(ip["durum"], "iptal edildi, yürürlükten kalkacağı tarih 30.08.2027")
        self.assertEqual((ip["iptal_yururluk_tarihi"], ip["hukum_bugun_yururlukte"], ip["uyari_kodlari"]),
                         ("2027-08-30", True, ["IE"]))
        sonra = normlar.iptal_dipnotu(D_2004_88, date(2027, 8, 30))
        self.assertEqual((sonra["uyari_kodlari"], sonra["hukum_bugun_yururlukte"]), (["IP"], False))

    def test_ertelenmis_iptal_rg_tarihinden_hesaplanir(self):
        ip = normlar.iptal_dipnotu(D_6100_1, BUGUN)
        self.assertEqual((ip["aym_rg_tarihi"], ip["iptal_yururluk_tarihi"]), ("23.02.2016", "2016-11-23"))
        self.assertEqual(ip["durum"], "iptal edildi, yürürlükte değil (iptal 23.11.2016 tarihinde yürürlüğe girdi)")

    def test_ertelenmis_tarih_okunamazsa_uydurulmaz(self):
        d = ("Anayasa Mahkemesinin 1/1/2026 tarihli ve E.: 2025/1, K.: 2026/2 sayılı Kararı ile iptal edilmiş olup, "
             "kararın yayımlanmasından başlayarak dokuz ay sonra yürürlüğe girmesi hüküm altına alınmıştır.")
        ip = normlar.iptal_dipnotu(d, BUGUN)
        self.assertEqual((ip["uyari_kodlari"], ip["hukum_bugun_yururlukte"]), (["IT"], None))
        self.assertNotIn("iptal_yururluk_tarihi", ip)

    def test_serh_ve_iptal_olmayan_dipnot(self):
        serh = "(İptal: Anayasa Mahkemesinin 17/4/2008 tarihli ve E.: 2005/27, K.: 2008/93 sayılı Kararı ile.)"
        self.assertEqual(normlar.iptal_dipnotu(serh, BUGUN)["karar_no"], "2008/93")
        self.assertIsNone(normlar.iptal_dipnotu("6/12/2018 tarihli ve 7155 sayılı Kanunun 14 üncü maddesiyle "
                                                "eklenmiştir.", BUGUN))

    def _madde(self, bugun):
        def call(path, data, paging=False):
            if path == "/searchDocuments":
                return FX["search"]
            if path == "/mevzuatMaddeTree":
                return FX["tree"]
            if path == "/getDocumentContent" and data.get("documentType") == "MADDE":
                return FX["madde_%s" % data["id"]]
            raise mv.HttpError(404, "sahte" + path, b"Record not found")
        eski = mv._call
        mv._CACHE.clear()
        mv._call = call
        try:
            with mock.patch.object(normlar, "bugun_tarihi", lambda: bugun):
                return mv.article({"number": "2004", "madde_no": "287"})
        finally:
            mv._call = eski
            mv._CACHE.clear()

    def test_madde_getir_ertelenmis_iptal_uc_dilde(self):
        out = self._madde(BUGUN)
        it = out["items"][0]
        self.assertEqual(it["iptal"][0]["dipnot"], "88")
        self.assertEqual((it["iptal"][0]["kunye"], it["iptal"][0]["durum"]),
                         ("AYM, E. 2026/48, K. 2026/149, 25.6.2026", "iptal edildi, yürürlükten kalkacağı tarih 30.08.2027"))
        ie = [u for u in out["uyarilar"] if u["kod"] == "IE"][0]
        self.assertTrue(ie["tr"].startswith("UYARI: iptal edildi, yürürlükten kalkacağı tarih 30.08.2027."))
        self.assertIn("30.08.2027", ie["az"])
        self.assertTrue(ie["en"].startswith("WARNING: annulled, to cease to have effect on 30.08.2027."))

    def test_madde_getir_tarih_gecince_yururlukte_gostermez(self):
        out = self._madde(date(2027, 9, 1))
        self.assertEqual(out["items"][0]["iptal"][0]["hukum_bugun_yururlukte"], False)
        self.assertEqual([u["kod"] for u in out["uyarilar"] if u["kod"].startswith("I")], ["IP"])

    def test_tamamen_iptal_madde_ip(self):
        out = {"law": {"source_url": "https://www.mevzuat.gov.tr/"}}
        mv._iptal_uyarisi(out, [{"status": "annulled"}])
        self.assertEqual(out["uyarilar"][0]["kod"], "IP")

    def test_guncellik_ayni_satiri_yazar(self):
        yururluk = mg.iptal_yururlugu("Kararın Resmî Gazete'de yayımlanmasından başlayarak dokuz ay sonra "
                                      "yürürlüğe girmesine", date(2026, 11, 30), BUGUN)
        satir = normlar.iptal_satiri(yururluk, BUGUN)
        self.assertEqual(satir["iptal_durumu"], "iptal edildi, yürürlükten kalkacağı tarih 30.08.2027")
        aday = dict(satir, kunye="AYM, E. 2026/48")
        out = {}
        mg._iptal_uyarisi(out, [aday])
        self.assertEqual(out["uyarilar"][0]["kod"], "IE")
        self.assertIn("30.08.2027", out["uyari"])
        self.assertNotIn("uyari_kodlari", aday)
        gecmis = normlar.iptal_satiri(mg.iptal_yururlugu("dokuz ay sonra yürürlüğe girmesine", date(2016, 2, 23),
                                                         BUGUN), BUGUN)
        self.assertEqual(gecmis["uyari_kodlari"], ["IP"])
        self.assertEqual(normlar.iptal_satiri({"okundu": True, "bugun_yururlukte": True})["iptal_durumu"],
                         "iptal edildi, yürürlükte değil")


class UcDil(unittest.TestCase):
    def test_yeni_uyarilar_uc_dilde_tiresiz(self):
        for kod in ("IP", "IE", "IT", "IA", "BB"):
            self.assertEqual(set(normlar.UYARILAR[kod]), {"tr", "az", "en"})
            for metin in normlar.UYARILAR[kod].values():
                self.assertNotRegex(metin, "[\u2010-\u2015-]", kod)
        for n in normlar.BAGLAYICILIK_NOTU.values():
            for metin in n.values():
                self.assertNotRegex(metin, "[\u2010-\u2015-]")
        for d in normlar.BAGLAYICILIK_DEGERLERI.values():
            self.assertEqual(set(d), {"tr", "az", "en"})


if __name__ == "__main__":
    unittest.main()
