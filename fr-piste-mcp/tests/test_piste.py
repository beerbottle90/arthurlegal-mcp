"""fr-piste-mcp offline: recorded answers shaped by the official specs.

Légifrance: Swagger 2.4.2 (SearchRequestDTO, SearchResponseDTO, GetArticleResponse,
ConsultJuriTextResponse / TexteSimple). Judilibre: OpenAPI 1.2.5 (searchPage,
searchResult, decisionFull). The article texts are the official ones read from the
DILA LEGI archive in T041 round 1.

    python -m unittest discover -s tests
"""

from __future__ import annotations

import json
import os
import sys
import unittest
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import piste  # noqa: E402
import server  # noqa: E402

ENV = {"PISTE_CLIENT_ID": "id-123-secretish", "PISTE_CLIENT_SECRET": "s3cr3t-value-xyz", "PISTE_KEY_ID": "key-789"}

ART_1240 = {"article": {
    "id": "LEGIARTI000032041571", "num": "1240", "etat": "VIGUEUR", "dateDebut": "1475280000000",
    "dateFin": "32472144000000", "cidTexte": "LEGITEXT000006070721",
    "texteHtml": "<p>Tout fait quelconque de l'homme, qui cause à autrui un dommage, oblige celui par la faute "
                 "duquel il est arrivé à le réparer.</p>",
    "fullSectionsTitre": "Livre III > Titre III > Sous-titre II > Chapitre Ier : La responsabilité extracontractuelle en général",
    "articleVersions": [{"id": "LEGIARTI000032041571", "etat": "VIGUEUR", "dateDebut": "1475280000000",
                         "dateFin": "32472144000000"}],
    "textTitles": [{"titre": "Code civil", "cid": "LEGITEXT000006070721"}]}, "executionTime": 12}

SEARCH_CODES = {"totalResultNumber": 1, "executionTime": 40, "results": [{
    "titles": [{"id": "LEGITEXT000006070721", "cid": "LEGITEXT000006070721", "title": "Code civil"}],
    "sections": [{"title": "Sous-section 4 : L'imprévision", "extracts": [{
        "id": "LEGIARTI000032041302", "num": "1195", "type": "articles", "legalStatus": "VIGUEUR",
        "dateDebut": "2016-10-01T00:00:00.000+0000",
        "values": ["Si un changement de circonstances <mark>imprévisible</mark> lors de la conclusion du contrat"]}]}]}]}

CONSTIT = {"text": {
    "id": "CONSTEXT000022762681", "titre": "Décision n° 2010-14/22 QPC du 30 juillet 2010",
    "dateTexte": "1280448000000", "num": "2010-14/22", "nature": "QPC", "solution": "Non conformité totale",
    "ecli": "ECLI:FR:CC:2010:2010.14.QPC", "texteHtml": "<p>LE CONSEIL CONSTITUTIONNEL a été saisi ...</p>",
    "president": "NOM DU PRÉSIDENT", "rapporteur": "NOM DU RAPPORTEUR", "avocatGl": "NOM AVOCAT GÉNÉRAL"}}

JL_SEARCH = {"page": 0, "page_size": 10, "total": 1, "results": [{
    "id": "5fca7c2a1b2c3d4e5f6a7b8c", "jurisdiction": "Cour de cassation", "chamber": "Chambre commerciale",
    "number": "93-18.632", "ecli": "ECLI:FR:CCASS:1996:CO00795", "decision_date": "1996-10-22",
    "solution": "Cassation", "summary": "clause limitative ... obligation essentielle", "score": 0.97,
    "publication": ["b"], "legacy": {"president": "NOM"}}]}

JL_DECISION = dict(JL_SEARCH["results"][0], text="Attendu que ...", update_date="2024-03-01",
                   visa=[{"title": "Article 1131 du code civil"}], legacy={"president": "NOM", "rapporteur": "NOM"})


