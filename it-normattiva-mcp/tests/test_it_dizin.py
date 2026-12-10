"""T101: article index from Normattiva open data collections, live text with index fallback, refusal stop.

Offline. The AKN members below follow the two layouts of the 09.12.2026 "Codici" collection (articles in the body;
one annex doc per article, as the Codice civile); the four probe URN answers are live responses of 09.12.2026
(``tests/fixtures/urn_*.json``).
"""

from __future__ import annotations

import base64
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import it_sahte as s  # noqa: E402
import it_dizin  # noqa: E402
import it_koleksiyon as k  # noqa: E402
import normattiva as nm  # noqa: E402
import canli_kaynak as ck  # noqa: E402

SRV = s.sunucu()
SRV_MOD = SRV

AKN = '<?xml version="1.0" encoding="UTF-8"?><akomaNtoso xmlns="http://docs.oasis-open.org/legaldocml/ns/akn/3.0" ' \
      'xmlns:nrdfa="http://www.normattiva.it/rdfa/"><act name="monovigente"><meta><identification source="">' \
      '<FRBRWork><FRBRthis value="x"/><FRBRalias name="urn:nir" value="{urn}"/>' \
      '<preservation><nrdfa:eli><nrdfa:span content="{title} (042U0262)  " property="eli:title"/></nrdfa:eli>' \
      '</preservation></FRBRWork></identification></meta>{body}{att}</act></akomaNtoso>'
DOC = '<attachment><doc name="{name}"><meta><identification source=""/></meta><mainBody><paragraph><content>' \
      '<p>{text}</p></content></paragraph></mainBody></doc></attachment>'
CC = AKN.format(
    urn="urn:nir:stato:regio.decreto:1942-03-16;262", title="Approvazione del testo del Codice civile.",
    body='<body><article eId="art_1"><num>Art. 1.</num><content><p>E\' approvato il codice civile.</p></content>'
         '</article></body>',
    att="<attachments>" + "".join(DOC.format(name=n, text=t) for n, t in (
        ("Disposizioni sulla legge in generale-art. 12", " Art. 12. \n \n (Interpretazione della legge). \n \n "
                                                         "Nell'applicare la legge non si puo' ad essa attribuire altro senso."),
        ("CODICE CIVILE-art. 12", " Art. 12. \n \n (Persone giuridiche private). \n \n ((ARTICOLO ABROGATO DAL D.P.R.))"),
        ("CODICE CIVILE-art. 1453", " Art. 1453. \n \n (Risolubilita' del contratto per inadempimento). \n \n Nei "
                                    "contratti con prestazioni corrispettive, quando uno dei contraenti non adempie le "
                                    "sue obbligazioni, l'altro puo' a sua scelta chiedere l'adempimento o la risoluzione."),
        ("CODICE CIVILE-art. 2043", " Art. 2043. \n \n (Risarcimento per fatto illecito). \n \n Qualunque fatto doloso o "
                                    "colposo, che cagiona ad altri un danno ingiusto, obbliga colui che ha commesso il "
                                    "fatto a risarcire il danno."),
        ("CODICE CIVILE-art. 2044", " Art. 2044. \n \n (Legittima difesa). \n \n Non e' responsabile chi cagiona il "
                                    "danno per legittima difesa di se' o di altri."),
        ("CODICE CIVILE-art. 360-bis", " Art. 360-bis. \n \n (( (Prova). )) ((Testo dell'articolo.))"),
        ("Allegato I.1-art. 1", "Art. 1 Definizioni"),
    )) + "</attachments>")
CONSUMO = AKN.format(
    urn="urn:nir:stato:decreto.legislativo:2005-09-06;206", title="Codice del consumo, a norma dell'articolo 7",
    body='<body><chapter><article eId="art_52"><num>Art. 52.</num><heading> Diritto di recesso</heading>'
         '<paragraph eId="art_52__para_1"><num>1.</num>\n      <content><p>Il consumatore dispone di un periodo di '
         'quattordici giorni per recedere da un contratto a distanza.</p></content></paragraph></article>'
         '<article eId="art_54-bis"><num>Art. 54-bis</num><heading>Esercizio del diritto di recesso dai contratti a '
         'distanza conclusi mediante strumenti elettronici</heading><paragraph><content><p>Il consumatore esercita '
         'il diritto di recesso dal contratto a distanza.</p></content></paragraph></article></chapter></body>', att="")


def _zip(uyeler, yol):
    with zipfile.ZipFile(yol, "w", zipfile.ZIP_DEFLATED) as z:
        for ad, veri in uyeler:
            z.writestr(ad, veri)
    return yol


