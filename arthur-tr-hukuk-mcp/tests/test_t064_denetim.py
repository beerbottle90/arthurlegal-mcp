"""T064 ikinci tur: bağımsız denetimin bulguları (2026-12-28 QA) ve temel hak listesi (ağsız).

Her bulgu önce bu dosyada kırmızı testle gösterildi, sonra düzeltildi. Belirsizde temkinli taraf: iptal
tarihi kesin okunamıyorsa IT, iptal yalnız gerçekleşmiş iptal ifadesinden okunur.

Çalıştırma: python -m unittest tests.test_t064_denetim
"""
from __future__ import annotations

import json
import os
import sys
import time
import unittest
from datetime import date
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from sources import anayasa, bedesten_ictihat as bic, bedesten_mevzuat as mv, mevzuat_guncellik as mg  # noqa: E402
from sources import normlar, resmi_gazete as rg, uyusmazlik  # noqa: E402

BUGUN = date(2026, 12, 28)
FX = json.load(open(os.path.join(HERE, "fixtures", "normlar", "iptal_iik_287.json"), encoding="utf-8"))

# Bulgudaki künye (İİK m. 287, dipnot 88): yeni karar, 25.06.2026.
K = ("Anayasa Mahkemesinin 25/6/2026 tarihli ve E.: 2026/48, K.: 2026/149 sayılı Kararı ile bu fıkrada yer alan "
     "“tedbirlere” ibaresi ")
# Eski karar (2023): erteleme bilgisi olmaması kuşku doğurmaz.
K_ESKI = ("Anayasa Mahkemesinin 8/11/2023 tarihli ve E.: 2020/75; K.: 2023/188 sayılı Kararı ile bu fıkranın "
          "birinci cümlesi ")


def _ip(metin, bugun=BUGUN):
    return normlar.iptal_dipnotu(metin, bugun)


