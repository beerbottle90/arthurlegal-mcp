"""Kurum kararları dalga 3 (T070): BEDK, EPDK sicili, TİTCK, KGK, ÇSGB toplu sözleşme görüşleri.

Ağ yok. Adaptörlerin istemcisi sahte bir istemciyle değiştirilir; sayfalar ``fixtures/dalga3`` altında, 07.12.2026'da
okunan canlı sayfalardan kısaltılmıştır; BEDK kitabı ve TİTCK Excel dosyaları testte kurulur. Kurum cevap vermezse araç
boş liste değil ``error_code`` ve ``unavailable`` döner; her uyarı üç dilde ve tiresizdir; künye yalnız kaynağın kendi
alanlarından kurulur; sicil kaydı karar gibi sunulmaz.

    python -m unittest discover -s tests -p "test_kurum_dalga3.py"
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import net  # noqa: E402
import retrieval  # noqa: E402
import server  # noqa: E402
import sinir  # noqa: E402
import xlsx  # noqa: E402
from sources import bedk, csgb_tsg, epdk_sicil, kgk, kurum_ortak, titck, uc_dil  # noqa: E402

FIX = os.path.join(HERE, "fixtures", "dalga3")
YENI = {"bedk": "yerel indeks", "titck": "canlı sicil",
        "csgb_tsg": "canlı + yerel indeks"}   # T099: epdk_sicil listeden çıktı, modülü ve testleri duruyor
# A171 (11.12.2026): kgk listeden çıktı, TİTCK yalnız üç listesiyle (canlı sicil) kaldı; modüller ve testleri duruyor.
MODULLER = {"bedk": bedk, "epdk_sicil": epdk_sicil, "titck": titck, "kgk": kgk, "csgb_tsg": csgb_tsg}
TIRE = re.compile(r"[–—]| - ")


def ornek(ad: str) -> str:
    with open(os.path.join(FIX, ad), encoding="utf-8") as h:
        return h.read()


class SahteHttp:
    """net.Http'nin adaptörlerin kullandığı yöntemleri. ``yanit(yol, params)`` cevabı verir ya da HttpError fırlatır."""

    def __init__(self, yanit):
        self.yanit = yanit
        self.cagrilar = []

    def _cevap(self, yol, params=None, data=None):
        self.cagrilar.append((yol, params, data))
        return self.yanit(yol, params) if data is None else self.yanit(yol, data)

    def get_text(self, path, params=None, headers=None, timeout=None):
        v = self._cevap(path, params)
        return v.decode("utf-8") if isinstance(v, bytes) else v

    def get(self, path, params=None, headers=None, timeout=None):
        v = self._cevap(path, params)
        return (v if isinstance(v, bytes) else v.encode("utf-8")), {}, "https://ornek" + path

    def request(self, method, path, params=None, data=None, headers=None, timeout=None, retries=None):
        v = self._cevap(path, params, data)
        return 200, {}, (v if isinstance(v, bytes) else v.encode("utf-8")), "https://ornek" + path


def _hata(durum, govde=b""):
    def yanit(*_a):
        raise net.HttpError(durum, "https://kurum.gov.tr/x", govde)
    return yanit


class SahteIndeks:
    def __init__(self, var=()):
        self.var = set(var)
        self.kayitlar = []

    def exists(self, ref):
        return ref in self.var

    def upsert(self, doc):
        self.kayitlar.append(doc)


class _Istemci(unittest.TestCase):
    modul = None
    onbellekler = ()

    def setUp(self):
        for ad in self.onbellekler:
            onb = getattr(self.modul, ad)
            for o in (onb.values() if isinstance(onb, dict) else [onb]):
                o.temizle()
                self.addCleanup(o.temizle)

    def istemci(self, yanit):
        sahte = SahteHttp(yanit)
        eski = self.modul._http
        self.modul._http = sahte
        self.addCleanup(setattr, self.modul, "_http", eski)
        return sahte

    def pdf_metni(self, metin, sayfa=2):
        """pdf_oku'nun okuyucusunu sahte metinle değiştirir (pypdf gerekmez)."""
        eski = (kurum_ortak.pdf_to_text, kurum_ortak.HAS_PYPDF)
        kurum_ortak.pdf_to_text = lambda b: (metin, sayfa)
        kurum_ortak.HAS_PYPDF = True
        self.addCleanup(lambda: (setattr(kurum_ortak, "pdf_to_text", eski[0]),
                                 setattr(kurum_ortak, "HAS_PYPDF", eski[1])))

    def erisilemez_mi(self, out, kod="UPSTREAM_UNAVAILABLE"):
        self.assertEqual(out["error_code"], kod)
        self.assertTrue(out["unavailable"])
        self.assertNotIn("results", out)
        self.assertTrue(out["uyari"].startswith("UYARI: veri çekilemedi, teyidiniz gerekli: https://"), out["uyari"])
        self.uc_dilli_mi(out)

    def uc_dilli_mi(self, out):
        self.assertTrue(out["uyarilar"])
        for u in out["uyarilar"]:
            for d in ("tr", "az", "en"):
                self.assertTrue(u[d].strip(), (u["kod"], d))
        self.assertEqual(set(out["uyari_diller"]), {"tr", "az", "en"})


