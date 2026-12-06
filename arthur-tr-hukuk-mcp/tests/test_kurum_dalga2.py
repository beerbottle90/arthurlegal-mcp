"""Kurum kararları dalga 2 (T062): YSK, Kamu Görevlileri Etik Kurulu, HSK, AİHM çevirileri, TBMM, İBK dizini.

Ağ yok. Adaptörlerin istemcisi sahte bir istemciyle değiştirilir; sayfalar ``fixtures/dalga2`` altında, 05.12.2026'da
okunan canlı sayfalardan kısaltılmıştır. Kurum cevap vermezse araç boş liste değil ``error_code`` ve ``unavailable``
döner; künye yalnız kaynağın kendi alanlarından kurulur; TBMM sonuçları Resmî Gazete durumunu taşır.

    python -m unittest discover -s tests -p "test_kurum_dalga2.py"
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import shutil
import ssl
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import crawl  # noqa: E402
import ek_tarama  # noqa: E402
import net  # noqa: E402
import retrieval  # noqa: E402
import server  # noqa: E402
from mcpcore import McpError  # noqa: E402
from sources import aihm_ceviri, etik_kurulu, hsk, ibk, kurum_ortak, resmi_gazete, tbmm, ysk  # noqa: E402

FIX = os.path.join(HERE, "fixtures", "dalga2")


def ornek(ad: str) -> str:
    with open(os.path.join(FIX, ad), encoding="utf-8") as h:
        return h.read()


class SahteHttp:
    """net.Http'nin adaptörlerin kullandığı yöntemleri. ``yanit(yol, params)`` cevabı verir ya da HttpError fırlatır."""

    def __init__(self, yanit):
        self.yanit = yanit
        self.cagrilar = []

    def _cevap(self, yol, params=None):
        self.cagrilar.append((yol, params))
        return self.yanit(yol, params)

    def get_text(self, path, params=None, headers=None, timeout=None):
        v = self._cevap(path, params)
        return v.decode("utf-8") if isinstance(v, bytes) else v

    def get(self, path, params=None, headers=None, timeout=None):
        v = self._cevap(path, params)
        return (v if isinstance(v, bytes) else v.encode("utf-8")), {}, "https://ornek" + path

    def get_json(self, path, params=None, headers=None, timeout=None):
        return json.loads(self.get_text(path, params))


def _hata(durum):
    def yanit(*_a):
        raise net.HttpError(durum, "https://kurum.gov.tr/x", b"")
    return yanit


class _Istemci(unittest.TestCase):
    modul = None
    onbellekler = ()

    def setUp(self):
        for ad in self.onbellekler:
            getattr(self.modul, ad).temizle()
            self.addCleanup(getattr(self.modul, ad).temizle)

    def istemci(self, yanit):
        sahte = SahteHttp(yanit)
        eski = self.modul._http
        self.modul._http = sahte
        self.addCleanup(setattr, self.modul, "_http", eski)
        return sahte

    def pdf_metni(self, metin, sayfa=3):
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
        self.assertTrue(out["uyari"].startswith("UYARI: veri çekilemedi, teyidiniz gerekli: https://"))


class SahteIndeks:
    def __init__(self, var=()):
        self.var = set(var)
        self.kayitlar = []

    def exists(self, ref):
        return ref in self.var

    def upsert(self, doc):
        self.kayitlar.append(doc)


# --------------------------------------------------------------------------- #
# Ortak                                                                        #
# --------------------------------------------------------------------------- #
class NazikErisimTest(unittest.TestCase):
    ALANLAR = {ysk: "www.ysk.gov.tr", etik_kurulu: "www.etik.gov.tr", hsk: "www.hsk.gov.tr",
               aihm_ceviri: "inhak.adalet.gov.tr", tbmm: "cdn.tbmm.gov.tr", ibk: "www.resmigazete.gov.tr"}

    def test_kaynak_basina_iki_saniyede_bir_istek_acik_ad_ve_alan_listesi(self):
        for m, alan in self.ALANLAR.items():
            h = m._http
            self.assertEqual(h.headers["User-Agent"], net.ACIK_UA, m.__name__)
            self.assertEqual(h.bucket.capacity, 1, m.__name__)
            self.assertLessEqual(h.bucket.refill_per_s, 0.5, m.__name__)
            self.assertTrue(h.allowed_domains, m.__name__)
            self.assertTrue(h.allowed("https://%s/x" % alan), m.__name__)
            self.assertFalse(h.allowed("https://baska.example.com/x"), m.__name__)

    def test_etik_ara_sertifikasi_sabit_ve_parmak_izi_dogru(self):
        der = ssl.PEM_cert_to_DER_cert(etik_kurulu._GEOTRUST_G5_2022_CA1)
        self.assertEqual(hashlib.sha256(der).hexdigest().upper(),
                         "0030C68C53FC05237FCC7AB6017D81FEBBA06315526C57F7E72907C87B982B61")
        self.assertIsNotNone(etik_kurulu._http.ssl_context)

    def test_liste_tara_yalniz_yeni_ve_sinirli(self):
        idx = SahteIndeks(var={"k:1"})
        adaylar = [{"ref": "k:%d" % i} for i in range(1, 6)]
        out = kurum_ortak.liste_tara(idx, "k", adaylar, lambda a: {"ref": a["ref"]}, 2, lambda m: None)
        self.assertEqual([d["ref"] for d in idx.kayitlar], ["k:2", "k:3"])
        self.assertEqual(out, {"indexed": 2, "okunamayan": 0, "listede": 5})

    def test_liste_suz_turkce_harf(self):
        kayit = [{"a": "İSTANBUL Seçim kurulu"}, {"a": "Ankara"}]
        self.assertEqual(kurum_ortak.liste_suz(kayit, "istanbul seçim", ("a",)), [kayit[0]])


