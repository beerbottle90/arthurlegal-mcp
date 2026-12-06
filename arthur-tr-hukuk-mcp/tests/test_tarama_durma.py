"""T063 (A51, A65): zamanlanmış taramada her kaynak art arda 3 hatada durur, kaynak başına ve plan başına süre bütçesi.

Ağa çıkmaz: net.Http.request taklit edilir. 06.12.2026 kuru taramasında (run 47572859537) İBK 44 RG günü art arda
zaman aşımı aldı, YSK 13 karar PDF'inde art arda 504 aldı ve ikisi de durmadı.
"""

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ek_tarama  # noqa: E402
import net  # noqa: E402
from sources import ibk  # noqa: E402


class _Http:
    def __init__(self, base="https://www.ysk.gov.tr"):
        self.base = base

    def _url(self, path):
        return path if path.startswith("http") else self.base + path


def _cagir(kibar, n, kurum="ysk"):
    """Bir kaynak modülünün yaptığı gibi: her belgede istek, HttpError yutulur, döngü sürer."""
    kibar.basla(kurum)
    sonuc = []
    for i in range(n):
        try:
            net.Http.request(_Http(), "GET", "/doc/%d.pdf" % i)
            sonuc.append("ok")
        except net.HttpError as exc:
            sonuc.append(exc.status)
    return sonuc


class ArdisikHata(unittest.TestCase):
    def test_uc_hatada_durur_sonraki_istek_aga_cikmaz(self):
        cagri = []

        def asil(http, method, path, *a, **k):
            cagri.append(path)
            raise net.HttpError(504, http._url(path), b"")

        with mock.patch.object(net.Http, "request", asil):
            with ek_tarama._Kibar(0) as kibar:
                with self.assertRaises(ek_tarama.KaynakDurdu) as c:
                    _cagir(kibar, 13)
                self.assertEqual(len(cagri), 3)                       # üçüncüde durdu
                with self.assertRaises(ek_tarama.KaynakDurdu):
                    net.Http.request(_Http(), "GET", "/doc/99.pdf")
                self.assertEqual(len(cagri), 3)                       # ağa çıkmadı
        self.assertIn("art arda 3 hata", str(c.exception))
        self.assertIn("UYARI: veri çekilemedi, teyidiniz gerekli: https://www.ysk.gov.tr/", str(c.exception))

    def test_basari_sayaci_sifirlar_404_sayilmaz(self):
        sira = iter([504, 504, 200, 504, 404, 504, 200])

        def asil(http, method, path, *a, **k):
            kod = next(sira)
            if kod != 200:
                raise net.HttpError(kod, http._url(path), b"")
            return (200, {}, b"", path)

        with mock.patch.object(net.Http, "request", asil):
            with ek_tarama._Kibar(0) as kibar:
                self.assertEqual(_cagir(kibar, 7), [504, 504, "ok", 504, 404, 504, "ok"])
                self.assertNotIn("ysk", kibar.durdu)

    def test_kaynaklar_birbirini_etkilemez(self):
        def asil(http, method, path, *a, **k):
            raise net.HttpError(0, http._url(path), b"")

        with mock.patch.object(net.Http, "request", asil):
            with ek_tarama._Kibar(0) as kibar:
                with self.assertRaises(ek_tarama.KaynakDurdu):
                    _cagir(kibar, 5, "ysk")
                self.assertEqual(_cagir(kibar, 2, "hsk"), [0, 0])     # yeni kaynak kendi sayacıyla başlar


class Butce(unittest.TestCase):
    def test_kaynak_butcesi_dolunca_durur(self):
        saat = [0.0]

        def asil(http, method, path, *a, **k):
            saat[0] += 400.0                                          # her istek 400 sn sürmüş gibi
            return (200, {}, b"", path)

        with mock.patch.object(net.Http, "request", asil), \
                mock.patch.object(ek_tarama.time, "monotonic", lambda: saat[0]):
            with ek_tarama._Kibar(0, butce_s=900) as kibar:
                with self.assertRaises(ek_tarama.KaynakDurdu) as c:
                    _cagir(kibar, 5, "epdk")
        self.assertIn("süre bütçesi 900 sn doldu", str(c.exception))
        self.assertEqual(kibar.istek["epdk"], 3)                      # 0, 400, 800 sn: üç istek, dördüncü yok

    def test_varsayilan_butceler_kuru_taramaya_gore(self):
        self.assertGreaterEqual(ek_tarama.KAYNAK_BUTCE_S, 608 * 1.4)  # en uzun kaynak EPDK 608 sn
        self.assertLess(ek_tarama.PLAN_BUTCE_S, 150 * 60)              # iş sınırı 150 dk
        self.assertEqual(ek_tarama.ARDISIK_HATA, 3)


class _Sahte:
    def __init__(self, kodlar):
        self.kodlar = list(kodlar)
        self.cagri = 0

    def get_text(self, url, *a, **k):
        self.cagri += 1
        kod = self.kodlar.pop(0) if self.kodlar else 504
        if kod != 200:
            raise net.HttpError(kod, url, b"")
        return "<html></html>"


class IbkDurma(unittest.TestCase):
    def _koş(self, kodlar, gun=10):
        sahte = _Sahte(kodlar)
        loglar = []
        with mock.patch.object(ibk, "_http", sahte):
            gunler = ["2026-12-%02d" % (gun - i) for i in range(gun)]
            out = ibk.crawl(object(), days=gunler, log=loglar.append)
        return out, sahte.cagri, loglar

    def test_art_arda_uc_gun_okunamazsa_durur_ve_uyari(self):
        out, cagri, loglar = self._koş([0, 0, 0, 0, 0, 0])
        self.assertEqual(cagri, 3)
        self.assertIn("UYARI: veri çekilemedi, teyidiniz gerekli: https://www.resmigazete.gov.tr/", out["durdu"])
        self.assertTrue(any("tarama durdu" in m for m in loglar))

    def test_yayim_olmayan_gun_hata_degil(self):
        out, cagri, _ = self._koş([504, 404, 504, 200, 504, 504, 200], gun=7)
        self.assertEqual(cagri, 7)
        self.assertNotIn("durdu", out)

    def test_sinir_dolunca_hemen_durur(self):
        out, cagri, _ = self._koş([429])
        self.assertEqual(cagri, 1)
        self.assertIn("durdu", out)

    def test_ek_tarama_durmayi_hata_olarak_yazar(self):
        class Kaynak:
            crawlable = True

            @staticmethod
            def crawl(index, days=None, log=None):
                return {"indexed": 0, "okunan_sayfa": 0, "durdu": "art arda 3 gün okunamadı. UYARI: veri "
                        "çekilemedi, teyidiniz gerekli: https://www.resmigazete.gov.tr/"}

        import crawl
        sonuc, _ = crawl.tara_kurum(object(), "ibk", Kaynak, days=["2026-12-06"])
        self.assertIn("durdu", sonuc)                                 # tara_kurum alanı taşır; tara() hataya yazar


if __name__ == "__main__":
    unittest.main()
