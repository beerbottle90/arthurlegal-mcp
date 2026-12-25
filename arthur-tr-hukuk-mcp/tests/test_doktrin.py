"""tr_doktrin_ara ve tr_doktrin_getir (A210): TR Dizin makaleleri, OpenAIRE tezleri.

Ağ yok. Modülün dört istemcisi sahte istemciyle değiştirilir; kayıtlar ``fixtures/doktrin`` altında, 25.12.2026'da
okunan canlı yanıtlardan kısaltılmıştır. PDF metni ``pdf_pages`` yerine verilir: eser metni depoya girmez.

    python -m unittest discover -s tests -p "test_doktrin.py"
"""

from __future__ import annotations

import copy
import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import net  # noqa: E402
import server  # noqa: E402
import sinir  # noqa: E402
from sources import doktrin as d  # noqa: E402

with open(os.path.join(HERE, "fixtures", "doktrin", "kayitlar.json"), encoding="utf-8") as _h:
    KAYIT = json.load(_h)
OA_ID = "openaire:" + KAYIT["openaire"]["id"]
TIRE = re.compile(r"[–—]| - ")
PDF = b"%PDF-1.4 sahte"
METIN = ["Katılma alacağı artık değer üzerinden hesaplanır. " * 20, "Ödeme günü ve faiz ayrı bir konudur. " * 20]


class Sahte:
    def __init__(self, yanit, alanlar=("trdizin.gov.tr",)):
        self.yanit, self.cagrilar = yanit, []
        self._http = net.Http("https://" + alanlar[0], allowed_domains=alanlar)

    def allowed(self, url):
        return self._http.allowed(url)

    def _al(self, yol, params):
        self.cagrilar.append((yol, params))
        v = self.yanit(yol, params)
        if isinstance(v, Exception):
            raise v
        return v

    def get_json(self, path, params=None, headers=None, timeout=None):
        return copy.deepcopy(self._al(path, params))

    def get(self, path, params=None, headers=None, timeout=None):
        v = self._al(path, params)
        return (v, {}, path) if isinstance(v, bytes) else v


def tr_yanit(*kayitlar, toplam=None):
    return {"hits": {"total": {"value": len(kayitlar) if toplam is None else toplam},
                     "hits": [{"_source": k} for k in kayitlar]}}


def tr_kayit(**ek):
    return dict(copy.deepcopy(KAYIT["trdizin"]), **ek)


def oa_yanit(*kayitlar):
    return {"header": {"numFound": len(kayitlar)}, "results": list(kayitlar)}


def hata(kod=503):
    return net.HttpError(kod, "https://ornek", b"hata")


class Temel(unittest.TestCase):
    ADLAR = ("_trdizin", "_openaire", "_doaj", "_acik", "pdf_pages", "HAS_PYPDF")

    def setUp(self):
        self._eski = {a: getattr(d, a) for a in self.ADLAR}
        d.HAS_PYPDF = True
        d._metinler.clear()
        self.kur()

    def tearDown(self):
        for a, v in self._eski.items():
            setattr(d, a, v)

    def kur(self, tr=None, oa=None, doaj=None, acik=None, sayfalar=METIN, toplam=None):
        d._trdizin = Sahte(tr or (lambda p, q: tr_yanit()))
        d._openaire = Sahte(oa or (lambda p, q: oa_yanit()), ("api.openaire.eu",))
        d._doaj = Sahte(doaj or (lambda p, q: {"results": []}), ("doaj.org",))
        d._acik = Sahte(acik or (lambda p, q: hata(404)), d.ACIK_ALANLAR)
        d.pdf_pages = lambda data, seconds: (list(sayfalar), toplam or len(sayfalar))


