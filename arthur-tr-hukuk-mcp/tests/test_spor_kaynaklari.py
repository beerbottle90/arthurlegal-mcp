"""T071: spor hukuku kaynakları (TFF Tahkim Kurulu, PFDK, AFDK canlı; CAS ve FIBA BAT yalnız sorulan karar; on kurum
yalnız bağlantı). Ağsız: sayfalar sentetik ve anonim (gerçek kişi adı yok), iskelet kurumların 07.12.2026 sayfalarından.

    PYTHONIOENCODING=utf-8 python -m unittest tests.test_spor_kaynaklari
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
import sources  # noqa: E402
from sources import cas, fiba_bat, spor_baglanti, spor_ortak, tff  # noqa: E402

DILLER = ("tr", "az", "en")


class SahteHttp:
    """Adaptörlerin kullandığı ``get_text`` ve ``get``; ``yanit(yol, params)`` cevabı verir ya da HttpError fırlatır."""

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


def _tff_satir(detay, kimlik, baslik, yayim, ozet):
    return ("""<table width="100%%" class="marginB mhsiTable" ><tr><td class="mhsiResimTd">
<a href='/default.aspx?pageID=%(d)s&ftxtID=%(k)s'><img src='x.gif'></a></td><td>
<table class="marginB altaBG"><tr><td class="siyah">
<span style="line-height: 17px;" class="yazi16px yaziTre b"><a href='/default.aspx?pageID=%(d)s&ftxtID=%(k)s'>
 %(b)s </a></span><br></td><td align="right"><span class="griTxt yazi10px yaziArial"> %(y)s </span></td></tr></table>