class Bulgu1Erteleme(unittest.TestCase):
    """Ertelemede tarih kesin okunamıyorsa IT; okunuyorsa IE. "Yürürlüğe gir" geçen her kalıp sınanır."""

    def test_bulgudaki_uc_kalip_tarihi_okur(self):
        kaliplar = [
            K + "iptal edilmiş olup, iptal hükmü Kararın Resmî Gazete’de yayımlanmasından başlayarak dokuz ay sonra, "
                "30/8/2027 tarihinde yürürlüğe girecektir.",
            K + "iptal edilmiştir. İptal hükmü 30/8/2027 tarihinde yürürlüğe girecektir.",
            K + "iptal edilmiş olup, iptal hükmünün 30/8/2027 tarihinden itibaren yürürlüğe girmesine karar "
                "verilmiştir.",
            # Yakın kalıplar: parantezli tarih, "yürürlüğe gireceğine", tarih geçerli olmak üzere.
            K + "iptal edilmiştir. Bu Kararın Resmî Gazete’de yayımlanmasından başlayarak dokuz ay sonra (30/8/2027) "
                "yürürlüğe gireceği hüküm altına alınmıştır.",
            K + "iptal edilmiş, iptal hükmünün 30/8/2027 tarihinde yürürlüğe gireceğine karar verilmiştir.",
            K + "iptal edilmiştir. İptal hükmü 30.8.2027 tarihinde yürürlüğe girecektir.",
        ]
        for d in kaliplar:
            ip = _ip(d)
            self.assertEqual((ip["uyari_kodlari"], ip.get("iptal_yururluk_tarihi")), (["IE"], "2027-08-30"), d)
            self.assertEqual(ip["durum"], "iptal edildi, yürürlükten kalkacağı tarih 30.08.2027", d)

    def test_yururluge_gir_gecen_ama_tarih_okunamayan_kalip_IT(self):
        kaliplar = [
            K + "iptal edilmiş olup, iptal hükmü Kararın Resmî Gazete’de yayımlanmasından başlayarak dokuz ay sonra "
                "yürürlüğe girecektir.",
            K + "iptal edilmiştir. İptal hükmünün yürürlüğe gireceği tarih ertelenmiştir.",
            K + "iptal edilmiştir; iptal hükmü bir yıl sonra yürürlüğe girer.",
            K + "iptal edilmiş olup, iptal hükmünün yürürlüğe girmesi için Kararın yayımından itibaren süre "
                "verilmiştir.",
            K + "iptal edilmiştir. İptal kararının yürürlüğü ertelenmiştir.",
            # Ad tamlaması ("dokuz ay sonra yürürlüğe girmek üzere"): tarih yok.
            K + "iptal edilmiştir; iptal hükmü dokuz ay sonra yürürlüğe girmek üzere.",
        ]
        for d in kaliplar:
            ip = _ip(d)
            self.assertEqual((ip["uyari_kodlari"], ip["hukum_bugun_yururlukte"]), (["IT"], None), d)
            self.assertNotIn("iptal_yururluk_tarihi", ip, d)

    def test_eski_karar_ertelemesi_okunamazsa_da_IT(self):
        ip = _ip(K_ESKI + "iptal edilmiştir. İptal hükmünün yürürlüğe gireceği tarih ertelenmiştir.")
        self.assertEqual(ip["uyari_kodlari"], ["IT"])

    def test_okunan_tarih_akla_yatkin_degilse_IT(self):
        # Anayasa m. 153/3: erteleme en çok bir yıl. Karardan 2 yıldan uzak ya da karardan önceki tarih okunmaz.
        for d in (K + "iptal edilmiştir. Bu Kararın yayımlanmasından başlayarak dokuz ay sonra (30/8/2037) "
                      "yürürlüğe gireceği hüküm altına alınmıştır.",
                  K + "iptal edilmiştir. İptal hükmü 1/1/2020 tarihinde yürürlüğe girecektir."):
            self.assertEqual(_ip(d)["uyari_kodlari"], ["IT"], d)

    def test_son_13_ayda_verilmis_kararda_erteleme_bilgisi_yoksa_IT(self):
        ip = _ip(K + "iptal edilmiştir.")
        self.assertEqual((ip["uyari_kodlari"], ip["hukum_bugun_yururlukte"]), (["IT"], None))
        self.assertIn("13 ay", ip["durum_notu"])
        sinirda = ("Anayasa Mahkemesinin 1/12/2025 tarihli ve E.: 2025/1, K.: 2025/2 sayılı Kararı ile "
                   "iptal edilmiştir.")
        self.assertEqual(_ip(sinirda)["uyari_kodlari"], ["IT"])           # 12 ay 27 gün önce
        eski = ("Anayasa Mahkemesinin 1/11/2025 tarihli ve E.: 2025/1, K.: 2025/2 sayılı Kararı ile "
                "iptal edilmiştir.")
        self.assertEqual(_ip(eski)["uyari_kodlari"], ["IP"])               # 13 aydan eski

    def test_eski_kararda_erteleme_bilgisi_yoksa_IP(self):
        ip = _ip(K_ESKI + "iptal edilmiştir.")
        self.assertEqual((ip["uyari_kodlari"], ip["hukum_bugun_yururlukte"]), (["IP"], False))

    def test_tmk_187_bedesten_serhi_aym_kisaltmasiyla(self):
        # Canlı şerh biçimi (TMK m. 187, Bedesten): "(İptal cümleler: AYM'nin ... Kararı ile.)"; karar 2023, RG'de
        # yayım 28.04.2023: bugün iptal yürürlükte (IP), ama karar yeni olsaydı IT çıkmalı.
        serh = ("(İptal cümleler: Anayasa Mahkemesinin 22/2/2023 tarihli ve E.: 2022/155, K.: 2023/38 sayılı "
                "Kararı ile.)")
        self.assertEqual(_ip(serh)["uyari_kodlari"], ["IP"])
        self.assertEqual(_ip(serh, date(2023, 6, 1))["uyari_kodlari"], ["IT"])
        aym = "(İptal cümleler: AYM'nin 22/2/2023 tarihli ve E.: 2022/155, K.: 2023/38 sayılı Kararı ile.)"
        self.assertEqual(_ip(aym)["karar_no"], "2023/38")


