"""Resmî kaynaktan canlı okuma: tek istek, sınır katmanı, kısa önbellek, üç dilli UYARI (T088).

Yabancı resmî kaynak arka uçlarının (it_, echr_, cz_, kz_, il_) ortak istemcisi. Her arka uç dizininde bu dosyanın
bayt bayt aynı bir kopyası durur (mcpcore.py ve retrieval.py gibi); ``tests/test_canli_kaynak_kopyalari.py``
kopyaların ayrışmasını yakalar. Değişiklik önce burada yapılır, sonra öteki dizinlere kopyalanır.

Kurallar (A51, A72; kurum kancası sınırları):

* Her istek ``arthur-tr-hukuk-mcp/sinir.py`` üzerinden gider: ana bilgisayar başına istekler arası en az 2 sn,
  aynı anda tek istek, günlük üst sınır, 429 ve 503'te Retry-After, art arda 3 hatada durma. Sınır katmanı ayrıca
  kopyalanmaz: ağ geçidinde Türkiye arka ucu onu ``sinir`` adıyla zaten yükler; tek başına çalışmada aynı dosya
  ``importlib`` ile aynı adla yüklenir. Bulunamazsa istek hiç gitmez (kapalı kalır).
* Yeniden deneme yok: bir çağrı kaynağa en çok bir istek gönderir.
* İstek yalnız arka ucun izinli ana bilgisayarlarına, https ile gider. Yönlendirme hiç izlenmez: izlenen her adım
  sınır katmanının saymadığı ikinci bir istek olurdu; bu kaynakların hiçbiri yönlendirme istemez (07.12.2026).
* İstemci adı açıktır (``UA``); tarayıcı taklidi yapılmaz.
* Aynı istek kısa süre (``ONBELLEK_S``) önbellekten cevaplanır; hata önbelleğe alınmaz. Önbellek bütün arka uçlarda
  ortaktır ve bayt ile sınırlıdır (``ONBELLEK_TOPLAM_BAYT``); büyük yanıt (``ONBELLEK_KAYIT_BAYT`` üstü) saklanmaz.
* TLS doğrulaması hiçbir kaynakta kapanmaz. Sunucusu ara sertifikayı göndermeyen kaynak (Adilet, 10.12.2026) için
  arka uç o ana bilgisayara resmî ara sertifikayı ``ara_sertifika_ekle`` ile bildirir: sertifika yalnız zincir
  kurmaya yardım eder, güven kökü olmaz (kısmi zincir kapalı), zincir sistemdeki köke bağlanmak zorundadır ve ana
  bilgisayar adı denetimi sürer.
"""

from __future__ import annotations

import html as _html
import importlib.util
import json
import os
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

UA = "Arthur/1.0 (+https://arthurlegal.ai; resmi kaynak, tek istek)"
ZAMAN_ASIMI_S = 30.0
EN_COK_BAYT = 8 * 1024 * 1024
ONBELLEK_S = 900.0
ONBELLEK_EN_COK = 64
ONBELLEK_TOPLAM_BAYT = 32 * 1024 * 1024  # ağ geçidinde beş arka uç tek önbelleği paylaşır (Fly makinesi 1 GB)
ONBELLEK_KAYIT_BAYT = 1024 * 1024  # bundan büyük yanıt (tam yasa, uzun karar) her seferinde kaynaktan okunur

UYARI = {
    "tr": "UYARI: veri çekilemedi, teyidiniz gerekli: {0}",
    "az": "XƏBƏRDARLIQ: məlumat əldə edilmədi, təsdiqiniz tələb olunur: {0}",
    "en": "WARNING: data could not be retrieved, please verify: {0}",
}
BULUNAMADI = {
    "tr": "Kaynak bu kimlikle bir kayıt döndürmedi. Kimliği resmî sayfadan teyit ediniz: {0}",
    "az": "Mənbə bu identifikatorla qeyd qaytarmadı. İdentifikatoru rəsmi səhifədən təsdiq edin: {0}",
    "en": "The source returned no record for this identifier. Please check it on the official page: {0}",
}