class Kayit(Temel):
    def test_makale_kunyesi_kayittan(self):
        k = d._trdizin_kaydi(KAYIT["trdizin"])
        self.assertEqual(k["kunye"], "Burak Doğan, “KATILMA ALACAĞI VE ÖDENMESİ”, Ankara Sosyal Bilimler Üniversitesi "
                                     "Hukuk Fakültesi dergisi, C. 8, S. 1, 2026, s. 1-17")
        self.assertEqual((k["id"], k["erisim"], k["lisans"]["etiket"]), ("trdizin:1442999", "açık", "belirsiz"))

    def test_eksik_alan_kunyeye_yazilmaz(self):
        k = d._trdizin_kaydi(tr_kayit(issue=None, startPage=None, endPage=None, authors=[]))
        self.assertEqual(k["kunye"], "“KATILMA ALACAĞI VE ÖDENMESİ”, Ankara Sosyal Bilimler Üniversitesi Hukuk "
                                     "Fakültesi dergisi, 2026")

    def test_tez_kaydi(self):
        k = d._openaire_kaydi(KAYIT["openaire"])
        self.assertEqual(k["tur"], "yüksek lisans tezi")
        self.assertTrue(k["kunye"].startswith("Oğuzhan Çelebi, Kefalet Sözleşmesinde eşin rızası, Yüksek Lisans Tezi"))
        self.assertEqual(k["lisans"], {"etiket": "CC BY", "dayanak": "OpenAIRE kaydı"})
        self.assertTrue(k["_hukuk"])

    def test_hukuk_disi_ve_yabanci_dilde_tez_elenir(self):
        o = dict(KAYIT["openaire"], subjects=[], mainTitle="Göç kararını etkileyen etmenler")
        for ek, olur in (({"descriptions": ["Göçmenlerin hukuk bilgisi de sorulmuştur."]}, False),
                         ({"descriptions": ["Hukuk ve kanun incelendi."]}, True),
                         ({"mainTitle": "Göç hukuku", "language": {"code": "deu"}}, False)):
            self.assertEqual(d._openaire_kaydi(dict(o, **ek))["_hukuk"], olur, ek)

    def test_lisans_adi(self):
        for ham, ad in (("CC BY NC", "CC BY-NC"), ("CC BY-NC-ND", "CC BY-NC-ND"), ("CC BY", "CC BY"), ("CC0", "CC0"),
                        ("https://creativecommons.org/licenses/by-nc-nd/4.0/", "CC BY-NC-ND"),
                        ("creativecommons.org/licenses/by-sa/4.0", "CC BY-SA"),
                        ("creativecommons.org/publicdomain/zero/1.0/", "CC0"),
                        ("creativecommons.org/publicdomain/mark/1.0/", ""), ("OPEN", ""), ("", ""),
                        ("published by the author", "")):
            self.assertEqual(d.lisans_adi(ham), ad, ham)

    def test_kokler(self):
        self.assertEqual(d.kokler("Yoksulluk nafakasının süresi ve rızası"), ["yoksul", "nafaka", "sure", "riza"])
        self.assertEqual(d.kokler("ve ya da"), [])


