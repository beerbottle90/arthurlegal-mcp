# ch-fedlex-mcp

Swiss federal legislation from [Fedlex](https://www.fedlex.admin.ch), the Federal Chancellery's publication
platform, through its public SPARQL endpoint (`https://fedlex.data.admin.ch/sparqlendpoint`). Standard library
only, no index, no key, no account.

    python server.py                                 # stdio
    python server.py --transport http --port 8072    # http://127.0.0.1:8072/mcp

In the hosted endpoint the tools are `ch_search_laws` and `ch_get_law`.

## Tools

| Tool | Does |
|---|---|
| `search_laws(query, language, in_force_only, limit)` | Words in the title, a short title (`DSG`, `OR`) or an SR number (`235.1`). Each hit carries its SR number, ELI, title, short title, enforcement status and the official page. An exact SR number or short title comes first, then a short title word, then title matches; within each, the shortest SR number first, so an act comes before its ordinances. |
| `get_law(sr_number or eli, language)` | One act: titles in German, French, Italian, Romansh and English, enforcement status, date of the act, entry into force, the version in force today with its link, the five previous versions, the versions already published for a later date, the basic act (the first publication in the Official Compilation) and a citation. |

`language` is `de` (default), `fr`, `it`, `rm` or `en`. English is not an official language of the Confederation;
an English answer carries a note saying so.

## What it does not do

- **No text.** The act's text files sit under `/filestore/`, which robots.txt closes; the answer says so in Turkish,
  Azerbaijani and English (`metin_notu`) and gives the official link to the version in force today.
- **No court decisions.** Federal Supreme Court decisions are a separate source whose reuse terms were not confirmed
  in T090.
- **No cantonal law.**

## Source limit

Every call is one SPARQL POST through the shared source limit (`arthur-tr-hukuk-mcp/sinir.py`): at least two
seconds between requests to the host, at most 500 requests a day, `Retry-After` obeyed, and the source stops for
five minutes after three failures in a row. When the limit or the source stops a call, the answer carries the
`UYARI` line with the official address (`uyari`, and `uyari_diller` in TR, AZ, EN) instead of a guess.

## Tests

    python -m unittest discover -s tests -v      # no network: answers recorded on 2026-12-07
    python duman.py                              # live: one search and one get (Datenschutz, SR 220)
    python duman.py --kaydet                     # live, and rewrite tests/fixtures
