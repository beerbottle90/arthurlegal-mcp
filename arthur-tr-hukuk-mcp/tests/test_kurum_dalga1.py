"""Kurum kararları dalga 1 (T055): TİHEK, TBB Disiplin Kurulu, RTÜK, Sayıştay Temyiz Kurulu, Reklam Kurulu.

Ağ yok. Her adaptörün istemcisi sahte bir istemciyle değiştirilir; sayfalar canlı sayfaların biçimini taşır
(05.12.2026'da okunan sayfalardan, içerik kısaltılmış). Türkçe harfler (ı, ğ, ş, İ) PDF, DOC, DOCX ve HTML
yollarının her birinde denenir. Kurum cevap vermezse araç boş liste değil ``error_code`` ve ``unavailable`` döner.

    python -m unittest discover -s tests -p "test_kurum_dalga1.py"
"""

from __future__ import annotations

import io
import json
import os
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
import sources  # noqa: E402
import textx  # noqa: E402
from sources import kurum_ortak, rtuk, reklam_kurulu, sayistay, tbb_disiplin, tihek  # noqa: E402

FIX = os.path.join(HERE, "fixtures")
HARFLER = "ığşİ"


class SahteHttp:
    """net.Http'nin adaptörlerin kullandığı üç yöntemi. ``yanit(yontem, yol, params, form)`` cevabı verir ya da
    HttpError fırlatır; her çağrı ``cagrilar``a yazılır."""

    def __init__(self, yanit):
        self.yanit = yanit
        self.cagrilar = []

    def _cevap(self, yontem, yol, params=None, form=None):
        self.cagrilar.append((yontem, yol, params, form))
        return self.yanit(yontem, yol, params, form)

    def get_text(self, path, params=None, headers=None, timeout=None):
        v = self._cevap("GET", path, params)
        return v.decode("utf-8") if isinstance(v, bytes) else v

    def get(self, path, params=None, headers=None, timeout=None):
        v = self._cevap("GET", path, params)
        return (v if isinstance(v, bytes) else v.encode("utf-8")), {}, "https://ornek" + path

    def post_form(self, path, form, params=None, headers=None, timeout=None):
        return self._cevap("POST", path, params, list(form)), {}, 200


def _hata(durum):
    def yanit(*_a):
        raise net.HttpError(durum, "https://kurum.gov.tr/x", b"")
    return yanit


class _Istemci(unittest.TestCase):
    modul = None

    def istemci(self, yanit):
        sahte = SahteHttp(yanit)
        eski = self.modul._http
        self.modul._http = sahte
        self.addCleanup(setattr, self.modul, "_http", eski)
        return sahte

    def erisilemez_mi(self, out, kod="UPSTREAM_UNAVAILABLE"):
        self.assertEqual(out["error_code"], kod)
        self.assertTrue(out["unavailable"])
        self.assertNotIn("results", out)
        self.assertTrue(out["uyari"].startswith("UYARI: veri çekilemedi, teyidiniz gerekli: https://"))


# --------------------------------------------------------------------------- #
# Ortak istemci                                                                #
# --------------------------------------------------------------------------- #
class KaynakBaytTest(unittest.TestCase):
    def test_kaynak_dosyalarinda_denetim_karakteri_yok(self):
        # G5: kaynak kodda 0x09'dan küçük bayt (ör. \b yerine geri silme 0x08) kalıbı sessizce bozar.
        import subprocess
        kok = os.path.dirname(HERE)
        cikti = subprocess.run(["git", "ls-files", "sources"], cwd=kok, capture_output=True, text=True)
        dosyalar = [f for f in cikti.stdout.split() if f.endswith(".py")]
        if cikti.returncode != 0 or not dosyalar:          # git yoksa dizindeki dosyalara bak
            dosyalar = [os.path.join("sources", f) for f in os.listdir(os.path.join(kok, "sources")) if f.endswith(".py")]
        self.assertTrue(dosyalar)
        for f in dosyalar:
            with open(os.path.join(kok, f), "rb") as h:
                veri = h.read()
            kotu = sorted({b for b in veri if b < 0x09})
            self.assertEqual(kotu, [], "%s: %s" % (f, kotu))


class OrtakTest(unittest.TestCase):
    def test_istemci_nazik_ve_acik_adli(self):
        h = kurum_ortak.istemci("https://www.tihek.gov.tr")
        self.assertEqual(h.headers["User-Agent"], net.ACIK_UA)
        self.assertEqual(net.ACIK_UA, "ArthurLegal-mcp/1.0")
        self.assertEqual(h.bucket.capacity, 1)
        self.assertLessEqual(h.bucket.refill_per_s, 0.5)       # host başına en çok 2 sn'de bir istek
        self.assertTrue(h.allowed("https://www.tihek.gov.tr/x"))
        self.assertFalse(h.allowed("https://baska.example.com/x"))

    def test_her_dalga_adaptoru_ortak_istemciyi_kullanir(self):
        for m in (tihek, tbb_disiplin, rtuk, sayistay, reklam_kurulu):
            self.assertEqual(m._http.headers["User-Agent"], net.ACIK_UA, m.__name__)
            self.assertEqual(m._http.bucket.capacity, 1, m.__name__)

    def test_429_hiz_siniri_olarak_bildirilir(self):
        out = kurum_ortak.erisilemez("RTÜK", net.HttpError(429, "https://www.rtuk.gov.tr", b""), "https://www.rtuk.gov.tr")
        self.assertEqual(out["error_code"], "UPSTREAM_RATE_LIMIT")

    def test_tarih_ve_kunye(self):
        self.assertEqual(kurum_ortak.tr_tarih("2025-11-27"), "27.11.2025")
        self.assertEqual(kurum_ortak.tr_tarih("5.11.2026"), "05.11.2026")
        self.assertEqual(kurum_ortak.kunye("A", "", None, " B "), "A, B")


