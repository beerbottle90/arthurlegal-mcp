"""Kimliksiz kullanım sayacı (T107, A165): gün başına oturum ve araç çağrısı toplamları.

Ne sayılır
----------
Bir satır altı alandır, başka alan yoktur:

* ``gun``: Türkiye günü (UTC+3), ``2026-12-11``.
* ``uc``: isteği karşılayan uç: ``mcp`` (/mcp), ``dizin`` (/directory/mcp), ``openai`` (/openai/mcp).
* ``aile``: ``claude``, ``chatgpt``, ``al-kurulum``, ``denetim``, ``diger``. Ham istemci adı ve
  User-Agent hiçbir yere yazılmaz; yalnız bu beş kelimeden birine çevrilir (``aile()``). Bizim
  canlı denetimimiz (User-Agent ``ArthurLegal-dagitim``, istemci adı ``dagitim``) her zaman
  ``denetim`` satırına düşer, kullanıcı sayısına karışmaz.
* ``tur``: ``oturum`` (``initialize``), ``arac`` (``tools/call`` başarılı), ``arac-hata``
  (``tools/call`` sonucu ``isError``) ve süre dilimleri ``sure-1`` … ``sure-100``, ``sure-uzun``:
  çağrının sunucuda kaç saniyede yanıtlandığının üst sınırı. ``sure-5``, 2 saniyeden uzun ve en çok
  5 saniye demektir; hata veren çağrı da sayılır. Tek çağrının süresi yazılmaz, yalnız dilimin toplamı.
* ``ad``: araç adı; oturumda boş. Yalnız o uçta gerçekten var olan araç adları sayılır.
* ``adet``: toplam.

Sayılmayanlar: ``tools/list``, ``ping``, ``resources/*``, bildirimler, GET istekleri, sağlık
yoklaması, bilinmeyen araç adı, araç girdisi (sayaca hiç ulaşmaz). IP, oturum kimliği, User-Agent
metni, soru metni ve araç girdisi tutulmaz ve gönderilmez.

Nereye gider
------------
Her makine bellekte sayar. Bir arka plan iş parçacığı 10 dakikada bir toplamları
``SAYAC_URL``'ye (``https://arthurlegal.ai/api/sunucu-sayac``) ``Authorization: Bearer
<SAYAC_ANAHTARI>`` ile gönderir; gövde ``{"gonderim": <32 hex>, "satirlar": [...]}``. Gönderim
numarası pakete aittir, kişiye değil: Worker aynı numarayı ikinci kez saymaz, bu yüzden başarısız
görünen bir gönderim aynı numarayla yinelenir. Kapanma sinyalinde (SIGINT, SIGTERM) son bir gönderim
en çok ``KAPANIS_SINIRI_SN`` saniye dener, sonra eski davranış sürer.

Süre satırları sayım satırlarıyla aynı pakete konmaz: Worker tanımadığı tek bir tür görürse paketin
tamamını reddeder. Ayrı pakette, süreleri henüz tanımayan bir site yalnız süreleri düşürür, sayımlar
eksilmez.

Ne zaman açık
-------------
Yalnız üçü birlikteyse (``ortamdan()``): ``FLY_APP_NAME == "arthurlegal-mcp"``, ``SAYAC_URL`` https
adresi, ``SAYAC_ANAHTARI`` dolu. Yerel kurulumlar, CI, testler ve denetim logu test uygulaması hiçbir
yere bir şey göndermez; ``server.py`` o durumda düz ``Dispatcher`` kurar.

Hata ve gecikme
---------------
İstek yolunda yalnız kilit altında bir sözlük artırımı vardır; ağ isteği yanıt yolunda yoktur.
Sayma kodu yanıt üretildikten SONRA ve ``try`` içinde çalışır: hata olursa tek satır stderr, yanıt
aynen gider. Gönderilemeyen satırlar bellekte kalır; bellek ``SATIR_SINIRI`` satırla sınırlıdır,
aşan yeni satırlar ``diger``/``tasma`` satırında toplanır. Sürelerin sözlüğü ve sınırı ayrıdır.
"""

from __future__ import annotations

import json
import os
import re
import signal
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

import mcpcore

CANLI_UYGULAMA = "arthurlegal-mcp"
ARALIK_SN = 600
KAPANIS_SINIRI_SN = 3.0
ISTEK_SINIRI_SN = 10.0
# Bellekteki farklı satır sınırı. Worker bir gönderimde en çok 5.000 satır alır; tasma satırlarına pay kalsın.
SATIR_SINIRI = 4900
# Bir gönderimdeki satır: ~110 bayt × 2.000 ≈ 220 KB, Worker'ın 256 KB gövde sınırının altında.
PAKET_SATIRI = 2000
UA = "arthurlegal-mcp-sayac/1.0"

