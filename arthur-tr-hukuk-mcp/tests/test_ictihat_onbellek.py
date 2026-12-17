"""Learning cache of decisions read through Bedesten (T113, A188) -- offline.

Run: python -m unittest tests.test_ictihat_onbellek

What is pinned here: a decision read once is kept (text, citation, ids, vector); reading it again costs zero
Bedesten requests and zero document embedding tokens; the cache search mode of semantik_ara always says it covers
only decisions read before (TR, AZ, EN); up to three phrasings are searched one after another; the embedding
tokens of a call are counted. No network: Bedesten and the embeddings backend are fakes.
"""

from __future__ import annotations

import math
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import base64  # noqa: E402

import ictihat_onbellek  # noqa: E402
import retrieval  # noqa: E402
import server  # noqa: E402
from sources import bedesten_ictihat  # noqa: E402

METINLER = {
    "1": "İşçinin iş sözleşmesi geçerli neden gösterilmeden feshedilmiştir. İşe iade talebinin kabulü gerekir.",
    "2": "Kira tespit davasında hak ve nesafet indirimi uygulanır; emsal kira bedelleri dikkate alınır.",
    "3": "Tüketici hakem heyeti kararına itiraz süresi tebliğden itibaren on beş gündür.",
    "4": "Haciz ihbarnamesine itiraz edilmemesi halinde borç zimmette sayılır; takas mahsup talebi incelenir.",
    "5": "Velayetin değiştirilmesi için çocuğun üstün yararı esas alınır; sosyal inceleme raporu alınmalıdır.",
}


def _satir(did: str):
    return {"documentId": did, "itemType": {"name": "YARGITAYKARARI", "description": "Yargıtay Kararı"},
            "birimAdi": "9. Hukuk Dairesi", "esasNo": "2023/%s" % did, "kararNo": "2024/%s" % did,
            "kararTarihiStr": "12.03.2024"}



def setUpModule():  # noqa: N802: these tests watch every search reach Bedesten; the search cache has its own tests
    from sources import bedesten_ictihat as _bic
    _bic.ARAMA_ONBELLEGI.acik = False


def tearDownModule():  # noqa: N802
    from sources import bedesten_ictihat as _bic
    _bic.ARAMA_ONBELLEGI.acik = True

class SahteBedesten:
    """Counts requests by path. A search answers the ids listed for its phrase, ``getDocumentContent`` the text."""

    def __init__(self, sonuclar):
        self.sonuclar, self.aramalar, self.getirmeler = sonuclar, [], []

    def post_json(self, path, payload):
        if path.endswith("searchDocuments"):
            phrase = payload["data"]["phrase"]
            self.aramalar.append(phrase)
            ids = self.sonuclar.get(phrase, [])
            if not ids and phrase.startswith('"') and phrase.count('"') == 2:   # the ladder's first rung
                ids = self.sonuclar.get(phrase.strip('"'), [])
            return {"metadata": {"FMTY": "SUCCESS"},
                    "data": {"total": len(ids) * 10, "emsalKararList": [_satir(i) for i in ids]}}
        did = payload["data"]["documentId"]
        self.getirmeler.append(did)
        if did not in METINLER:
            return {"metadata": {"FMTY": "ERROR", "FMTE": "bulunamadı"}}
        html = "<html><body><p>%s</p></body></html>" % METINLER[did]
        return {"metadata": {"FMTY": "SUCCESS"},
                "data": {"content": base64.b64encode(html.encode("utf-8")).decode("ascii"), "mimeType": "text/html"}}

    def ifade_sirasi(self):
        """The phrasings in the order searched, each ladder collapsed to its plain form."""
        out = []
        for p in self.aramalar:
            duz = p.replace('"', "").replace("+", "") if p.count('"') != 2 or p.startswith('"') else p
            duz = p if p in self.sonuclar else duz
            if not out or out[-1] != duz:
                out.append(duz)
        return out

    @property
    def istek(self):
        return len(self.aramalar) + len(self.getirmeler)


