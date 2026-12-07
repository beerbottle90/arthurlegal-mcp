"""KGK önbellek doldurmanın süre sınırı (T087 G1). Ağ yok: sahte sunucu bu bilgisayarda, 127.0.0.1'de.

07.12.2026 Kalite dumanında www.kgk.gov.tr bağlantıyı kabul etti ama 60 sn içinde tek bayt göndermedi; önbellek
boşken arama giriş sayfasını, dört grup sayfasını ve en çok 15 alt sayfayı okuyordu, her istek 90 sn zaman
aşımlı ve toplam sınır yoktu, istemcinin zaman aşımı aracın K2 uyarısından önce doldu. Bu testler şunu ölçer:

* cevap vermeyen sunucuda K2 uyarısı süre sınırı içinde döner ve sunucuya tek bağlantı gider (yeniden deneme yok);
* süre sınırı ağacı yarıda bıraktığında sonraki aramalar kaldığı yerden devam eder: bir sayfa iki kez istenmez,
  toplam istek tek seferde okunan ağaçla aynıdır; liste eksikken "karar yok" denmez (K4 ve UYARI satırı);
* aynı listeyi okuyan başka bir arama varken ikinci arama yalnız kendi süresi kadar bekler.

    PYTHONIOENCODING=utf-8 python -m unittest discover -s tests -p "test_kgk_sure.py"
"""

from __future__ import annotations

import os
import socket
import sys
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import net  # noqa: E402
from sources import kgk, kurum_ortak  # noqa: E402

FIX = os.path.join(HERE, "fixtures", "dalga3")
ALT_SAYFA = ('<div class="v2-page-title">Ücretlere İlişkin Kurul Kararları</div><div class="v2-page-content">'
             '<p>Bağımsız denetim ücret tarifesine ilişkin Kurul kararı metni burada yayımlanır.</p></div>'
             '<div data-role="footer"></div>')
UYARI_TR = "UYARI: veri çekilemedi, teyidiniz gerekli: https://www.kgk.gov.tr/"


def ornek(ad: str) -> str:
    with open(os.path.join(FIX, ad), encoding="utf-8") as h:
        return h.read()


def sayfa(yol: str) -> str:
    """07.12.2026'da okunan KGK sayfalarının kısaltılmışları (test_kurum_dalga3 ile aynı yönlendirme)."""
    if yol == kgk.GIRIS:
        return ornek("kgk_giris.html")
    if "/11750/" in yol:
        return ornek("kgk_gozetim.html")
    if "/6695/" in yol or "/5290/" in yol:
        return ornek("kgk_diger.html")
    if "/6694/" in yol:
        return '<div class="v2-page-content"></div><div data-role="footer"></div>'
    if "/DynamicContentDetail/" in yol:
        return ALT_SAYFA
    raise AssertionError(yol)


class SessizSunucu:
    """Bağlantıyı kabul eder, hiçbir şey göndermez (07.12 www.kgk.gov.tr davranışı); kabul edilen bağlantıları sayar."""

    def __init__(self) -> None:
        self.soket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.soket.bind(("127.0.0.1", 0))
        self.soket.listen(8)
        self.soket.settimeout(0.1)
        self.port = self.soket.getsockname()[1]
        self.baglantilar = []
        self._dur = threading.Event()
        self._is = threading.Thread(target=self._dongu, daemon=True)
        self._is.start()

    def _dongu(self) -> None:
        while not self._dur.is_set():
            try:
                c, _ = self.soket.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            self.baglantilar.append(c)

    def kapat(self) -> None:
        self._dur.set()
        self._is.join(2)
        for c in self.baglantilar:
            c.close()
        self.soket.close()


class SahteSaatliHttp:
    """Her sayfa ``maliyet`` saniye sürer (sahte saatte). İstenen zaman aşımı daha kısaysa istek zaman aşımına düşer."""

    def __init__(self, maliyet: float) -> None:
        self.maliyet = maliyet
        self.saat = 1000.0
        self.istekler = []          # (yol, timeout, retries)

    def monotonic(self) -> float:
        return self.saat

    def request(self, method, path, params=None, data=None, headers=None, timeout=None, retries=1):
        self.istekler.append((path, timeout, retries))
        if timeout is not None and self.maliyet > timeout:
            self.saat += timeout
            raise net.HttpError(0, path, b"timed out")
        self.saat += self.maliyet
        return 200, {}, sayfa(path).encode("utf-8"), path


