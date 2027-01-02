"""Kaynak sınırı (T063, A51): her dış kaynağa UYAP köprüsündeki gibi sınır, ana bilgisayar başına ve işlem genelinde.

``net.Http`` her isteği buradan geçirir; kaynak modülleri ayrıca bir şey yapmaz. Bir ana bilgisayar için:

* istekler arası en az ``aralik_s`` saniye (en az 2 sn; kaynak daha sıkı isterse o), önceki istek bittikten sonra;
* aynı anda tek istek (sıra bekleyen en çok ``bekleme_s`` saniye bekler, sonra sınır hatası);
* günlük üst sınır (Türkiye saatiyle gün; ``gunluk``);
* 429 ve 503'te sunucunun Retry-After'ına uyma (en çok ``RETRY_AFTER_EN_COK`` sn);
* art arda ``HATA_ESIGI`` hatada (5xx, 429, bağlantı hatası) ``durma_s`` saniye durma.

Sınır dolunca ``net.HttpError`` 429 döner; mesajı ``UPSTREAM_RATE_LIMIT`` ile başlar ve UYARI satırını taşır, böylece
her kaynağın kendi hata yolu bunu "erişilemedi" diye bildirir, boş sonuç gibi göstermez (``mcpcore`` sonucu
``error_code: UPSTREAM_RATE_LIMIT`` ile eşitler). Sınır başka yoldan aşılmaz: zamanlanmış taramalar da aynı ``Http``
istemcilerini kullanır. Yalnız yerel adresler (127.0.0.1, localhost) sınırsızdır: kendi test sunucularımız.

Değerler ``SINIRLAR`` tablosunda, gerekçesiyle; ortam değişkeni ``KAYNAK_GUNLUK_<ALAN>`` günlük sınırı yalnız
daraltabilir (genişletme yok sayılır).

Tablodaki değerler bütün sunucunun toplamıdır. Sayaç işlem başına olduğu için birden çok makinede (Fly'da iki makine)
her işlem payını alır: aralık makine sayısıyla çarpılır, günlük sınır bölünür; iki makinenin toplamı kurala sığar
(``makine_sayisi``; ``eqanun/_gate.py`` ve ``TKGM_MAKINE_SAYISI`` ile aynı desen). Bu bir sıkılaştırmadır, gevşetme değil.
Kaynak IP başına sayıyorsa ve her makine kendi çıkış IP'sinden çıkıyorsa satırın ``aralik_makine_basina`` işareti
aralığı çarpmaz (Bedesten: ``bedesten_ictihat`` penceresi de makine başınadır); günlük sınır yine bölünür.
"""

from __future__ import annotations

import os
import threading
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, Optional

EN_AZ_ARALIK_S = 2.0          # UYAP köprüsü ARALIK_EN_AZ = 2.0
HATA_ESIGI = 3                # art arda bu kadar hatada dur
DURMA_S = 300.0               # durma süresi (5 dk)
RETRY_AFTER_EN_COK = 600.0    # sunucunun istediği bekleme en çok 10 dk sayılır
VARSAYILAN_GUNLUK = 1000      # tabloda olmayan kaynak
VARSAYILAN_BEKLEME_S = 30.0   # sıradaki istek en çok bu kadar bekler
_TR = timezone(timedelta(hours=3))

# alan adı → (aralık sn, günlük üst sınır, gerekçe). Alan adı "www." olmadan; alt alan adları da eşleşir.
_KURUM = ("kurum karar sitesi: canlı arama ve getir, haftada iki kurum taraması (kurum-taramasi.yml, koşu başına "
          "kurum başına 100'den az istek), tazele.sh yalnız yenileri alır")