def sahte_gom(texts, tur):
    """Deterministic bag of words vectors; tokens = words, as a provider's usage field would report."""
    vecs = []
    for t in texts:
        v = [0.0] * 64
        for kelime in retrieval._fold(str(t)).split():
            v[sum(map(ord, kelime)) % 64] += 1.0
        vecs.append(retrieval._normalise(v) if any(v) else [1.0] + [0.0] * 63)
    token = sum(len(str(t).split()) for t in texts)
    ictihat_onbellek._say(token, False)
    return vecs, token, False


class OnbellekTest(unittest.TestCase):
    def setUp(self):
        self.dizin = tempfile.mkdtemp(prefix="onbellek-")
        self.eski = os.environ.get("ICTIHAT_ONBELLEK_PATH")
        os.environ["ICTIHAT_ONBELLEK_PATH"] = os.path.join(self.dizin, "ictihat_onbellek.db")
        ictihat_onbellek._ACIK.clear()
        self.fake = SahteBedesten({"işe iade": ["1", "2", "3"], '"geçerli neden" fesih': ["1", "4"],
                                   "son çare": ["5", "3"]})
        self.yamalar = [mock.patch.object(bedesten_ictihat, "_http", self.fake),
                        mock.patch.object(ictihat_onbellek, "gom", sahte_gom),
                        mock.patch.object(retrieval, "embeddings_available", lambda: True),
                        mock.patch.object(retrieval, "embeddings_status", lambda refresh=True: {"semantic": "on"})]
        for y in self.yamalar:
            y.start()

    def tearDown(self):
        for y in self.yamalar:
            y.stop()
        for on in ictihat_onbellek._ACIK.values():
            on.db.close()
        ictihat_onbellek._ACIK.clear()
        if self.eski is None:
            os.environ.pop("ICTIHAT_ONBELLEK_PATH", None)
        else:
            os.environ["ICTIHAT_ONBELLEK_PATH"] = self.eski
        shutil.rmtree(self.dizin, ignore_errors=True)

    # -- ictihat_getir ------------------------------------------------------ #
    def test_getir_yazar_ve_ikinci_okuma_bedesten_istegi_harcamaz(self):
        ilk = server.t_ictihat_getir({"document_id": "1"})
        self.assertEqual(self.fake.getirmeler, ["1"])
        self.assertIn("geçerli neden", ilk["text"])
        self.assertNotIn("onbellek", ilk)
        on = ictihat_onbellek.ac()
        self.assertEqual(on.count(), 1)
        self.assertEqual(on.ozet()["vektorlu"], 1)                     # its vector is stored with it

        istek = self.fake.istek
        ikinci = server.t_ictihat_getir({"document_id": "1"})
        self.assertEqual(self.fake.istek, istek)                       # zero Bedesten requests
        self.assertTrue(ikinci["onbellek"])
        self.assertEqual(ikinci["text"], ilk["text"])
        self.assertEqual(ikinci["source_url"], "https://mevzuat.adalet.gov.tr/ictihat/1")

    def test_getir_sayfalari_onbellekten_bolunur(self):
        server.t_ictihat_getir({"document_id": "2"})
        s2 = server.t_ictihat_getir({"document_id": "2", "page": 2, "page_chars": 40})
        self.assertEqual(self.fake.getirmeler, ["2"])
        self.assertEqual(s2["page"], 2)
        self.assertGreater(s2["total_pages"], 2)
        self.assertEqual(s2["text"], METINLER["2"][40:80])

    def test_aramada_gorulen_kunye_kararla_saklanir(self):
        server.t_ictihat_ara({"query": "işe iade"})
        g = server.t_ictihat_getir({"document_id": "3"})
        self.assertEqual(g["citation"], "Yargıtay 9. Hukuk Dairesi, E. 2023/3, K. 2024/3, 12.03.2024")
        tekrar = server.t_ictihat_ara({"query": "işe iade"})
        isaret = {r["document_id"]: r.get("onbellekte") for r in tekrar["results"]}
        self.assertEqual(isaret, {"1": None, "2": None, "3": True})

    def test_kunyesiz_okunan_karar_kunyesini_sonra_alir(self):
        server.t_ictihat_getir({"document_id": "4"})
        self.assertEqual(ictihat_onbellek.ac().karar("4")["citation"], "")   # never inferred
        server.t_ictihat_ara({"query": '"geçerli neden" fesih'})
        self.assertIn("E. 2023/4", ictihat_onbellek.ac().karar("4")["citation"])
        out = server.t_semantik_ara({"query": "2023/4", "kaynak": "ictihat_onbellek", "mode": "lexical"})
        self.assertEqual([r["document_id"] for r in out["results"]], ["4"])   # the FTS row follows the new citation

    def test_hata_ve_metinsiz_karar_saklanmaz(self):
        out = server.t_ictihat_getir({"document_id": "999"})
        self.assertIn("error", out)
        self.assertIsNone(ictihat_onbellek.ac().karar("999"))
        on = ictihat_onbellek.ac()
        self.assertIsNone(on.kaydet("7", "(PDF metni çıkarılamadı: pypdf kurulu değil. pip install pypdf)"))
        self.assertIsNone(on.kaydet("8", "   "))

    # -- ictihat_semantik_ara ---------------------------------------------- #
    def test_ifadeler_sirayla_aranir_ve_tekrar_bedavadir(self):
        args = {"query": "iş sözleşmesi geçerli neden gösterilmeden feshedildi, işe iade talebi", "initial_keyword": "işe iade",
                "ifadeler": ['"geçerli neden" fesih', "son çare"], "max_docs": 10}
        ilk = server.t_ictihat_semantik(args)
        self.assertEqual(self.fake.aramalar, ['"işe iade"', '"geçerli neden" fesih', '"son çare"'])   # in order
        self.assertEqual(sorted(self.fake.getirmeler), ["1", "2", "3", "4", "5"])
        self.assertEqual((ilk["fetched"], ilk["onbellekten"], ilk["bedesten_istek"]), (5, 0, 8))
        self.assertEqual(ilk["retrieval"]["method"], "semantic")
        self.assertEqual(ilk["results"][0]["document_id"], "1")
        self.assertEqual(len(ilk["aramalar"]), 3)
        self.assertGreater(ilk["gomme"]["token"], 0)

        getirme = len(self.fake.getirmeler)
        ikinci = server.t_ictihat_semantik(args)
        self.assertEqual(len(self.fake.getirmeler), getirme)           # zero decision fetches
        self.assertEqual((ikinci["fetched"], ikinci["onbellekten"], ikinci["bedesten_istek"]), (0, 5, 3))
        self.assertEqual(ikinci["gomme"]["cagri"], 1)                  # only the question is embedded
        self.assertEqual([r["document_id"] for r in ikinci["results"]], [r["document_id"] for r in ilk["results"]])
        self.assertTrue(all(r["onbellekten"] for r in ikinci["results"]))

        istek = self.fake.istek
        server.t_ictihat_getir({"document_id": "5"})
        self.assertEqual(self.fake.istek, istek)

    def test_max_docs_onbellektekileri_sayar_ama_bedava_okur(self):
        server.t_ictihat_getir({"document_id": "1"})
        server.t_ictihat_getir({"document_id": "2"})
        out = server.t_ictihat_semantik({"query": "işe iade", "initial_keyword": "işe iade", "max_docs": 1})
        self.assertEqual((out["onbellekten"], out["fetched"]), (2, 0))
        self.assertEqual(self.fake.getirmeler, ["1", "2"])
        self.assertEqual(len(out["results"]), 2)
        out = server.t_ictihat_semantik({"query": "işe iade", "initial_keyword": "işe iade", "max_docs": 3})
        self.assertEqual((out["onbellekten"], out["fetched"]), (2, 1))
        self.assertEqual(self.fake.getirmeler, ["1", "2", "3"])

    def test_ayni_soru_ikinci_kez_karar_getirmez(self):
        args = {"query": "işe iade", "initial_keyword": "işe iade", "ifadeler": ["son çare"], "max_docs": 2}
        ilk = server.t_ictihat_semantik(args)
        self.assertEqual(ilk["fetched"], 2)
        getirme = list(self.fake.getirmeler)
        ikinci = server.t_ictihat_semantik(args)
        self.assertEqual(self.fake.getirmeler, getirme)
        self.assertEqual((ikinci["fetched"], ikinci["onbellekten"], ikinci["bedesten_istek"]), (0, 2, 2))

    def test_en_cok_uc_ifade(self):
        out = server.t_ictihat_semantik({"query": "soru", "ifadeler": ["işe iade", "a", "b", "c"], "max_docs": 1})
        self.assertEqual(self.fake.ifade_sirasi(), ["işe iade", "a", "b"])
        self.assertIn("c", out["ifade_notu"])

    def test_bedesten_hatasi_bos_sonuc_degildir(self):
        hata = mock.patch.object(bedesten_ictihat._http, "post_json",
                                 side_effect=bedesten_ictihat.HttpError(429, "x", b""))
        with hata:
            out = server.t_ictihat_semantik({"query": "soru", "initial_keyword": "işe iade"})
        self.assertIn("hız sınırı", out["error"])
        self.assertNotIn("results", out)

    # -- semantik_ara(kaynak="ictihat_onbellek") ---------------------------- #
    def test_onbellek_aramasi_her_zaman_kapsamini_soyler(self):
        bos = server.t_semantik_ara({"query": "işe iade", "kaynak": "ictihat_onbellek"})
        self.assertEqual(bos["total"], 0)
        self.assertNotIn("error", bos)
        self.assertIn("karar olmadığını göstermez", bos["sonuc_notu"])
        for out in (bos,):
            self.assertIn("yalnız daha önce okunmuş kararlar", out["kapsam_uyarisi"])
            self.assertIn("yalnız əvvəllər oxunmuş qərarlar", out["uyari_diller"]["az"])
            self.assertIn("only decisions read before", out["uyari_diller"]["en"])

        server.t_ictihat_semantik({"query": "işe iade", "initial_keyword": "işe iade",
                                   "ifadeler": ["son çare"], "max_docs": 10})
        istek = self.fake.istek
        out = server.t_semantik_ara({"query": "işçinin feshi geçerli nedene dayanmıyor, işe iade",
                                     "kaynak": "ictihat_onbellek"})
        self.assertEqual(self.fake.istek, istek)                       # the cache search reads no Bedesten
        self.assertEqual(out["results"][0]["document_id"], "1")
        self.assertIn("E. 2023/1", out["results"][0]["citation"])
        self.assertIn("yalnız daha önce okunmuş kararlar", out["kapsam_uyarisi"])
        self.assertEqual(out["kaynak"], "ictihat_onbellek")
        self.assertEqual(out["gomme"]["cagri"], 1)
        self.assertEqual(out["onbellek"]["kararlar"], 4)

    def test_onbellek_aramasi_tarih_suzgeci(self):
        server.t_ictihat_ara({"query": "işe iade"})
        server.t_ictihat_getir({"document_id": "1"})
        out = server.t_semantik_ara({"query": "işe iade", "kaynak": "ictihat_onbellek", "date_from": "2025-01-01"})
        self.assertEqual(out["results"], [])
        out = server.t_semantik_ara({"query": "işe iade", "kaynak": "ictihat_onbellek", "date_from": "2024-01-01"})
        self.assertEqual([r["document_id"] for r in out["results"]], ["1"])

    def test_token_toplami_durumda(self):
        server.t_ictihat_getir({"document_id": "1"})
        durum = server._onbellek_durumu()
        self.assertTrue(durum["acik"])
        self.assertEqual(durum["kararlar"], 1)
        self.assertEqual(durum["gomme_token_toplam"], len(METINLER["1"].split()))

    def test_kapaliyken_eski_yol(self):
        os.environ["ICTIHAT_ONBELLEK_PATH"] = "off"
        server.t_ictihat_getir({"document_id": "1"})
        server.t_ictihat_getir({"document_id": "1"})
        self.assertEqual(self.fake.getirmeler, ["1", "1"])
        self.assertFalse(server._onbellek_durumu()["acik"])
        out = server.t_semantik_ara({"query": "x", "kaynak": "ictihat_onbellek"})
        self.assertIn("kapalı", out["error"])
        self.assertIn("kapsam_uyarisi", out)