class Ortam(unittest.TestCase):
    """A temporary folder with a collection archive, its update files and a built index."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.mkdtemp()
        cls.zip = _zip([("REGIO DECRETO_19420316_262/1942-04-04_042U0262_VIGENZA_2026-11-20_V0.xml",
                         base64.b64encode(CC.encode("utf-8"))),        # some members arrive base64 encoded
                        ("DECRETO LEGISLATIVO_20050906_206/2005-10-08_005G0232_VIGENZA_2026-12-06_V0.xml",
                         CONSUMO.encode("utf-8")),
                        ("leggimi.txt", b"not xml")], os.path.join(cls.tmp, "codici.zip"))
        cls.ek = os.path.join(cls.tmp, "ek")
        cls.ozet = k.isle([cls.zip], cls.ek, "2026-12-09")
        cls.db = os.path.join(cls.tmp, "index.db")
        cls.build = it_dizin.build(cls.ek, cls.db, log=lambda m: None)
        cls.ix = it_dizin.Index(cls.db)

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, ignore_errors=True)


class AyristirmaTest(Ortam):
    def test_iki_duzen_ve_ek_numarasi(self) -> None:
        refs = {r["ref"] for r in self._rows()}
        self.assertIn("urn:nir:stato:regio.decreto:1942-03-16;262:2~art2043", refs)
        self.assertIn("urn:nir:stato:regio.decreto:1942-03-16;262:1~art12", refs)     # preleggi: annex 1
        self.assertIn("urn:nir:stato:regio.decreto:1942-03-16;262:2~art12", refs)
        self.assertIn("urn:nir:stato:regio.decreto:1942-03-16;262:2~art360bis", refs)
        self.assertIn("urn:nir:stato:decreto.legislativo:2005-09-06;206~art52", refs)
        self.assertIn("urn:nir:stato:decreto.legislativo:2005-09-06;206~art54bis", refs)
        self.assertIn("urn:nir:stato:regio.decreto:1942-03-16;262~art1", refs)        # the approving decree
        self.assertFalse(any("Allegato" in r for r in refs))                          # unverifiable annex URN

    def _rows(self):
        return k.arsiv_satirlari(self.zip, "codici", lambda m: None)[0]

    def test_rubrica_ve_metin(self) -> None:
        r = {x["ref"]: x for x in self._rows()}
        cc = r["urn:nir:stato:regio.decreto:1942-03-16;262:2~art2043"]
        self.assertEqual(cc["title"], "Codice civile, art. 2043 · Risarcimento per fatto illecito")
        self.assertEqual(cc["citation"], "Codice civile, art. 2043")
        self.assertTrue(cc["body"].startswith("Qualunque fatto doloso o colposo"))
        self.assertEqual(cc["date"], "2026-11-20")
        self.assertEqual(cc["url"], "https://www.normattiva.it/uri-res/N2Ls?" + cc["ref"])
        self.assertEqual(r["urn:nir:stato:regio.decreto:1942-03-16;262:2~art360bis"]["meta"]["rubrica"], "Prova")
        self.assertEqual(r["urn:nir:stato:regio.decreto:1942-03-16;262:2~art12"]["status"], "abrogato")
        c52 = r["urn:nir:stato:decreto.legislativo:2005-09-06;206~art52"]
        self.assertEqual(c52["meta"]["rubrica"], "Diritto di recesso")
        self.assertTrue(c52["body"].startswith("1. Il consumatore dispone"))     # number and text on one line
        self.assertEqual(c52["citation"], "Codice del consumo, art. 52")

    def test_doctype_reddedilir(self) -> None:
        for kotu in (b'<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x SYSTEM "file:///etc/passwd">]><a>&x;</a>',
                     b'<?xml version="1.0"?><!ENTITY x "y"><a/>'):
            with self.assertRaises(k.KoleksiyonHatasi):
                k.atto_coz(kotu)

    def test_arsiv_sinirlari(self) -> None:
        bomba = _zip([("a.xml", b"<a>" + b" " * (5 * 1024 * 1024) + b"</a>")], os.path.join(self.tmp, "oran.zip"))
        with self.assertRaises(k.KoleksiyonHatasi):
            list(k.uyeler(bomba))
        cok = _zip([("%d.xml" % i, b"<a/>") for i in range(k.UYE_SAYISI + 1)], os.path.join(self.tmp, "cok.zip"))
        with self.assertRaises(k.KoleksiyonHatasi):
            list(k.uyeler(cok))
        with open(os.path.join(self.tmp, "bozuk.zip"), "wb") as fh:
            fh.write(b"PK\x03\x04bozuk")
        with self.assertRaises(k.KoleksiyonHatasi):
            list(k.uyeler(os.path.join(self.tmp, "bozuk.zip")))

    def test_yol_adi_cikarilmaz(self) -> None:
        z = _zip([("../../kacis.xml", CONSUMO.encode("utf-8"))], os.path.join(self.tmp, "kacis.zip"))
        rows, say = k.arsiv_satirlari(z, "codici", lambda m: None)
        self.assertEqual(say["atto"], 1)                      # read in memory; nothing written next to the archive
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(self.tmp), "kacis.xml")))


class DizinTest(Ortam):
    def test_kurulum(self) -> None:
        self.assertTrue(self.build["ok"], self.build)
        self.assertTrue(self.ix.ready())
        self.assertEqual(self.ix.corpus()["codici"], "2026-12-09")

    def test_soru_ile_madde(self) -> None:
        for sorgu, beklenen in (("risarcimento danno ingiusto fatto illecito", "262:2~art2043"),
                                ("diritto di recesso consumatore contratto a distanza", "206~art52"),
                                ("risoluzione del contratto per inadempimento", "262:2~art1453"),
                                ("responsabilità per legittima difesa", "262:2~art2044")):
            _, _, rows = self.ix.search(sorgu, limit=3)
            self.assertTrue(rows and rows[0]["ref"].endswith(beklenen), (sorgu, [r["ref"] for r in rows]))

    def test_eslesme_gucu(self) -> None:
        """T101 QA F2: words scattered in an unrelated article make a weak hit; the heading or the words standing
        together make a strong one."""
        g = it_dizin.eslesme_gucu
        k = it_dizin._kelimeler
        cds = {"title": "Codice della strada, art. 201 · Notificazione delle violazioni",
               "body": "Qualora la violazione non possa essere immediatamente contestata, il verbale deve essere "
                       "notificato ... nel rispetto delle norme sulla protezione dei dati ... trattamento "
                       "dei dati personali secondo le disposizioni ... il Garante"}
        self.assertEqual(g(k("violazione dei dati personali notifica al Garante"), cds), "weak")
        cc = {"title": "Codice civile, art. 2043 · Risarcimento per fatto illecito",
              "body": "Qualunque fatto doloso o colposo, che cagiona ad altri un danno ingiusto, obbliga colui che "
                      "ha commesso il fatto a risarcire il danno."}
        self.assertEqual(g(k("risarcimento danno ingiusto fatto illecito"), cc), "strong")
        # T101 QA F5: Quality's S1 wording; the heading names three of its seven stems.
        self.assertEqual(g(k("responsabilità extracontrattuale risarcimento del danno causato da fatto illecito"), cc),
                         "strong")
        # Heading names under half of the words, but they stand together in the text.
        loc = {"title": "Locazioni di immobili urbani (L. 392/1978), art. 28 · Rinnovazione del contratto",
               "body": "Per le locazioni di immobili ... il contratto si rinnova tacitamente ... salvo disdetta "
                       "del contratto da comunicarsi da parte del locatore"}
        self.assertEqual(g(k("disdetta del contratto di locazione da parte del locatore"), loc), "strong")
        # One heading word of two is not enough ('data' is Italian for date).
        ass = {"title": "Codice delle assicurazioni private, art. 99 · Data di efficacia", "body": "La data ..."}
        self.assertEqual(g(k("data breach"), ass), "weak")
        self.assertEqual(g(k("furto"), {"title": "Codice penale, art. 624 · Furto", "body": "Chiunque..."}),
                         "strong")
        self.assertEqual(g(k("furto"), None), "weak")

    def test_mulga_aramada_yok(self) -> None:
        _, _, rows = self.ix.search("persone giuridiche private", limit=5)
        self.assertNotIn("urn:nir:stato:regio.decreto:1942-03-16;262:2~art12", [r["ref"] for r in rows])

    def test_kod_adi_ve_kisaltma(self) -> None:
        self.assertEqual(self.ix.resolve_code("c.c."), ["urn:nir:stato:regio.decreto:1942-03-16;262:2"])
        self.assertEqual(self.ix.resolve_code("codice del consumo"),
                         ["urn:nir:stato:decreto.legislativo:2005-09-06;206"])
        self.assertEqual(sorted(self.ix.annexes_of("urn:nir:stato:regio.decreto:1942-03-16;262")),
                         ["urn:nir:stato:regio.decreto:1942-03-16;262:1", "urn:nir:stato:regio.decreto:1942-03-16;262:2"])

    def test_bayatlik_uyarisi(self) -> None:
        import datetime
        src = self.ix.source("codici", today=datetime.date.today() + datetime.timedelta(days=30))
        self.assertIn("warning_stale", src)
        self.assertEqual(set(src["warning_stale"]), {"tr", "az", "en"})
        self.assertNotIn("warning_stale", self.ix.source("codici"))
        self.assertEqual(set(src["source_line"]), {"tr", "az", "en"})


class FarkTest(Ortam):
    def test_yeni_degisen_kaldirilan(self) -> None:
        onceki, corpus = k.yayimlanan(self.ek)
        self.assertEqual(corpus["codici"], "2026-12-09")
        rows = k.arsiv_satirlari(self.zip, "codici", lambda m: None)[0]
        ayni, say = k.fark(onceki, rows)
        self.assertEqual((ayni, say), ([], {"yeni": 0, "degisen": 0, "rimosso": 0}))
        degisti = [dict(r, body=r["body"] + " ((modificato))") if r["ref"].endswith("~art2043") else r
                   for r in rows if not r["ref"].endswith("~art2044")]
        out, say = k.fark(onceki, degisti)
        self.assertEqual(say, {"yeni": 0, "degisen": 1, "rimosso": 1})
        self.assertEqual({r["ref"].rsplit("~", 1)[1]: r["status"] for r in out}, {"art2043": "vigente",
                                                                                  "art2044": "rimosso"})


class SahteIstemci:
    """Answers the refresh run's requests from a table; counts them."""

    def __init__(self, tablo):
        self.tablo = tablo
        self.istekler = []

    def __call__(self, method, url, govde, hedef=None):
        self.istekler.append((method, url))
        for igne, cevap in self.tablo:
            if igne in url:
                if isinstance(cevap, Exception):
                    raise cevap
                durum, bas, veri = cevap
                if hedef and isinstance(veri, str) and os.path.isfile(veri):
                    shutil.copy(veri, hedef)
                    return durum, bas, b""
                return durum, bas, veri
        raise AssertionError("unexpected request " + url)


