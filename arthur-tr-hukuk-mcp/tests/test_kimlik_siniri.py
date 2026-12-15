"""Getirme araçlarına verilen kimlik ya da adres, isteği kaynağın kendi alan adı dışına çıkaramaz.

Ağa çıkmaz: net.Http.request yerine isteği kaydeden bir sahte konur; doğrudan urllib çağrısı testi bozar.
Kimlikler yol (../), sorgu (?), tam adres ve kullanıcı bilgisi (@) denemeleri içerir. Çalıştırma:
python -m unittest discover -s tests -p test_kimlik_siniri.py -v
"""

from __future__ import annotations

import os
import sys
import unittest
import urllib.parse
import urllib.request
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import importlib.util  # noqa: E402

import net  # noqa: E402
import server  # noqa: E402
from sources import bedesten_mevzuat  # noqa: E402


def _ozgun_mevzuat_cagrisi():
    """Bazı madde testleri bedesten_mevzuat._call'ı modül düzeyinde değiştiriyor; bu test kaynağın kendi
    çağrısını sınamalı. Modülün taze bir kopyasından özgün _call alınır (istek yine net.Http'den geçer)."""
    spec = importlib.util.spec_from_file_location("_bedesten_mevzuat_taze", bedesten_mevzuat.__file__)
    taze = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(taze)
    return taze._call

KOTU = ("../../x", "1/../../admin", "..%2f..%2fx", "1?evil=1", "https://saldirgan.example/x",
        "//saldirgan.example/x", "x@saldirgan.example", "http://127.0.0.1:9/x")

ARACLAR = (("ictihat_getir", "document_id", {}), ("aym_getir", "id", {}), ("mevzuat_getir", "mevzuat_id", {}),
           ("mevzuat_madde_getir", "madde_id", {}), ("mevzuat_icindekiler", "mevzuat_id", {}),
           ("mevzuat_gerekce", "gerekce_id", {}), ("resmi_gazete_getir", "url", {}),
           ("uyusmazlik_getir", "document_url", {}))


class GetiriciKimlikSiniri(unittest.TestCase):
    def setUp(self):
        self.istekler = []
        self.toplam = 0
        self.sayim = {}

        def kaydet(http, method, path, params=None, data=None, headers=None, timeout=None, retries=1):
            url = http._url(path)
            self.istekler.append((url, http.allowed(url)))
            self.toplam += 1
            raise net.HttpError(404, url, b"test")

        def ag_yok(*a, **k):
            raise AssertionError("net.Http dışından ağ isteği")

        for p in (mock.patch.object(net.Http, "request", kaydet),
                  mock.patch.object(bedesten_mevzuat, "_call", _ozgun_mevzuat_cagrisi()),
                  mock.patch.object(urllib.request.OpenerDirector, "open", ag_yok)):
            p.start()
            self.addCleanup(p.stop)
        self.araclar = {t.name: t for t in server.TOOLS}

    def _sina(self, etiket, cagri):
        once = self.toplam
        sonuclar = []
        for kimlik in KOTU:
            self.istekler.clear()
            try:
                sonuclar.append(str(cagri(kimlik))[:90])
            except AssertionError:
                raise
            except Exception as exc:  # noqa: BLE001  araç hata dönebilir; önemli olan gönderilen istek
                sonuclar.append(repr(exc)[:90])
            for url, izinli in self.istekler:
                host = urllib.parse.urlsplit(url).hostname or ""
                with self.subTest(arac=etiket, kimlik=kimlik, url=url):
                    self.assertTrue(izinli, "izin listesi dışında")
                    self.assertNotIn("saldirgan", host)
                    self.assertNotIn(host, ("127.0.0.1", "localhost"))
        self.sayim[etiket] = (self.toplam - once, sonuclar[:2])

    def test_turkiye_getiricileri(self):
        for ad, alan, ek in ARACLAR:
            self._sina(ad, lambda v, ad=ad, alan=alan, ek=ek: self.araclar[ad].handler(dict(ek, **{alan: v})))
        self.assertGreaterEqual(self.toplam, 40, "test istek görmeli: %s" % self.sayim)

    def test_kurum_karari_getiricileri(self):
        for kurum in server.KURUM_KEYS:
            self._sina("kurum_karari_getir:" + kurum, lambda v, k=kurum: server.t_kurum_getir({"kurum": k, "id": v}))
        self.assertGreater(self.toplam, 0, "test istek görmeli: %s" % self.sayim)


if __name__ == "__main__":
    unittest.main()
