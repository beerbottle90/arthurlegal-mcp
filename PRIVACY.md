# Arthur MCP: privacy policy

Effective: 11 December 2026

This policy covers the hosted Arthur MCP endpoints:

- `https://arthurlegal-mcp.fly.dev/directory/mcp` (the profile listed in the Claude connector
  directory), and
- `https://arthurlegal-mcp.fly.dev/mcp` (the full endpoint used by the Arthur packages).

The service is operated by DATS Web3 Solutions, Inc. Contact details are at the end.

## In short

- There is no account, no sign-in and no cookie.
- The service receives only what Claude (or another MCP client) sends when it calls a tool:
  the tool's name and its arguments, such as search words, a statute number or a document
  identifier. It does not receive your conversation, your files or your Claude account details.
- It uses those arguments to query official legal sources and returns the result. Except for the
  German tools described below, it writes no request logs and does not store your
  search text after answering. To avoid repeating requests to official sources, it keeps recently
  fetched public documents in memory (Turkish statutes also on disk, see the table below)
  under their official identifiers (such as a law and article number) until they expire or the server restarts. Case law search answers (lists of public decisions) are kept in
  memory for up to seven days under a one way key made with a secret that changes at every restart, so the search
  text itself is not kept; another user who makes the same search may get the same list without its age. Each
  connection gets a random session label when it starts; the label is kept in memory for ten minutes only to share
  the Bedesten request limit fairly among users, and is never recorded.
- **Usage counts.** The service counts, per day, how many sessions start on each endpoint, with a
  coarse client family (Claude, ChatGPT, an Arthur install, other), how many times each tool is
  called and fails, and how many of those calls were answered within set time ranges (for example 2 to
  5 seconds). The time of a single call is not recorded. Only these totals are kept, in ArthurLegal's
  database at Cloudflare. No IP address, session identifier, user agent string, search text or tool
  argument is recorded. Our own deployment checks are counted separately.