UCLAR = ("mcp", "dizin", "openai")
AILELER = ("claude", "chatgpt", "al-kurulum", "denetim", "diger")
TURLER = ("oturum", "arac", "arac-hata")
# Süre dilimleri: üst sınır (saniye, dahil) ve tür adı. Claude çağrıyı 100 saniyede keser, SURE_UZUN onu aşanlardır.
# Worker'ın izin listesiyle aynı olmalı.
SURE_DILIMLERI = ((1, "sure-1"), (2, "sure-2"), (5, "sure-5"), (10, "sure-10"), (30, "sure-30"), (60, "sure-60"),
                  (100, "sure-100"))
SURE_UZUN = "sure-uzun"
SURE_TURLERI = tuple(t for _, t in SURE_DILIMLERI) + (SURE_UZUN,)
ALANLAR = ("gun", "uc", "aile", "tur", "ad", "adet")
GOVDE_ALANLARI = ("gonderim", "satirlar")
TASMA = "tasma"
# Worker'ın kabul ettiği araç adı biçimi (worker/index.ts AD_BICIMI); uymayan ad sayılmaz, paketi bozmasın diye.
AD_BICIMI = re.compile(r"^[a-z0-9_]{1,64}$")

_TR = timezone(timedelta(hours=3))
# arayuz/al_arayuz.py ev_tani ile aynı kural ve aynı sıra (önce ChatGPT/Codex, sonra Claude).
_CHATGPT = re.compile(r"codex|openai|chatgpt", re.I)
_CLAUDE = re.compile(r"claude|anthropic", re.I)

Anahtar = Tuple[str, str, str, str, str]


def turkiye_gunu(simdi: Optional[float] = None) -> str:
    """Türkiye saatiyle gün (UTC+3, yaz saati yok); sitedeki ``turkiyeGunu`` ile aynı."""
    return datetime.fromtimestamp(time.time() if simdi is None else simdi, _TR).strftime("%Y-%m-%d")


def aile(istemci_adi: Any, ua: Any) -> str:
    """İstemci adı (yalnız ``initialize``'da gelir) ve User-Agent'tan kaba aile. Ham değer saklanmaz."""
    ad = str(istemci_adi or "").strip()
    ua = str(ua or "").strip()
    if ad.lower() == "dagitim" or ua.lower().startswith("arthurlegal-dagitim"):
        return "denetim"
    if ad.lower() == "arthurlegal-yerel" or ua.lower().startswith("arthurlegal-yerel"):
        return "al-kurulum"
    for metin in (ad, ua):
        if _CHATGPT.search(metin):
            return "chatgpt"
        if _CLAUDE.search(metin):
            return "claude"
    return "diger"


def sure_turu(saniye: float) -> str:
    """Sürenin düştüğü dilimin tür adı."""
    for sinir, tur in SURE_DILIMLERI:
        if saniye <= sinir:
            return tur
    return SURE_UZUN


def _uyar(ne: str, exc: BaseException) -> None:
    try:
        sys.stderr.write("sayac: %s başarısız (%s)\n" % (ne, type(exc).__name__))
    except Exception:  # noqa: BLE001 - stderr bile yazılamıyorsa yapacak bir şey yok
        pass