class Bulgu2IptalIfadesi(unittest.TestCase):
    """İptal yalnız gerçekleşmiş iptal ifadesinden: talep, ret, "iptal edilmesi", "iptali istemi" iptal değildir."""

    def test_talep_ve_ret_iptal_degil(self):
        kaliplar = [
            K + "bu fıkranın iptal edilmesi talebi reddedilmiştir.",
            K + "iptali istemi reddedilmiştir.",
            K + "iptal isteminin reddine karar verilmiştir.",
            K + "iptal talebinin reddine karar verilmiştir.",
            K + "iptaline karar verilmesi talebi reddedilmiştir.",
            K + "iptaline yer olmadığına karar verilmiştir.",
            K + "iptali istenmiş, ancak istem reddedilmiştir.",
            K + "iptal edilmemiştir.",
            K + "iptal edilmesine ilişkin başvuru reddedilmiştir.",
        ]
        for d in kaliplar:
            self.assertIsNone(_ip(d), d)

    def test_baska_hukmun_iptali_nedeniyle_iptal_sayilmaz_temkinli_uyari(self):
        d = (K + "12 nci maddenin iptal edilmesi nedeniyle uygulanamaz hale gelmiştir.")
        ip = _ip(d)
        self.assertNotIn("IP", ip["uyari_kodlari"])
        self.assertEqual((ip["uyari_kodlari"], ip["hukum_bugun_yururlukte"]), (["IA"], None))
        self.assertTrue(ip["durum"].startswith("iptal okunamadı"))
        ytd = K + "yürürlüğünün durdurulmasına karar verilmiştir."
        self.assertEqual(_ip(ytd)["uyari_kodlari"], ["IA"])

    def test_gerceklesmis_iptal_ifadeleri(self):
        for d in (K_ESKI + "iptal edilmiştir.", K_ESKI + "iptal edilmiş olup, bu fıkra uygulanmaz.",
                  K_ESKI + "iptaline karar verilmiştir.",
                  K_ESKI + "(a) bendinin iptal edilmesi talebi reddedilmiş, (b) bendi iptal edilmiştir."):
            self.assertEqual(_ip(d)["uyari_kodlari"], ["IP"], d)

    def test_madde_getirde_ret_dipnotu_iptal_uretmez(self):
        dipnot = {"5": K + "bu fıkranın iptal edilmesi talebi reddedilmiştir."}
        self.assertEqual(normlar.iptaller(dipnot, BUGUN), [])


class Bulgu3AymSonucu(unittest.TestCase):
    def _cevap(self, satir):
        with mock.patch.object(anayasa._http, "post_json", lambda url, body: {"data": [satir], "total": 1}):
            return anayasa.search({"query": "x"}), anayasa.get({"id": "u1"})

    def test_sonuc_kaynakta_varsa_karar_sonucu_alani(self):
        ara, getir = self._cevap({"id": "u1", "kararNo": "2011/49", "esasNo": "2010/1",
                                  "kararTuruDosyaSonucuLabel": "Esas - Ret"})
        self.assertEqual(ara["results"][0]["karar_sonucu"], "Esas - Ret")
        self.assertEqual(ara["results"][0]["baglayicilik"], "bağlayıcı")          # etiket kalır
        self.assertEqual(getir["karar_sonucu"], "Esas - Ret")
        self.assertNotIn("baglayicilik_notlari", ara)

    def test_bireysel_basvuru_sonucu(self):
        satir = {"id": "u1", "basvuruNo": "2019/25823", "kararTuruBasvuruSonucuLabel": "Esas (İhlal)"}
        with mock.patch.object(anayasa._http, "post_json", lambda url, body: {"data": [satir], "total": 1}):
            ara = anayasa.search({"query": "x", "kind": "bireysel"})
        self.assertEqual(ara["results"][0]["karar_sonucu"], "Esas (İhlal)")

    def test_sonuc_yoksa_uc_dilde_kisa_not(self):
        ara, getir = self._cevap({"id": "u1", "kararNo": "2011/49"})
        self.assertNotIn("karar_sonucu", ara["results"][0])
        notlar = ara["baglayicilik_notlari"]
        self.assertEqual(len(notlar), 1)
        self.assertIn("ret kararının ve bireysel başvurunun etkisi ayrıca değerlendirilir", notlar[0]["tr"])
        self.assertEqual(set(notlar[0]) - {"no"}, {"tr", "az", "en"})
        self.assertIn("individual application", getir["baglayicilik_notu"]["en"])


