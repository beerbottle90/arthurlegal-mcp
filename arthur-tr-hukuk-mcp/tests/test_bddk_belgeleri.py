"""BDDK'nın kendi belgeleri (T085, A104): genelge, rehber, Tekdüzen Hesap Planı, taslak ve mülga.

Ağ yok. BDDK istemcisi sahte bir istemciyle değiştirilir; liste sayfaları canlı sayfaların biçimini taşır
(06.12.2026 ve 07.12.2026'da okunan sayfalardan, satırlar kısaltılmış), PDF metni ``pdf_to_text`` yerine verilir ve
pypdf'in Türkçe kelimelerin içine koyduğu boşlukları ("yürürlü ğe", "De ğişik") taşır.

    python -m unittest discover -s tests -p "test_bddk_belgeleri.py"
"""

from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import net  # noqa: E402
import server  # noqa: E402
import sinir  # noqa: E402
from sources import bddk  # noqa: E402


def _bolum(ad, satirlar):
    return ('<div class="card"><div class="card-header"><h5 class="mb-0"> <button class="btn btn-link" '
            'data-toggle="collapse" data-target="#c"> %s <small class="float-right">(%d)</small> </button> </h5> '
            '</div><div class="collapse"><table class="table"><tbody>%s</tbody></table></div></div>'
            % (ad, len(satirlar), "".join(satirlar)))


def _satir(href, baslik, tur="dokuman", info=""):
    ek = ('<td><a class="btn float-right detayliGor" href="%s" data-detayTuru="info"><img src="/i.png" /></a></td>'
          % info) if info else "<td></td>"
    return ('<tr><td><a class="mevzuatBaslik baslikContainer" href="%s" target="_blank" data-detayTuru="%s">%s</a>'
            '</td><td><a class="btn float-right detayliGor" href="%s" data-detayTuru="%s"><img /></a></td>%s</tr>'
            % (href, tur, baslik, href, tur, ek))


MEVZUAT = "https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=34006&amp;MevzuatTur=7&amp;MevzuatTertip=5"
LISTE_50 = "<html><body><div id='accordion'>" + "".join([
    _bolum("Y&#246;netmelikler", [_satir(MEVZUAT.replace("34006", "42628"), "Bankacılık Hesaplarından Kaynaklanan "
                                         "Faiz Oranı Riskinin Standart Yaklaşımla Ölçülmesine ve Değerlendirilmesine "
                                         "İlişkin Yönetmelik", "webLink")]),
    _bolum("Genelgeler", [_satir("/Mevzuat/DokumanGetir/1296", "2025/1 Sayılı Genelge: Bankacılık Hesaplarından "
                                 "Kaynaklanan Faiz Oranı Riskinin Standart Yaklaşımla Ölçülmesi Hk. Yönetmeliğin "
                                 "Uygulanmasına İlişkin Açıklamalar"),
                          _satir("/Mevzuat/DokumanGetir/1135", "2022/1 Sayılı Genelge: Sır Niteliğindeki "
                                 "Bilgilerin Paylaşılması Hk.")]),
    _bolum("Tebliğler", [_satir("https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=42363&amp;MevzuatTur=9", "Bankaların "
                                "Yeşil Varlık Oranı Hesaplaması Hakkında Tebliğ", "webLink",
                                info="/Mevzuat/Detay/1283"),
                         _satir("http://www.mevzuat.gov.tr/Metin.Aspx?MevzuatKod=9.5.11201&amp;MevzuatIliski=0",
                                "Bankacılık Veri Transfer Sistemi Kapsamında Yapılan Raporlamalar Hakkında Tebliğ",
                                "webLink")]),
    _bolum("Rehberler", [_satir("/Mevzuat/DokumanGetir/1291", "Bankacılık Hesaplarından Kaynaklanan Faiz Oranı "
                                "Riskinin Yönetimine İlişkin Rehber")]),
    _bolum("Bilgi Sistemleri ve İş Süreçlerine İlişkin Düzenlemeler",
           [_satir("/Mevzuat/DokumanGetir/1171", "Elektronik Bankacılık Hizmetlerinde Kimlik Doğrulama ve İşlem "
                   "Güvenliği için Sağlanması Gereken Kriterler"),
            _satir("/Mevzuat/DokumanGetir/915", "Bilgi Sistemlerine İlişkin Sızma Testleri Hakkında Genelge")]),
    _bolum("Tekdüzen Hesap Planı", [_satir(MEVZUAT, "Tekdüzen Hesap Planı Hakkında Yönetmelik", "webLink"),
                                    _satir("/Mevzuat/DokumanGetir/1043", "Bankalar Tekdüzen Hesap Planı")]),
]) + "</div></body></html>"