class YenileTest(Ortam):
    def test_reddedilince_durur_ve_yinelemez(self) -> None:
        for durum in (403, 409, 429):
            sahte = SahteIstemci([("collection-predefinite", k.Reddedildi("HTTP %d" % durum))])
            with self.assertRaises(k.Reddedildi):
                k.yenile(self.ek, os.path.join(self.tmp, "indir"), os.path.join(self.tmp, "out"),
                         ist=k.Istemci(sahte), bekle=lambda s_: None)
            self.assertEqual(len(sahte.istekler), 1)

    def _anayasa(self, bozuk):
        """A fake API for the Costituzione: the article numbers in ``bozuk`` answer HTTP 500."""
        cagri = []

        def gonder(method, url, govde, hedef=None):
            n = int(json.loads(govde)["urn"].rsplit("~art", 1)[1])
            cagri.append(n)
            if n in bozuk:
                raise k.KoleksiyonHatasi("HTTP 500 from dettaglio-atto-urn: riprovare più tardi")
            html = "<div><h2>Art. %d</h2><p>Testo dell'articolo %d.</p></div>" % (n, n)
            return 200, {}, json.dumps({"data": {"atto": {"articoloHtml": html}}}).encode("utf-8")
        return gonder, cagri

    def test_anayasada_tek_hata_atlanir_ve_korunur(self) -> None:
        gonder, cagri = self._anayasa({2})
        rows, eksik = k.costituzione_satirlari(k.Istemci(gonder), "2026-12-09", lambda m: None, madde_sayisi=4)
        self.assertEqual(eksik, [2])
        self.assertEqual(cagri, [1, 2, 3, 4])                     # the failed article is not asked again
        self.assertEqual([r["meta"]["num"] for r in rows], ["1", "3", "4"])
        onceki = {r["ref"]: {"hash": k.parmak(r), "court": r["court"], "row": r} for r in rows}
        ikinci = dict(rows[0], ref="%s~art2" % k.COSTITUZIONE)
        onceki[ikinci["ref"]] = {"hash": k.parmak(ikinci), "court": ikinci["court"], "row": ikinci}
        _, say = k.fark(onceki, rows, korunan=[ikinci["ref"]])
        self.assertEqual(say["rimosso"], 0)                       # unread is not removed
        _, say = k.fark(onceki, rows)
        self.assertEqual(say["rimosso"], 1)

    def test_anayasada_art_arda_iki_hata_durdurur(self) -> None:
        gonder, cagri = self._anayasa({2, 3})
        with self.assertRaises(k.KoleksiyonHatasi):
            k.costituzione_satirlari(k.Istemci(gonder), "2026-12-09", lambda m: None, madde_sayisi=6)
        self.assertEqual(cagri, [1, 2, 3])

    def test_hazir_durumu_303_govdesinden_okunur(self) -> None:
        """check-status answers 303 with {"stato": 3} in its body when the collection is ready; the real sender
        (no redirect followed) must keep that body, or the poll never ends."""
        import urllib.error
        import urllib.request
        govde = json.dumps({"stato": 3}).encode("utf-8")

        class Acici:
            def open(self, req, timeout=None):
                raise urllib.error.HTTPError(req.full_url, 303, "See Other", {"Location": "/x"}, io.BytesIO(govde))

        eski = urllib.request.build_opener
        urllib.request.build_opener = lambda *a: Acici()
        try:
            durum, bas, veri = k._gonder("GET", k.API + "ricerca-asincrona/check-status/abc")
        finally:
            urllib.request.build_opener = eski
        self.assertEqual(durum, 303)
        self.assertEqual(json.loads(veri)["stato"], 3)

    def test_baska_hosta_gitmez(self) -> None:
        with self.assertRaises(k.KoleksiyonHatasi):
            k._gonder("GET", "https://example.org/x")

    def test_yonlendirme_yalniz_ayni_hostun_indirme_yoluna(self) -> None:
        sahte = SahteIstemci([("preconfezionata", (302, {"location": "https://evil.example/file"}, b""))])
        with self.assertRaises(k.KoleksiyonHatasi):
            k.koleksiyon_indir(k.Istemci(sahte), os.path.join(self.tmp, "x.zip"))


