#!/usr/bin/env python3
"""Live smoke test: one search and one get per source (Federal Register, eCFR), through the source limit.

    python duman.py                 # prints a short verdict per call; exit 0 when all four answered
    python duman.py --kaydet DIR    # also writes each raw answer to DIR (fixtures for tests/)
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import urllib.request  # noqa: E402

from usfed import UsClient  # noqa: E402

ADLAR = ("fr_search.json", "fr_document.json", "ecfr_search.json", "ecfr_versions.json")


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

    c = UsClient(opener=opener)
    ok = True
    s = c.search_federal_register("privacy act exemptions", "rule", "", "", 3)
    top = s["results"][0] if s["results"] else {}
    print("FR ARAMA", s["total"], top.get("document_number"), top.get("citation"), top.get("type"))
    ok &= bool(top.get("citation")) and top.get("type") == "Rule"
    g = c.get_federal_register_document("2026-23762")
    print("FR GETIR", g.get("found"), g.get("citation"), g.get("publication_date"), g.get("cfr_references"))
    ok &= g.get("citation") == "91 FR 75462"
    e = c.search_cfr("truth in lending", 12, 3)
    top = e["results"][0] if e["results"] else {}
    print("eCFR ARAMA", e["total"], top.get("citation"), top.get("heading"), top.get("url"))
    ok &= str(top.get("citation", "")).startswith("12 CFR")
    h = c.cfr_history(12, "1026.1")
    print("eCFR SURUM", h.get("found"), h.get("citation"), h.get("latest_amendment_date"), h.get("version_count"))
    ok &= bool(h.get("found")) and h.get("version_count", 0) >= 1
    if args.kaydet:
        os.makedirs(args.kaydet, exist_ok=True)
        for ad, raw in zip(ADLAR, kayit):
            with open(os.path.join(args.kaydet, ad), "wb") as fh:
                fh.write(raw)
    print("TAMAM" if ok else "HATA")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