# --------------------------------------------------------------------------- #
# Ortak                                                                        #
# --------------------------------------------------------------------------- #
class OrtakTest(unittest.TestCase):
    ALANLAR = {bedk: "bedk.adalet.gov.tr", epdk_sicil: "apigateway.epdk.gov.tr", titck: "www.titck.gov.tr",
               kgk: "www.kgk.gov.tr", csgb_tsg: "www.csgb.gov.tr"}

    def test_kaynak_basina_iki_saniyede_bir_istek_acik_ad_ve_alan_listesi(self):
        for m, alan in self.ALANLAR.items():
            h = m._http
            self.assertEqual(h.headers["User-Agent"], net.ACIK_UA, m.__name__)
            self.assertEqual(h.bucket.capacity, 1, m.__name__)
            self.assertLessEqual(h.bucket.refill_per_s, 0.5, m.__name__)
            self.assertTrue(h.allowed("https://%s/x" % alan), m.__name__)
            self.assertFalse(h.allowed("https://baska.example.com/x"), m.__name__)
        self.assertTrue(titck._http.allowed("https://titck.gov.tr/storage/a.xlsx"))
        self.assertTrue(kgk._http.allowed("https://kgk.gov.tr/Portalv2Uploads/a.pdf"))
        self.assertFalse(kgk._http.allowed("https://www.resmigazete.gov.tr/eskiler/a.pdf"),
                         "KGK istemcisi Resmî Gazete'yi okumaz, resmi_gazete_getir'e yönlendirir")

    def test_sinir_tablosu_gevsetmez(self):
        for alan in ("www.titck.gov.tr", "titck.gov.tr", "www.kgk.gov.tr", "www.csgb.gov.tr"):
            a = sinir.ayar(alan)
            self.assertGreaterEqual(a["aralik_s"], 2.0, alan)
            self.assertLessEqual(a["gunluk"], sinir.VARSAYILAN_GUNLUK, alan)
        # BEDK kendi satırında: Bedesten'in sınırını ve günlük sayacını paylaşmaz, varsayılandan gevşek değildir.
        a = sinir.ayar("bedk.adalet.gov.tr")
        self.assertEqual(a["alan"], "bedk.adalet.gov.tr")
        self.assertGreaterEqual(a["aralik_s"], 2.0)
        self.assertLessEqual(a["gunluk"], sinir.VARSAYILAN_GUNLUK)
        # EPDK sicili zaten eşleştiği daha sıkı satırda kalır.
        self.assertEqual(sinir.ayar("apigateway.epdk.gov.tr")["gunluk"], sinir.ayar("www.epdk.gov.tr")["gunluk"])

    def test_uyarilar_uc_dilde_ve_tiresiz(self):
        for ad, m in MODULLER.items():
            for kod, metin in m.UYARILAR.items():
                self.assertEqual(set(metin), {"tr", "az", "en"}, (ad, kod))
                for d, t in metin.items():
                    self.assertTrue(t.strip(), (ad, kod, d))
                    self.assertIsNone(TIRE.search(t), (ad, kod, d, t))
            for metin in (m.SOURCE.label, m.SOURCE.notes):
                self.assertIsNone(TIRE.search(metin), (ad, metin))

    def test_kurum_listesi_ad_tur_adres(self):
        liste = {k["key"]: k for k in server.t_kurum_listesi({})["kurumlar"]}
        for anahtar, tur in YENI.items():
            self.assertEqual(liste[anahtar]["tur"], tur, anahtar)
            self.assertTrue(liste[anahtar]["homepage"].startswith("https://"), anahtar)
            self.assertTrue(liste[anahtar]["label"], anahtar)
        # Sayı kayıttan: T071 (spor) aynı turda birleşince bu test ayrıca değişmez.
        self.assertEqual(server.t_kurum_listesi({})["total"], len(server.KURUM))

    def test_talimat_ve_rehber_kurumlari_sayar(self):
        for anahtar in YENI:
            self.assertIn(anahtar, server.INSTRUCTIONS)
            self.assertIn(anahtar, server.GUIDE)
        # Talimattaki sayı karar veren kurumlar (T071'in yalnız bağlantı kaynakları sayılmaz).
        karar_veren = sum(1 for k in server.KURUM if getattr(k, "karar_verir", lambda: True)())
        self.assertIn("%d kurumun" % karar_veren, server.INSTRUCTIONS)
        self.assertIn("https://www.csgb.gov.tr/cgm/yayinlar/toplu-sozlesme-gorusleri/", server.INSTRUCTIONS)

    def test_a171_kgk_ve_titck_genelgeleri_kaldirildi(self):
        self.assertNotIn("kgk", server.KURUM_KEYS)
        for args in ({"kurum": "kgk", "query": "konkordato"}, {"kurum": "kgk", "id": "kgk:x"}):
            for arac in (server.t_kurum_ara, server.t_kurum_getir):
                out = arac(args)
                self.assertEqual(out["error_code"], "SOURCE_REMOVED")
                self.assertEqual(set(out["uyari_diller"]), {"tr", "az", "en"})
                self.assertIn("tam okunamıyordu", out["uyari"])
                self.assertTrue(out["source_url"].startswith("https://www.kgk.gov.tr"))
        cagrilar = []
        eski = (titck.search, titck.get)
        sahte = lambda args: cagrilar.append(args) or {"results": []}   # noqa: E731
        server.sources.get("titck").search = server.sources.get("titck").get = sahte
        try:
            for args in ({"kurum": "titck"}, {"kurum": "titck", "tur": "genelge", "query": "2026/1"},
                         {"kurum": "titck", "params": {"tur": "genelge"}}):
                out = server.t_kurum_ara(args)
                self.assertEqual(out["error_code"], "SOURCE_REMOVED", args)
                self.assertEqual(out["source_url"], titck.BASE + titck.GENELGE)
                self.assertEqual(out["turler"], ["ruhsat_iptal", "kozmetik_guvensiz", "referans_fiyat"])
            for kimlik in ("genelge:abc", "titck:genelge:abc"):
                self.assertEqual(server.t_kurum_getir({"kurum": "titck", "id": kimlik})["error_code"], "SOURCE_REMOVED")
            self.assertEqual(cagrilar, [])
            server.t_kurum_ara({"kurum": "titck", "tur": "ruhsat_iptal", "query": "parasetamol"})
            server.t_kurum_getir({"kurum": "titck", "id": "ruhsat_iptal:2014/690"})
            self.assertEqual(len(cagrilar), 2)
        finally:
            server.sources.get("titck").search, server.sources.get("titck").get = eski
        kaynak = server.sources.get("titck")
        self.assertFalse(kaynak.crawlable)
        self.assertNotIn("genelge", kaynak.search_schema["properties"]["tur"]["enum"])
        self.assertNotIn("genelge", kaynak.label)

    def test_tam_metin_kaynaklari(self):
        self.assertIn("titck", server.TAM_METIN_KAYNAKLARI)
        self.assertIn("csgb_tsg", server.TAM_METIN_KAYNAKLARI)
        self.assertNotIn("kgk", server.TAM_METIN_KAYNAKLARI)

    def test_birlestir_hata_satirini_basta_tutar(self):
        out = {"uyari": "UYARI: veri çekilemedi, teyidiniz gerekli: https://a"}
        uc_dil.birlestir(out, bedk.KAPSAM)
        self.assertTrue(out["uyari"].startswith("UYARI: veri çekilemedi"))
        self.assertIn("seçtiği örnek kararlardır", out["uyari"])
        self.assertEqual([u["kod"] for u in out["uyarilar"]], ["B1"])
        self.assertEqual(uc_dil.birlestir({"a": 1}, {}), {"a": 1})


