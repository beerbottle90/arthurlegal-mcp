"""unittest köprüsü: bu klasördeki düz test işlevlerini CI'daki `unittest discover` ile koşturur.

test_offline.py, test_madde.py, test_madde_baslik.py ve test_madde_tiresiz.py gibi dosyalar pytest biçiminde,
modül düzeyinde `def test_...()` işlevleriyle yazılmış. unittest yalnız TestCase sınıflarını bulduğu için CI bu
işlevlerin hiçbirini koşmuyordu (T059). Bu modül klasördeki her test_*.py dosyasındaki modül düzeyi test_
işlevlerini FunctionTestCase olarak ekler; yeni yazılan düz işlevler de kendiliğinden CI'a girer.

pytest ile koşulduğunda bu dosya test toplamaz (test_ adlı işlevi yok); işlevleri pytest kendisi bulur.
Zorunlu argüman (pytest fixture) isteyen, `async def` ile yazılmış ya da `yield` içeren bir işlev sessizce
atlanmaz ve gövdesi koşmadan yeşil sayılmaz: kendi iletisiyle kırmızı bir test olarak görünür.
"""
import importlib
import inspect
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
_BU = os.path.splitext(os.path.basename(__file__))[0]


class _Islev(unittest.FunctionTestCase):
    """Düz işlev; çıktıda `modül.işlev` adıyla görünür."""

    __test__ = False  # pytest bu sınıfı toplamaz; işlevleri kendisi bulur

    def id(self):
        f = self._testFunc
        return "%s.%s" % (f.__module__, f.__name__)

    def __str__(self):
        f = self._testFunc
        return "%s (%s)" % (f.__name__, f.__module__)


def _zorunlu_argumanlar(f):
    return [p.name for p in inspect.signature(f).parameters.values()
            if p.default is p.empty and p.kind not in (p.VAR_POSITIONAL, p.VAR_KEYWORD)]


def _engel(f):
    """Köprünün düz çağrıyla koşamayacağı işlevin nedeni; koşabiliyorsa None."""
    ad = "%s.%s" % (f.__module__, f.__name__)
    if inspect.iscoroutinefunction(f) or inspect.isasyncgenfunction(f):
        return ("%s async def ile yazılmış; köprü dönen coroutine'i beklemez, gövde koşmaz. Eşzamanlı işlev "
                "yazın ya da IsolatedAsyncioTestCase kullanın." % ad)
    if inspect.isgeneratorfunction(f):
        return ("%s yield içeriyor; köprü dönen generator'ı dolaşmaz, gövde koşmaz (pytest de toplamaz). "
                "yield'i kaldırın." % ad)
    adlar = _zorunlu_argumanlar(f)
    if adlar:
        return ("%s zorunlu argüman istiyor (%s); unittest köprüsü koşamaz. Varsayılan değer verin ya da "
                "TestCase sınıfına çevirin." % (ad, ", ".join(adlar)))
    return None


def _kosulamaz(f, mesaj):
    def kosulamaz():
        raise AssertionError(mesaj)
    kosulamaz.__module__ = f.__module__
    kosulamaz.__name__ = f.__name__
    return kosulamaz


def islevler(modul):
    """Modülde tanımlı düz test_ işlevleri, tanım sırasıyla."""
    for ad, f in vars(modul).items():
        if ad.startswith("test_") and inspect.isfunction(f) and f.__module__ == modul.__name__:
            yield f


def load_tests(loader, standard_tests, pattern):
    suite = unittest.TestSuite()
    for dosya in sorted(os.listdir(HERE)):
        ad, uzanti = os.path.splitext(dosya)
        if not (ad.startswith("test_") and uzanti == ".py") or ad == _BU:
            continue
        modul = importlib.import_module(ad)
        for f in islevler(modul):
            mesaj = _engel(f)
            suite.addTest(_Islev(_kosulamaz(f, mesaj) if mesaj else f))
    return suite