SINIRLAR: Dict[str, Dict[str, Any]] = {
    # aralik_makine_basina: Bedesten IP başına sayar ve her Fly makinesi kendi çıkış IP'sinden çıkar (bedesten_ictihat
    # modül notu); aralık, kova ve pencere gibi makine başınadır. Günlük sınır yine makine sayısına bölünür.
    "bedesten.adalet.gov.tr": {"aralik_s": 3.5, "gunluk": 6000, "aralik_makine_basina": True,
                               "gerekce": "Bedesten (mevzuat ve içtihat ortak): kaynak 10 istek / 30 sn ve ölçülen "
                                          "yaklaşık 40 istek / 10 dk (T113; bedesten_ictihat.BUCKET penceresi); mevcut "
                                          "kova 3,5 sn. AL'nin ana kaynağı; günde 6000 istek bir tam günün yaklaşık "
                                          "üçte biri."},
    # Bakanlığın öteki siteleri kendi satırında: Bedesten'in sırasını, aralığını ve günlük sayacını paylaşmaz.
    "bedk.adalet.gov.tr": {"aralik_s": 2.0, "gunluk": 100,
                           "gerekce": "BEDK kitabı (T070): canlı arama ve getir yok, yalnız tarama; koşu başına kararlar "
                                      "sayfası ve kitap değiştiyse PDF, en çok iki istek (kurum_ortak.istemci 2 sn)."},
    "inhak.adalet.gov.tr": {"aralik_s": 2.0, "gunluk": 500,
                            "gerekce": "AİHM karar çevirileri (T062); canlı, düşük hacim: liste saatte bir, sonuç başına "
                                       "en çok iki istek, tarama koşu başına en çok 100 karar, yaklaşık 200 istek "
                                       "(kurum_ortak.istemci 2 sn)."},
    "resmigazete.gov.tr": {"aralik_s": 2.0, "gunluk": 1500,
                           "gerekce": "RG fihristi, belge ve ek sayfaları; güncellik denetimi gün başına 2 istek "
                                      "(asıl ve mükerrer), tarama 60 güne kadar."},
    "anayasa.gov.tr": {"aralik_s": 2.0, "gunluk": 1000,
                       "gerekce": "AYM karar arama ve getir; güncellik denetimi kanun başına en çok 7 istek."},
    # T112 (24.12.2026), uk-legislation-mcp: bir mevzuat araması en çok 7, karar araması en çok 3 istek.
    "legislation.gov.uk": {"aralik_s": 2.0, "gunluk": 3000,
                           "gerekce": "Birleşik Krallık resmî mevzuatı (OGL v3.0); sitenin kendi sınırı IP başına 5 dakikada "
                                      "3000 istek, bizimki 150."},
    "supremecourt.uk": {"aralik_s": 2.0, "gunluk": 500, "gerekce": "UK Supreme Court karar arama ve karar PDF'i (OGL)."},
    "gov.uk": {"aralik_s": 2.0, "gunluk": 1500,
               "gerekce": "GOV.UK arama ve içerik uçları, kurul kararları (OGL v3.0) ve ekleri "
                          "(assets.publishing.service.gov.uk)."},
    # T122 (02.01.2027), turkic-states-mcp (ilk etkin ülke: Kırgızistan, kg): canlı resmî kaynaklar.
    "cbd.minjust.gov.kg": {"aralik_s": 2.0, "gunluk": 2000,
                           "gerekce": "Kırgız Cumhuriyeti Adalet Bakanlığı Merkezi Hukuki Bilgi Bankası (CBD); "
                                      "canlı arama, belge künyesi ve baskı tam metni."},
    "constsot.kg": {"aralik_s": 2.0, "gunluk": 500,
                    "gerekce": "Kırgız Cumhuriyeti Anayasa Mahkemesi; WP REST API araması ve karar PDF'leri."},
    "nbkr.kg": {"aralik_s": 2.0, "gunluk": 500,
                "gerekce": "Kırgız Cumhuriyeti Ulusal Bankası; bankacılık mevzuatı listeleri ve metinleri."},
    "erkin-too.kg": {"aralik_s": 2.0, "gunluk": 500,
                     "gerekce": "Kırgızistan Resmî Devlet Gazetesi Erkin-Too; WP REST API araması ve tam metin."},
    "courteurasian.org": {"aralik_s": 2.0, "gunluk": 500,
                          "gerekce": "Avrasya Ekonomik Birliği Mahkemesi; dava araması, kart ve karar PDF'leri."},
    "gleif.org": {"aralik_s": 2.0, "gunluk": 1000, "gerekce": "GLEIF LEI kayıtları (açık API, CC0); sorgu başına en çok iki istek."},
    "uyusmazlik.gov.tr": {"aralik_s": 2.0, "gunluk": 500, "gerekce": "Uyuşmazlık Mahkemesi, düşük hacim."},
    "kaysis.gov.tr": {"aralik_s": 2.0, "gunluk": 500,
                      "gerekce": "İkincil derleme, yalnız boşluk doldurur (kanca kurulmadı: erişilemiyor)."},
    "epdk.gov.tr": {"aralik_s": 2.0, "gunluk": 1000, "gerekce": _KURUM},
    "rekabet.gov.tr": {"aralik_s": 2.0, "gunluk": 1000,
                       "gerekce": _KURUM + "; Rekabet metin tamamlama (backfill) da bu sınırdan geçer"},
    "spk.gov.tr": {"aralik_s": 2.0, "gunluk": 1000, "gerekce": _KURUM},
    "bddk.org.tr": {"aralik_s": 2.0, "gunluk": 1000, "gerekce": _KURUM},
    "btk.gov.tr": {"aralik_s": 2.0, "gunluk": 1000, "gerekce": _KURUM},
    "kvkk.gov.tr": {"aralik_s": 2.0, "gunluk": 1000, "gerekce": _KURUM},
    "sigortatahkim.org": {"aralik_s": 2.0, "gunluk": 1000, "gerekce": _KURUM},
    "gib.gov.tr": {"aralik_s": 2.0, "gunluk": 500, "gerekce": "GİB özelge ve mevzuat; canlı, düşük hacim."},
    "ticaret.gov.tr": {"aralik_s": 2.0, "gunluk": 500, "gerekce": "Reklam Kurulu kararları; " + _KURUM},
    "rtuk.gov.tr": {"aralik_s": 2.0, "gunluk": 500, "gerekce": "RTÜK kararları; canlı, düşük hacim."},
    "sayistay.gov.tr": {"aralik_s": 2.0, "gunluk": 500, "gerekce": "Sayıştay kararları; canlı, düşük hacim."},
    "barobirlik.org.tr": {"aralik_s": 2.0, "gunluk": 500, "gerekce": "TBB disiplin kararları; canlı, düşük hacim."},
    # T070, üçüncü dalga. EPDK sicili (apigateway.epdk.gov.tr) epdk.gov.tr satırında kalır: zaten eşleştiği daha sıkı
    # satırı korur. BEDK (bedk.adalet.gov.tr) kendi satırında (yukarıda).
    "titck.gov.tr": {"aralik_s": 2.0, "gunluk": 500,
                     "gerekce": "TİTCK listeleri ve genelgeleri; liste altı saatte bir okunur, tarama koşu başına "
                                "en çok 30 genelge."},
    "kgk.gov.tr": {"aralik_s": 2.0, "gunluk": 300,
                   "gerekce": "KGK Kurul kararları; sayfa ağacı on iki saatte bir (yaklaşık 15 istek), PDF başına "
                              "bir istek."},
    "csgb.gov.tr": {"aralik_s": 2.0, "gunluk": 300,
                    "gerekce": "ÇSGB toplu sözleşme görüşleri; liste altı saatte bir, görüş başına bir PDF isteği."},
    "tihek.gov.tr": {"aralik_s": 2.0, "gunluk": 500, "gerekce": "TİHEK kararları; canlı, düşük hacim."},
    # Spor hukuku (T071): yalnız sorulan karar canlı okunur; dizin, toplu tarama ve geriye dönük tarama yok.
    "tff.org": {"aralik_s": 2.0, "gunluk": 500,
                "gerekce": "TFF Tahkim Kurulu, PFDK, AFDK kararları; canlı, dizinsiz, soru başına bir iki istek."},
    "tas-cas.org": {"aralik_s": 2.0, "gunluk": 200,
                    "gerekce": "CAS kararları; liste sayfası ve sorulan kararın PDF'i, soru başına en çok iki istek."},
    "fiba.basketball": {"aralik_s": 2.0, "gunluk": 200,
                        "gerekce": "FIBA BAT kararları; about ve assets alt alanları aynı sınırı paylaşır, soru başına "
                                   "en çok iki istek."},
}