class GommeSayaciTest(unittest.TestCase):
    """gom() reads the provider's usage field; with none it estimates and says so."""

    def _cevap(self, govde):
        import io
        import json

        class Cevap(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        return Cevap(json.dumps(govde).encode("utf-8"))

    def test_usage_alani(self):
        govde = {"data": [{"embedding": [3.0, 4.0]}], "usage": {"total_tokens": 17}}
        with mock.patch.object(retrieval._OPENER, "open", return_value=self._cevap(govde)):
            ictihat_onbellek.sayac_sifirla()
            vecs, token, tahmini = ictihat_onbellek.gom(["işe iade"], "query")
        self.assertEqual((token, tahmini), (17, False))
        self.assertTrue(math.isclose(vecs[0][0], 0.6))
        self.assertEqual(ictihat_onbellek.sayac(), {"token": 17, "cagri": 1, "tahmini": False})

    def test_usage_yoksa_tahmin(self):
        govde = {"data": [{"embedding": [1.0, 0.0]}]}
        with mock.patch.object(retrieval._OPENER, "open", return_value=self._cevap(govde)):
            ictihat_onbellek.sayac_sifirla()
            _, token, tahmini = ictihat_onbellek.gom(["x" * 40], "document")
        self.assertTrue(tahmini)
        self.assertEqual(token, 11)

    def test_gunluk_tavan_dolunca_istek_gitmez(self):
        """EMBEDDINGS_DAILY_TOKENS covers this path too: its tokens count, and once spent nothing is sent."""
        govde = {"data": [{"embedding": [1.0, 0.0]}], "usage": {"total_tokens": 30}}
        retrieval._budget.update(day="", tokens=0)
        self.addCleanup(retrieval._budget.update, day="", tokens=0)
        with mock.patch.dict(os.environ, {"EMBEDDINGS_DAILY_TOKENS": "50"}), \
                mock.patch.object(retrieval._OPENER, "open", side_effect=lambda *a, **k: self._cevap(govde)) as ag:
            ictihat_onbellek.gom(["işe iade"], "query")
            ictihat_onbellek.gom(["kıdem tazminatı"], "query")     # 60 of 50: today is spent
            with self.assertRaises(retrieval.EmbeddingBudgetSpent):
                ictihat_onbellek.gom(["fazla mesai"], "query")
        self.assertEqual(ag.call_count, 2)
        self.assertEqual(retrieval._budget["tokens"], 60)

    def test_sorgu_maskeli_gider_belge_maskesiz(self):
        """Sorgu bu yoldan da kişisel tanımlayıcıları maskeli gider; karar metni (belge) olduğu gibi."""
        import json
        govde = {"data": [{"embedding": [1.0, 0.0]}], "usage": {"total_tokens": 5}}
        giden = []

        def ag(req, *a, **k):
            giden.append(json.loads(req.data.decode("utf-8"))["input"][0])
            return self._cevap(govde)
        with mock.patch.dict(os.environ), mock.patch.object(retrieval._OPENER, "open", side_effect=ag):
            os.environ.pop("EMBEDDINGS_DAILY_TOKENS", None)
            ictihat_onbellek.gom(["12345678950 kimlik nolu işçinin işe iade davası"], "query")
            ictihat_onbellek.gom(["Davacı 12345678950"], "document")
        self.assertEqual(giden, ["[MASKE] kimlik nolu işçinin işe iade davası", "Davacı 12345678950"])

    def test_yonlendirme_izlenmez_anahtar_tasinmaz(self):
        """A redirect from the embeddings address is not followed: the key goes to the first address only."""
        import http.server
        import threading
        import urllib.error
        gelen = []

        class Isleyici(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                gelen.append((self.path, self.headers.get("Authorization")))
                if self.path == "/ilk":
                    self.send_response(302)
                    self.send_header("Location", "http://127.0.0.1:%d/ikinci" % self.server.server_port)
                else:
                    self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()

            do_GET = do_POST

            def log_message(self, *a):
                pass

        sunucu = http.server.HTTPServer(("127.0.0.1", 0), Isleyici)
        threading.Thread(target=sunucu.serve_forever, daemon=True).start()
        adres = "http://127.0.0.1:%d/ilk" % sunucu.server_port
        try:
            with mock.patch.dict(os.environ, {"EMBEDDINGS_URL": adres, "EMBEDDINGS_API_KEY": "anahtar-abc"}):
                with self.assertRaises(urllib.error.HTTPError) as cm:
                    ictihat_onbellek.gom(["işe iade"], "query")
        finally:
            sunucu.shutdown()
            sunucu.server_close()
        self.assertEqual(cm.exception.code, 302)
        self.assertEqual(gelen, [("/ilk", "Bearer anahtar-abc")])


class AracMetniTest(unittest.TestCase):
    def test_arac_tanimlari(self):
        tools = {t.name: t for t in server.TOOLS}
        sem = tools["ictihat_semantik_ara"]
        self.assertIn("en çok 3", sem.description)
        self.assertEqual(sem.input_schema["properties"]["ifadeler"]["maxItems"], 3)
        self.assertEqual(sem.input_schema["required"], ["query"])
        self.assertIn("ictihat_onbellek", tools["semantik_ara"].input_schema["properties"]["kaynak"]["enum"])
        self.assertIn("yalnız daha önce okunmuş", tools["semantik_ara"].description)

    def test_birim_klasoru_yoksa_indeksin_yanina_duser(self):
        dizin = tempfile.mkdtemp(prefix="onbellek-yedek-")
        try:
            indeks = os.path.join(dizin, "data", "index.db")
            birim = os.path.join(dizin, "onbellek", "ictihat_onbellek.db")     # mount point missing
            with mock.patch.dict(os.environ, {"INDEX_PATH": indeks, "ICTIHAT_ONBELLEK_PATH": birim}):
                self.assertEqual(ictihat_onbellek.yol(), os.path.join(os.path.dirname(indeks), "ictihat_onbellek.db"))
                durum = ictihat_onbellek.konum()
                self.assertFalse(durum["birimde"])
                self.assertIn("kalıcı değil", durum["uyari"])
                on = ictihat_onbellek.ac()
                self.assertIsNotNone(on)
                self.assertFalse(os.path.exists(os.path.dirname(birim)))     # the mount point is never created
                on.db.close()
                ictihat_onbellek._ACIK.clear()
                os.makedirs(os.path.dirname(birim))                          # volume attached
                self.assertEqual(ictihat_onbellek.yol(), birim)
                self.assertEqual(ictihat_onbellek.konum(), {"acik": True, "birimde": True})
        finally:
            ictihat_onbellek._ACIK.clear()
            shutil.rmtree(dizin, ignore_errors=True)

    def test_fly_toml_birimi_ve_yolu_eslesir(self):
        kok = os.path.dirname(os.path.dirname(HERE))
        with open(os.path.join(kok, "fly.toml"), encoding="utf-8") as f:
            metin = f.read()
        self.assertIn('ICTIHAT_ONBELLEK_PATH = "/onbellek/ictihat_onbellek.db"', metin)
        self.assertIn('[[mounts]]\n  source = "ictihat_onbellek"\n  destination = "/onbellek"', metin)

    def test_varsayilan_yol_indeksin_yaninda(self):
        with mock.patch.dict(os.environ, {"INDEX_PATH": os.path.join("x", "data", "index.db")}):
            os.environ.pop("ICTIHAT_ONBELLEK_PATH", None)
            self.assertEqual(ictihat_onbellek.yol(),
                             os.path.join(os.path.abspath(os.path.join("x", "data")), "ictihat_onbellek.db"))


if __name__ == "__main__":
    unittest.main()
