# us-federal-mcp

United States federal regulation from two official APIs, the [Federal Register](https://www.federalregister.gov)
(`https://www.federalregister.gov/api/v1`) and the [eCFR](https://www.ecfr.gov) (`https://www.ecfr.gov/api`),
both run for the Office of the Federal Register. Standard library only, no index, no key, no account.

    python server.py                                 # stdio
    python server.py --transport http --port 8073    # http://127.0.0.1:8073/mcp

In the hosted endpoint the tools are `us_search_federal_register`, `us_get_federal_register_document`,
`us_search_cfr` and `us_cfr_section_history`.

## Tools

| Tool | Does |
|---|---|
| `search_federal_register(query, document_type, date_from, date_to, limit)` | Rules, proposed rules, notices and presidential documents, most relevant first, with the FR citation (`91 FR 75462`), document number, type, publication and effective dates, agencies, abstract, the CFR parts touched, the document page and the govinfo PDF. |
| `get_federal_register_document(document_number)` | One document by number (`2026-23762`): the same fields plus action, comment deadline, docket and RIN, and a full citation. |
| `search_cfr(query, title, limit)` | Sections of the Code of Federal Regulations as amended: citation (`12 CFR 1026.1`), section and part headings, agency, a short excerpt and the eCFR link. |
| `cfr_section_history(title, section or part)` | Every dated version of a section or part, whether the change was substantive or a removal, each with its link to the text on that date, and the link to the current text. |

## What it does not do

- **No text.** Federal Register full text pages answer with an access page, and robots.txt closes the eCFR text
  paths (`/api/versioner/v1/full/`, `/api/renderer/v1/content/`, `/on/`, `/compare/`, `/search`). The tools never ask
  for them; the answer gives the official links to read the text (`metin_notu`, `ecfr_notu` in TR, AZ, EN).
- **No statutes, bills or case law.** govinfo (United States Code) and Congress.gov ask for an api.data.gov key,
  which Arthur does not hold; CourtListener is a third party service with its own account.
- **No other host.** The client refuses any address outside the two hosts above.

## Source limit

Each host has its own limit through the shared source limit (`arthur-tr-hukuk-mcp/sinir.py`): at least two
seconds between requests, at most 500 requests a day, `Retry-After` obeyed, and the host stops for five minutes
after three failures in a row. A document number that does not exist (404) is a "not found" answer, not a failure.
When the limit or the source stops a call, the answer carries the `UYARI` line with the official address
(`uyari`, and `uyari_diller` in TR, AZ, EN) instead of a guess.

## Tests

    python -m unittest discover -s tests -v      # no network: answers recorded on 2026-12-07
    python duman.py                              # live: a search and a get on each API
    python duman.py --kaydet                     # live, and rewrite tests/fixtures