<div class="siyah"  style="padding-bottom: 8px"><a href='/default.aspx?pageID=%(d)s&ftxtID=%(k)s'>
 %(o)s </a></div></td></tr></table>""" % {"d": detay, "k": kimlik, "b": baslik, "y": yayim, "o": ozet})


TAHKIM_LISTE = "<html><body>" + "".join([
    _tff_satir(247, "900002", "Tahkim Kurulu Kararları - 04.12.2026", "4.12.2026",
               "TFF Tahkim Kurulu 04 Aral&#305;k 2026 g&uuml;nl&uuml; (66) sayılı toplantısında kararlar."),
    _tff_satir(247, "900001", "Tahkim Kurulu Kararları - 01.12.2026", "2.12.2026",
               "TFF Tahkim Kurulu 01 Aralık 2026 günlü (65) sayılı toplantısında kararlar."),
    # Another board's meeting on the same page: not this board's row.
    _tff_satir(246, "900003", "PFDK Kararları - 03.12.2026", "3.12.2026", "PFDK 27 sayılı toplantı."),
]) + "</body></html>"

TAHKIM_TOPLANTI = """<html><body><ul><li><a href="/x" title="Diğer Haberler">Diğer Haberler</a></li></ul>
<span style="line-height: 19px;" class="yazi18px yaziTre b detayBaslik">Tahkim Kurulu Kararları - 04.12.2026</span>
<div class="haberDetailsFont">
<p>TFF Tahkim Kurulu 04 Aralık 2026 günlü (66) sayılı toplantısında gündemindeki dosyaları inceleyerek aşağıdaki
kararları almıştır.(*)</p>
<p><strong>1.</strong> <strong>E.2026/449 &ndash; K.2026/938</strong></p>
<p>Örnek Spor Kulübü’nün Futbolcu A. B. ile arasındaki uyuşmazlığa ilişkin Uyuşmazlık Çözüm Kurulu kararına karşı
itirazı incelendi. Başvurunun reddine,</p>
<p>5. maddesi uyarınca oyçokluğuyla,</p>
<p><strong>2.</strong> <strong>E.2026/450 &ndash; K.2026/939</strong></p>
<p>Deneme Gençlik Kulübü’nün PFDK kararına karşı itirazı incelendi. Kararın onanmasına,</p>
<p>Karar verilmiştir.</p>
</div>
<div>Diğer Haberler</div><p>2. Bu bir haber başlığıdır</p>
</body></html>"""

PFDK_TOPLANTI = """<html><body>
<span class="yazi18px yaziTre b detayBaslik">PFDK Kararları - 03.12.2026</span>
<div class="haberDetailsFont"><p>Profesyonel Futbol Disiplin Kurulu 27 sayılı toplantısında aşağıdaki kararları
almıştır.</p>
<p>1- ÖRNEK A.Ş.’nin, 29.11.2026 tarihinde oynanan müsabakada çirkin ve kötü tezahürat nedeniyle para cezası ile
cezalandırılmasına,</p>
<p>2- DENEME FK’nın seyirci olaylarından dolayı cezalandırılmasına,</p>
</div></body></html>"""


def _cas_satir(href, baslik):
    return ('<a href="%s" target="_blank" b-x><div class="share-point-quick-link" b-x><div class="quick-link-image" b-x>'
            '<img src="/assets/img/files-icons/pdf.svg" alt="Icon document" b-x /></div>\n            '
            '<div class="quick-link-text" b-x><span b-x>%s</span></div></div></a>' % (href, baslik))


CAS_LISTE = ('<html><head><base href="/" /></head><body><h2>Recent decisions in English</h2>'
             + _cas_satir("generated\\assets\\lists\\aaa111\\Final Award CAS 10474 (for publ.).pdf",
                          "CAS 2024/A/10474 Örnek Kulüp SA v. Deneme AS")
             + _cas_satir("generated\\assets\\lists\\aaa111\\Laudo 12062 (for publ.).pdf",
                          "TAS 2025/A/12062 Club Ejemplo c. Federación &amp; Liga")
             + _cas_satir("generated\\assets\\lists\\aaa111\\Award 92-93.pdf",
                          "2024/ADD/92 International Federation v. Athlete A &amp; 2024/ADD/93 International "
                          "Federation v. Athlete B")
             + _cas_satir("generated\\assets\\lists\\bbb222\\Bulletin 2026.1_for_pub.pdf", "Bulletin 2026/1")
             + _cas_satir("\\generated\\assets\\pages\\index\\Code.pdf", "Download the Code 2025")
             + "</body></html>")


def _bat_kayit(no, tarih, taraflar, ozet, pdf):
    return ('<div class="_6nwioy6"><div class="_6nwioy6"><div class="_1d88n031 japnshg japnsh1f"> %s </div>'
            '<div class="_1d88n031 japnshg _1d88n032 japnsh1g" style="--x:1">%s</div></div>'
            '<div class="_1d88n031 japnsh7">%s</div><div class="_1d88n031 japnshf">%s</div></div></div>'
            '<a class="x1cw6f2" target="_blank" href="%s" download=""><div>Related Documents</div></a>'
            % (no, tarih, taraflar, ozet, pdf))


BAT_LISTE = ("<html><body><main>"
             + _bat_kayit("2401/25", "Nov 18, 2026", "Oyuncu A vs. Örnek Club",
                          "BAT 2401/25 (Oyuncu A vs. Örnek Club)\nThe Player filed a claim for outstanding salaries.",
                          "http://assets.fiba.basketball/image/upload/v1/aaa.pdf")
             + _bat_kayit("2329/25", "Nov 18, 2026", "Oyuncu B vs. Deneme BC",
                          "The Club argued force majeure.", "http://assets.fiba.basketball/image/upload/v1/bbb.pdf")
             + "</main></body></html>")


def _pdf_sonuc(metin):
    """``pdf_oku``'nun başarı biçimi; adaptörlerin PDF okuyucusunu ağsız yerine koyar."""
    def oku(http, yol, url, kurum):
        oku.cagrilar.append((yol, url))
        return metin, 3
    oku.cagrilar = []
    return oku