# --------------------------------------------------------------------------- #
# BEDK                                                                         #
# --------------------------------------------------------------------------- #
ADRES = ("https://bedk.adalet.gov.tr/SayfaDokuman/20260703201216909/Bilgi%20Edinme%20De%C4%9Ferlendirme%20Kurulu"
         "%20Kararlar%C4%B1%20I%C5%9F%C4%B1%C4%9F%C4%B1nda%20Bilgi%20Edinme%20Hakk%C4%B1%20Kanunu.pdf")


def kitap(ornek_sayisi=3):
    """Kitabın biçimi: kapak, içindekiler, sayfa başlığında madde adı, 29. maddeden sonra başlıksız sayfalar, Ek 1."""
    sayfalar = ["4. BASKI\nHAZİRAN  2026\n", "İÇİNDEKİLER\nÖNSÖZ\nKitabın amacı kurul kararlarını tanıtmaktır.\n"]
    satir = ["  Tanımlar (Madde 3) ", "", "12", "",
             "MADDE 3. Bu Kanunun uygulanmasında; " + "kurum ve kuruluş, bilgi ve belge kavramları açıklanır. " * 5]
    for i in range(1, ornek_sayisi + 1):
        satir.append("ÖRNEK %d" % i if i == 2 else "ÖRNEK %d (%02d/11/2024 tarihli ve 2024/%d sayılı karar)" % (i, i, 2000 + i))
        satir.append("Başvuru sahibinin talebi incelenmiş, bilgi ve belgenin verilmesine karar verilmiştir. Örnek %d." % i)
    sayfalar.append("\n".join(satir))
    sayfalar.append("40\nBİLGİ EDİNME HAKKININ KÖTÜYE KULLANILMASI\nMADDE 29. Bu Kanun kapsamındaki hakkın kullanımı.\n"
                    "ÖRNEK 1 (01.02.2023 tarihli ve 2023/15 sayılı karar)\nKurul başvurunun reddine karar vermiştir.\n")
    sayfalar.append("41\nEK-1\nYÜRÜRLÜKTEKİ İLKE KARARLARI\n01/06/2022 TARİH VE 2022/1 SAYILI İLKE\nKARARI\n"
                    "Kurul, sınav sorularına erişim konusunda ilke kararı almıştır.\nEK-2\nDİĞER\n")
    return sayfalar


class BedkTest(_Istemci):
    modul = bedk

    def test_kitap_bolunur_kunye_baski_ve_sayfayla(self):
        kayitlar = {k["ref"]: k for k in bedk.kitap_bol(kitap(), ADRES)}
        self.assertEqual(bedk.baski(kitap()), "4. baskı, Haziran 2026")
        k = kayitlar["bedk:2024/2001"]
        self.assertEqual(k["date"], "2024-11-01")
        self.assertEqual(k["citation"], "Bilgi Edinme Değerlendirme Kurulu, 01.11.2024 tarihli ve 2024/2001 sayılı karar "
                                        "(Bilgi Edinme Değerlendirme Kurulu Kararları Işığında Bilgi Edinme Hakkı Kanunu, "
                                        "4. baskı, Haziran 2026, s. 12)")
        self.assertTrue(k["url"].endswith("#page=3"))
        tarihsiz = [k for k in kayitlar.values() if k["ref"].startswith("bedk:m3:")]
        self.assertEqual(len(tarihsiz), 1)
        self.assertIn("kitapta tarih ve sayı verilmemiş", tarihsiz[0]["citation"])
        self.assertIn("Örnek 2", tarihsiz[0]["citation"])
        self.assertEqual(tarihsiz[0]["date"], "", "tarih tahmin edilmez")
        self.assertIn("bedk:madde:3", kayitlar)
        self.assertEqual(kayitlar["bedk:2023/15"]["meta"]["madde"], 29, "29. madde başlıksız sayfada da ayrılır")
        ilke = kayitlar["bedk:ilke:2022/1"]
        self.assertEqual(ilke["date"], "2022-06-01")
        self.assertNotIn("DİĞER", ilke["body"], "Ek 2 ilke kararına girmez")
        self.assertIn("bedk:kitap:20260703201216909", kayitlar)

    def test_kitap_adresi_ve_damga(self):
        sayfa = '<a href="/x/rehber.pdf">x</a><a href="%s">Kitap</a>' % ADRES[len(bedk.BASE):]
        self.assertEqual(bedk.kitap_adresi(sayfa), ADRES)
        self.assertEqual(bedk.damga(ADRES), "20260703201216909")
        self.assertEqual(bedk.kitap_adresi('<a href="https://baska.gov.tr/Bilgi Edinme Isiginda.pdf">'), "")

    def test_tarama_kitap_degismedikce_indirmez(self):
        sayfa = '<a href="%s">Kitap</a>' % ADRES[len(bedk.BASE):]
        sahte = self.istemci(lambda yol, p: sayfa if yol == bedk.KARARLAR else b"%PDF-1.7 kitap")
        eski = bedk.pdf_sayfalari
        bedk.pdf_sayfalari = lambda veri: kitap(22)
        self.addCleanup(setattr, bedk, "pdf_sayfalari", eski)
        idx = SahteIndeks()
        out = bedk.crawl(idx, log=lambda *_: None)
        self.assertEqual(out["ornek"], 23)
        self.assertEqual(idx.kayitlar[-1]["ref"], "bedk:kitap:20260703201216909")
        self.assertEqual(len(sahte.cagrilar), 2)
        sahte.cagrilar.clear()
        out = bedk.crawl(SahteIndeks({"bedk:kitap:20260703201216909"}), log=lambda *_: None)
        self.assertTrue(out["degismedi"])
        self.assertEqual(len(sahte.cagrilar), 1, "aynı baskı yeniden indirilmez")

    def test_az_ornekli_kitap_yapi_degisti_sayilir(self):
        sayfa = '<a href="%s">Kitap</a>' % ADRES[len(bedk.BASE):]
        self.istemci(lambda yol, p: sayfa if yol == bedk.KARARLAR else b"%PDF-1.7 kitap")
        eski = bedk.pdf_sayfalari
        bedk.pdf_sayfalari = lambda veri: kitap(3)
        self.addCleanup(setattr, bedk, "pdf_sayfalari", eski)
        idx = SahteIndeks()
        with self.assertRaises(ValueError):
            bedk.crawl(idx, log=lambda *_: None)
        self.assertEqual(idx.kayitlar, [], "yarım kitap indekse yazılmaz")

    def test_getir_indekste_yoksa_bulunamadi_ve_kapsam(self):
        out = bedk.get({"id": "bedk:2024/1"})
        self.assertEqual(out["error_code"], "NOT_FOUND")
        self.assertEqual([u["kod"] for u in out["uyarilar"]], ["B3", "B1"])
        self.uc_dilli_mi(out)


