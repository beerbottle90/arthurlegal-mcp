#!/usr/bin/env python3
"""Live smoke test: one search and one get against Fedlex, through the source limit (at least 2 s apart).

    python duman.py                 # prints a short verdict per call; exit 0 when both answered
    python duman.py --kaydet DIR    # also writes each raw SPARQL answer to DIR (fixtures for tests/)
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import urllib.request  # noqa: E402

from fedlex import FedlexClient  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kaydet", default="")
    args = ap.parse_args()
    kayit = []

    def opener(req, timeout=None):
        resp = urllib.request.urlopen(req, timeout=timeout)
        raw = resp.read()
        kayit.append(raw)

        class _R:
            status = resp.status

            def read(self, n=-1):
                return raw

            def __enter__(self):
                return self

            def __exit__(self, *e):
                return False
        return _R()

    c = FedlexClient(opener=opener)
    ok = True
    s = c.search_laws("Datenschutz", "de", True, 5)
    top = s["results"][0] if s["results"] else {}
    print("ARAMA", s["returned"], top.get("sr_number"), top.get("short_title"), top.get("url"))
    ok &= top.get("sr_number") == "235.1"
    g = c.get_law(sr_number="220")
    print("GETIR", g.get("found"), g.get("sr_number"), g.get("short_title"), g.get("status"),
          (g.get("current_version") or {}).get("date"), [v["date"] for v in g.get("upcoming_versions", [])])
    ok &= bool(g.get("found")) and g.get("short_title") == "OR"
    if args.kaydet:
        os.makedirs(args.kaydet, exist_ok=True)
        for ad, raw in zip(("search_datenschutz.json", "get_220.json"), kayit):
            with open(os.path.join(args.kaydet, ad), "wb") as fh:
                fh.write(raw)
    print("TAMAM" if ok else "HATA")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