class Uyarilar(unittest.TestCase):
    def test_her_uyari_uc_dilde_ve_yer_tutucusuz(self):
        alan = {"adres": "https://ornek", "kurum_tr": "a", "kurum_az": "b", "kurum_en": "c", "neden_tr": "x",
                "neden_az": "y", "neden_en": "z", "adet": 3}
        for kod in spor_ortak.UYARILAR:
            u = spor_ortak.uyari(kod, **alan)
            for d in DILLER:
                self.assertTrue(u[d].strip(), (kod, d))
                self.assertNotIn("{", u[d], (kod, d))
        sekil = spor_ortak.uyari_alanlari([spor_ortak.uyari("S1", adres="https://ornek"), spor_ortak.uyari("S3")])
        self.assertEqual(set(sekil), {"uyarilar", "uyari", "uyari_diller"})
        self.assertEqual(set(sekil["uyari_diller"]), set(DILLER))
        self.assertIn("5894", sekil["uyari"])
        self.assertIn("HMK", spor_ortak.UYARILAR["S3"]["tr"].replace("Hukuk Muhakemeleri Kanunu", "HMK"))

    def test_kesinlik_notu_madde_metni_icin_canli_cagri_verir(self):
        self.assertEqual(spor_ortak.DAYANAK_5894["arac"], "tr_mevzuat_madde_getir")
        self.assertEqual(spor_ortak.DAYANAK_5894["number"], "5894")
        for kod in ("S2", "S3"):
            self.assertIn("mevzuat.gov.tr", spor_ortak.UYARILAR[kod]["tr"])


class IzinliAdres(unittest.TestCase):
    def test_yalniz_kendi_ana_bilgisayari_ve_yolu(self):
        izinli = spor_ortak.izinli
        yol = ("/generated/assets/lists/",)
        self.assertTrue(izinli("https://www.tas-cas.org/generated/assets/lists/a/b.pdf", "www.tas-cas.org", yol))
        for kotu in ("http://www.tas-cas.org/generated/assets/lists/a.pdf",
                     "https://evil.example/generated/assets/lists/a.pdf",
                     "https://www.tas-cas.org.evil.example/generated/assets/lists/a.pdf",
                     "https://www.tas-cas.org:8443/generated/assets/lists/a.pdf",
                     "https://u:p@www.tas-cas.org/generated/assets/lists/a.pdf",
                     "https://www.tas-cas.org/generated/assets/lists/../../en/a.pdf",
                     "https://www.tas-cas.org/generated/assets/lists/%2e%2e/x.pdf",
                     "https://www.tas-cas.org/en/jurisprudence/a.pdf", "", "javascript:alert(1)"):
            self.assertFalse(izinli(kotu, "www.tas-cas.org", yol), kotu)

    def test_ters_bolu_ve_denetim_karakteri_reddedilir(self):
        # Bazı sunucular ters bölüyü "/" gibi okur; ".." böyle geri açılmasın.
        yol = ("/generated/assets/lists/",)
        for kotu in ("https://www.tas-cas.org/generated/assets/lists/%5C..%5C..%5Cen/a.pdf",
                     "https://www.tas-cas.org/generated/assets/lists/..%5Cx.pdf",
                     "https://www.tas-cas.org/generated/assets/lists/a%0d%0aX:%20y/b.pdf",
                     "https://www.tas-cas.org/generated/assets/lists/a%00.pdf"):
            self.assertFalse(spor_ortak.izinli(kotu, "www.tas-cas.org", yol), kotu)

    def test_fifa_ve_uefa_kapali_yollari_okunmaz(self):
        # robots.txt'in kapattığı yollar ve belgelenmemiş arayüzler hiçbir modülün izin listesinde yok.
        for url in ("https://inside.fifa.com/api/x", "https://digitalhub.fifa.com/m/x.pdf",
                    "https://www.uefa.com/api/x"):
            self.assertFalse(spor_ortak.izinli(url, cas.HOST, cas.PDF_YOLLARI), url)
            self.assertFalse(spor_ortak.izinli(url, fiba_bat.PDF_HOST, fiba_bat.PDF_YOLLARI), url)