class KaynakHatasi(Exception):
    """Kaynaktan veri alınamadı. ``kod`` modele giden ``error_code`` olur."""

    def __init__(self, kod: str, mesaj: str, url: str = "", durum: int = 0) -> None:
        super().__init__(mesaj)
        self.kod = kod
        self.mesaj = mesaj
        self.url = url
        self.durum = durum


# --------------------------------------------------------------------------- #
# Sınır katmanı                                                                #
# --------------------------------------------------------------------------- #
_SINIR_KILIT = threading.Lock()


def sinir_modulu() -> Any:
    """``arthur-tr-hukuk-mcp/sinir.py``: önce yüklü kopya, yoksa dosyadan aynı adla. Bulunamazsa KaynakHatasi."""
    mod = sys.modules.get("sinir")
    if mod is not None and hasattr(mod, "al"):
        return mod
    with _SINIR_KILIT:
        mod = sys.modules.get("sinir")
        if mod is not None and hasattr(mod, "al"):
            return mod
        kok = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        yol = os.path.join(kok, "arthur-tr-hukuk-mcp", "sinir.py")
        if not os.path.isfile(yol):
            raise KaynakHatasi("UPSTREAM_ERROR", "kaynak sınır katmanı (sinir.py) bulunamadı; istek gönderilmedi")
        spec = importlib.util.spec_from_file_location("sinir", yol)
        mod = importlib.util.module_from_spec(spec)
        sys.modules["sinir"] = mod
        try:
            spec.loader.exec_module(mod)
        except BaseException:
            sys.modules.pop("sinir", None)
            raise
        return mod


# --------------------------------------------------------------------------- #
# TLS: eksik zincir                                                            #
# --------------------------------------------------------------------------- #
# ana bilgisayar -> ara sertifikalar (PEM). Yalnız ``ara_sertifika_ekle`` doldurur; bağlam ilk istekte kurulur.
_ARA_SERTIFIKA: Dict[str, str] = {}
_TLS_BAGLAM: Dict[str, ssl.SSLContext] = {}
_TLS_KILIT = threading.Lock()
_PEM = re.compile(r"-----BEGIN CERTIFICATE-----[A-Za-z0-9+/=\s]+?-----END CERTIFICATE-----")


def ara_sertifika_ekle(host: str, pem_yolu: str) -> None:
    """``host`` sunucusu zincirdeki ara sertifikayı göndermiyorsa resmî ara sertifikayı (PEM dosyası) bildirir.

    Doğrulamayı gevşetmez: sertifika sistem kökleriyle aynı depoya girer, kısmi zincir kapalı kalır (Python 3.13
    öntanımlı bağlamı onu açar), yani zincir yine sistemdeki güvenilir köke ulaşmak zorundadır. Dosyada sertifika
    yoksa hata verir: sessizce boş bağlamla devam etmek, sorunu canlıda yeniden gizlerdi."""
    with open(pem_yolu, encoding="ascii", errors="ignore") as fh:
        bloklar = _PEM.findall(fh.read())
    if not bloklar:
        raise ValueError("%s içinde PEM sertifika yok" % pem_yolu)
    with _TLS_KILIT:
        _ARA_SERTIFIKA[host.lower()] = "\n".join(bloklar) + "\n"
        _TLS_BAGLAM.pop(host.lower(), None)


def tls_baglami(host: str) -> Optional[ssl.SSLContext]:
    """Ara sertifikası bildirilmiş ana bilgisayar için doğrulayan bağlam; öteki her kaynakta ``None`` (öntanımlı)."""
    host = (host or "").lower()
    with _TLS_KILIT:
        pem = _ARA_SERTIFIKA.get(host)
        if pem is None:
            return None
        baglam = _TLS_BAGLAM.get(host)
        if baglam is None:
            baglam = ssl.create_default_context()  # CERT_REQUIRED, ad denetimi, sistem kökleri
            baglam.verify_flags &= ~getattr(ssl, "VERIFY_X509_PARTIAL_CHAIN", 0)
            baglam.load_verify_locations(cadata=pem)
            _TLS_BAGLAM[host] = baglam
        return baglam