class Fake:
    """Records calls; answers by path."""

    def __init__(self, answers):
        self.answers = answers
        self.calls = []

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url, headers, body))
        if url.endswith("/api/oauth/token"):
            return 200, {}, json.dumps({"access_token": "tok-abc", "expires_in": 3600}).encode()
        for path, ans in self.answers.items():
            if path in url:
                if isinstance(ans, tuple):
                    return ans
                return 200, {}, json.dumps(ans).encode()
        return 404, {}, b"{}"


def use(answers, env=ENV):
    fake = Fake(answers)
    server._api = piste.Piste(env=env, transport=fake, min_interval=0, sleep=lambda s: None)
    return fake


class NotConfigured(unittest.TestCase):
    def test_every_tool_warns_without_credentials(self):
        fake = use({}, env={})
        for name, args in (("search_codes", {"query": "imprévision"}),
                           ("get_article", {"code": "Code civil", "num": "1240"}),
                           ("search_constit", {"query": "garde à vue"}),
                           ("get_constit_decision", {"id": "CONSTEXT000022762681"}),
                           ("search_case_law", {"query": "obligation essentielle"}),
                           ("get_case_decision", {"id": "5fca7c2a1b2c3d4e5f6a7b8c"})):
            tool = next(t for t in server.TOOLS if t.name == name)
            out = tool.handler(args)
            self.assertFalse(out["configured"], name)
            self.assertTrue(out["warning"].startswith("UYARI: veri çekilemedi, teyidiniz gerekli: https://"), name)
        self.assertEqual(fake.calls, [])
        self.assertFalse(server._t_status({})["piste"]["configured"])


class Legifrance(unittest.TestCase):
    def test_article_by_code_and_number(self):
        fake = use({"/consult/getArticleWithIdAndNum": ART_1240})
        out = server._t_get_article({"code": "code civil", "num": "1240"})
        self.assertIn("Tout fait quelconque de l'homme", out["text"])
        self.assertEqual(out["article_id"], "LEGIARTI000032041571")
        self.assertEqual(out["in_force_from"], "2016-10-01")
        self.assertEqual(out["in_force_until"], "")
        self.assertEqual(out["citation"], "Art. 1240, Code civil")
        self.assertIn("Licence Ouverte 2.0", out["licence"])
        body = json.loads(fake.calls[-1][3])
        self.assertEqual(body, {"id": "LEGITEXT000006070721", "num": "1240"})
        self.assertEqual(fake.calls[-1][2]["Authorization"], "Bearer tok-abc")

    def test_search_codes_request_and_shape(self):
        fake = use({"/search": SEARCH_CODES})
        out = server._t_search_codes({"query": "imprévision", "code": "Code civil", "as_of": "2026-12-01"})
        body = json.loads(fake.calls[-1][3])
        self.assertEqual(body["fond"], "CODE_DATE")
        self.assertEqual(body["recherche"]["filtres"][0], {"facette": "NOM_CODE", "valeurs": ["Code civil"]})
        self.assertEqual(body["recherche"]["filtres"][1]["singleDate"], "2026-12-01")
        r = out["results"][0]
        self.assertEqual((r["article"], r["article_id"]), ("1195", "LEGIARTI000032041302"))
        self.assertNotIn("<mark>", r["excerpt"])
        self.assertTrue(r["url"].endswith("LEGIARTI000032041302"))

    def test_unknown_code_gives_candidates(self):
        use({})
        out = server._t_get_article({"code": "Code de la route imaginaire", "num": "1"})
        self.assertIn("Unknown code", out["error"])

    def test_constit_decision_drops_judges(self):
        use({"/consult/juri": CONSTIT})
        out = server._t_get_constit_decision({"id": "CONSTEXT000022762681"})
        flat = json.dumps(out, ensure_ascii=False)
        for name in ("NOM DU PRÉSIDENT", "NOM DU RAPPORTEUR", "NOM AVOCAT GÉNÉRAL"):
            self.assertNotIn(name, flat)
        for field in server.JUDGE_FIELDS:
            self.assertNotIn(field, out)
        self.assertEqual(out["date"], "2010-07-30")
        self.assertEqual(out["ecli"], "ECLI:FR:CC:2010:2010.14.QPC")