class TffKurullari(unittest.TestCase):
    def setUp(self):
        self.eski = tff._http

    def tearDown(self):
        tff._http = self.eski

    def _sahte(self, sayfalar):
        def yanit(yol, params):
            q = dict(params or [])
            anahtar = q.get("ftxtID") or "liste:%s" % q.get("pageID")
            if anahtar not in sayfalar:
                raise net.HttpError(503, "https://www.tff.org" + yol, b"")
            return sayfalar[anahtar]
        tff._http = SahteHttp(yanit)
        return tff._http

    def test_liste_toplantilari_ve_kunye(self):
        http = self._sahte({"liste:445": TAHKIM_LISTE})
        out = server.t_kurum_ara({"kurum": "tff_tahkim"})
        self.assertEqual(len(http.cagrilar), 1)
        self.assertEqual([r["id"] for r in out["results"]], ["900002", "900001"])
        ilk = out["results"][0]
        self.assertEqual((ilk["tarih"], ilk["toplanti_no"]), ("04.12.2026", "66"))
        self.assertEqual(ilk["citation"], "TFF Tahkim Kurulu, 04.12.2026 tarihli, 66 sayılı toplantı")
        self.assertEqual(ilk["source_url"], "https://www.tff.org/default.aspx?pageID=247&ftxtID=900002")
        self.assertIn("devlet kaynağı değil", out["nitelik"])
        self.assertEqual(out["dayanak_cagrisi"]["number"], "5894")
        self.assertEqual([u["kod"] for u in out["uyarilar"]], ["S1", "S3", "S9"])
        for d in DILLER:
            self.assertIn("5894", out["uyari_diller"][d])
        self.assertEqual(out["kurum"], "tff_tahkim")

    def test_yayim_gunu_degil_toplanti_gunu(self):
        sayfa = _tff_satir(246, "900010", "PFDK Kararları - 26.11.2026", "27.11.2026", "PFDK 25 sayılı toplantı.")
        self._sahte({"liste:238": sayfa})
        r = server.t_kurum_ara({"kurum": "tff_pfdk"})["results"][0]
        self.assertEqual((r["tarih"], r["yayim_tarihi"]), ("26.11.2026", "27.11.2026"))

    def test_sorgu_listede_yoksa_bos_degil_toplantilar_ve_yol(self):
        self._sahte({"liste:445": TAHKIM_LISTE})
        out = server.t_kurum_ara({"kurum": "tff_tahkim", "query": "Örnek Spor"})
        self.assertTrue(out["sorgu_listede_yok"])
        self.assertEqual(len(out["results"]), 2)
        self.assertIn("kurum_karari_getir", out["note"])

    def test_tarih_ve_sayi_suzgeci(self):
        self._sahte({"liste:445": TAHKIM_LISTE})
        self.assertEqual(server.t_kurum_ara({"kurum": "tff_tahkim", "toplanti_no": "65"})["total"], 1)
        self.assertEqual(server.t_kurum_ara({"kurum": "tff_tahkim", "date_from": "2026-12-02"})["total"], 1)
        self.assertEqual(server.t_kurum_ara({"kurum": "tff_tahkim", "date_from": "dün"})["error_code"],
                         "INVALID_ARGUMENT")

    def test_toplanti_icinde_arama_esas_karar_no(self):
        self._sahte({"900002": TAHKIM_TOPLANTI})
        out = server.t_kurum_getir({"kurum": "tff_tahkim", "id": "900002", "query": "E.2026/449"})
        self.assertEqual(out["karar_sayisi"], 2)          # "5. maddesi" yeni karar sayılmaz, haber listesi kesilir
        self.assertEqual(out["eslesen"], 1)
        k = out["kararlar"][0]
        self.assertEqual((k["sira"], k["esas_no"], k["karar_no"]), ("1", "2026/449", "2026/938"))
        self.assertEqual(k["citation"], "TFF Tahkim Kurulu, 04.12.2026 tarihli, 66 sayılı toplantı, E.2026/449, "
                                        "K.2026/938")
        self.assertIn("5. maddesi", k["metin"])
        self.assertEqual(out["source_url"], "https://www.tff.org/default.aspx?pageID=247&ftxtID=900002")
        self.assertEqual([u["kod"] for u in out["uyarilar"]], ["S1", "S3"])

    def test_disiplin_kurulu_numarali_karar_ve_yedi_gun_notu(self):
        self._sahte({"900020": PFDK_TOPLANTI})
        out = server.t_kurum_getir({"kurum": "tff_pfdk", "id": "900020", "query": "örnek a.ş."})
        self.assertEqual(out["eslesen"], 1)
        self.assertEqual(out["kararlar"][0]["citation"],
                         "TFF Profesyonel Futbol Disiplin Kurulu (PFDK), 03.12.2026 tarihli, 27 sayılı toplantı, "
                         "1 numaralı karar")
        self.assertEqual([u["kod"] for u in out["uyarilar"]], ["S1", "S2"])
        self.assertIn("yedi gün", out["uyari"])

    def test_sorgusuz_getir_sayfali_metin(self):
        self._sahte({"900002": TAHKIM_TOPLANTI})
        out = server.t_kurum_getir({"kurum": "tff_tahkim", "id": "900002"})
        self.assertIn("E.2026/449", out["text"])
        self.assertNotIn("haber başlığıdır", out["text"])

    def test_baska_kurulun_toplantisi_reddedilir(self):
        self._sahte({"900002": TAHKIM_TOPLANTI})
        out = server.t_kurum_getir({"kurum": "tff_pfdk", "id": "900002"})
        self.assertEqual(out["error_code"], "NOT_FOUND")

    def test_adres_yalniz_tff_ve_kurulun_sayfasi(self):
        http = self._sahte({"900002": TAHKIM_TOPLANTI})
        ok = server.t_kurum_getir({"kurum": "tff_tahkim",
                                   "id": "https://www.tff.org/default.aspx?pageID=247&ftxtID=900002"})
        self.assertEqual(ok["id"], "900002")
        for kotu in ("https://evil.example/default.aspx?pageID=247&ftxtID=900002",
                     "https://www.tff.org/default.aspx?pageID=999&ftxtID=900002", "../etc", "900002; x"):
            self.assertEqual(server.t_kurum_getir({"kurum": "tff_tahkim", "id": kotu})["error_code"],
                             "INVALID_ARGUMENT", kotu)
        self.assertEqual(len(http.cagrilar), 1)

    def test_erisilemez_bos_sonuc_degil_ve_uc_dilli_uyari(self):
        self._sahte({})
        out = server.t_kurum_ara({"kurum": "tff_afdk"})
        self.assertTrue(out["unavailable"])
        self.assertNotIn("results", out)
        self.assertIn("UYARI: veri çekilemedi", out["uyari"])
        self.assertIn("WARNING", out["uyari_diller"]["en"])

    def test_yapi_degisti_bos_sonuc_degil(self):
        self._sahte({"liste:623": "<html>bakım</html>"})
        out = server.t_kurum_ara({"kurum": "tff_afdk"})
        self.assertEqual(out["error_code"], "UPSTREAM_FORMAT")
        self.assertNotIn("results", out)