# --------------------------------------------------------------------------- #
# TİHEK                                                                        #
# --------------------------------------------------------------------------- #
TIHEK_LISTE = {"draw": 1, "recordsTotal": 364, "recordsFiltered": 2, "data": [
    {"id": 5647, "baslik": "2026/1128 Sayılı Kurul Kararı", "aciklama": "Başvuru, naklen atanma talebinin "
     "kabul edilmemesinin engellilik temelinde ayrımcılık yasağına aykırı olduğu iddiasına ilişkindir.",
     "konu": "İhlal Yapılmadığı", "yil": "2026", "sayi": 1128, "karar": "j3lyua.pdf"},
    {"id": 5678, "baslik": "2026/1196 Sayılı Kurul Kararı", "aciklama": "Kısa özet.", "konu": "İncelenemezlik",
     "yil": "2026", "sayi": 1196, "karar": "sloqmn.pdf"}]}
TIHEK_PDF_METNI = ("T.C.\nTÜRKİYE İNSAN HAKLARI VE EŞİTLİK KURUMU BAŞKANLIĞI\n1. DAİRE KARARI\n\n"
                   "Başvuru Numarası : 2026/1016\nToplantı Tarihi/Sayısı : 08.10.2026/74\n"
                   "Karar Numarası : 2026/1128\n I. BAŞVURUNUN KONUSU\n" + "Başvuru, ayrımcılık yasağına ilişkindir. " * 10)


class TihekTest(_Istemci):
    modul = tihek

    def test_arama_kunye_kayittan(self):
        sahte = self.istemci(lambda *a: json.dumps(TIHEK_LISTE, ensure_ascii=False))
        out = tihek.search({"query": "engellilik", "year": 2026, "limit": 5})
        self.assertEqual(out["total"], 2)
        ilk = out["results"][0]
        self.assertEqual(ilk["id"], "j3lyua.pdf")
        # G1: listedeki başlık Daire kararına da "Kurul Kararı" der; arama künyesi kurulu adlandırmaz.
        self.assertEqual(ilk["citation"], "TİHEK, 2026/1128 sayılı karar")
        self.assertNotIn("Kurul", ilk["citation"])
        self.assertIn("kurum_karari_getir", out["note"])
        self.assertIn("daire", out["note"])
        self.assertEqual(ilk["source_url"], "https://www.tihek.gov.tr/public/images/kararlar/j3lyua.pdf")
        yontem, yol, params, form = sahte.cagrilar[0]
        self.assertEqual((yontem, yol, params), ("POST", "/dinamik/ajax_kararlar.php", {"lang": "0"}))
        self.assertIn(("kelime", "engellilik"), form)
        self.assertIn(("yil1", "2026"), form)

    def test_yil_sayi_yoksa_kunye_basliktaki_numaradan(self):
        # G5: yil ve sayi alanı olmayan liste kaydı da numarasıyla künyelenir (yalnız "TİHEK" değil).
        kayit = {"baslik": "2025/877 Sayılı Kurul Kararı", "aciklama": "Kısa özet.", "konu": "Uzlaşma",
                 "karar": "abc123.pdf"}
        self.istemci(lambda *a: json.dumps({"recordsFiltered": 1, "data": [kayit]}, ensure_ascii=False))
        ilk = tihek.search({"query": "uzlaşma"})["results"][0]
        self.assertEqual(ilk["citation"], "TİHEK, 2025/877 sayılı karar")
        self.assertEqual(ilk["karar_no"], "2025/877")

    def test_pdfsiz_karar_isaretlenir_ve_getir_acik_hata_verir(self):
        # 12.12.2026: en yeni karar listede PDF'siz (karar ""); duman testi 08.12'den beri bunu getirmeye çalışıp düştü.
        kayit = {"baslik": "2026/1254 Sayılı Kurul Kararı", "aciklama": "Kısa özet.", "konu": "Uzlaşma",
                 "yil": "2026", "sayi": 1254, "karar": ""}
        self.istemci(lambda *a: json.dumps({"recordsFiltered": 2, "data": [kayit, TIHEK_LISTE["data"][0]]},
                                           ensure_ascii=False))
        sonuc = tihek.search({"query": "ayrımcılık"})
        ilk = sonuc["results"][0]
        self.assertTrue(ilk["pdf_yok"])
        self.assertIn("henüz yayımlamadı", ilk["uyari"])
        self.assertEqual(ilk["source_url"], tihek.SAYFA)
        self.assertNotIn("pdf_yok", sonuc["results"][1])
        hata = tihek.get({"id": ""})
        self.assertEqual(hata["error_code"], "INVALID_ARGUMENT")
        self.assertIn("henüz yayımlanmamış", hata["error"])
        import duman_testi
        self.assertEqual(duman_testi._ilk(sonuc)["id"], "j3lyua.pdf")

    def test_gecersiz_sonuc_reddedilir(self):
        self.assertEqual(tihek.search({"sonuc": "Bilinmeyen"})["error_code"], "INVALID_ARGUMENT")

    def test_erisilemez_bos_liste_degil(self):
        self.istemci(_hata(503))
        self.erisilemez_mi(tihek.search({"query": "x"}))
        self.istemci(_hata(429))
        self.erisilemez_mi(tihek.search({"query": "x"}), "UPSTREAM_RATE_LIMIT")

    def test_yapi_degisti(self):
        self.istemci(lambda *a: "<html>bakım</html>")
        self.assertEqual(tihek.search({"query": "x"})["error_code"], "UPSTREAM_FORMAT")

    @unittest.skipUnless(textx.HAS_PYPDF, "pypdf yok")
    def test_getir_pdf_bas_bilgisi_ve_turkce(self):
        self.istemci(lambda *a: b"%PDF-1.4 sahte")
        eski = tihek.pdf_to_text
        tihek.pdf_to_text = lambda b: (TIHEK_PDF_METNI, 12)
        self.addCleanup(setattr, tihek, "pdf_to_text", eski)
        out = tihek.get({"id": "j3lyua.pdf"})
        self.assertEqual(out["citation"], "TİHEK, 1. Daire Kararı, 2026/1128 sayılı karar, toplantı 08.10.2026/74")
        self.assertEqual((out["basvuru_no"], out["pdf_sayfa"]), ("2026/1016", 12))
        for h in HARFLER:
            self.assertIn(h, out["text"])

    @unittest.skipUnless(textx.HAS_PYPDF, "pypdf yok")
    def test_taranmis_pdf_acikca_bildirilir(self):
        self.istemci(lambda *a: b"%PDF-1.4 sahte")
        eski = tihek.pdf_to_text
        tihek.pdf_to_text = lambda b: ("", 3)
        self.addCleanup(setattr, tihek, "pdf_to_text", eski)
        out = tihek.get({"id": "j3lyua.pdf"})
        self.assertEqual(out["error_code"], "SCANNED_PDF")
        self.assertTrue(out["unavailable"])

    def test_getir_kimlik_dogrulanir(self):
        for kotu in ("../etc/passwd", "a.pdf?x=1", "https://baska.example.com/a.pdf", ""):
            self.assertEqual(tihek.get({"id": kotu})["error_code"], "INVALID_ARGUMENT", kotu)