class Arama(Temel):
    def ara(self, **ek):
        return d.ara(dict({"ifadeler": ["katılma alacağı"]}, **ek))

    def test_iki_kaynak_birlesir_ve_tekrar_elenir(self):
        self.kur(lambda p, q: tr_yanit(tr_kayit()), lambda p, q: oa_yanit(KAYIT["openaire"]))
        r = self.ara(ifadeler=["katılma alacağı", "artık değer"])
        self.assertEqual(sorted(k["id"] for k in r["sonuclar"]), sorted(["trdizin:1442999", OA_ID]))
        self.assertEqual(len(r["taranan"]), 4)
        self.assertNotIn("eksik", r)
        self.assertFalse([a for k in r["sonuclar"] for a in k if a.startswith("_")])
        self.assertEqual(len(d._trdizin.cagrilar), 2)

    def test_hukuk_disi_yil_ve_kapali_suzulur(self):
        self.kur(lambda p, q: tr_yanit(
            tr_kayit(id=1, subjects=[{"name": "İktisat"}], abstracts=[{"language": "TUR", "title": "Alacak Senetleri"}]),
            tr_kayit(id=2, publicationYear=2009, abstracts=[{"language": "TUR", "title": "Eski Eser"}]),
            tr_kayit(id=3, accessType="CLOSED", abstracts=[{"language": "TUR", "title": "Kapalı Eser"}]), tr_kayit()))
        r = self.ara(tur="makale", yil_en_az=2015, yalniz_acik=True)
        self.assertEqual([k["id"] for k in r["sonuclar"]], ["trdizin:1442999"])
        self.assertEqual(r["hukuk_disi_elenen"], 1)
        self.assertEqual(d._openaire.cagrilar, [])

    def test_kaynagin_biri_okunamazsa_eksik_soylenir(self):
        self.kur(lambda p, q: tr_yanit(tr_kayit()), lambda p, q: hata())
        r = self.ara()
        self.assertEqual(r["eksik"], ["OpenAIRE"])
        self.assertEqual(len(r["sonuclar"]), 1)
        for dil, soz in (("tr", "UYARI"), ("az", "XƏBƏRDARLIQ"), ("en", "WARNING")):
            self.assertIn(soz, r["uyari_diller"][dil])

    def test_iki_kaynak_da_okunamazsa_bos_liste_donmez(self):
        self.kur(lambda p, q: hata(429), lambda p, q: hata())
        r = self.ara()
        self.assertTrue(r["unavailable"])
        self.assertEqual(r["error_code"], "UPSTREAM_RATE_LIMIT")
        self.assertNotIn("sonuclar", r)
        self.assertIn("UYARI: veri çekilemedi", r["uyari"])

    def test_sinirda_ikinci_ifade_gonderilmez(self):
        self.kur(lambda p, q: hata(429))
        self.ara(ifadeler=["katılma alacağı", "artık değer"], tur="makale")
        self.assertEqual(len(d._trdizin.cagrilar), 1)

    def test_beklenmeyen_bicim(self):
        self.kur(lambda p, q: {"baska": 1})
        self.assertEqual(self.ara(tur="makale")["error_code"], "UPSTREAM_FORMAT")

    def test_sonuc_yoksa_eser_yok_denmez(self):
        r = self.ara()
        self.assertEqual(r["sonuclar"], [])
        self.assertIn("eser olmadığını göstermez", r["uyari"])

    def test_gecersiz_girdi(self):
        for a in ({}, {"ifadeler": []}, {"ifadeler": ["a"]}, {"ifadeler": {"a": 1}}, {"ifadeler": ["ceza"], "tur": "kitap"}):
            self.assertEqual(d.ara(a)["error_code"], "INVALID_ARGUMENT", a)