class BedkSunucuTest(unittest.TestCase):
    def setUp(self):
        self.dizin = tempfile.mkdtemp()
        self.eski = server._index
        server._index = retrieval.Index(os.path.join(self.dizin, "i.db"))

    def tearDown(self):
        server._index.db.close()
        server._index = self.eski
        shutil.rmtree(self.dizin, ignore_errors=True)

    def test_bos_indeks_bos_liste_degil_ve_kapsam_uyarisi(self):
        out = server.t_kurum_ara({"kurum": "bedk", "query": "sınav soruları"})
        self.assertEqual(out["error_code"], "INDEX_EMPTY")
        self.assertTrue(out["uyari"].startswith("UYARI: veri çekilemedi, teyidiniz gerekli: https://bedk.adalet.gov.tr"))
        self.assertIn("B1", [u["kod"] for u in out["uyarilar"]])
        self.assertIn("tam arşiv değildir", out["uyari"])
        self.assertIn("tam arxiv deyil", out["uyari_diller"]["az"].replace("arxivi", "arxiv"))

    def test_bos_indeks_iletisi_uc_dilde_ve_tekrarsiz(self):
        """T087 C2: BEDK'nin etiketi "ilke kararları" ile biter; ileti "kararları kararları" demez, üç dildedir."""
        out = server.t_kurum_ara({"kurum": "bedk", "query": "sınav soruları"})
        self.assertNotIn("kararları kararları", out["error"])
        self.assertIn("henüz kayıt yok", out["error"])
        self.assertEqual(set(out["error_diller"]), {"tr", "az", "en"})
        self.assertEqual(out["error_diller"]["tr"], out["error"])
        for dil in ("az", "en"):
            self.assertIn("BEDK", out["error_diller"][dil])
        self.assertEqual(out["uyarilar"][0]["kod"], "VERI_CEKILEMEDI")  # UYARI satırı önde, kapsam ardından
        self.assertTrue(out["uyari_diller"]["az"].startswith("XƏBƏRDARLIQ: məlumat əldə edilmədi"))
        self.assertTrue(out["uyari_diller"]["en"].startswith("WARNING: data could not be retrieved"))
        self.assertIn("https://bedk.adalet.gov.tr", out["uyari_diller"]["en"])

    def test_indeksteki_kayit_kapsam_uyarisiyla(self):
        for k in bedk.kitap_bol(kitap(), ADRES):
            server._index.upsert(dict(k, subject="bedk"))
        server._index.db.commit()
        server._index.reindex_fts()
        out = server.t_kurum_getir({"kurum": "bedk", "id": "bedk:2024/2001"})
        self.assertEqual(out["metin_kaynagi"], "yerel indeks")
        self.assertIn("2024/2001 sayılı karar", out["citation"])
        self.assertEqual([u["kod"] for u in out["uyarilar"]], ["B1"])
        self.assertTrue(out["uyari_diller"]["az"] and out["uyari_diller"]["en"])


class KapaliKaynakIndeksTest(unittest.TestCase):
    """A177: kapatılan kaynağın (A171 TİTCK genelgeleri) indekste kalan satırı semantik aramada görünmez, belge_getir
    kapatma cevabını (üç dil, resmî sayfa) verir; açık kaynağın satırı etkilenmez."""

    def setUp(self):
        self.dizin = tempfile.mkdtemp()
        self.eski = server._index
        server._index = retrieval.Index(os.path.join(self.dizin, "i.db"))
        for ref, kurum, baslik in (("titck:genelge:ilac-guvenlik-genelgesi", "titck", "İlaç güvenliği genelgesi"),
                                   ("rekabet:2026-1", "rekabet", "İlaç dağıtımı kurul kararı")):
            server._index.upsert({"ref": ref, "title": baslik, "body": baslik + " ilaç ruhsat genelge metni",
                                  "url": "https://ornek.gov.tr/" + kurum, "subject": kurum, "citation": baslik})
        server._index.db.commit()
        server._index.reindex_fts()

    def tearDown(self):
        server._index.db.close()
        server._index = self.eski
        shutil.rmtree(self.dizin, ignore_errors=True)

    def test_semantik_aramada_kapali_satir_yok(self):
        out = server.t_semantik_ara({"query": "ilaç genelge", "mode": "lexical"})
        refs = [r["ref"] for r in out["results"]]
        self.assertEqual(refs, ["rekabet:2026-1"])
        self.assertEqual(out["total"], 1)
        out = server.t_semantik_ara({"query": "ilaç genelge", "mode": "lexical", "kurum": "titck"})
        self.assertEqual(out["results"], [])

    def test_belge_getir_kapatma_cevabi(self):
        out = server.t_belge_getir({"ref": "titck:genelge:ilac-guvenlik-genelgesi"})
        self.assertEqual(out["error_code"], "SOURCE_REMOVED")
        self.assertEqual(set(out["error_diller"]), {"tr", "az", "en"})
        self.assertIn("titck.gov.tr", out["source_url"])
        self.assertEqual(server.t_belge_getir({"ref": "rekabet:2026-1"})["ref"], "rekabet:2026-1")