class Bulgu4RgIbkSonucu(unittest.TestCase):
    def test_fihrist_ibk_kaleminde_sonuc_notu(self):
        it = {"section": "YARGITAY KARARI", "title": "Yargıtay İçtihatları Birleştirme Büyük Genel Kurulunun "
                                                       "22/11/2024 Tarihli ve E: 2023/2, K: 2024/3 Sayılı Kararı"}
        bag = normlar.baglayicilik_rg(it["section"], it["title"], rg.ibk_alanlari(it))
        self.assertEqual(bag["baglayicilik"], "bağlayıcı")
        self.assertIn("birleştirmeye yer olmadığı kararı olabilir", bag["baglayicilik_notu"]["tr"])
        self.assertIn("metninden teyit", bag["baglayicilik_notu"]["tr"])
        self.assertEqual(set(bag["baglayicilik_notu"]), {"tr", "az", "en"})


class Bulgu5Mahkeme(unittest.TestCase):
    def test_kararı_veren_kuruldan_okunur(self):
        metin = ("İçtihadı Birleştirme Büyük Genel Kurulu 2020/1 E. , 2021/1 K.\n\n\"İçtihat Metni\"\nDanıştay "
                 "İdari Dava Daireleri Kurulunun kararına atıfla, Yargıtay ...")
        self.assertEqual(normlar.baglayicilik_metin(metin)["baglayicilik_atfi"], "2797 sayılı Yargıtay Kanunu m. 45/5")

    def test_ayrilamiyorsa_belirsiz(self):
        metin = ("İçtihatları Birleştirme Kurulu 2019/1 E. , 2020/2 K.\n\nDanıştay ve Yargıtay kararları "
                 "karşılaştırıldığında ...")
        self.assertEqual(normlar.baglayicilik_metin(metin)["baglayicilik"], "belirsiz")

    def test_baslik_satirindan_okunur(self):
        metin = ("İçtihatları Birleştirme Kurulu 2019/1 E. , 2020/2 K.\n\nT.C.\nDANIŞTAY\nİÇTİHATLARI BİRLEŞTİRME "
                 "KURULU\nYargıtay Hukuk Genel Kurulunun kararına göre ...")
        self.assertEqual(normlar.baglayicilik_metin(metin)["baglayicilik_atfi"], "2575 sayılı Danıştay Kanunu m. 40/4")


class Bulgu6Dayanak(unittest.TestCase):
    def _normlar(self, cumle):
        d = normlar.dayanak_oku("Dayanak\nMADDE 2 – (1) " + cumle + "\nYürürlük\nMADDE 3 – (1) Bu Yönetmelik ...")
        return [(n["tur"], n["numara"]) for n in d.get("dayanak_normlar") or []]

    def test_tek_ve_iki_haneli_cbk(self):
        self.assertEqual(self._normlar("Bu Yönetmelik, 1 sayılı Cumhurbaşkanlığı Teşkilatı Hakkında "
                                       "Cumhurbaşkanlığı Kararnamesinin 508 inci maddesine dayanılarak "
                                       "hazırlanmıştır."), [("CBK", "1")])
        self.assertEqual(self._normlar("Bu Yönetmelik, 10 sayılı Cumhurbaşkanlığı Kararnamesinin 3 üncü maddesine "
                                       "dayanılarak hazırlanmıştır."), [("CBK", "10")])

    def test_yalniz_dayanilarak_ifadesine_bagli_normlar(self):
        self.assertEqual(self._normlar("Bu Yönetmelik, 657 sayılı Kanuna tabi personel için 5018 sayılı Kanunun "
                                       "60 ıncı maddesine dayanılarak hazırlanmıştır."), [("Kanun", "5018")])
        self.assertEqual(self._normlar("Bu Yönetmelik, 2547 sayılı Yükseköğretim Kanununun 14 üncü maddesi ile "
                                       "5018 sayılı Kamu Mali Yönetimi ve Kontrol Kanununun 60 ıncı maddesinin "
                                       "birinci fıkrasının (a) bendine dayanılarak hazırlanmıştır."),
                         [("Kanun", "2547"), ("Kanun", "5018")])
        self.assertEqual(self._normlar("Bu Tebliğ, 6698 sayılı Kişisel Verilerin Korunması Kanununun 22 nci "
                                       "maddesinin birinci fıkrasının (e) ve (g) bentlerine dayanılarak "
                                       "hazırlanmıştır."), [("Kanun", "6698")])
        self.assertEqual(self._normlar("Bu Yönetmelik, Anayasanın 104 üncü maddesinin on yedinci fıkrası ile 3 "
                                       "sayılı Cumhurbaşkanlığı Kararnamesinin 5 inci maddesine dayanılarak "
                                       "hazırlanmıştır."), [("Anayasa", "2709"), ("CBK", "3")])
        self.assertEqual(self._normlar("Bu Yönetmelik, 5018 sayılı Kanunun 60 ıncı maddesine dayanılarak 657 "
                                       "sayılı Kanuna tabi personel için hazırlanmıştır."), [("Kanun", "5018")])

    def test_dayanak_metni_degismez(self):
        cumle = ("Bu Yönetmelik, 657 sayılı Kanuna tabi personel için 5018 sayılı Kanunun 60 ıncı maddesine "
                 "dayanılarak hazırlanmıştır.")
        self.assertEqual(normlar.dayanak_oku("Dayanak\nMADDE 2 – (1) " + cumle)["dayanak"], "(1) " + cumle)


