# turkic-states-mcp

Turkic States legal research backend (`turkic_`) for `arthurlegal-mcp`, organized with per-country sub-modules under `countries/<iso2>/`.

## Architecture

Five fixed MCP tools route by `country` code to country sub-modules so expanding across Turkic states keeps the gateway's tool count and context footprint constant:

- `turkic_guide`: active and planned countries, official sources, norm hierarchy, code aliases, query language rules and coverage boundaries.
- `turkic_search_legislation`: live search across a country's official legislation portals.
- `turkic_get_provision`: official text of one act, single article, table of contents, or historical edition (`as_of`).
- `turkic_search_caselaw`: live search across official high courts and supranational courts.
- `turkic_get_decision`: full decision text extracted from official PDFs (`pypdfium2`, `pypdf` fallback) or official HTML records.

Every outbound HTTP request passes through `canli_kaynak.py` and `arthur-tr-hukuk-mcp/sinir.py` (strict TLS, no redirect following, at least 2 s between requests per host, daily cap, `Retry-After` handling, circuit breaker after 3 consecutive failures).

## Active Countries

### Kyrgyzstan (`country="kg"`)

- **Primary legislation (`source="cbd"`):** Centralized Bank of Legal Information of the Ministry of Justice (`cbd.minjust.gov.kg`, 181,789 active acts in Russian and Kyrgyz, historical editions, article parser, norm hierarchy under Law No. 241 of 20.07.2009).
- **Banking supervision (`source="nbkr"`):** National Bank of the Kyrgyz Republic (`www.nbkr.kg`, Russian, Kyrgyz and English).
- **Official publication (`source="erkintoo"`):** Official State Newspaper Erkin-Too (`erkin-too.kg`, WordPress REST API).
- **Constitutional case law (`court="constsot"`):** Constitutional Court of the Kyrgyz Republic (`constsot.kg`, 1,019 acts, WordPress REST API and PDF full text).
- **Supranational case law (`court="eaeu_court"`):** Court of the Eurasian Economic Union (`courteurasian.org`, binding judgments and advisory opinions affecting Kyrgyzstan, PDF full text).
- **Plenum / CBD judicial entries (`court="cbd_plenum"`):** Supreme Court Plenum and Constitutional Court records indexed in CBD.
- **Not covered:** General Kyrgyz courts (`portal.sot.kg`, `act.sot.kg`, `sot.kg`) time out from outside Kyrgyzstan; every case-law response states this in TR, AZ and EN and includes the official link.

## Planned Roadmap

`az` (Azerbaijan), `kz` (Kazakhstan), `uz` (Uzbekistan), `tm` (Turkmenistan).
