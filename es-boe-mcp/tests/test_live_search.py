"""Live BOE search: query building and ranking, offline.

The items are copied from real BOE answers of 2026-12-01 (legislacion-consolidada,
Accept: application/json), trimmed to the fields the ranking reads.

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

import live_search  # noqa: E402


def item(ident, titulo, rango, fecha, agotada="N"):
    return {"identificador": ident, "titulo": titulo, "rango": {"codigo": "", "texto": rango},
            "fecha_disposicion": fecha, "fecha_publicacion": fecha, "vigencia_agotada": agotada,
            "url_html_consolidada": "https://www.boe.es/buscar/act.php?id=%s" % ident}


TITLE_POOL = [  # 'titulo:sociedades and titulo:de and titulo:capital' as BOE ordered it
    item("BOE-A-2021-5773", "Ley 5/2021, de 12 de abril, por la que se modifica el texto refundido de la Ley de "
         "Sociedades de Capital, aprobado por el Real Decreto Legislativo 1/2010, de 2 de julio, y otras normas "
         "financieras, en lo que respecta al fomento de la implicación a largo plazo de los accionistas en las "
         "sociedades cotizadas.", "Ley", "20210412"),
    item("BOE-A-2019-3422", "Resolución de 5 de marzo de 2019, del Instituto de Contabilidad y Auditoría de Cuentas, "
         "por la que se desarrollan los criterios de presentación de los instrumentos financieros y otros aspectos "
         "contables relacionados con la regulación mercantil de las sociedades de capital.", "Resolución", "20190305"),
    item("BOE-A-2010-10544", "Real Decreto Legislativo 1/2010, de 2 de julio, por el que se aprueba el texto "
         "refundido de la Ley de Sociedades de Capital.", "Real Decreto Legislativo", "20100702"),
]
TEXT_POOL = [item("BOE-A-2000-323", "Ley 1/2000, de 7 de enero, de Enjuiciamiento Civil.", "Ley", "20000107")]


class Fetch:
    def __init__(self, by_prefix):
        self.by_prefix = by_prefix
        self.urls = []

    def __call__(self, url):
        self.urls.append(url)
        q = json.loads(urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["query"][0])
        qs = q["query"]["query_string"]["query"]
        for prefix, items in self.by_prefix.items():
            if qs.startswith(prefix):
                return {"status": {"code": "200", "text": "ok"}, "data": items}
        return {"status": {"code": "200", "text": "ok"}, "data": []}


class Queries(unittest.TestCase):
    def test_build(self):
        qs = live_search.build_queries("sociedades de capital")
        self.assertEqual(qs, ["titulo:sociedades and titulo:capital", 'texto:"sociedades de capital"'])

    def test_number_and_in_force(self):
        qs = live_search.build_queries("Ley 40/2015", only_in_force=True)
        self.assertEqual(qs[0], 'numero_oficial:"40/2015" and vigencia_agotada:N')
        self.assertEqual(len(qs), 1)          # 'Ley' alone is not a title word worth a query

    def test_operators_are_stripped(self):
        qs = live_search.build_queries('fianza" or titulo:(x)')
        for q in qs:
            self.assertNotIn("(", q)
            self.assertEqual(q.count('"'), 2 if q.startswith("texto:") else 0)

    def test_date_range_goes_upstream(self):
        url = live_search._url("titulo:competencia", 5, "2007-01-01", "2007-12-31")
        q = json.loads(urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["query"][0])
        self.assertEqual(q["query"]["range"], {"fecha_disposicion": {"gte": "20070101", "lte": "20071231"}})


class Ranking(unittest.TestCase):
    def test_named_act_first_text_hits_last(self):
        fetch = Fetch({"titulo:": TITLE_POOL, "texto:": TEXT_POOL + TITLE_POOL[:1]})
        out = live_search.search(fetch, "sociedades de capital", limit=10)
        refs = [r["ref"] for r in out["results"]]
        self.assertEqual(refs[0], "BOE-A-2010-10544")
        self.assertEqual(refs[-1], "BOE-A-2000-323")
        self.assertEqual(out["results"][-1]["matched_in"], "text")
        self.assertEqual(len(fetch.urls), 2)
        self.assertEqual(out["source"], "live")
        self.assertTrue(out["results"][0]["citation"].endswith("(BOE-A-2010-10544)"))

    def test_spent_status_carried(self):
        fetch = Fetch({"titulo:": [item("BOE-A-1999-1", "Ley de prueba derogada.", "Ley", "19990101", "S")]})
        out = live_search.search(fetch, "prueba", limit=5)
        self.assertEqual(out["results"][0]["status"], "vigencia agotada")


class ServerSwitch(unittest.TestCase):
    def test_default_is_live_and_failure_warns(self):
        import server
        old = server._live_fetch
        try:
            server._live_fetch = Fetch({"titulo:": TITLE_POOL})
            out = server._t_search({"query": "sociedades de capital"})
            self.assertEqual(out["source"], "live")
            self.assertEqual(out["results"][0]["ref"], "BOE-A-2010-10544")

            def boom(url):
                raise OSError("unreachable")
            server._live_fetch = boom
            out = server._t_search({"query": "sociedades de capital"})
            self.assertTrue(out["warning"].startswith("UYARI: veri çekilemedi, teyidiniz gerekli: https://www.boe.es/"))
        finally:
            server._live_fetch = old


if __name__ == "__main__":
    unittest.main()
