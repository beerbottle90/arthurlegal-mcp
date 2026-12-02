#!/usr/bin/env python3
"""Side by side: live BOE search against the local index, on the measured Spanish questions.

The index retires only when live is at least as good (T041). Each question in
olcum_sorulari.json names the act a lawyer expects first; `--dogrula` first reads
every expected act's official title from the BOE, so a wrong id fails the run
instead of skewing it.

    python yan_yana.py --index PATH/es-boe-mcp.db [--dogrula] [--json OUT]

Polite: one request at a time, a second apart (about 2 requests a question).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import live_search  # noqa: E402
from boe import UA, BoeClient  # noqa: E402


def _fetch(url: str):
    time.sleep(1.0)
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=45) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _rank(refs, want):
    return refs.index(want) + 1 if want in refs else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", required=True)
    ap.add_argument("--dogrula", action="store_true")
    ap.add_argument("--json")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    sorular = json.load(open(os.path.join(HERE, "olcum_sorulari.json"), encoding="utf-8"))["sorular"]
    if a.dogrula:
        client = BoeClient()
        for s in sorular:
            time.sleep(1.0)
            title = client.get_act(s["beklenen"]).get("title", "")
            ok = s["baslik_icerir"].lower() in title.lower()
            print("%-18s %s %s" % (s["beklenen"], "ok " if ok else "YANLIS", title[:90]))
            if not ok:
                return 2
    os.environ["INDEX_PATH"] = a.index
    from retrieval import Index
    idx = Index(a.index)
    rows, live_score, index_score = [], [], []
    for s in sorular:
        live = [r["ref"] for r in live_search.search(_fetch, s["sorgu"], limit=10)["results"]]
        local = [r.get("ref") for r in idx.search(s["sorgu"], mode="hybrid", limit=10).get("results", [])]
        rl, ri = _rank(live, s["beklenen"]), _rank(local, s["beklenen"])
        live_score.append(rl)
        index_score.append(ri)
        rows.append({"sorgu": s["sorgu"], "grup": s.get("grup", "ayar"), "beklenen": s["beklenen"], "canli_sira": rl, "indeks_sira": ri})
        print("%-42s canli %-4s indeks %-4s" % (s["sorgu"][:42], rl or "-", ri or "-"))

    def summary(ranks):
        n = len(ranks)
        return {"ilk_1": sum(1 for r in ranks if r == 1), "ilk_5": sum(1 for r in ranks if r and r <= 5),
                "ilk_10": sum(1 for r in ranks if r), "mrr": round(sum(1.0 / r for r in ranks if r) / n, 3), "n": n}
    gruplar = {}
    for g in sorted({s.get("grup", "ayar") for s in sorular}):
        sec = [i for i, s in enumerate(sorular) if s.get("grup", "ayar") == g]
        gruplar[g] = {"canli": summary([live_score[i] for i in sec]), "indeks": summary([index_score[i] for i in sec])}
    out = {"canli": summary(live_score), "indeks": summary(index_score), "gruplar": gruplar, "sorular": rows,
           "tarih": time.strftime("%Y-%m-%d"), "indeks_dosyasi": os.path.basename(a.index)}
    print(json.dumps({"canli": out["canli"], "indeks": out["indeks"], "gruplar": gruplar}, ensure_ascii=False))
    if a.json:
        json.dump(out, open(a.json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