- Do not put client names or other confidential facts into a request. Mask documents on your
  own computer first (for example with [ArthurMask](https://github.com/beerbottle90/arthur-mask)).

## What the service receives

When a tool is called, the service receives the JSON-RPC request: the tool name and the
arguments Claude chose for it. Claude decides what to put in those arguments based on your
conversation, so whatever you ask Claude to search for can reach the service as search text.

## How it is used

1. **To query the official source the tool is for.** The service sends that source only the
   parameters it needs (search words, identifiers, dates), from the service's server, not from
   your device. The sources are listed below.
2. **To rank results.** Ranking runs in the server's memory. When semantic search or semantic
   ranking runs, the search text is sent to Voyage AI to compute an embedding (a list of numbers
   that represents its meaning). Voyage AI handles it under its own
   [privacy policy](https://www.voyageai.com/privacy).
3. **Nothing else.** No profiling, no advertising, no sale or sharing of request data, and no
   use of it to train any model.

Public documents fetched from official sources may be added to the service's own index of
public legal documents so that later searches are faster. Nothing you send is added to it.

## Usage counts

The service counts, per day, how many sessions start on each endpoint, with a coarse client family
(Claude, ChatGPT, an Arthur install, other), how many times each tool is called and fails, and how many
of those calls were answered within set time ranges (for example 2 to 5 seconds). The time of a single
call is not recorded. Only these totals are kept, in ArthurLegal's database at Cloudflare. No IP address,
session identifier, user agent string, search text or tool argument is recorded. Our own deployment
checks are counted separately.

## Interactive views

In Claude, some results are shown as interactive views (an article card, a decision list and
the Arthur desk). The views are part of the service's response and run inside Claude, in
a sandbox. To start, each view loads one pinned open-source library (the MCP Apps client) from
the public CDN unpkg.com, so that CDN sees your device's connection data (such as its IP address)
under its own terms. A view sends nothing to the service on its own: it calls the same tools
Claude does, through Claude, and only when you act in it. Links in a view to official sources
(such as mevzuat.gov.tr) open only when you click them.

The cards keep no data after they are closed. The Arthur desk keeps a history on your device,
in its own browser storage: for each question, the question, the steps taken and Claude's answer,
for 90 days, after which it deletes them; the desk's History screen clears it at any time. While a
research is running, the desk also keeps that work on the device for 30 minutes, so another
conversation that opens the desk on the same device in that time shows it. Neither is sent to the
service.

## What is stored, and for how long

| Data | Stored? |
| --- | --- |
| Free-text search words | Not stored by the service, except by the German tools (next row). |
| German tools (`de_`) | The German backend caches official responses on the server's disk, keyed by the request address and its parameters (which include the search words): up to 1 hour for searches, 24 hours for single documents, 7 days for reference lists. It also keeps an audit line per call: time, tool name, a SHA-256 hash of the input (not the text), result size and status. Both sit on the server's temporary disk; the service uses no persistent storage, so they are erased when the server is redeployed. |
| Official identifiers of fetched public documents (law and article numbers, decision ids) | Kept in memory as cache keys, with the public document, until the entry expires or the server restarts; not written to disk or to logs (German tools: previous row; Turkish statutes and Resmî Gazete contents pages: next two rows). |
| Texts of Turkish statutes (`tr_`) | The official text, article tree and record of a statute that was asked for, and the time each was fetched, are kept on the server's disk for up to seven days, with references of Resmî Gazete acts that amend statutes (120 days), so that the same text is not requested again. No search text, article number asked for, user or session information is written. |
| Resmî Gazete contents pages of past days (`tr_`) | The official page and the time it was read are kept on the server's disk, so that the same page is not requested again; a page is refreshed after 30 days. No search text, user or session information is written. |
| Parcel identifiers and parcel data (land-registry tools, `/mcp` only) | Kept in memory for up to 24 hours, to avoid repeat requests to TKGM and to enforce its rate limits; never written to disk or to logs. |
| Request logs | The service writes none, apart from the German tools' audit line (see that row). Its host, Fly.io (primary region: Frankfurt, Germany), processes connection data such as IP addresses and timestamps to run its network, under the [Fly.io Privacy Statement](https://fly.io/legal/privacy-policy). |
| Index of public legal documents | Kept and refreshed; contains official publications only. |
| Arthur desk history | On your device only, in the desk's own storage: questions, steps and answers for 90 days, the running research for 30 minutes (see Interactive views). Not sent to the service. |

## Who else receives data

| Recipient | What it receives | Why |
| --- | --- | --- |
| Official legal sources | Search words and identifiers for that source | To answer the tool call |
| Voyage AI | Search text, when semantic search or ranking runs | To compute embeddings |
| Fly.io | Connection data (IP address, time) | Hosting |
| unpkg.com | Your device's connection data, when an interactive view opens | To load the MCP Apps client library |

The official sources are: for Türkiye, the Ministry of Justice's court-decision and legislation
services, the Constitutional Court, the Court of Jurisdictional Disputes, the Official Gazette and
26 regulators and public bodies (among them the Competition Authority, EPDK, SPK, BDDK, KVKK, BTK,
GİB and the Insurance Arbitration Commission; `tr_kurum_listesi` lists them all); NeuRIS and Open Legal Data
(Germany); DILA open data and Légifrance (France); the Federal Register and
govinfo (United States); Normattiva (Italy); Fedlex, and OpenCaseLaw, an open case law database
that is not an official publication (Switzerland); RIS, the Federal Chancellery's legal information
system (Austria); wetten.overheid.nl and rechtspraak.nl (Netherlands);
legislation.gov.uk, the UK Supreme Court and GOV.UK (United Kingdom); the Centralized Bank of Legal
Information of the Ministry of Justice (`cbd.minjust.gov.kg`), the National Bank (`www.nbkr.kg`),
Erkin-Too (`erkin-too.kg`), the Constitutional Court (`constsot.kg`) and the Court of the Eurasian
Economic Union (`courteurasian.org`) (Turkic States, Kyrgyzstan); HUDOC (European Court of Human
Rights); and GLEIF (legal entity identifiers, for the Turkish company lookup).

Only on `/mcp`, not on `/directory/mcp`: the land-registry (`tkgm_`) tools send parcel
identifiers or coordinates to TKGM Parsel Sorgu, and place names to OpenStreetMap Nominatim.

## Children

The service is a research tool for legal professionals and is not directed at children.

## Your choices

You can stop using the service at any time by removing the connector in Claude's settings.
Because the service keeps no request data, there is normally nothing to access, correct or
delete. If you think it holds data about you, contact us and we will check and answer.

## Changes

Changes to this policy are published in this file; its history on GitHub shows every change and
its date.

## Contact

ertug@datsproject.io · [GitHub issues](https://github.com/beerbottle90/arthurlegal-mcp/issues)
