# it-normattiva-mcp

Italian law from Normattiva (Istituto Poligrafico e Zecca dello Stato), the Normattiva Open Data API, CC BY 4.0.
Stdlib only.

| Tool | Source | What |
|---|---|---|
| `search_articles` | local article index (below) | the articles of the codes that match an Italian legal phrase: URN, citation, heading (rubrica), code, snippet, collection date |
| `search_acts` | live, `ricerca/semplice` | acts by words, year and type; Normattiva's own order is by date, not by relevance |
| `get_article` | live, `atto/dettaglio-atto-urn` | one article by URN (or act type, date, number, article): in force today, on a date (`!vig=`), or as first published (`@originale`); the index text with its collection date and the UYARI line when the live read fails |

The gateway serves them as `it_search_articles`, `it_search_acts`, `it_get_article`.

## The article index (T101)

Normattiva's search answers in date order, so a question rarely reaches the right article. The index matches the
question to an article; the text itself is read live by URN.

**What is indexed.** 18,767 articles on 09.12.2026, 17,020 of them in force (repealed ones stay so a later change can be compared):

* the official "Codici" collection (`collections/download/collection-preconfezionata?nome=Codici&formato=AKN&formatoRichiesta=V`):
  40 codes, current versions, Akoma Ntoso, about 10 MB compressed;
* L. 300/1970, L. 392/1978 and D.lgs. 23/2015 from the asynchronous custom collection flow (`ricerca-asincrona`);
* the Costituzione article by article from `atto/dettaglio-atto-urn`, since its collection export comes back empty
  (139 requests, read again every 90 days).

Not indexed: the Costituzione's transitional provisions; annex articles numbered like "Allegato I.1" (their URN
cannot be verified); EU regulations such as the GDPR (the `eu_` tools serve them, and the search result says so).

**URNs.** A code sits in an annex of the decree that approves it, so the article URN carries the annex number:
`urn:nir:stato:regio.decreto:1942-03-16;262:2~art2043` is Codice civile art. 2043 (annex 1 is the preleggi).
`get_article` adds the annex when the code has one annex of articles, and answers `ANNEX_REQUIRED` with the
candidates when there are more, without a request.

**Search.** SQLite FTS5 over citation, heading and text, accents folded, heading weighted; strict first (all words,
all word stems, then any stem; `match` says which), then the top 200 are re-ranked by how many of the question's
words the heading and the text cover.

**Size (measured 09.12.2026 on a workstation).** Update files 5.6 MB compressed; `data/index.db` 61 MB; the boot
build takes about 3 s and peaks near 100 MB in its own process; the backend holds about 25 MB after start and
37 MB after five searches (SQLite reads the file, nothing is loaded whole); a search takes 50 to 120 ms.

### How the index reaches the server

The server never downloads a collection. `it_koleksiyon.py` runs on a workstation or a GitHub runner and writes
update files in the shared format (`indeks_ek.py`):

    python it_koleksiyon.py isle --zip codici.zip --zip l300.zip --zip l392.zip --zip dlgs23.zip --cikti out/it-normattiva-mcp/ek --tarih 2026-12-09 --costituzione
    python it_koleksiyon.py yenile --ek-klasor veri/it-normattiva-mcp/ek --klasor indir --cikti out/it-normattiva-mcp/ek [--kuru]

The update files live on the `veri/ek` branch (`it-normattiva-mcp/ek/`). At boot `start.sh` builds
`data/index.db` from them (`python it_dizin.py build --ek ek --target data/index.db`, a few seconds) after the
Turkish and other indexes; until then `search_articles` answers `INDEX_NOT_READY` with the UYARI line.

**Refresh.** The `italya` job of `.github/workflows/kurum-taramasi.yml` (Monday and Thursday, with the other
sources) reads the collection list; only when the "Codici" collection is newer than the published one does it
download it, then it rebuilds the three custom collections, compares article by article and writes only new,
changed and removed articles. Off master, and on a manual run with `kuru`, it reads and reports without writing.
The server warns (TR, AZ, EN) when the index is older than 10 days: two refresh periods plus margin.

**Limits.** Every request goes through the shared gate (`arthur-tr-hukuk-mcp/sinir.py`: 2 s apart, one at a
time, a daily cap, Retry-After, a pause after repeated errors) with the product User-Agent. A 403, a 429 or a 409
protection page stops the run at once; nothing is retried. Downloads go only to `api.normattiva.it` and its own
file download path. Archives are read in memory with caps on size, member count and ratio; XML with a DOCTYPE or
an entity is refused.

## Tests

    python -m unittest discover -s tests

Offline: recorded answers of 07.12.2026 and 09.12.2026 (`tests/fixtures`) and a small synthetic Akoma Ntoso
collection.