# --------------------------------------------------------------------------- #
# TBB Disiplin Kurulu                                                          #
# --------------------------------------------------------------------------- #
TBB_LISTE = """<div class="dk-filtre"></div><table><tr><td>
<a class="dk-btn" aria-label="Kararı görüntüle. Karar tarihi: 12 Eylül 2026. Esas numarası: 2026/549. Karar numarası: 2026/773. Konu: Şikâyetli avukatın meslek kurallarına aykırı davranışı nedeniyle başlatılan disiplin davasında.. Kanuni dayanak: (Avukatlık Kanunu 154/2 maddesi)" href="/disiplin-kararlari/2115">Kararı Görüntüle</a>
</td></tr><tr><td>
<a class="dk-btn" aria-label="Kararı görüntüle. Karar tarihi: 5 Ağustos 2026. Esas numarası: 2026/412. Karar numarası: 2026/601. Konu: Reklam yasağına aykırılık iddiası.. Kanuni dayanak: (Avukatlık Kanunu 55. maddesi)" href="/disiplin-kararlari/2110">Kararı Görüntüle</a>
</td></tr></table>
<a href="/disiplin-kararlari?page=1&amp;yil=2026" class="pgn-btn is-current">1</a>
<a href="/disiplin-kararlari?page=2&amp;yil=2026" class="pgn-btn">2</a>
<a href="/disiplin-kararlari?page=57&amp;yil=2026" class="pgn-btn">57</a>"""
TBB_KARAR = """<main><article class="dk-doc" aria-labelledby="dkDocBaslik">
<h2 id="dkDocBaslik">Türkiye Barolar Birliği Disiplin Kurulu Kararı</h2>
<span class="sr-only">Karar tarihi: 12 Eylül 2026.</span>
<a class="dk-btn" aria-label="Karar tarihi: 12 Eylül 2026. Esas numarası: 2026/549. Karar numarası: 2026/773. Konu: Şikâyetli avukatın meslek kurallarına aykırı davranışı. Kanuni dayanak: (Avukatlık Kanunu 154/2 maddesi)" href="#"></a>
<p>İtirazın reddine, kararın onaylanmasına oybirliğiyle karar verildi. Şikâyetçi ile ilgili işlem ...</p>
</article></main>"""


