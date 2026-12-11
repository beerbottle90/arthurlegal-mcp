"""crawl.py stops a year when a page brings nothing new (Finlex ignores ?page=N since late 2026).

    python -m unittest discover -s tests -p "test_crawl_pages.py"
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import crawl  # noqa: E402
from retrieval import Index  # noqa: E402


def _doc(n: int) -> dict:
    return {"expression_uri": "akn/fi/act/statute-consolidated/2025/%d/fin@" % n, "title": "Laki %d" % n,
            "text": "teksti", "url": "https://finlex.fi/%d" % n, "language": "fin", "issued": "2025-01-01",
            "citation": "%d/2025" % n, "eli": None, "year": 2025, "number": str(n)}


class FakeClient:
    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def list_year(self, act_type, year, page=1):
        self.calls.append(page)
        return {"results": self.pages(page)}


class RepeatedPagesTest(unittest.TestCase):
    def _crawl(self, pages):
        client = FakeClient(pages)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(crawl, "FinlexClient", return_value=client):
            idx = Index(os.path.join(d, "i.db"))
            crawl.crawl(idx, "statute-consolidated", 2025, 2025, max_pages=250, pause=0)
            refs = [r[0] for r in idx.db.execute("SELECT ref FROM docs ORDER BY ref")]
            idx.db.close()
        return client.calls, refs

    def test_a_page_that_repeats_stops_the_year(self) -> None:
        calls, refs = self._crawl(lambda page: [_doc(1), _doc(2)])
        self.assertEqual(calls, [1, 2])
        self.assertEqual(len(refs), 2)

    def test_real_paging_still_walks_to_the_empty_page(self) -> None:
        calls, refs = self._crawl(lambda page: [_doc(2 * page), _doc(2 * page + 1)] if page <= 3 else [])
        self.assertEqual(calls, [1, 2, 3, 4])
        self.assertEqual(len(refs), 6)


if __name__ == "__main__":
    unittest.main()
