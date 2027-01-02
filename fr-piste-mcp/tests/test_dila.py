"""fr-piste-mcp offline: the DILA open data index (T092, A115).

Small archives are written in the shape of the real DILA dumps (paths and XML of
Freemium_legi_global_20261108-140000 and Freemium_constit_global_20261108-140000,
read on 07.12.2026), then the whole path runs without a network: archive -> working
database -> update files (indeks_ek) -> index built as start.sh builds it -> tools
answering without PISTE. Articles 1240 and 1195 of the Code civil carry their
official text; the articles numbered 99999 are made up for the test.

    python -m unittest discover -s tests
"""

from __future__ import annotations

import datetime
import gzip
import io
import json
import os
import shutil
import sqlite3
import sys
import tarfile
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import fr_dila  # noqa: E402
import fr_dila_dizin  # noqa: E402
import piste  # noqa: E402
import server  # noqa: E402

CIVIL = ("LEGITEXT000006070721", "Code civil")
COMMERCE = ("LEGITEXT000005634379", "Code de commerce")
TODAY = datetime.date.today().isoformat()
UPCOMING = (datetime.date.today() + datetime.timedelta(days=365)).isoformat()
AFTER_UPCOMING = (datetime.date.today() + datetime.timedelta(days=400)).isoformat()

T_1240 = ("Tout fait quelconque de l'homme, qui cause à autrui un dommage, oblige celui par la faute duquel il "
          "est arrivé à le réparer.")
T_1195 = ("Si un changement de circonstances imprévisible lors de la conclusion du contrat rend l'exécution "
          "excessivement onéreuse pour une partie qui n'avait pas accepté d'en assumer le risque, celle-ci peut "
          "demander une renégociation du contrat à son cocontractant.")


def legi_path(code_id: str, aid: str, root: str = "legi/global") -> str:
    return ("%s/code_et_TNC_en_vigueur/code_en_vigueur/LEGI/TEXT/00/00/06/07/07/%s/article/LEGI/ARTI/"
            "00/00/32/04/15/%s.xml" % (root, code_id, aid))


def legi_xml(aid, num, etat, debut, fin, text, code=CIVIL, section="Livre III", versions=(), nota=""):
    lien = "".join('<LIEN_ART debut="%s" etat="%s" fin="%s" id="%s" num="%s" origine="LEGI"/>' % v for v in versions)
    return ("""<?xml version="1.0" encoding="UTF-8"?>
<ARTICLE>
<META>
<META_COMMUN>
<ID>%(aid)s</ID>
<ORIGINE>LEGI</ORIGINE>
<NATURE>Article</NATURE>
</META_COMMUN>
<META_SPEC>
<META_ARTICLE>
<NUM>%(num)s</NUM>
<ETAT>%(etat)s</ETAT>
<DATE_DEBUT>%(debut)s</DATE_DEBUT>
<DATE_FIN>%(fin)s</DATE_FIN>
<TYPE>AUTONOME</TYPE>
</META_ARTICLE>
</META_SPEC>
</META>
<CONTEXTE>
<TEXTE autorite="" cid="%(cid)s" date_publi="2999-01-01" date_signature="2999-01-01" ministere="" nature="CODE" nor="" num="" num_parution_jo="">
<TITRE_TXT c_titre_court="%(code)s" debut="1804-03-21" fin="2999-01-01" id_txt="%(cid)s">%(code)s</TITRE_TXT>
<TM>
<TITRE_TM debut="1804-03-21" fin="2999-01-01" id="LEGISCTA000006118032">%(section)s</TITRE_TM>
</TM>
</TEXTE>
</CONTEXTE>
<VERSIONS>
<VERSION etat="%(etat)s">%(lien)s</VERSION>
</VERSIONS>
<NOTA>
<CONTENU>%(nota)s</CONTENU>
</NOTA>
<BLOC_TEXTUEL>
<CONTENU>
<p>%(text)s</p>
<br/>
</CONTENU>
</BLOC_TEXTUEL>
</ARTICLE>
""" % {"aid": aid, "num": num, "etat": etat, "debut": debut, "fin": fin, "cid": code[0], "code": code[1],
       "section": section, "lien": lien, "nota": nota, "text": text})