def _duz(satirlar):
    return "<html><body><table class='table'><tbody>%s</tbody></table></body></html>" % "".join(satirlar)


LISTE_51 = _duz([_satir("/Mevzuat/DokumanGetir/16", "Kredi Kartı Taksit Sınırları ve Yasakları")])
LISTE_52 = _duz([_satir("/Mevzuat/DokumanGetir/1355", "Tasarruf Finansman Şirketlerinin Likidite Riski Yönetimine "
                        "ve Likidite Vade Analizlerine İlişkin Rehber")])
LISTE_54 = _duz([_satir("http://www.mevzuat.gov.tr/Metin.Aspx?MevzuatKod=7.5.10494&amp;MevzuatIliski=0",
                        "Bankacılık Düzenleme ve Denetleme Kurulunun Çalışma Usul ve Esasları Hakkında Yönetmelik",
                        "webLink")])
LISTE_58 = _duz([_satir("/Mevzuat/DokumanGetir/1357", "Bankalarca Kamuya Açıklanacak Finansal Tablolar ile Bunlara "
                        "İlişkin Açıklama ve Dipnotlar Hakkında Tebliğde Değişiklik Yapılmasına Dair Tebliğ Taslağı "
                        "ve Genel Gerekçe")])
LISTE_63 = _duz([_satir("/Mevzuat/DokumanGetir/1354", "2015/1 sayılı Genelge"),
                 _satir("/Mevzuat/DokumanGetir/1311", "Faiz Oranın Riskinin Yönetimine İlişkin Rehber"),
                 # RG'de yayımlanan türden üç norm, BDDK'nın kendi PDF'iyle (QA r1 B1).
                 _satir("/Mevzuat/DokumanGetir/1323", "Faizsiz Bankacılık İlke ve Standartlarına Uyuma İlişkin "
                        "Tebliğ"),
                 _satir("/Mevzuat/DokumanGetir/1310", "Bankacılık Hesaplarından Kaynaklanan Faiz Oranı Riskinin "
                        "Standart Şok Y&#246;ntemiyle &#214;l&#231;&#252;lmesine ve Değerlendirilmesine İlişkin "
                        "Y&#246;netmelik"),
                 _satir("/Mevzuat/DokumanGetir/1230", "4389 sayılı Bankalar Kanunu"),
                 _satir("https://www.resmigazete.gov.tr/eskiler/2006/11/20061101-13.htm",
                        "Bankaların Kredi İşlemlerine İlişkin Y&#246;netmelik", "webLink")])
LISTE_56 = ('<ul><li><a href="/Mevzuat/DokumanGetir/1353">(19.11.2026-11605) Kredi Kartı Asgari Ödeme Tutarının '
            'Değiştirilmesi Hk. Kurul Kararı</a></li><li><a href="/Mevzuat/DokumanGetir/1349">(01.10.2026 - 11581) '
            'Kredi Kartı Asgari Ödeme Tutarı Hk. Kurul Kararı</a></li></ul>')
LISTE_55 = ('<ul><li><a href="/Mevzuat/DokumanGetir/1350">(06.08.2026 - 11548) BLG Varlık Yönetim A.Ş.’nin faaliyet '
            'izninin iptal edilmesine ilişkin Kurul Kararı</a></li></ul>')
LISTELER = {"50": LISTE_50, "51": LISTE_51, "52": LISTE_52, "54": LISTE_54, "55": LISTE_55, "56": LISTE_56,
            "58": LISTE_58, "63": LISTE_63}