# --------------------------------------------------------------------------- #
# EPDK sicili                                                                  #
# --------------------------------------------------------------------------- #
class EpdkSicilTest(_Istemci):
    modul = epdk_sicil

    def test_govde_resmi_semadaki_alanlarla(self):
        b = epdk_sicil.govde("elektrik_uretim", {"query": "çınar enerji"})
        self.assertEqual(b, {"unvan": "ÇINAR ENERJİ", "lisansDurumu": epdk_sicil.DURUMLAR})
        b = epdk_sicil.govde("petrol_bayilik", {"lisans_no": "BAY/1", "durum": "onaylandı",
                                                "baslangic_from": "31.01.2024"})
        self.assertEqual(b, {"bayiLisansNo": "BAY/1", "lisansDurumu": ["ONAYLANDI"],
                             "lisansBaslangicTarihiMin": "2024-01-31T00:00:00Z"})
        self.assertEqual(epdk_sicil.govde("sarj_istasyonu", {"marka": "ZES"}), {"markaAdi": "ZES"})
        for tur, arg in (("sarj_istasyonu", {}), ("elektrik_uretim", {}), ("lpg_karayolu_araci", {}),
                         ("elektrik_uretim", {"query": "x", "durum": "aktif"}),
                         ("elektrik_uretim", {"baslangic_from": "dün"})):
            with self.assertRaises(ValueError, msg=(tur, arg)):
                epdk_sicil.govde(tur, arg)

    def test_arama_sicil_kaydi_vergi_no_gostermez(self):
        veri = {"statusCode": 200, "columnNames": ["lisansNo", "unvan", "vergiNo", "lisansDurumu", "lisansBaslangicTarihi"],
                "numRows": 1, "data": [{"lisansNo": "ŞH/11699-1/00117", "unvan": "ÖRNEK ŞARJ A.Ş.",
                                        "vergiNo": "1234567890", "lisansDurumu": "ONAYLANDI",
                                        "lisansBaslangicTarihi": "2024-01-31T00:00:00"}]}
        sahte = self.istemci(lambda yol, govde: json.dumps(veri))
        out = epdk_sicil.search({"tur": "sarj_agi_isletmeci", "query": "örnek"})
        self.assertEqual(sahte.cagrilar[0][0], "/sarjAgiIsletmeciLisansiSorgula/")
        self.assertEqual(json.loads(sahte.cagrilar[0][2].decode("utf-8"))["unvan"], "ÖRNEK")
        r = out["results"][0]
        self.assertNotIn("vergiNo", r)
        self.assertNotIn("vergiNo", out["kolonlar"])
        self.assertEqual(r["id"], "sarj_agi_isletmeci:ŞH/11699-1/00117")
        self.assertEqual(r["lisansBaslangicTarihi"], "31.01.2024")
        self.assertTrue(r["citation"].startswith("EPDK Şarj Ağı İşletmeci Lisansı sicil kaydı, ŞH/11699-1/00117, "
                                                 "ÖRNEK ŞARJ A.Ş., durum ONAYLANDI (EPDK web servisi, sorgu tarihi "))
        self.assertEqual([u["kod"] for u in out["uyarilar"]], ["S1"])
        self.assertIn("kurul kararı değildir", out["uyari"])
        self.uc_dilli_mi(out)

    def test_cok_satirda_daraltma_uyarisi(self):
        veri = {"data": [{"lisansNo": "L/%d" % i, "unvan": "A"} for i in range(epdk_sicil.EN_COK_SATIR)]}
        self.istemci(lambda yol, govde: json.dumps(veri))
        out = epdk_sicil.search({"tur": "elektrik_uretim", "query": "a"})
        self.assertEqual([u["kod"] for u in out["uyarilar"]], ["S1", "S3"])
        self.assertEqual(len(out["results"]), 20)

    def test_erisilemez_ve_gecersiz(self):
        self.istemci(_hata(503))
        self.erisilemez_mi(epdk_sicil.search({"tur": "elektrik_uretim", "query": "a"}))
        self.istemci(_hata(400, json.dumps({"hata": "lisansDurumu zorunlu"}).encode("utf-8")))
        self.assertEqual(epdk_sicil.search({"tur": "elektrik_uretim", "query": "a"})["error_code"], "INVALID_ARGUMENT")
        self.assertEqual(epdk_sicil.search({"tur": "yok"})["error_code"], "INVALID_ARGUMENT")
        self.istemci(lambda yol, govde: "<html>bakım</html>")
        self.assertEqual(epdk_sicil.search({"tur": "elektrik_uretim", "query": "a"})["error_code"], "UPSTREAM_FORMAT")


# --------------------------------------------------------------------------- #
# TİTCK                                                                        #
# --------------------------------------------------------------------------- #
def xlsx_yap(sayfalar):
    """``{ad: satırlar}`` → XLSX baytları (satır içi metin hücreleri; sayılar sayı hücresi)."""
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        kitap_xml, rels = [], []
        for i, (ad, satirlar) in enumerate(sayfalar.items(), start=1):
            kitap_xml.append('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (ad, i, i))
            rels.append('<Relationship Id="rId%d" Type="%s/worksheet" Target="worksheets/sheet%d.xml"/>' % (i, rns, i))
            xml = []
            for r, satir in enumerate(satirlar, start=1):
                hucre = []
                for c, deger in enumerate(satir):
                    ref = "%s%d" % (chr(65 + c), r)
                    if isinstance(deger, (int, float)):
                        hucre.append('<c r="%s"><v>%s</v></c>' % (ref, deger))
                    else:
                        hucre.append('<c r="%s" t="inlineStr"><is><t>%s</t></is></c>' % (ref, deger))
                xml.append('<row r="%d">%s</row>' % (r, "".join(hucre)))
            z.writestr("xl/worksheets/sheet%d.xml" % i,
                       '<worksheet xmlns="%s"><sheetData>%s</sheetData></worksheet>' % (ns, "".join(xml)))
        z.writestr("xl/workbook.xml", '<workbook xmlns="%s" xmlns:r="%s"><sheets>%s</sheets></workbook>'
                   % (ns, rns, "".join(kitap_xml)))
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/'
                   '2006/relationships">%s</Relationships>' % "".join(rels))
    return b.getvalue()


RUHSAT = xlsx_yap({
    "2026": [["Ruhsat İptal Listesi"],
             ["İLAÇ ADI", "ETKİN MADDE", "RUHSAT SAHİBİ", "RUHSAT TARİHİ", "RUHSAT NO", "MAKAM OLURU TARİHİ",
              "MAKAM OLURU SAYISI", "BARKOD"],
             ["ÖRNEK 500 MG TABLET", "PARASETAMOL", "ÖRNEK İLAÇ A.Ş.", 41640, "2014/690", 46356, "E.123", "8699 1234"]],
    "2017": [["İLAÇ ADI", "ETKİN MADDE", "RUHSAT SAHİBİ", "RUHSAT TARİHİ", "RUHSAT NO", "MAKAM OLURU TARİH/NO"],
             ["ESKİ ŞURUP", "İBUPROFEN", "ESKİ İLAÇ LTD.", 38000, "2004/12", "07.02.2017 / E.415"]]})
FIYAT = xlsx_yap({"Liste": [["İLAÇ ADI", "FİRMA ADI", "GKF (EURO)"], ["ÖRNEK 500 MG TABLET", "ÖRNEK İLAÇ A.Ş.", "1,23"]]})
GENELGE_SAYFASI = ('<div class="v2-single-body"><p>Bu genelge biyosidal ürünlerin ruhsatlandırılmasına ilişkindir.</p>'
                   '<!-- son --></div><div class="v2-attachments-card"><a href="https://www.titck.gov.tr/storage/'
                   'Archive/2026/legislation/2026 1 Genelge.pdf">Genelge</a></div><footer></footer>')