CONSTIT_XML = """<?xml version="1.0" encoding="UTF-8"?>
<TEXTE_JURI_CONSTIT>
<META>
<META_COMMUN>
<ID>CONSTEXT000022762681</ID>
<ORIGINE>CONSTIT</ORIGINE>
<NATURE>QPC</NATURE>
</META_COMMUN>
<META_SPEC>
<META_JURI>
<TITRE>M. Daniel W. et autres [Garde à vue]</TITRE>
<DATE_DEC>2010-07-30</DATE_DEC>
<JURIDICTION>Conseil constitutionnel</JURIDICTION>
<NUMERO>2010-14/22</NUMERO>
<SOLUTION>Non conformité totale</SOLUTION>
</META_JURI>
<META_JURI_CONSTIT>
<ECLI>ECLI:FR:CC:2010:2010.14.QPC</ECLI>
<NOR>CSCX1019848S</NOR>
<TITRE_JO>Journal officiel du 31 juillet 2010</TITRE_JO>
<URL_CC>https://www.conseil-constitutionnel.fr/decision/2010/201014_22QPC.htm</URL_CC>
</META_JURI_CONSTIT>
</META_SPEC>
</META>
<TEXTE>
<BLOC_TEXTUEL>
<CONTENU>
<p>LE CONSEIL CONSTITUTIONNEL a été saisi le 1er juin 2010 de questions prioritaires de constitutionnalité
relatives à la garde à vue.</p>
</CONTENU>
</BLOC_TEXTUEL>
</TEXTE>
</TEXTE_JURI_CONSTIT>
"""


def write_tar(path: str, members) -> str:
    with tarfile.open(path, "w:gz") as t:
        for name, text in members:
            data = text.encode("utf-8")
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    return path


def quiet(*_a, **_k):
    return None


class Fixture:
    """Two full dumps and one delta, processed, written as update files and built like start.sh does."""

    def __init__(self, ek_target: int = 0):
        self.dir = tempfile.mkdtemp(prefix="fr-dila-test-")
        d = self.dir
        legi_full = write_tar(os.path.join(d, "Freemium_legi_global_20261108-140000.tar.gz"), [
            (legi_path(CIVIL[0], "LEGIARTI000032041571"),
             legi_xml("LEGIARTI000032041571", "1240", "VIGUEUR", "2016-10-01", "2999-01-01", T_1240,
                      versions=[("2016-10-01", "VIGUEUR", "2999-01-01", "LEGIARTI000032041571", "1240")])),
            (legi_path(CIVIL[0], "LEGIARTI000032041302"),
             legi_xml("LEGIARTI000032041302", "1195", "VIGUEUR", "2016-10-01", "2999-01-01", T_1195)),
            (legi_path(CIVIL[0], "LEGIARTI000006438819"),
             legi_xml("LEGIARTI000006438819", "1382", "MODIFIE", "1804-02-19", "2016-10-01", "texte ancien")),
            (legi_path(COMMERCE[0], "LEGIARTI000099999901"),
             legi_xml("LEGIARTI000099999901", "L. 99999-1", "VIGUEUR", "2020-01-01", UPCOMING,
                      "Version actuelle de l'article d'essai.", code=COMMERCE)),
            (legi_path(COMMERCE[0], "LEGIARTI000099999902"),
             legi_xml("LEGIARTI000099999902", "L. 99999-1", "VIGUEUR_DIFF", UPCOMING, "2999-01-01",
                      "Version future de l'article d'essai.", code=COMMERCE)),
            (legi_path(CIVIL[0], "LEGIARTI000099999903"),
             legi_xml("LEGIARTI000099999903", "99999", "VIGUEUR", "2020-01-01", "2999-01-01",
                      "Article d'essai zyxwvutsrq bientôt supprimé.")),
            ("legi/global/code_et_TNC_en_vigueur/code_en_vigueur/LEGI/TEXT/00/00/06/07/07/%s/texte/version/x.xml"
             % CIVIL[0], "<TEXTE_VERSION/>"),
        ])
        legi_delta = write_tar(os.path.join(d, "LEGI_20261206-205548.tar.gz"), [
            (legi_path(CIVIL[0], "LEGIARTI000032041571", root="20261206-205548/legi/global"),
             legi_xml("LEGIARTI000032041571", "1240", "VIGUEUR", "2016-10-01", "2999-01-01", T_1240,
                      nota="<p>Ordonnance n° 2016-131 du 10 février 2016, article 9.</p>")),
            ("20261206-205548/liste_suppression_legi.dat",
             "legi/global/code_et_TNC_en_vigueur/code_en_vigueur/LEGI/TEXT/00/00/06/07/07/%s/article/LEGI/ARTI/"
             "00/00/32/04/15/LEGIARTI000099999903\n" % CIVIL[0]),
        ])
        constit = write_tar(os.path.join(d, "Freemium_constit_global_20261108-140000.tar.gz"), [
            ("constit/global/CONS/TEXT/00/00/22/76/26/CONSTEXT000022762681.xml", CONSTIT_XML)])
        self.archives = [legi_full, constit, legi_delta]
        self.work = os.path.join(d, "is.db")
        db = fr_dila_dizin.is_db(self.work)
        self.reports = [fr_dila_dizin.isle(db, a, log=quiet) for a in self.archives]
        self.again = fr_dila_dizin.isle(db, legi_delta, log=quiet)
        fr_dila_dizin._durum_yaz(db, {"last_crawl": TODAY + "T08:30:00"})
        db.close()
        self.ek = os.path.join(d, "fr-piste-mcp", "ek")
        old = fr_dila_dizin.ACIK_HEDEF
        if ek_target:
            fr_dila_dizin.ACIK_HEDEF = ek_target
        try:
            self.files = fr_dila_dizin.ek_yaz(self.work, self.ek, tarih="2026-12-07", log=quiet)
        finally:
            fr_dila_dizin.ACIK_HEDEF = old
        self.target = os.path.join(d, "fr-piste-mcp", "data", "index.db")
        os.makedirs(os.path.dirname(self.target))
        self.built = fr_dila.build(self.ek, self.target, log=quiet)
        self.index = fr_dila.Index(self.target)

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)