class Okuma(Temel):
    def tr(self, dosya="https://download.trdizin.gov.tr/x.pdf", **ek):
        def yanit(p, q):
            if p.startswith("/api/publicationById"):
                return tr_yanit(tr_kayit(**ek))
            return dosya if p.startswith("/api/getFile") else PDF
        return yanit

    def getir(self, **ek):
        return d.getir(dict({"id": "trdizin:1442999", "find": "katılma alacağı değer"}, **ek))

    def test_acik_makaleden_pasaj(self):
        self.kur(self.tr(), doaj=lambda p, q: {"results": [{"bibjson": {"license": [{"type": "CC BY-NC"}]}}]})
        r = self.getir()
        self.assertTrue(r["tam_metin"])
        self.assertEqual(r["pasajlar"][0]["pdf_sayfa"], 1)
        self.assertEqual(r["pasajlar"][0]["bulunan_kelime"], "3/3")
        self.assertEqual(r["lisans"], {"etiket": "CC BY-NC", "dayanak": "derginin DOAJ kaydı (dergi düzeyi)"})
        self.assertNotIn("unavailable", r)

    def test_eserin_tamami_verilmez(self):
        self.kur(self.tr(), sayfalar=["Katılma alacağı ve artık değer. " * 200] * 30)
        r = self.getir(pasaj=50)
        self.assertLessEqual(len(r["pasajlar"]), d.EN_COK_PASAJ)
        self.assertLess(sum(len(p["metin"]) for p in r["pasajlar"]), d.EN_COK_PASAJ * (d.PASAJ_BOY + 2 * d.CUMLE_PAY))
        r = self.getir(sayfa=1, sayfa_adedi=50)
        self.assertLessEqual(len(r["sayfalar"]), d.EN_COK_SAYFA)
        self.assertLessEqual(sum(len(s["metin"]) for s in r["sayfalar"]), d.SAYFA_BOY)
        self.assertEqual(r["sonraki_sayfa"], len(r["sayfalar"]) + 1)

    def test_ardisik_sayfa_okunur_ve_pdf_bir_kez_iner(self):
        self.kur(self.tr(), sayfalar=["Sayfa %d metni burada yer alır. " % i * 10 for i in range(1, 8)])
        self.assertIn("sayfa=pdf_sayfa", self.getir(find="sayfa metni")["uyari"])
        r = self.getir(find="", sayfa=3)
        self.assertEqual([s["pdf_sayfa"] for s in r["sayfalar"]], [3, 4, 5, 6])
        self.assertEqual(r["sonraki_sayfa"], 7)
        self.assertNotIn("pasajlar", r)
        self.assertNotIn("ozet", r)
        son = self.getir(sayfa="7")
        self.assertEqual(([s["pdf_sayfa"] for s in son["sayfalar"]], "sonraki_sayfa" in son), ([7], False))
        yok = self.getir(sayfa=8)
        self.assertEqual(yok["sayfalar"], [])
        self.assertIn("okunan sayfalar arasında yok", yok["uyari"])
        self.assertEqual(sum(c[0].startswith("https://download") for c in d._trdizin.cagrilar), 1)

    def test_metin_bellekte_kisa_kalir(self):
        for i in range(d.METIN_ADET + 2):
            d._bellege("x%d" % i, ["a"], 1, {})
        self.assertEqual(sorted(d._metinler), ["x2", "x3", "x4", "x5"])
        d._metinler["x5"] = (d._metinler["x5"][0] - d.METIN_SURE_S - 1,) + d._metinler["x5"][1:]
        self.assertIsNone(d._bellekten("x5"))
        self.assertIsNotNone(d._bellekten("x4"))

    def test_nd_lisansta_ardisik_sayfa_verilmez(self):
        self.kur(self.tr(), doaj=lambda p, q: {"results": [{"bibjson": {"license": [{"type": "CC BY-NC-ND"}]}}]})
        for _ in range(2):                                              # ilki kaynaktan, ikincisi bellekten
            r = self.getir(sayfa=1)
            self.assertNotIn("sayfalar", r)
            self.assertTrue(r["pasajlar"])
            self.assertIn("değiştirmeye kapalı (ND)", r["uyari"])
        self.assertEqual(self.getir(find="", sayfa=1)["pasajlar"], [])

    def test_pasaj_tam_cumledir(self):
        cumle = "Borçlu, TBK m. 138 uyarınca bkz. Eren, s. 512 vd. Olağanüstü hâlde uyarlama isteyebilir.%d "
        sayfa = "devam eden cümle burada biter. " + "".join(cumle % i for i in range(1, 60)) + "Sonuç olarak kira"
        for p in d.pasajlar([sayfa], "uyarlama borçlu", 5):
            self.assertRegex(p["metin"], r"^(…devam eden cümle burada biter\. )?Borçlu, .*isteyebilir\.\d+$")
        self.assertEqual(d._tam_cumle(sayfa, 0, 60)[:6], "…devam")
        self.assertTrue(d._tam_cumle(sayfa, len(sayfa) - 60, len(sayfa)).endswith("Sonuç olarak kira…"))
        uzun = "kelime " * 400
        self.assertEqual(d._tam_cumle(uzun, 700, 1400), "…" + uzun[700:1400].strip() + "…")

    def test_kapali_eser_indirilmez(self):
        self.kur(self.tr(accessType="CLOSED"))
        r = self.getir()
        self.assertFalse(r["tam_metin"])
        self.assertNotIn("pasajlar", r)
        self.assertIn("açık erişimli değil", r["uyari"])
        self.assertEqual(len(d._trdizin.cagrilar), 1)

    def test_taranmis_pdf(self):
        self.kur(self.tr(), sayfalar=["", " "])
        r = self.getir()
        self.assertEqual((r["error_code"], r["unavailable"]), ("SCANNED_PDF", True))

    def test_metin_acilamazsa_soylenir(self):
        self.kur(self.tr(dosya="https://baska.example/x.pdf", doi=None))
        r = self.getir()
        self.assertEqual((r["error_code"], r["unavailable"], r["tam_metin"]), ("FULL_TEXT_UNAVAILABLE", True, False))
        self.assertIn("UYARI: veri çekilemedi, teyidiniz gerekli: https://search.trdizin.gov.tr/", r["uyari"])
        self.assertFalse([c for c in d._trdizin.cagrilar if "baska" in c[0]])

    def test_ilk_sayfalar_okunduysa_soylenir(self):
        self.kur(self.tr(), toplam=300)
        r = self.getir()
        self.assertEqual((r["okunan_sayfa"], r["toplam_sayfa"]), (2, 300))
        self.assertIn("yalnız ilk sayfaları", r["uyari"])

    def test_kelime_yoksa(self):
        self.kur(self.tr())
        r = self.getir(find="ipotek")
        self.assertEqual(r["pasajlar"], [])
        self.assertIn("bulunamadı", r["uyari"])

    def test_tez_arsivden_ve_lisans_sayfadan(self):
        kayit = copy.deepcopy(KAYIT["openaire"])
        kayit["instances"][0].update(license=None, urls=["https://acikbilim.yok.gov.tr/handle/1", "http://ic.example/x",
                                                         "http://hdl.handle.net/1/2"])

        def acik(p, q):
            if p.endswith("/download"):
                return PDF
            return ('<a href="https://creativecommons.org/licenses/by-nc-nd/4.0/">x</a><meta name="citation_pdf_url" '
                    'content="https://acikerisim.ornek.edu.tr/bitstreams/a/download">').encode()
        self.kur(oa=lambda p, q: kayit, acik=acik)
        r = self.getir(id=OA_ID)
        self.assertTrue(r["tam_metin"])
        self.assertEqual(r["lisans"], {"etiket": "CC BY-NC-ND", "dayanak": "eserin arşiv sayfası"})
        self.assertEqual([c[0] for c in d._acik.cagrilar],
                         ["https://hdl.handle.net/1/2", "https://acikerisim.ornek.edu.tr/bitstreams/a/download"])

    def test_kapanmis_arsivde_baska_kopya_aranir(self):
        kayit = copy.deepcopy(KAYIT["openaire"])                      # yalnız acikbilim.yok.gov.tr adresi var
        kopya = copy.deepcopy(kayit)
        kopya["instances"][0]["urls"] = ["https://hdl.handle.net/9/9"]
        self.kur(oa=lambda p, q: oa_yanit(kayit, kopya) if q else kayit, acik=lambda p, q: PDF)
        r = self.getir(id=OA_ID)
        self.assertTrue(r["tam_metin"])
        self.assertTrue(r["source_url"].startswith(d.OPENAIRE_SAYFA))
        ara = d.ara({"ifadeler": ["kefalet"], "tur": "tez"})["sonuclar"]
        self.assertEqual([(k["okuma"], k["source_url"]) for k in ara], [("metin denenebilir", "https://hdl.handle.net/9/9")])

    def test_neden_ham_sayfa_tasimaz(self):
        self.assertEqual(d._neden(net.HttpError(500, "https://hdl.handle.net/1/2", b"<html>Cannot Connect")),
                         "hdl.handle.net cevap vermiyor (HTTP 500)")
        self.assertIn("istek sınırında", d._neden(net.HttpError(429, "https://hdl.handle.net/1/2", b"UYARI: x")))

    def test_insan_dogrulamasi_asilmaz(self):
        kayit = copy.deepcopy(KAYIT["openaire"])
        kayit["instances"][0]["urls"] = ["https://hdl.handle.net/9/9"]
        self.kur(oa=lambda p, q: kayit, acik=lambda p, q: (b"<html>", {}, "https://acikerisim.ornek.edu.tr/dogrulama/?devam=1"))
        r = self.getir(id=OA_ID)
        self.assertIn("insan doğrulaması", r["error"])
        self.assertEqual(len(d._acik.cagrilar), 1)

    def test_kimlik_denetimi(self):
        for i in ("", "1442999", "trdizin:1/../x", "openaire:../x", "https://ornek"):
            self.assertEqual(self.getir(id=i)["error_code"], "INVALID_ARGUMENT", i)
        self.assertEqual(self.getir()["error_code"], "NOT_FOUND")
        for a in ({"find": "ve"}, {"find": ""}, {"find": None}):
            self.assertEqual(self.getir(**a)["error_code"], "INVALID_ARGUMENT", a)

    def test_eski_yazitipi_onarilir(self):
        s = d._onar(["Borçlar hukukunda þart ve ýslah, deðer artýþý payý " * 10])[0]
        self.assertIn("şart ve ıslah, değer artışı payı", s)
        self.assertEqual(d._onar(["Borç Ġlişkisi görünmüĢtür"]), ["Borç İlişkisi görünmüştür"])
        self.assertIn("satırsonu", d._onar(["satır-\nsonu"])[0])