class Cas(unittest.TestCase):
    def setUp(self):
        self.eski = (cas._http, cas.pdf_oku)
        cas._http = SahteHttp(lambda yol, params: CAS_LISTE)

    def tearDown(self):
        cas._http, cas.pdf_oku = self.eski

    def test_liste_yalniz_karar_satirlari(self):
        satirlar = cas.liste_cozumle(CAS_LISTE)
        self.assertEqual([s["karar_no"] for s in satirlar], ["CAS 2024/A/10474", "TAS 2025/A/12062", "2024/ADD/92"])
        self.assertEqual(satirlar[2]["karar_nolari"], ["2024/ADD/92", "2024/ADD/93"])
        self.assertEqual(satirlar[0]["id"], "https://www.tas-cas.org/generated/assets/lists/aaa111/"
                                            "Final%20Award%20CAS%2010474%20(for%20publ.).pdf")
        self.assertEqual(satirlar[1]["baslik"], "TAS 2025/A/12062 Club Ejemplo c. Federación & Liga")
        self.assertEqual(satirlar[0]["citation"], satirlar[0]["baslik"])

    def test_basliksiz_baglanti_sonraki_satirin_basligini_almaz(self):
        # Başlıksız bir PDF bağlantısı, sonraki satırın başlığıyla eşleşip yanlış belgeyi karar gibi göstermemeli.
        sayfa = ('<html><body><a href="generated\\assets\\lists\\ccc333\\Media release.pdf"><img src="x.svg" /></a>'
                 + _cas_satir("generated\\assets\\lists\\aaa111\\Award 10474.pdf", "CAS 2024/A/10474 Örnek v. Deneme")
                 + "</body></html>")
        satirlar = cas.liste_cozumle(sayfa)
        self.assertEqual([s["id"] for s in satirlar],
                         ["https://www.tas-cas.org/generated/assets/lists/aaa111/Award%2010474.pdf"])

    def test_arama_tek_istek_ve_uyarilar(self):
        out = server.t_kurum_ara({"kurum": "cas", "query": "10474"})
        self.assertEqual(len(cas._http.cagrilar), 1)
        self.assertEqual(out["results"][0]["karar_no"], "CAS 2024/A/10474")
        self.assertEqual([u["kod"] for u in out["uyarilar"]], ["S4", "S5", "S9"])
        self.assertIn("Spor Tahkim Mahkemesi", out["uyari_diller"]["tr"])
        self.assertIn("Court of Arbitration for Sport", out["uyari_diller"]["en"])
        self.assertIn("devlet kaynağı değil", out["nitelik"])

    def test_bulunamayan_karar_yok_demek_degil(self):
        out = server.t_kurum_ara({"kurum": "cas", "query": "yokboyle"})
        self.assertEqual(out["total"], 0)
        self.assertIn("göstermez", out["not_bulunamadi"])

    def test_getir_karar_numarasiyla_ve_metin_icinde_arama(self):
        cas.pdf_oku = _pdf_sonuc("CAS 2024/A/10474\n\nAWARD\n\nThe Panel finds the appeal admissible.\n\n"
                                 "Costs are borne by the parties.")
        out = server.t_kurum_getir({"kurum": "cas", "id": "CAS 2024/A/10474", "query": "admissible"})
        self.assertEqual(out["citation"], "CAS 2024/A/10474 Örnek Kulüp SA v. Deneme AS")
        self.assertEqual(out["eslesmeler"][0]["bolum"], 1)
        self.assertEqual(cas.pdf_oku.cagrilar[0][0],
                         "/generated/assets/lists/aaa111/Final%20Award%20CAS%2010474%20(for%20publ.).pdf")
        self.assertIn("isvicre_federal", out["ilgili"])

    def test_getir_yalniz_cas_pdf_adresi(self):
        cas.pdf_oku = _pdf_sonuc("metin")
        for kotu in ("https://www.tas-cas.org/en/jurisprudence/recent-decisions",
                     "https://www.tas-cas.org/generated/assets/lists/a/b.html",
                     "https://jurisprudence.tas-cas.org/api/x.pdf", "file:///etc/passwd"):
            self.assertEqual(server.t_kurum_getir({"kurum": "cas", "id": kotu})["error_code"], "INVALID_ARGUMENT", kotu)
        self.assertEqual(cas.pdf_oku.cagrilar, [])

    def test_pdf_okunamazsa_uc_dilli_uyari(self):
        cas.pdf_oku = lambda http, yol, url, kurum: {"error": "x", "error_code": "UPSTREAM_UNAVAILABLE",
                                                     "unavailable": True, "source_url": url}
        out = server.t_kurum_getir({"kurum": "cas", "id": "https://www.tas-cas.org/generated/assets/lists/a/b.pdf"})
        self.assertTrue(out["unavailable"])
        self.assertIn("XƏBƏRDARLIQ", out["uyari_diller"]["az"])


