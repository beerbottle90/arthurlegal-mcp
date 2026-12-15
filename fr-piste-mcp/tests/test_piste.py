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

import fr_dila  # noqa: E402
import piste  # noqa: E402
import server  # noqa: E402

NO_INDEX = os.path.join(HERE, "no-such-folder", "index.db")   # these tests are the live path only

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


class Clock:
    """Monotonic clock that only moves when someone sleeps on it: the source limit's waits are recorded."""

    def __init__(self):
        self.t = 1000.0
        self.slept = []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.slept.append(round(s, 3))
        self.t += s


def gate(clock, **kw):
    lim = piste._limit_module()
    return lim.KaynakSiniri(piste.LIMIT_HOST, saat=clock, uyku=clock.sleep, gun=lambda: "2026-12-07", **kw)


def use(answers, env=ENV, clock=None, **gate_kw):
    fake = Fake(answers)
    clock = clock or Clock()
    server._api = piste.Piste(env=env, transport=fake, clock=clock, sleep=clock.sleep, gate=gate(clock, **gate_kw))
    server._index = fr_dila.Index(NO_INDEX)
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
            if name not in ("search_case_law", "get_case_decision"):
                self.assertFalse(out["index"]["ready"], name)       # no index either: nothing to answer from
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
        self.assertIn("Licence Ouverte", out["licence"])
        self.assertEqual(out["mode"], "live")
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


def _redirecting_server():
    """127.0.0.1 server: /first answers 302 to /second; every request (method, path, Authorization) is kept."""
    import http.server
    import threading
    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def _answer(self):
            seen.append((self.command, self.path, self.headers.get("Authorization")))
            if self.path == "/first":
                self.send_response(302)
                self.send_header("Location", "http://127.0.0.1:%d/second" % self.server.server_port)
            else:
                self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_GET = do_POST = _answer

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, "http://127.0.0.1:%d/first" % srv.server_port, seen


class Transport(unittest.TestCase):
    def test_a_redirect_is_not_followed_and_the_token_stays(self):
        srv, url, seen = _redirecting_server()
        try:
            status, _, _ = piste._urllib_transport("GET", url, {"Authorization": "Bearer tok-abc"}, None)
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertEqual(status, 302)
        self.assertEqual(seen, [("GET", "/first", "Bearer tok-abc")])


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

    def test_401_renews_token_once(self):
        state = {"n": 0, "tokens": 0}

        def t(method, url, headers, body):
            if url.endswith("/api/oauth/token"):
                state["tokens"] += 1
                return 200, {}, json.dumps({"access_token": "tok-%d" % state["tokens"], "expires_in": 3600}).encode()
            state["n"] += 1
            return (401, {}, b"") if state["n"] == 1 else (200, {}, json.dumps(ART_1240).encode())

        clock = Clock()
        server._api = piste.Piste(env=ENV, transport=t, clock=clock, sleep=clock.sleep, gate=gate(clock))
        server._index = fr_dila.Index(NO_INDEX)
        out = server._t_get_article({"article_id": "LEGIARTI000032041571"})
        self.assertEqual(out["article"], "1240")
        self.assertEqual((state["n"], state["tokens"]), (2, 2))

    def test_429_is_not_retried_and_the_limit_waits_retry_after(self):
        clock = Clock()
        fake = use({"/consult/getArticle": (429, {"Retry-After": "30"}, b"")}, clock=clock)
        out = server._t_get_article({"article_id": "LEGIARTI000032041571"})
        self.assertIn("quota", out["error"])
        self.assertIn("30 s", out["error"])
        api = lambda: [c for c in fake.calls if "/consult/" in c[1]]  # noqa: E731
        self.assertEqual(len(api()), 1)                         # no retry inside the call
        blocked = server._t_get_article({"article_id": "LEGIARTI000032041571"})
        self.assertIn("local source limit", blocked["error"])
        self.assertEqual(len(api()), 1)                         # Retry-After not over: nothing sent
        clock.t += 31
        fake.answers["/consult/getArticle"] = ART_1240
        self.assertEqual(server._t_get_article({"article_id": "LEGIARTI000032041571"})["article"], "1240")

    def test_two_seconds_between_requests_one_at_a_time(self):
        clock = Clock()
        fake = use({"/search": SEARCH_CODES}, clock=clock)
        server._t_search_codes({"query": "imprévision"})
        server._t_search_codes({"query": "clause abusive"})
        self.assertEqual(len(fake.calls), 3)                    # token, search, search
        self.assertEqual(clock.slept, [2.0, 2.0])               # each request 2 s after the previous ended
        self.assertEqual(server._api.status()["source_limit"]["host"], "piste.gouv.fr")

    def test_three_errors_in_a_row_stop(self):
        fake = use({"/search": (500, {}, b"")})
        for q in ("a", "b", "c"):
            self.assertIn("error", server._t_search_codes({"query": q}))
        sent = len(fake.calls)
        out = server._t_search_codes({"query": "d"})
        self.assertIn("local source limit", out["error"])
        self.assertEqual(len(fake.calls), sent)

    def test_daily_ceiling(self):
        fake = use({"/search": SEARCH_CODES}, gunluk=2)
        server._t_search_codes({"query": "a"})                  # token and search: two requests
        out = server._t_search_codes({"query": "b"})
        self.assertIn("local source limit", out["error"])
        self.assertEqual(len(fake.calls), 2)

    def test_fr_piste_rps_only_narrows(self):
        clock = Clock()
        fake = use({"/search": SEARCH_CODES}, env=dict(ENV, FR_PISTE_RPS="10"), clock=clock)
        server._t_search_codes({"query": "a"})
        server._t_search_codes({"query": "b"})
        self.assertEqual(clock.slept, [2.0, 2.0])               # 10 per second asked: the 2 s limit stays
        clock = Clock()
        use({"/search": SEARCH_CODES}, env=dict(ENV, FR_PISTE_RPS="0.2"), clock=clock)
        server._t_search_codes({"query": "a"})
        server._t_search_codes({"query": "b"})
        self.assertGreaterEqual(clock.t - 1000.0, 10.0)         # 0.2 per second: 5 s between, wider than 2 s
        self.assertTrue(fake.calls)

    def test_no_limit_module_no_request(self):
        fake = Fake({"/search": SEARCH_CODES})
        old = piste._limit_module

        def broken():
            raise ImportError("sinir")
        piste._limit_module = broken
        try:
            server._api = piste.Piste(env=ENV, transport=fake)
            server._index = fr_dila.Index(NO_INDEX)
            out = server._t_search_codes({"query": "x"})
        finally:
            piste._limit_module = old
        self.assertIn("source limit layer could not be loaded", out["error"])
        self.assertEqual(fake.calls, [])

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