# pypdf çıktısının biçimi: Türkçe kelimelerin içinde boşluk ("yürürlü ğe", "De ğişik", "İli şkin").
GENELGE_METNI = ("T.C BANKACILIK DÜZENLEME VE DENETLEME KURUMU Sayı: 24049440-010.06. Konu: Bankacılık "
                 "Hesaplarından Kaynaklanan Faiz Oranı Riskinin Standart Yakla şımla Ölçülmesi Hk. GENELGE (2025/1) "
                 "Bilindi ği üzere, Yönetmelik 12/5/2025 tarihli ve 32898 sayılı Resmî Gazete’de yayımlanmı ş olup, "
                 "1/10/2025 tarihi itibarıyla yürürlü ğe girecektir. ... 29/05/2025 tarihli ve 11216 sayılı Kurul "
                 "Kararı ile onaylanan ekte yer alan açıklamaların dikkate alınması gerekmektedir. Tebli ğ olunur. "
                 "Ek: Açıklamalar 1. Katılma Hesabı Kaynaklı Pozisyonların Dikkate Alınm a Oranı (Madde 4) "
                 "(De ğişik: Kurul Kararı-20/8/2026-11559) Bankacılık hesaplarından ... (De ğişik: Kurul "
                 "Kararı-12/3/2026-11402) ...")
REHBER_METNI = ("17 Nisan 2025 Bankacılık Düzenleme ve Denetleme Kurulu Sayı: 11197 İYİ UYGULAMA REHBER İ "
                "Bankacılık Düzenleme ve Denetleme Kurumundan: ... 1. Bu rehberin amacı, 11.07.2014 tarih ve 29057 "
                "sayılı Resmî Gazete’de yayımlanan Bankaların İç Sistemleri ve İçsel Sermaye Yeterlili ği "
                "De ğerlendirme Süreci Hakkında Yönetmelik’in 35’inci maddesi çerçevesinde ... Yürürlük 70. Bu "
                "Rehber 1/10/2025 tarihi itibarıyla yürürlü ğe girer. Yürürlükten kaldırılan rehber 71. 31/03/2016 "
                "tarihli ve 6827 sayılı Bankacılık Düzenl eme ve Denetleme Kurulu Kararı ile yürürlü ğe konulan Faiz "
                "Oranı Riskinin Yönetimine İli şkin Rehber yürürlükten kaldırılmı ştır.")
MULGA_METNI = ("Sayı : 24049440­010.06.02[5/1]­1 02/02/2015 Konu : 5411 sayılı Bankacılık Kanununun 60 ıncı maddesi "
               "uygulaması GENELGE 2015/1 Bilindiği üzere ... 7) Bu Genelge 1 Haziran 2015 tarihinden itibaren "
               "yürürlüğe girer. " + "x" * 300)
THP_METNI = ("BANKALARCA UYGULANACAK TEKDÜZEN HESAP PLANI VE İZAHNAMESİ 1 1/8/2019 tarihli ve 30849 sayılı Resmi "
             "Gazete’de yayımlanan Tekdüzen Hesap Planı Hakkında Yönetmelik uyarınca bankalarca uygulanacak olan "
             "tekdüzen hesap planı ve izahnamesi aşağıda belirtilmektedir. I. Tekdüzen Hesap Planı 0 DÖNEN "
             "DEĞERLER 010 KASA 011 EFEKTİF DEPOSU")
KURUL_METNI = ("Bankacılık Düzenleme ve Denetleme Kurumundan: Bankacılık Düzenleme ve Denetleme Kurulu Kararı "
               "Karar Sayısı: 11605 Karar Tarihi: 19.11.2026 Kurulun 19.11.2026 tarihli toplantısında ...")
METINLER = {"1296": GENELGE_METNI, "1291": REHBER_METNI, "1354": MULGA_METNI, "1043": THP_METNI,
            "1353": KURUL_METNI, "1357": "TEBLİĞ TASLAĞI MADDE 1- ... MADDE 3- Bu Tebliğ 31/03/2027 tarihinde "
                                         "yürürlüğe girer."}


class SahteHttp:
    def __init__(self, hata=None, hatali_yol=""):
        self.cagrilar = []
        self.hata, self.hatali_yol = hata, hatali_yol

    def _bak(self, path):
        self.cagrilar.append(path)
        if self.hata and (not self.hatali_yol or path == self.hatali_yol):
            raise net.HttpError(self.hata, "https://www.bddk.org.tr" + path, b"")

    def get_text(self, path, params=None, headers=None, timeout=None):
        self._bak(path)
        return LISTELER[path.rsplit("/", 1)[1]]

    def get(self, path, params=None, headers=None, timeout=None):
        self._bak(path)
        return b"%PDF-1.4 sahte " + path.rsplit("/", 1)[1].encode(), {"Content-Type": "application/pdf"}, path


