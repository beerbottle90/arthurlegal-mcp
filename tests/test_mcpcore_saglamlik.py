"""Bozuk girdi oturumu düşürmez: derin iç içe JSON, istek nesnesi olmayan değer, nesne olmayan arguments,
eşlenmemiş vekil karakter ve çok uzun hata metni. Bulgular ağsız şema fuzzing'inden (araç argümanlarına sınır
girdileri); her test o bulgunun en küçük biçimidir.

Gerçek mcpcore taşımalarıyla koşar: stdio için run_stdio bellek içi akışlarla, http için yerel bir portta
tests/test_sinirlar.py gibi. Ayrıca kök mcpcore.py'nin gömülü kopyalarla aynı olduğunu denetler.

    python -m unittest tests.test_mcpcore_saglamlik
"""

from __future__ import annotations

import hashlib
import http.client
import io
import json
import os
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import mcpcore  # noqa: E402

DERIN = 100_000  # iç içe dizi düzeyi; yorumlayıcının özyineleme sınırının çok üstünde


def _derin_istek() -> str:
    argumanlar = '{"x": ' + "[" * DERIN + "]" * DERIN + "}"
    return ('{"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "yankı", "arguments": '
            + argumanlar + "}}")


def _yanki(args):
    metin = args.get("metin", "")
    if args.get("hata"):
        raise mcpcore.McpError("bulunamadı: %s" % metin)
    if args.get("cokme"):
        raise KeyError(metin)
    return {"metin": metin}


def _dagitici() -> mcpcore.Dispatcher:
    # metin geniş: hata metninin kırpılmasını sınamak için 1 MB girdi işleyiciye ulaşmalı (girdi sınırı ayrı testte).
    arac = mcpcore.Tool("yankı", "Girdiyi geri verir.",
                        {"type": "object", "properties": {"metin": {"type": "string", "maxLength": 2_000_000}}}, _yanki)
    return mcpcore.Dispatcher([arac], name="test", version="0")


def _cagri(i, args):
    return {"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": "yankı", "arguments": args}}


class StdioTesti(unittest.TestCase):
    def _kos(self, satirlar):
        girdi = io.StringIO("\n".join(satirlar) + "\n")
        cikti = io.StringIO()
        with mock.patch.object(sys, "stdin", girdi), mock.patch.object(sys, "stdout", cikti):
            mcpcore.run_stdio(_dagitici())
        return [json.loads(s) for s in cikti.getvalue().splitlines()]

    def test_bozuk_satirlar_oturumu_kapatmaz(self):
        yanitlar = self._kos([
            _derin_istek(),
            "5",
            "[1, 2]",
            json.dumps({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": [1]}),
            json.dumps({"jsonrpc": "2.0", "id": 9, "method": "ping"}),
        ])
        self.assertEqual(yanitlar[0]["error"]["code"], -32700)   # derin iç içe: ayrıştırma hatası
        self.assertEqual(yanitlar[1]["error"]["code"], -32600)   # istek nesnesi değil
        self.assertEqual(yanitlar[2]["error"]["code"], -32600)
        self.assertEqual(yanitlar[3]["error"]["code"], -32602)   # params nesne değil
        self.assertEqual(yanitlar[-1], {"jsonrpc": "2.0", "id": 9, "result": {}})   # oturum sürüyor

    def test_nesne_olmayan_arguments_gecersiz_parametre(self):
        yanitlar = self._kos([json.dumps(_cagri(i, a)) for i, a in enumerate((["a"], "a", 5, True), 1)])
        self.assertEqual([y["error"]["code"] for y in yanitlar], [-32602] * 4)

    def test_bos_arguments_eskisi_gibi_bos_nesne(self):
        yanitlar = self._kos([json.dumps(_cagri(1, None)), json.dumps(_cagri(2, []))])
        self.assertEqual([json.loads(y["result"]["content"][0]["text"]) for y in yanitlar], [{"metin": ""}] * 2)


class HttpTesti(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), mcpcore._make_handler(_dagitici()))
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def _post(self, govde: bytes):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("POST", "/mcp", body=govde, headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        veri = resp.read()
        conn.close()
        return resp.status, json.loads(veri or b"null")

    def test_derin_ic_ice_ayristirma_hatasi(self):
        durum, veri = self._post(_derin_istek().encode("utf-8"))
        self.assertEqual(durum, 400)
        self.assertEqual(veri["error"]["code"], -32700)

    def test_vekil_karakter_yankisi_yanit_dondurur(self):
        # "\\ud800" geçerli bir JSON kaçışı; araç onu hata metninde geri veriyor.
        govde = ('{"jsonrpc":"2.0","id":1,"method":"tools/call",'
                 '"params":{"name":"yankı","arguments":{"metin":"\\ud800","hata":true}}}').encode("utf-8")
        durum, veri = self._post(govde)
        self.assertEqual(durum, 200)
        self.assertTrue(veri["result"]["isError"])
        self.assertIn("bulunamadı: ?", veri["result"]["content"][0]["text"])

    def test_toplu_istekte_nesne_olmayan_oge(self):
        durum, veri = self._post(json.dumps([5, {"jsonrpc": "2.0", "id": 2, "method": "ping"}]).encode("utf-8"))
        self.assertEqual(durum, 200)
        self.assertEqual(veri[0]["error"]["code"], -32600)
        self.assertEqual(veri[1]["result"], {})


class HataMetniTesti(unittest.TestCase):
    def test_uzun_hata_metni_kirpilir(self):
        d = _dagitici()
        for args in ({"metin": "A" * 1_000_000, "hata": True}, {"metin": "A" * 1_000_000, "cokme": True}):
            metin = d.handle(_cagri(1, args))["result"]["content"][0]["text"]
            self.assertLess(len(metin), mcpcore._MAX_ERROR_CHARS + 100)
            self.assertIn("truncated, ", metin)

    def test_kisa_hata_metni_aynen(self):
        metin = _dagitici().handle(_cagri(1, {"metin": "x", "hata": True}))["result"]["content"][0]["text"]
        self.assertEqual(metin, "ERROR: bulunamadı: x")


class KopyaTesti(unittest.TestCase):
    def test_gomulu_kopyalar_kokle_ayni(self):
        def ozet(yol):
            with open(yol, "rb") as fh:
                return hashlib.sha256(fh.read()).hexdigest()

        kok = ozet(os.path.join(ROOT, "mcpcore.py"))
        farkli = []
        for ad in sorted(os.listdir(ROOT)):
            yol = os.path.join(ROOT, ad, "mcpcore.py")
            if os.path.isfile(yol) and ozet(yol) != kok:
                farkli.append(ad)
        self.assertEqual(farkli, [], "mcpcore.py kökle aynı olmayan kopyalar")


if __name__ == "__main__":
    unittest.main()