class FibaBat(unittest.TestCase):
    def setUp(self):
        self.eski = (fiba_bat._http_liste, fiba_bat.pdf_oku)
        fiba_bat._http_liste = SahteHttp(lambda yol, params: BAT_LISTE)

    def tearDown(self):
        fiba_bat._http_liste, fiba_bat.pdf_oku = self.eski

    def test_liste_ve_kunye_tarihsiz(self):
        satirlar = fiba_bat.liste_cozumle(BAT_LISTE)
        self.assertEqual([s["karar_no"] for s in satirlar], ["BAT 2401/25", "BAT 2329/25"])
        self.assertEqual(satirlar[0]["citation"], "BAT 2401/25, Oyuncu A vs. Örnek Club")
        self.assertEqual(satirlar[0]["tarih_sayfada"], "18.11.2026")
        self.assertEqual(satirlar[0]["id"], "https://assets.fiba.basketball/image/upload/v1/aaa.pdf")

    def test_arama_ozet_icinde(self):
        out = server.t_kurum_ara({"kurum": "fiba_bat", "query": "force majeure"})
        self.assertEqual([r["karar_no"] for r in out["results"]], ["BAT 2329/25"])
        self.assertEqual([u["kod"] for u in out["uyarilar"]], ["S4", "S5", "S9"])

    def test_getir_pdf_adresi_http_de_https_okunur(self):
        fiba_bat.pdf_oku = _pdf_sonuc("BAT 2401/25\n\nARBITRAL AWARD\n\nThe claim is partially upheld.")
        out = server.t_kurum_getir({"kurum": "fiba_bat", "id": "http://assets.fiba.basketball/image/upload/v1/aaa.pdf",
                                    "query": "2401/25"})
        self.assertEqual(out["karar_no"], "BAT 2401/25")
        self.assertEqual(out["eslesmeler"][0]["bolum"], 1)
        self.assertEqual(fiba_bat.pdf_oku.cagrilar[0][1], "https://assets.fiba.basketball/image/upload/v1/aaa.pdf")

    def test_getir_yalniz_fiba_varlik_adresi(self):
        fiba_bat.pdf_oku = _pdf_sonuc("metin")
        for kotu in ("https://about.fiba.basketball/login.pdf", "https://assets.fiba.basketball/other/x.pdf",
                     "https://assets.fiba.basketball.evil.example/image/upload/x.pdf"):
            self.assertEqual(server.t_kurum_getir({"kurum": "fiba_bat", "id": kotu})["error_code"],
                             "INVALID_ARGUMENT", kotu)
        self.assertEqual(server.t_kurum_getir({"kurum": "fiba_bat", "id": "9999/25"})["error_code"], "NOT_FOUND")
        self.assertEqual(fiba_bat.pdf_oku.cagrilar, [])