class Bulgu7AlanAdlari(unittest.TestCase):
    def test_madde_getirde_hukum_yururlugu_acik_adla(self):
        ip = _ip(K_ESKI + "iptal edilmiştir.")
        self.assertIs(ip["hukum_bugun_yururlukte"], False)
        self.assertNotIn("bugun_yururlukte", ip)

    def test_guncellikte_iptal_yururlugu_acik_adla_eski_alan_korunur(self):
        y = mg.iptal_yururlugu("dokuz ay sonra yürürlüğe girmesine", date(2026, 11, 30), BUGUN)
        self.assertIs(y["iptal_bugun_yururlukte"], False)
        self.assertIs(y["bugun_yururlukte"], y["iptal_bugun_yururlukte"])     # yayımlanmış eski alan kırılmaz


class Bulgu8Uyusmazlik(unittest.TestCase):
    """Ertuğ'un kararı (28.12.2026): verildiği uyuşmazlıkta bağlayıcı, benzer başka işlerde yol gösterici notu;
    dayanak 2247 m. 28/2 ve m. 29, Anayasa m. 158/1 (28.12.2026'da canlı çekildi). Belirsiz ve BU kalktı."""
    ATIF = "2247 sayılı Kanun m. 28/2 ve m. 29; Anayasa m. 158/1"

    def _getir(self):
        with mock.patch.object(uyusmazlik._http, "get", lambda url, **k: (b"<p>Karar</p>", {}, None)):
            return uyusmazlik.get({"document_url": uyusmazlik.BASE + "/x"})

    def test_getir_baglayici_dayanakli_notlu(self):
        out = self._getir()
        self.assertEqual(out["baglayicilik"], "bağlayıcı")
        self.assertEqual(out["baglayicilik_atfi"], self.ATIF)
        for parca in ("mahkeme kararlarına uymak, geciktirmeksizin onları uygulamakla ödevlidirler",
                      "Uyuşmazlık Mahkemesinin kararları kesindir.",
                      "görev ve hüküm uyuşmazlıklarını kesin olarak çözümlemeye yetkilidir"):
            self.assertIn(parca, out["baglayicilik_dayanagi"])
        self.assertNotIn("[101]", out["baglayicilik_dayanagi"])
        notu = out["baglayicilik_notu"]
        self.assertEqual(set(notu), {"tr", "az", "en"})
        self.assertIn("yol gösterici", notu["tr"])
        self.assertIn("istiqamətverici", notu["az"])
        self.assertIn("persuasive", notu["en"])
        self.assertNotIn("uyarilar", out)
        self.assertNotIn("uyari_kodlari", out)

    def test_liste_ve_rg_baglayici_uyarisiz(self):
        satirlar = [{"esas": "2025/1"}, {"esas": "2025/2"}]
        out = normlar.liste_baglayiciligi({}, satirlar, normlar.baglayicilik_uyusmazlik(), uyusmazlik.BASE)
        self.assertEqual({r["baglayicilik"] for r in satirlar}, {"bağlayıcı"})
        self.assertEqual({r["baglayicilik_atfi"] for r in satirlar}, {self.ATIF})
        self.assertIn(self.ATIF, out["baglayicilik_dayanaklari"])
        self.assertIn("yol gösterici", out["baglayicilik_notlari"][0]["tr"])
        self.assertNotIn("uyarilar", out)
        rg_k = normlar.baglayicilik_rg("UYUŞMAZLIK MAHKEMESİ KARARI", "x")
        self.assertEqual((rg_k["baglayicilik"], rg_k["baglayicilik_atfi"]), ("bağlayıcı", self.ATIF))
        self.assertNotIn("uyari_kodlari", rg_k)

    def test_bu_uyarisi_kalkti(self):
        self.assertNotIn("BU", normlar.UYARILAR)

    def test_etiket_tek_yerden_degisir(self):
        with mock.patch.object(normlar, "UYUSMAZLIK_BAGLAYICILIGI", "yol_gosterici"):
            self.assertEqual(normlar.baglayicilik_uyusmazlik()["baglayicilik"], "yol gösterici")
            rg_k = normlar.baglayicilik_rg("UYUŞMAZLIK MAHKEMESİ KARARI", "x")
            self.assertEqual(rg_k["baglayicilik"], "yol gösterici")
        self.assertEqual(normlar.baglayicilik_rg("UYUŞMAZLIK MAHKEMESİ KARARI", "x")["baglayicilik"], "bağlayıcı")


