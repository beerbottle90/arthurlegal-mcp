#!/usr/bin/env python3
"""Live smoke test: one real question per source (search, then the full text of the hit), through the source limit.

    python duman.py                 # prints a short verdict per call; exit 0 when every check passed
    python duman.py --kaydet DIR    # also writes each raw answer to DIR with index.json (fixtures for tests/)

S1 Federal Register: is the FTC non-compete rule in force (2024-09171 and 2026-02866 that removed it).
S2 CFR: the late payment fee safe harbor for credit cards (12 CFR 1026.52).
S3 United States Code: damages against a state official for a constitutional violation (42 U.S.C. 1983).
The US Code search needs the key in GOVINFO_API_KEY; without it S3 is reported as skipped, not passed.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import usfed  # noqa: E402
from usfed import UsClient  # noqa: E402

S1 = "non-compete clause rule"
S2 = "credit card late payment fee safe harbor"
S3 = "civil action deprivation of rights under color of state law"


def _ad(method: str, url: str, data: bytes) -> str:
    h = hashlib.sha256(("%s %s %s" % (method, url, (data or b"").decode("utf-8", "replace"))).encode()).hexdigest()
    return h[:16] + ".bin"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kaydet", default="")
    args = ap.parse_args()
    index = {}

    def opener(req, timeout=None):
        method, url, data = req.get_method(), req.full_url, req.data
        anahtar = "%s %s" % (method, url) + ((" " + data.decode("utf-8")) if data else "")
        try:
            resp = usfed._OPENER.open(req, timeout=timeout)
            raw, status, ctype, konum = resp.read(), resp.status, resp.headers.get("Content-Type"), None
        except urllib.error.HTTPError as exc:
            raw, status = exc.read(), exc.code
            ctype, konum = exc.headers.get("Content-Type"), exc.headers.get("Location")
            if args.kaydet:
                index[anahtar] = {"status": status, "location": konum, "content_type": ctype,
                                  "file": _ad(method, url, data)}
                _yaz(index[anahtar]["file"], raw)
            raise urllib.error.HTTPError(url, status, exc.msg, exc.headers, io.BytesIO(raw)) from None
        if args.kaydet:
            index[anahtar] = {"status": status, "location": None, "content_type": ctype, "file": _ad(method, url, data)}
            _yaz(index[anahtar]["file"], raw)

        class _R:
            def __init__(self):
                self.status = status
                self.headers = {"Content-Type": ctype or ""}

            def read(self, n=-1):
                return raw

            def __enter__(self):
                return self

            def __exit__(self, *e):
                return False
        return _R()

    def _yaz(ad, raw):
        os.makedirs(args.kaydet, exist_ok=True)
        with open(os.path.join(args.kaydet, ad), "wb") as fh:
            fh.write(raw)

    c = UsClient(opener=opener)
    sonuc = {}

    def sira(results, alan, deger):
        return next((i + 1 for i, r in enumerate(results) if str(r.get(alan)) == deger), None)

    s1 = c.search_federal_register(S1, limit=5)
    r1 = [sira(s1["results"], "document_number", d) for d in ("2026-02866", "2024-09171")]
    print("S1 FR ARAMA", s1.get("total"), [r.get("document_number") for r in s1["results"]], "sira", r1)
    sonuc["S1"] = any(r and r <= 3 for r in r1)
    g1 = c.get_federal_register_document("2026-02866")
    print("S1 FR METIN", g1.get("citation"), g1.get("total_chars"), (g1.get("text") or "")[:70].replace("\n", " "))
    sonuc["S1 metin"] = bool(g1.get("text")) and g1.get("total_chars", 0) > 20000

    g0 = c.get_federal_register_document("2025-24127")
    print("FR 2025-24127", g0.get("citation"), g0.get("total_chars"), g0.get("text_source"))
    sonuc["FR 2025-24127"] = bool(g0.get("text")) and 10000 < g0.get("total_chars", 0) < 40000

    s2 = c.search_cfr(S2, limit=5)
    r2 = sira(s2["results"], "citation", "12 CFR 1026.52")
    print("S2 eCFR ARAMA", s2.get("total"), [r.get("citation") for r in s2["results"]], "sira", r2)
    sonuc["S2"] = bool(r2 and r2 <= 3)
    g2 = c.get_cfr_section(12, "1026.52")
    print("S2 eCFR METIN", g2.get("citation"), g2.get("text_date"), g2.get("total_chars"), g2.get("heading"))
    sonuc["S2 metin"] = bool(g2.get("text")) and str(g2.get("heading", "")).startswith("§ 1026.52")
    h2 = c.cfr_history(12, "1026.52")
    eski = next((v["date"] for v in h2.get("versions", []) if v["date"] and v["date"] < "2024-01-01"), None)
    print("S2 SURUMLER", h2.get("version_count"), [v["date"] for v in h2.get("versions", [])][:6], "eski", eski)
    if eski:
        g2e = c.get_cfr_section(12, "1026.52", date=eski)
        print("S2 eCFR METIN (%s)" % eski, g2e.get("text_date"), g2e.get("total_chars"), g2e.get("url"))
        sonuc["S2 tarihli"] = bool(g2e.get("text")) and g2e.get("text_date") == eski

    if os.environ.get(usfed.GOVINFO_KEY_ENV, "").strip():
        s3 = c.search_uscode(S3, limit=5)
        r3 = sira(s3["results"], "citation", "42 U.S.C. 1983")
        print("S3 USC ARAMA", s3.get("total"), [r.get("citation") for r in s3["results"]], "sira", r3)
        sonuc["S3"] = bool(r3 and r3 <= 3)
    else:
        print("S3 USC ARAMA atlandı: %s yok" % usfed.GOVINFO_KEY_ENV)
    g3 = c.get_uscode_section(42, "1983")
    print("S3 USC METIN", g3.get("citation"), g3.get("edition"), g3.get("current_through"), g3.get("total_chars"),
          g3.get("heading"))
    sonuc["S3 metin"] = bool(g3.get("text")) and "under color of any statute" in g3.get("text", "")
    y3 = c.get_uscode_section(42, "99999")
    print("USC YOK", y3.get("found"), y3.get("note"))
    sonuc["USC yok"] = y3.get("found") is False

    if args.kaydet:
        with open(os.path.join(args.kaydet, "index.json"), "w", encoding="utf-8") as fh:
            json.dump(index, fh, ensure_ascii=False, indent=1, sort_keys=True)
    print(json.dumps(sonuc, ensure_ascii=False))
    ok = all(sonuc.values())
    print("TAMAM" if ok else "HATA")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