# --------------------------------------------------------------------------- #
# YSK                                                                          #
# --------------------------------------------------------------------------- #
class YskTest(_Istemci):
    modul = ysk
    onbellekler = ("_kararlar", "_ilkeler")

    def liste(self):
        def yanit(yol, _p):
            if yol == ysk.KARARLAR:
                return ornek("ysk_kararlar.json")
            if yol == ysk.ILKELER:
                return ornek("ysk_ilkeler.json")
            if yol.endswith(".pdf"):
                return b"%PDF-1.7 sahte"
            raise AssertionError(yol)
        return self.istemci(yanit)

    def test_kunye_kaynak_alanlarindan_ve_captcha_aramasina_gidilmez(self):
        sahte = self.liste()
        out = ysk.search({"tur": "karar", "karar_no": "461"})
        self.assertEqual(out["total"], 1)
        ilk = out["results"][0]
        self.assertEqual(ilk["citation"], "Yüksek Seçim Kurulu, 22.10.2026 tarihli ve 2026/461 sayılı karar")
        self.assertEqual(ilk["source_url"], "https://www.ysk.gov.tr/doc/karar/dosya/58015870/2026-461.pdf")
        self.assertIn("CAPTCHA", out["note"])
        self.assertFalse([y for y, _ in sahte.cagrilar if "yskPortal" in y or "Captcha" in y or "kararArama" in y])

    def test_ilke_ozette_arama(self):
        self.liste()
        out = ysk.search({"tur": "ilke", "query": "meslek kuruluşu ertelenmesi"})
        self.assertEqual(out["results"][0]["id"], "ilke:3149")
        self.assertEqual(out["results"][0]["citation"], "Yüksek Seçim Kurulu, 06.12.2008 tarihli ve 317 sayılı ilke kararı")

    def test_getir_pdf(self):
        self.liste()
        self.pdf_metni("YÜKSEK SEÇİM KURULU KARARI\nKarar No: 2026/461\n" + "İtiraz incelendi, ığş. " * 20)
        out = ysk.get({"id": "karar:58015870"})
        self.assertEqual(out["citation"], "Yüksek Seçim Kurulu, 22.10.2026 tarihli ve 2026/461 sayılı karar")
        self.assertIn("İtiraz incelendi", out["text"])
        self.assertEqual(ysk.get({"id": "karar:1"})["error_code"], "NOT_FOUND")
        self.assertEqual(ysk.get({"id": "x"})["error_code"], "INVALID_ARGUMENT")

    def test_erisilemez_ve_yapi_degisti(self):
        self.istemci(_hata(503))
        self.erisilemez_mi(ysk.search({"query": "itiraz"}))
        ysk._kararlar.temizle()
        ysk._ilkeler.temizle()
        self.istemci(lambda *a: "<html>bakım</html>")
        self.assertEqual(ysk.search({"query": "x"})["error_code"], "UPSTREAM_FORMAT")

    def test_tarama_ilke_ozetten_karar_pdften(self):
        self.liste()
        self.pdf_metni("Karar metni " * 40)
        idx = SahteIndeks(var={"ysk:karar:58015870"})
        out = ysk.crawl(idx, limit=1, log=lambda m: None)
        refler = [d["ref"] for d in idx.kayitlar]
        self.assertIn("ysk:ilke:3149", refler)
        self.assertNotIn("ysk:karar:58015870", refler)            # yalnız yeni
        self.assertEqual(sum(1 for r in refler if r.startswith("ysk:karar:")), 1)   # sınır
        self.assertEqual(out["ilke_yeni"], 2)


# --------------------------------------------------------------------------- #
# Etik Kurulu                                                                  #
# --------------------------------------------------------------------------- #
class EtikTest(_Istemci):
    modul = etik_kurulu
    onbellekler = ("_liste",)

    def liste(self):
        def yanit(yol, _p):
            if yol == etik_kurulu.IHLAL:
                return ornek("etik_ihlal.html")
            if yol == etik_kurulu.ILKE:
                return ornek("etik_ilke.html")
            return b"%PDF-1.7 sahte"
        return self.istemci(yanit)

    def test_kapsam_uyarisi_ve_kunye(self):
        self.liste()
        out = etik_kurulu.search({"query": "mobbing"})
        self.assertIn("tam arşiv değil", out["kapsam"])
        self.assertEqual(out["results"][0]["citation"], "Kamu Görevlileri Etik Kurulu, 2025/44 sayılı karar")
        ilke = etik_kurulu.search({"tur": "ilke", "query": "yapay zeka"})
        self.assertEqual(ilke["results"][0]["citation"], "Kamu Görevlileri Etik Kurulu, 2024/108 sayılı ilke kararı")

    def test_numarada_bosluk_olan_kart_kacmaz(self):
        no = [k["karar_no"] for k in etik_kurulu.ihlaller(ornek("etik_ihlal.html"))]
        self.assertIn("2024/130", no)

    def test_taranmis_pdf_kunyeyle_bildirilir(self):
        self.liste()
        self.pdf_metni("", 2)
        out = etik_kurulu.get({"id": "ilke:2024/108"})
        self.assertEqual(out["error_code"], "SCANNED_PDF")
        self.assertEqual(out["citation"], "Kamu Görevlileri Etik Kurulu, 2024/108 sayılı ilke kararı")

    def test_erisilemez(self):
        self.istemci(_hata(502))
        self.erisilemez_mi(etik_kurulu.search({"query": "x"}))


# --------------------------------------------------------------------------- #
# HSK                                                                          #
# --------------------------------------------------------------------------- #
class HskTest(_Istemci):
    modul = hsk
    onbellekler = ("_liste",)

    def liste(self):
        def yanit(yol, _p):
            if yol == hsk.DISIPLIN:
                return ornek("hsk_disiplin.html")
            if yol == hsk.ILKE:
                return ornek("hsk_ilke.html")
            return b"%PDF-1.7 sahte"
        return self.istemci(yanit)

    def test_ceza_gruplari_kunye_ve_kapsam(self):
        self.liste()
        out = hsk.search({"tur": "disiplin", "query": "uyarma"})
        self.assertIn("tam arşiv değil", out["kapsam"])
        ilk = out["results"][0]
        self.assertEqual(ilk["ceza"], "UYARMA (MADDE 63)")
        self.assertEqual(ilk["citation"], "Hâkimler ve Savcılar Kurulu, Disiplin Kararları, UYARMA (MADDE 63) A-1 "
                                          "(anonimleştirilmiş örnek karar)")
        self.assertTrue(ilk["source_url"].startswith("https://www.hsk.gov.tr/Eklentiler/Dosyalar/"))
        cezalar = {k["ceza"] for k in hsk.disiplin(ornek("hsk_disiplin.html"))}
        self.assertEqual(cezalar, {"UYARMA (MADDE 63)", "AYLIKTAN KESME (MADDE 64)"})

    def test_ilke_kararlari_basliklariyla(self):
        ilkeler = hsk.ilkeler(ornek("hsk_ilke.html"))
        self.assertEqual(len(ilkeler), 8)
        self.assertIn("Kadastro Mahkemeleri ve Hâkimlerine İlişkin İlke Kararı", [k["baslik"] for k in ilkeler])
        self.assertNotIn("Kurumsal Kimlik Rehberi", [k["baslik"] for k in ilkeler])

    def test_getir_pdf_ve_kimlik(self):
        self.liste()
        self.pdf_metni("HÂKİMLER VE SAVCILAR KURULU\nİKİNCİ DAİRE KARARI\nEsas No\n.....\n" + "Soruşturma. " * 30)
        kimlik = hsk.disiplin(ornek("hsk_disiplin.html"))[0]["id"]
        out = hsk.get({"id": kimlik})
        self.assertIn("İKİNCİ DAİRE KARARI", out["text"])
        self.assertIn("kapsam", out)
        self.assertEqual(hsk.get({"id": "disiplin:zzz"})["error_code"], "INVALID_ARGUMENT")