class TbbTest(_Istemci):
    modul = tbb_disiplin

    def test_arama_satirdaki_alanlardan_kunye(self):
        sahte = self.istemci(lambda *a: TBB_LISTE)
        out = tbb_disiplin.search({"query": "reklam", "year": 2026})
        self.assertEqual(len(out["results"]), 2)
        ilk = out["results"][0]
        self.assertEqual(ilk["id"], "2115")
        self.assertEqual(ilk["citation"], "TBB Disiplin Kurulu, 12 Eylül 2026 tarihli, E. 2026/549, K. 2026/773 sayılı karar")
        self.assertEqual(ilk["kanuni_dayanak"], "Avukatlık Kanunu 154/2 maddesi")
        self.assertEqual(out["total_pages"], 57)
        self.assertEqual(sahte.cagrilar[0][2], [("yil", "2026"), ("arama", "reklam")])

    def test_getir_turkce_ve_kunye(self):
        self.istemci(lambda *a: TBB_KARAR)
        out = tbb_disiplin.get({"id": "https://www.barobirlik.org.tr/disiplin-kararlari/2115"})
        self.assertEqual(out["id"], "2115")
        self.assertEqual(out["citation"], "TBB Disiplin Kurulu, 12 Eylül 2026 tarihli, E. 2026/549, K. 2026/773 sayılı karar")
        for h in HARFLER:
            self.assertIn(h, out["text"])

    def test_404_bulunamadi_digeri_erisilemez(self):
        self.istemci(_hata(404))
        self.assertEqual(tbb_disiplin.get({"id": "999999"})["error_code"], "NOT_FOUND")
        self.istemci(_hata(403))
        self.erisilemez_mi(tbb_disiplin.search({"query": "x"}))

    def test_bos_sayfa_yapi_degisti(self):
        self.istemci(lambda *a: "<html>Attention Required</html>")
        self.assertEqual(tbb_disiplin.search({})["error_code"], "UPSTREAM_FORMAT")


# --------------------------------------------------------------------------- #
# RTÜK                                                                         #
# --------------------------------------------------------------------------- #
def _rtuk_satir(toplanti, tarih, karar, kimlik, konu):
    return ("""<div class="kararlar-header-p-kirmizi row"><div class="col-xs-4"><b>Toplantı No : </b> %s
</div><div class="col-xs-4"><b> Toplantı Tarihi : </b> %s
</div><div class="col-xs-4"><b> Karar No : </b> %s
</div></div><div><p class="kararlar-p-sade"><a href="/UstKurulKarar/Detay/%s">%s</a></p></div>"""
            % (toplanti, tarih, karar, kimlik, konu))


RTUK_LISTE = ('<form><input name="KararMetin" /></form>'
              + _rtuk_satir("2026/42", "5.11.2026", "4", "20818", "Ribat Radyo A.&#x15E;. Uydu Radyo Yay&#x131;n Lisans&#x131;")
              + _rtuk_satir("2025/46", "27.11.2025", "9", "20634", "&#x130;dari Para Cezas&#x131; (Ağır ihlal, şikâyet)"))
RTUK_KARAR = """<article id="content"><section>
<div class="row"><strong>Toplantı No: </strong><label>2025/46</label></div>
<div class="row"><strong>Toplantı Tarihi: </strong><label>27.11.2025</label></div>
<div class="row"><strong>Karar No: </strong><label>9</label></div>
<div class="row">Karar Konusu: 6112 sayılı Kanun&#x2019;un 8&#x2019;inci maddesinin ihlali nedeniyle &#x130;dari Para Cezası</div>
<div id="content"><p>İzleme ve Değerlendirme Dairesi Başkanlığının yazısına konu yayın incelenmiştir; ağır ihlal şikâyeti.</p></div>
</section></article>"""


class RtukTest(_Istemci):
    modul = rtuk

    def test_suzgecsiz_liste_get_suzgecli_form_post(self):
        sahte = self.istemci(lambda *a: RTUK_LISTE)
        out = rtuk.search({"page": 2})
        self.assertEqual(sahte.cagrilar[-1][:3], ("GET", "/ust-kurul-kararlari", {"page": 2}))
        self.assertEqual(out["results"][1]["citation"],
                         "RTÜK Üst Kurulu, 27.11.2025 tarihli 2025/46 sayılı toplantı, 9 sayılı karar")
        self.assertEqual(out["results"][0]["toplanti_tarihi"], "05.11.2026")
        self.assertIn("Yayın Lisansı", out["results"][0]["konu"])
        rtuk.search({"query": "ihlal", "date_from": "2025-01-01"})
        yontem, yol, _, form = sahte.cagrilar[-1]
        self.assertEqual((yontem, yol), ("POST", "/ust-kurul-kararlari"))
        self.assertIn(("KararMetin", "ihlal"), form)
        self.assertIn(("ToplantiBaslangic", "2025-01-01"), form)

    def test_gecersiz_bicimler(self):
        self.assertEqual(rtuk.search({"toplanti_no": "46"})["error_code"], "INVALID_ARGUMENT")
        self.assertEqual(rtuk.search({"date_from": "01.01.2025"})["error_code"], "INVALID_ARGUMENT")
        self.assertEqual(rtuk.get({"id": "../x"})["error_code"], "INVALID_ARGUMENT")

    def test_getir_turkce_ve_kunye(self):
        self.istemci(lambda *a: RTUK_KARAR)
        out = rtuk.get({"id": "20634"})
        self.assertEqual(out["citation"], "RTÜK Üst Kurulu, 27.11.2025 tarihli 2025/46 sayılı toplantı, 9 sayılı karar")
        for h in HARFLER:
            self.assertIn(h, out["text"])

    def test_erisilemez(self):
        self.istemci(_hata(502))
        self.erisilemez_mi(rtuk.search({}))
        self.erisilemez_mi(rtuk.get({"id": "20634"}))