class Kural(unittest.TestCase):
    def test_uyarilar_uc_dilde_ve_tiresiz(self):
        for kod, diller in d.METIN.items():
            self.assertEqual(set(diller), {"tr", "az", "en"}, kod)
            self.assertFalse([x for x in diller.values() if TIRE.search(x)], kod)

    def test_araclar_ve_hiz(self):
        araclar = {t.name: t for t in server.TOOLS}
        self.assertIn("doktrin_ara", araclar)
        self.assertIn("doktrin_getir", araclar)
        for h in ("search.trdizin.gov.tr", "download.trdizin.gov.tr", "api.openaire.eu", "doaj.org", "dergipark.org.tr",
                  "hdl.handle.net", "doi.org"):
            self.assertNotIn("varsayılan", sinir.ayar(h)["gerekce"], h)
            self.assertGreaterEqual(sinir.ayar(h)["aralik_s"], 2.0)

    def test_yalniz_acik_alanlar(self):
        for u, olur in (("https://hdl.handle.net/1/2", True), ("https://acikerisim.selcuk.edu.tr/x", True),
                        ("https://edu.tr.ornek.com/x", False), ("https://169.254.169.254/", False),
                        ("https://localhost/x", False), ("https://tez.yok.gov.tr/x", False)):
            self.assertEqual(d._uygun(u), olur, u)

    def test_sinav_sorulari(self):
        with open(os.path.join(HERE, "..", "..", "kalite", "doktrin_sorulari.json"), encoding="utf-8") as h:
            sorular = json.load(h)["sorular"]
        self.assertEqual(len({s["id"] for s in sorular}), 20)
        for s in sorular:
            self.assertTrue(s["dayanak"] and s["ilgili"] and d.kokler(s["pasaj"]), s["id"])
            self.assertTrue(1 <= len(s["ifadeler"]) <= d.EN_COK_IFADE, s["id"])
        with open(os.path.join(HERE, "..", "..", "kalite", "doktrin_sorulari_2.json"), encoding="utf-8") as h:
            yeni = json.load(h)["sorular"]
        self.assertEqual(len({s["soru"] for s in yeni}), 30)
        self.assertFalse({s["id"] for s in yeni} & {s["id"] for s in sorular})
        for s in yeni:
            self.assertTrue(all(re.fullmatch(r"(TBK|TMK) m\. \d+", x) for x in s["dayanak"]), s["id"])


if __name__ == "__main__":
    unittest.main()