class _Yonlendirmesiz(urllib.request.HTTPRedirectHandler):
    """Yönlendirme izlenmez, HTTPError 3xx olarak döner: urllib aksi halde Authorization başlığını (anahtarı)
    yönlendirmenin gösterdiği adrese de gönderirdi."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401 (urllib imzası)
        return None


_ACICI = urllib.request.build_opener(_Yonlendirmesiz())


class Sayac:
    """Bellekte gün başına toplamlar ve onları gönderen iş parçacığı."""

    def __init__(self, url: str, anahtar: str, aralik: float = ARALIK_SN,
                 saat: Callable[[], float] = time.time, istek_siniri: float = ISTEK_SINIRI_SN,
                 satir_siniri: int = SATIR_SINIRI, paket_satiri: int = PAKET_SATIRI) -> None:
        self.url = url
        self._anahtar = anahtar
        self._aralik = aralik
        self._saat = saat
        self._istek_siniri = istek_siniri
        self._satir_siniri = satir_siniri
        self._paket_satiri = paket_satiri
        self._kilit = threading.Lock()          # yalnız sözlük; ağ isteği bu kilidi hiç tutmaz
        self._gonder_kilit = threading.Lock()   # bir anda tek gönderim (iş parçacığı ya da kapanış)
        self._sayilar: Dict[Anahtar, int] = {}
        self._sureler: Dict[Anahtar, int] = {}  # süre dilimleri; ayrı pakette gider
        self._bekleyenler: List[Tuple[str, List[Dict[str, Any]]]] = []
        self._dur = threading.Event()
        self._is: Optional[threading.Thread] = None

    # ------------------------------------------------------------------ sayma
    def artir(self, uc: str, aile_: str, tur: str, ad: str = "") -> None:
        try:
            anahtar = (turkiye_gunu(self._saat()), uc, aile_, tur, ad)
            with self._kilit:
                sozluk = self._sureler if tur in SURE_TURLERI else self._sayilar
                if anahtar not in sozluk and len(sozluk) >= self._satir_siniri:
                    anahtar = (anahtar[0], uc, "diger", tur, TASMA)
                sozluk[anahtar] = sozluk.get(anahtar, 0) + 1
        except Exception as exc:  # noqa: BLE001 - sayaç hiçbir koşulda çağrıyı bozmaz
            _uyar("artırım", exc)

    def anlik(self) -> Dict[Anahtar, int]:
        """Henüz paketlenmemiş sayıların kopyası (testler ve tanı için)."""
        with self._kilit:
            return dict(self._sayilar)

    def anlik_sureler(self) -> Dict[Anahtar, int]:
        """Henüz paketlenmemiş süre dilimlerinin kopyası (testler ve tanı için)."""
        with self._kilit:
            return dict(self._sureler)

    def bekleyen_satir(self) -> int:
        return sum(len(s) for _, s in self._bekleyenler)

    # ------------------------------------------------------------------ gönderme
    def _paketle(self) -> None:
        with self._kilit:
            sayilar, self._sayilar = self._sayilar, {}
            sureler, self._sureler = self._sureler, {}
        for sozluk in (sayilar, sureler):       # önce sayımlar; iki tür aynı pakete girmez
            satirlar = [dict(zip(ALANLAR, k + (n,))) for k, n in sorted(sozluk.items())]
            for i in range(0, len(satirlar), self._paket_satiri):
                self._bekleyenler.append((uuid.uuid4().hex, satirlar[i:i + self._paket_satiri]))

    def _post(self, kimlik: str, satirlar: List[Dict[str, Any]], sinir: float) -> int:
        """HTTP durum kodu; ağ hatası ya da zaman aşımında 0."""
        govde = json.dumps({"gonderim": kimlik, "satirlar": satirlar},
                           ensure_ascii=True, separators=(",", ":")).encode("ascii")
        istek = urllib.request.Request(self.url, data=govde, method="POST", headers={
            "Content-Type": "application/json", "Authorization": "Bearer " + self._anahtar,
            "User-Agent": UA})
        try:
            with _ACICI.open(istek, timeout=sinir) as yanit:
                return yanit.status
        except urllib.error.HTTPError as exc:
            exc.close()
            return exc.code
        except Exception:  # noqa: BLE001 - ağ, DNS, zaman aşımı: sonraki turda yeniden
            return 0

    def gonder(self, sinir: Optional[float] = None) -> bool:
        """Bekleyen paketleri ve yeni sayıları gönderir. True: hepsi gitti (ya da gönderecek bir şey yok).

        Başarısız paket aynı gönderim numarasıyla kalır ve sonraki turda önce o denenir; bekleyenler
        gitmeden yeni paket yapılmaz (yeni sayılar sözlükte, sınır içinde birikir). 2xx gitti demektir; 400, 401, 403, 404, 405, 413 ve 422 aynı gövdeyle
        hiç geçmeyeceği için paket bırakılır (tek satır stderr); öteki her şey (5xx, 408, 429, ağ) bekler.
        """
        bitis = time.monotonic() + (self._istek_siniri if sinir is None else sinir)
        kalan = max(0.0, bitis - time.monotonic())
        if not self._gonder_kilit.acquire(timeout=kalan):
            return False
        try:
            paketlendi = False
            while True:
                if not self._bekleyenler:
                    if paketlendi:
                        break
                    self._paketle()          # önce eski paketler gider, sonra yeni sayılar paketlenir
                    paketlendi = True
                    if not self._bekleyenler:
                        break
                kalan = bitis - time.monotonic()
                if kalan <= 0.05:
                    return False
                kimlik, satirlar = self._bekleyenler[0]
                durum = self._post(kimlik, satirlar, kalan)
                if 200 <= durum < 300:
                    self._bekleyenler.pop(0)
                elif durum in (400, 401, 403, 404, 405, 413, 422):
                    self._bekleyenler.pop(0)
                    sys.stderr.write("sayac: gönderim reddedildi (HTTP %d), %d satır bırakıldı\n"
                                     % (durum, len(satirlar)))
                else:
                    return False
            return True
        except Exception as exc:  # noqa: BLE001
            _uyar("gönderim", exc)
            return False
        finally:
            self._gonder_kilit.release()

    def _dongu(self) -> None:
        while not self._dur.wait(self._aralik):
            self.gonder()

    def baslat(self, sinyaller: Tuple[int, ...] = (signal.SIGINT, signal.SIGTERM)) -> None:
        """Gönderici iş parçacığını başlatır ve kapanış gönderimini sinyallere bağlar (ana iş parçacığından)."""
        self._is = threading.Thread(target=self._dongu, name="sayac", daemon=True)
        self._is.start()
        for s in sinyaller:
            onceki = signal.getsignal(s)

            def isleyici(signum: int, frame: Any, _onceki: Any = onceki) -> None:
                try:
                    self.gonder(KAPANIS_SINIRI_SN)
                except Exception as exc:  # noqa: BLE001
                    _uyar("kapanış gönderimi", exc)
                # Sonra eski davranış: SIGINT'te KeyboardInterrupt (run_http temiz kapanır), SIGTERM'de ölüm.
                if callable(_onceki):
                    _onceki(signum, frame)
                    return
                signal.signal(signum, _onceki if _onceki is not None else signal.SIG_DFL)
                os.kill(os.getpid(), signum)
            signal.signal(s, isleyici)

    def durdur(self) -> None:
        self._dur.set()

    def dispatcher(self, uc: str) -> Callable[..., "SayanDispatcher"]:
        """``Dispatcher(...)`` ile aynı argümanları alan, ``uc`` için sayan kurucu."""
        if uc not in UCLAR:
            raise ValueError(uc)

        def kur(*args: Any, **kw: Any) -> SayanDispatcher:
            return SayanDispatcher(self, uc, *args, **kw)
        return kur


class SayanDispatcher(mcpcore.Dispatcher):
    """``Dispatcher``'ın aynısı; yanıt üretildikten sonra yöntem adına, istemci adına, araç adına ve
    ``isError``'a bakıp sayar, araç çağrısının süresini dilimine yazar. Araç girdisine (``arguments``) hiç dokunmaz, yanıtı değiştirmez."""

    def __init__(self, sayac: Sayac, uc: str, *args: Any, **kw: Any) -> None:
        super().__init__(*args, **kw)
        self._sayac = sayac
        self._uc = uc

    def handle(self, msg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        bas = time.monotonic()
        yanit = super().handle(msg)
        try:
            self._say(msg, yanit, time.monotonic() - bas)
        except Exception as exc:  # noqa: BLE001 - sayaç hiçbir koşulda çağrıyı bozmaz
            _uyar("sayım", exc)
        return yanit

    def _say(self, msg: Any, yanit: Any, saniye: float) -> None:
        if not isinstance(msg, dict) or msg.get("id") is None or not isinstance(yanit, dict):
            return
        sonuc = yanit.get("result")
        if not isinstance(sonuc, dict):
            return
        yontem = msg.get("method")
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
        if yontem == "initialize":
            istemci = params.get("clientInfo") if isinstance(params.get("clientInfo"), dict) else {}
            self._sayac.artir(self._uc, aile(istemci.get("name"), mcpcore.istek_ua()), "oturum", "")
        elif yontem == "tools/call":
            ad = params.get("name")
            if isinstance(ad, str) and ad in self.by_name and AD_BICIMI.match(ad):
                tur = "arac-hata" if sonuc.get("isError") is True else "arac"
                aile_ = aile(None, mcpcore.istek_ua())
                self._sayac.artir(self._uc, aile_, tur, ad)
                self._sayac.artir(self._uc, aile_, sure_turu(saniye), ad)


def ortamdan(ortam: Optional[Mapping[str, str]] = None) -> Optional[Sayac]:
    """Canlı uygulamada, adres ve anahtar varsa bir ``Sayac``; aksi hâlde None (hiçbir şey açılmaz)."""
    ortam = os.environ if ortam is None else ortam
    if ortam.get("FLY_APP_NAME") != CANLI_UYGULAMA:
        return None
    url = (ortam.get("SAYAC_URL") or "").strip()
    anahtar = (ortam.get("SAYAC_ANAHTARI") or "").strip()
    if not url.startswith("https://") or not anahtar:
        return None
    return Sayac(url, anahtar)
