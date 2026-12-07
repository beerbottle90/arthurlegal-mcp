# fr-piste-mcp

French law from official sources. Stdlib only.

| Tool | Without PISTE (no account) | With PISTE credentials | What |
|---|---|---|---|
| `search_codes` | DILA open data index (LEGI) | Légifrance `/search`, fund `CODE_DATE` | articles in force of the codes in force, optional code |
| `get_article` | DILA open data index (LEGI) | Légifrance `/consult/getArticleWithIdAndNum`, `/consult/getArticle` | one article: text, status, dates, versions, section, link |
| `search_constit` | DILA open data index (CONSTIT) | Légifrance `/search`, fund `CONSTIT` | Conseil constitutionnel decisions |
| `get_constit_decision` | DILA open data index (CONSTIT) | Légifrance `/consult/juri` | one decision by CONSTEXT id |
| `search_case_law` | UYARI line | Judilibre `/search` | Cour de cassation, cours d'appel, tribunaux judiciaires, commerce, prud'hommes |
| `get_case_decision` | UYARI line | Judilibre `/decision` | one decision, pseudonymised text |
| `server_status` | | | credentials, index (dump dates, counts), requests, source limit, last error |

With credentials the four Légifrance tools ask the live API first and fall back to the index when the live call
fails (`live_error` in the answer). The Conseil d'État and the administrative courts are not served: the
instructions give ArianeWeb and opendata.justice-administrative.fr.

## The DILA open data index (T092, A115)

A PISTE account needs a company code Arthur could not give (07.12.2026). DILA, which publishes Légifrance,
also publishes the same funds as bulk dumps at https://echanges.dila.gouv.fr/OPENDATA/, without an account:
a full dump about once a month and a delta file most evenings. Checked live on 07.12.2026:

| Fund | Content | Full dump | Size | Newest delta | Indexed |
|---|---|---|---|---|---|
| LEGI | codes and consolidated texts | 2026-11-08 | 1.26 GB | 2026-12-06 (712 KB) | yes: the articles in force of the codes in force |
| CONSTIT | Conseil constitutionnel decisions | 2026-11-08 | 13.5 MB | 2026-11-23 (20 KB) | yes: every decision |
| CASS | Cour de cassation decisions | 2026-11-08 | 251 MB | 2026-12-04 (1.3 MB) | no (below) |
| JADE | Conseil d'État and administrative courts | 2026-11-08 | 1.2 GB | 2026-12-05 (362 KB) | no (below) |

**Licence.** data.gouv.fr lists LEGI and CONSTIT under the Licence Ouverte / Open Licence of Etalab (read on
07.12.2026, version 1.0 and 2.0 texts): reuse is free, commercial reuse included, on condition that the source
and the date of its last update are named and that the reuse does not suggest an official character or an
endorsement. Every answer from the index therefore carries `dump_date`, a `licence` line, a `source_line` in
Turkish, Azerbaijani and English, and the Légifrance link of the article or decision, and says that the
authentic text is the one published in the Journal officiel.

**What is indexed.** One document per article version with status `VIGUEUR` (in force) or `VIGUEUR_DIFF`
(in force from a later date), from the `code_en_vigueur` part of LEGI; one document per CONSTIT decision. The
index holds no older versions: `get_article` with a past `as_of` returns the current text with an `as_of_note`
saying so (TR, AZ, EN) and the link; the live API, when configured, gives the older version. A version due to
enter into force later is shown as `upcoming_version`. A delta's deletion list marks the article `SUPPRIME`;
`get_article` by id then says it is no longer in force. Search is keyword search (SQLite FTS5, accents folded),
strict first: all words, all words as prefixes, then any word (`match` says which).

**Why not CASS and JADE (yet).** Both are current (deltas of 04.12 and 05.12), but the judicial decisions are
already served live by Judilibre once PISTE exists, and the two dumps together are about 1.45 GB compressed:
their text would make the index several times larger on machines with 1 GB of memory and grow the data branch
by hundreds of megabytes, for decisions that are pseudonymised and searched far less than the codes. They can
follow the same path (same builder, same update files) as a separate decision.

### How the index reaches the server