class _Temel(unittest.TestCase):
    def setUp(self):
        kgk._ONBELLEK.temizle()
        self.addCleanup(kgk._ONBELLEK.temizle)

    def degistir(self, ad, deger, modul=kgk):
        eski = getattr(modul, ad)
        setattr(modul, ad, deger)
        self.addCleanup(setattr, modul, ad, eski)

    def uc_dilde_k2(self, out, kodlar):
        self.assertEqual([u["kod"] for u in out["uyarilar"]], kodlar)
        self.assertIn(UYARI_TR, out["uyari"])
        for u in out["uyarilar"]:
            self.assertEqual(len({u[d] for d in ("tr", "az", "en")}), 3, u["kod"])
            for d in ("tr", "az", "en"):
                for tire in ("–", "—", " - "):
                    self.assertNotIn(tire, u[d], (u["kod"], d))


class SessizSite(_Temel):
    def test_k2_sure_icinde_ve_tek_baglanti(self):
        sunucu = SessizSunucu()
        self.addCleanup(sunucu.kapat)
        self.degistir("_http", kurum_ortak.istemci("http://127.0.0.1:%d" % sunucu.port, timeout=90.0))
        self.degistir("SURE_BUTCESI_S", 3.0)
        self.degistir("PAY_S", 0.5)
        self.degistir("ASGARI_ISTEK_S", 0.5)
        bas = time.monotonic()
        out = kgk.search({"query": "konkordato"})
        gecen = time.monotonic() - bas
        self.assertLess(gecen, kgk.SURE_BUTCESI_S + 1.0, "K2 süre sınırından sonra döndü: %.1f sn" % gecen)
        self.assertEqual(out["error_code"], "UPSTREAM_UNAVAILABLE")
        self.assertTrue(out["unavailable"])
        self.assertTrue(out["retry"])
        self.assertNotIn("results", out)                     # boş liste değil, erişim hatası
        self.uc_dilde_k2(out, ["K2"])
        time.sleep(0.3)                                      # kabul döngüsü son bağlantıyı görsün
        self.assertEqual(len(sunucu.baglantilar), 1, "yeniden deneme bütçeye sığmaz, gönderilmez")

    def test_ikinci_arama_yalniz_kendi_suresi_kadar_bekler(self):
        self.degistir("SURE_BUTCESI_S", 1.0)
        self.degistir("PAY_S", 0.5)
        kgk._ONBELLEK._kilit.acquire()                       # listeyi başka bir arama okuyor
        self.addCleanup(kgk._ONBELLEK._kilit.release)
        bas = time.monotonic()
        out = kgk.search({"query": "konkordato"})
        self.assertLess(time.monotonic() - bas, 1.0)
        self.assertEqual(out["error_code"], "BUDGET_EXHAUSTED")
        self.assertIn("zaman aşımı", out["error"])           # duman_testi bunu ERISIM sayar
        self.uc_dilde_k2(out, ["K2"])