class AracTest(Ortam):
    def setUp(self) -> None:
        self._eski = SRV_MOD.INDEX
        SRV_MOD.INDEX = self.ix
        nm.durmayi_kaldir()

    def tearDown(self) -> None:
        SRV_MOD.INDEX = self._eski
        nm.durmayi_kaldir()
        s.birak()

    def test_madde_arama(self) -> None:
        sahte = s.kur([])
        out = s.arac(SRV, "search_articles", query="risarcimento danno ingiusto fatto illecito")
        self.assertEqual(sahte.istekler, [])                      # the index answers; no request to the source
        self.assertEqual(out["results"][0]["urn"], "urn:nir:stato:regio.decreto:1942-03-16;262:2~art2043")
        self.assertEqual(out["results"][0]["heading"], "Risarcimento per fatto illecito")
        self.assertEqual(out["collection_date"], "2026-12-09")
        self.assertIn("CC BY 4.0", out["licence"])

    def test_dizin_hazir_degil(self) -> None:
        SRV_MOD.INDEX = it_dizin.Index(os.path.join(self.tmp, "yok.db"))
        out = s.arac(SRV, "search_articles", query="risarcimento")
        self.assertEqual(out["error_code"], "INDEX_NOT_READY")
        self.assertEqual(set(out["uyari_diller"]), {"tr", "az", "en"})
        self.assertTrue(out["uyari"].startswith("UYARI: veri çekilemedi"))

    def test_dort_urn_tam_metin(self) -> None:
        for urn, fikstur, parca in (
                ("urn:nir:stato:regio.decreto:1942-03-16;262:2~art2043", "urn_cc_2043.json", "danno ingiusto"),
                ("urn:nir:stato:regio.decreto:1930-10-19;1398:1~art575", "urn_cp_575.json", "morte di un uomo"),
                ("urn:nir:stato:regio.decreto:1940-10-28;1443:1~art163", "urn_cpc_163.json", "citazione"),
                ("urn:nir:stato:costituzione:1947-12-27~art3", "urn_cost_3.json", "pari dignità sociale")):
            self.assertTrue(nm.urn_dogru(urn), urn)
            sahte = s.kur([(("dettaglio-atto-urn", urn + '"'), fikstur)])
            out = s.arac(SRV, "get_article", urn=urn)
            self.assertEqual(json.loads(sahte.istekler[0]["body"]), {"urn": urn})
            self.assertTrue(out["found"], urn)
            self.assertEqual(out["mode"], "live")
            self.assertIn(parca, out["text"])
            self.assertIsNone(out["next_offset"])                   # the whole article
            s.birak()

    def test_kod_ve_madde(self) -> None:
        sahte = s.kur([(("dettaglio-atto-urn", ";262:2~art2043"), "urn_cc_2043.json")])
        out = s.arac(SRV, "get_article", code="codice civile", article="2043")
        self.assertEqual(json.loads(sahte.istekler[0]["body"])["urn"],
                         "urn:nir:stato:regio.decreto:1942-03-16;262:2~art2043")
        self.assertEqual(out["citation"], "Codice civile, art. 2043")

    def test_eksiz_urn_tamamlanir_ya_da_aday_doner(self) -> None:
        sahte = s.kur([(("dettaglio-atto-urn", ";262:2~art2043"), "urn_cc_2043.json")])
        out = s.arac(SRV, "get_article", urn="urn:nir:stato:regio.decreto:1942-03-16;262~art2043")
        self.assertEqual(json.loads(sahte.istekler[0]["body"])["urn"],
                         "urn:nir:stato:regio.decreto:1942-03-16;262:2~art2043")
        self.assertIn("annex", out["annex_note"])
        s.birak()
        sahte = s.kur([])
        out = s.arac(SRV, "get_article", urn="urn:nir:stato:regio.decreto:1942-03-16;262~art12")   # preleggi and c.c.
        self.assertEqual(out["error_code"], "ANNEX_REQUIRED")
        self.assertEqual(len(out["candidates"]), 2)
        self.assertEqual(sahte.istekler, [])                       # a clear hint, not a bare 404

    def test_eksiz_urn_dizin_yokken_sabit_tablo(self) -> None:
        SRV_MOD.INDEX = it_dizin.Index(os.path.join(self.tmp, "yok.db"))
        sahte = s.kur([(("dettaglio-atto-urn", ";1398:1~art575"), "urn_cp_575.json")])
        out = s.arac(SRV, "get_article", urn="urn:nir:stato:regio.decreto:1930-10-19;1398~art575")
        self.assertEqual(json.loads(sahte.istekler[0]["body"])["urn"],
                         "urn:nir:stato:regio.decreto:1930-10-19;1398:1~art575")
        self.assertTrue(out["found"])

    def test_canli_alinamazsa_dizin_metni_ve_uyari(self) -> None:
        sahte = s.kur([(("dettaglio-atto-urn",), 500)])
        out = s.arac(SRV, "get_article", urn="urn:nir:stato:regio.decreto:1942-03-16;262:2~art2043")
        self.assertEqual(len(sahte.istekler), 1)
        self.assertEqual(out["mode"], "index")
        self.assertTrue(out["text"].startswith("Qualunque fatto doloso"))
        self.assertEqual(out["collection_date"], "2026-12-09")
        self.assertEqual(set(out["uyari_diller"]), {"tr", "az", "en"})
        self.assertIn("09.12.2026", out["uyari"])
        self.assertTrue(out["uyari"].startswith("UYARI: veri çekilemedi, teyidiniz gerekli: https://www.normattiva.it/"))
        self.assertEqual(out["live_error"]["error_code"], "UPSTREAM_ERROR")

    def test_koruma_403_409_429_durdurur_yinelemez(self) -> None:
        for durum, kod in ((409, "UPSTREAM_REFUSED"), (403, "UPSTREAM_REFUSED"), (429, "UPSTREAM_RATE_LIMIT")):
            nm.durmayi_kaldir()
            sahte = s.kur([(("dettaglio-atto-urn",), durum)])
            out = s.arac(SRV, "get_article", urn="urn:nir:stato:legge:1990-08-07;241~art2")
            self.assertEqual(out["error_code"], kod)
            self.assertTrue(out["uyari"].startswith("UYARI: veri çekilemedi"))
            self.assertEqual(len(sahte.istekler), 1)              # no retry
            out = s.arac(SRV, "search_acts", query="ambiente")
            self.assertEqual(len(sahte.istekler), 1)              # the hook stays stopped: nothing sent
            self.assertEqual(out["error_code"], "UPSTREAM_REFUSED")
            self.assertTrue(nm.durma_durumu()["durdu"])
            s.birak()

    def test_koruma_sayfasi_200(self) -> None:
        sahte = s.kur([(("ricerca",), b"<html><body>Richiesta bloccata dai sistemi di protezione del Poligrafico"
                                      b"</body></html>")])
        out = s.arac(SRV, "search_acts", query="ambiente")
        self.assertEqual(out["error_code"], "UPSTREAM_REFUSED")
        self.assertEqual(len(sahte.istekler), 1)
        self.assertTrue(nm.durma_durumu()["durdu"])

    def test_soruya_ozgu_notlar(self) -> None:
        """T101 QA F2: the EU regulation note names the question and the rule; a weak first result is flagged."""
        ilk = {"citation": "Codice della strada, art. 201", "ref": "x"}
        notlar = SRV.soru_notlari("violazione dei dati personali notifica al Garante", ilk, "weak")
        self.assertEqual([n["kod"] for n in notlar], ["AB_TUZUGU", "ZAYIF_ESLESME"])
        for n in notlar:
            self.assertEqual(set(n) - {"kod"}, {"tr", "az", "en"})
            for d in ("tr", "az", "en"):
                self.assertIn("violazione dei dati personali notifica al Garante", n[d])
                self.assertNotRegex(n[d], "[–—]| - ")
        ab = notlar[0]
        self.assertIn("32016R0679", ab["en"])
        self.assertIn("art. 33", ab["en"])
        self.assertIn("art. 34", ab["en"])
        self.assertIn("Codice della strada, art. 201", notlar[1]["tr"])
        # T101 QA F5: a caution to compare before citing, not a prohibition.
        self.assertIn("compare the article's heading and text with the question", notlar[1]["en"])
        self.assertNotIn("Do not present", notlar[1]["en"])
        self.assertNotIn("sunmayın", notlar[1]["tr"])
        self.assertNotIn("təqdim etməyin", notlar[1]["az"])
        # Not a breach question: the regulation, without the breach articles. Strong first result: no flag.
        genel = SRV.soru_notlari("trattamento dei dati personali consenso", ilk, "strong")
        self.assertEqual([n["kod"] for n in genel], ["AB_TUZUGU"])
        self.assertNotIn("art. 33", genel[0]["en"])
        self.assertIn("32024R1689", SRV.soru_notlari("intelligenza artificiale alto rischio", ilk, "strong")[0]["en"])
        self.assertEqual(SRV.soru_notlari("risarcimento danno ingiusto fatto illecito", ilk, "strong"), [])

    def test_arama_yaniti_eslesme_gucunu_tasir(self) -> None:
        out = s.arac(SRV, "search_articles", query="risarcimento danno ingiusto fatto illecito")
        self.assertEqual(out["match_quality"], "strong")
        self.assertTrue(all(r["match_quality"] in ("strong", "weak") for r in out["results"]))
        self.assertEqual([n["kod"] for n in out["notes"]], ["ATIF", "KAPSAM"])

    def test_koruma_ifadesi_gecen_madde_metni_koruma_sayilmaz(self) -> None:
        """T101 QA F1: Codice della protezione civile art. 11 says "sistemi di protezione civile" in byte 1974 of an
        ordinary HTTP 200 JSON answer (recorded live 09.12.2026). It is the article, not a block page."""
        nm.durmayi_kaldir()
        urn = "urn:nir:stato:decreto.legislativo:2018-01-02;1~art11"
        sahte = s.kur([(("dettaglio-atto-urn", ";1~art11\""), "urn_pc_11.json"),
                       (("dettaglio-atto-urn", ";262:2~art2043\""), "urn_cc_2043.json")])
        out = s.arac(SRV, "get_article", urn=urn)
        self.assertEqual(out.get("mode"), "live", out)
        self.assertIn("sistemi di protezione civile", out["text"])
        self.assertFalse(nm.durma_durumu()["durdu"])
        out = s.arac(SRV, "get_article", urn="urn:nir:stato:regio.decreto:1942-03-16;262:2~art2043")
        self.assertEqual(out.get("mode"), "live")                 # the next call still goes out
        self.assertEqual(len(sahte.istekler), 2)

    def test_yerel_sinir_ret_sayilmaz(self) -> None:
        """T101 QA G1: the limiter's own hold after three 5xx comes as HTTP 429 with its message; the source refused
        nothing. It reads as an outage and does not pause the hook; a real 429 from the source still does."""
        sinir = ck.sinir_modulu()
        url = nm.API + "atto/dettaglio-atto-urn"
        eski = ck.istek
        try:
            for neden, kod, parca in (("art arda 3 hata, durma", "UPSTREAM_ERROR", "outage of the source"),
                                      ("günlük üst sınır 1000 istek doldu", "UPSTREAM_RATE_LIMIT", "daily request cap"),
                                      ("sunucunun Retry-After bekleme süresi", "UPSTREAM_RATE_LIMIT", "Retry-After"),
                                      # T102 G5: the pacing holds name themselves, not the source's Retry-After
                                      ("aynı kaynağa önceki istek sürüyor", "UPSTREAM_RATE_LIMIT",
                                       "a previous call to the source is still running"),
                                      ("istekler arası en az 2.0 sn", "UPSTREAM_RATE_LIMIT",
                                       "a minimum gap between calls")):
                nm.durmayi_kaldir()
                hata = ck.KaynakHatasi("UPSTREAM_RATE_LIMIT", sinir.mesaj("api.normattiva.it", neden, 600), url, 429)

                def yukselt(*a, _h=hata, **k):
                    raise _h
                ck.istek = yukselt
                with self.assertRaises(ck.KaynakHatasi) as cm:
                    nm._json("atto/dettaglio-atto-urn", {"urn": "x"})
                self.assertEqual(cm.exception.kod, kod)
                self.assertIn(parca, cm.exception.mesaj)
                self.assertNotIn("refused", cm.exception.mesaj)
                if "Retry-After" not in neden:
                    self.assertNotIn("Retry-After", cm.exception.mesaj)
                self.assertFalse(nm.durma_durumu()["durdu"], neden)
            # A 429 from the source itself is still a refusal and pauses the hook.
            nm.durmayi_kaldir()

            def kaynak_429(*a, **k):
                raise ck.KaynakHatasi("UPSTREAM_RATE_LIMIT", "HTTP 429: Too Many Requests", url, 429)
            ck.istek = kaynak_429
            with self.assertRaises(ck.KaynakHatasi) as cm:
                nm._json("atto/dettaglio-atto-urn", {"urn": "x"})
            self.assertIn("refused (HTTP 429)", cm.exception.mesaj)
            self.assertTrue(nm.durma_durumu()["durdu"])
        finally:
            ck.istek = eski
            nm.durmayi_kaldir()

    def test_koruma_sayfasi_kurali(self) -> None:
        with open(os.path.join(s.FIXTURES, "urn_pc_11.json"), "rb") as fh:
            self.assertFalse(nm.koruma_sayfasi_mi(fh.read()))
        self.assertFalse(nm.koruma_sayfasi_mi(b'\xef\xbb\xbf  [{"t": "bloccata dai sistemi di protezione"}]'))
        self.assertFalse(nm.koruma_sayfasi_mi(b"PK\x03\x04 sistemi di protezione"))
        self.assertTrue(nm.koruma_sayfasi_mi(b"<!DOCTYPE html><html><body>Access denied</body></html>"))
        self.assertTrue(nm.koruma_sayfasi_mi(b"Richiesta bloccata dai sistemi di protezione"))
        # T102 G2: a short JSON error object that says the request was blocked is a refusal; data is not.
        self.assertTrue(nm.koruma_sayfasi_mi(b'{"message": "Richiesta bloccata dai sistemi di protezione"}'))
        self.assertFalse(nm.koruma_sayfasi_mi(b'{"testo": "bloccata dai sistemi di protezione"}'))
        self.assertFalse(nm.koruma_sayfasi_mi(b'{"message": "bloccata dai sistemi"' + b" " * nm.KISA_JSON + b"}"))
        # An error status with an HTML page is an outage unless the page says it is a block.
        self.assertFalse(nm.koruma_sayfasi_mi(b"<html><body>Service Unavailable</body></html>", html_yeter=False))
        self.assertTrue(nm.koruma_sayfasi_mi(b"<html>bloccata dai sistemi di protezione</html>", html_yeter=False))

    def test_yapici_madde_jsonunu_reddetmez(self) -> None:
        """The builder uses the same rule: a 200 JSON whose text names the phrase is data."""
        import urllib.request
        with open(os.path.join(s.FIXTURES, "urn_pc_11.json"), "rb") as fh:
            govde = fh.read()

        class Yanit(io.BytesIO):
            status = 200
            headers = {"Content-Type": "application/json"}

        class Acici:
            def open(self, req, timeout=None):
                return Yanit(govde)

        eski = urllib.request.build_opener
        urllib.request.build_opener = lambda *a: Acici()
        try:
            durum, _, veri = k._gonder("POST", k.API + "atto/dettaglio-atto-urn", b'{"urn": "x"}')
        finally:
            urllib.request.build_opener = eski
        self.assertEqual((durum, veri), (200, govde))