# --------------------------------------------------------------------------- #
# Sayıştay Temyiz Kurulu                                                       #
# --------------------------------------------------------------------------- #
SAYISTAY_SAYFA = '<form><input name="__RequestVerificationToken" type="hidden" value="JETON-1" /></form>'
SAYISTAY_LISTE = {"data": [{"Id": 32630, "TEMYIZTUTANAKTARIHI": "20.05.2026", "ILAMDAIRESI": 7,
                            "TEMYIZKARAR": "...ihale süreci başlatıldığını..."}],
                   "draw": 1, "recordsTotal": 5919, "recordsFiltered": 1}
SAYISTAY_KARAR = """<div class="row"><div class="col-3">Kamu &#x130;daresi</div>
<div class="col-9">Belediyeler ve Ba&#x11F;l&#x131; &#x130;dareler</div></div>
<div class="row"><div class="col-3">Y&#x131;l&#x131;</div><div class="col-9">2023</div></div>
<div class="row"><div class="col-3">Daire</div><div class="col-9">7</div></div>
<div class="row"><div class="col-3">Dosya No</div><div class="col-9">55299</div></div>
<div class="row"><div class="col-3">Tutanak No</div><div class="col-9">59354</div></div>
<div class="row"><div class="col-3">Tutanak Tarihi</div><div class="col-9">20.05.2026</div></div>
<div class="row"><div class="col-3">Konu</div><div class="col-9">&#xC7;e&#x15F;itli Konular</div></div>
<div class="row"><hr class="col-12" /><div class="text-justify" id="metin">Konu: Belediyeye teslim edilen
kabinlerin ihmalen kaybedilmesi suretiyle kamu zarar&#x131;na sebebiyet verilmesi. &#x130;lam&#x131;n 1&#x2019;inci
maddesiyle; ağır kusur, şartlı ödeme...</div><hr /></div>"""


class SayistayTest(_Istemci):
    modul = sayistay

    def setUp(self):
        sayistay._jeton.update(deger="", zaman=0.0)
        self.addCleanup(sayistay._jeton.update, deger="", zaman=0.0)

    def test_sayfanin_kendi_formu_jeton_ile(self):
        def yanit(yontem, yol, params, form):
            if yontem == "GET":
                return SAYISTAY_SAYFA
            return json.dumps(SAYISTAY_LISTE)
        sahte = self.istemci(yanit)
        out = sayistay.search({"query": "ihale", "daire": 7})
        self.assertEqual([c[:2] for c in sahte.cagrilar], [("GET", "/KararlarTemyiz"),
                                                          ("POST", "/KararlarTemyiz/DataTablesList")])
        form = dict(sahte.cagrilar[1][3])
        self.assertEqual(form["__RequestVerificationToken"], "JETON-1")
        self.assertEqual((form["KararlarTemyizAra.TEMYIZKARAR"], form["KararlarTemyizAra.ILAMDAIRESI"]), ("ihale", "7"))
        r = out["results"][0]
        self.assertEqual(r["citation"], "Sayıştay Temyiz Kurulu, 20.05.2026 tarihli karar, 7. Daire ilamı üzerine")
        self.assertIn("başlatıldığını", r["excerpt"])
        sayistay.search({"query": "kira"})                    # jeton bir süre saklanır: sayfa yeniden okunmaz
        self.assertEqual([c[0] for c in sahte.cagrilar].count("GET"), 1)

    def test_suresi_gecen_jeton_bir_kez_yenilenir(self):
        sayac = {"post": 0}

        def yanit(yontem, yol, params, form):
            if yontem == "GET":
                return SAYISTAY_SAYFA
            sayac["post"] += 1
            if sayac["post"] == 1:
                raise net.HttpError(400, "https://www.sayistay.gov.tr" + yol, b"")
            return json.dumps(SAYISTAY_LISTE)
        sahte = self.istemci(yanit)
        self.assertEqual(len(sayistay.search({"query": "x"})["results"]), 1)
        self.assertEqual([c[0] for c in sahte.cagrilar], ["GET", "POST", "GET", "POST"])

    def test_418_erisilemez(self):
        def yanit(yontem, yol, params, form):
            if yontem == "GET":
                return SAYISTAY_SAYFA
            raise net.HttpError(418, "https://www.sayistay.gov.tr" + yol, b"")
        self.istemci(yanit)
        self.erisilemez_mi(sayistay.search({"query": "x"}))

    def test_gecersiz(self):
        self.assertEqual(sayistay.search({"daire": 9})["error_code"], "INVALID_ARGUMENT")
        self.assertEqual(sayistay.search({"year": "yirmi"})["error_code"], "INVALID_ARGUMENT")
        self.assertEqual(sayistay.get({"id": "abc"})["error_code"], "INVALID_ARGUMENT")

    def test_getir_tam_kunye_ve_turkce(self):
        sahte = self.istemci(lambda *a: SAYISTAY_KARAR)
        out = sayistay.get({"id": "https://www.sayistay.gov.tr/KararlarTemyiz/Detay/32630/"})
        self.assertEqual(sahte.cagrilar[0][1], "/KararlarTemyiz/Detay/32630/")
        self.assertEqual(out["citation"], "Sayıştay Temyiz Kurulu, 20.05.2026 tarihli ve 59354 sayılı tutanak "
                                          "(7. Daire, Dosya No: 55299, Yılı: 2023)")
        self.assertEqual(out["kamu_idaresi"], "Belediyeler ve Bağlı İdareler")
        for h in HARFLER:
            self.assertIn(h, out["text"])


