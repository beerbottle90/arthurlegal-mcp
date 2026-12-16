"""The shared retrieval module: hybrid fusion, exact refs, the scan, the copies.

A synthetic index with 16-dimensional vectors; no embeddings backend, no network.
The fusion cases are the ones the 2026-10-09 known-item measurement turned up:
a question in plain words lost its document to keyword noise, and an ECLI lost
to the semantic channel.

    python -m unittest discover -s tests
"""

import importlib.util
import json
import math
import operator
import os
import random
import struct
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The aggregator imports Türkiye first, so this copy serves every backend.
CANONICAL = os.path.join(ROOT, "arthur-tr-hukuk-mcp", "retrieval.py")
COPIES = ("at-ris-mcp", "es-boe-mcp", "eu-cellar-mcp", "fi-finlex-mcp", "gleif-mcp",
          "ie-statutebook-mcp", "jp-egov-mcp", "nl-rechtspraak-mcp", "pl-sejm-mcp",
          "uk-legislation-mcp")
DIM = 16


def _load():
    spec = importlib.util.spec_from_file_location("retrieval_under_test", CANONICAL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


R = _load()


def _unit(vec):
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


class Corpus(unittest.TestCase):
    """Twelve decisions. Only #0 is about rent; #1-#11 share the word "kadar"."""

    def setUp(self):
        self.rng = random.Random(20261009)
        self.queries = {}
        self.embed_calls = []
        R._probe_cache.update(at=0.0, ok=False, error="")
        patcher = mock.patch.object(R, "_embed", self._embed)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.idx = R.Index(os.path.join(tempfile.mkdtemp(), "index.db"))
        self.addCleanup(self.idx.db.close)
        self.vec = {}
        docs = [("tr:rent", "Kira artışı", "Konut kira bedelinin yıllık artış oranı ve tavanı")]
        docs += [("tr:noise-%d" % i, "Kurul kararı %d" % i,
                  "Başvurunun %d gün kadar ertelenmesi ve ücret tarifesi" % i) for i in range(1, 12)]
        docs.append(("ECLI:NL:HR:2026:842", "ECLI:NL:HR:2026:842", "Hoge Raad, cassatie"))
        for ref, title, body in docs:
            self.add(ref, title, body)
        self.idx.reindex_fts()
        rent = self.vec["tr:rent"]
        noise = _unit([self.rng.gauss(0, 1) for _ in range(DIM)])
        # Close to the rent decision, sharing none of its words.
        self.queries["ev sahibi kirayı ne kadar yükseltebilir"] = _unit(
            [r + 0.5 * n for r, n in zip(rent, noise)])

    def add(self, ref, title, body, vector=True, dim=DIM):
        doc_id = self.idx.upsert({"ref": ref, "title": title, "body": body, "lang": "tur",
                                  "date": "2026-01-01", "subject": "rekabet"})
        if vector:
            vec = _unit([self.rng.gauss(0, 1) for _ in range(dim)])
            self.vec[ref] = vec
            self.idx.db.execute("INSERT INTO vecs(doc_id, dim, vec, model) VALUES(?,?,?,?)",
                                (doc_id, dim, struct.pack("<%df" % dim, *vec), R.embeddings_model()))
            self.idx.db.commit()
        return doc_id

    def _embed(self, texts, timeout=60, input_type=None):
        self.embed_calls.append((tuple(texts), input_type))
        if getattr(self, "down", False):
            raise OSError("connection refused")
        return [self.queries.get(t) or _unit([self.rng.gauss(0, 1) for _ in range(DIM)]) for t in texts]

    def refs(self, out):
        return [r["ref"] for r in out["results"]]


class FusionTests(Corpus):
    def test_a_question_in_plain_words_is_ranked_by_meaning(self):
        out = self.idx.search("ev sahibi kirayı ne kadar yükseltebilir", limit=5)
        self.assertEqual(self.refs(out)[0], "tr:rent")
        self.assertEqual(out["retrieval"]["keyword_match"], "some words")
        self.assertIn("ranking", out["retrieval"])

    def test_a_keyword_query_keeps_its_keyword_ranking(self):
        out = self.idx.search("kira artışı", limit=5)
        self.assertEqual(self.refs(out)[0], "tr:rent")
        self.assertEqual(out["retrieval"]["keyword_match"], "all words")
        self.assertNotIn("ranking", out["retrieval"])

    def test_an_identifier_is_listed_first_in_any_case(self):
        for query in ("ECLI:NL:HR:2026:842", "ecli:nl:hr:2026:842"):
            out = self.idx.search(query, limit=5)
            self.assertEqual(self.refs(out)[0], "ECLI:NL:HR:2026:842", query)
            self.assertIn("exact_ref", out["retrieval"])

    def test_an_identifier_outside_the_filter_is_not_pinned(self):
        out = self.idx.search("ECLI:NL:HR:2026:842", limit=5, filters={"subject": "epdk"})
        self.assertNotIn("ECLI:NL:HR:2026:842", self.refs(out))

    def test_any_word_matches_fill_a_list_the_semantic_channel_left_short(self):
        self.idx.db.execute("DELETE FROM vecs WHERE doc_id IN (SELECT id FROM docs WHERE ref LIKE 'tr:noise-%')")
        self.idx.db.commit()
        out = self.idx.search("ev sahibi kirayı ne kadar yükseltebilir", limit=8)
        refs = self.refs(out)
        self.assertEqual(refs[0], "tr:rent")
        self.assertEqual(len(refs), 8)
        self.assertTrue(all(r.startswith("tr:noise-") for r in refs[2:]))
        self.assertTrue(all(r["score"] == 0.0 for r in out["results"][2:]))

    def test_without_the_semantic_channel_any_word_matches_rank_as_before(self):
        self.down = True
        out = self.idx.search("ev sahibi kirayı ne kadar yükseltebilir", limit=5)
        self.assertEqual(out["retrieval"]["semantic"], "off")
        self.assertNotIn("ranking", out["retrieval"])
        self.assertTrue(out["results"])
        self.assertTrue(all(r["score"] > 0 for r in out["results"]))
        self.assertIn("warning", out["retrieval"])

    def test_the_any_word_rung_is_only_checked_when_meaning_fills_the_list(self):
        seen = []
        real = R.Index._run_fts

        def run_fts(index, expr, filters, k):
            seen.append(expr)
            return real(index, expr, filters, k)

        query = "ev sahibi kirayı ne kadar yükseltebilir"
        with mock.patch.object(R.Index, "_run_fts", run_fts):
            out = self.idx.search(query, limit=5)
        self.assertEqual(out["retrieval"]["keyword_match"], "some words")
        self.assertEqual(len(seen), 2)                    # all words, all words as prefixes
        self.assertNotIn(R._fts_query(query, prefix=True, join="OR"), seen)
        self.assertNotIn("lexical", out["retrieval"]["channels_used"])

    def test_lexical_mode_is_unchanged(self):
        out = self.idx.search("ev sahibi kirayı ne kadar yükseltebilir", mode="lexical", limit=5)
        self.assertEqual(out["retrieval"]["keyword_match"], "some words")
        self.assertNotIn("tr:rent", self.refs(out))


class ScanTests(Corpus):
    def setUp(self):
        super().setUp()
        for i in range(300):
            self.add("tr:extra-%d" % i, "Ek karar %d" % i, "metin %d" % i)
        self.add("tr:other-dim", "Başka boyut", "metin", dim=DIM + 1)

    def scan(self):
        return self.idx._semantic("ev sahibi kirayı ne kadar yükseltebilir", {}, 25, 50000)

    def test_every_engine_and_chunk_size_returns_the_same_ranking(self):
        reference = self.scan()
        self.assertEqual(len(reference), 25)
        self.assertEqual(reference[0], self.idx.db.execute(
            "SELECT id FROM docs WHERE ref='tr:rent'").fetchone()["id"])
        engines = [("python, map", None, lambda a, b: sum(map(operator.mul, a, b)))]
        if hasattr(math, "sumprod"):
            engines.append(("python, sumprod", None, math.sumprod))
        for name, numpy, dot in engines:
            with mock.patch.object(R, "_np", numpy), mock.patch.object(R, "_dot", dot):
                self.assertEqual(self.scan(), reference, name)
        for chunk in (1, 7, 64):
            with mock.patch.object(R, "_SCAN_CHUNK", chunk):
                self.assertEqual(self.scan(), reference, "chunk %d" % chunk)

    def test_numpy_scan_matches_the_python_scan(self):
        if R._np is None:
            self.skipTest("numpy is not installed here")
        with_numpy = self.scan()
        with mock.patch.object(R, "_np", None):
            self.assertEqual(self.scan(), with_numpy)


class ResidentTests(ScanTests):
    """SEMANTIC_RESIDENT_MB: the vectors stay in memory as float16."""

    def setUp(self):
        super().setUp()
        if R._np is None:
            self.skipTest("numpy is not installed here")
        self.addCleanup(self.idx._drop_resident)
        for i in range(5):
            self.add("tr:epdk-%d" % i, "EPDK kararı %d" % i, "metin")
        self.idx.db.execute("UPDATE docs SET subject = 'epdk' WHERE ref LIKE 'tr:epdk-%'")
        self.idx.db.commit()

    def resident(self, mb="50"):
        return mock.patch.dict(os.environ, {"SEMANTIC_RESIDENT_MB": mb})

    def test_resident_vectors_rank_like_the_scan(self):
        streamed = self.scan()
        with self.resident():
            self.assertEqual(self.scan(), streamed)
            self.assertIsNotNone(getattr(self.idx, "_resident", None))
            out = self.idx.search("ev sahibi kirayı ne kadar yükseltebilir", mode="semantic", limit=3)
            self.assertIn("resident", out["retrieval"]["scan"])

    def test_resident_vectors_respect_filters(self):
        q = "ev sahibi kirayı ne kadar yükseltebilir"
        streamed = self.idx._semantic(q, {"subject": "epdk"}, 10, 50000)
        with self.resident():
            self.assertEqual(self.idx._semantic(q, {"subject": "epdk"}, 10, 50000), streamed)
            self.assertEqual(len(streamed), 5)
            self.assertEqual(self.idx._semantic(q, {"subject": "yok"}, 10, 50000), [])

    def test_a_vector_written_by_another_connection_is_seen(self):
        q = "ev sahibi kirayı ne kadar yükseltebilir"
        with self.resident():
            before = self.idx._semantic(q, {}, 3, 50000)
            other = R.Index(self.idx.path)          # the boot-time embedder is another process
            doc_id = other.upsert({"ref": "tr:new", "title": "Yeni", "body": "metin", "subject": "rekabet"})
            vec = self.queries[q]                   # the query itself: the nearest possible vector
            other.db.execute("INSERT INTO vecs(doc_id, dim, vec, model) VALUES(?,?,?,?)",
                             (doc_id, DIM, struct.pack("<%df" % DIM, *vec), R.embeddings_model()))
            other.db.commit()
            other.db.close()
            after = self.idx._semantic(q, {}, 3, 50000)
        self.assertNotEqual(before[0], doc_id)
        self.assertEqual(after[0], doc_id)

    def test_a_budget_that_is_too_small_falls_back_to_the_scan(self):
        streamed = self.scan()
        with self.resident("0.001"):
            self.assertEqual(self.scan(), streamed)
            self.assertIsNone(getattr(self.idx, "_resident", None))


class ProbeTests(Corpus):
    def test_a_search_after_a_quiet_minute_makes_one_embedding_call(self):
        self.idx.search("ev sahibi kirayı ne kadar yükseltebilir", mode="semantic", limit=3)
        self.assertEqual(self.embed_calls, [(("ev sahibi kirayı ne kadar yükseltebilir",), "query")])

    def test_a_lexical_search_does_not_ping(self):
        self.idx.search("kira artışı", mode="semantic", limit=3)
        R._probe_cache["at"] = time.time() - 3600       # stale, last seen up
        del self.embed_calls[:]
        out = self.idx.search("kira artışı", mode="lexical", limit=3)
        self.assertEqual(self.embed_calls, [])
        self.assertEqual(out["retrieval"]["semantic"], "on")

    def test_a_recent_failure_is_not_retried_for_every_query(self):
        self.down = True
        self.idx.search("kira artışı", limit=3)
        self.idx.search("kira artışı", limit=3)
        self.assertEqual(len(self.embed_calls), 1)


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


class RedirectTests(unittest.TestCase):
    def test_a_redirect_is_not_followed_and_the_key_stays(self):
        import urllib.error
        srv, url, seen = _redirecting_server()
        try:
            with mock.patch.dict(os.environ, {"EMBEDDINGS_URL": url, "EMBEDDINGS_API_KEY": "key-abc"}):
                with self.assertRaises(urllib.error.HTTPError) as cm:
                    R._embed(["kira"])
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertEqual(cm.exception.code, 302)
        self.assertEqual(seen, [("POST", "/first", "Bearer key-abc")])


class _Backend:
    """Stands in for the embeddings endpoint: answers every request with vectors and a usage count."""

    def __init__(self, tokens=60):
        self.tokens, self.sent = tokens, []

    def open(self, req, timeout=None):
        import io
        payload = json.loads(req.data.decode("utf-8"))
        self.sent.append(payload["input"])
        body = {"data": [{"embedding": [1.0, 0.0]}] * len(payload["input"])}
        if self.tokens is not None:
            body["usage"] = {"total_tokens": self.tokens}

        class _Answer(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False
        return _Answer(json.dumps(body).encode("utf-8"))


class BudgetTests(unittest.TestCase):
    """EMBEDDINGS_DAILY_TOKENS: once today's tokens reach the cap, no embedding request leaves the process."""

    def setUp(self):
        R._budget.update(day="", tokens=0)
        R._probe_cache.update(at=0.0, ok=False, error="")
        self.backend = _Backend()
        patcher = mock.patch.object(R._OPENER, "open", self.backend.open)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(R._budget.update, day="", tokens=0)
        self.addCleanup(R._probe_cache.update, at=0.0, ok=False, error="")

    def env(self, value):
        values = {"EMBEDDINGS_URL": "http://127.0.0.1:9/v1/embeddings"}
        if value is not None:
            values["EMBEDDINGS_DAILY_TOKENS"] = value
        patcher = mock.patch.dict(os.environ, values)
        patcher.start()
        self.addCleanup(patcher.stop)
        if value is None:
            os.environ.pop("EMBEDDINGS_DAILY_TOKENS", None)

    def test_the_request_after_the_cap_is_not_sent(self):
        self.env("100")
        R._embed(["kira"], input_type="query")                  # 60 of 100
        R._embed(["aday"] * 3, input_type="document")           # 120: the request that crosses is answered
        with self.assertRaises(R.EmbeddingBudgetSpent):
            R._embed(["kira artışı"], input_type="query")
        with self.assertRaises(R.EmbeddingBudgetSpent):
            R._embed(["ping"])
        self.assertEqual(len(self.backend.sent), 2, "nothing is sent once the budget is spent")

    def test_without_a_cap_nothing_is_refused(self):
        for value in (None, "", "0"):
            with self.subTest(value=value):
                self.env(value)
                for _ in range(5):
                    R._embed(["kira"], input_type="query")
        self.assertEqual(len(self.backend.sent), 15)

    def test_an_unreadable_cap_keeps_embeddings_off_and_says_why(self):
        for value in ("100k", "-5", "1e6"):
            with self.subTest(value=value):
                self.env(value)
                with self.assertRaisesRegex(R.EmbeddingBudgetSpent, "not a whole number"):
                    R._embed(["kira"], input_type="query")
                status = R.embeddings_status()
                self.assertEqual(status["semantic"], "off")
                self.assertIn("not a whole number", status["reason"])
        self.assertEqual(self.backend.sent, [])

    def test_a_spent_day_degrades_search_and_says_so(self):
        self.env("50")
        self.assertIsNotNone(R._query_vector("kira"))            # 60 tokens: today is spent
        self.assertIsNone(R._query_vector("kira artışı"), "the query falls back to keywords")
        status = R.embeddings_status()
        self.assertEqual(status["semantic"], "off")
        self.assertIn("budget is spent", status["reason"])
        self.assertIn("keyword matches", status["reason"])
        out = R.semantic_rerank("kira", [{"title": "Kira tespiti"}, {"title": "İşe iade"}], fields=("title",))
        self.assertEqual(out["method"], "lexical")
        self.assertIn("budget is spent", out["note"])
        self.assertEqual(len(self.backend.sent), 1)

    def test_the_count_starts_again_on_a_new_turkiye_day(self):
        self.env("50")
        R._embed(["kira"], input_type="query")
        with self.assertRaises(R.EmbeddingBudgetSpent):
            R._embed(["kira"], input_type="query")
        R._budget["day"] = "2000-01-01"                           # the day turned since the last request
        R._embed(["kira"], input_type="query")
        self.assertEqual(len(self.backend.sent), 2)

    def test_a_provider_without_usage_is_counted_by_length(self):
        self.backend.tokens = None
        self.env("1000")
        R._embed(["x" * 40, "y" * 40], input_type="document")
        self.assertEqual(R._budget["tokens"], 80 // 4 + 2)


class QueryMaskTests(unittest.TestCase):
    """A query leaves the machine with personal identifiers masked; documents and legal references are untouched."""

    KISISEL = ("Müvekkil 12345678950 numaralı, tel 0532 123 45 67, e-posta ali.veli@ornek.com.tr, "
               "IBAN TR33 0006 1005 1978 6457 8413 26: kira artışı davası")

    def setUp(self):
        R._budget.update(day="", tokens=0)
        R._probe_cache.update(at=0.0, ok=False, error="")
        self.backend = _Backend()
        for patcher in (mock.patch.object(R._OPENER, "open", self.backend.open),
                        mock.patch.dict(os.environ, {"EMBEDDINGS_URL": "http://127.0.0.1:9/v1/embeddings"})):
            patcher.start()
            self.addCleanup(patcher.stop)
        os.environ.pop("EMBEDDINGS_DAILY_TOKENS", None)
        self.addCleanup(R._budget.update, day="", tokens=0)
        self.addCleanup(R._probe_cache.update, at=0.0, ok=False, error="")

    def test_a_query_is_sent_with_identifiers_masked(self):
        R._query_vector(self.KISISEL)
        (gonderilen,), = self.backend.sent
        for iz in ("12345678950", "0532", "45 67", "ali.veli", "ornek.com", "TR33", "8413"):
            self.assertNotIn(iz, gonderilen)
        self.assertEqual(gonderilen.count(R.QUERY_MASK), 4)
        self.assertTrue(gonderilen.endswith(": kira artışı davası"), "the legal question itself is sent as written")

    def test_documents_are_not_masked(self):
        R._embed([self.KISISEL], input_type="document")
        self.assertEqual(self.backend.sent, [[self.KISISEL]])

    def test_legal_references_are_not_masked(self):
        for metin in ("Yargıtay 9. HD 2023/12345 E., 2024/6789 K.", "6098 sayılı TBK m. 344", "RG 31.12.2024 sayı 32769",
                      "1.250.000 TL alacak", "12.345.678,90 TL", "karar tarihi 01.02.2024", "AYM 2019/12345 başvuru",
                      "4857 sayılı İş Kanunu 17. madde", "2024 yılında 123 dosya", "Danıştay 10. Daire E: 2016/1234"):
            self.assertEqual(R.query_text(metin), metin)

    def test_identifiers_are_masked_before_the_cut(self):
        gonderilen = R.query_text("a" * (R.QUERY_EMBED_CHARS - 5) + " 12345678950")
        self.assertEqual(len(gonderilen), R.QUERY_EMBED_CHARS)
        self.assertNotIn("1234", gonderilen, "a number at the cut is not left half-sent")


class CopyTests(unittest.TestCase):
    def test_every_backend_vendors_the_same_retrieval_module(self):
        def text(path):
            with open(path, "rb") as fh:
                return fh.read().replace(b"\r\n", b"\n")
        canonical = text(CANONICAL)
        for directory in COPIES:
            self.assertEqual(text(os.path.join(ROOT, directory, "retrieval.py")), canonical, directory)


if __name__ == "__main__":
    unittest.main()