class YaridaKalanAgac(_Temel):
    def kur(self, maliyet: float) -> SahteSaatliHttp:
        sahte = SahteSaatliHttp(maliyet)
        self.degistir("_http", sahte)
        self.degistir("time", sahte, modul=kgk)          # kgk'nin saati sahte; kilit beklemesi gerçek saatle
        return sahte

    def tam_agac_istekleri(self):
        sahte = SahteSaatliHttp(0.0)
        self.degistir("_http", sahte)
        kgk.search({"query": "konkordato"})
        kgk._ONBELLEK.temizle()
        return [i[0] for i in sahte.istekler]

    def test_kaldigi_yerden_devam_bir_sayfa_iki_kez_istenmez(self):
        tam = self.tam_agac_istekleri()
        self.assertLessEqual(len(tam), 1 + 4 + kgk.EN_COK_ALT_SAYFA)
        sahte = self.kur(10.0)                              # 60 sn bütçe: aramada 5 sayfa, kalan 10 sn altında durur
        cevaplar = []
        for _ in range(10):
            out = kgk.search({"query": "konkordato"})
            cevaplar.append(out)
            if not out.get("eksik"):
                break
        yollar = [i[0] for i in sahte.istekler]
        self.assertGreater(len(cevaplar), 1, "bütçe ağacı yarıda bırakmalıydı")
        self.assertEqual(len(yollar), len(set(yollar)), "bir sayfa iki kez istendi")
        self.assertEqual(yollar, tam, "toplam istek tek seferde okunan ağaçla aynı olmalı")
        for out in cevaplar[:-1]:                           # eksik liste: sonuç var, K4 ve UYARI satırı
            self.assertTrue(out["eksik"])
            self.assertGreater(out["okunmayan_sayfa"], 0)
            self.assertEqual(out["total"], 3)
            self.uc_dilde_k2(out, ["K1", "K2", "K4"])
        son = cevaplar[-1]
        self.assertNotIn("eksik", son)
        self.assertEqual([u["kod"] for u in son["uyarilar"]], ["K1"])
        self.assertEqual(son["total"], 3)
        once = len(sahte.istekler)
        kgk.search({"query": "rotasyon"})                   # tam ağaç on iki saat tutulur: yeni istek yok
        self.assertEqual(len(sahte.istekler), once)

    def test_her_istek_kalan_sureye_sigar(self):
        sahte = self.kur(10.0)
        for _ in range(6):
            kgk.search({"query": "konkordato"})
        self.assertTrue(sahte.istekler)
        for _, zaman_asimi, tekrar in sahte.istekler:
            self.assertLessEqual(zaman_asimi, kgk.ISTEK_EN_COK_S)
            self.assertGreaterEqual(zaman_asimi, kgk.ASGARI_ISTEK_S)
            self.assertEqual(tekrar, 0, "60 sn bütçede iki deneme sığmaz; yeniden deneme yok")

    def test_eksik_listede_eslesme_yoksa_karar_yok_denmez(self):
        sahte = self.kur(26.0)                              # giriş ve tek grup okunur, sonra süre biter
        out = kgk.search({"query": "yokbulunmazkelime"})
        self.assertEqual(len(sahte.istekler), 2)
        self.assertEqual(out["error_code"], "BUDGET_EXHAUSTED")
        self.assertTrue(out["unavailable"])
        self.assertNotIn("results", out)
        self.assertGreaterEqual(out["okunmayan_sayfa"], 3)
        self.assertIn("karar yok", out["error"])
        self.uc_dilde_k2(out, ["K2", "K4"])

    def test_yavas_grup_sayfasi_sonraki_aramada_yeniden_istenir(self):
        sahte = self.kur(20.0)                              # üçüncü sayfanın zaman aşımı 15 sn: düşer
        ilk = kgk.search({"query": "konkordato"})
        self.assertEqual(sahte.istekler[0][0], kgk.GIRIS)
        self.assertEqual(len(sahte.istekler), 3)
        dusen = sahte.istekler[2][0]
        # Eksik liste: ya eşleşmeler eksik işaretiyle ya da eşleşme yoksa erişim hatası; "karar yok" asla.
        self.assertTrue(ilk.get("eksik") or ilk.get("error_code") == "BUDGET_EXHAUSTED", ilk)
        self.assertIn(UYARI_TR, ilk["uyari"])
        sahte.maliyet = 1.0                                 # site düzeldi
        ikinci = kgk.search({"query": "konkordato"})
        yollar = [i[0] for i in sahte.istekler]
        self.assertEqual(yollar[3], dusen, "düşen grup sayfası ilk iş yeniden istenir")
        self.assertEqual(yollar.count(kgk.GIRIS), 1, "giriş sayfası yeniden istenmez")
        self.assertNotIn("eksik", ikinci)
        self.assertEqual(ikinci["total"], 3)


if __name__ == "__main__":
    unittest.main()