class BaslikVeMulgaTest(unittest.TestCase):
    """T102 G3 and G4: inline headings of annex docs and repealed rows, in the forms the 09.12.2026 collection has."""

    def test_parantezli_basliklar(self) -> None:
        ay = k._rubrica_ayir
        self.assertEqual(ay("Art. 2043.\n(Risarcimento per fatto illecito).\nQualunque fatto doloso ..."),
                         ("Risarcimento per fatto illecito", "Qualunque fatto doloso ..."))
        self.assertEqual(ay("Art. 7\n(( (Autorita' di controllo). ))\n1. L'autorita' ...")[0], "Autorita' di controllo")
        self.assertEqual(ay("Art. 190\n(((Utenti della strada non motorizzati)))\n1. I pedoni ...")[0],
                         "Utenti della strada non motorizzati")
        # nested markers inside the heading, a note number after it
        r, t = ay("Art. 3\n(Corpo del genio ((della Marina)) ). ((37))\nIl corpo ...")
        self.assertEqual((r, t), ("Corpo del genio della Marina", "Il corpo ..."))
        # over two lines
        self.assertEqual(ay("Art. 34\n(Potere discrezionale del giudice:\nlimiti)\n1. Il giudice ...")[0],
                         "Potere discrezionale del giudice: limiti")
        # a source note before the heading is not the heading
        self.assertEqual(ay("Art. 96\n(ex art. 96 Codice 2003)\n(Sanzioni)\n1. Chiunque ...")[0], "Sanzioni")

    def test_isaretli_ve_duz_basliklar(self) -> None:
        ay = k._rubrica_ayir
        self.assertEqual(ay("Art. 1223.\n((Risarcimento dei danni.)) ((La promessa ...))"),
                         ("Risarcimento dei danni", "((La promessa ...))"))
        self.assertEqual(ay("Art. 806.\n((Compromesso).)) Le parti possono ...")[0], "Compromesso")
        self.assertEqual(ay("Art. 536.\nLegittimari.\nLe persone a favore delle quali ...")[0], "Legittimari")
        self.assertEqual(ay("Art. 45.\nDomicilio dei coniugi, del minore e dell'interdetto.\nCiascuno ...")[0],
                         "Domicilio dei coniugi, del minore e dell'interdetto")
        # a sentence is not a heading; a heading-less article keeps an empty rubrica
        self.assertEqual(ay("Art. 4\nPresso la cancelleria di ogni tribunale e' tenuto un registro.\nIl registro ...")[0],
                         "")
        self.assertEqual(ay("Art. 1.\nL'Italia e' una Repubblica democratica, fondata sul lavoro.")[0], "")

    def test_mulga_notlari(self) -> None:
        m = k.abrogato_mu
        self.assertTrue(m("Articolo abrogato dal D.L. 1/2012."))
        self.assertTrue(m("PROVVEDIMENTO ABROGATO DAL D.LGS. 31 MARZO 2023, N. 36"))       # D.lgs. 50/2016
        self.assertTrue(m("((ARTICOLO NON PIU' PREVISTO DAL D.LGS. 31 MARZO 2023, N. 36))"))
        self.assertTrue(m("((IL D.LGS. 7 MARZO 2005, N. 82 HA CONFERMATO L'ABROGAZIONE DEL PRESENTE ARTICOLO))"))
        self.assertFalse(m("1. Il contratto e' annullabile se una delle parti era legalmente incapace."))
        self.assertFalse(m("1. Sono abrogati gli articoli 3 e 4 della legge 10 ottobre 1990, n. 287."))

    def test_mulga_kanun_satirlari_aranmaz(self) -> None:
        atto = {"urn": "urn:nir:stato:decreto.legislativo:2016-04-18;50", "title": "Codice dei contratti pubblici",
                "vigenza": "2026-12-09", "skipped": 0,
                "articles": [{"allegato": "", "onek": "", "num": "1", "rubrica": "",
                              "text": "PROVVEDIMENTO ABROGATO DAL D.LGS. 31 MARZO 2023, N. 36"}]}
        rows, _ = k.satirlar(atto, "codici")
        self.assertEqual([r["status"] for r in rows], ["abrogato"])