class YalnizBaglanti(unittest.TestCase):
    ANAHTARLAR = ("fifa", "uefa", "isvicre_federal", "tff_uck", "tff_etik", "tff_kulup_lisans", "tff_doping",
                  "gsb_tahkim", "wada", "tdmk")

    def test_arama_ve_getir_resmi_sayfa_ve_neden_doner(self):
        for k in self.ANAHTARLAR:
            for out in (server.t_kurum_ara({"kurum": k, "query": "örnek"}),
                        server.t_kurum_getir({"kurum": k, "id": "örnek"})):
                self.assertEqual(out["tur"], "yalnız bağlantı", k)
                self.assertNotIn("results", out, k)          # 'karar yok' gibi okunamaz
                self.assertNotIn("unavailable", out, k)
                self.assertTrue(out["baglantilar"][0]["url"].startswith("https://"), k)
                self.assertTrue(out["neden"], k)
                self.assertEqual(out["uyarilar"][0]["kod"], "S8", k)
                for d in DILLER:
                    self.assertIn(out["baglantilar"][0]["url"], out["uyari_diller"][d], (k, d))
                self.assertEqual(out["kurum"], k)

    def test_istek_gondermez(self):
        for k in self.ANAHTARLAR:
            src = sources.get(k)
            self.assertIsNone(src.search, k)
            self.assertIsNone(src.get, k)
            self.assertFalse(src.crawlable, k)
        self.assertFalse(hasattr(spor_baglanti, "_http"))

    def test_isvicre_bağlayici_onerisi_ve_chatgpt_notu(self):
        out = server.t_kurum_ara({"kurum": "isvicre_federal"})
        self.assertEqual([u["kod"] for u in out["uyarilar"]], ["S8", "S7"])
        self.assertIn("OpenCaseLaw.ch", out["uyari"])
        self.assertIn("ChatGPT", out["uyari_diller"]["az"])
        self.assertIn("https://opencaselaw.ch/mcp/en/", [b["url"] for b in out["baglantilar"]])

    def test_dayanak_cagrilari(self):
        self.assertEqual(server.t_kurum_ara({"kurum": "gsb_tahkim"})["dayanak_cagrisi"]["madde_no"], ["ek 9", "ek 9/A"])
        self.assertEqual(server.t_kurum_ara({"kurum": "tdmk"})["dayanak_cagrisi"]["madde_no"], ["52"])
        self.assertIn("cas", server.t_kurum_ara({"kurum": "fifa"})["ilgili"])