class SinirDoldu(Exception):
    """İç kullanım: ``Http`` bunu ``HttpError(429)``'a çevirir."""

    def __init__(self, host: str, neden: str, bekle_s: float):
        self.host, self.neden, self.bekle_s = host, neden, max(0.0, bekle_s)
        super().__init__(mesaj(host, neden, bekle_s))


def mesaj(host: str, neden: str, bekle_s: float) -> str:
    return ("UPSTREAM_RATE_LIMIT: %s için yerel kaynak sınırı (%s); %.0f sn sonra yineleyin. "
            "UYARI: veri çekilemedi, teyidiniz gerekli: https://%s/" % (host, neden, bekle_s, host))


def _alan(host: str) -> str:
    host = (host or "").lower().strip(".")
    return host[4:] if host.startswith("www.") else host


def _yerel(host: str) -> bool:
    return host in ("localhost", "127.0.0.1", "::1", "[::1]") or host.endswith(".localhost")


def makine_sayisi() -> int:
    """Aynı kaynağa istek atan sunucu işlemi sayısı: ``KAYNAK_MAKINE_SAYISI``, yoksa ``TKGM_MAKINE_SAYISI``
    (fly.toml), yoksa Fly'da 2, yerelde 1. Geçersiz ya da 1'den küçük değer 1 sayılmaz, güvenli tarafta kalır."""
    for ad in ("KAYNAK_MAKINE_SAYISI", "TKGM_MAKINE_SAYISI"):
        d = (os.environ.get(ad) or "").strip()
        if d:
            return int(d) if d.isdigit() and int(d) >= 1 else 2
    return 2 if os.environ.get("FLY_APP_NAME") else 1