# --------------------------------------------------------------------------- #
# Gönderme                                                                     #
# --------------------------------------------------------------------------- #
class _Yonlendirme(urllib.request.HTTPRedirectHandler):
    """Yönlendirme izlenmez (modül belgesi): her 3xx bir hata olur ve ikinci istek gitmez.

    Yalnız ana bilgisayara bakmak yetmezdi: http'ye düşürme, başka kapı, kullanıcı bilgili adres ve sınır katmanının
    saymadığı adımlar (en çok 10) mümkün olurdu."""

    def __init__(self, izinli: Iterable[str]) -> None:
        super().__init__()
        self.izinli = {h.lower() for h in izinli}

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401 (urllib imzası)
        hedef = urllib.parse.urlsplit(newurl)
        raise KaynakHatasi("UPSTREAM_ERROR", "kaynak yönlendirme döndürdü (HTTP %d, %s); izlenmedi"
                           % (code, (hedef.hostname or "?")[:80]), req.full_url, code)


def _gonder(method: str, url: str, govde: Optional[bytes], basliklar: Dict[str, str], zaman_asimi: float,
            en_cok_bayt: int, izinli: Tuple[str, ...]) -> Tuple[int, Dict[str, str], bytes]:
    """Tek istek, sınır katmanından geçerek. Testler ``GONDERICI``yı değiştirir, bunu değil."""
    sinir = sinir_modulu()
    kapi = sinir.al(url)
    if kapi is not None:
        try:
            kapi.gir()
        except sinir.SinirDoldu as exc:
            host = urllib.parse.urlsplit(url).hostname or exc.host
            raise KaynakHatasi("UPSTREAM_RATE_LIMIT", sinir.mesaj(host, exc.neden, exc.bekle_s), url, 429) from None
    durum, retry_after = 0, None
    try:
        baglam = tls_baglami(urllib.parse.urlsplit(url).hostname or "")
        isleyiciler: List[Any] = [_Yonlendirme(izinli)]
        if baglam is not None:
            isleyiciler.append(urllib.request.HTTPSHandler(context=baglam))
        opener = urllib.request.build_opener(*isleyiciler)
        req = urllib.request.Request(url, data=govde, method=method, headers=basliklar)
        with opener.open(req, timeout=zaman_asimi) as resp:
            durum = resp.status
            veri = resp.read(en_cok_bayt + 1)
            if len(veri) > en_cok_bayt:
                raise KaynakHatasi("UPSTREAM_ERROR", "yanıt %d bayttan büyük, okunmadı" % en_cok_bayt, url, durum)
            return durum, {k.lower(): v for k, v in resp.headers.items()}, veri
    except KaynakHatasi:
        raise
    except urllib.error.HTTPError as exc:
        durum = exc.code
        retry_after = exc.headers.get("Retry-After") if exc.headers else None
        govde_ = exc.read(4096) if hasattr(exc, "read") else b""
        kod = {404: "NOT_FOUND", 400: "BAD_REQUEST", 401: "UPSTREAM_REFUSED", 403: "UPSTREAM_REFUSED",
               429: "UPSTREAM_RATE_LIMIT"}.get(exc.code, "UPSTREAM_ERROR")
        ek = govde_.decode("utf-8", "replace").strip()[:200]
        raise KaynakHatasi(kod, "HTTP %d%s" % (exc.code, (": " + ek) if ek else ""), url, exc.code) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
        durum = 0
        raise KaynakHatasi("UPSTREAM_ERROR", "bağlantı kurulamadı: %s" % exc, url, 0) from None
    finally:
        if kapi is not None:
            kapi.cik(durum, retry_after)


GONDERICI: Callable[..., Tuple[int, Dict[str, str], bytes]] = _gonder

# anahtar -> (bitiş, yanıt, bayt). Süresi geçen kayıt her eklemede atılır; sayı ya da bayt sınırı aşılacaksa
# bitişi en yakın olanlar çıkar.
_ONBELLEK: Dict[Tuple[str, str, bytes], Tuple[float, Tuple[int, Dict[str, str], bytes], int]] = {}
_ONBELLEK_KILIT = threading.Lock()
_onbellek_bayt = 0