class _Temel(unittest.TestCase):
    def setUp(self):
        for liste in bddk._LISTELER.values():
            liste.temizle()
        bddk._METINLER.temizle()
        self.addCleanup(lambda: [liste.temizle() for liste in bddk._LISTELER.values()])
        self.addCleanup(bddk._METINLER.temizle)
        eski_http, eski_pdf = bddk._http, bddk.pdf_to_text
        self.addCleanup(setattr, bddk, "_http", eski_http)
        self.addCleanup(setattr, bddk, "pdf_to_text", eski_pdf)
        bddk.pdf_to_text = lambda b: (METINLER.get(b.decode("latin-1").rsplit(" ", 1)[1], "x" * 300), 4)
        self.http = self.sahte()

    def sahte(self, **kw):
        bddk._http = SahteHttp(**kw)
        return bddk._http


class ListeAyristirma(_Temel):
    def test_bolum_ve_tur(self):
        satirlar = {s["baslik"][:12]: s for s in bddk.satirlar(LISTE_50, 50)}
        self.assertEqual(satirlar["2025/1 Sayıl"]["tur"], "genelge")
        self.assertEqual(satirlar["2025/1 Sayıl"]["kademe"], "adsız düzenleyici işlem")
        yon = next(s for s in bddk.satirlar(LISTE_50, 50) if s.get("bolum") == "Yönetmelikler")
        self.assertEqual((yon["tur"], yon["metin_kaynagi"], yon["mevzuat_no"]), ("duzenleme", "Bedesten", "42628"))
        rehber = next(s for s in bddk.satirlar(LISTE_50, 50) if s.get("id") == "1291")
        self.assertEqual((rehber["tur"], rehber["kademe"], rehber["bolum"]), ("rehber", "belirsiz", "Rehberler"))
        # Karışık bölümde tür satırın kendi başlığından: "... Genelge" genelge, türsüz başlık duzenleme.
        self.assertEqual(satirlar["Bilgi Sistem"]["tur"], "genelge")
        self.assertEqual(satirlar["Elektronik B"]["tur"], "duzenleme")
        thp = [s for s in bddk.satirlar(LISTE_50, 50) if s["tur"] == "hesap_plani"]
        self.assertEqual([s.get("id") for s in thp], ["", "1043"])

    def test_dis_baglanti_bddk_istemcisiyle_okunmaz(self):
        satirlar = bddk.satirlar(LISTE_50, 50)
        yeni = next(s for s in satirlar if s["baslik"].startswith("Bankaların Yeşil"))
        self.assertEqual((yeni["metin_kaynagi"], yeni["mevzuat_no"], yeni["mevzuat_tur"], yeni["id"]),
                         ("Bedesten", "42363", "9", ""))
        self.assertEqual(yeni["ek_sayfasi"], "https://www.bddk.org.tr/Mevzuat/Detay/1283")
        eski = next(s for s in satirlar if s["baslik"].startswith("Bankacılık Veri"))
        self.assertEqual((eski["mevzuat_no"], eski["mevzuat_tur"]), ("11201", "9"))
        rg = next(s for s in bddk.satirlar(LISTE_63, 63) if s["baslik"].startswith("Bankaların Kredi"))
        self.assertEqual((rg["metin_kaynagi"], rg["durum"], rg["baslik"][-10:]), ("Resmî Gazete", "mülga",
                                                                                 "Yönetmelik"))

    def test_duz_listeler_ve_mulga(self):
        self.assertEqual(bddk.satirlar(LISTE_52, 52)[0]["tur"], "rehber")
        self.assertEqual(bddk.satirlar(LISTE_51, 51)[0]["kademe"], "belirsiz")
        mulga = {s["id"]: s for s in bddk.satirlar(LISTE_63, 63) if s["id"]}
        self.assertEqual((mulga["1354"]["asil_tur"], mulga["1354"]["kademe"], mulga["1354"]["durum"]),
                         ("genelge", "adsız düzenleyici işlem", "mülga"))
        self.assertEqual(mulga["1311"]["asil_tur"], "rehber")
        taslak = bddk.satirlar(LISTE_58, 58)[0]
        self.assertEqual(taslak["durum"], "taslak")
        self.assertNotIn("kademe", taslak)

    def test_rg_turundeki_mulga_norm_u1_almaz(self):
        # QA r1 B1: RG'de yayımlanan tebliğ, yönetmelik ve kanun "RG'de yayımlanmamıştır" diye dönmez.
        mulga = {s["id"]: s for s in bddk.satirlar(LISTE_63, 63) if s["id"]}
        for did, asil, kademe in (("1323", "teblig", "adsız düzenleyici işlem"), ("1310", "yonetmelik", "yönetmelik"),
                                  ("1230", "kanun", "kanun")):
            s = mulga[did]
            self.assertEqual((s["asil_tur"], s["kademe"], s["durum"]), (asil, kademe, "mülga"), did)
            self.assertNotIn("rg_yayimi", s, did)
            self.assertTrue(s["rg_kopyasi"], did)
        self.assertIs(mulga["1311"]["rg_yayimi"], False)       # rehber RG'de yayımlanmaz
        self.assertIs(mulga["1354"]["rg_yayimi"], False)       # genelge de

    def test_asiri_buyuk_liste_yapi_degisti(self):
        eski = bddk.LISTE_EN_COK
        bddk.LISTE_EN_COK = 100
        self.addCleanup(setattr, bddk, "LISTE_EN_COK", eski)
        self.assertEqual(bddk.search({"tur": "taslak"})["error_code"], "UPSTREAM_FORMAT")

    def test_kapanmayan_etiket_dogrusal(self):
        import time
        t0 = time.time()
        with self.assertRaises(ValueError):
            bddk.satirlar("<a " * 30000, 50)
        self.assertLess(time.time() - t0, 5.0)

    def test_bos_sayfa_yapi_degisti(self):
        self.http = self.sahte()
        LISTELER["63"], eski = "<html>bakım</html>", LISTELER["63"]
        self.addCleanup(LISTELER.__setitem__, "63", eski)
        out = bddk.search({"tur": "mulga"})
        self.assertEqual(out["error_code"], "UPSTREAM_FORMAT")
        self.assertTrue(out["unavailable"])