class SiralamaT102Test(unittest.TestCase):
    """T102: negation, long questions and the IDF weights."""

    def test_olumsuzluk_tek_sozcuk(self) -> None:
        w = it_dizin._kelimeler("debito non scaduto")
        self.assertIn("non_scaduto", w)
        self.assertIn('"non scaduto"', it_dizin._fts(w, False, "AND"))

    def test_uzun_soru_kesilmez(self) -> None:
        uzun = ("il lavoratore subordinato assunto con contratto a tempo indeterminato chiede se il datore di lavoro "
                "possa trasferirlo ad altra unita produttiva senza comprovate ragioni tecniche organizzative e "
                "produttive e quali tutele abbia contro il trasferimento illegittimo")
        w = it_dizin._kelimeler(uzun)
        self.assertGreater(len(w), 16)                       # T101 cut at 16
        self.assertIn("trasferimento", w)
        self.assertLessEqual(len(w), it_dizin.SORGU_SOZCUK)

    def test_agirlik_nadir_sozcuge_fazla(self) -> None:
        rows = [{"title": "X, art. 1 · Diritto di recesso", "body": "Il consumatore ha diritto di recesso."},
                {"title": "X, art. 2 · Diritto di accesso", "body": "Il diritto di accesso del consumatore."}]
        ag = {"diritt": 0.5, "recess": 5.0, "consum": 2.0}
        sira = it_dizin.rerank(it_dizin._kelimeler("diritto di recesso consumatore"), rows, ag)
        self.assertTrue(sira[0]["title"].endswith("Diritto di recesso"))