def ayar(host: str) -> Dict[str, Any]:
    """Ana bilgisayarın sınır değerleri: tablodaki en uzun eşleşen alan adı, yoksa varsayılan."""
    a = _alan(host)
    eslesen = sorted((d for d in SINIRLAR if a == d or a.endswith("." + d)), key=len, reverse=True)
    deger = dict(SINIRLAR[eslesen[0]]) if eslesen else {"aralik_s": EN_AZ_ARALIK_S, "gunluk": VARSAYILAN_GUNLUK,
                                                          "gerekce": "varsayılan (kamu kurumu, düşük hacim)"}
    deger["aralik_s"] = max(EN_AZ_ARALIK_S, float(deger["aralik_s"]))
    ortam = os.environ.get("KAYNAK_GUNLUK_" + (eslesen[0] if eslesen else a).upper().replace(".", "_"))
    if ortam and ortam.isdigit():
        deger["gunluk"] = min(int(deger["gunluk"]), int(ortam))     # yalnız daraltır
    m = makine_sayisi()
    deger["makine"] = m
    if not deger.get("aralik_makine_basina"):
        deger["aralik_s"] = deger["aralik_s"] * m                     # toplam hız tablodakini aşmaz
    deger["gunluk"] = max(1, int(deger["gunluk"]) // m)               # toplam günlük tablodakini aşmaz
    deger["alan"] = eslesen[0] if eslesen else a
    return deger


class KaynakSiniri:
    def __init__(self, host: str, aralik_s: float = EN_AZ_ARALIK_S, gunluk: int = VARSAYILAN_GUNLUK,
                 bekleme_s: float = VARSAYILAN_BEKLEME_S, hata_esigi: int = HATA_ESIGI, durma_s: float = DURMA_S,
                 saat: Callable[[], float] = time.monotonic, uyku: Callable[[float], None] = time.sleep,
                 gun: Optional[Callable[[], str]] = None):
        self.host = host
        self.aralik_s = max(EN_AZ_ARALIK_S, float(aralik_s))
        self.gunluk = int(gunluk)
        self.bekleme_s = float(bekleme_s)
        self.hata_esigi = int(hata_esigi)
        self.durma_s = float(durma_s)
        self._saat, self._uyku = saat, uyku
        self._gun = gun or (lambda: datetime.now(_TR).strftime("%Y-%m-%d"))
        self._sira = threading.Lock()          # aynı anda tek istek
        self._durum = threading.Lock()         # sayaçlar
        self._son_bitis = -1e18
        self._once_degil = 0.0                 # Retry-After ya da durma: bu ana kadar istek yok
        self._ardisik_hata = 0
        self._sayac_gun = ""
        self._sayac = 0

    # -- durum ------------------------------------------------------------- #
    def durum(self) -> Dict[str, Any]:
        with self._durum:
            return {"host": self.host, "aralik_s": self.aralik_s, "gunluk": self.gunluk,
                    "bugun": self._sayac if self._sayac_gun == self._gun() else 0,
                    "ardisik_hata": self._ardisik_hata,
                    "bekleme_kalan_s": round(max(0.0, self._once_degil - self._saat()), 1)}

    def _engel(self) -> None:
        """Günlük sınır ya da durma: istek hiç gitmez."""
        with self._durum:
            simdi = self._saat()
            if self._once_degil > simdi:
                neden = ("art arda %d hata, durma" % self._ardisik_hata if self._ardisik_hata >= self.hata_esigi
                         else "sunucunun Retry-After bekleme süresi")
                raise SinirDoldu(self.host, neden, self._once_degil - simdi)
            gun = self._gun()
            if self._sayac_gun != gun:
                self._sayac_gun, self._sayac = gun, 0
            if self._sayac >= self.gunluk:
                raise SinirDoldu(self.host, "günlük üst sınır %d istek doldu" % self.gunluk, 3600.0)

    # -- istek ------------------------------------------------------------- #
    def gir(self) -> None:
        """İstekten önce: engel yoksa sırayı alır ve aralığı bekler. Sonra mutlaka ``cik`` çağrılır."""
        self._engel()
        if not self._sira.acquire(timeout=self.bekleme_s):
            raise SinirDoldu(self.host, "aynı kaynağa önceki istek sürüyor", self.aralik_s)
        try:
            self._engel()                       # sıra beklerken durma başlamış olabilir
            with self._durum:
                bekle = self._son_bitis + self.aralik_s - self._saat()
            if bekle > self.bekleme_s:
                raise SinirDoldu(self.host, "istekler arası en az %.1f sn" % self.aralik_s, bekle)
            if bekle > 0:
                self._uyku(bekle)
            with self._durum:
                self._sayac += 1
        except BaseException:
            self._sira.release()
            raise

    def cik(self, status: int = 200, retry_after: Optional[str] = None) -> None:
        """İstekten sonra: aralık sayacı, Retry-After, art arda hata. Sırayı bırakır."""
        try:
            with self._durum:
                simdi = self._saat()
                self._son_bitis = simdi
                hata = status == 0 or status == 429 or status >= 500
                self._ardisik_hata = self._ardisik_hata + 1 if hata else 0
                if status in (429, 503) and retry_after:
                    ra = _retry_after_s(retry_after)
                    if ra:
                        self._once_degil = max(self._once_degil, simdi + min(ra, RETRY_AFTER_EN_COK))
                if self._ardisik_hata >= self.hata_esigi:
                    self._once_degil = max(self._once_degil, simdi + self.durma_s)
        finally:
            self._sira.release()


def _retry_after_s(deger: str) -> float:
    deger = (deger or "").strip()
    if deger.replace(".", "", 1).isdigit():
        return float(deger)
    try:
        from email.utils import parsedate_to_datetime
        t = parsedate_to_datetime(deger)
        return max(0.0, (t - datetime.now(t.tzinfo or timezone.utc)).total_seconds())
    except (TypeError, ValueError, IndexError):
        return 0.0


_KAYIT: Dict[str, KaynakSiniri] = {}
_KAYIT_KILIT = threading.Lock()


def al(url_ya_da_host: str) -> Optional[KaynakSiniri]:
    """Ana bilgisayarın işlem genelindeki tek sınırı; yerel adreste None."""
    host = urllib.parse.urlsplit(url_ya_da_host).hostname if "://" in url_ya_da_host else url_ya_da_host
    host = (host or "").lower()
    if not host or _yerel(host):
        return None
    a = ayar(host)
    with _KAYIT_KILIT:
        s = _KAYIT.get(a["alan"])
        if s is None:
            s = _KAYIT[a["alan"]] = KaynakSiniri(a["alan"], aralik_s=a["aralik_s"], gunluk=a["gunluk"])
        return s


def tablo() -> Dict[str, Dict[str, Any]]:
    """Şu ana kadar istek atılan her kaynağın sınırı ve sayaçları (durum aracı ve rapor için)."""
    with _KAYIT_KILIT:
        return {k: v.durum() for k, v in _KAYIT.items()}


def sifirla() -> None:
    """Testler için."""
    with _KAYIT_KILIT:
        _KAYIT.clear()
