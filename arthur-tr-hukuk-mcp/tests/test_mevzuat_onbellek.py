"""Kanun metinlerinin kalıcı kaydı (mevzuat_onbellek, sources/rg_izi): ağsız, unittest.

    python -m unittest discover -s tests -p test_mevzuat_onbellek.py -v      # arthur-tr-hukuk-mcp'den
"""

from __future__ import annotations

import base64
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import mevzuat_onbellek as mo  # noqa: E402
from net import HttpError  # noqa: E402
from sources import anayasa as ay, bedesten_mevzuat as mv, resmi_gazete as rg, rg_izi  # noqa: E402

TR = timezone(timedelta(hours=3))
SIMDI = datetime(2026, 12, 28, 12, 0, tzinfo=TR).timestamp()
BUGUN = date(2026, 12, 28)
GUN = 86400.0
METIN = "\n\n".join("MADDE %d- (1) Bu Kanunun %d inci hükmü şöyledir." % (n, n) for n in range(1, 8))
DEGISTIREN = ("KANUN\n\nBAZI KANUNLARDA DEĞİŞİKLİK YAPILMASINA DAİR KANUN\n\nKanun No. 7599\n\n"
              "MADDE 1- 22/5/2003 tarihli ve 4857 sayılı İş Kanununun 3 üncü maddesinin birinci fıkrası aşağıdaki "
              "şekilde değiştirilmiştir.\n\n“(1) Bu fıkra, 5510 sayılı Kanun kapsamındakilere uygulanır.”\n\n"
              "MADDE 2- Bu Kanun yayımı tarihinde yürürlüğe girer.\n\nMADDE 3- Bu Kanun hükümlerini "
              "Cumhurbaşkanı yürütür.")


def _sayfa(*kalemler, bolum="KANUNLAR"):
    """Gerçek fihristin biçimi: başlık, bölüm, bağlantılı kalemler."""
    if not kalemler:
        bolum, kalemler = "TEBLİĞ", (("20260101-9.htm", "–– Bir Tebliğ"),)
    return ("<p><b>Tarihli ve 33400 Sayılı Resmî Gazete</b></p><p>%s</p>" % bolum
            + "".join('<p><a href="%s">%s</a></p>' % k for k in kalemler))


class Bedesten:
    """mv._call yerine: tek kanun, ağaç, tam metin ve düğümler; istekleri sayar."""

    def __init__(self):
        self.istek, self.metin, self.hata, self.tur, self.agac = [], METIN, {}, "KANUN", None

    def __call__(self, path, data, paging=False):
        ad = data.get("documentType") or path.rsplit("/", 1)[1]
        self.istek.append(ad)
        if ad in self.hata:
            raise self.hata[ad]
        if path == "/searchDocuments":
            return {"total": 1, "mevzuatList": [{
                "mevzuatId": "103054", "mevzuatNo": 4857, "mevzuatAdi": "İŞ KANUNU", "mevzuatTertip": 5,
                "mevzuatTur": {"name": self.tur}, "resmiGazeteTarihi": "2003-06-10", "resmiGazeteSayisi": "25134"}]}
        if path == "/mevzuatMaddeTree":
            return {"title": "4857", "children": [
                {"maddeId": "m%d" % n, "maddeNo": n, "title": "%d - Başlık %d" % (n, n)} for n in range(1, 8)]}
        if ad == "MADDE":
            n = int(data["id"][1:])
            metin = "MADDE %d- (1) Düğüm metni." % n
        else:
            metin = self.metin
        return {"content": base64.b64encode(metin.replace("\n\n", "<br><br>").encode("utf-8")), "mimeType": "text/html"}