# --------------------------------------------------------------------------- #
# Reklam Kurulu                                                                #
# --------------------------------------------------------------------------- #
REKLAM_SAYFA = ("<p>08\xa0Ekim\xa02026 tarihli 374\xa0Sayılı Reklam Kurulu Toplantısı Basın Bültenine buradan "
                '<a href="https://ticaret.gov.tr/data/5d1c9edd13b87615344cd4c8/374. RK Basın Bülteni.pdf">ulaşabilirsiniz.</a><br />'
                "372 Sayılı Reklam Kurulu Toplantısı Basın Bültenine buradan "
                '<a href="https://ticaret.gov.tr/data/5d1c9edd13b87615344cd4c8/_372_Reklam_Kurulu_Basin_Bulteni.docx">ulaşabilirsiniz.</a><br />'
                "152 Sayılı Reklam Kurulu Toplantısı Basın Bültenine buradan "
                '<a href="https://ticaret.gov.tr/data/5d1c9edd13b87615344cd4c8/152.doc">ulaşabilirsiniz.</a></p>')
ESKI_BICIM = ("T.C. GÜMRÜK VE TİCARET BAKANLIĞI\nREKLAM KURULU\n13.05.2008 TARİHİNDE YAPILAN TOPLANTI\n"
              "1) 2008/104- Şikâyet edilen ağır iddialı reklam; İstanbul'daki firmanın ürünü hakkında.\n"
              "Karar: durdurma cezası.\n2) 2008/105- İkinci dosya; şüpheli indirim ilanı.\n")


def _docx(paragraflar):
    xml = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
           + "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % p for p in paragraflar) + "</w:body></w:document>")
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", xml)
    return b.getvalue()


YENI_DOCX = _docx(["T.C. TİCARET BAKANLIĞI", "Toplantı Tarihi : 12 Şubat 2019", "Toplantı Sayısı : 372",
                   "1)", "Dosya No: 2019/88", "Şikayet Edilen: Örnek Gıda Ltd. Şti.",
                   "Tespitler: ağır yanıltıcı ifade; İnternet sitesinde şüpheli sağlık beyanı.",
                   "Karar: idari para cezası.", "2)", "Dosya No: 2019/90",
                   "Şikayet Edilen: Başka Işık A.Ş.", "Karar: durdurma."])