# --------------------------------------------------------------------------- #
# AİHM çevirileri                                                              #
# --------------------------------------------------------------------------- #
AIHM_PDF = ("© T.C. Adalet Bakanlığı, 2026. Bu gayri resmî çeviri, Adalet Bakanlığı, İnsan Hakları \n"
            "Dairesi Başkanlığı tarafından yapılmış olup, Mahkeme açısından bağlayıcılığı \nbulunmamaktadır. "
            "Bu çeviri alıntılanabilir.\nİKİNCİ BÖLÜM\nKABUL EDİLEBİLİRLİK HAKKINDA KARAR\nBaşvuru No. 41852/23 \n"
            "Susin YARAMUŞ ve Abdullah YARAMUŞ/Türkiye\n" + "Mahkeme başvuruyu inceledi. " * 20)


class AihmTest(_Istemci):
    modul = aihm_ceviri
    onbellekler = ("_liste",)

    def liste(self):
        def yanit(yol, _p):
            if yol == aihm_ceviri.LISTE:
                return ornek("aihm_arsiv.html")
            if yol.startswith("/Home/SayfaDetay/"):
                return ornek("aihm_karar.html")
            if "/Resimler/SayfaDokuman/" in yol:
                self.assertIn("%C5%9E", yol)                      # Türkçe harfli dosya adı kodlanır
                return b"%PDF-1.7 sahte"
            raise AssertionError(yol)
        return self.istemci(yanit)

    def test_her_sonucta_kaynak_satiri(self):
        self.liste()
        out = aihm_ceviri.search({"query": "Yaramuş"})
        ilk = out["results"][0]
        self.assertEqual(ilk["dava_adi"], "Yaramuş / Türkiye")
        self.assertEqual(ilk["karar_tarihi"], "09.06.2026")
        for s in out["results"]:
            self.assertIn("bağlayıcı metin HUDOC'ta", s["kaynak"])
        self.assertIn("hudoc.echr.coe.int", out["kaynak"])

    def test_getir_basvuru_no_ve_cevirinin_kendi_notu(self):
        self.liste()
        self.pdf_metni(AIHM_PDF, 22)
        out = aihm_ceviri.get({"id": "karar:yaramus-turkiye29092026105034"})
        self.assertEqual(out["basvuru_no"], "41852/23")
        self.assertEqual(out["citation"], "AİHM, İKİNCİ BÖLÜM, Yaramuş / Türkiye, Başvuru No. 41852/23, 09.06.2026, "
                                          "KABUL EDİLEBİLİRLİK HAKKINDA KARAR, Adalet Bakanlığı Türkçe çevirisi")
        self.assertIn("gayri resmî çeviri", out["ceviri_notu"])
        self.assertIn("bağlayıcı metin HUDOC'ta", out["kaynak"])
        self.assertIn("41852/23", out["hudoc"])
        self.assertIn("Çevirinin kendi notu", out["kaynak"])
        # CHANGED 2026-12-06: kaynağın kendi nitelemesi aynen; "gayri" olmadan "resmî çeviri" yazılmaz.
        for alan in ("kaynak", "citation"):
            self.assertNotRegex(out[alan], r"(?<!gayri )[Rr]esm[iî] (Türkçe )?çeviri")
        self.assertIn('"Bu gayri resmî çeviri', out["kaynak"])

    def test_aramada_ilk_sonuclar_basvuru_no_ile(self):
        self.liste()
        self.pdf_metni(AIHM_PDF, 22)
        aihm_ceviri._alanlar.clear()
        self.addCleanup(aihm_ceviri._alanlar.clear)
        out = aihm_ceviri.search({"query": "Türkiye"})
        aihm_ceviri.alanlari_tamamla(out, en_cok=1)
        ilk, ikinci = out["results"][0], out["results"][1]
        self.assertEqual(ilk["basvuru_no"], "41852/23")
        self.assertIn("Başvuru No. 41852/23", ilk["citation"])
        self.assertIn("41852/23", ilk["kaynak"])
        self.assertNotIn("basvuru_no", ikinci)
        self.assertIn("kurum_karari_getir", ikinci["basvuru_no_notu"])
        istek = len(self.modul._http.cagrilar)
        aihm_ceviri.alanlari_tamamla(aihm_ceviri.search({"query": "Yaramuş"}), en_cok=1)
        self.assertEqual(len(self.modul._http.cagrilar), istek)     # önbellekten, yeni istek yok

    def test_basvuru_no_yoksa_uydurulmaz(self):
        alan = aihm_ceviri.pdf_alanlari("Başka bir metin, numara yok. " * 10)
        self.assertNotIn("basvuru_no", alan)
        k = aihm_ceviri.kararlar(ornek("aihm_arsiv.html"))[0]
        self.assertNotIn("Başvuru No", aihm_ceviri.kunye_kur(k, alan))
        self.assertEqual(aihm_ceviri.hudoc(""), "https://hudoc.echr.coe.int")

    def test_erisilemez(self):
        self.istemci(_hata(503))
        self.erisilemez_mi(aihm_ceviri.search({"query": "x"}))


