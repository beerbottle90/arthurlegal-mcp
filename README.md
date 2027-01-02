# Arthur MCP

**Eight jurisdictions of legal research, the European Court of Human Rights and two other sources, behind one MCP endpoint.**

Türkiye · France · Germany (case law) · United States · Italy · Switzerland · Austria · Netherlands ·
European Court of Human Rights · Turkish land registry (TKGM) · Turkish fee calculator cards.

86 tools on `/mcp` (85 the model sees, plus `al_dosya`, which only the desk can call), one hosted endpoint,
no authentication:

    https://arthurlegal-mcp.fly.dev/mcp

The same server also answers at `/directory/mcp` with the 60 read-only tools listed in the
Claude connector directory: everything except the land-registry `tkgm_` and fee calculator `hesap_` tools, the
Official Gazette annex page reader `tr_resmi_gazete_ek_sayfa`, the desk hand-over tools `al_masada_basla` /
`al_masaya_yaz` and the desk's file builder `al_dosya`. See
[Claude connector directory](#claude-connector-directory).

Arthur's installer (v3.4.0 and later) connects the ChatGPT desktop app through the local `arthurlegal-yerel`
server, which bridges `/mcp`. A third profile for the OpenAI (ChatGPT) plugin directory, for ChatGPT on the web and on
a phone, answers at `/openai/mcp` (not listed in the directory yet), with 80 tools (79 the model sees, plus
`al_dosya`): the tools of `/mcp` except those that take a precise location (`tkgm_konumdan_parsel`, `tkgm_yer_bul`,
`tkgm_koordinat_donustur`, `tkgm_koridor_kesisim`, `tkgm_parsel_oku`; the free-text and coordinate inputs of
`tkgm_parsel_sorgula`, `tkgm_parsel_raporu` and `tkgm_baglanti` are dropped) and the annex page reader. Parcels are
found by province, district, neighbourhood, block and parcel. Only the desk and the answer hand-over open a view, and
the instructions name no client.

Anyone with the URL can call every tool. Self-hosting? Deploy your own copy (see
[Indexes](#indexes)) and use `https://<your-app>.fly.dev/mcp` instead.

## Use it directly

This is the endpoint the Arthur assistant packages use. You can also connect
it to any MCP client on its own (Streamable HTTP transport).

**Claude (claude.ai or Claude Desktop):** Settings -> Connectors -> Add custom
connector. Name: `Arthur MCP`, URL: `https://arthurlegal-mcp.fly.dev/mcp`.
Leave the OAuth fields empty.

**Claude Code:**

    claude mcp add --transport http arthurlegal https://arthurlegal-mcp.fly.dev/mcp

**Clients that take a JSON config with remote servers** (Cursor, VS Code and others):

```json
{ "mcpServers": { "arthurlegal": { "url": "https://arthurlegal-mcp.fly.dev/mcp" } } }
```

**Clients that only launch local (stdio) servers:** bridge with
`npx -y mcp-remote https://arthurlegal-mcp.fly.dev/mcp` as the command.

**Check it is up:**

    curl -s -X POST https://arthurlegal-mcp.fly.dev/mcp       -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream'       -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"check","version":"1"}}}'

Then call the `status` tool from your client to see which jurisdictions are loaded.

The hosted endpoint is provided as is, without an uptime guarantee. Your search
queries reach this server and the official upstream sources it queries, and are
sent to the embeddings provider when semantic search runs. Do not put client names
or other confidential facts into queries; mask documents locally first (for
example with [ArthurMask](https://github.com/beerbottle90/arthur-mask)).

Türkiye (`tr_`) is the largest backend: Yargıtay/Danıştay/BAM case law, AYM,
Uyuşmazlık, all legislation types, Resmî Gazete, and decisions of 26 regulators and public bodies
(EPDK, Rekabet, SPK, BDDK, KVKK, BTK, GİB, Sigorta Tahkim and others) behind one
`tr_kurum_karari_ara` interface (`tr_kurum_listesi` lists all 26, each returning decisions;
`tests/test_kurum_sayisi.py` keeps these numbers equal to it), plus a locally indexed
archive for `tr_semantik_ara`. Source: the `arthur-tr-hukuk-mcp/` folder (formerly `ArthurLegalTR/`).

The archive holds the decisions' text, not just their titles: 19,627 documents on 2026-11-13, every one
vectorised (the current count is in `status`, `local_index.documents`).
EPDK's decisions before 2016 were old Word files or scans; their text was read on the crawl
workstation (Word files directly, scans with OCR), and when a live document yields no text
`tr_kurum_karari_getir` answers from the archive, with a warning where the text came from OCR.
Dates are checked against each decision's own date line, so a date filter sees every Rekabet
decision (10,445; before 2026-10-12 most of them carried no date and fell outside any range).

`tr_resmi_gazete_tara`, `tr_resmi_gazete_fihrist` and `tr_mevzuat_ara` also take a `konu` filter
(`enerji`, `rekabet`, `vergi`, `icra`): a local, network-free topic triage over titles that finds
items whose titles never mention the topic (in the labelled gazette corpus the topic word appears
in only 10% of `icra` items). In legislation it also reads the names of the laws an omnibus act
amends -- "Bazi Kanunlarda Degisiklik Yapilmasina Dair Kanun" says nothing, Law 7531 amends the
Enforcement and Bankruptcy Code -- and an omnibus act whose names cannot be read is never dropped.
It is a pre-filter, not a guarantee, and it was measured separately per source: gazette
out-of-fold sensitivity 92-100% per topic; on 60 unseen legislation titles vergi 4/4, icra 2/2,
enerji 0/3. Every response says how many items it dropped, `esik=0` disables it, and `status`
reports the model and both measurements. Do not use it for publication verification.

Official Gazette annexes (tariffs, schedules, forms) are often a separate PDF of scanned pages.
`tr_resmi_gazete_getir` lists a page's annex links as `ekler` and, for a PDF, the pages without a
text layer as `taranmis_sayfalar`. `tr_resmi_gazete_ek_sayfa(url, sayfa)` returns one page: its
text, or the page as an MCP image block that the model reads itself. A JPEG scan goes out as the
PDF's own bytes with no extra package; other scans (JBIG2, CCITT) are rendered with `pypdfium2`,
which the hosted image installs (both `Dockerfile` and `Dockerfile.code`); a local run without it
answers those pages with an UYARI line. The tool is on `/mcp` only, not in the directory profile.

## Claude connector directory

The directory listing points at a narrower profile of the same server:

    https://arthurlegal-mcp.fly.dev/directory/mcp

- **60 tools, all read-only.** Every tool carries a `title` and explicit `readOnlyHint: true`,
  `destructiveHint: false` and `openWorldHint` (`tool_titles.py`), so Claude can run them without asking each time. Nothing on this
  endpoint writes, deletes or sends anything on your behalf.
- **No land-registry or fee calculator tools.** The `tkgm_` and `hesap_` tools stay on `/mcp` only; the desk shows
  ArthurTapu as available in the Arthur install.
- **The same interactive views** as `/mcp`: the article card, the decision list and the desk
  (see [Interactive views](#interactive-views-mcp-apps)).
- **Instructions open with an English description of the tools** instead of the citation rule
  that opens `/mcp`'s; each jurisdiction's own notes then follow as on `/mcp`, in their own
  language and with their own usage rules (the Turkish notes without that citation rule). The
  facts are the same as on `/mcp`.
- **No account and no authentication.** Add it from the directory, or as a custom connector
  with the URL above.

Example prompts:

1. "Quote Article 21 of the Turkish Labour Law (Law 4857) with its citation."
2. "Search Turkish Court of Cassation decisions on reinstatement (işe iade) and open the most
   recent one."
3. "Find German Federal Court of Justice (BGH) decisions on termination for a landlord's own use
   (Eigenbedarf) and open the most recent one."
4. "Quote Article 2043 of the Italian Civil Code on liability for unlawful acts, with its
   citation."
5. "Find recent European Court of Human Rights judgments against Türkiye on freedom of expression
   and open the latest one."

Privacy: [PRIVACY.md](PRIVACY.md). Support: ertug@datsproject.io or
[open an issue](https://github.com/beerbottle90/arthurlegal-mcp/issues).

## Turkish land-registry parcel tools (`tkgm_`)

On `/mcp` only (not on `/directory/mcp`), `tkgm_` tools fetch single parcels live from TKGM's Parsel Sorgu -- by province, district and
neighbourhood with block and parcel, by coordinates, or by place name -- and work with them:
plane-projected area and edge lengths, a to-scale A4 SVG sketch, an OSM map, format conversion
(DXF/KML/CSV), route-corridor intersection, 2026 title-deed fee and revolving-fund tariff lookups
(every figure stored with a verbatim source quote), and a bridge from the parcel to the statutes
and case law to check with the `tr_` tools. Live lookups pass one rate-limited gate: at most 30
TKGM requests a minute for all users and machines together, one request in flight per machine, at
least 4 s between starts, at most 3,000 a day; it backs off on 429/503 and stops on 403 (see
`tkgm-mcp/docs/MANIFESTO.md`). The first live call answers with an approval card, so start with
`tkgm_baslangic`. Parsel Sorgu exports vertices rounded to 5 decimals (~1.1 m), so the tools report
the resulting area uncertainty instead of presenting a rounding artefact as a cadastral
discrepancy. On this hosted endpoint file paths are refused (parcel text is passed in `icerik`)
and the tools that write files, fetch elevation data or read title records are disabled; run
`tkgm-mcp/server.py` locally over stdio for those. Source: the `tkgm-mcp/` folder.

## Turkish fee calculator cards (`hesap_`)

On `/mcp` only, five tools compute Turkish legal costs in code rather than in the model: the
attorney minimum fee under the 2026 Attorney Minimum Fee Tariff (Official Gazette 03.11.2026, No.
33419), court fees under Law No. 492 tariff (1) with the 2026 amounts (Official Gazette 31.12.2025,
No. 33124), the civil procedure cost advance (Official Gazette 28.10.2025, No. 33061), an interest
breakdown period by period (statutory interest and commercial default interest under Law No. 3095, with
the 32 central bank rate communiques since 2005 each read from its Official Gazette issue), and gross
severance and notice pay (Law No. 1475 art. 14, Law No. 4857 art. 17; the severance ceiling comes from
the labour ministry's table, since the Official Gazette does not publish it). Every
amount sits in `hesap-mcp/veri/` with a verbatim source quote; every result line carries its legal
basis. Rules the official text does not settle are shown outside the total, marked for checking.
No files. The only network access is a freshness check: about once a day the tools read the Official
Gazette's daily index pages (at most 20 page requests a day; no request data is sent). If a new tariff publication appears, the total is
withheld and the result points to it; if the index cannot be read, the total is marked as unverified. A daily
GitHub job runs the same check and opens an issue for each new publication. Source: the `hesap-mcp/` folder.

## Tool naming

Every research tool carries its jurisdiction or source as a prefix (`tr_`, `fr_`, `it_`, `ch_`, `at_`, `nl_`, `uk_`, `turkic_`, `echr_`, `tkgm_`, `hesap_`, `de_`, `us_`). The prefixes
are kept in one table, [`docs/ONEKLER.md`](docs/ONEKLER.md), and a test fails when a tool name does not start with
a registered prefix or two prefixes overlap (`tests/test_arac_adlari.py`). `status` and the desk
tools (`al_masasi`, `al_masada_basla`, `al_masaya_yaz`, `al_dosya`) belong to the endpoint itself. Across the underlying servers
`get_act` means six different things and `search_legislation` four, so the
prefix is what keeps a Spanish question from being answered with Finnish law.

Every tool also carries a readable `title` and a safety hint (`tool_titles.py`): research tools
are `readOnlyHint: true`; the few land-registry tools that write a file when run locally are
marked as not read-only and not destructive.

`status` reports every jurisdiction at once: which backends loaded, how many
documents each has indexed, how many are vectorised, and whether semantic
search is live. A backend that fails to load is announced there rather than
quietly returning nothing -- "no results" and "not searched" are different
answers. The German backend runs as a separate process, so `status` also probes
it live (`de_live`).
On the hosted endpoint it also names the build that answered (`build`: image tag and
region); the machine id and memory are left out of the public answer (`STATUS_DETAIL=1`
brings them back for an operator).

## Interactive views (MCP Apps)

In Claude (web, desktop and the iOS/Android apps) results come with Arthur views. The tools'
JSON is unchanged, so clients without MCP Apps read exactly what they read before.

On `/mcp` every tool opens the same view, the desk (`ui://arthurlegal/masa.html`): Claude's full-screen
pane shows the newest view, so a tool with a card of its own would replace the desk. Once the desk is
open, each call becomes a live step on it (what was searched, how many results; the article or decision
list opens under the step). In a chat without the desk the same view draws the old card for the two
tools below and a one-line step for the rest. `/directory/mcp` keeps the two cards as before.

- `tr_mevzuat_madde_getir`: an article card with the law and Official Gazette details, each
  article's heading (with its parent headings for codes such as TBK and TMK), the text, the
  citation to quote with a copy button, a link to the official text and a verified / partly
  verified / not verified badge. An article that could not be fetched carries the `UYARI` line.
- `tr_ictihat_ara`: a decision list with chamber, docket numbers and date; each decision's text
  opens inside the card and can be handed to Claude for a summary.
- `al_masasi`: Arthur Masası, a full-screen desk with legislation and citation check,
  case law, source status and the other Arthur modules in one panel. On this endpoint the
  modules that run on the lawyer's computer (memory, masking, UYAP) are shown as desktop-only;
  on `/directory/mcp` land registry is shown that way too. The desk keeps its history (searches, fetched articles, answers) for 90
  days in its own storage on the device, across chats and updates; nothing is written to the server.
- `al_masada_basla` (`/mcp` and `/openai/mcp`): puts the question on the desk as soon as Claude starts, before the
  research; the steps and the answer then join it.
- `al_masaya_yaz` (`/mcp` and `/openai/mcp`): while the desk is full screen the chat transcript sits behind it and
  the desk cannot read it, so Claude hands its answer over with this tool (question, steps, Markdown
  answer, sources). The host reopens the desk with the tool's input and the answer streams in as it is
  written; the desk then checks the answer's statutory citations against the official text. The server
  stores nothing and echoes nothing back. The order (start, research, hand over; a two or three sentence summary in
  the chat, since 23.11.2026 so that an answer is never lost when the desk is not in view) is part of this endpoint's instructions, near the top. Neither tool is on `/directory/mcp`,
  whose descriptions give no instructions; there the answer stays in the chat. The MCP screen lists connected servers and their
  status (Claude reports them when it opens the desk), not their tools. When the lawyer asks for a file (Word, Excel,
  CSV), Claude puts its content in the `dosyalar` field; the desk offers it for download.
- `al_dosya` (`/mcp` and `/openai/mcp`, visible to the desk only, never to the model): the desk sends a file's content
  back with `islem=uret` and gets the built file, which goes straight to the desk. This endpoint stores no file;
  only `islem=uret` works here. Not on `/directory/mcp`.

The views are in `arayuz/` (served as `ui://arthurlegal/...`). Light theme by default, dark and
automatic on request; the device's system font; the only origin the sandbox allows is unpkg, for
the pinned MCP Apps client (`@modelcontextprotocol/ext-apps`), which the browser loads only if its
sha384 fingerprint matches the one in the view's import map.

## Germany (`de_`)

One source stands behind the `de_` prefix:

- **de-eli** (pinned `de-eli-mcp==0.5.4`, a separate FastMCP process proxied over
  HTTP): NeuRIS case law (`/v1/rechtsprechung`, seven federal courts
  since 2010, full text) and Open
  Legal Data. The aggregator reranks its search results with the same embeddings as
  every other jurisdiction and rebuilds decision citations from NeuRIS's German field
  names. The Bundestag DIP tools (`de_dip_search`, `de_dip_get_document`) left on 15 December 2026:
  legislative history, not statute or case law text, and outside Arthur's source claim.
- **Out since T105 (A150, 10.12.2026):** `de-gii-mcp` (`de_norm_getir`, `de_gesetz_ara`), which found a law only by
  its name, and the two rechtsprechung-im-internet.de tools, which have no keyword search (`de_case_search` covers the
  same courts).
- **Out since A171 (11.12.2026):** the NeuRIS legislation tools (`de_search`, `de_get_act`, `de_get_text`,
  `de_list_publishers`, `de_recent_changes`, `de_coverage`). NeuRIS is still in its test phase and lacks the core codes
  (BGB, HGB, StGB, ZPO, StPO, AO, UrhG, GWB, InsO). The instructions send a German statutory provision to the official
  text at gesetze-im-internet.de, or dejure.org when that site cannot be reached, and never to a tool.

## France (`fr_`): DILA open data index, Légifrance and Judilibre

`fr-piste-mcp` answers from two official sources:

- **DILA open data index (no account; T092, A115)**: `fr_search_codes`, `fr_get_article`,
  `fr_search_constit` and `fr_get_constit_decision` answer from an index of DILA's public bulk dumps
  (https://echanges.dila.gouv.fr/OPENDATA/, Licence Ouverte of Etalab): the articles in force of the codes in
  force (LEGI) and every Conseil constitutionnel decision (CONSTIT). Every answer has `mode: index`, the
  `dump_date`, a licence line, a `source_line` in TR, AZ and EN and the Légifrance link; the authentic text is
  the Journal officiel's. The index is built at boot from update files on the `veri/ek` branch
  (`fr-piste-mcp/ek`, `python fr_dila.py build`); the server never contacts DILA. Details, sizes, the daily
  freshness plan and why the Cour de cassation (CASS) and administrative (JADE) dumps are not indexed:
  `fr-piste-mcp/README.md`.
- **Légifrance API (DILA)**, when the PISTE credentials below exist: the same four tools ask it live first
  (article version on a date included) and fall back to the index if the live call fails.
- **Judilibre API (Cour de cassation)**: `fr_search_case_law` and `fr_get_case_decision` (Cour de
  cassation, cours d'appel, tribunaux judiciaires, tribunaux de commerce, conseils de prud'hommes),
  pseudonymised by the court and relevance ranked. Since T099 (A137) the gateway lists these two tools only when
  the PISTE credentials exist (`server.CONDITIONAL_TOOLS`); without them a question on French judicial decisions
  gets the official Judilibre search page.
- **Conseil d'État and administrative courts**: not served here; the instructions and `status` give the
  official links (ArianeWeb, opendata.justice-administrative.fr).

Every result carries its citation, its link and the Licence Ouverte line (Judilibre: the Cour de
cassation open data base and the decision's last update). French law makes it an offence to reuse the
identity of judges and court clerks to evaluate, analyse, compare or predict their practice (COJ
L111-13, CJA L10): no tool takes a judge as a parameter, and decisions come through a whitelist without
the fields that name them. Answers are cached (Légifrance 24 hours, Judilibre 72 hours, as its terms
recommend) and every PISTE request passes the same source limit as the Turkish sources (`sinir.py`: at
least 2 s apart, one at a time, a daily ceiling, Retry-After, a pause after 3 errors in a row), because PISTE
quotas belong to one application that every user shares; `FR_PISTE_RPS` can only narrow it.

**Credentials.** One PISTE application owned by Arthur, opened by a lead (never by an agent). Its
values are Fly secrets only: never in code, logs or answers, never given to users. One command, run by
the lead; `--stage` keeps them until the next deploy:

    flyctl secrets set --stage PISTE_CLIENT_ID=... PISTE_CLIENT_SECRET=... -a arthurlegal-mcp

`PISTE_KEY_ID=...` may be added to the same command if the application shows an API key (Judilibre's
OpenAPI declares a `KeyId` header). Until the secrets exist the four Légifrance tools answer from the DILA
index (or, while it is not built, with `configured: false` and the UYARI line), the two Judilibre tools are not
listed, and `status` shows `fr.piste.configured` and `fr.dila_index`. The Légifrance filter names `NOM_CODE`,
`DATE_VERSION` and `DATE_DECISION` are confirmed on the first live call (the Swagger documents the filter
shape, not the list of names).

## United States (`us_`): question search and full text

It answers live from official APIs, one request per call, through the same source limit as every other live
source (`sinir.py`: two seconds between requests, a daily cap, `Retry-After` obeyed, the source stops after three
failures in a row).

- **`us-federal-mcp`** (`us_search_federal_register`, `us_get_federal_register_document`, `us_search_uscode`,
  `us_get_uscode_section`): a question is searched in the Federal Register API and the govinfo search of the United
  States Code, then the full text of the best hits is read: Federal Register documents from govinfo, United States
  Code sections from govinfo with their edition year. The three CFR tools stay in the backend but are not listed
  (T105: in the 10 December probe the first hit was a section that ended in 2018); the instructions say regulations
  were not checked. The Code search needs an api.data.gov key (`GOVINFO_API_KEY`); without it a
  section is fetched by citation. Bills and case law are not served.

## Italy and the ECtHR: live official sources

Two backends ask an official source when a question comes; there is no index, nothing is crawled and no dump is
downloaded. Each was probed on 2026-12-07 (robots.txt, terms or licence, the endpoint) before any code, and each
has a confirmed licence or condition, so every tool is on by default.

- **Italy (`it_`)**: `it_search_articles`, `it_search_acts` and `it_get_article`, the Normattiva Open Data API (IPZS,
  CC BY 4.0 since 1 January 2026). Normattiva returns matches in date order, not by relevance, so a question is
  first matched to an article in an index (T101): Italy's 40 codes from the official "Codici" collection, the
  Costituzione, L. 300/1970, L. 392/1978 and D.lgs. 23/2015, 17,020 articles in force on 09.12.2026. The index is built at boot from
  `it-normattiva-mcp/ek` (update files on the `veri/ek` branch, refreshed by the `italya` job of
  `kurum-taramasi.yml`) and only finds the article; `it_get_article` then reads the text live by URN (act type,
  date, number, article; in force today, on a date, or as first published). If the live read fails, the index text
  comes back with its collection date and the UYARI line. `it_search_acts` stays for laws outside the index.
- **European Court of Human Rights (`echr_`)**: `echr_search` and `echr_get_document`, HUDOC with its own relevance
  order (the binding text; free for information, "© ECHR-CEDH"). The Turkish translations of the Ministry of Justice
  stay in `tr_kurum_karari_ara(kurum="aihm_ceviri")`; the two name each other.

Every result carries its citation built from the source's own fields and a permanent official link. Both share
one client (`canli_kaynak.py`) whose every request passes the per host limit of `arthur-tr-hukuk-mcp/sinir.py`
(at least 2 s apart, one at a time, a daily cap, `Retry-After`, a stop after 3 errors in a row); when a source cannot
be read the answer carries the UYARI line in Turkish, Azerbaijani and English. Endpoints, terms, pinned undocumented
calls and known limits: `arthur-tr-hukuk-mcp/docs/SOURCES.md`. Questions with a known answer
(`kalite/yabanci_arama_kalemleri.json`) are measured every day (`.github/workflows/yabanci-dogruluk.yml`), outside
the deploy gate.

## Switzerland (`ch_`): Fedlex statutes and OpenCaseLaw case law (T115)

Six tools, all live, no index, no key, every request through `arthur-tr-hukuk-mcp/sinir.py`:

- **Statutes, official text**: `ch_get_article` reads one article from Fedlex (Federal Chancellery) in the
  consolidated version in force today, or on `as_of`: the latest version whose date of application is not after
  that day. Fedlex also lists announced future versions (on 2026-12-13 the Code of Obligations had one dated
  2027-07-01); they are never quoted as the law and come back in `upcoming_versions` with a three language note.
  The citation carries the version date. `ch_search_laws` and `ch_get_law` find an act and its versions (SPARQL).
  The HTML file store is disallowed in Fedlex's robots.txt; under decision A140 a limited live hook reading one
  file per question records the Disallow and does not treat it as a block.
- **Article search**: `ch_search_articles` searches the text of every federal article (OpenCaseLaw statute index)
  and points to `ch_get_article` for the official text.
- **Case law**: `ch_search_decisions` and `ch_get_decision` (Federal Supreme Court, Federal Administrative and
  Criminal Courts, cantonal courts) come from OpenCaseLaw (CC0 data, MIT code, `mcp.opencaselaw.ch/api`). It is
  not the official publication: www.bger.ch answers automated requests with a security wall, which Arthur does not
  pass. Every decision keeps the court's own link (`source_url`) and a three language source note.

Three measured items in `arthur-tr-hukuk-mcp/arama_kalemleri.json` (`arka_uc: "ch"`) run in the daily accuracy job.

## Austria (`at_`): RIS statutes and case law (T115, second round)

Five tools, all live from RIS (Rechtsinformationssystem des Bundes, Federal Chancellery; open data, CC BY 4.0), no
index, no key, every request through `arthur-tr-hukuk-mcp/sinir.py`:

- **Statutes**: `at_search_legislation` always asks RIS for the version in force today (or on `as_of`); without
  that date RIS returns every historical version. RIS requires every word to match and returns hits
  alphabetically: when all the words together find nothing, the search is repeated once per word left out (at most
  four requests) and the answer says which word went (`relaxed`). `at_get_provision` reads the official text of one
  provision (`title` "MRG", `section` "§ 30") from the RIS document file, with a citation carrying the date.
- **Case law**: `at_search_caselaw` (OGH, VwGH, VfGH, BVwG, LVwG; newest first) returns judgments by default, not the
  Rechtssätze (legal propositions) RIS puts first. RIS indexes norms on Rechtssätze only, so for judgments a `norm`
  ("MRG §30") is searched in the text as the courts write it ("§ 30 MRG"). `at_get_decision` gives a judgment's
  full text by docket number. `at_fetch_document` reads any RIS document file.

Three measured items in `arthur-tr-hukuk-mcp/arama_kalemleri.json` (`arka_uc: "at"`) run in the daily accuracy job.

## Netherlands (`nl_`): wetten.overheid.nl statutes and rechtspraak.nl case law (T115, second round)

Four tools, all live from the official sources, no index, no key, every request through
`arthur-tr-hukuk-mcp/sinir.py` (3 s between requests to wetten.overheid.nl, 2 s to the others):

- **Statutes**: `nl_search_legislation` searches the text of consolidated law valid today (or on `as_of`) on
  wetten.overheid.nl, in the statute's own Dutch words. The site does not rank (kind, then title), so the exact
  phrase is asked first ("dringend eigen gebruik" finds Burgerlijk Wetboek Boek 7 art. 274 among eight
  regulations), then all the words, then one word left out at a time (`relaxed`). `nl_get_provision` reads one
  article's official text from the Basiswettenbestand XML (KOOP), the version valid on the day, with the date the
  article took effect and a dated citation; a repealed article is flagged.
- **Case law**: `nl_search_caselaw` uses the courts' own full-text search (uitspraken.rechtspraak.nl), ranked by
  relevance, judgments by default (Advocate-General opinions on request), with court and date filters.
  `nl_get_decision` gives a decision's full text by ECLI (Rechtspraak Open Data). The old summary index and the
  filter-only browse are gone.

Three measured items in `arthur-tr-hukuk-mcp/arama_kalemleri.json` (`arka_uc: "nl"`) run in the daily accuracy job.

## United Kingdom (`uk_`): legislation.gov.uk statutes, Supreme Court and tribunal decisions (T112)

Five tools, all live from official sources under the Open Government Licence v3.0, no index, no key, every request
through `arthur-tr-hukuk-mcp/sinir.py`:

- **Statutes**: `uk_search_legislation` searches the text in the statute's own words and returns sections. The site
  finds the Acts (exact phrase, then title, then word pairs, then all words); the contents page of the best Acts marks
  the sections that hold the words. With `act` the search stays inside one Act. `uk_get_provision` reads one
  provision's official text, today or on a past date, with its extent and the amendments that the published text does not
  show yet; `uk_get_contents` lists an Act's provisions.
- **Case law**: `uk_search_caselaw` covers the UK Supreme Court (case names, citations and issues; the site does not
  search the judgment text) and, in full text, the Employment Appeal Tribunal and the Upper Tribunal; first instance
  employment and property tribunals on request. `uk_get_decision` gives the full text by id or neutral citation.
- **Not covered**: the Court of Appeal, the High Court, the House of Lords and the courts of Scotland and Northern
  Ireland. Every case law result says so and links to the official search.

The measured items in `arthur-tr-hukuk-mcp/arama_kalemleri.json` (`arka_uc: "uk"`) run in the daily accuracy job.

## Turkic States (`turkic_`): regional umbrella, starting with Kyrgyzstan (`kg`) (T122)

Five fixed tools (`turkic_guide`, `turkic_search_legislation`, `turkic_get_provision`, `turkic_search_caselaw`,
`turkic_get_decision`) route by the `country` parameter to per-country sub-modules under
`turkic-states-mcp/countries/<iso2>/`, keeping the gateway tool count flat as more Turkic states join (`az`, `kz`,
`uz`, `tm` planned). All live, no index, no key, every request through `arthur-tr-hukuk-mcp/sinir.py`:

- **Kyrgyzstan (`country="kg"`) legislation**: Centralized Bank of Legal Information of the Ministry of Justice
  (`cbd.minjust.gov.kg`, Russian and Kyrgyz consolidated texts, historical editions via `as_of`, single-article
  extraction and Law No. 241 norm hierarchy), National Bank banking supervision regulations (`www.nbkr.kg`, RU/KG/EN),
  and official state newspaper Erkin-Too (`erkin-too.kg`, laws and decrees).
- **Kyrgyzstan (`country="kg"`) case law**: Constitutional Court of the Kyrgyz Republic (`constsot.kg`, WP REST API
  with live PDF text extraction), Court of the Eurasian Economic Union (`courteurasian.org`, case cards and live PDF
  judgments and advisory opinions), and Supreme Court Plenum / Constitutional Court entries indexed in CBD
  (`court="cbd_plenum"`).
- **Not covered**: Kyrgyzstan general court portals (`portal.sot.kg`, `act.sot.kg`, `sot.kg`) time out on TCP from
  outside Kyrgyzstan. Every case-law response states this plainly in TR, AZ and EN with the official link.

The measured items in `arthur-tr-hukuk-mcp/arama_kalemleri.json` (`arka_uc: "turkic"`) run in the daily accuracy job.

## Removed sources (T099, T103, T105, A171; 2026-12)

On 9 December 2026 every research tool was probed live once. Tools that gave no text, answered every call with the
UYARI line or read no decision left the endpoint (decision A137); the code stays in the repository, so nothing the
remaining tools share was touched:

- **Poland (`pl_`, five tools)**: the Sejm API search sat behind its firewall ("Request Rejected", unparseable
  JSON), the text came as raw HTML, and the local index covered 2015 to 2026 only.
- **Israel (`il_`, two tools)**: the official source gave the reference, not the text. (Switzerland left on the
  same ground and came back with T115, see above.)
- **Netherlands**: `nl_search_legislation` (links only, no tool read the text) and `nl_search_caselaw` (a local
  index of summaries for three weeks of October 2026); the other three Dutch tools left with T105. (Back with
  T115 under the same names, live; see above.)
- **France**: `fr_search_case_law` and `fr_get_case_decision` stay in the code and are listed again once the PISTE
  credentials exist.
- **Turkish institution keys (13)**: `epdk_sicil` (upstream format error and quota), `ibk` (empty index; the
  Gazette search `tr_resmi_gazete_tara(tur="ibk")` reads the same decisions live), `kik` and ten link only sports
  keys (`fifa`, `uefa`, `isvicre_federal`, `tff_uck`, `tff_etik`, `tff_kulup_lisans`, `tff_doping`, `gsb_tahkim`,
  `wada`, `tdmk`). A desk released before the change that still sends one of them gets a three language answer
  ("Arthur does not read this source") with the official page and, for `ibk` and `kik`, the live Gazette path;
  never data.

- **Czechia (`cz_`, T103)**: e-Sbírka lists the fragments of the current Civil Code version without text.

On 10 December 2026 the remaining foreign sources were probed again with the same yardstick as the Turkish tools:
the lawyer's question, searched in the source, must bring the relevant act or decision near the top, and its full
text must come back. Where the text came back but the search did not find the question's act, the source left too
(T105, decision A150):

- **Azerbaijan (`az_`)**: amending laws ahead of the Labour Code itself; a question sentence found nothing.
- **Austria (`at_`)**: the first hit a section repealed in 2018; case-law hits were legal propositions. (Back with
  T115, see above: version in force always asked for, judgments instead of propositions.)
- **Spain (`es_`)**: a question sentence found nothing; one word put an expired 1982 decree first.
- **Finland (`fi_`)**: the index holds 2025 and 2026 only; the Employment Contracts Act was not found.
- **United Kingdom (`uk_`)**: title search; the Employment Rights Act 1996 was not in the first five.
  (Back with T112, see above: search inside the text, results by section.)
- **European Union (`eu_`)**: title search only; a question sentence found nothing.
- **Japan (`jp_`)**: the Labour Contracts Act was not among the hits for "dismissal".
- **Germany**: `de_gesetz_ara`, `de_norm_getir` (law names only) and the two RII tools (no keyword search).
- **United States**: the three CFR tools (first hit a section that ended in 2018).
- **Netherlands (`nl_`, decision A151)**: no search with the question; decisions only by date, court and area
  filters or by ECLI. (Back with T115, see above: text search on wetten.overheid.nl and rechtspraak.nl.)
- **Kazakhstan (`kz_`, decision A151)**: no search; an act only by its state registration number.

On 11 December 2026 the sources that are not in Arthur's source claim left too (decision A171); the code stays:

- **Ireland (`ie_`, four tools)**: Acts from 2015 on only, as first enacted, with no amendment applied.
- **Germany**: the six NeuRIS legislation tools (above); the case law tools stay (the Bundestag DIP tools left on 15.12.2026).
- **Legal scholarship (`scholar_`, six tools)**, **resource contracts (`contracts_`, nine tools)** and **LEI
  (`gleif_`, four tools)**. `tr_sirket_ara` keeps its own GLEIF lookup for Turkish companies.
- **Turkish institutions**: `kgk` (two subpages of the KGK decisions page were not read in the 11.12 check) and the
  TİTCK circulars (`tr_kurum_karari_ara(kurum="titck", tur="genelge")`; most attachments are scanned PDFs without a
  text layer). TİTCK's three registry lists stay. Both answer with the three language "Arthur does not read this
  source" line and the official page.

The United States (`us_`, T100) and Italy (`it_`, T101) were on the T099 list and were rebuilt to bring full text
instead. A removed source comes back when it searches the official source, brings the full text, passes a measured
item in the live accuracy test and keeps the institution hook limits (`docs/SOURCES.md`).

## Indexes

Only the Turkish index is seeded at boot (T105 took Spain, Finland and the Netherlands out of the gateway, A171
Ireland; the Netherlands came back with T115 as live search, no index); the rest are queried upstream or built at boot from update files. The indexes are built on a
workstation and baked into the image at `baked/<jurisdiction>.db`:

    python crawl.py --embed          # in each jurisdiction directory
    # copy each finished index to baked/<directory>.db, e.g. baked/arthur-tr-hukuk-mcp.db
    flyctl deploy                    # full image (Dockerfile); start.sh seeds from baked/

Crawling is a maintenance task, not something a booting container does. Baking
the databases in means a machine is never healthy-but-empty, and the corpus can
never drift away from the code that was tested against it. `start.sh` still
falls back to crawling when no baked index is present, and says which it used:
`indexes present: N/M`.

What the baked indexes hold and when they were last crawled, from the live `status` of
2026-11-13. These rows go stale: the current values are in `status` (`last_crawl`,
`index_coverage`, `local_index`), and this table is updated with every refresh. The exact
command line of a past run was not recorded; the command below is the `crawl.py` call that
gives the scope `status` reports, for the Turkish index the refresh that adds new decisions
(run in the index's directory; add `--embed` to compute vectors where a key is set, the
Turkish index is vectorised on the machine at boot).

| Index | Command | Scope | Documents | Last crawl |
|---|---|---|---|---|
| `arthur-tr-hukuk-mcp` | `sh tazele.sh` (new decisions per regulator, Rekabet text, `--pack`) | Rekabet, EPDK, BTK, SPK, BDDK, KVKK, Sigorta Tahkim; ranges per regulator in `local_index.by_kurum` | 19,627 | 2026-11-12 |
| `nl-rechtspraak-mcp` | `python crawl.py --from 2026-10-05 --to 2026-10-25` | decisions 2026-10-05..2026-10-25, summaries | 7,050 | 2026-10-26 |
| `pl-sejm-mcp` | `python crawl.py --publisher DU --from 2015 --to 2026` | Dziennik Ustaw 2015-2026: titles, type, issuer, keywords | 28,313 | 2026-11-09 |
| `ie-statutebook-mcp` | `python crawl.py --from 2015 --to 2026` | Acts 2015-2026, as enacted, full text | 505 | 2026-11-09 |

### Index updates

Regulator decisions are append-only: a decision is unique by its `ref`, does not change once
published, and new ones are added. The one exception is Rekabet, which lists a decision by its
title first and publishes the reasoned text later (the body is updated once). So the Turkish
index is refreshed without a full image:

- [`.github/workflows/kurum-taramasi.yml`](.github/workflows/kurum-taramasi.yml) runs on Mondays
  and Thursdays at 03:30 UTC (most boards meet on Thursdays; Monday leaves about four days for
  publication and finishes before the weekly audit at 06:00 UTC), or by hand (`kuru`: report
  only; `kurum`: only these regulators, comma separated, e.g. `bedk`, so a newly added source is
  searchable within minutes instead of after the full run of about an hour; its summary carries
  `secim`, and the weekly audit reads the last run without it). There is no baked index on
  GitHub's machines; a small registry on the `veri/ek` branch
  (`arthur-tr-hukuk-mcp/ek/kayit.json.gz`: every known ref, and the Rekabet decisions still
  without text) stands in for it. [`arthur-tr-hukuk-mcp/ek_tarama.py`](arthur-tr-hukuk-mcp/ek_tarama.py)
  runs the same `crawl.py --only-new` path (a ref it does not know is new, whatever its decision
  date: the lists are in publication order) and the Rekabet text backfill, with page limits sized
  for two runs a week and at least one second between two requests to the same host. A regulator
  that fails does not stop the others. The new and corrected documents go into one file, e.g.
  `arthur-tr-hukuk-mcp/ek/2026-11-13.jsonl.gz` (gzipped JSON lines, written once); the job
  commits it and the registry to `veri/ek` (never to `master`) and starts the deploy. The job
  that parses the regulators' pages and PDFs has read-only permissions; writing and deploying
  are separate jobs.
- The deploy ([`fly-dagitim.yml`](.github/workflows/fly-dagitim.yml)) brings only
  `<backend>/ek/*.jsonl.gz` and the registry from `veri/ek` into the build, as regular files,
  checked by format ([`.github/dagitim/ek_getir.py`](.github/dagitim/ek_getir.py)), and labels
  the image `gh-<commit>-ek-<data commit>`. No branch: it deploys without updates. A branch it
  cannot read, or a file that fails the check: the deploy stops, so the index never silently
  falls back. The live check then also requires that no local index lost documents.
- At boot `start.sh` applies the files on top of the copied index with [`indeks_ek.py`](indeks_ek.py),
  in the background, before filling missing vectors. Applying is idempotent and incremental (103
  Turkish documents: 0.5 s; rebuilding the search tables instead took 72 s and a 932 MB WAL). A
  document whose title or body changed loses its vector and gets a new one in the same pass; one
  whose date, citation or other metadata alone was corrected keeps it. A broken, truncated or
  foreign file is skipped and logged. `status` shows `index_updates` (files, documents, latest).
- The run's summary and an annotation titled `kurum-tarama-ozet` carry it as JSON: new decisions,
  newest decision date, requests and errors per regulator.

The format fits every local index (they share `retrieval.Index`):
`python indeks_ek.py uret --taban <live base> --yeni <refreshed copy> --ad <directory> --cikti <dir>`
turns a workstation refresh of an index into an update file, and
`python indeks_ek.py karsilastir <base + updates> <refreshed copy>` checks that the two are the
same. Only the Turkish regulators are crawled on a schedule.

A full image is needed only when the base is rebuilt (or the Python base image changes): apply
the branch's updates to a copy of the base, refresh it (`tazele.sh`), bake it, regenerate the
registry from it (`python ek_tarama.py kayit`), and reset `veri/ek` to the registry alone.
Updates accumulate until then (Turkish decisions: a few MB of text a month).

### Code-only deploys

A full image carries the indexes, so every full deploy uploads about 2.3 GB of build
context. Most releases change only code. [`Dockerfile.code`](Dockerfile.code) starts
from the last full image in the app's registry and copies the code over it, so the
upload is a few megabytes and a deploy takes minutes:

    git worktree add --detach ../deploy origin/master   # clean checkout: no baked/
    cd ../deploy
    flyctl deploy . --dockerfile Dockerfile.code --depot=false --image-label <label>

Run it from a clean checkout: `*.db` files are ignored by git, so a fresh worktree has
no `baked/` and nothing large is sent. `--depot=false` uses Fly's own builder, which
pulls the base image from the app's registry. `Dockerfile.code` also runs the same
pinned `pip install` line as `Dockerfile` (`tests/test_paketler.py` keeps them equal):
a new or changed Python package is fetched by the builder, so it ships with a
code-only deploy too. Build a full image (`Dockerfile`) only when the indexes or the
base Python image change, then use its tag from then on:
`--build-arg BASE=registry.fly.io/arthurlegal-mcp:<full-image-tag>`.
Files deleted from the code since the base image stay in the image until the next
full build.

### Automatic deploys

[`.github/workflows/fly-dagitim.yml`](.github/workflows/fly-dagitim.yml) runs the
code-only deploy above on GitHub's machines: when the tests pass on a push to
`master`, it deploys that commit (only if it is still the tip of `master`, so an
older commit never lands over a newer one), then checks the live server with
[`.github/dagitim/canli_denetim.py`](.github/dagitim/canli_denetim.py): every running
machine is on the new image, the tool counts did not drop, the desk page matches the
commit, the calculation cards answer. If a check fails it redeploys the previous
image and opens an issue. If Fly's builder does not start, the build is tried once
more and then made on the GitHub machine itself
([`.github/dagitim/dagit.sh`](.github/dagitim/dagit.sh)); a failure after the build
is not retried. Every step after the deploy has its own time limit (deploy 30 min,
live check 15, rollback 25), and together they fit inside the job's limit, so a
hung step can never cut the rollback or the issue short: on 22 November 2026 a
machine update request hung for 73 minutes and the job limit alone stopped the
rollback halfway (issue #84). The rollback is tried three times, 60 s apart, in
case the cut deploy's machine lease has not expired yet. It needs the repository secret `FLY_API_TOKEN`, a deploy
token scoped to this app (`flyctl tokens create deploy -a arthurlegal-mcp`). A
manual run (Actions, "Fly dağıtımı", Run workflow) redeploys `master`; tick
"Araç sayısı bilerek azaldı" when a release removes tools on purpose. Full images
are still built by hand.

`hybrid`, the default search mode, ranks keyword and meaning matches together,
but not blindly. When the keyword channel found every word of the query, both
count; when it matched only some of the words -- the usual case for a question
asked in plain words -- the ranking is by meaning and the keyword matches only
fill a short list. A query that is a document's identifier (an ECLI, a BOE id)
lists that document first. Each response says which happened
(`retrieval.keyword_match`, `retrieval.ranking`, `retrieval.exact_ref`). The rule
comes from a 120-query known-item measurement over the six local indexes
(2026-10-09). `mode: "lexical"` and `mode: "semantic"` still give either channel
alone. With numpy installed (the image has it) the semantic scan is about six
times faster; without it the ranking is the same.

## Changes since 1.15.0 (next release)

- T099 (A137): sources that gave no text in the 9 December 2026 live probe left the endpoint (see
  [Removed sources](#removed-sources-t099-t103-t105-a171-2026-12)): Poland, Switzerland and Israel, two Dutch tools, the two
  Judilibre tools while PISTE is not configured, and 13 Turkish institution keys. Sixteen jurisdictions; 27
  institutions, all returning decisions. The deploy check accepts that the Polish index leaves `status`; any other
  index leaving is still an error. Deploy by hand with "Araç sayısı bilerek azaldı". Tool counts 160 to 147
  on `/mcp`, 134 to 121 on `/directory/mcp`, 154 to 141 on `/openai/mcp` (the counts above also catch up with the
  three United States Code tools of T100).
- T103 (10.12.2026): Czechia (`cz_`, three tools) left the endpoint: e-Sbírka lists the fragments of the current
  Civil Code version without order or text, and the court tool has no text search. Fifteen jurisdictions. Tool counts
  147 to 144 on `/mcp`, 121 to 118 on `/directory/mcp`, 141 to 138 on `/openai/mcp`; the deploy check accepts that
  the `cz` index leaves `status`.
- T105 (A150, 10.12.2026): sources whose text came back but whose search did not find the question's act left the
  endpoint: Azerbaijan, Austria, Spain, Finland, United Kingdom, European Union and Japan, the German law-name search
  and norm fetch (`de-gii-mcp`) and the two RII tools, and the three United States CFR tools; then (A151) the Netherlands and Kazakhstan, which have no search with the
  question. Six jurisdictions. Tool counts 145 to 102 on `/mcp`, 119 to 76 on `/directory/mcp`, 139 to 96 on `/openai/mcp` (counted from the live
  lists of 10 December, 161, 135 and 155 before T099; the T099 and T103 lines above are one short); the Spanish,
  Finnish and Dutch indexes are no longer seeded or crawled at boot, and the deploy check accepts that their indexes leave
  `status`.
- A171 (11.12.2026): sources that are not in Arthur's source claim left the endpoint: Ireland (`ie_`), the six German
  legislation tools, `scholar_`, `contracts_`, `gleif_`, the KGK institution key and the TİTCK circulars. Five
  jurisdictions. Tool counts 102 to 73 on `/mcp`, 76 to 47 on `/directory/mcp`, 96 to 67 on `/openai/mcp`; the Irish
  index is no longer seeded or crawled at boot, the scheduled crawl no longer reads TİTCK circulars, and the deploy
  check accepts that the `ie` index leaves `status`. Deploy by hand with "Araç sayısı bilerek azaldı".

## Changes since 1.14.0 (1.15.0)

- Turkish backend 0.10.0: `tr_kurum_karari_ara`, `tr_kurum_karari_getir` and `tr_kurum_listesi` cover six more
  sources (nineteen in all): the Supreme Election Council (YSK, its plain lists; the CAPTCHA search is not used), the
  Public Servants Ethics Board and the Council of Judges and Prosecutors (published selections, with a scope line),
  the Ministry of Justice's Turkish translations of ECtHR decisions on Türkiye (the source line says the binding text
  is on HUDOC and quotes the translation's own note), Assembly bills, committee reports and adopted laws (entry into
  force only from the Official Gazette, never the adoption date), and a local index of unification of case law
  decisions built only from the Gazette. `tr_resmi_gazete_fihrist` and `tr_resmi_gazete_tara` take `tur="ibk"`;
  `tr_mevzuat_gerekce` takes `kanun_no` and falls back to the Assembly when mevzuat.gov.tr has no gerekçe. No new tool;
  the tool counts of `/mcp`, `/directory/mcp` and `/openai/mcp` are unchanged, and `/openai/mcp` lists the same
  sources. See `arthur-tr-hukuk-mcp/CHANGELOG.md` and `arthur-tr-hukuk-mcp/docs/SOURCES.md`.

## Changes since 1.13.0 (1.14.0)

- Turkish backend 0.9.0: `tr_kurum_karari_ara`, `tr_kurum_karari_getir` and `tr_kurum_listesi` cover five more
  bodies (thirteen in all): TİHEK, the TBB Disciplinary Board, the RTÜK Supreme Council and the Court of Accounts
  Appeals Board are searched live; the Advertising Board's bulletins are a local index that grows through the
  `veri/ek` append path. `tr_kurum_listesi` says for each body whether it is live, a local index or both. No new
  tool; the tool counts of `/mcp`, `/directory/mcp` and `/openai/mcp` are unchanged, and `/openai/mcp` lists the
  same bodies. See `arthur-tr-hukuk-mcp/CHANGELOG.md` and `arthur-tr-hukuk-mcp/docs/SOURCES.md`.

## Changes since 1.12.1 (1.13.0)

These went live after 17.11.2026 while the number stayed 1.12.1; 1.13.0 names them:

- New tool `al_dosya` (desk only) and the `dosyalar` field of `al_masaya_yaz`: files the lawyer asks for are built
  for the desk and downloaded there; nothing is stored on the server. Not on `/directory/mcp`.
- The endpoint's instructions: on a desk chat the first tool of every message is `al_masada_basla`; after
  delivering, Claude writes a two or three sentence summary in the chat, so an answer is never lost.
- `/openai/mcp` carries the desk hand-over tools (`al_masada_basla`, `al_masaya_yaz`) as well.
- Turkish backend 0.8.2: the KVKK certificate chain fix (see `arthur-tr-hukuk-mcp/CHANGELOG.md`).
- Desk copy 3.4.0 to 3.5.6.

## Configuration

| Name | Kind | Purpose |
|---|---|---|
| `EMBEDDINGS_API_KEY` | secret | Voyage AI key. Required for semantic search. |
| `EMBEDDINGS_URL` | env | `https://api.voyageai.com/v1/embeddings` |
| `EMBEDDINGS_MODEL` | env | `voyage-4-lite` -- multilingual, 1024-dim |
| `EMBEDDINGS_DAILY_TOKENS` | env | daily embedding budget in tokens, per machine, Türkiye day (UTC+3): questions, rerank candidates and decisions read into the cache all count. Once spent, no embedding request is sent until midnight; searches answer from the keyword channel and `retrieval` says why. Unset or `0`: no cap (local installs). A value that is not a whole number keeps embeddings off and says so. Set by a lead from the Voyage bill; with two machines the day's total is twice the value |
| `DE_ELI_URL` | env | German backend; `off` to disable |
| `PISTE_CLIENT_ID`, `PISTE_CLIENT_SECRET` | secret | France: the Arthur PISTE application (Légifrance, Judilibre). Set by a lead only. Without it the codes and Conseil constitutionnel answer from the DILA open data index |
| `PISTE_KEY_ID` | secret | France: optional API key of the same application (Judilibre `KeyId` header) |
| `PISTE_ENV` | env | `sandbox` for PISTE's test environment; unset for production |
| `FR_PISTE_RPS` | env | France: requests per second through PISTE; only narrows the source limit (at least 2 s between requests for the whole server, `sinir.py`), a higher value is ignored. Unset: the limit alone |
| `IT_DIZIN_INDEX` | env | Italy: path of the Normattiva article index (default `it-normattiva-mcp/data/index.db`, built at boot from `it-normattiva-mcp/ek`) |
| `FR_DILA_INDEX` | env | France: path of the DILA open data index (default `fr-piste-mcp/data/index.db`, built at boot from `fr-piste-mcp/ek`) |
| `EQANUN_PROXY` | env | Azerbaijan: e-qanun.az is reached through `az-relay` (Frankfurt, private network only), because it does not answer from Amsterdam |
| `SEMANTIC_RESIDENT_MB` | env | memory budget for vectors kept as float16 (all indexes together; `0` or unset = read from SQLite per query). Hosted: `160` on 1 GB machines (meaning searches ~30-50% faster); at 512 MB keep `0`, the SQLite page cache needs that memory more (with 141 MB of vectors, Turkish and Polish searches slowed from ~1.2 s to 7-8 s) |
| `EPDK_ISITMA` | env | EPDK decision lists fetched once in the background after boot, one request every 4 s (~131 per machine, at most 30 a minute for two machines), so the first `tr_kurum_karari_ara(kurum="epdk")` does not wait ~40 s; a list past its 6 h lifetime is served while it is refreshed the same way. Unset: on only under `MCP_TRANSPORT=http` (the hosted image); `0` off, `1` on |
| `SAYAC_URL` | env | Usage counter endpoint, `https://arthurlegal.ai/api/sunucu-sayac` (`fly.toml`). See "Kullanım sayacı" |
| `SAYAC_ANAHTARI` | secret | Bearer key of that endpoint (same value as the site Worker's `SUNUCU_SAYAC_ANAHTARI`). Set by a lead only. Unset: the counter is off |

A document holds exactly one vector (`vecs.doc_id` is the primary key), so
changing `EMBEDDINGS_MODEL` does not add a second vector -- the next embedding
run overwrites the old one. Until it does, queries find no vectors for the new
model and semantic search reports itself off. That is deliberate: bge-m3 and
voyage-4-lite are both 1024-dimensional, so mixing them would raise nothing and
rank by distances computed across two unrelated vector spaces.

Without a key the server still answers, on BM25 and fuzzy matching, and every
response says `semantic: "off"` rather than passing a keyword match off as a
conceptual one.

## Kullanım sayacı (T107)

Canlı uygulama gün başına kimliksiz toplamlar sayar (`sayac.py`): her uçta (`mcp`, `dizin`, `openai`)
kaç oturum açıldığı ve hangi aracın kaç kez çağrıldığı ve hata verdiği, kaba istemci ailesiyle
(`claude`, `chatgpt`, `al-kurulum`, `denetim`, `diger`). Bir satır yalnız `gun`, `uc`, `aile`, `tur`,
`ad`, `adet` alanlarıdır. IP, oturum kimliği, User-Agent metni, arama metni ve araç girdisi tutulmaz ve
gönderilmez; ham istemci adı ve User-Agent yalnız bu beş aileden birine çevrilir. Bizim canlı
denetimimiz (`.github/dagitim/canli_denetim.py`, User-Agent `ArthurLegal-dagitim`) `denetim` satırına
düşer. Gizlilik metni: [PRIVACY.md](PRIVACY.md) "Usage counts".

Her araç çağrısı ayrıca bir süre dilimine yazılır (`tur`: `sure-1`, `sure-2`, `sure-5`, `sure-10`,
`sure-30`, `sure-60`, `sure-100`, `sure-uzun`; sayı, saniye olarak üst sınırdır). Süre, isteğin sunucuda
işlendiği süredir: kaynak sitenin cevabını ve sıra beklemeyi içerir, kullanıcı ile sunucu arasındaki ağı
içermez. Tek çağrının süresi yazılmaz. Süreler sayımlardan ayrı pakette gider; site bu türleri henüz
tanımıyorsa yalnız süre paketi reddedilir, sayımlar eksilmez.

- **Nasıl çalışır:** her makine bellekte sayar; 10 dakikada bir ve kapanma sinyalinde (en çok 3 sn)
  toplamları `SAYAC_URL`'ye `Authorization: Bearer <SAYAC_ANAHTARI>` ile gönderir. Gönderilemeyen
  paket aynı gönderim numarasıyla yeniden denenir (Worker aynı numarayı ikinci kez saymaz). Bellek
  4.900 satırla sınırlıdır. İstek yolunda yalnız bir sözlük artırımı vardır; sayaç hata verirse yanıt
  aynen gider, stderr'e tek satır düşer. Açıkken yanıtlar ve başlıklar bayt bayt aynıdır
  (`tests/test_sayac.py`).
- **Ne zaman açık:** yalnız `FLY_APP_NAME` `arthurlegal-mcp`, `SAYAC_URL` https adresi ve
  `SAYAC_ANAHTARI` gizli değeri birlikteyken. Yerelde, CI'da, testlerde ve denetim logu test
  uygulamasında hiçbir yere bir şey gitmez.
- **Nasıl okunur:** sayılar sitenin D1 veritabanında (`arthurlegal-sayac`, tablo `sunucu_gunluk`),
  okuma ucu yoktur. Cloudflare hesabında yetkili biri salt okuma sorgusuyla bakar (`arthurlegal-site`
  README, "Kullanım sayaçları").
- **Nasıl kapatılır:** hızlı yol `fly secrets unset SAYAC_ANAHTARI` (makineler yeniden başlar, sayaç
  kendini kapatır); tam yol bu değişikliği geri alan commit.

## Denetim logu (yalnız test uygulaması)

`AUDIT_LOG=1` ile açılan ağ geçidi, modelin "Madde kontrolü: … okundu" beyanını bağımsız bir
kayıtla karşılaştırmak için her araç çağrısını tek satırlık bir JSON kaydı olarak HER ZAMAN
standart hata (stderr) akışına yazar: fly logs stdout ile stderr'i birlikte toplar, stdio'da
protokol kanalı (stdout) temiz kalır. Kayıt satırları `{"olay":` ile başlar; tüketiciler bu öneke
göre süzer (stderr'de sunucunun başka satırları da vardır). Ayrıntı: `denetim.py`.

- `olay: "cagri"`: `ts`, `session_id`, `request_id`, `tool`, `params`, `resolved`
  (`tr_mevzuat_madde_getir`: kanun/madde/ok/mulga/durum; `durum` arka ucun ham madde durumu,
  `mulga` yalnız `durum == "repealed"`; `tr_mevzuat_getir`: kanun/mevzuat_id), `pages` (sayfa,
  toplam, ilk-son madde), `mulga`, `status` (ok, partial, error, rate_limited, upstream_blocked,
  unavailable), `duration_ms`, `sure_siniri_asildi` (≥ 100 sn: Claude.ai çağrıyı keser),
  `backend_version`, `returned` (bütün araçlarda modele giden metnin sha256'sı ve ilk 300
  karakteri), `kimlikler` (sonuç listelerindeki kayıtların `document_id`, `karar_id`, `ref`,
  `esas_no`, `karar_no`, `citation` gibi kimlik alanları, en çok 100; başlık ve metin yok).
- `olay: "iptal"`: `notifications/cancelled`; çağrıyla `session_id` + `request_id` ile eşleşir.
- Maskeleme yok: `params` arama metni dahil argümanların olduğu gibi kopyasıdır. Gizlenen her
  alan ölçülemeyen bir davranış olurdu ("aradım, bulamadım" beyanı, arama sonucundan atıf).
  İstemcinin `session_id`, `request_id`, `reason` metinleri en çok 200 karakter yazılır.
- Dönen metnin tamamı değil sha256 + ilk 300 karakteri yazılır: metni kesin tanımlar, aynı
  parametrelerle yeniden getirilebilir, log satırını şişirmez. Kaynak sonradan değişirse eski
  metin geri gelmez; fark yalnız özetten görünür.
- Yalnız açıkken `initialize` yanıtı `Mcp-Session-Id` başlığı taşır (kimlik doğrulanmaz,
  bilinmeyen kimlik reddedilmez). Kapalıyken başlık yoktur, yanıtlar bayt bayt aynıdır.

**Herkese açık uygulamada kapalı kalmalı.** Yalnız ayrı test uygulamasında ve yalnız sentetik
sorularla (atıf sınav kümesi): sunucu kimlik doğrulamasız, adrese gerçek dosya bilgisiyle bağlanan
olursa o bilgi de kayda girer. `AUDIT_LOG` tanımsız ya da `1` dışında bir değerse kayıt kapalıdır.

Canlı uygulamada açılmaz: `FLY_APP_NAME` `fly.toml`'daki ad (`arthurlegal-mcp`) iken `AUDIT_LOG=1`
yok sayılır, stderr'e tek satır uyarı düşer ve sunucu kayıtsız çalışmayı sürdürür. Açıkken
`/directory/mcp` sunulmaz, yalnız `/mcp` kalır: test uygulamasında dizin trafiği yoktur ve o yolun
araçları sarılmadığından çağrıları kayda girmez, ölçümü yanıltırdı. [PRIVACY.md](PRIVACY.md)'deki
"writes no request logs" beyanıyla çelişmez: o beyan canlı uç noktalar (`arthurlegal-mcp.fly.dev`)
içindir ve kayıt orada hiç açılmaz.

Test uygulaması [`fly.denetim.toml`](fly.denetim.toml) ile kurulur. Dosya `fly.toml`'ın kopyasıdır,
yalnız dört satırı farklıdır: ad, boştayken durma (iki satır) ve TKGM makine sayısı. Ayrılmadığını
`tests/test_denetim.py` sınar. Uygulama canlıyla aynı Fly organizasyonunda açılır; böylece
`Dockerfile.code` canlının taban imajını kullanır, `az-relay` iç ağdan erişilir.

    fly apps create arthurlegal-mcp-denetim
    fly secrets set AUDIT_LOG=1 EMBEDDINGS_API_KEY=<voyage-anahtarı> -a arthurlegal-mcp-denetim
    flyctl deploy . -c fly.denetim.toml --dockerfile Dockerfile.code --depot=false

Doğrulama: loglarda `denetim logu AÇIK` satırı görünür, `/directory/mcp` 404 döner. Makine boştayken
durduğundan ölçümden önce `fly machine start -a arthurlegal-mcp-denetim` ile kaldırılır; yoksa ilk
çağrı başarısız sayılır. `fly logs` yalnız yakın geçmişi gösterir, ölçüm süresince kayıtlar dosyaya
alınır:

    fly logs -a arthurlegal-mcp-denetim | grep '{"olay":' > denetim-kaydi.jsonl

## Veri zarfı (KTR-25, varsayılan kapalı)

`MCP_VERI_ZARFI=1` iken araç sonucunun modele giden metni bir JSON zarfına girer; model dış kaynaktan gelen
metni talimat değil veri olarak görür. Değişken yoksa ya da `1` dışında bir değerse yanıtlar bayt bayt
aynıdır. Açıp açmama kararı ölçümden sonra verilir. Ayrıntı: `mcpcore.py`, "Veri zarfı"; testler:
`tests/test_veri_zarfi.py`.

- Alanlar, bu sırayla: `veri_zarfi` (biçim sürümü, 1), `not` (sabit kısa cümle, Türkçe ve İngilizce), `arac`,
  `kaynaklar` (sonuçtaki adres alanlarının http(s) adresleri, en çok 20), `alinma_zamani` (sonucun döndüğü an,
  UTC), `sha256` (`icerik`'in anahtarları sıralı, boşluksuz JSON'unun UTF-8 özeti), `icerik` (değiştirilmeden).
- Sunucunun kendi yönergesi: sonucun en üst düzeyinde `onay_gerekli`, `kart`, `talimat`, `uyari`, `UYARI`,
  `uyari_diller`, `uyari_3d`, `warning`, `sonraki_adim`, `next_step`, `hint` ya da `kural` varsa (tkgm onay kartı, UYARI satırı;
  Fransa, Almanya ve İspanya UYARI'yı `warning`'de verir) bunlar `arac`'tan sonra `sunucu_yonergesi` alanına
  kopyalanır; alanın kendi notu uygulanacağını söyler, `icerik` ve `sha256` değişmez. Sonuç listelerinin
  içindeki alanlar dış kaynağındır, alınmaz. Sonucunu JSON metni olarak döndüren araçta (tkgm; `Tool.json_metin`)
  yönerge ayrıştırılmış metinden okunur, `icerik` metin olarak aynen kalır; işaretsiz araçta metin sonuç kaynağın
  metni sayılır, yönerge okunmaz. `note`, `not`, `sonraki` gibi genel adlar yalnız `mcpcore._NOT_ALANLARI`'nda
  sayılan araçlarda yönergedir (örneğin `tr_mevzuat_madde_getir`'in atıf kuralı). Yeni araç eklenince alanı
  sunucunun kodu yazıyorsa oraya eklenir; eklenmezse not `icerik`'te kalır. Liste ağ geçidinin önekli adlarıyladır:
  arka uç tek başına çalışırken bu genel adlar `icerik`'te kalır.
- Yönergeye çıkan metin süzülür, çünkü sunucunun cümlesine dış metin karışabilir: adres yalnız ana adresine iner
  (`https://www.resmigazete.gov.tr/`; yol ve sorgu serbest metin taşıyabilir), araca verilen uzun ya da çok
  kelimeli metin ve harfli kimlik `…` olur. Süzgeç birebir eşleşmeye bakar; araç argümanı değiştirip notuna
  yazıyorsa yakalamaz, o not `_NOT_ALANLARI`'na eklenmez. Tam adres `kaynaklar`'da ve `icerik`'te durur. Onay kartı ve talimatı sabit metindir,
  aynen çıkar.
- Hata sonucu da zarflanır, çünkü hata metni dış kaynaktan parça taşıyabilir (yanıtın ilk karakterleri, HTTP
  gerekçesi). Hata sonucu: aracın fırlattığı hata (`isError` kalır) ve en üst düzeyinde dolu `error`,
  `unavailable` ya da `upstream_blocked` taşıyan sonuç. Zarfın `not`'u bunun bir hata yanıtı olduğunu, hata
  metninin anlamak için okunacağını, içindeki talimatın uygulanmayacağını ve verinin hafızadan doldurulmayacağını
  söyler. `sunucu_yonergesi` her zaman vardır: `"hata": true`, UYARI satırı ve sunucunun denetim alanları
  (`error_code`, `retry`, `retry_after_s`, `unavailable`, `upstream_blocked`, `found`; yalnız biçimine uyan
  değer: doğru/yanlış, 0 ile 86400 arası saniye, harf-rakam kodu). `error` metni yönergeye çıkmaz, yalnız
  `icerik`'te kalır; `source_url` de çıkmaz, `kaynaklar`'da durur. Fırlatılan hatada bu alanlar hata metninden
  ayıklanmaz: hatayı fırlatan kod `McpError(..., yonerge={...})` ile verir, kaynak sınırına takılan çağrıda
  `SinirDoldu`'nun kendi alanlarından gelir. Araç çalışmadan dönen argüman hatası ve kapalı
  araç yanıtı zarflanmaz.
- Sonucunun en üst düzeyini dışarıdaki bir süreç kuran araçta (`Tool.dis_ust_duzey`; ağ geçidinde de-eli
  vekilinin `de_` araçları) en üst düzeyden yönergeye hiçbir alan çıkmaz ve sözlük sonuç hata zarfına girmez: o
  düzeyi kaynağın kendisi yazar. `kaynaklar` yine listelenir.
- Bu ayrım `tests/test_zehirli_yanit.py` ile sınanır: üç uçtaki (`/mcp`, `/openai/mcp`, `/directory/mcp`) her araç,
  ağı taklit eden zehirli bir JSON, XML ve HTML yanıtla ve 503 hatasıyla çağrılır (gerçek ağa çıkılmaz; tapu
  araçları zehirli bir GeoJSON dosyasıyla, bütün araçlar zehirli argümanlarla da). Zehir `sunucu_yonergesi`'ne çıkarsa ya da işaretsiz bir araç dış yanıtın en üst düzeyini
  olduğu gibi döndürürse test kırmızıdır. `/mcp`'de 46 araç taklit yanıttan hatasız sonuç üretir; ötekilerin
  (`tr_aym_*`, `tkgm_parsel_sorgula`, `ch_get_law`, `nl_get_*` gibi) yalnız hata yolu sınanır. Kapsam dışı: yerel indeksten okuyan araçlar (indeks testte boştur) ve
  ağa çıkmayan, sonucunu kendisi üreten araçlar.
- Zarflanmaz: `status`, masa araçları (`al_`), hesap kartları (`hesap_`) ve sonucunu
  sunucunun kendisi üreten beş araç: `tr_hukuk_arastirma_rehberi`, `tr_kurum_listesi`, `tkgm_baslangic`,
  `tkgm_harc_hesapla`, `tkgm_tarife_kalemi`. Bunlar dış kaynaktan veri getirmez; iki rehber
  (`tr_hukuk_arastirma_rehberi`, `tkgm_baslangic`) modele yol gösteren talimat taşır, zarf onu "uygulanmaz" diye
  işaretlerdi. Arka uç tek başına çalışırken (ArthurTapu yerelde, hesap ya da TR arka ucu ayrı) aynı araçlar
  öneksiz adlarıyla da muaftır. Görüntü blokları olduğu gibi gider; `structuredContent`
  değişmez.
- Zarflanan araç sayısı (`kalite/arac_parmak_izi.py`'nin sabit ortamında ölçüldü, araç listesi parmak izi
  kaydındakiyle aynı; de-eli kapalı olduğu için `de_` araçları sayıda yok, bağlıyken onlar da zarflanır):
  canlı kipte (`http`) `/mcp` 83 araçtan 68'i, `/openai/mcp` 77'den 62'si, `/directory/mcp` 57'den 53'ü;
  yerel kipte (`stdio`) `/mcp` 87'den 72'si, `/openai/mcp` 81'den 66'sı, `/directory/mcp` 57'den 53'ü.
- Denetim kaydı açıkken (`AUDIT_LOG=1`) `returned.sha256` zarflanmadan önceki metnin özetidir;
  `returned.zarf_sha256` modelin gördüğü zarfların `sha256` alanlarını taşır.
- Talimata benzeyen kalıp aranmaz, işaretlenmez: hukuk metni emir kipinde yazılır, yanlış alarm üretir.
- Açmadan önce: masa, `structuredContent`'i olmayan bir aracı doğrudan çağırdığında (`/openai/mcp`, `/directory/mcp`)
  metni JSON olarak okur (`arayuz/ortak/tasarim/al.js`, `veriAl`). Zarfı tanıyan `veriAl`
  arthurlegal-app4all#99'da; `arayuz/` kopyası o değişiklik birleşip eşitlenince (`sunucu/esitle.py`) zarfı
  açar. Eşitlenmeden zarf açılırsa masa zarfı veri sanar.

---

Source: [github.com/beerbottle90/arthurlegal-mcp](https://github.com/beerbottle90/arthurlegal-mcp) · License: [MIT](LICENSE); each backend folder carries its own copy.