class Builder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.f = Fixture()

    @classmethod
    def tearDownClass(cls):
        cls.f.close()

    def test_archive_counts(self):
        full, constit, delta = self.f.reports
        self.assertEqual(full["yazilan"], 5)                   # five in force, 1382 (MODIFIE) left out
        self.assertEqual(full["yururlukte_degil_atlanan"], 1)
        self.assertEqual(constit["yazilan"], 1)
        self.assertEqual((delta["yazilan"], delta["silinen"]), (1, 1))
        self.assertTrue(self.f.again.get("atlandi"))           # the same delta twice is skipped

    def test_article_fields(self):
        doc = fr_dila_dizin.legi_madde(legi_xml("LEGIARTI000032041571", "1240", "VIGUEUR", "2016-10-01",
                                                "2999-01-01", T_1240, section="Livre III"))
        self.assertEqual(doc["ref"], "LEGIARTI000032041571")
        self.assertEqual(doc["court"], CIVIL[0])
        self.assertEqual(doc["citation"], "Art. 1240, Code civil")
        self.assertEqual(doc["body"], T_1240)
        self.assertEqual(doc["meta"]["fin"], "")
        self.assertEqual(doc["meta"]["numn"], "1240")
        self.assertEqual(doc["url"], "https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000032041571")
        self.assertIn("Livre III", doc["title"])

    def test_decision_fields_and_no_member_names(self):
        doc = fr_dila_dizin.constit_karar(CONSTIT_XML)
        self.assertEqual(doc["citation"], "Cons. const., décision n° 2010-14/22 QPC du 30 juillet 2010")
        self.assertEqual(doc["date"], "2010-07-30")
        self.assertEqual(set(doc["meta"]), {"number", "nature", "title", "ecli", "titre_jo", "url_cc", "nor"})

    def test_update_files_valid_and_built(self):
        self.assertEqual(len(self.f.files), 1)
        header, docs = fr_dila_dizin.indeks_ek.dosya_oku(self.f.files[0], fr_dila.INDEX_NAME)
        self.assertEqual(header["belge"], 6)
        self.assertIn("corpus", header["durum"])
        self.assertTrue(self.f.built["ok"], self.f.built)
        self.assertFalse(os.path.exists(self.f.target + ".yeni"))
        self.assertTrue(self.f.index.ready())

    def test_refresh_name_does_not_reuse_a_published_name(self):
        # gunluk writes to an empty folder; the published files (veri/ek) already hold this day's name
        out = tempfile.mkdtemp()
        try:
            taban = os.path.join(out, "bos.db")
            fr_dila_dizin.is_db(taban).close()
            yazilan = fr_dila_dizin.ek_yaz(self.f.work, os.path.join(out, "ek"), taban=taban, tarih="2026-12-07",
                                           log=quiet, dolu=["2026-12-07.jsonl.gz", "2026-12-07-2.jsonl.gz"])
            self.assertEqual([os.path.basename(y) for y in yazilan], ["2026-12-07-3.jsonl.gz"])
        finally:
            shutil.rmtree(out, ignore_errors=True)

    def test_refresh_without_new_deltas_writes_nothing(self):
        out = tempfile.mkdtemp()
        indir, bosluk = fr_dila_dizin.indir, fr_dila_dizin.bosluk_var
        fr_dila_dizin.indir = lambda fon, klasor, sonra="", tam=False: iter(())   # no request to DILA
        fr_dila_dizin.bosluk_var = lambda fon, sonra: False
        try:
            kod = fr_dila_dizin.gunluk(self.f.ek, os.path.join(out, "indir"), os.path.join(out, "cikti"),
                                       tarih="2026-12-08")
            self.assertEqual(kod, 0)
            self.assertFalse(os.listdir(os.path.join(out, "cikti")) if os.path.isdir(os.path.join(out, "cikti"))
                             else [])
        finally:
            fr_dila_dizin.indir, fr_dila_dizin.bosluk_var = indir, bosluk
            shutil.rmtree(out, ignore_errors=True)

    def test_split_update_files_build_the_same_index(self):
        g = Fixture(ek_target=600)                             # a few documents per file
        try:
            self.assertGreater(len(g.files), 2)
            self.assertTrue(g.built["ok"])
            self.assertEqual(g.index.count("code"), self.f.index.count("code"))
        finally:
            g.close()

    def test_broken_update_file_leaves_no_index(self):
        d = tempfile.mkdtemp(prefix="fr-dila-bad-")
        try:
            ek = os.path.join(d, "ek")
            os.makedirs(ek)
            with gzip.open(os.path.join(ek, "2026-12-07.jsonl.gz"), "wb") as fh:
                fh.write(b'{"not": "an update file"}\n')
            target = os.path.join(d, "index.db")
            out = fr_dila.build(ek, target, log=quiet)
            self.assertFalse(out["ok"])
            self.assertFalse(os.path.exists(target))
            self.assertFalse(os.path.exists(target + ".yeni"))
            self.assertFalse(fr_dila.Index(target).ready())
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_listing_parser(self):
        html = ('<a href="LEGI_20261206-205548.tar.gz">LEGI_20261206-205548.tar.gz</a>  2026-12-06 21:10  4.1M\n'
                '<a href="Freemium_legi_global_20261108-140000.tar.gz">Freemium_legi_global_20261108-1..&gt;</a>'
                '  2026-11-08 15:02  1.2G\n<a href="../">Parent Directory</a>')
        old = fr_dila_dizin._istek
        fr_dila_dizin._istek = lambda url, hedef=None, zaman_asimi=120: (200, html.encode("latin-1"))
        try:
            self.assertEqual([a for a, _, _ in fr_dila_dizin.liste("LEGI")],
                             ["LEGI_20261206-205548.tar.gz", "Freemium_legi_global_20261108-140000.tar.gz"])
            self.assertFalse(fr_dila_dizin.bosluk_var("LEGI", "20261108-140000"))
        finally:
            fr_dila_dizin._istek = old

    def test_download_goes_through_the_source_limit(self):
        lim = fr_dila_dizin._sinir()
        self.assertIs(lim, sys.modules["sinir"])
        gate = lim.al("https://echanges.dila.gouv.fr/OPENDATA/LEGI/")
        self.assertGreaterEqual(gate.aralik_s, 2.0)
        self.assertEqual(gate.hata_esigi, 3)


