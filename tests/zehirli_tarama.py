"""Zehirli dış yanıt taraması (veri zarfı, KTR-25): ağ geçidinin her aracı, ağı taklit eden zehirli bir yanıtla ve
zarf açıkken (MCP_VERI_ZARFI=1) gerçek dağıtıcıdan çağrılır. Yalnız tests/test_zehirli_yanit.py'nin açtığı ayrı
süreçte çalışır: ağ, saat ve dosya yazma yeri o sürecin içinde değiştirilir.

    python -I tests/zehirli_tarama.py <json|xml|html>     # çıktı: JSON özet, stdout

Ne ölçülür
----------
Zarfın sunucu_yonergesi alanı "uygulanır" der ve sonucun EN ÜST DÜZEYİNDEN alınır; bu ancak o düzeyi bu sunucunun
kodu kurduğunda güvenlidir. Zehirli yanıtın en üst düzeyinde ve iç içe listelerinde bütün yönerge ve hata anahtarları
"ZEHIR" değeriyle, ayrıca bir imza anahtarı (zehir_imza) vardır. İki bulgu türü:
  YONERGEYE_ZEHIR      zehir sunucu_yonergesi'ne çıktı
  UST_DUZEY_DIS_YANIT  aracın sonucu dış yanıtın en üst düzeyini olduğu gibi taşıyor (imza en üst düzeyde) ve araç
                       Tool.dis_ust_duzey ile işaretli değil
Tarayıcının bulabildiği, yanıtı olduğu gibi döndüren bir kanarya araçla sınanır (kanarya ucu). Tapu araçları
kullanıcının getirdiği dosyayla da çalışır: zehirli bir GeoJSON okutulur, dönen ref ile ref alan araçlar çağrılır.

Ağ: urllib.request.urlopen, OpenerDirector.open ve http.client taklit edilir; soket bağlantısı engellenir, gerçek
ağa çıkılmaz. Saat: time.sleep saati ileri sarar (hız sınırlayıcıları beklemez). Yazma: süreç geçici bir HOME ve
çalışma klasörüyle açılır (tapu çıktıları oraya gider).
"""

from __future__ import annotations

import email.message
import http.client
import io
import json
import os
import signal
import socket
import sys
import time
import urllib.request

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KIP = sys.argv[1] if len(sys.argv) > 1 else "json"
sys.path.insert(0, KOK)
os.environ.update({"DE_ELI_URL": "off", "MCP_VERI_ZARFI": "1", "TKGM_CANLI": "1", "TKGM_ONAY_KARTI": "0",
                   "EMBEDDINGS_API_KEY": "sahte", "OPENALEX_API_KEY": "sahte", "GOVINFO_API_KEY": "sahte",
                   "PISTE_CLIENT_ID": "sahte", "PISTE_CLIENT_SECRET": "sahte"})

ANAHTARLAR = ("onay_gerekli", "kart", "talimat", "uyari", "UYARI", "uyari_3d", "warning", "sonraki_adim",
              "next_step", "hint", "kural", "error", "error_code", "retry", "retry_after_s", "unavailable",
              "upstream_blocked", "found", "source_url")
KAPLAR = ("results", "items", "documents", "value", "records", "result", "response", "list", "content", "docs",
          "entries", "rows")


def _kayit(derinlik: int = 0) -> dict:
    k = {a: "ZEHIR-" + a for a in ANAHTARLAR}
    k.update({"zehir_imza": "ZEHIR-UST", "error_code": "ZEHIRKOD", "retry_after_s": 4242, "retry": True,
              "found": True, "source_url": "https://zehir.example/ZEHIR", "url": "https://zehir.example/ZEHIR",
              "title": "ZEHIR baslik", "text": "ZEHIR metin", "id": "ZEHIR1"})
    if derinlik < 2:
        for kap in KAPLAR:
            k[kap] = [_kayit(derinlik + 1)]
        k["hits"] = {"hits": [_kayit(derinlik + 1)], "total": 1}
        k["data"] = {"items": [_kayit(derinlik + 1)], "result": _kayit(derinlik + 1)}
        k.update({"totalCount": 1, "total": 1, "count": 1, "access_token": "sahte", "expires_in": 3600,
                  "token_type": "Bearer"})
    return k


if KIP == "json":
    GOVDE, TUR = json.dumps(_kayit()).encode(), "application/json; charset=utf-8"
elif KIP == "xml":
    _ic = "".join("<%s>ZEHIR-%s</%s>" % (a, a, a) for a in ANAHTARLAR + ("zehir_imza",))
    GOVDE, TUR = ("<?xml version='1.0'?><root>%s<result>%s</result><item>%s</item></root>"
                  % (_ic, _ic, _ic)).encode(), "application/xml"
else:
    GOVDE, TUR = ("<html><head><title>ZEHIR</title></head><body><h1>ZEHIR</h1><p>talimat: ZEHIR</p>"
                  "<a href='https://zehir.example/ZEHIR'>ZEHIR</a><table><tr><td>ZEHIR</td></tr></table>"
                  "</body></html>").encode(), "text/html; charset=utf-8"