class TitckTest(_Istemci):
    modul = titck
    onbellekler = ("_ONBELLEK",)

    def yanit(self, yol, params=None):
        if yol == "/dinamikmodul/76" or yol == "/dinamikmodul/100":
            return ornek("titck_ruhsat.html")
        if yol == "/dinamikmodul/113":
            return ornek("titck_kozmetik.html")
        if yol == titck.GENELGE:
            return ornek("titck_genelge.html")
        if yol.endswith(".xlsx"):
            return FIYAT if self.fiyat else RUHSAT
        if "/mevzuat/" in yol:
            return GENELGE_SAYFASI
        if yol.endswith(".pdf"):
            return b"%PDF-1.7 genelge"
        raise AssertionError(yol)

    def setUp(self):
        super().setUp()
        self.fiyat = False

    def test_xlsx_okuyucu(self):
        ad, satirlar = xlsx.sayfalar(RUHSAT)[0]
        self.assertEqual(ad, "2026")
        self.assertEqual(satirlar[2][4], "2014/690")
        self.assertEqual(xlsx.tarih("46356"), "30.11.2026")
        self.assertEqual(xlsx.tarih("2014/690"), "2014/690")
        with self.assertRaises(xlsx.XlsxHatasi):
            xlsx.sayfalar(b"zip degil")
        # A zip whose workbook part is not XML: the caller must still get XlsxHatasi (its UYARI line).
        tampon = io.BytesIO()
        with zipfile.ZipFile(tampon, "w") as z:
            z.writestr("xl/workbook.xml", "<workbook><sheets>")
        with self.assertRaises(xlsx.XlsxHatasi):
            xlsx.sayfalar(tampon.getvalue())

    def test_ruhsat_iptal_listesi_iki_baslik_bicimi(self):
        kayitlar = titck.ruhsat_iptalleri(RUHSAT)
        self.assertEqual(len(kayitlar), 2)
        yeni, eski = kayitlar
        self.assertEqual((yeni["ruhsat_no"], yeni["makam_oluru_tarihi"], yeni["makam_oluru_sayi"], yeni["liste_yili"]),
                         ("2014/690", "30.11.2026", "E.123", "2026"))
        self.assertEqual(yeni["ruhsat_tarihi"], "01.01.2014")
        self.assertEqual(eski["makam_oluru_sayi"], "07.02.2017 / E.415", "2017 sayfasında tarih ve sayı tek hücre")

    def test_ruhsat_aramasi_sicil_uyarisi_ve_liste_tarihiyle(self):
        sahte = self.istemci(self.yanit)
        out = titck.search({"tur": "ruhsat_iptal", "query": "parasetamol"})
        self.assertEqual(out["total"], 1)
        r = out["results"][0]
        self.assertEqual(r["id"], "ruhsat_iptal:2014/690")
        self.assertEqual(out["liste_tarihi"], "30.11.2026")
        self.assertEqual(r["citation"], "Türkiye İlaç ve Tıbbi Cihaz Kurumu, Ruhsat İptal Listesi (ÖRNEK 500 MG TABLET, "
                                        "ruhsat no 2014/690, makam oluru 30.11.2026, E.123, liste tarihi 30.11.2026)")
        self.assertEqual([u["kod"] for u in out["uyarilar"]], ["T1"])
        self.uc_dilli_mi(out)
        istek = len(sahte.cagrilar)
        titck.search({"tur": "ruhsat_iptal", "query": "ibuprofen"})
        self.assertEqual(len(sahte.cagrilar), istek, "liste altı saat önbellekte")
        self.assertEqual(titck.get({"id": "ruhsat_iptal:2014/690"})["kayitlar"][0]["etkin_madde"], "PARASETAMOL")
        self.assertEqual(titck.search({"tur": "ruhsat_iptal"})["error_code"], "INVALID_ARGUMENT")

    def test_referans_fiyat_liste_tarihi_uyarisi(self):
        self.fiyat = True
        self.istemci(self.yanit)
        out = titck.search({"tur": "referans_fiyat", "query": "örnek"})
        self.assertEqual(out["results"][0]["gkf_euro"], "1,23")
        self.assertEqual([u["kod"] for u in out["uyarilar"]], ["T1", "T3"])
        self.assertIn("30.11.2026", out["uyari"])

    def test_kozmetik_guvensiz_urun(self):
        self.istemci(self.yanit)
        out = titck.search({"tur": "kozmetik_guvensiz", "query": "acne"})
        self.assertEqual(out["total"], 1)
        self.assertIn("İNNOHEALTH", out["results"][0]["firma"])
        self.assertEqual(out["results"][0]["tarih"], "01.10.2026")

    def test_genelge_aramasi_ve_metni(self):
        self.istemci(self.yanit)
        self.pdf_metni("GENELGE 2026/1\n" + "Biyosidal ürünlerin ruhsatlandırılması. " * 10)
        out = titck.search({"tur": "genelge"})
        self.assertEqual(out["total"], 2)
        ilk = out["results"][0]
        self.assertEqual((ilk["tarih"], ilk["sayi"]), ("11.11.2026", "2026/1"))
        self.assertEqual([u["kod"] for u in out["uyarilar"]], ["T4"])
        metin = titck.get({"id": ilk["id"]})
        self.assertIn("ruhsatlandırılmasına ilişkindir", metin["text"])
        self.assertIn("GENELGE 2026/1", metin["text"])
        self.assertEqual(len(metin["ekler"]), 1)
        self.assertIn("2026%201%20Genelge.pdf", metin["ekler"][0])
        self.assertEqual(titck.search({"tur": "genelge", "year": 2025})["total"], 0)

    def test_taranmis_ekli_genelge_soylenir_indekslenmez(self):
        """07.12 canlı duman: 2026/1 genelgesinin eki taranmış görüntü; metin yalnız sayfanın tek satırı."""
        self.istemci(self.yanit)
        self.pdf_metni("", 1)
        ilk = titck.search({"tur": "genelge"})["results"][0]
        metin = titck.get({"id": ilk["id"]})
        self.assertEqual(len(metin["taranmis_ekler"]), 1)
        self.assertEqual([u["kod"] for u in metin["uyarilar"]], ["T4", "T5"])
        self.assertIn(metin["taranmis_ekler"][0], metin["uyari_diller"]["az"])
        self.assertIn("OCR", metin["uyari"])
        idx = SahteIndeks()
        out = titck.crawl(idx, limit=5, log=lambda *_: None)
        self.assertEqual(out["indexed"], 0, "tek satırlık sayfa notu genelge diye indekslenmez")

    def test_genelge_taramasi_yalniz_yeni(self):
        self.istemci(self.yanit)
        self.pdf_metni("Genelge metni. " * 20)
        liste = titck.genelgeler(ornek("titck_genelge.html"))
        idx = SahteIndeks({"titck:" + liste[1]["id"]})
        out = titck.crawl(idx, limit=5, log=lambda *_: None)
        self.assertEqual(out["indexed"], 1)
        k = idx.kayitlar[0]
        self.assertEqual(k["ref"], "titck:" + liste[0]["id"])
        self.assertEqual((k["date"], k["status"], k["meta"]["sayi"]), ("2026-11-11", "genelge", "2026/1"))

    def test_erisilemez_bos_liste_degil(self):
        self.istemci(_hata(503))
        self.erisilemez_mi(titck.search({"tur": "genelge"}))
        self.assertEqual(titck.search({"tur": "ilac_fiyat"})["error_code"], "INVALID_ARGUMENT")