class Bulgu9DayanakHizi(unittest.TestCase):
    def test_uc_yapay_girdi_bir_saniyenin_altinda(self):
        kelime = "5018 sayılı kanun hükmü ve 3713 sayılı "
        tek = (kelime * 60)[:2000]
        girdiler = [tek, "\n\n".join([tek] * 10), (kelime * 600)[:20000]]
        bas = time.perf_counter()
        for g in girdiler:
            normlar.dayanak_oku(g)
        self.assertLess(time.perf_counter() - bas, 1.0)

    def test_dayanak_cumlesi_hala_okunur(self):
        metin = ("Başlık\n" + "x" * 50 + ". Bu Tebliğ, 213 sayılı Vergi Usul Kanununun 257 nci maddesine "
                 "dayanılarak hazırlanmıştır. Sonraki cümle.")
        d = normlar.dayanak_oku(metin)
        self.assertEqual(d["dayanak"], "Bu Tebliğ, 213 sayılı Vergi Usul Kanununun 257 nci maddesine dayanılarak "
                                       "hazırlanmıştır.")


class Bulgu11Boyut(unittest.TestCase):
    def test_ictihat_listesinde_ayni_kaynak_satirda_tekrarlanmaz(self):
        satirlar = [{"document_id": str(i), "court_type": "YARGITAYKARARI", "court": "Yargıtay Kararı",
                     "chamber": "%d. Hukuk Dairesi" % i} for i in range(1, 6)]
        with mock.patch.object(bic, "_search_onbellekli", lambda a: {"results": [dict(s) for s in satirlar]}):
            out = bic.search({"query": "x"})
        self.assertEqual(out["baglayicilik_kaynagi"], "Bedesten mahkeme ve daire alanı")
        self.assertTrue(all("baglayicilik_kaynagi" not in r for r in out["results"]))
        self.assertEqual(out["baglayicilik_dayanaklari"], {})             # atfı olan satır yok

    def test_dayanaklar_yalniz_atfedilenler(self):
        satirlar = [{"document_id": "1", "court_type": "YARGITAYKARARI", "court": "Yargıtay Kararı",
                     "chamber": "Yargıtay İçtihadı Birleştirme Büyük Genel Kurulu"}]
        with mock.patch.object(bic, "_search_onbellekli", lambda a: {"results": [dict(s) for s in satirlar]}):
            out = bic.search({"query": "x"})
        self.assertEqual(list(out["baglayicilik_dayanaklari"]), ["2797 sayılı Yargıtay Kanunu m. 45/5"])

    def test_madde_getirde_iptal_notu_tekrari_yok(self):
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
            with mock.patch.object(normlar, "bugun_tarihi", lambda: BUGUN):
                out = mv.article({"number": "2004", "madde_no": "287"})
        finally:
            mv._call = eski
            mv._CACHE.clear()
        self.assertNotIn("iptal_notu", out["items"][0])
        self.assertEqual(out["items"][0]["iptal"][0]["durum"], "iptal edildi, yürürlükten kalkacağı tarih 30.08.2027")