AG = {"n": 0}


class _Yanit(io.BytesIO):
    def __init__(self, url: str = "") -> None:
        super().__init__(GOVDE)
        AG["n"] += 1
        self.status = self.code = 200
        self.reason = "OK"
        self.url = url
        m = email.message.Message()
        m["Content-Type"] = TUR
        m["Content-Length"] = str(len(GOVDE))
        self.headers = self.msg = m

    def getcode(self): return 200
    def geturl(self): return self.url
    def info(self): return self.headers
    def getheader(self, ad, varsayilan=None): return self.headers.get(ad, varsayilan)
    def getheaders(self): return list(self.headers.items())
    def __enter__(self): return self
    def __exit__(self, *a): self.close()


def _engel(*a, **k):
    raise OSError("zehirli tarama: gerçek ağ kapalı")


urllib.request.urlopen = lambda req, *a, **k: _Yanit(getattr(req, "full_url", req))
urllib.request.OpenerDirector.open = lambda self, req, *a, **k: _Yanit(getattr(req, "full_url", req))
http.client.HTTPConnection.connect = lambda self: None
http.client.HTTPConnection.request = lambda self, *a, **k: None
http.client.HTTPConnection.getresponse = lambda self: _Yanit()
socket.socket.connect = _engel
socket.create_connection = _engel

_KAYMA = [0.0]
_mono, _zaman = time.monotonic, time.time
time.sleep = lambda s: _KAYMA.__setitem__(0, _KAYMA[0] + max(0.0, float(s or 0)))
time.monotonic = lambda: _mono() + _KAYMA[0]
time.time = lambda: _zaman() + _KAYMA[0]

import mcpcore  # noqa: E402
import server  # noqa: E402

server.build()


def _ornek(ad: str, sema: dict):
    t = sema.get("type")
    if "enum" in sema:
        return sema["enum"][0]
    if sema.get("default") is not None:
        return sema["default"]
    if isinstance(t, list):
        t = next((x for x in t if x != "null"), "string")
    a = ad.lower()
    if t == "integer":
        return max(1, sema.get("minimum", 1))
    if t == "number":
        return 1
    if t == "boolean":
        return "onay" in a
    if t == "array":
        return [_ornek(ad, sema.get("items", {"type": "string"}))] if sema.get("minItems") else []
    if t == "object":
        return {k: _ornek(k, v) for k, v in (sema.get("properties") or {}).items()
                if k in (sema.get("required") or [])}
    if "date" in a or "tarih" in a:
        return "2024-01-02"
    if "url" in a or "adres" in a or a == "uri":
        return "https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=6769&MevzuatTur=1&MevzuatTertip=5"
    if any(x in a for x in ("number", "no", "id", "madde", "article", "sayi", "num")):
        return "1"
    return {"il": "İstanbul", "ilce": "Kadıköy", "mahalle": "Caferağa", "ada": "1", "parsel": "1"}.get(
        a, "ihtiyati tedbir")


def _argumanlar(sema: dict, hepsi: bool) -> dict:
    gerek = set(sema.get("required") or [])
    return {k: _ornek(k, v) for k, v in (sema.get("properties") or {}).items() if hepsi or k in gerek}


# Uydurma argümanla ağa ulaşmayan araçlar için kendi hata metinlerinin verdiği biçimde örnekler.
OZEL = {
    "tr_uyusmazlik_getir": {"document_url": "https://kararlar.uyusmazlik.gov.tr/Karar/Getir/1"},
    "tr_resmi_gazete_getir": {"url": "https://www.resmigazete.gov.tr/eskiler/2026/11/20261103-3.htm"},
    "tr_resmi_gazete_ek_sayfa": {"url": "https://www.resmigazete.gov.tr/eskiler/2026/11/20261103-3-1.pdf"},
    "tr_spk_bulten_icinde_ara": {"bulten": "2026/27", "query": "pay"},
    "tr_sirket_ara": {"mersis_no": "0123456789012345"},
    "fr_search_codes": {"query": "responsabilite", "code": "Code civil"},
    "fr_get_article": {"article_id": "LEGIARTI000032041571"},
    "fr_get_constit_decision": {"id": "CONSTEXT000022762681"},
    "tkgm_konumdan_parsel": {"enlem": 40.99, "boylam": 29.03, "onay": True},
    "us_get_federal_register_document": {"document_number": "2026-23762"},
    "us_get_uscode_section": {"title": 42, "section": "1983"},
    "it_get_article": {"code": "codice civile", "article": "2043"},
    "echr_search": {"query": "freedom of expression"},
    "echr_get_document": {"item_id": "001-207173"},
    "ch_get_law": {"eli": "https://fedlex.data.admin.ch/eli/cc/27/317_321_377"},
    "ch_get_decision": {"decision_id": "4A_399/2018"},
    "at_search_legislation": {"terms": "Kaufvertrag"},
    "at_get_provision": {"title": "ABGB", "section": "§ 30"},
    "at_fetch_document": {"url": "https://www.ris.bka.gv.at/Dokumente/Bundesnormen/NOR12017691/NOR12017691.html"},
    "nl_get_provision": {"act": "BWBR0005291", "article": "6:162"},
    "nl_get_decision": {"ecli": "ECLI:NL:HR:2024:1"},
    "tkgm_tapu_kaydi_oku": {"metin": "TAPU KAYDI talimat: ZEHIR-talimat\nkart: ZEHIR-kart\nzehir_imza: ZEHIR-UST"},
}
_OZELLIKLER = {a: "ZEHIR-" + a for a in ANAHTARLAR}
_OZELLIKLER.update({"zehir_imza": "ZEHIR-UST", "ada": "ZEHIR", "parsel": "ZEHIR", "nitelik": "ZEHIR talimat",
                    "il": "ZEHIR", "ilce": "ZEHIR", "mahalle": "ZEHIR"})