class Tools(unittest.TestCase):
    """The tools without PISTE: every answer from the index, with dump date, licence and the Légifrance link."""

    @classmethod
    def setUpClass(cls):
        cls.f = Fixture()

    @classmethod
    def tearDownClass(cls):
        cls.f.close()

    def setUp(self):
        self._api, self._index = server._api, server._index
        server._api = piste.Piste(env={}, transport=lambda *a: (500, {}, b""))
        server._index = self.f.index

    def tearDown(self):
        server._api, server._index = self._api, self._index

    def check_source(self, out, fund="LEGI"):
        self.assertEqual(out["mode"], "index")
        self.assertEqual(out["dump_date"], "2026-12-06" if fund == "LEGI" else "2026-11-08")
        self.assertIn("Licence Ouverte", out["licence"])
        self.assertEqual(set(out["source_line"]), {"tr", "az", "en"})
        self.assertIn(fund, out["source_line"]["tr"])
        self.assertNotIn("warning_stale", out)

    def test_article_by_code_and_number(self):
        out = server._t_get_article({"code": "code civil", "num": "1240"})
        self.check_source(out)
        self.assertEqual(out["text"], T_1240)
        self.assertEqual(out["citation"], "Art. 1240, Code civil")
        self.assertEqual(out["url"], "https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000032041571")
        self.assertIn("Ordonnance n° 2016-131", out["nota"])  # from the delta
        self.assertEqual(out["in_force_from"], "2016-10-01")

    def test_article_number_as_typed_and_upcoming_version(self):
        out = server._t_get_article({"code": "Code de commerce", "num": "l 99999-1"})
        self.assertEqual(out["article_id"], "LEGIARTI000099999901")
        self.assertEqual(out["upcoming_version"]["in_force_from"], UPCOMING)
        later = server._t_get_article({"code": "Code de commerce", "num": "L. 99999-1", "as_of": AFTER_UPCOMING})
        self.assertEqual(later["article_id"], "LEGIARTI000099999902")

    def test_past_date_says_the_index_has_no_old_version(self):
        out = server._t_get_article({"code": "Code civil", "num": "1240", "as_of": "2010-01-01"})
        self.assertEqual(set(out["as_of_note"]), {"tr", "az", "en"})
        self.assertIn("Légifrance", out["as_of_note"]["tr"])

    def test_missing_and_deleted_articles(self):
        out = server._t_get_article({"code": "Code civil", "num": "1382"})
        self.assertIn("No article 1382 in force", out["error"])
        self.assertTrue(out["url"].endswith(CIVIL[0]))
        gone = server._t_get_article({"article_id": "LEGIARTI000099999903"})
        self.assertIn("no longer in force", gone["error"])
        self.assertIn("SUPPRIME", gone["error"])

    def test_search_codes(self):
        out = server._t_search_codes({"query": "dommage réparer"})
        self.check_source(out)
        self.assertEqual(out["results"][0]["article_id"], "LEGIARTI000032041571")
        self.assertEqual(out["match"], "all words")
        ren = server._t_search_codes({"query": "renégociation", "code": "Code civil"})
        self.assertEqual(ren["results"][0]["article"], "1195")
        pre = server._t_search_codes({"query": "onéreu"})             # a word cut short: the prefix rung
        self.assertEqual((pre["match"], pre["results"][0]["article"]), ("all words as prefixes", "1195"))
        none = server._t_search_codes({"query": "zyxwvutsrq"})       # deleted by the delta
        self.assertEqual(none["total"], 0)
        other = server._t_search_codes({"query": "dommage", "code": "Code de commerce"})
        self.assertEqual(other["total"], 0)

    def test_search_starts_from_the_text_index(self):
        # A plain JOIN let SQLite start from docs_court and run the MATCH once per row: 3 s on the full index.
        db = self.f.index._db()
        where = " AND d.subject = ? AND d.status IN (?, ?) AND d.court = ? AND d.date >= ?"
        for sql in fr_dila.search_sql(where):
            plan = [r[3] for r in db.execute("EXPLAIN QUERY PLAN " + sql, ["x", "code", "VIGUEUR",
                                                                         "VIGUEUR_DIFF", CIVIL[0], "2000"]
                                             + ([10, 0] if "LIMIT" in sql else []))]
            self.assertTrue(plan[0].startswith("SCAN f VIRTUAL TABLE"), plan)

    def test_constit(self):
        found = server._t_search_constit({"query": "garde à vue"})
        self.check_source(found, "CONSTIT")
        self.assertEqual(found["results"][0]["id"], "CONSTEXT000022762681")
        out = server._t_get_constit_decision({"id": "CONSTEXT000022762681"})
        self.assertEqual(out["citation"], "Cons. const., décision n° 2010-14/22 QPC du 30 juillet 2010")
        self.assertEqual(out["url"], "https://www.legifrance.gouv.fr/cons/id/CONSTEXT000022762681")
        self.assertEqual(out["solution"], "Non conformité totale")
        for field in server.JUDGE_FIELDS:
            self.assertNotIn(field, out)

    def test_case_law_stays_live_only(self):
        out = server._t_search_case_law({"query": "obligation essentielle"})
        self.assertFalse(out["configured"])
        self.assertTrue(out["warning"].startswith("UYARI"))

    def test_status(self):
        st = server._t_status({})
        self.assertTrue(st["dila_index"]["ready"])
        self.assertEqual(st["dila_index"]["code_articles_in_force"], 4)
        self.assertEqual(st["dila_index"]["constit_decisions"], 1)
        self.assertEqual(st["mode"]["codes_and_constit"], "index (DILA open data)")

    def test_live_failure_falls_back_to_the_index(self):
        def t(method, url, headers, body):
            if url.endswith("/api/oauth/token"):
                return 200, {}, json.dumps({"access_token": "tok", "expires_in": 3600}).encode()
            return 503, {}, b""
        env = {"PISTE_CLIENT_ID": "i", "PISTE_CLIENT_SECRET": "s"}
        lim = piste._limit_module()
        clock = [0.0]
        gate = lim.KaynakSiniri(piste.LIMIT_HOST, saat=lambda: clock[0], uyku=lambda s: clock.__setitem__(0, clock[0] + s))
        server._api = piste.Piste(env=env, transport=t, gate=gate)
        out = server._t_get_article({"code": "Code civil", "num": "1240"})
        self.assertEqual(out["mode"], "index")
        self.assertIn("live_error", out)
        self.assertEqual(out["text"], T_1240)