class Gazete:
    """rg._http yerine: dosya adı -> gövde (metin) ya da durum kodu; listede olmayan mükerrer 404, gün boş sayfa."""

    def __init__(self):
        self.istek, self.sayfa, self.kod = [], {}, 0

    def request(self, _m, url, **_k):
        ad = url.rsplit("/", 1)[1]
        self.istek.append(ad)
        if self.kod:
            raise HttpError(self.kod, url, b"")
        c = self.sayfa.get(ad, 404 if "M" in ad else _sayfa())
        if isinstance(c, int):
            raise HttpError(c, url, b"")
        return 200, {"Content-Type": "text/html; charset=utf-8"}, c.encode("utf-8"), url


class Temel(unittest.TestCase):
    def setUp(self):
        self.dizin = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dizin, True)
        self.saat, self.bed, self.rg = SIMDI, Bedesten(), Gazete()
        self.yol = os.path.join(self.dizin, "mevzuat.db")
        for y in (mock.patch.dict(os.environ, {"MEVZUAT_ONBELLEK_PATH": self.yol, "RG_ONBELLEK_PATH": "off"}),
                  mock.patch.object(mo, "_simdi", lambda: self.saat), mock.patch("time.time", lambda: self.saat),
                  mock.patch.object(mv, "_call", self.bed), mock.patch.object(rg, "_http", self.rg),
                  mock.patch.object(rg_izi, "tetikle", lambda *_a, **_k: None)):
            y.start()
            self.addCleanup(y.stop)
        self.yeni_surec()
        self.addCleanup(self.yeni_surec)

    def yeni_surec(self):
        mv._CACHE.clear()
        mv._MADDE_KANUN.clear()
        rg_izi.sifirla()

    def oku_gazete(self, gunler=None):
        """Denetimi eş zamanlı yapar (canlıda arka plan iş parçacığı)."""
        if gunler is None:
            on, geri = mo.okunacak_gunler()
            gunler = on + geri
        with mock.patch.object(rg_izi, "GUNLUK_ISTEK", 10 ** 6):
            for d in gunler:
                rg_izi._gunu_oku(d, mv._kanunlari_unut)

    def madde(self, no="1", **ek):
        self.bed.istek.clear()
        return mv.article(dict({"number": "4857", "madde_no": no}, **ek))