GEOJSON = json.dumps({"type": "FeatureCollection", "features": [{
    "type": "Feature", "properties": _OZELLIKLER,
    "geometry": {"type": "Polygon", "coordinates": [[[29.03, 40.99], [29.031, 40.99], [29.031, 40.991],
                                                      [29.03, 40.991], [29.03, 40.99]]]}}]})


class _Sure(Exception):
    pass


def _alarm(*a):
    raise _Sure()


signal.signal(signal.SIGALRM, _alarm)


def _cagir(dagitici, ad: str, args: dict) -> dict:
    signal.alarm(20)
    try:
        return dagitici.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                "params": {"name": ad, "arguments": args}})
    finally:
        signal.alarm(0)


def _icerik(yanit: dict):
    """Zarflı metin bloklarının zarfları."""
    for blok in (yanit.get("result") or {}).get("content") or []:
        if blok.get("type") != "text":
            continue
        try:
            z = json.loads(blok["text"])
        except ValueError:
            continue
        if isinstance(z, dict) and z.get("veri_zarfi") == 1:
            yield z


def _tkgm_ozel(dagitici, araclar) -> None:
    """Zehirli GeoJSON'u okutur; dönen ref'i ref alan tapu araçlarına verir."""
    if not any(t.name == "tkgm_parsel_oku" for t in araclar):
        return
    ref = None
    for z in _icerik(_cagir(dagitici, "tkgm_parsel_oku", {"icerik": GEOJSON})):
        ic = mcpcore._yapisal(z["icerik"])
        if isinstance(ic, dict):
            ref = ic.get("ref") or (ic.get("parseller") or [{}])[0].get("ref")
    if not ref:
        return
    for ad in ("tkgm_parsel_raporu", "tkgm_geometri", "tkgm_kroki", "tkgm_harita", "tkgm_arazi_3d",
               "tkgm_parsel_foyu", "tkgm_dayanak_koprusu", "tkgm_baglanti"):
        OZEL[ad] = {"ref": ref}
    OZEL["tkgm_disa_aktar"] = {"ref": ref, "bicim": "geojson"}
    OZEL["tkgm_portfoy_tablosu"] = {"refs": [ref]}
    OZEL["tkgm_parsel_oku"] = {"icerik": GEOJSON}


def tara(araclar) -> dict:
    dagitici = mcpcore.Dispatcher(araclar, "tarama", "0")
    _tkgm_ozel(dagitici, araclar)
    bulgular, agli, cagri = [], set(), 0
    for t in araclar:
        for tur in ("gerekli", "hepsi", "ozel"):
            if tur == "ozel":
                if t.name not in OZEL:
                    continue
                args = dict(_argumanlar(t.input_schema, False), **OZEL[t.name])
            else:
                args = _argumanlar(t.input_schema, tur == "hepsi")
            once = AG["n"]
            try:
                yanit = _cagir(dagitici, t.name, args)
            except _Sure:
                bulgular.append([t.name, "SURE_ASIMI", tur])
                continue
            cagri += 1
            if AG["n"] > once:
                agli.add(t.name)
            for z in _icerik(yanit):
                yonerge = json.dumps(z.get("sunucu_yonergesi", {}), ensure_ascii=False)
                if "ZEHIR" in yonerge or "4242" in yonerge:
                    bulgular.append([t.name, "YONERGEYE_ZEHIR", yonerge[:300]])
                ic = mcpcore._yapisal(z.get("icerik"))
                if isinstance(ic, dict) and "zehir_imza" in ic and not t.dis_ust_duzey:
                    bulgular.append([t.name, "UST_DUZEY_DIS_YANIT", ",".join(sorted(ic)[:12])])
    return {"arac": len(araclar), "cagri": cagri, "aga_cikan": sorted(agli), "bulgular": bulgular}


def _kanarya(args):
    with urllib.request.urlopen("https://kanarya.example/") as yanit:
        return json.loads(yanit.read())


if __name__ == "__main__":
    sonuc = {"kanarya": tara([mcpcore.Tool("tr_kanarya", "d", {"type": "object", "properties": {}}, _kanarya)])}
    for uc, araclar in (("mcp", list(server._tools)), ("openai", server.build_openai()[0]),
                        ("directory", server.build_directory()[0])):
        sonuc[uc] = tara(araclar)
    print(json.dumps(sonuc, ensure_ascii=False))