class KanunNotuTest(unittest.TestCase):
    def test_dizin_disi_kanun_notu(self) -> None:
        import server as SRV2
        notlar = SRV2.soru_notlari("aliquota IVA ridotta sulle cessioni di beni", {"citation": "x", "ref": "x"}, "strong")
        n = [x for x in notlar if x["kod"] == "DIZIN_DISI_KANUN"]
        self.assertEqual(len(n), 1)
        self.assertEqual(set(n[0]) - {"kod"}, {"tr", "az", "en"})
        self.assertIn("number='633'", n[0]["en"])
        for d in ("tr", "az", "en"):
            self.assertNotRegex(n[0][d], "[–—]| - ")
        self.assertEqual([x["kod"] for x in SRV2.soru_notlari("risarcimento danno ingiusto fatto illecito",
                                                              {"citation": "x", "ref": "x"}, "strong")], [])


class GucR2Test(unittest.TestCase):
    """T102 r2 (Quality r1 F1): wrong strong first results on questions the weights never saw."""
    g = staticmethod(it_dizin.eslesme_gucu)
    k = staticmethod(it_dizin._kelimeler)

    def test_kapsam_dusukse_weak(self) -> None:
        # c.c. art. 330: parental authority, the question is about damage caused by minors (c.c. art. 2048)
        r = {"title": "Codice civile, art. 330 · Decadenza dalla responsabilita' genitoriale sui figli",
             "body": "Il giudice puo' pronunziare la decadenza dalla responsabilita' genitoriale quando il genitore "
                     "viola o trascura i doveri ad essa inerenti con grave pregiudizio del figlio."}
        self.assertEqual(self.g(self.k("responsabilita dei genitori per i danni causati dai figli minori"), r), "weak")

    def test_iki_koklu_baslik_en_nadir_kok_ister(self) -> None:
        r = {"title": "Codice civile, art. 585 · Successione del coniuge separato",
             "body": "Il coniuge cui non e' stata addebitata la separazione con sentenza passata in giudicato ha gli "
                     "stessi diritti successori del coniuge non separato."}
        ag = {"addeb": 5.5, "separ": 3.8, "coniug": 4.4}
        self.assertEqual(self.g(self.k("addebito della separazione al coniuge"), r, ag), "weak")
        # every heading word is the question's: strong without the rarest stem ('Responsabilita' del debitore')
        d = {"title": "Codice civile, art. 1218 · Responsabilita' del debitore",
             "body": "Il debitore che non esegue esattamente la prestazione dovuta e' tenuto al risarcimento del danno, "
                     "se non prova che l'inadempimento o il ritardo e' stato determinato da impossibilita'."}
        ag = {"responsabil": 3.3, "debitor": 3.6, "inademp": 4.5, "obblig": 2.2}
        self.assertEqual(self.g(self.k("responsabilita del debitore per inadempimento dell'obbligazione"), d, ag),
                         "strong")

    def test_cift_kurali_iki_cift_ister(self) -> None:
        r = {"title": "Codice di procedura penale, art. 322-bis · Appello",
             "body": "Contro le ordinanze in materia di sequestro preventivo il pubblico ministero, l'imputato e il "
                     "suo difensore possono proporre appello, entro dieci giorni dalla notificazione."}
        self.assertEqual(self.g(self.k("termine per proporre appello"), r), "weak")

    def test_baslik_ile_metin_komsu_sayilmaz(self) -> None:
        q = it_dizin._soru_koks(self.k("separazione coniuge"))
        tk = it_dizin._tum_koks("coniuge separato") + [it_dizin.SINIR] + it_dizin._tum_koks("Il coniuge e' tenuto")
        self.assertEqual(it_dizin._yakin_ciftler(q, tk), [])
        self.assertEqual(it_dizin._yakin_ciftler(q, it_dizin._tum_koks("la separazione del coniuge")),
                         [("separ", "coniug")])