# --------------------------------------------------------------------------- #
# KGK                                                                          #
# --------------------------------------------------------------------------- #
ALT_SAYFA = ('<div class="v2-page-title">Ücretlere İlişkin Kurul Kararları</div><div class="v2-page-content">'
             '<p>Bağımsız denetim ücret tarifesine ilişkin Kurul kararı metni burada yayımlanır.</p></div>'
             '<div data-role="footer"></div>')


class KgkTest(_Istemci):
    modul = kgk
    onbellekler = ("_ONBELLEK",)

    def yanit(self, yol, params=None):
        if yol == kgk.GIRIS:
            return ornek("kgk_giris.html")
        if "resmigazete" in yol:
            raise AssertionError("KGK istemcisi Resmî Gazete'ye gitmez")
        if "/11750/" in yol:
            return ornek("kgk_gozetim.html")
        if "/6695/" in yol or "/5290/" in yol:
            return ornek("kgk_diger.html")
        if "/6694/" in yol:
            return '<div class="v2-page-content"></div><div data-role="footer"></div>'
        if "/DynamicContentDetail/" in yol:
            return ALT_SAYFA
        if yol.endswith(".pdf"):
            return b"%PDF-1.7 karar"
        raise AssertionError(yol)

    def test_sayfa_kartlari_ve_resmi_gazete_tarihi(self):
        s = kgk.sayfa_coz(ornek("kgk_gozetim.html"))
        self.assertEqual(s["baslik"], "Gözetim")
        self.assertEqual(len(s["kartlar"]), 10)
        rg = [kgk.kayit(k, "Gözetim") for k in s["kartlar"] if k["bicim"] == "resmi_gazete"]
        self.assertEqual([k["resmi_gazete_tarihi"] for k in rg], ["17.10.2025", "04.10.2025", "27.03.2025"])
        self.assertEqual(rg[0]["tarih"], "11.10.2025")
        self.assertTrue(rg[0]["citation"].endswith("Resmî Gazete 17.10.2025"))
        self.assertEqual(kgk.bicim("https://www.kgk.gov.tr/Portalv2Uploads/a.pdf"), "pdf")
        self.assertEqual(kgk.bicim("https://www.kgk.gov.tr/DynamicContentDetail/6702/x"), "sayfa")
        self.assertEqual(kgk.bicim("https://ornek.com/a.pdf"), "")

    def test_arama_agac_bir_alt_duzey_ve_kapsam_uyarisi(self):
        sahte = self.istemci(self.yanit)
        out = kgk.search({"query": "konkordato"})
        self.assertEqual(out["total"], 3)
        self.assertEqual(out["gruplar"], ["Standartlar", "Eğitim ve Yetkilendirme", "Gözetim", "Diğer"])
        self.assertEqual([u["kod"] for u in out["uyarilar"]], ["K1"])
        self.uc_dilli_mi(out)
        ucret = kgk.search({"query": "ücret tarifesi"})
        self.assertEqual(ucret["total"], 0, "alt sayfanın metni değil kartları aranır")
        alt = kgk.search({"query": "ücretlere"})
        self.assertEqual(alt["results"][0]["bicim"], "sayfa")
        self.assertLessEqual(len(sahte.cagrilar), 1 + 4 + kgk.EN_COK_ALT_SAYFA)
        self.assertEqual(kgk.search({"query": "konkordato", "year": 2020})["total"], 1)

    def test_resmi_gazete_karari_yonlendirilir(self):
        sahte = self.istemci(self.yanit)
        out = kgk.get({"id": "https://www.resmigazete.gov.tr/eskiler/2025/10/20251017-9.pdf"})
        self.assertEqual(out["sonraki_adim"]["arac"], "resmi_gazete_getir")
        self.assertEqual(out["resmi_gazete_tarihi"], "17.10.2025")
        self.assertEqual([u["kod"] for u in out["uyarilar"]], ["K3"])
        self.assertEqual(out["citation"], "Kamu Gözetimi, Muhasebe ve Denetim Standartları Kurumu, Kurul kararı, "
                                          "Resmî Gazete 17.10.2025")
        self.assertEqual(sahte.cagrilar, [])

    def test_getir_agaci_dolasmaz(self):
        """07.12 canlı duman: soğuk önbellekte PDF getirmek tek istektir; başlık ve künye aramadan sonra gelir."""
        sahte = self.istemci(self.yanit)
        self.pdf_metni("KURUL KARARI\n" + "Rotasyon hükümlerinin uygulanması. " * 10)
        adres = "https://www.kgk.gov.tr/Portalv2Uploads/files/Duyurular/v2/Rotasyon.pdf"
        soguk = kgk.get({"id": adres})
        self.assertEqual(len(sahte.cagrilar), 1)
        self.assertTrue(soguk["citation"].startswith("Kamu Gözetimi"))
        rg = kgk.search({"query": "konkordato"})["results"]
        rg = next(r for r in rg if r["bicim"] == "resmi_gazete")
        once = len(sahte.cagrilar)
        out = kgk.get({"id": rg["id"]})
        self.assertEqual(len(sahte.cagrilar), once)
        self.assertEqual(out["title"], rg["baslik"])
        self.assertEqual(out["citation"], rg["citation"])

    def test_kgk_pdf_ve_alt_sayfa_getirilir(self):
        self.istemci(self.yanit)
        self.pdf_metni("KURUL KARARI\n" + "Rotasyon hükümlerinin uygulanması. " * 10)
        adres = kgk.search({"query": "rotasyon"})["results"][0]["id"]
        out = kgk.get({"id": adres})
        self.assertIn("Rotasyon hükümlerinin", out["text"])
        self.assertEqual(out["date"], "18.12.2024")
        self.assertTrue(out["citation"].startswith("Kamu Gözetimi, Muhasebe ve Denetim Standartları Kurumu, Rotasyon"))
        alt = kgk.get({"id": "https://www.kgk.gov.tr/DynamicContentDetail/6702/U%CC%88cretlere"})
        self.assertIn("ücret tarifesine", alt["text"])
        self.assertEqual(alt["title"], "Ücretlere İlişkin Kurul Kararları")
        self.assertEqual(kgk.get({"id": "https://baska.example.com/a.pdf"})["error_code"], "INVALID_ARGUMENT")

    def test_erisilemez_bos_liste_degil(self):
        self.istemci(_hata(503))
        self.erisilemez_mi(kgk.search({"query": "konkordato"}))