def _onbellege_koy(anahtar: Tuple[str, str, bytes], simdi: float, sonuc: Tuple[int, Dict[str, str], bytes]) -> None:
    global _onbellek_bayt
    boyut = len(anahtar[1]) + len(anahtar[2]) + len(sonuc[2])
    with _ONBELLEK_KILIT:
        for k in [k for k, kayit in _ONBELLEK.items() if kayit[0] <= simdi]:
            _onbellek_bayt -= _ONBELLEK.pop(k)[2]
        eski = _ONBELLEK.pop(anahtar, None)
        if eski is not None:
            _onbellek_bayt -= eski[2]
        if boyut > ONBELLEK_KAYIT_BAYT:
            return
        while _ONBELLEK and (len(_ONBELLEK) >= ONBELLEK_EN_COK or _onbellek_bayt + boyut > ONBELLEK_TOPLAM_BAYT):
            _onbellek_bayt -= _ONBELLEK.pop(min(_ONBELLEK, key=lambda k: _ONBELLEK[k][0]))[2]
        _ONBELLEK[anahtar] = (simdi + ONBELLEK_S, sonuc, boyut)
        _onbellek_bayt += boyut


def onbellek_durumu() -> Dict[str, int]:
    """Kayıt sayısı ve toplam bayt (test ve tanı için)."""
    with _ONBELLEK_KILIT:
        return {"kayit": len(_ONBELLEK), "bayt": _onbellek_bayt}


def istek(method: str, url: str, *, izinli: Iterable[str], govde: Any = None, kabul: str = "application/json",
          basliklar: Optional[Dict[str, str]] = None, zaman_asimi: float = ZAMAN_ASIMI_S,
          en_cok_bayt: int = EN_COK_BAYT) -> Tuple[int, Dict[str, str], bytes]:
    """Kaynağa tek istek. ``govde`` sözlük ya da liste ise JSON gönderilir. İzinli olmayan ana bilgisayar reddedilir."""
    izinli_ = tuple(h.lower() for h in izinli)
    parca = urllib.parse.urlsplit(url)
    if parca.scheme != "https" or (parca.hostname or "").lower() not in izinli_:
        raise KaynakHatasi("BAD_REQUEST", "adres bu kaynağın izinli ana bilgisayarlarında değil", url)
    hdrs = {"User-Agent": UA, "Accept": kabul}
    if isinstance(govde, (dict, list)):
        govde = json.dumps(govde, ensure_ascii=False).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    elif isinstance(govde, str):
        govde = govde.encode("utf-8")
    hdrs.update(basliklar or {})
    anahtar = (method, url, govde or b"")
    simdi = time.monotonic()
    with _ONBELLEK_KILIT:
        kayit = _ONBELLEK.get(anahtar)
        if kayit and kayit[0] > simdi:
            return kayit[1]
    sonuc = GONDERICI(method, url, govde, hdrs, zaman_asimi, en_cok_bayt, izinli_)
    _onbellege_koy(anahtar, simdi, sonuc)
    return sonuc


def onbellegi_bosalt() -> None:
    global _onbellek_bayt
    with _ONBELLEK_KILIT:
        _ONBELLEK.clear()
        _onbellek_bayt = 0