class Arama(_Temel):
    def test_genelge_d1(self):
        out = bddk.search({"tur": "genelge", "query": "2025/1"})
        self.assertEqual(out["results"][0]["id"], "1296")
        self.assertEqual(self.http.cagrilar, ["/Mevzuat/Liste/%d" % n for n in (50, 51, 52, 54)])
        u1 = out["uyarilar"][0]
        self.assertEqual(u1["kod"], "U1")
        self.assertIn("Resmî Gazete'de yayımlanmamıştır", u1["tr"])
        self.assertIn("Rəsmi Qəzetdə dərc edilməyib", u1["az"])
        self.assertIn("not published in the Official Gazette", u1["en"])
        self.assertEqual(set(out["uyari_diller"]), {"tr", "az", "en"})
        # Liste altı saat önbellekte: ikinci arama istek göndermez.
        bddk.search({"tur": "rehber", "query": "faiz"})
        self.assertEqual(len(self.http.cagrilar), 4)

    def test_rehber_ve_mulga_cifti_d2(self):
        rehber = bddk.search({"tur": "rehber", "query": "Faiz Oranı Riskinin Yönetimine"})
        self.assertEqual([r["id"] for r in rehber["results"]], ["1291"])
        self.assertEqual([u["kod"] for u in rehber["uyarilar"]], ["U1", "U2"])
        mulga = bddk.search({"tur": "mulga", "query": "Faiz Oranın Riskinin"})
        self.assertEqual(mulga["results"][0]["id"], "1311")
        self.assertEqual(mulga["results"][0]["durum"], "mülga")
        self.assertIn("U3", [u["kod"] for u in mulga["uyarilar"]])

    def test_tur_yoksa_eski_davranis(self):
        out = bddk.search({"query": "asgari ödeme", "year": 2026})
        self.assertEqual([r["id"] for r in out["results"]], ["1353", "1349"])
        self.assertEqual(out["results"][0]["citation"], "BDDK, 19.11.2026 tarih ve 11605 sayılı Kurul Kararı")
        self.assertEqual(self.http.cagrilar, ["/Mevzuat/Liste/55", "/Mevzuat/Liste/56"])
        self.assertEqual([u["kod"] for u in out["uyarilar"]], ["U1", "U2"])
        eski = bddk.search({"list": "diger", "query": "asgari"})
        self.assertEqual({r["list"] for r in eski["results"]}, {"diger"})
        rg = bddk.search({"list": "rg"})
        self.assertNotIn("uyarilar", rg)              # RG'de yayımlanan karar: U1 yok

    def test_duzenleme_hepsi_ve_taslak(self):
        out = bddk.search({"tur": "duzenleme", "query": "Tekdüzen"})
        self.assertEqual([r.get("id") for r in out["results"]], ["", "1043"])
        taslak = bddk.search({"tur": "taslak"})
        self.assertEqual([u["kod"] for u in taslak["uyarilar"]], ["U1", "U4"])

    def test_gecersiz_tur_istek_gondermez(self):
        out = bddk.search({"tur": "genelgeler"})
        self.assertEqual(out["error_code"], "INVALID_ARGUMENT")
        self.assertEqual(bddk.search({"list": "x"})["error_code"], "INVALID_ARGUMENT")
        self.assertEqual(self.http.cagrilar, [])
        self.assertEqual(bddk.search({"tur": "genelge", "limit": "çok"})["total"], 3)   # 2025/1, 2022/1, sızma

    def test_erisilemezse_bos_liste_degil(self):
        self.sahte(hata=503)
        out = bddk.search({"tur": "genelge", "query": "2025/1"})
        self.assertEqual(out["error_code"], "UPSTREAM_UNAVAILABLE")
        self.assertTrue(out["unavailable"])
        self.assertIn("UYARI: veri çekilemedi", out["uyari"])
        self.assertNotIn("results", out)
        self.assertEqual(self.sahte(hata=429).__class__, SahteHttp)
        self.assertEqual(bddk.search({"query": "karar"})["error_code"], "UPSTREAM_RATE_LIMIT")


