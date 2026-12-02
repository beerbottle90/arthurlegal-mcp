# fr-piste-mcp

French law, live from the official APIs on PISTE (piste.gouv.fr). Stdlib only, no index.

| Tool | Source | What |
|---|---|---|
| `search_codes` | Légifrance `/search`, fund `CODE_DATE` | codes in force, article level, optional code and date |
| `get_article` | Légifrance `/consult/getArticleWithIdAndNum`, `/consult/getArticle` | one article: text, status, dates, versions, section, link |
| `search_constit` | Légifrance `/search`, fund `CONSTIT` | Conseil constitutionnel decisions |
| `get_constit_decision` | Légifrance `/consult/juri` | one decision by CONSTEXT id |
| `search_case_law` | Judilibre `/search` | Cour de cassation, cours d'appel, tribunaux judiciaires, commerce, prud'hommes |
| `get_case_decision` | Judilibre `/decision` | one decision, pseudonymised text |
| `server_status` | | credentials set or not, requests, cache, last error |

The Conseil d'État and the administrative courts are not served: the instructions give ArianeWeb and
opendata.justice-administrative.fr.

## Credentials

One PISTE application owned by the ArthurLegal organisation, subscribed to the Légifrance and Judilibre
APIs; a lead opens it and sets the values as Fly secrets:

    flyctl secrets set --stage PISTE_CLIENT_ID=... PISTE_CLIENT_SECRET=... -a arthurlegal-mcp

Optional: `PISTE_KEY_ID` (the application's API key, sent as `KeyId`), `PISTE_ENV=sandbox`, `FR_PISTE_RPS`
(default 2 requests a second per machine). The values never leave the server: errors are scrubbed of them
and of the token. Without them every tool answers `configured: false` with
`UYARI: veri çekilemedi, teyidiniz gerekli: <official link>`.

## Rules carried in the code

- **Judges and clerks.** COJ L111-13 and CJA L10 make it an offence to reuse their identity to evaluate,
  analyse, compare or predict their practice. No parameter names a judge; Légifrance `president`,
  `rapporteur`, `avocatGl`, `commissaire`, `avocats` and Judilibre `legacy` are never returned.
- **Licence.** Licence Ouverte 2.0 line with every result; Judilibre results cite the Cour de cassation
  open data base and the decision's last update, and are kept at most 72 hours (Judilibre CGU §V).
- **Shared quota.** PISTE quotas belong to the application, so all users share them: one gate per machine,
  a 429 waits once as told, a 401 renews the token once, answers are cached (Légifrance 24 h).

## Sources read

Légifrance Swagger 2.4.2 (DILA, the version the PISTE sandbox lists); Judilibre OpenAPI 1.2.5
(github.com/Cour-de-cassation/judilibre-search); PISTE CGU; Légifrance CGU; Judilibre CGU V8. `codes.json`:
the 79 codes of the DILA LEGI archive of 2026-11-08 (LEGITEXT id and title). The Légifrance filter names
`NOM_CODE`, `DATE_VERSION`, `DATE_DECISION` are not in the Swagger and are confirmed on the first live call.

    python -m unittest discover -s tests