def json_al(method: str, url: str, **kw: Any) -> Any:
    _, _, veri = istek(method, url, **kw)
    try:
        return json.loads(veri.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise KaynakHatasi("UPSTREAM_ERROR", "kaynak JSON yerine başka bir şey döndürdü (%s)" % exc, url) from None


def metin_al(method: str, url: str, **kw: Any) -> str:
    _, bas, veri = istek(method, url, **kw)
    m = re.search(r"charset=([\w-]+)", bas.get("content-type", ""))
    try:
        return veri.decode(m.group(1) if m else "utf-8", "replace")
    except LookupError:
        return veri.decode("utf-8", "replace")


# --------------------------------------------------------------------------- #
# Uyarı ve hata sonuçları                                                      #
# --------------------------------------------------------------------------- #
def uc_dil(sablon: Dict[str, str], adres: str, kod: str) -> Dict[str, Any]:
    """``uyarilar`` (üç dil), ``uyari`` (Türkçe) ve ``uyari_diller``: bddk.py ile aynı biçim."""
    u = dict({d: sablon[d].format(adres) for d in ("tr", "az", "en")}, kod=kod)
    return {"uyarilar": [u], "uyari": u["tr"], "uyari_diller": {d: u[d] for d in ("tr", "az", "en")}}


def hata_sonucu(exc: KaynakHatasi, kaynak_sayfasi: str) -> Dict[str, Any]:
    """Model için hata: ``error``, ``error_code``, ``source_url`` ve üç dilli UYARI (bulunamadıysa bulunamadı notu).

    Sınır mesajı ``UPSTREAM_RATE_LIMIT`` ile başlar; ``mcpcore.sinir_esitle`` sonucu öteki kaynaklarla eşitler."""
    out: Dict[str, Any] = {"error": exc.mesaj, "error_code": exc.kod, "source_url": kaynak_sayfasi}
    if exc.kod == "NOT_FOUND":
        out["found"] = False
        out.update(uc_dil(BULUNAMADI, kaynak_sayfasi, "NOT_FOUND"))
    else:
        out.update(uc_dil(UYARI, kaynak_sayfasi, "VERI_CEKILEMEDI"))
    return out


def not_(metinler: Dict[str, str], kod: str) -> Dict[str, str]:
    """Kullanıcıya görünen üç dilli not (tr, az, en, kod)."""
    return {"tr": metinler["tr"], "az": metinler["az"], "en": metinler["en"], "kod": kod}


# --------------------------------------------------------------------------- #
# Metin                                                                        #
# --------------------------------------------------------------------------- #
# Kaynaktan gelen HTML bozuk olabilir: desenler doğrusal kalır (kapanmayan binlerce "<script" ya da "<" ikinci
# dereceden yavaşlamaya yol açmaz; güvenlik incelemesi L2, 07.12.2026).
_BLOK_AC = re.compile(r"(?i)<(script|style|head)\b[^<>]*>?")
_BLOK_KAPA = {ad: re.compile(r"(?i)</%s\s*>" % ad) for ad in ("script", "style", "head")}
_SATIR = re.compile(r"(?i)<\s*(br|/p|/div|/h[1-6]|/li|/tr|/table|/blockquote|/article|/section)\s*/?>")
_ETIKET = re.compile(r"<[^<>]*>")


def _bloklari_at(t: str) -> str:
    """``<script>``, ``<style>``, ``<head>`` bloklarını kapanışlarıyla birlikte atar. Kapanmayan blok atılmaz (yalnız
    açılış etiketi gider), bir adın kapanışı bir kez bulunamazsa o ad için bir daha aranmaz."""
    out: List[str] = []
    i = 0
    kapanmayan = set()
    while True:
        m = _BLOK_AC.search(t, i)
        if m is None:
            out.append(t[i:])
            return "".join(out)
        out.append(t[i:m.start()])
        out.append(" ")
        ad = m.group(1).lower()
        k = None if ad in kapanmayan else _BLOK_KAPA[ad].search(t, m.end())
        if k is None:
            kapanmayan.add(ad)
            i = m.end()
        else:
            i = k.end()


def html_metne(html: str) -> str:
    """HTML'den düz metin: betik ve stil atılır, blok sonları satır olur, boşluk sadeleşir."""
    t = _bloklari_at(html or "")
    t = _SATIR.sub("\n", t)
    t = _ETIKET.sub(" ", t)
    t = _html.unescape(t).replace("\xa0", " ").replace("\r", "")
    satirlar = [" ".join(s.split()) for s in t.split("\n")]
    out: List[str] = []
    for s in satirlar:
        if s or (out and out[-1]):
            out.append(s)
    return "\n".join(out).strip()


def parcala(metin: str, baslangic: int = 0, uzunluk: int = 20000) -> Dict[str, Any]:
    """Uzun metnin bir dilimi: ``text``, ``offset``, ``total_chars``, ``next_offset`` (bittiyse None)."""
    baslangic = tam_sayi(baslangic, 0, 0, 10 ** 9)
    uzunluk = tam_sayi(uzunluk, 20000, 500, 60000)
    dilim = metin[baslangic:baslangic + uzunluk]
    son = baslangic + len(dilim)
    return {"text": dilim, "offset": baslangic, "total_chars": len(metin),
            "next_offset": son if son < len(metin) else None}


def tam_sayi(deger: Any, varsayilan: int, en_az: int, en_cok: int) -> int:
    try:
        n = int(deger)
    except (TypeError, ValueError, OverflowError):
        return varsayilan
    return max(en_az, min(n, en_cok))