# --------------------------------------------------------------------------- #
# TBMM                                                                         #
# --------------------------------------------------------------------------- #
KANUN_METNI = "<html><body><p>KANUN</p><p>" + "MADDE 1 Bu Kanun yayımı tarihinde yürürlüğe girer. " * 5 + "</p></body></html>"


class TbmmTest(_Istemci):
    modul = tbmm
    onbellekler = ("_donem_listesi",)

    def setUp(self):
        super().setUp()
        tbmm._kanunlar.clear()
        self.addCleanup(tbmm._kanunlar.clear)

    def yururluk_rg_ye_bagli(self, satir):
        """CHANGED 2026-12-06: yürürlük yalnız RG'den; TBMM kabul ya da teklif tarihi yürürlük diye yazılmaz."""
        for tarih in (satir.get("kabul_tarihi"), satir.get("baskanliga_gelis")):
            if tarih:
                self.assertNotIn(tarih, satir["yururluk"])
        if satir.get("resmi_gazete"):
            self.assertIn(satir["resmi_gazete"], satir["yururluk"])
        else:
            self.assertTrue("Resmî Gazete'de yayımlanmadı, yürürlükte değil" in satir["yururluk"]
                            or "Kanun olarak kabul edildi" in satir["yururluk"]
                            or satir["yururluk"].startswith("Teklif TBMM'de kabul edildi; yürürlük kanunun Resmî "
                                                            "Gazete yayımına bağlıdır"), satir["yururluk"])

    def tbmm(self):
        def yanit(yol, params):
            p = dict(params or [])
            if yol == tbmm.TEKLIF_AJAX:
                return ornek("tbmm_teklif.json")
            if yol == tbmm.RAPOR_AJAX:
                return ornek("tbmm_rapor.json")
            if yol == tbmm.RAPOR_SAYFA:
                return ornek("tbmm_rapor_sayfa.html")
            if yol == tbmm.KANUN_AJAX:
                veri = json.loads(ornek("tbmm_kanun_ara_rg.json" if "ResmiGazetedeYayimiBaslangicTarihi" in p
                                        else "tbmm_kanun_ara.json"))
                if p.get("KanunNumarasi"):
                    veri["data"] = [r for r in veri["data"] if ">%s<" % p["KanunNumarasi"] in r["kanunlarNoLink"]]
                return json.dumps(veri, ensure_ascii=False)
            if yol.startswith("/Yasama/Kanun/62226f6f"):
                return ornek("tbmm_kanun_7599.html")
            if yol.startswith("/Yasama/Kanun/"):
                return ornek("tbmm_kanun_7429.html")
            if yol.startswith("/Yasama/KanunTeklifi/"):
                return ornek("tbmm_teklif.html")
            if "KanunMetni" in yol:
                return KANUN_METNI
            if yol.endswith(".pdf"):
                return b"%PDF-1.7 sahte"
            raise AssertionError(yol)
        return self.istemci(yanit)

    def test_teklif_yururlukte_degil(self):
        self.tbmm()
        out = tbmm.search({"query": "elektrik"})
        ilk = out["results"][0]
        self.assertEqual((ilk["esas_no"], ilk["son_durum"]), ("2/4087", "KOMİSYONDA"))
        self.assertEqual(ilk["yururluk"], tbmm.TEKLIF_DURUMU)
        self.assertIn("Resmî Gazete'de yayımlanmadı, yürürlükte değil", ilk["yururluk"])
        for satir in out["results"]:
            self.yururluk_rg_ye_bagli(satir)
        self.assertEqual(ilk["citation"], "Mera Kanunu ile Elektrik Piyasası Kanununda Değişiklik Yapılmasına Dair "
                                          "Kanun Teklifi, TBMM 28. Dönem, Esas No 2/4087, Başkanlığa geliş 24.11.2026")

    def test_rapor_sira_sayisi_ve_kanunlasti(self):
        self.tbmm()
        ilk = tbmm.search({"tur": "rapor", "query": "yenilenebilir"})["results"][0]
        self.assertEqual((ilk["sira_sayisi"], ilk["sonuc"], ilk["kanun_no"]), ("296", "KANUNLAŞTI", "7599"))
        self.assertTrue(ilk["citation"].startswith("TBMM 28. Dönem, S. Sayısı 296, "))
        # Raporun teklifi 7599 sayılı Kanun oldu; kanun sayfası RG künyesi göstermiyor: yayımlanmadı.
        self.assertTrue(ilk["yururluk"].startswith("Rapor konusu teklif 7599 sayılı Kanun olarak kabul edildi. "))
        self.assertIn(tbmm.YAYIMLANMADI, ilk["yururluk"])
        self.assertEqual(ilk["kanun_resmi_gazete"], "")

    def test_rapor_getir_kunyesi_kapaktan(self):
        self.tbmm()
        self.pdf_metni("TÜRKİYE BÜYÜK MİLLET MECLİSİ\n YASAMA DÖNEMİ YASAMA YILI\n 28 5\nSIRA SAYISI: 296\n"
                       + "Komisyon raporu metni. " * 20)
        out = tbmm.get({"id": "rapor:D28/Y5/T2/DosyaKomisyonRaporunuVerdi/3890f2a3-fd19-46c5-9a35-0e6647f78844.pdf"})
        self.assertEqual(out["citation"], "TBMM 28. Dönem, 5. Yasama Yılı, S. Sayısı 296, komisyon raporu")
        self.assertIn("Resmî Gazete'de yayımlanmadı, yürürlükte değil", out["yururluk"])
        self.assertEqual(tbmm.rapor_kunyesi("Dönem: 27 ... S. Sayısı: 12"), "TBMM 27. Dönem, S. Sayısı 12, komisyon raporu")

    def test_kanun_aramasi_resmi_gazete_durumu(self):
        self.tbmm()
        out = {r["kanun_no"]: r for r in tbmm.search({"tur": "kanun", "query": "elektrik"})["results"]}
        # RG künyesi olmayan örnek: 7599 (TBMM kabulü 03.12.2026, yürürlük değil).
        self.assertEqual(out["7599"]["yururluk"], tbmm.YAYIMLANMADI)
        self.assertEqual(out["7599"]["resmi_gazete"], "")
        # RG künyesi olan örnek: 7429, künye kanun sayfasından aramada da gösterilir.
        self.assertEqual(out["7429"]["resmi_gazete"], "28.12.2022 tarihli ve 32057 sayılı Resmî Gazete")
        self.assertIn("Resmî Gazete'de yayımlandı (28.12.2022 tarihli ve 32057 sayılı", out["7429"]["yururluk"])
        self.assertTrue(out["7429"]["citation"].endswith("28.12.2022 tarihli ve 32057 sayılı Resmî Gazete"))
        for satir in out.values():
            self.yururluk_rg_ye_bagli(satir)

    def test_rg_tamamlama_ilk_sonuclarla_sinirli(self):
        self.tbmm()
        sonuclar = tbmm.search({"tur": "kanun", "query": "elektrik"})["results"]
        istek = len(self.modul._http.cagrilar)
        yedi = next(r for r in sonuclar if r["kanun_no"] == "7429")
        satirlar = [dict(yedi, resmi_gazete="", yururluk="Resmî Gazete'de yayımlandı. ...")
                    for _ in range(5)]
        tbmm.rg_tamamla(satirlar, en_cok=2)
        self.assertLessEqual(len(self.modul._http.cagrilar) - istek, 2)
        self.assertEqual(sum(1 for s in satirlar if s["resmi_gazete"]), 2)

    def test_kanun_sayfasi_rg_kunyesi(self):
        self.tbmm()
        yayimli = tbmm.get({"id": "kanun:f72877c2-35f6-037b-e050-007f01005610"})
        self.assertEqual(yayimli["resmi_gazete"], "28.12.2022 tarihli ve 32057 sayılı Resmî Gazete")
        self.assertIn("yürürlük maddesinden", yayimli["yururluk"])
        self.assertTrue(yayimli["citation"].startswith("7429 sayılı ELEKTRİK PİYASASI KANUNU"))
        self.assertIn("MADDE 1", yayimli["text"])
        bekleyen = tbmm.get({"id": "kanun:62226f6f-73a1-4417-a12d-01a1cfbc4123"})
        self.assertEqual(bekleyen["resmi_gazete"], "")
        self.assertEqual(bekleyen["yururluk"], tbmm.YAYIMLANMADI)
        self.assertNotIn("Resmî Gazete", bekleyen["citation"])

    def test_teklif_getir(self):
        self.tbmm()
        self.pdf_metni("KANUN TEKLİFİ\nGEREKÇE\n" + "Teklif ile amaçlanmaktadır. " * 20)
        out = tbmm.get({"id": "teklif:1eddc446-981a-4086-b000-01a20d985c26"})
        self.assertEqual(out["esas_no"], "2/4087")
        self.assertIn("GEREKÇE", out["text"])
        self.assertEqual(out["yururluk"], tbmm.TEKLIF_DURUMU)

    def test_gerekce_yolu_sira_sayisi_ya_da_teklif_metni(self):
        self.tbmm()
        self.pdf_metni("GEREKÇE\n" + "Madde gerekçesi. " * 30)
        out = tbmm.gerekce_yolu("7429")
        self.assertEqual(out["kanun"]["kanun_no"], "7429")
        self.assertEqual(out["kanun"]["resmi_gazete"], "28.12.2022 tarihli ve 32057 sayılı Resmî Gazete")
        self.assertEqual(out["resmi_gazete"], out["kanun"]["resmi_gazete"])
        self.assertIn("Resmî Gazete'de yayımlandı", out["yururluk"])
        self.assertNotIn(out["kanun"]["kabul_tarihi"], out["yururluk"])
        self.assertIn("GEREKÇE", out["text"])
        self.assertEqual(tbmm.gerekce_yolu("abc")["error_code"], "INVALID_ARGUMENT")

    def test_gecersiz_ve_erisilemez(self):
        self.assertEqual(tbmm.search({"tur": "yasa"})["error_code"], "INVALID_ARGUMENT")
        self.assertEqual(tbmm.get({"id": "kanun:../../x"})["error_code"], "INVALID_ARGUMENT")
        self.istemci(_hata(503))
        self.erisilemez_mi(tbmm.search({"query": "x"}))
        self.erisilemez_mi(tbmm.search({"tur": "kanun", "kanun_no": 7429}))


