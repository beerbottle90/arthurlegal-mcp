"""test_islev_koprusu.py'nin denetimi: gövdesi koşmayacak bir işlev yeşil sayılmaz (T059 Kalite G1).

`async def test_` çağrılınca beklenmeyen bir coroutine, `yield` içeren `test_` hiç dolaşılmayan bir generator
döndürür; köprü bunları düz çağırsaydı gövdenin tek satırı koşmadan test yeşil görünürdü. Örnek modüller geçici
bir klasöre yazılır, köprünün load_tests'i o klasöre çevrilir; TR testlerinde bugün böyle bir işlev yok.
"""
import importlib
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import test_islev_koprusu as kopru  # noqa: E402

ORNEKLER = {
    "async": "async def test_govde():\n    raise AssertionError('govde kosuldu')\n",
    "generator": "def test_govde():\n    yield None\n    raise AssertionError('govde kosuldu')\n",
}


class KopruDenetimiTest(unittest.TestCase):
    def _kos(self, tur):
        ad = "test_kopru_ornek_%s_%d" % (tur, os.getpid())
        klasor = tempfile.mkdtemp()
        eski_here = kopru.HERE
        try:
            with open(os.path.join(klasor, ad + ".py"), "w", encoding="utf-8") as h:
                h.write(ORNEKLER[tur])
            sys.path.insert(0, klasor)
            importlib.invalidate_caches()
            kopru.HERE = klasor
            suite = kopru.load_tests(unittest.defaultTestLoader, unittest.TestSuite(), None)
            sonuc = unittest.TestResult()
            suite.run(sonuc)
            return suite.countTestCases(), sonuc
        finally:
            kopru.HERE = eski_here
            if klasor in sys.path:
                sys.path.remove(klasor)
            sys.modules.pop(ad, None)
            shutil.rmtree(klasor, ignore_errors=True)

    def _kirmizi_ve_aciklamali(self, tur, anahtar):
        sayi, sonuc = self._kos(tur)
        self.assertEqual(sayi, 1)
        kirmizi = sonuc.failures + sonuc.errors
        self.assertEqual(len(kirmizi), 1, "%s işlevi gövdesi koşmadan yeşil sayıldı" % tur)
        iz = kirmizi[0][1]
        self.assertIn(anahtar, iz)
        self.assertNotIn("govde kosuldu", iz, "gövde koşmamalı; kırmızıyı köprünün iletisi vermeli")

    def test_async_islev_kirmizi_gorunur(self):
        self._kirmizi_ve_aciklamali("async", "async def")

    def test_yield_iceren_islev_kirmizi_gorunur(self):
        self._kirmizi_ve_aciklamali("generator", "yield")


if __name__ == "__main__":
    unittest.main()