class MulgaR2Test(unittest.TestCase):
    """T102 r2 (Quality K1): the last repealed rows still shown in force."""

    def test_kalan_mulga_bicimleri(self) -> None:
        m = k.abrogato_mu
        self.assertTrue(m("((ARTICOLO ABROGATO DALLA L. COSTITUZIONALE 18 OTTOBRE 2001, N. 3))"))     # Cost. 115
        self.assertTrue(m("Art. 1. ((ARTICOLO ABROGATO DAL D.P.R. 10 FEBBRAIO 2000, N. 361))"))       # disp. att. c.c.
        self.assertTrue(m("((16)) --------------- AGGIORNAMENTO (16) Il D.Lgs. 18 aprile 2016, n. 50 ha disposto (con "
                          "l'art. 217, comma 1, lettera u)) che il presente articolo e' abrogato con effetto ..."))
        # text in force followed by a note about another provision is not repealed
        self.assertFalse(m("1. Il giudice decide. ((16)) ------ AGGIORNAMENTO (16) ... che il presente articolo e' "
                           "abrogato"))
        self.assertFalse(m("Art. 12. Il giudice decide sulla domanda."))


class ToplamTest(Ortam):
    def test_toplam_bulunan_madde_sayisi(self) -> None:
        """T102 r2 (Quality K3): ``match`` is the first result's rung, ``total`` what any rung found."""
        rung, total, rows = self.ix.search("diritto di recesso consumatore contratto a distanza", limit=1)
        self.assertIn(rung, ("all words", "all stems", "some stems"))
        self.assertGreaterEqual(total, len(self.ix.search("diritto di recesso consumatore contratto a distanza",
                                                          limit=50)[2]))



if __name__ == "__main__":
    unittest.main()