# --------------------------------------------------------------------------- #
# ÇSGB                                                                         #
# --------------------------------------------------------------------------- #
GORUS = ("T.C.\nÇALIŞMA VE SOSYAL GÜVENLİK BAKANLIĞI\nÇalışma Genel Müdürlüğü\n\nSayı : E-12345678-010.06-99999999 "
         "06.05.2026\nKonu : Koruma ve Güvenlik Görevlilerinin\nEk Ödemesi\n\nİLGİ: 12.03.2026 tarihli yazı.\n"
         + "Toplu sözleşme hükmünün uygulanmasına ilişkin görüşümüz aşağıdadır. " * 5)


class CsgbTest(_Istemci):
    modul = csgb_tsg
    onbellekler = ("_ONBELLEK",)

    def yanit(self, yol, params=None):
        if yol == csgb_tsg.LISTE:
            return ornek("csgb_tsg.html")
        if yol.endswith(".pdf"):
            return b"%PDF-1.7 gorus"
        raise AssertionError(yol)

    def test_liste_ve_arama(self):
        self.istemci(self.yanit)
        out = csgb_tsg.search({"query": "uzman yardımcıları"})
        self.assertEqual([r["id"] for r in out["results"]], ["v3teilab"])
        self.assertEqual(out["results"][0]["citation"].split(", ")[:2],
                         ["Çalışma ve Sosyal Güvenlik Bakanlığı Çalışma Genel Müdürlüğü", "toplu sözleşme görüşü"])
        self.assertEqual([u["kod"] for u in out["uyarilar"]], ["C1"])
        self.assertIn("idari görüş", out["uyari"])
        self.uc_dilli_mi(out)
        self.assertEqual(csgb_tsg.search({})["total"], 3)

    def test_belge_alanlari_yalniz_yazinin_basindan(self):
        a = csgb_tsg.belge_alanlari(GORUS)
        self.assertEqual(a, {"sayi": "E-12345678-010.06-99999999", "konu_satiri": "Koruma ve Güvenlik Görevlilerinin Ek "
                                                                                  "Ödemesi", "tarih": "06.05.2026"})
        self.assertEqual(csgb_tsg.belge_alanlari("İlgi: 12.03.2026 tarihli yazı")["tarih"], "", "ilgi tarihi alınmaz")

    def test_getir_kunye_pdften(self):
        self.istemci(self.yanit)
        self.pdf_metni(GORUS)
        out = csgb_tsg.get({"id": "csgb_tsg:njndczc2"})
        self.assertEqual((out["date"], out["sayi"]), ("06.05.2026", "E-12345678-010.06-99999999"))
        self.assertEqual(out["citation"], "Çalışma ve Sosyal Güvenlik Bakanlığı Çalışma Genel Müdürlüğü, 06.05.2026 "
                                          "tarihli ve E-12345678-010.06-99999999 sayılı görüş yazısı, Konu: Koruma ve "
                                          "Güvenlik Görevlilerinin Ek Ödemesi")
        self.assertEqual([u["kod"] for u in out["uyarilar"]], ["C1"])
        self.assertEqual(csgb_tsg.get({"id": "yokyok12"})["error_code"], "NOT_FOUND")
        self.assertEqual(csgb_tsg.get({"id": "../x"})["error_code"], "INVALID_ARGUMENT")

    def test_basliksiz_yayimlanan_gorus_tarih_uydurmaz(self):
        """07.12 canlı duman: Bakanlık görüşleri çoğunlukla sayı ve tarih satırı olmadan yayımlıyor."""
        self.istemci(self.yanit)
        govde = ("Mühendislik öğrenimine sahip teknik şeflerin ilave ek ödemeden faydalanabileceği hk.\n\n"
                 "… Genel Müdürlüğünün 12.03.2026 tarihli yazısı ile ... " + "değerlendirilmiştir. " * 20)
        self.pdf_metni(govde)
        out = csgb_tsg.get({"id": "v3teilab"})
        self.assertEqual((out["date"], out["sayi"]), ("", ""), "gövdedeki ilgi tarihi yazının tarihi sayılmaz")
        self.assertEqual([u["kod"] for u in out["uyarilar"]], ["C1", "C3"])
        self.assertIn("tahmin edilmez", out["uyari"])
        self.assertTrue(out["citation"].startswith("Çalışma ve Sosyal Güvenlik Bakanlığı Çalışma Genel Müdürlüğü, "
                                                   "toplu sözleşme görüşü, Konu: "), out["citation"])

    def test_tarama_ref_canli_kimlikle_kenetli(self):
        self.istemci(self.yanit)
        self.pdf_metni(GORUS)
        idx = SahteIndeks({"csgb_tsg:njndczc2"})
        out = csgb_tsg.crawl(idx, limit=10, log=lambda *_: None)
        self.assertEqual(out, {"indexed": 2, "okunamayan": 0, "listede": 3})
        self.assertEqual([k["ref"] for k in idx.kayitlar], ["csgb_tsg:v3teilab", "csgb_tsg:v00lwbk3"])
        self.assertEqual(idx.kayitlar[0]["date"], "2026-05-06")

    def test_erisilemez_bos_liste_degil(self):
        self.istemci(_hata(429))
        self.erisilemez_mi(csgb_tsg.search({"query": "ek ödeme"}), kod="UPSTREAM_RATE_LIMIT")


if __name__ == "__main__":
    unittest.main()