class ReklamTest(_Istemci):
    modul = reklam_kurulu

    def test_bultenler_toplanti_tarih_bicim(self):
        b = reklam_kurulu.bultenler(REKLAM_SAYFA)
        self.assertEqual([x["toplanti"] for x in b], ["374", "372", "152"])
        self.assertEqual(b[0]["tarih"], "08.10.2026")
        self.assertEqual(b[0]["bicim"], "pdf")
        self.assertEqual(b[0]["url"], "https://ticaret.gov.tr/data/5d1c9edd13b87615344cd4c8/374.%20RK%20Bas%C4%B1n%20B%C3%BClteni.pdf")
        self.assertEqual((b[1]["tarih"], b[1]["bicim"]), ("", "docx"))

    @unittest.skipUnless(textx.HAS_PYPDF, "pypdf yok")
    def test_pdf_bulteni_dosya_dosya_turkce(self):
        with open(os.path.join(FIX, "reklam_374_s1.pdf"), "rb") as f:
            text, nasil = reklam_kurulu.metin(f.read(), "pdf")
        self.assertEqual(nasil, "pdf")
        for h in HARFLER:
            self.assertIn(h, text)
        kayit = reklam_kurulu.kayitlar({"toplanti": "374", "tarih": "08.10.2026", "url": "https://ticaret.gov.tr/x.pdf"},
                                       text, nasil)
        ilk = kayit[0]
        self.assertEqual(ilk["ref"], "reklam_kurulu:374:2026/1294")
        self.assertEqual(ilk["citation"], "Reklam Kurulu, 08.10.2026 tarihli 374 sayılı toplantı, Dosya No: 2026/1294")
        self.assertEqual(ilk["date"], "2026-10-08")
        self.assertTrue(ilk["title"].startswith("Tt Mobil İletişim Hizmetleri A.Ş."))

    def test_docx_bulteni_bas_tarihi_ay_adiyla(self):
        text, nasil = reklam_kurulu.metin(YENI_DOCX, "docx")
        self.assertEqual(nasil, "docx")
        for h in HARFLER:
            self.assertIn(h, text)
        kayit = reklam_kurulu.kayitlar({"toplanti": "372", "tarih": "", "url": "u"}, text, nasil)
        self.assertEqual([k["ref"] for k in kayit], ["reklam_kurulu:372:2019/88", "reklam_kurulu:372:2019/90"])
        self.assertEqual(kayit[0]["citation"], "Reklam Kurulu, 12.02.2019 tarihli 372 sayılı toplantı, Dosya No: 2019/88")
        self.assertIn("Başka Işık A.Ş.", kayit[1]["title"])

    def test_zip_icindeki_docx(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("193 Basin Bulteni.docx", YENI_DOCX)
        text, nasil = reklam_kurulu.metin(b.getvalue(), "zip")
        self.assertEqual(nasil, "zip/docx")
        self.assertIn("Işık", text)

    def test_bozuk_zip_uyesi_bulteni_durdurmaz(self):
        # G3: gerçek ZIP içinde CRC'si tutmayan dosya: bülten "metin okunamadı" kalır, tarama sürer.
        veri = b"%PDF-1.4 bozulacak bulten verisi " * 20
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w", zipfile.ZIP_STORED) as z:
            z.writestr("193 Basin Bulteni.pdf", veri)
        bozuk = b.getvalue().replace(veri[:40], b"X" + veri[1:40], 1)
        self.assertEqual(reklam_kurulu.metin(bozuk, "zip"), ("", "zip içinde bozuk dosya"))

        sayfa = REKLAM_SAYFA.replace("374. RK Basın Bülteni.pdf", "374.zip")

        def yanit(yontem, yol, params, form):
            if yol == reklam_kurulu.SAYFA:
                return sayfa
            if yol.endswith(".zip"):
                return bozuk
            if yol.endswith(".docx"):
                return YENI_DOCX
            return b"\xd0\xcf\x11\xe0 bozuk"
        self.istemci(yanit)
        idx = {}

        class Indeks:
            def exists_prefix(self, onek):
                return any(r.startswith(onek) for r in idx)

            def upsert(self, d):
                idx[d["ref"]] = d

        out = reklam_kurulu.crawl(Indeks(), limit=2, log=lambda m: None)
        self.assertEqual(out["bulten"], 2)
        self.assertEqual(idx["reklam_kurulu:374:bulten"]["meta"]["metin"], "yok")
        self.assertIn("reklam_kurulu:372:2019/88", idx)                  # sonraki bülten okundu

    def test_ic_ice_zip_okunmaz(self):
        ic = io.BytesIO()
        with zipfile.ZipFile(ic, "w") as z:
            z.writestr("a.zip", b"PK")
        dis = io.BytesIO()
        with zipfile.ZipFile(dis, "w") as z:
            z.writestr("b.docx", ic.getvalue())        # adı docx, içi belge olmayan zip
        self.assertEqual(reklam_kurulu.metin(dis.getvalue(), "zip"), ("", "zip içinde okunur bülten yok"))

    @unittest.skipUnless(textx.HAS_OLEFILE, "olefile yok")
    def test_doc_bulteni_turkce(self):
        with open(os.path.join(FIX, "epdk_4032.doc"), "rb") as f:
            text, nasil = reklam_kurulu.metin(f.read(), "doc")
        self.assertEqual(nasil, "doc")
        for h in HARFLER:
            self.assertIn(h, text)

    def test_eski_bicim_ve_bulten_basi_tarihi(self):
        kayit = reklam_kurulu.kayitlar({"toplanti": "152", "tarih": "", "url": "u"}, ESKI_BICIM, "doc")
        self.assertEqual([k["ref"] for k in kayit], ["reklam_kurulu:152:2008/104", "reklam_kurulu:152:2008/105"])
        self.assertEqual(kayit[0]["date"], "2008-05-13")
        self.assertIn("durdurma cezası", kayit[0]["body"])

    def test_tarama_yalniz_yeni_ve_sinirli(self):
        def yanit(yontem, yol, params, form):
            if yol == reklam_kurulu.SAYFA:
                return REKLAM_SAYFA
            if yol.endswith(".docx"):
                return YENI_DOCX
            if yol.endswith(".doc"):
                return b"\xd0\xcf\x11\xe0 bozuk"
            raise AssertionError("bilinen bülten yeniden indirildi: %s" % yol)
        sahte = self.istemci(yanit)

        class Indeks:
            def __init__(self):
                self.belgeler = {"reklam_kurulu:374:2026/1294": {}}

            def exists_prefix(self, onek):
                return any(r.startswith(onek) for r in self.belgeler)

            def upsert(self, d):
                self.belgeler[d["ref"]] = d

        idx = Indeks()
        out = reklam_kurulu.crawl(idx, limit=1, log=lambda m: None)
        self.assertEqual((out["bulten"], out["indexed"]), (1, 2))         # 374 biliniyor, sınır 1: yalnız 372
        self.assertIn("reklam_kurulu:372:2019/90", idx.belgeler)
        out = reklam_kurulu.crawl(idx, limit=5, log=lambda m: None)
        self.assertEqual(out["metinsiz"], 1)                               # 152 okunamadı: kendi kaydı olur
        self.assertEqual(idx.belgeler["reklam_kurulu:152:bulten"]["meta"]["metin"], "yok")
        out = reklam_kurulu.crawl(idx, limit=5, log=lambda m: None)
        self.assertEqual(out["bulten"], 0)                                 # bir daha indirilmez
        self.assertEqual(sum(1 for c in sahte.cagrilar if c[1] != reklam_kurulu.SAYFA), 2)

    def test_canli_getir_dosya_ve_erisilemez(self):
        def yanit(yontem, yol, params, form):
            return REKLAM_SAYFA if yol == reklam_kurulu.SAYFA else YENI_DOCX
        self.istemci(yanit)
        out = reklam_kurulu.get({"id": "reklam_kurulu:372:2019/90"})
        self.assertEqual(out["citation"], "Reklam Kurulu, 12.02.2019 tarihli 372 sayılı toplantı, Dosya No: 2019/90")
        self.assertIn("Işık", out["text"])
        self.assertEqual(reklam_kurulu.get({"id": "372:2019/1"})["error_code"], "NOT_FOUND")
        self.assertEqual(reklam_kurulu.get({"id": "999"})["error_code"], "NOT_FOUND")
        self.assertEqual(reklam_kurulu.get({"id": "x"})["error_code"], "INVALID_ARGUMENT")
        self.istemci(_hata(500))
        self.erisilemez_mi(reklam_kurulu.get({"id": "372"}))

    def test_baglantisiz_liste_sayfasi_erisilemez(self):
        # G2: sayfa cevap verdi ama bülten bağlantısı yok: yapı değişmiş, NOT_FOUND değil.
        self.istemci(lambda *a: "<html><body>Sayfa yenilendi</body></html>")
        self.erisilemez_mi(reklam_kurulu.get({"id": "374"}), "UPSTREAM_FORMAT")


# --------------------------------------------------------------------------- #
# Sunucu: kurum listesi, yerel indeks kurumu                                   #
# --------------------------------------------------------------------------- #
YENI = {"tihek": "canlı", "tbb_disiplin": "canlı", "rtuk": "canlı", "sayistay": "canlı",
        "reklam_kurulu": "yerel indeks"}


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
            self.assertIn(anahtar, liste)
            self.assertEqual(liste[anahtar]["tur"], tur, anahtar)
            self.assertTrue(liste[anahtar]["homepage"].startswith("https://"), anahtar)
            self.assertTrue(liste[anahtar]["label"], anahtar)
        self.assertNotIn("kamu_denetciligi", liste)
        self.assertEqual(liste["rekabet"]["tur"], "canlı + yerel indeks")

    def test_yerel_kurum_bos_indeks_bos_liste_degil(self):
        out = server.t_kurum_ara({"kurum": "reklam_kurulu", "query": "yanıltıcı reklam"})
        self.assertEqual(out["error_code"], "INDEX_EMPTY")
        self.assertTrue(out["unavailable"])
        self.assertNotIn("results", out)

    def test_yerel_kurum_indeksten_aranir_ve_getirilir(self):
        text, nasil = reklam_kurulu.metin(YENI_DOCX, "docx")
        idx = server._index
        for k in reklam_kurulu.kayitlar({"toplanti": "372", "tarih": "", "url": "https://ticaret.gov.tr/x.docx"},
                                        text, nasil):
            idx.upsert(dict(k, subject="reklam_kurulu"))
        idx.upsert({"ref": "rekabet:1", "subject": "rekabet", "title": "Şüpheli sağlık beyanı", "body": "şüpheli sağlık beyanı",
                    "url": "u", "lang": "tr", "date": "2026-01-01", "status": "", "court": "", "citation": "R"})
        idx.db.commit()
        idx.reindex_fts()
        out = server.t_kurum_ara({"kurum": "reklam_kurulu", "query": "şüpheli sağlık beyanı"})
        refler = [r["ref"] for r in out["results"]]
        self.assertEqual(refler[0], "reklam_kurulu:372:2019/88")
        self.assertNotIn("rekabet:1", refler)                              # kurum süzgeci
        self.assertEqual(out["tur"], "yerel indeks")
        self.assertEqual(out["results"][0]["citation"],
                         "Reklam Kurulu, 12.02.2019 tarihli 372 sayılı toplantı, Dosya No: 2019/88")
        g = server.t_kurum_getir({"kurum": "reklam_kurulu", "id": "372:2019/88"})
        self.assertEqual(g["metin_kaynagi"], "yerel indeks")
        self.assertIn("İnternet sitesinde şüpheli", g["text"])
        with self.assertRaises(Exception):
            server.t_kurum_ara({"kurum": "reklam_kurulu"})                 # yerel aramada query gerekli


if __name__ == "__main__":
    unittest.main()
