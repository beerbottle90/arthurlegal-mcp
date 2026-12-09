# us-federal-mcp

United States federal law from official sources: the [Federal Register](https://www.federalregister.gov) API
(`https://www.federalregister.gov/api/v1`) and the [eCFR](https://www.ecfr.gov) API (`https://www.ecfr.gov/api`),
both run for the Office of the Federal Register, and the Government Publishing Office's
[govinfo](https://www.govinfo.gov) (Federal Register text, the annual CFR edition, the United States Code).
Standard library only, no index.

    python server.py                                 # stdio
    python server.py --transport http --port 8073    # http://127.0.0.1:8073/mcp

In the hosted endpoint the tools carry the prefix `us_`.

## How a question is answered

The searches match the words of the texts and their headings, not the meaning of a question. The instructions
and the search descriptions therefore tell the model to search in the source's own words (section heading words,
terms of art such as "under color of law", the agency's spelling "non-compete"), to read the hit headings before
choosing, and to run a second and a third phrasing when no heading answers. A get then reads the full text of the
best two or three; the answer is written only from those texts, with the citation and the date of each text. Every
text carries the `ICTIHAT` note (TR, AZ, EN): a court may have vacated or stayed a rule, or held a provision invalid,
while the text stays unchanged, and this backend does not check case law.

Measured live on 2026-12-09 (rank of the relevant hit, `/mcp` and `/openai/mcp` alike):

| Question | Plain language | Source words |
|---|---|---|
| S1 FTC non compete rule | "FTC noncompete ban": removal rule 2026-02866 not in top 10 | "non-compete clause rule": 1 |
| S2 credit card late fee safe harbor | "how much can a credit card company charge for a late payment": not in top 10 | "late payment fee safe harbor": 1 |
| S3 suing a state official | "sue state officer for violation of federal constitutional rights": not in top 10 | "civil action deprivation of rights under color of law": 1 |

| Tool | Does |
|---|---|
| `search_federal_register(query, document_type, date_from, date_to, limit)` | Rules, proposed rules, notices and presidential documents, most relevant first, with the FR citation (`91 FR 75462`), document number, type, publication and effective dates, agencies, abstract, the CFR parts touched and the official links. |
| `get_federal_register_document(document_number, offset, max_chars)` | One document by number (`2025-24127`): the same fields plus action, comment deadline, docket and RIN, a full citation and `text`, the govinfo HTML edition (`www.govinfo.gov/content/pkg/FR-<date>/html/<number>.htm`). |
| `search_cfr(query, title, limit)` | Code of Federal Regulations as amended: one row per section (the eCFR repeats a section per version; the current one is kept), with citation (`12 CFR 1026.52`), title, part and section numbers, headings, agency, a short excerpt and the eCFR link. |
| `get_cfr_section(title, section or part, date, offset, max_chars)` | The section text from the eCFR (`/api/versioner/v1/full/<date>/title-<n>.xml`, compressed answer) with `text_date`: the title's `up_to_date_as_of` (`/api/versioner/v1/titles.json`), or the `date` given. If the eCFR does not answer, a request for the current text falls back to the annual CFR edition on govinfo (`www.govinfo.gov/link/cfr/...`) with `edition_date` and `baski_uyarisi` (TR, AZ, EN). |
| `cfr_section_history(title, section or part)` | Every dated version of a section or part, whether the change was substantive or a removal, each with its link; the text of a version comes from `get_cfr_section(date=...)`. |
| `search_uscode(query, limit)` | The United States Code on govinfo (`api.govinfo.gov/search`, `collection:USCODE`, relevance order): one row per section, newest edition, with citation (`42 U.S.C. 1983`), heading and edition year. Needs an api.data.gov key in `GOVINFO_API_KEY`; without it the answer is `NO_KEY` with the warning line, and a known section is fetched by citation. |
| `get_uscode_section(title, section, offset, max_chars)` | The section text from govinfo (`www.govinfo.gov/link/uscode/<title>/<section>`), with `edition`, `current_through` and `baski_uyarisi` (later laws may have changed it). |

Texts come in windows: `max_chars` (default 20,000, at most 100,000), `total_chars`, and `next_offset` while text
remains. A text read once is kept in memory for an hour, so the next window does not ask the source again.

Every get answer carries `notes` (three languages, `kod` METIN for a text read from the source, BASKI for an
annual edition with its date).

## What it does not do

- **No bills or case law.** Congress.gov and CourtListener are not used.
- **No other host.** The client asks only the four hosts in `usfed.SINIRLAR`, over https. A redirect is followed
  only to one of them, each hop through the source limit; a redirect anywhere else stops the call.
- **No second attempt.** On 403, 429 or a challenge page (judged by the page title) the client stops for that host
  (an hour; 429: at least ten minutes or the server's Retry-After) and answers the warning line.
- **No unsafe XML.** An answer with entity declarations is refused; a plain DOCTYPE is dropped before parsing.

## Source limit

Each host has its own limit through the shared source limit (`arthur-tr-hukuk-mcp/sinir.py`): at least two
seconds between requests, at most 500 requests a day, `Retry-After` obeyed, and the host stops for five minutes
after three failures in a row. Every request carries the fixed User-Agent `usfed.UA`. A number that does not exist
(404, or 400 from the govinfo link service) is a "not found" answer, not a failure. When the limit or the source
stops a call, the answer carries the `UYARI` line with the official address (`uyari`, and `uyari_diller` in TR, AZ,
EN) instead of a guess.

## Configuration

| Variable | Use |
|---|---|
| `GOVINFO_API_KEY` | api.data.gov key for `search_uscode` (sent in the `X-Api-Key` header, never in a URL or an answer). Unset: United States Code search is off, everything else works. |

## Tests

    python -m unittest discover -s tests -v      # no network: answers recorded on 2026-12-07 and 2026-12-09
    python duman.py                              # live: the three questions S1 to S3 and their full texts
    python duman.py --kaydet DIR                 # live, and write each raw answer to DIR with index.json