class Getir(_Temel):
    def test_genelge_kunyesi(self):
        bddk.search({"tur": "genelge", "query": "2025/1"})
        out = bddk.get({"id": "1296"})
        a = out["kunye_alanlari"]
        self.assertEqual(a["genelge_no"], "2025/1")
        self.assertEqual(a["onaylayan_kurul_karari"], {"tarih": "29.05.2025", "sayi": "11216"})
        self.assertEqual(a["son_degisiklik"], {"tarih": "20.08.2026", "kurul_karari": "11559"})
        self.assertEqual(len(a["degisiklikler"]), 2)
        self.assertNotIn("yururluk", a)               # yürürlük cümlesi Yönetmeliğe ait, genelgeye değil
        self.assertEqual(out["yururluk_notu"], "Yürürlük tarihi metinde bulunamadı.")
        self.assertEqual((out["tur"], out["kademe"], out["rg_yayimi"]), ("genelge", "adsız düzenleyici işlem", False))
        self.assertIn("29.05.2025 tarihli ve 11216 sayılı Kurul Kararı ile onaylanan", out["citation"])
        self.assertIn("son değişiklik 20.08.2026", out["citation"])
        self.assertEqual([u["kod"] for u in out["uyarilar"]], ["U1"])
        self.assertIn("DokumanGetir/1296", out["uyari"])
        self.assertIn("talimat değildir", out["not"])

    def test_rehber_kaldirdigi_mulga_ile_eslesir(self):
        out = bddk.get({"id": "bddk:1291"})
        a = out["kunye_alanlari"]
        self.assertEqual(a["kurul_karari"], {"sayi": "11197", "tarih": "17 Nisan 2025"})
        self.assertEqual(a["yururluk"], "Bu Rehber 1/10/2025 tarihi itibarıyla yürürlüğe girer")
        self.assertEqual(a["ilk_anilan_yonetmelik"]["rg_sayisi"], "29057")
        self.assertTrue(a["ilk_anilan_yonetmelik"]["baslik"].endswith("Hakkında Yönetmelik"))
        k = out["kaldirdigi_belge"]
        self.assertEqual((k["bddk_id"], k["durum"], k["kurul_karari"]), ("1311", "mülga", "6827"))
        self.assertEqual(k["baslik"], "Faiz Oranı Riskinin Yönetimine İlişkin Rehber")

    def test_mulga_aranmadan_da_mulga_gorunur(self):
        out = bddk.get({"id": "1354"})
        self.assertEqual(self.http.cagrilar[:1], ["/Mevzuat/Liste/63"])
        self.assertEqual((out["tur"], out["durum"]), ("mulga", "mülga"))
        self.assertIn("U3", [u["kod"] for u in out["uyarilar"]])
        self.assertIn("yürürlükte değildir", out["uyari"])
        self.assertEqual(out["kunye_alanlari"]["yazi_tarihi"], "02.02.2015")

    def test_mulga_rg_normu_aramada_ve_getirmede_u6(self):
        ara = bddk.search({"tur": "mulga", "query": "Faizsiz Bankacılık"})
        self.assertEqual(ara["results"][0]["id"], "1323")
        kodlar = [u["kod"] for u in ara["uyarilar"]]
        self.assertNotIn("U1", kodlar)
        self.assertEqual(kodlar, ["U3", "U6"])
        self.assertNotIn("yayımlanmamıştır", ara["uyari"])
        for did in ("1323", "1310", "1230"):
            out = bddk.get({"id": did})
            kodlar = [u["kod"] for u in out["uyarilar"]]
            self.assertNotIn("U1", kodlar, did)
            self.assertEqual(kodlar, ["U3", "U6"], did)
            self.assertNotIn("rg_yayimi", out, did)
            u6 = out["uyarilar"][-1]
            self.assertIn("mevzuat.gov.tr", u6["tr"])
            self.assertIn("Rəsmi Qəzetdə dərc edilən", u6["az"])
            self.assertIn("Official Gazette", u6["en"])

    def test_genelge_yeni_surecte_de_u1(self):
        # QA r1 B2: liste önbelleği boşken (Fly'da öteki makine) genelge getirmesi U1 verir.
        out = bddk.get({"id": "1296"})
        self.assertNotIn("Liste/50", " ".join(self.http.cagrilar))
        self.assertEqual(out["tur_kaynagi"], "metin (belgenin BDDK listesindeki yeri bu süreçte okunmadı)")
        self.assertEqual((out["tur"], out["kademe"], out["rg_yayimi"]), ("genelge", "adsız düzenleyici işlem", False))
        self.assertEqual([u["kod"] for u in out["uyarilar"]], ["U1"])
        self.assertIn("Resmî Gazete'de yayımlanmamıştır", out["uyari"])

    def test_belge_metni_bellekte_tekrar_indirilmez(self):
        # PM G3: aynı belgenin sonraki sayfası BDDK'ya yeniden gitmez; en çok 4 belge, 30 dakika, diske yazılmaz.
        bddk.get({"id": "1043", "page": 1, "page_chars": 100})
        ilk = list(self.http.cagrilar)
        ikinci = bddk.get({"id": "1043", "page": 2, "page_chars": 100})
        self.assertEqual(self.http.cagrilar, ilk)
        self.assertEqual(ilk.count("/Mevzuat/DokumanGetir/1043"), 1)
        self.assertEqual(ikinci["id"], "1043")
        self.assertEqual((bddk._METINLER.sure, bddk._METINLER.en_cok), (30 * 60, 4))
        for did in ("1296", "1291", "1354", "1353"):
            bddk.get({"id": did})
        self.assertIsNone(bddk._METINLER.al("1043"))           # beşinci belge en eskisini düşürür
        bddk._METINLER._d["1296"] = (bddk._METINLER._d["1296"][0] - 31 * 60,) + bddk._METINLER._d["1296"][1:]
        self.assertIsNone(bddk._METINLER.al("1296"))           # 30 dakika geçince yeniden okunur

    def test_taslak(self):
        out = bddk.get({"id": "1357"})
        self.assertEqual((out["tur"], out["durum"]), ("taslak", "taslak"))
        self.assertNotIn("kademe", out)
        self.assertEqual([u["kod"] for u in out["uyarilar"]], ["U1", "U4"])

    def test_hesap_plani_ve_kurul(self):
        bddk.search({"tur": "hesap_plani"})
        thp = bddk.get({"id": "1043"})
        self.assertEqual(thp["kunye_alanlari"]["ilk_anilan_yonetmelik"],
                         {"rg_tarihi": "01.08.2019", "rg_sayisi": "30849",
                          "baslik": "Tekdüzen Hesap Planı Hakkında Yönetmelik"})
        self.assertEqual([u["kod"] for u in thp["uyarilar"]], ["U1", "U2"])
        bddk.search({"list": "diger"})
        kk = bddk.get({"id": "1353"})
        self.assertEqual(kk["citation"], "BDDK, 19.11.2026 tarih ve 11605 sayılı Kurul Kararı")
        self.assertNotIn("yururluk_notu", kk)

    def test_mulga_listesi_okunamazsa_denetlenemedi(self):
        self.sahte(hata=503, hatali_yol="/Mevzuat/Liste/63")
        out = bddk.get({"id": "1296"})
        self.assertIn("Liste/63", out["durum_denetlenemedi"])
        u5 = next(u for u in out["uyarilar"] if u["kod"] == "U5")
        self.assertTrue(u5["tr"].endswith("https://www.bddk.org.tr/Mevzuat/Liste/63"))
        self.assertTrue(u5["en"].startswith("WARNING: data could not be retrieved"))

    def test_kimlik_ve_boyut(self):
        self.assertEqual(bddk.get({"id": "../Liste/50"})["error_code"], "INVALID_ARGUMENT")
        self.assertEqual(bddk.get({"id": "https://evil.example/1"})["error_code"], "INVALID_ARGUMENT")
        self.assertEqual(self.http.cagrilar, [])
        eski = bddk.PDF_EN_COK
        bddk.PDF_EN_COK = 4
        self.addCleanup(setattr, bddk, "PDF_EN_COK", eski)
        self.assertEqual(bddk.get({"id": "1296"})["error_code"], "DOCUMENT_TOO_LARGE")

    def test_belge_erisilemez(self):
        self.sahte(hata=503, hatali_yol="/Mevzuat/DokumanGetir/1296")
        out = bddk.get({"id": "1296"})
        self.assertEqual(out["error_code"], "UPSTREAM_UNAVAILABLE")
        self.assertIn("DokumanGetir/1296", out["uyari"])