# --------------------------------------------------------------------------- #
# İBK: Resmî Gazete süzgeci ve dizin                                           #
# --------------------------------------------------------------------------- #
RG_FIHRIST = ("<html><body><p>5 Ocak 2025 PAZAR</p><p>Tarihli ve 32773 Sayılı Resmî Gazete</p>"
              "<p>YARGI BÖLÜMÜ</p><p>YARGITAY KARARI</p>"
              '<p>–– <a href="20250105-7.htm">Yargıtay İçtihatları Birleştirme Büyük Genel Kurulunun 22/11/2024 '
              "Tarihli ve E: 2023/2, K: 2024/3 Sayılı Kararı</a></p>"
              "<p>DANIŞTAY KARARI</p>"
              '<p>–– <a href="20250105-8.htm">Danıştay İçtihatları Birleştirme Kurulunun E: 2024/1, K: 2024/2 '
              "Sayılı Kararı</a></p>"
              "<p>YÖNETMELİKLER</p>"
              '<p>–– <a href="20250105-1.htm">Bir Kurumun Personel Yönetmeliği</a></p></body></html>')


class IbkTest(unittest.TestCase):
    def test_alanlar_baslik_kadar(self):
        kalem = {"section": "YARGITAY KARARI", "title": "Yargıtay İçtihatları Birleştirme Büyük Genel Kurulunun "
                                                          "22/11/2024 Tarihli ve E: 2023/2, K: 2024/3 Sayılı Kararı"}
        alan = resmi_gazete.ibk_alanlari(kalem)
        self.assertEqual(alan, {"ibk": True, "mahkeme": "Yargıtay",
                                "kurul": "Yargıtay İçtihatları Birleştirme Büyük Genel Kurulu",
                                "esas_no": "2023/2", "karar_no": "2024/3", "karar_tarihi": "22.11.2024"})
        self.assertEqual(resmi_gazete.ibk_kunyesi(alan, "RG 05.01.2025, S. 32773"),
                         "Yargıtay İçtihatları Birleştirme Büyük Genel Kurulu, 22.11.2024 tarihli, E. 2023/2, "
                         "K. 2024/3, RG 05.01.2025, S. 32773")
        self.assertIsNone(resmi_gazete.ibk_alanlari({"section": "YÖNETMELİKLER", "title": "Birleştirme Yönetmeliği"}))
        eksik = resmi_gazete.ibk_alanlari({"section": "", "title": "Danıştay İçtihatları Birleştirme Kurulu Kararı"})
        self.assertNotIn("esas_no", eksik)                                   # yazılmayan numara uydurulmaz

    def test_gercek_fihrist_parcasi(self):
        """16.04.2025 fihristinin İBK bölümü (GitHub ABD'den okundu): sayı satırı yoksa künyeye uydurulmaz."""
        out = ibk.gun_kalemleri(ornek("rg_ibk_20250416.html"),
                                "https://www.resmigazete.gov.tr/eskiler/2025/04/20250416.htm")
        self.assertEqual(len(out["kalemler"]), 1)
        k = out["kalemler"][0]
        self.assertEqual((k["mahkeme"], k["esas_no"], k["karar_no"], k["id"]),
                         ("Danıştay", "2021/5", "2024/2", "20250416-5"))
        self.assertTrue(k["url"].endswith("/eskiler/2025/04/20250416-5.pdf"))
        self.assertEqual(k["citation"], "Danıştay İçtihatları Birleştirme Kurulu, E. 2021/5, K. 2024/2, RG 16.04.2025")

    def test_fihrist_ve_tarama_suzgeci(self):
        eski = resmi_gazete._http
        resmi_gazete._http = SahteHttp(lambda yol, p: RG_FIHRIST)
        self.addCleanup(setattr, resmi_gazete, "_http", eski)
        out = resmi_gazete.fihrist({"date": "2025-01-05", "tur": "ibk"})
        self.assertEqual([i["mahkeme"] for i in out["items"]], ["Yargıtay", "Danıştay"])
        self.assertTrue(out["items"][1]["citation"].endswith("RG 05.01.2025, S. 32773"))
        self.assertEqual(resmi_gazete.fihrist({"date": "2025-01-05", "tur": "x"})["error"][:3], "tur")
        tara = resmi_gazete.scan({"tur": "ibk", "date_from": "2025-01-05", "date_to": "2025-01-05"})
        self.assertEqual(tara["total"], 2)
        self.assertIn("E. 2023/2", tara["results"][0]["citation"])

    def test_tarama_erisilemezse_hata_kodu_bos_liste_degil(self):
        """Bu bilgisayardan RG zaman aşımına düşüyor (06.12 ölçümü): tarama 'hiç karar yok' demez."""
        sayac = []

        def yanit(yol, _p):
            sayac.append(yol)
            raise net.HttpError(0, yol, b"timed out")
        eski = resmi_gazete._http
        resmi_gazete._http = SahteHttp(yanit)
        self.addCleanup(setattr, resmi_gazete, "_http", eski)
        out = resmi_gazete.scan({"tur": "ibk", "date_from": "2025-04-14", "date_to": "2025-04-18"})
        self.assertEqual(out["error_code"], "UPSTREAM_UNAVAILABLE")
        self.assertTrue(out["unavailable"])
        self.assertNotIn("results", out)
        self.assertTrue(out["uyari"].startswith("UYARI: veri çekilemedi, teyidiniz gerekli: https://www.resmigazete.gov.tr"))
        # Art arda üç gün cevapsızsa kalan günler beklenmez.
        self.assertEqual(out["okunamayan_gunler"], ["2025-04-14", "2025-04-15", "2025-04-16"])
        self.assertEqual(len(sayac), 3)
        tek = resmi_gazete.fihrist({"date": "2025-04-16"})
        self.assertEqual(tek["error_code"], "UPSTREAM_UNAVAILABLE")

    def test_tarama_kismen_okunursa_eksik_gunler_soylenir(self):
        def yanit(yol, _p):
            if yol.endswith("20250105.htm"):
                return RG_FIHRIST
            if yol.endswith("20250106.htm"):
                raise net.HttpError(404, yol, b"")
            raise net.HttpError(504, yol, b"")
        eski = resmi_gazete._http
        resmi_gazete._http = SahteHttp(yanit)
        self.addCleanup(setattr, resmi_gazete, "_http", eski)
        out = resmi_gazete.scan({"tur": "ibk", "date_from": "2025-01-05", "date_to": "2025-01-07"})
        self.assertEqual(out["total"], 2)
        # 06.01 yayım yok (404): eksik sayılmaz; 07.01 cevapsız: eksik.
        self.assertEqual(out["okunamayan_gunler"], ["2025-01-07"])
        self.assertIn("eksik olabilir", out["eksik_uyari"])

    def test_tarama_gunleri_her_kosu_yeni_pencere(self):
        pazartesi, persembe = datetime.date(2026, 12, 7), datetime.date(2026, 12, 10)
        a, b = ibk.tarama_gunleri(pazartesi), ibk.tarama_gunleri(persembe)
        self.assertIn("2026-12-07", a)
        gecmis_a = [g for g in a if g < "2026-11-23"]
        gecmis_b = [g for g in b if g < "2026-11-26"]
        self.assertEqual(len(gecmis_a), ibk.PENCERE)
        self.assertFalse(set(gecmis_a) & set(gecmis_b))
        self.assertEqual(datetime.date.fromisoformat(min(gecmis_a)) - datetime.date.fromisoformat(min(gecmis_b)),
                         datetime.timedelta(days=ibk.PENCERE))           # bitişik pencereler, örtüşme yok

    def test_dizin_taramasi(self):
        def yanit(yol, _p):
            if yol.endswith("20250105.htm"):
                return RG_FIHRIST
            if yol.endswith("20250106.htm"):
                raise net.HttpError(404, yol, b"")
            if yol.endswith("-7.htm") or yol.endswith("-8.htm"):
                return "<html><body><p>" + "İçtihadı birleştirme kararı gerekçesi. " * 20 + "</p></body></html>"
            raise AssertionError(yol)
        eski = ibk._http
        ibk._http = SahteHttp(yanit)
        self.addCleanup(setattr, ibk, "_http", eski)
        idx = SahteIndeks(var={"ibk:20250105-8"})
        out = ibk.crawl(idx, days=["2025-01-05", "2025-01-06"], log=lambda m: None)
        self.assertEqual(out, {"indexed": 1, "okunan_sayfa": 1, "yayim_yok": 1, "gun": 2})
        doc = idx.kayitlar[0]
        self.assertEqual(doc["ref"], "ibk:20250105-7")
        self.assertEqual(doc["date"], "2025-01-05")
        self.assertEqual(doc["meta"]["esas_no"], "2023/2")
        self.assertTrue(doc["citation"].endswith("RG 05.01.2025, S. 32773"))

    def test_taranmis_pdf_dizine_fihrist_kunyesiyle_girer(self):
        """16.04.2025 Danıştay İBK'sı RG'de taranmış PDF (GitHub ölçümü): OCR yoksa kayıt yine dizinde, metin uydurulmaz."""
        def yanit(yol, _p):
            if yol.endswith("20250416.htm"):
                return ornek("rg_ibk_20250416.html")
            if yol.endswith("20250416-5.htm"):
                raise net.HttpError(404, yol, b"")
            if yol.endswith("20250416-5.pdf"):
                return b"%PDF-1.4 taranmis"
            raise AssertionError(yol)
        eski = (ibk._http, ibk.pdf_to_text)
        ibk._http, ibk.pdf_to_text = SahteHttp(yanit), (lambda b: ("", 3))
        self.addCleanup(lambda: (setattr(ibk, "_http", eski[0]), setattr(ibk, "pdf_to_text", eski[1])))
        idx = SahteIndeks()
        out = ibk.crawl(idx, days=["2025-04-16"], log=lambda m: None, ocr=False)
        self.assertEqual(out["indexed"], 1)
        doc = idx.kayitlar[0]
        self.assertEqual(doc["ref"], "ibk:20250416-5")
        self.assertEqual(doc["meta"]["metin"], "taranmis_pdf")
        self.assertEqual(doc["citation"], "Danıştay İçtihatları Birleştirme Kurulu, E. 2021/5, K. 2024/2, RG 16.04.2025")
        self.assertIn("resmi_gazete_ek_sayfa(url='https://www.resmigazete.gov.tr/eskiler/2025/04/20250416-5.pdf'",
                      doc["body"])
        # Canlı getir: .htm 404 ise .pdf denenir; taranmışsa SCANNED_PDF, boş metin değil.
        g = ibk.get({"id": "ibk:20250416-5"})
        self.assertEqual(g["error_code"], "SCANNED_PDF")
        self.assertTrue(g["source_url"].endswith("20250416-5.pdf"))

    def test_rg_art_arda_cevapsizsa_tarama_durur(self):
        """05.12 kuru koşusu: RG zaman aşımında her gün ~3 dk bekleyip 150 dk sınırına dayanmıştı."""
        istenen = []

        def yanit(yol, _p):
            istenen.append(yol)
            if yol.endswith("20250105.htm"):
                return RG_FIHRIST
            raise net.HttpError(0, yol, b"timed out")
        eski = ibk._http
        ibk._http = SahteHttp(yanit)
        self.addCleanup(setattr, ibk, "_http", eski)
        gunler = ["2025-01-05"] + ["2025-01-%02d" % g for g in range(6, 16)]
        out = ibk.crawl(SahteIndeks(), days=gunler, log=lambda m: None, ocr=False)
        self.assertEqual(out["okunan_sayfa"], 1)
        self.assertEqual(out["okunmayan_gun"], len(gunler) - 4)
        self.assertIn("art arda 3 gün", out["durdu"])
        self.assertEqual(len([y for y in istenen if y.endswith(".htm") and "-" not in y.rsplit("/", 1)[1]]), 4)
        # Hiç gün okunamazsa üç günde durur ve hata verir (ek_tarama bunu kurum hatası sayar, ötekiler sürer).
        istenen.clear()
        with self.assertRaises(net.HttpError):
            ibk.crawl(SahteIndeks(), days=gunler[1:], log=lambda m: None)
        self.assertEqual(len(istenen), 3)

    def test_sure_siniri_taramayi_durdurur(self):
        saat = [0.0]
        eski = (ibk._http, ibk.time.monotonic)

        def yanit(yol, _p):
            saat[0] += 700
            raise net.HttpError(404, yol, b"")
        ibk._http, ibk.time.monotonic = SahteHttp(yanit), (lambda: saat[0])
        self.addCleanup(lambda: (setattr(ibk, "_http", eski[0]), setattr(ibk.time, "monotonic", eski[1])))
        out = ibk.crawl(SahteIndeks(), days=["2025-01-%02d" % g for g in range(1, 11)], log=lambda m: None)
        self.assertEqual(out["yayim_yok"], 3)
        self.assertEqual(out["okunmayan_gun"], 7)
        self.assertTrue(out["durdu"].startswith("süre sınırı"))

    def test_ibk_planda_en_sonda(self):
        plan = ek_tarama.plan({"kurumlar": {}}, datetime.datetime(2026, 12, 7, 3, 30).timetuple())
        self.assertEqual(plan[-1][0], "ibk")

    def test_hic_gun_okunamazsa_hata(self):
        eski = ibk._http
        ibk._http = SahteHttp(_hata(503))
        self.addCleanup(setattr, ibk, "_http", eski)
        with self.assertRaises(net.HttpError):
            ibk.crawl(SahteIndeks(), days=["2025-01-05"], log=lambda m: None)

    def test_plan_ve_tara_kurum_gunleri_gecirir(self):
        kayit = {"kurumlar": {}}
        plan = dict(ek_tarama.plan(kayit, datetime.datetime(2026, 12, 7, 3, 30).timetuple()))
        for k in ("ysk", "etik_kurulu", "hsk", "aihm_ceviri"):
            self.assertEqual(plan[k], {"limit": ek_tarama.DALGA2_SINIR[k]})
        self.assertEqual(plan["ibk"]["days"], ibk.tarama_gunleri(datetime.date(2026, 12, 7)))
        alinan = {}

        class Kaynak:
            @staticmethod
            def crawl(index, days=None, log=None):
                alinan["days"] = days
                return {"indexed": 0, "okunan_sayfa": 1}
        crawl.tara_kurum(SahteIndeks(), "ibk", Kaynak, days=["2025-01-05"])
        self.assertEqual(alinan["days"], ["2025-01-05"])