class Judilibre(unittest.TestCase):
    def test_search_params_and_no_legacy(self):
        fake = use({"/cassation/judilibre/v1.0/search": JL_SEARCH})
        out = server._t_search_case_law({"query": "clause limitative obligation essentielle",
                                         "jurisdiction": ["cc", "ca"], "date_from": "1990-01-01"})
        url = fake.calls[-1][1]
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        self.assertEqual(q["jurisdiction"], ["cc", "ca"])
        self.assertEqual(q["date_start"], ["1990-01-01"])
        self.assertEqual(fake.calls[-1][2]["KeyId"], "key-789")
        r = out["results"][0]
        self.assertNotIn("legacy", r)
        self.assertNotIn("NOM", json.dumps(out))
        self.assertIn("93-18.632", r["citation"])

    def test_decision_licence_line_and_cache(self):
        fake = use({"/cassation/judilibre/v1.0/decision": JL_DECISION})
        a = server._t_get_case_decision({"id": "5fca7c2a1b2c3d4e5f6a7b8c"})
        b = server._t_get_case_decision({"id": "5fca7c2a1b2c3d4e5f6a7b8c"})
        self.assertEqual(a, b)
        self.assertEqual(len([c for c in fake.calls if "/decision" in c[1]]), 1)   # second from cache
        self.assertIn("last update 2024-03-01", a["licence"])
        self.assertNotIn("legacy", a)
        self.assertEqual(a["visa"], ["Article 1131 du code civil"])

    def test_bad_jurisdiction_and_no_judge_parameter(self):
        use({})
        with self.assertRaises(server.McpError):
            server._t_search_case_law({"query": "x", "jurisdiction": ["ce"]})
        schema = next(t for t in server.TOOLS if t.name == "search_case_law").input_schema
        for word in ("judge", "president", "magistrat", "rapporteur"):
            self.assertNotIn(word, json.dumps(schema).lower())


class Gateway(unittest.TestCase):
    def test_secrets_never_leave(self):
        fake = use({"/search": (500, {}, ("oops id-123-secretish s3cr3t-value-xyz key-789 tok-abc").encode())})
        out = server._t_search_codes({"query": "x"})
        flat = json.dumps(out) + json.dumps(server._t_status({}))
        for s in ENV.values():
            self.assertNotIn(s, flat)
        self.assertNotIn("tok-abc", flat)
        self.assertTrue(out["warning"].startswith("UYARI"))
        self.assertTrue(fake.calls)

    def test_401_renews_token_once_and_429_waits_once(self):
        state = {"n": 0}
        slept = []

        def t(method, url, headers, body):
            if url.endswith("/api/oauth/token"):
                return 200, {}, json.dumps({"access_token": "tok-%d" % state["n"], "expires_in": 3600}).encode()
            state["n"] += 1
            if state["n"] == 1:
                return 401, {}, b""
            if state["n"] == 2:
                return 429, {"Retry-After": "3"}, b""
            return 200, {}, json.dumps(ART_1240).encode()

        server._api = piste.Piste(env=ENV, transport=t, min_interval=0, sleep=slept.append)
        out = server._t_get_article({"article_id": "LEGIARTI000032041571"})
        self.assertEqual(out["article"], "1240")
        self.assertIn(3.0, slept)

    def test_quota_message(self):
        use({"/search": (429, {"Retry-After": "1"}, b"")})
        out = server._t_search_codes({"query": "x"})
        self.assertIn("quota", out["error"])

    def test_codes_table(self):
        self.assertGreaterEqual(len(server.CODES), 70)
        self.assertEqual(server.resolve_code("Code civil")["id"], "LEGITEXT000006070721")
        self.assertEqual(server.resolve_code("code du travail")["id"], "LEGITEXT000006072050")
        self.assertEqual(server.resolve_code("Code de commerce")["id"], "LEGITEXT000005634379")
        self.assertEqual(server.resolve_code("consommation")["id"], "LEGITEXT000006069565")


if __name__ == "__main__":
    unittest.main()