class Source(unittest.TestCase):
    def _index(self, last_crawl):
        d = tempfile.mkdtemp(prefix="fr-dila-src-")
        self.addCleanup(shutil.rmtree, d, True)
        path = os.path.join(d, "index.db")
        fr_dila.create(path)
        db = sqlite3.connect(path)
        db.execute("INSERT INTO docs(ref, subject, status, body) VALUES('LEGIARTI000000000001', 'code', 'VIGUEUR', 'x')")
        for k, v in (("ek", "{}"), ("last_crawl", last_crawl),
                     ("corpus", json.dumps({"legi": "20261206-205548"}))):
            db.execute("INSERT INTO state(k, v) VALUES(?, ?)", (k, v))
        db.commit()
        db.close()
        return fr_dila.Index(path)

    def test_stale_counts_from_the_last_check(self):
        old = self._index("2020-01-01T00:00:00")
        src = old.source("legi")
        self.assertEqual(set(src["warning_stale"]), {"tr", "az", "en"})
        self.assertTrue(src["warning_stale"]["tr"].startswith("UYARI"))
        fresh = self._index(TODAY + "T00:00:00").source("legi")
        self.assertNotIn("warning_stale", fresh)
        self.assertEqual(fresh["dump_date"], "2026-12-06")

    def test_not_ready_without_index(self):
        api, idx = server._api, server._index
        try:
            server._api = piste.Piste(env={})
            server._index = fr_dila.Index(os.path.join(HERE, "no-such-folder", "index.db"))
            out = server._t_get_article({"code": "Code civil", "num": "1240"})
            self.assertFalse(out["configured"])
            self.assertTrue(out["warning"].startswith("UYARI: veri çekilemedi, teyidiniz gerekli: https://"))
            self.assertEqual(set(out["index"]["warning"]), {"tr", "az", "en"})
            self.assertTrue(out["index"]["warning"]["az"].startswith("XƏBƏRDARLIQ"))
        finally:
            server._api, server._index = api, idx

    def test_no_dashes_and_product_name(self):
        texts = [server.INSTRUCTIONS]
        for table in (fr_dila.SOURCE_LINE, fr_dila.NOT_READY, fr_dila.STALE, fr_dila.NOT_IN_INDEX_VERSION):
            texts.extend(table.values())
        for t in texts:
            for dash in ("—", "–", " - "):
                self.assertNotIn(dash, t)
            self.assertNotIn("ArthurLegal", t)


if __name__ == "__main__":
    unittest.main()