class KurumListesi(unittest.TestCase):
    def test_spor_anahtarlari_tur_ve_nitelik(self):
        liste = {k["key"]: k for k in server.t_kurum_listesi({})["kurumlar"]}
        for k in ("tff_tahkim", "tff_pfdk", "tff_afdk", "cas", "fiba_bat"):
            self.assertEqual(liste[k]["tur"], "canlı", k)
            self.assertIn("devlet kaynağı değil", liste[k]["nitelik"], k)
            self.assertIn("query", liste[k]["get_params"], k)
        for k in YalnizBaglanti.ANAHTARLAR:
            self.assertEqual(liste[k]["tur"], "yalnız bağlantı", k)
            self.assertEqual(liste[k]["search_params"], [], k)
        self.assertEqual(sources.failed(), {})
        for k in ("tff_tahkim", "cas", "fiba_bat", "fifa"):
            self.assertIn(k, server.INSTRUCTIONS)
            self.assertIn(k, server.GUIDE)

    def test_kaynaklar_kendi_sinirinda(self):
        for host, alan in (("www.tff.org", "tff.org"), ("www.tas-cas.org", "tas-cas.org"),
                           ("about.fiba.basketball", "fiba.basketball"), ("assets.fiba.basketball", "fiba.basketball")):
            a = sinir.ayar(host)
            self.assertEqual(a["alan"], alan, host)
            self.assertGreaterEqual(a["aralik_s"], 2.0, host)
            self.assertLessEqual(a["gunluk"], 500, host)

    def test_istemciler_acik_ad_ve_yalniz_kendi_alani(self):
        for http, host in ((tff._http, "www.tff.org"), (cas._http, "www.tas-cas.org"),
                           (fiba_bat._http_liste, "about.fiba.basketball"), (fiba_bat._http_pdf, "assets.fiba.basketball")):
            self.assertEqual(http.headers["User-Agent"], net.ACIK_UA)
            self.assertTrue(http.allowed("https://%s/x" % host), host)
            self.assertFalse(http.allowed("https://evil.example/x"), host)

    def test_her_istemci_sertifikayi_dogrular(self):
        # test_net_guvenlik yalnız "_http" adlı istemciye bakar; FIBA'nın iki istemcisi de burada denetlenir.
        for mod in (tff, cas, fiba_bat):
            istemciler = [v for v in vars(mod).values() if isinstance(v, net.Http)]
            self.assertTrue(istemciler, mod.__name__)
            for http in istemciler:
                self.assertTrue(http.verify, mod.__name__)


if __name__ == "__main__":
    unittest.main()