class TemelHakListesi(unittest.TestCase):
    def _no(self, ad):
        t = normlar.temel_hak_niteligi(ad)
        return (t.get("temel_hak_andlasmasi") or {}).get("kunye", "").split(" ", 1)[0] or t["temel_hak_niteligi"]

    def test_liste_acik_ve_19_kayit_kunyeli(self):
        self.assertTrue(normlar.TEMEL_HAK_LISTESI_ONAYLI)
        self.assertEqual(len(normlar.TEMEL_HAK_ANDLASMALARI), 19)
        nolar = [a["kunye"].split(" ", 1)[0] for a in normlar.TEMEL_HAK_ANDLASMALARI]
        self.assertEqual(sorted(nolar, key=int), sorted(
            ["4868", "4867", "4750", "5825", "5547", "6669", "4770", "4991", "4755", "6976", "6167", "6668",
             "6684", "6366", "359", "3232", "3411", "3441", "4058"], key=int))
        for a in normlar.TEMEL_HAK_ANDLASMALARI:
            self.assertTrue(a["kaynak"] and a["ad"] and "RG" in a["kunye"], a)

    def test_aihs_eski_ve_yeni_adi_tutar(self):
        self.assertEqual(self._no("İnsan Haklarını ve Ana Hürriyetleri Koruma Sözleşmesi ve buna Ek Protokolün "
                                  "Tasdiki Hakkında Kanun"), "6366")
        self.assertEqual(self._no("İnsan Haklarının ve Temel Özgürlüklerin Korunmasına İlişkin Sözleşme"), "6366")
        t = normlar.temel_hak_niteligi("Avrupa İnsan Hakları Sözleşmesi")
        self.assertEqual(t["temel_hak_niteligi"], "temel hak ve özgürlüklere ilişkin")
        self.assertIn("m. 90/5 son cümle", t["temel_hak_notu"]["tr"])
        self.assertNotIn("uyari_kodlari", t)

    def test_protokoller_ve_benzer_adlar(self):
        aihs = "İnsan Haklarının ve Temel Özgürlüklerin Korunmasına İlişkin Sözleşmeye Ek "
        self.assertEqual(self._no(aihs + "15 No.lu Protokolün Onaylanmasının Uygun Bulunduğuna Dair Kanun"), "6668")
        self.assertEqual(self._no(aihs + "7 Numaralı Protokolün Onaylanmasının Uygun Bulunduğuna Dair Kanun"), "6684")
        tutmayan = [
            aihs + "16 No.lu Protokolün Onaylanmasının Uygun Bulunduğuna Dair Kanun",
            aihs + "12 No.lu Protokol",
            "Avrupa Sosyal Şartının Onaylanmasının Uygun Bulunduğu Hakkında Kanun",
            "Medeni ve Siyasi Haklar Uluslararası Sözleşmesine Ek İhtiyari Protokol",
            "Mültecilerin Hukuki Durumuna İlişkin Protokol",
            "İşkencenin ve Gayriinsani ya da Küçültücü Ceza veya Muamelenin Önlenmesine Dair Avrupa Sözleşmesine "
            "1 No.lu Protokol",
            "Engellilerin Haklarına İlişkin Sözleşmeye Ek İhtiyari Protokol",
            "Kadınlara Yönelik Şiddet ve Aile İçi Şiddetin Önlenmesi ve Bunlarla Mücadeleye İlişkin Avrupa Konseyi "
            "Sözleşmesi",
            "Avrupa Çocuk Haklarının Kullanılmasına Dair Sözleşme",
            "Kişisel Verilerin Otomatik İşleme Tabi Tutulması Karşısında Bireylerin Korunması Sözleşmesine Ek "
            "Protokol",
            "Uluslararası Çalışma Örgütü Sözleşmesi",
        ]
        for ad in tutmayan:
            t = normlar.temel_hak_niteligi(ad)
            self.assertEqual((t["temel_hak_niteligi"], t.get("uyari_kodlari")), ("belirsiz", ["TH"]), ad)

    def test_on_dokuz_kaydin_adi_tutar(self):
        beklenen = {
            "Medeni ve Siyasi Haklar Uluslararası Sözleşmesinin Onaylanmasının Uygun Bulunduğuna Dair Kanun": "4868",
            "Ekonomik, Sosyal ve Kültürel Haklar Uluslararası Sözleşmesinin Onaylanmasının Uygun Bulunduğuna Dair "
            "Kanun": "4867",
            "Her Türlü Irk Ayrımcılığının Ortadan Kaldırılmasına Dair Uluslararası Sözleşme": "4750",
            "Engellilerin Haklarına İlişkin Sözleşmenin Onaylanmasının Uygun Bulunduğuna Dair Kanun": "5825",
            "Gözden Geçirilmiş Avrupa Sosyal Şartının Onaylanmasının Uygun Bulunduğuna Dair Kanun": "5547",
            "Kişisel Verilerin Otomatik İşleme Tabi Tutulması Karşısında Bireylerin Korunması Sözleşmesinin "
            "Onaylanmasının Uygun Bulunduğuna Dair Kanun": "6669",
            "Kişisel Verilerin Otomatik İşlenmesi Karşısında Bireylerin Korunması Sözleşmesi": "6669",
            "Kadınlara Karşı Her Türlü Ayrımcılığın Önlenmesi Sözleşmesine İlişkin İhtiyari Protokol": "4770",
            "Çocuk Haklarına Dair Sözleşmenin Çocukların Silahlı Çatışmalara Dahil Olmaları ile İlgili İhtiyari "
            "Protokolü": "4991",
            "Çocuk Haklarına Dair Sözleşmenin Çocuk Satışı, Çocuk Fahişeliği ve Çocuk Pornografisi ile İlgili "
            "İhtiyari Protokolü": "4755",
            "Çocuk Haklarına Dair Sözleşmenin Bildirim Prosedürüne İlişkin Seçmeli Protokolü": "6976",
            "İşkenceye ve Diğer Zalimane, Gayriinsani veya Küçültücü Muamele veya Cezaya Karşı Sözleşmeye İlişkin "
            "İhtiyari Protokol": "6167",
            "Mültecilerin Hukuki Durumuna Dair Sözleşme": "359",
            "Kadınlara Karşı Her Türlü Ayırımcılığın Önlenmesi Sözleşmesi": "3232",
            "İşkencenin ve Gayriinsanî ya da Küçültücü Ceza veya Muamelenin Önlenmesine Dair Avrupa Sözleşmesi": "3411",
            "İşkenceye ve Diğer Zalimane, Gayriinsanî veya Küçültücü Muamele veya Cezaya Karşı Birleşmiş Milletler "
            "Sözleşmesi": "3441",
            "Çocuk Haklarına Dair Sözleşme": "4058",
        }
        for ad, no in beklenen.items():
            self.assertEqual(self._no(ad), no, ad)
        for a in normlar.TEMEL_HAK_ANDLASMALARI:          # RG'den okunan 6 kaydın resmî adı ve AİHS, CEDAW kısaltması
            if "resmigazete.gov.tr" not in a["kaynak"] and not a["ad"].startswith(("AİHS", "CEDAW")):
                continue
            self.assertEqual(self._no(a["ad"]), a["kunye"].split(" ", 1)[0], a["ad"])

    def test_onay_kanunu_kaydinda_isaret(self):
        rec = {"mevzuatId": "1", "mevzuatNo": 6668, "mevzuatTur": {"name": "KANUN"},
               "mevzuatAdi": "İNSAN HAKLARININ VE TEMEL ÖZGÜRLÜKLERİN KORUNMASINA İLİŞKİN SÖZLEŞMEYE EK 15 NO.LU "
                             "PROTOKOLÜN ONAYLANMASININ UYGUN BULUNDUĞUNA DAİR KANUN"}
        k = mv._kademe(rec)
        self.assertEqual(k["onaylanan_andlasma"]["temel_hak_niteligi"], "temel hak ve özgürlüklere ilişkin")
        self.assertNotIn("TH", k.get("uyari_kodlari") or [])


if __name__ == "__main__":
    unittest.main()
