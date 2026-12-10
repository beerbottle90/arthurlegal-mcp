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
cannot be verified); EU regulations such as the GDPR (their text is on EUR-Lex; the gateway has no EU tool since T105, and the search result says so).

**URNs.** A code sits in an annex of the decree that approves it, so the article URN carries the annex number:
`urn:nir:stato:regio.decreto:1942-03-16;262:2~art2043` is Codice civile art. 2043 (annex 1 is the preleggi).
`get_article` adds the annex when the code has one annex of articles, and answers `ANNEX_REQUIRED` with the
candidates when there are more, without a request.

**Search.** SQLite FTS5 over citation, heading and text, accents folded, heading weighted; strict first (all words,
all word stems, then any stem; `match` says which). T102: the candidates of the three rungs (up to 200 each) are
re-ranked together by the weighted share of the question's stems the article covers and by how well its heading fits
the question (an F score that weighs the heading's precision over its coverage, so 'Diritto di recesso' beats a long
heading naming more words). A stem weighs more the rarer it is in the index ('risarcimento del danno causato da
animali' is about animals: c.c. art. 2052). 'non scaduto' is searched as the phrase. A question is read up to 40
words (T101 cut it at 16) and the search box takes 600 characters.

**Headings and repealed acts (T102 G3, G4).** Annex docs carry the heading inline, in brackets, in amendment
markers, over two lines or as a plain line; the parser reads each form (tests name them). In force rows without a
heading fell from 2205 to 521: the Costituzione (139), the Disposizioni di attuazione del c.c. (272) and the
c.p.p. implementing rules (33) have none in the source. A row whose text is the uppercase repeal note
('PROVVEDIMENTO ABROGATO DAL D.LGS. 31 MARZO 2023, N. 36': all of D.lgs. 50/2016 and 163/2006) is `abrogato` and
out of search.

**Weak matches and EU rules (T101 QA F2).** Each result carries `match_quality`. A hit is `weak` when the question's
words only occur somewhere in the article: 'violazione dei dati personali notifica al Garante' finds all five words
in the Codice della strada art. 201 (notifying traffic fines). It is `strong` when its heading names half of the
question's stems (two at least) or three of them, when half of the question's consecutive stem pairs stand within three words of
each other, or when the act's name carries a stem and one pair stands together. T102 r2: never strong when the article covers under 75% of the
question's weight; a heading of two stems needs the question's rarest one (or every heading word in the question); the
pair rule needs two pairs; the heading and the text are not read as neighbours. When the first result is weak a
note (TR, AZ, EN, code `ZAYIF_ESLESME`) names the question and the article and asks to compare the article's
heading and text with the question before citing it (a caution, not a verdict: T101 QA F5). When the
question's rule is an EU regulation outside the index (personal data: Reg. (UE) 2016/679, breach notice art. 33
and 34; artificial intelligence: Reg. (UE) 2024/1689) a note (code `AB_TUZUGU`) names the regulation and its CELEX
with its EUR-Lex link. When it is a law outside the index (IVA: D.P.R. 633/1972; administrative procedure:
L. 241/1990; liability of entities: D.lgs. 231/2001; fixed term and part time work: D.lgs. 81/2015) a note (code
`DIZIN_DISI_KANUN`) names the law and the `it_get_article` call for it. A strong match is no guarantee the article
answers the question; the tool description says so in TR, AZ and EN and asks to search in the source's own terms.

**Size (measured 09.12.2026 on a workstation).** Update files 5.6 MB compressed; `data/index.db` 61 MB; the boot
build takes about 3 s and peaks near 100 MB in its own process; the backend holds about 25 MB after start and
37 MB after five searches (SQLite reads the file, nothing is loaded whole); a search takes 50 to 120 ms. T102
(10.12.2026): 61.5 MB; a search takes 100 to 270 ms (the wider candidate pool and the stem weights).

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
time, a daily cap, Retry-After, a pause after repeated errors) with the product User-Agent. A 403, a 409 or a 429
stops the run at once; nothing is retried. A body counts as a protection page only when it is neither JSON nor a
zip archive and is HTML or carries the block phrase: statute text quoting 'sistemi di protezione civile' (Codice
della protezione civile art. 11) inside an ordinary JSON answer is data (T101 QA F1). An error status (500, 503)
with an HTML page is an outage, not a refusal, unless the page carries the block phrase. Downloads go only to `api.normattiva.it` and its own
file download path. Archives are read in memory with caps on size, member count and ratio; XML with a DOCTYPE or
an entity is refused.

## Tests

    python -m unittest discover -s tests

Offline: recorded answers of 07.12.2026 and 09.12.2026 (`tests/fixtures`) and a small synthetic Akoma Ntoso
collection.