The server never contacts DILA. `fr_dila_dizin.py` runs on a workstation or a GitHub runner:

    python fr_dila_dizin.py indir --fon LEGI --klasor dila --tam           # full dump (1.26 GB, about 10 min at 2 MB/s)
    python fr_dila_dizin.py indir --fon LEGI --klasor dila --sonra 20261108-140000   # the deltas after it
    python fr_dila_dizin.py isle --db is.db dila/*.tar.gz --kontrol 2026-12-07T08:30:00
    python fr_dila_dizin.py ek --yeni is.db --klasor out/fr-piste-mcp/ek --tarih 2026-12-07

Every request it sends passes the server's source limit (`arthur-tr-hukuk-mcp/sinir.py`): at least 2 s between
requests, one at a time, a daily ceiling, Retry-After, a pause after 3 errors in a row, with an open client name.
DILA's robots.txt answers 404 (no rule). The archives are read as a stream, never extracted. The result is a set
of index update files (`indeks_ek.py` format, at most 12 MB uncompressed each: applying one holds it in memory about five
times over, and the 1 GB machine also serves; 31 files, 56 MB compressed on 07.12.2026), published on the `veri/ek` branch under `fr-piste-mcp/ek/`. The deploy copies them next to the code
(`.github/dagitim/ek_getir.py`, which validates every file), and `start.sh` builds the index in the background
with `python fr_dila.py build`: into a temporary file, renamed into place only when every file applied. On a workstation
this took 28 s with at most 198 MB of memory for an index of 597 MB; a shared Fly CPU is slower. Until
then, or if a file is broken, the tools answer with the UYARI line (TR, AZ, EN), never with half an index.

### Daily freshness

`python fr_dila_dizin.py gunluk --ek-klasor <veri/ek copy>/fr-piste-mcp/ek --klasor dila --cikti out` rebuilds the
published state from the update files, lists the two DILA folders, downloads only the deltas newer than the
index (a few hundred KB to a few MB a day), applies them and writes one small update file with the changed
articles and decisions. It exits 2 when DILA has published a new full dump and the deltas in between are gone:
then the index is rebuilt from the full dump and the update files are replaced as a whole (about once a month).
The plan (Coordinator's decision, not done here): run it in the scheduled institution scan workflow, which
already commits update files to `veri/ek`. The server counts the index's age from the last check (`checked`,
state `last_crawl`): older than 10 days, every answer carries `warning_stale` (TR, AZ, EN).

## Credentials

One PISTE application owned by the Arthur organisation, subscribed to the Légifrance and Judilibre APIs; a lead
opens it and sets the values as Fly secrets:

    flyctl secrets set --stage PISTE_CLIENT_ID=... PISTE_CLIENT_SECRET=... -a arthurlegal-mcp

Optional: `PISTE_KEY_ID` (the application's API key, sent as `KeyId`), `PISTE_ENV=sandbox`, `FR_PISTE_RPS`
(requests per second; it can only narrow the source limit, see below). The values never leave the server:
errors are scrubbed of them and of the token.

## Rules carried in the code

- **Judges and clerks.** COJ L111-13 and CJA L10 make it an offence to reuse their identity to evaluate,
  analyse, compare or predict their practice. No parameter names a judge; Légifrance `president`,
  `rapporteur`, `avocatGl`, `commissaire`, `avocats` and Judilibre `legacy` are never returned, and the index
  keeps only number, nature, title, ECLI, Journal officiel reference, Conseil constitutionnel link and NOR of
  a decision besides its published text.
- **Licence.** The Licence Ouverte line with every result; Judilibre results cite the Cour de cassation open
  data base and the decision's last update, and are kept at most 72 hours (Judilibre CGU §V).
- **Source limit.** Every PISTE request (token and API) passes the same limit as every Turkish source
  (`sinir.py`, T063): at least 2 s after the previous request ended (multiplied by the number of machines),
  one request at a time, a daily ceiling, the Retry-After of a 429 or 503 (no request until it has passed;
  a 429 is not retried inside the call), a 5 minute pause after 3 errors in a row. Both PISTE hosts count as
  one source (`piste.gouv.fr`). `FR_PISTE_RPS` only adds spacing (0.2 means 5 s); a value above the limit is
  ignored. If the limit module cannot be loaded, no request is sent. A 401 renews the token once; answers are
  cached (Légifrance 24 h, Judilibre 72 h).

## Sources read

Légifrance Swagger 2.4.2 (DILA, the version the PISTE sandbox lists); Judilibre OpenAPI 1.2.5
(github.com/Cour-de-cassation/judilibre-search); PISTE CGU; Légifrance CGU; Judilibre CGU V8; the DILA
OPENDATA folders and data.gouv.fr dataset pages of LEGI and CONSTIT (07.12.2026); the Licence Ouverte 1.0 and
2.0 texts (Etalab). `codes.json`: the 79 codes of the DILA LEGI archive of 2026-11-08 (LEGITEXT id and title).
The Légifrance filter names `NOM_CODE`, `DATE_VERSION`, `DATE_DECISION` are not in the Swagger and are
confirmed on the first live call.

    python -m unittest discover -s tests