class Saklama(Temel):
    def test_ilk_istek_diske_yazar_yeni_surecte_istek_gitmez(self):
        r = self.madde("1")
        self.assertEqual(self.bed.istek, ["searchDocuments", "mevzuatMaddeTree", "MEVZUAT"])
        self.assertTrue(r["complete"])
        self.assertEqual((mo.durum()["metin"], mo.durum()["agac"]), (1, 1))
        ilk = r["items"][0]
        self.yeni_surec()
        self.saat += 3600
        for n in range(1, 8):
            r = self.madde(str(n))
            self.assertTrue(r["items"][0]["ok"], n)
            self.assertEqual((self.bed.istek, r["requests"]), ([], 0))
        ayni = self.madde("1")["items"][0]
        self.assertEqual({k: v for k, v in ilk.items() if k != "cache_age_s"},
                         {k: v for k, v in ayni.items() if k != "cache_age_s"})
        self.assertEqual(ayni["cache_age_s"], 3600)

    def test_mevzuat_id_ve_oteki_araclar_kayittan(self):
        self.madde("1")
        self.yeni_surec()
        self.bed.istek.clear()
        self.assertIn("4857", mv.get({"mevzuat_id": "103054"})["citation"])
        self.assertTrue(mv.search_within({"mevzuat_id": "103054", "query": "hükmü"})["results"])
        self.assertTrue(mv.article({"mevzuat_id": "103054", "madde_no": "2"})["complete"])
        self.assertEqual(mv.toc({"number": "4857"})["total"], 8)
        self.assertEqual(self.bed.istek, [])

    def test_cekilme_tarihi_her_cevapta(self):
        r = self.madde("1")
        cekildi = r["fetched_at"]
        self.yeni_surec()
        self.oku_gazete()
        self.saat += 5 * 3600
        for cevap in (self.madde("2"), mv.get({"mevzuat_id": "103054"}),
                      mv.search_within({"mevzuat_id": "103054", "query": "hükmü"})):
            self.assertIn("28.12.2026 12:00", cevap["metin_cekildi"])
            self.assertEqual(cevap["fetched_at"], cekildi)     # cevabın saati değil, metnin saati

    def test_yedi_gun_denetim_tamken(self):
        self.madde("1")
        for g in (3, 6.9):
            self.saat = SIMDI + g * GUN
            self.oku_gazete()
            self.yeni_surec()
            self.madde("2")
            self.assertEqual(self.bed.istek, [], g)
        self.saat = SIMDI + 7 * GUN + 1
        self.oku_gazete()
        self.yeni_surec()
        r = self.madde("2")
        self.assertEqual(self.bed.istek, ["searchDocuments", "mevzuatMaddeTree", "MEVZUAT"])
        self.assertIn("04.01.2027", r["metin_cekildi"])

    def test_bellek_diskin_suresini_uzatmaz(self):
        self.madde("1")
        self.saat = SIMDI + 6.99 * GUN
        self.oku_gazete()
        self.yeni_surec()
        saat = [0.0]
        with mock.patch.object(mv._CACHE, "clock", lambda: saat[0]):
            self.madde("2")
            saat[0] = mv.DISK_BELLEK_S + 1
            self.saat += mv.DISK_BELLEK_S + 1
            self.madde("2")
        self.assertIn("MEVZUAT", self.bed.istek)

    def test_bos_ve_hatali_metin_saklanmaz(self):
        for metin in ("", "Sistem bakımda, lütfen sonra deneyiniz."):
            self.bed.metin = metin
            self.yeni_surec()
            r = self.madde("1")
            self.assertTrue(r["items"][0]["ok"])               # eskisi gibi düğümden okunur
            self.assertEqual(r["items"][0]["source"], "madde_node")
            self.assertEqual(mo.durum()["metin"], 0)
        self.bed.metin = ""
        self.yeni_surec()
        self.madde("1")
        self.madde("2")
        self.assertEqual(self.bed.istek, ["MADDE"])             # boş gelen tam metin her maddede yeniden istenmez

    def test_kaynak_hatasi_saklanmaz(self):
        self.bed.hata = {"MEVZUAT": HttpError(500, "x", b""), "MADDE": HttpError(500, "x", b"")}
        self.assertFalse(self.madde("1")["complete"])
        self.assertEqual(mo.durum()["metin"], 0)

    def test_yalniz_kanun_saklanir(self):
        self.bed.tur = "KKY"
        self.madde("1", types=["KKY"])
        self.assertEqual(self.bed.istek[-1], "MADDE")
        self.assertEqual((mo.durum()["metin"], mo.durum()["agac"], mo.durum()["kunye"]), (0, 0, 0))

    def test_kapali_ve_acilamayan_disk_canli_okur(self):
        bozuk = os.path.join(self.dizin, "bozuk.db")
        with open(bozuk, "wb") as f:
            f.write(b"sqlite degil" * 500)
        for yol in ("off", bozuk, os.path.join(self.dizin, "yok", "m.db")):
            with mock.patch.dict(os.environ, {"MEVZUAT_ONBELLEK_PATH": yol}), mock.patch("sys.stderr"):
                self.yeni_surec()
                r = self.madde("1")
                self.assertTrue(r["complete"], yol)
                self.assertEqual(self.bed.istek, ["searchDocuments", "mevzuatMaddeTree", "MADDE"])

    def test_yol_ayari(self):
        with mock.patch.dict(os.environ, {"MEVZUAT_ONBELLEK_PATH": "", "ICTIHAT_ONBELLEK_PATH":
                                          os.path.join(self.dizin, "ictihat.db")}):
            self.assertEqual(mo.yol(), os.path.join(self.dizin, "mevzuat.db"))
            with mock.patch.dict(os.environ, {"ICTIHAT_ONBELLEK_PATH": ""}):
                self.assertEqual(mo.yol(), "")

    def test_boyut_siniri_en_eskiyi_siler(self):
        with mock.patch.object(mo, "AZAMI_BAYT", 40_000):
            for n in range(10):
                self.saat += 1
                mo.yaz("METIN", str(n), str(n), str(n), {"text": base64.b64encode(os.urandom(8000)).decode()})
            self.assertEqual(mo.oku("METIN", "0", GUN), (None, False))
            self.assertIsNotNone(mo.oku("METIN", "9", GUN)[0])
        self.assertLess(os.path.getsize(self.yol), 40_000 * 5 // 4 + 65 * 4096)

    def test_arama_metni_yazilmaz(self):
        self.madde("1")
        mv.search_within({"mevzuat_id": "103054", "query": "gizlisorgu hükmü"})
        mv.search({"query": "gizlisorgu"})
        db = sqlite3.connect(self.yol)
        self.addCleanup(db.close)
        self.assertEqual({r[0] for r in db.execute("SELECT anahtar FROM kayit")}, {"103054", "4857|", "mid:103054"})
        with open(self.yol, "rb") as f:
            self.assertNotIn(b"gizlisorgu", f.read())


class ResmiGazete(Temel):
    def yayimla(self, gun="20261229", metin=DEGISTIREN):
        self.rg.sayfa[gun + ".htm"] = _sayfa((gun + "-1.htm", "7599 Bazı Kanunlarda Değişiklik Yapılmasına Dair Kanun"))
        self.rg.sayfa[gun + "-1.htm"] = metin.replace("\n\n", "<br><br>")

    def test_yayin_kaydi_hemen_dusurur_ve_uyari_cikar(self):
        self.madde("1")
        self.saat = SIMDI + GUN
        self.yayimla()
        self.oku_gazete()
        self.assertEqual((mo.durum()["metin"], mo.durum()["agac"], mo.durum()["kunye"]), (0, 0, 0))
        r = self.madde("1")                                      # bellek de düştü: yeniden alınır
        self.assertEqual(self.bed.istek, ["searchDocuments", "mevzuatMaddeTree", "MEVZUAT"])
        self.assertEqual(r["islenmemis_degisiklik"][0]["rg_date"], "2026-12-29")
        self.assertIn("20261229-1.htm", r["islenmemis_degisiklik"][0]["baglanti"])
        self.assertIn("henüz işlenmemiş", r["uyari"])
        self.assertEqual(set(r["uyari_diller"]), {"tr", "az", "en"})
        for cevap in (mv.get({"mevzuat_id": "103054"}), mv.search_within({"mevzuat_id": "103054", "query": "hükmü"})):
            self.assertTrue(cevap["islenmemis_degisiklik"])

    def test_islenmemis_degisiklik_varken_yedi_gun_beklenmez_islenince_uyari_kalkar(self):
        self.saat = SIMDI + GUN
        self.yayimla()
        self.oku_gazete()
        self.madde("1")
        self.saat += mv.TTL_METIN + 1
        self.bed.metin = METIN.replace("3 inci hükmü", "3 inci (Değişik:20/12/2026-7599/1 md.) hükmü")
        self.yeni_surec()
        self.oku_gazete()
        r = self.madde("3")
        self.assertEqual(self.bed.istek, ["MEVZUAT"])
        self.assertNotIn("islenmemis_degisiklik", r)
        self.assertNotIn("uyari", r)

    def test_ilgisiz_kanun_dusmez(self):
        self.madde("1")
        self.saat = SIMDI + GUN
        self.yayimla(metin=DEGISTIREN.replace("4857", "6098"))
        self.oku_gazete()
        self.yeni_surec()
        r = self.madde("2")
        self.assertEqual(self.bed.istek, [])
        self.assertNotIn("islenmemis_degisiklik", r)
        self.assertIn("arası sayıları", r["rg_denetimi"])

    def test_yalniz_anan_kanun_dusurur_uyari_uretmez(self):
        anilan, degisen = rg_izi.kanun_dokunan(DEGISTIREN)
        self.assertEqual((anilan, degisen), ({"4857", "5510"}, {"4857"}))

    def test_andlasma_kanunu_ve_bireysel_basvuru_okunmaz(self):
        self.rg.sayfa["20261228.htm"] = (
            _sayfa(("20261228-1.htm", "7598 Bir Anlaşmanın Onaylanmasının Uygun Bulunduğuna Dair Kanun"))
            + "<p>ANAYASA \nMAHKEMESİ KARARLARI</p><p>–– Anayasa Mahkemesinin 12/5/2026 Tarihli ve 2021/55302 Başvuru "
              "Numaralı Kararı</p>")
        self.oku_gazete([BUGUN])
        self.assertEqual(self.rg.istek, ["20261228.htm", "20261228M1.htm"])

    def test_mukerrer_okunur(self):
        self.rg.sayfa["20261228M1.htm"] = _sayfa(("20261228M1-1.htm", "7599 Bazı Kanunlarda Değişiklik"))
        self.rg.sayfa["20261228M1-1.htm"] = DEGISTIREN.replace("\n\n", "<br><br>")
        self.oku_gazete([BUGUN])
        self.assertIn("(Mükerrer)", mo.yayinlar("4857")[0]["rg"])

    def test_cb_karari_basliginda_kanun(self):
        self.madde("1")
        self.rg.sayfa["20261228.htm"] = _sayfa(
            ("20261228-5.pdf", "–– 4857 Sayılı İş Kanununa Ekli Listede Değişiklik Hakkında Karar (Karar Sayısı: 10115)"),
            bolum="CUMHURBAŞKANI KARARLARI")
        self.oku_gazete([BUGUN])
        self.assertEqual((mo.durum()["metin"], mo.yayinlar("4857")), (0, []))

    def test_gazete_okunamazsa_bugunku_alti_saat(self):
        self.madde("1")
        self.rg.kod = 503
        self.saat = SIMDI + mv.TTL_METIN - 60
        self.yeni_surec()
        r = self.madde("2")
        self.assertEqual(self.bed.istek, [])
        self.assertIn("yapılamadı", r["rg_denetimi"])
        self.saat = SIMDI + mv.TTL_METIN + 60
        self.yeni_surec()
        self.assertTrue(self.madde("2")["complete"])
        self.assertEqual(self.bed.istek, ["MEVZUAT"])

    def test_gazete_ve_bedesten_yokken_eski_metin_verilmez(self):
        self.madde("1")
        self.saat = SIMDI + 2 * GUN
        self.yeni_surec()
        self.bed.hata = {k: HttpError(503, "x", b"") for k in ("searchDocuments", "mevzuatMaddeTree", "MEVZUAT", "MADDE")}
        with self.assertRaises(mv.McpError):
            self.madde("2")

    def test_eksik_gun_varsa_denetim_tam_degil(self):
        self.madde("1")
        self.saat = SIMDI + GUN
        on, geri = mo.okunacak_gunler()
        self.assertEqual((len(on), len(geri)), (3, mo.GERIYE_GUN - 2))
        self.oku_gazete(on + geri[:-1])
        self.assertEqual(mo.oku("METIN", "103054", mv.TTL_METIN), (None, True))
        self.oku_gazete(geri[-1:])
        self.assertIsNotNone(mo.oku("METIN", "103054", mv.TTL_METIN)[0])
        self.saat += mo.BUGUN_OMRU_S + 1                          # bugünün fihristi eskidi
        self.assertEqual(mo.oku("METIN", "103054", mv.TTL_METIN), (None, True))

    def test_bakim_sayfasi_gun_okunmus_saymaz(self):
        self.rg.sayfa["20261228.htm"] = "<p>Bakım çalışması</p>"
        with self.assertRaises(rg_izi._Okunamadi):
            self.oku_gazete([BUGUN])
        self.assertEqual(mo.durum()["rg_gun"], 0)

    def test_metni_okunamayan_yayin_soylenir_ve_sinirli_denenir(self):
        self.madde("1")
        self.yayimla("20261228", metin="tarama")
        for _ in range(6):
            self.oku_gazete([BUGUN])
            self.saat += 12 * 3600
        self.assertEqual(self.rg.istek.count("20261228-1.htm"), mo.DENEME_AZAMI)
        self.oku_gazete()
        self.assertEqual(mo.oku("METIN", "103054", mv.TTL_METIN), (None, True))    # o gün alınan metin doğrulanamaz
        self.yeni_surec()
        self.assertIn("Metni okunamayan yayınlar: RG 28.12.2026", self.madde("1")["rg_denetimi"])
        self.assertTrue(mo.durum()["rg_denetimi_tam"])                             # sonraki metinler için engel değil


class AymIptali(Temel):
    KONU = {"id": "u1", "kararNo": "2026/105", "kararTuruDosyaSonucuLabel": "Esas - İptal"}

    def setUp(self):
        super().setUp()
        with open(os.path.join(HERE, "fixtures", "aym_2025_164_iptal.txt"), encoding="utf-8") as f:
            self.karar = f.read()
        self.rg.sayfa["20261228.htm"] = _sayfa(
            ("20261228-2.pdf", "–– Anayasa Mahkemesinin 13/5/2026 Tarihli ve E: 2025/164, K: 2026/105 Sayılı Kararı"),
            bolum="ANAYASA \nMAHKEMESİ KARARLARI")

    def banka(self, satir):
        def post(_url, govde, **_k):
            if satir is None:
                return {"data": []}
            return {"data": [dict(satir, icerik=self.karar.replace("\n", "<br>")) if govde.get("id") else satir]}
        return mock.patch.object(ay._http, "post_json", post)

    def test_iptal_edilen_kanun(self):
        with self.banka(self.KONU):
            self.oku_gazete([BUGUN])
        y = mo.yayinlar("2942")
        self.assertEqual((y[0]["tur"], y[0]["isaret"]), ("AYM kararı", "2026/105"))
        self.assertEqual((mo.yayinlar("6216"), mo.yayinlar("6487")), ([], []))
        self.assertEqual(mo.islenmemis(y, "[1] Anayasa Mahkemesinin E.: 2025/164, K.: 2026/105 sayılı Kararı"), [])
        self.assertEqual(mo.islenmemis(y, "K.: 2026/1055"), y)
        self.assertNotIn("20261228-2.pdf", self.rg.istek)          # taranmış PDF istenmez

    def test_cogul_iptal_ve_okunamayan_hukum(self):
        cogul = ("IV. HÜKÜM\n\n21/11/2012 tarihli ve 6361 sayılı Kanun’a 8/4/2022 tarihli ve 7394 sayılı Kanun’un 34. "
                 "maddesiyle eklenen geçici 9. maddede yer alan ibarelerin Anayasa’ya aykırı olduklarına ve İPTALLERİNE")
        self.assertEqual(rg_izi.aym_dokunan(cogul), ({"6361", "7394"}, {"6361"}))
        self.karar = "IV. HÜKÜM\n\nMetin eksik."
        with self.banka(self.KONU):
            self.assertIsNone(rg_izi._aym_oku("2026/105"))      # etiket iptal diyor, metin doğrulamıyor

    def test_6216_dayanak_olarak_anilinca_degismis_sayilmaz(self):
        usul = "30/3/2011 tarihli ve 6216 sayılı Anayasa Mahkemesinin Kuruluşu ve Yargılama Usulleri Hakkında Kanun’un "
        # K. 2026/149 ve K. 2024/80: ibare 6216 m. 43/4 gereğince iptal ediliyor
        hukum = ("V. HÜKÜM\n\n9/6/1932 tarihli ve 2004 sayılı Kanun’un 288. maddesinin altıncı fıkrasında yer alan;\n"
                 "A. “…tedbirlere…” ibaresinin Anayasa’ya aykırı olduğuna ve İPTALİNE,\nB. “…ve…” ibaresinin " + usul
                 + "43. maddesinin (4) numaralı fıkrası %s İPTALİNE, iptal hükümlerinin Anayasa’nın 153. maddesinin üçüncü "
                   "fıkrası ile 6216 sayılı Kanun’un 66. maddesinin (3) numaralı fıkrası gereğince DOKUZ AY SONRA "
                   "YÜRÜRLÜĞE GİRMESİNE")
        for bag in ("gereğince", "uyarınca"):
            self.assertEqual(rg_izi.aym_dokunan(hukum % bag), ({"2004", "6216"}, {"2004"}))
        # 6216'nın kendi kuralı iptal edilirse değişmiş sayılır
        kendi = "V. HÜKÜM\n\n" + usul + ("50. maddesinin (1) numaralı fıkrasının birinci cümlesinin Anayasa’ya aykırı "
                                         "olduğuna ve İPTALİNE, ikinci cümlesinin 6216 sayılı Kanun’un 43. maddesinin (4) "
                                         "numaralı fıkrası gereğince İPTALİNE")
        self.assertEqual(rg_izi.aym_dokunan(kendi), ({"6216"}, {"6216"}))

    def test_esas_numarasi_karar_numarasi_sayilmaz(self):
        y = [{"isaret": "2026/48"}]
        for metin in ("E.: 2026/48, K.: 2026/90 sayılı Kararı", "E.:2026/48; K.:2026/90", "E: 2026/48, K: 2026/90"):
            self.assertEqual(mo.islenmemis(y, metin), y, metin)
        for metin in ("E.: 2025/7, K.: 2026/48 sayılı Kararı", "E.:2025/7; K.:2026/48 sayılı", "E: 2025/7, K: 2026/48"):
            self.assertEqual(mo.islenmemis(y, metin), [], metin)

    def test_ret_ve_bankada_olmayan_karar(self):
        with self.banka(dict(self.KONU, kararTuruDosyaSonucuLabel="Esas - Ret")):
            self.oku_gazete([BUGUN])
        self.assertEqual((mo.yayinlar("2942"), mo.durum()["rg_okunamayan_yayin"]), ([], 0))
        os.remove(self.yol)
        with self.banka(None):
            self.oku_gazete([BUGUN])
        self.assertEqual(mo.durum()["rg_okunamayan_yayin"], 1)


class ArkaPlan(Temel):
    def setUp(self):
        super().setUp()
        self.tetikle = _GERCEK_TETIKLE

    def _bitir(self):
        for t in threading.enumerate():
            if t.name == "rg_izi":
                t.join(10)

    def test_tek_tur_ve_bekleme(self):
        self.tetikle(mv._kanunlari_unut, 10)
        self._bitir()
        self.assertEqual(mo.durum()["rg_gun"], 3 + rg_izi.GERIYE_TUR)
        n = len(self.rg.istek)
        self.tetikle(mv._kanunlari_unut, 10)                        # hemen ardından yeni tur açılmaz
        self._bitir()
        self.assertEqual(len(self.rg.istek), n)

    def test_hatada_tur_birakilir(self):
        self.rg.kod = 503
        with mock.patch("sys.stderr"):
            self.tetikle(mv._kanunlari_unut, 10)
            self._bitir()
            self.tetikle(mv._kanunlari_unut, 10)
        self.assertEqual(len(self.rg.istek), 1)

    def test_gunluk_istek_payi(self):
        with mock.patch.object(rg_izi, "GUNLUK_ISTEK", 5), mock.patch("sys.stderr"):
            self.tetikle(mv._kanunlari_unut, 10)
            self._bitir()
        self.assertEqual(len(self.rg.istek), 5)

    def test_kapaliyken_gazete_istenmez(self):
        with mock.patch.dict(os.environ, {"MEVZUAT_ONBELLEK_PATH": "off"}):
            self.tetikle(mv._kanunlari_unut, 10)
        self.assertEqual(self.rg.istek, [])


_GERCEK_TETIKLE = rg_izi.tetikle


if __name__ == "__main__":
    unittest.main()