class Sinirlar(unittest.TestCase):
    def test_istemci_yalniz_bddk(self):
        http = bddk._http          # the module's own client (no test replaced it in this class)
        self.assertIsInstance(http, net.Http)
        self.assertTrue(http.allowed("https://www.bddk.org.tr/Mevzuat/Liste/50"))
        self.assertFalse(http.allowed("https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=1"))
        self.assertFalse(http.allowed("https://www.resmigazete.gov.tr/eskiler/2006/11/20061101-13.htm"))

    def test_sinir_satiri_gevsemedi(self):
        satir = sinir.SINIRLAR["bddk.org.tr"]
        self.assertGreaterEqual(satir["aralik_s"], 2.0)
        self.assertLessEqual(satir["gunluk"], 1000)
        # T085 r3 (A1): kademe terimi tek yerde (sources/normlar.py); AZ'de "hüquqi qüvvə" (21-IVKQ m. 1.0.27).
        from sources import normlar
        u2 = bddk.UYARILAR["U2"]
        self.assertTrue(u2["az"].startswith("XƏBƏRDARLIQ: hüquqi qüvvə: müəyyən edilməyib. "))
        self.assertIn("normativ hüquqi aktların iyerarxiyasındakı", u2["az"])
        self.assertNotIn("kademe", u2["az"])
        self.assertTrue(u2["tr"].startswith("UYARI: kademe: belirsiz. Bu belgenin normlar hiyerarşisindeki"))
        self.assertTrue(u2["en"].startswith("WARNING: tier: undetermined."))
        for d in normlar.DILLER:
            self.assertTrue(u2[d].startswith(normlar.kademe_belirsiz(d)))
        # PM G1: liste sayfası 2 MB (en büyük gerçek sayfa 645 KB), belge 16 MB.
        self.assertLessEqual(bddk.LISTE_EN_COK, 2 * 1024 * 1024)
        self.assertLessEqual(bddk.PDF_EN_COK, 16 * 1024 * 1024)

    def test_yeni_turler_dizine_girmez(self):
        class Dizin:
            def __init__(self):
                self.refs = []

            def exists(self, ref):
                return False

            def upsert(self, kayit):
                self.refs.append(kayit["ref"])

        bddk._LISTELER[55].temizle()
        bddk._LISTELER[56].temizle()
        eski = bddk._http
        bddk._http = SahteHttp()
        self.addCleanup(setattr, bddk, "_http", eski)
        self.addCleanup(lambda: [liste.temizle() for liste in bddk._LISTELER.values()])
        d = Dizin()
        bddk.crawl(d, log=lambda *_: None)
        self.assertEqual(sorted(d.refs), ["bddk:1349", "bddk:1350", "bddk:1353"])
        self.assertEqual(bddk._http.cagrilar, ["/Mevzuat/Liste/55", "/Mevzuat/Liste/56"])

    def test_sema_ve_sunucu_aciklamasi(self):
        self.assertEqual(bddk.SEARCH_SCHEMA["properties"]["tur"]["enum"], list(bddk.TURLER))
        tur = next(t for t in server.build_tools() if t.name == "kurum_karari_ara").input_schema["properties"]["tur"]
        for deger in ("genelge", "rehber", "hesap_plani", "taslak", "mulga"):
            self.assertIn(deger, tur["description"])


if __name__ == "__main__":
    unittest.main()