# --------------------------------------------------------------------------- #
# Sunucu                                                                       #
# --------------------------------------------------------------------------- #
YENI = {"ysk": "canlı + yerel indeks", "etik_kurulu": "canlı + yerel indeks", "hsk": "canlı + yerel indeks",
        "aihm_ceviri": "canlı + yerel indeks", "tbmm": "canlı", "ibk": "yerel indeks"}


class SunucuTest(unittest.TestCase):
    def setUp(self):
        self.dizin = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dizin, True)
        self.eski = server._index
        server._index = retrieval.Index(os.path.join(self.dizin, "i.db"))
        self.addCleanup(self._geri)

    def _geri(self):
        server._index.db.close()
        server._index = self.eski

    def test_kurum_listesi_ad_tur_adres(self):
        liste = {k["key"]: k for k in server.t_kurum_listesi({})["kurumlar"]}
        for anahtar, tur in YENI.items():
            self.assertEqual(liste[anahtar]["tur"], tur, anahtar)
            self.assertTrue(liste[anahtar]["homepage"].startswith("https://"), anahtar)
            self.assertTrue(liste[anahtar]["label"], anahtar)
        self.assertEqual(server.t_kurum_listesi({})["total"], 19)

    def test_talimat_ve_rehber_kurumlari_sayar(self):
        for anahtar in YENI:
            self.assertIn(anahtar, server.INSTRUCTIONS)
            self.assertIn(anahtar, server.GUIDE)
        self.assertIn("19 kurumun", server.INSTRUCTIONS)
        self.assertIn("https://inhak.adalet.gov.tr", server.INSTRUCTIONS)
        self.assertIn("yürürlükte değildir", server.INSTRUCTIONS)

    def test_canli_sonuc_indeksteki_belge_alanlariyla(self):
        idx = server._index
        idx.upsert({"ref": "aihm_ceviri:karar:yaramus-turkiye29092026105034", "subject": "aihm_ceviri",
                    "title": "AİHM Yaramuş / Türkiye", "body": "Mahkeme ihlal bulunmadığına karar verdi; çevre hakkı.",
                    "url": "u", "lang": "tr", "date": "2026-06-09", "status": "", "court": "AİHM",
                    "citation": "AİHM, İKİNCİ BÖLÜM, Yaramuş / Türkiye, Başvuru No. 41852/23",
                    "meta": {"basvuru_no": "41852/23", "kaynak": "çevirinin kendi notuyla"}})
        idx.db.commit()
        idx.reindex_fts()
        canli = {"results": [{"id": "karar:yaramus-turkiye29092026105034", "citation": "AİHM, Yaramuş / Türkiye"},
                             {"id": "karar:baska", "citation": "B"}]}
        server._tam_metinle(server.sources.get("aihm_ceviri"), canli, "çevre hakkı")
        ilk = canli["results"][0]
        self.assertEqual(ilk["basvuru_no"], "41852/23")
        self.assertTrue(ilk["tam_metin_indekste"])
        self.assertIn("Başvuru No. 41852/23", ilk["citation"])
        self.assertNotIn("basvuru_no", canli["results"][1])
        self.assertEqual(canli["tam_metin_sonuclari"][0]["ref"], "aihm_ceviri:karar:yaramus-turkiye29092026105034")

    def test_ibk_yerel_indeks_bos_liste_degil(self):
        out = server.t_kurum_ara({"kurum": "ibk", "query": "faiz"})
        self.assertEqual(out["error_code"], "INDEX_EMPTY")
        self.assertNotIn("results", out)

    def test_ibk_taramadan_aramaya_uctan_uca(self):
        """Zamanlanmış taramanın yolu (crawl.tara_kurum, kaynak damgası) ile dizine giren İBK aranır ve getirilir."""
        def yanit(yol, _p):
            if yol.endswith("20250416.htm"):
                return ornek("rg_ibk_20250416.html")
            if yol.endswith("20250416-5.htm"):
                raise net.HttpError(404, yol, b"")
            if yol.endswith("20250416-5.pdf"):
                return b"%PDF-1.4 taranmis"
            raise AssertionError(yol)
        import ocr as ocr_modulu
        eski = (ibk._http, ibk.pdf_to_text, ocr_modulu.hazir)
        ibk._http, ibk.pdf_to_text, ocr_modulu.hazir = SahteHttp(yanit), (lambda b: ("", 3)), (lambda: False)
        self.addCleanup(lambda: (setattr(ibk, "_http", eski[0]), setattr(ibk, "pdf_to_text", eski[1]),
                                 setattr(ocr_modulu, "hazir", eski[2])))
        idx = server._index
        sonuc, _ = crawl.tara_kurum(idx, "ibk", server.sources.get("ibk"), only_new=True, days=["2025-04-16"],
                                    log=lambda m: None)
        idx.db.commit()
        idx.reindex_fts()
        self.assertEqual(sonuc["indexed"], 1)
        out = server.t_kurum_ara({"kurum": "ibk", "query": "Danıştay İçtihatları Birleştirme Kurulu 2021/5"})
        self.assertNotIn("error_code", out)
        refs = [r.get("ref") for r in out["results"]]
        self.assertIn("ibk:20250416-5", refs)
        g = server.t_kurum_getir({"kurum": "ibk", "id": "ibk:20250416-5"})
        self.assertEqual(g["metin_kaynagi"], "yerel indeks")
        self.assertIn("RG 16.04.2025", g["citation"])
        self.assertIn("resmi_gazete_ek_sayfa(", g["text"])

    def test_gerekce_tbmm_yolu(self):
        cagri = {}
        eski = tbmm.gerekce_yolu
        tbmm.gerekce_yolu = lambda no, page=1, page_chars=8000: cagri.setdefault("no", no) and {"text": "GEREKÇE"}
        self.addCleanup(setattr, tbmm, "gerekce_yolu", eski)
        self.assertEqual(server.t_gerekce({"kanun_no": "7429"}), {"text": "GEREKÇE"})
        self.assertEqual(cagri["no"], "7429")
        with self.assertRaises(McpError):
            server.t_gerekce({})
        sema = next(t for t in server.TOOLS if t.name == "mevzuat_gerekce").input_schema
        self.assertIn("kanun_no", sema["properties"])


if __name__ == "__main__":
    unittest.main()
