# CLAUDE.md — arthur-tr-hukuk-mcp (eski adı ArthurLegalTR)

Turkish legal research MCP server. Standard library only (+ optional `pypdf`, `pypdfium2`).

## Run / test

```bash
python server.py                                  # stdio
python server.py --transport http --port 8080     # POST /mcp, GET /health
python tests/test_offline.py                      # 56 offline tests, no network
python crawl.py --source kvkk,bddk --embed        # build data/index.db
```

## Layout

- `server.py` — tool table + instructions. Every tool is a thin `_wrap()` over an adapter function.
- `sources/<kurum>.py` — one upstream each; exposes `SOURCE = Source(key, label, kind, notes, search, get, crawl, …)`.
  Add a regulator = add a module + its name to `sources.MODULES`. Nothing else changes.
- `net.py` — urllib client: cookies, token bucket, charset fallback, IRI quoting, TLS cipher override.
- `textx.py` — HTML/PDF → text, Turkish lower/fold, pagination, excerpts.
- `retrieval.py` — FTS5 + trigram + vector index (RRF). This is the canonical copy: the ten backends listed in
  arthurlegal-mcp's `tests/test_retrieval.py` carry it byte for byte (that test checks), so edit it here first.
- `mcpcore.py` — vendored JSON-RPC MCP core. Do not edit; upstream is arthurlegal-mcp.
- `ictihat_onbellek.py`: learning cache of decisions read through Bedesten (T113): text, citation, vector; never re-fetched.
- `mevzuat_onbellek.py`, `sources/rg_izi.py`: statute texts kept on disk up to 7 days, and the Gazette check that allows it.
- `crawl.py` — builds the local index; stamps `subject = <kurum key>` so `semantik_ara` can filter.

## Rules that are not style

- **Citations come from the record.** Every result carries `citation`; adapters build it from upstream
  fields, never from inference. Do not "improve" a citation by guessing a missing number.
- **Unavailable ≠ empty.** A failed upstream returns `error` (usually with `error_code`) / `unavailable`. Never
  convert that into an empty `results` list.
- **Bedesten rate limit is real**: measured about 40 to 45 requests per 10 minutes per IP (13 and 14.12.2026, T113),
  besides the old 10 req / 30 s. `bedesten_ictihat.BUCKET` is shared with mevzuat: 3.5 s spacing plus a rolling
  window (default 40 / 600 s, divided by machine count) that refuses at once with "budget full, retry after HH:MM";
  a 429 closes it for the Retry-After, never retried. Don't add parallel fan-out over Bedesten.
- **No paid keys, no half-working sources.** KVKK/BDDK/Sigorta Tahkim are parsed directly. A source whose
  official endpoint does not answer reliably is REMOVED, not shipped with a stub (see below).
- **Windows console is cp1254.** Run tests with `PYTHONIOENCODING=utf-8`.

## Removed sources (2026-09-06) — do not re-add without a working live test

- **T099 (A137, 2026-12-09)**: `epdk_sicil`, `kik`, `ibk` and the ten link only sports keys (`spor_baglanti`) are out
  of `sources.MODULES`; their modules stay. `server.KALDIRILAN_KURUMLAR` answers an old desk that sends one (three
  languages, official page, live Gazette path for `ibk` and `kik`, no data). Return condition: `docs/SOURCES.md`,
  "Kaldırılanlar 2026-12".

- **KİK**: link only since 2026-12-07 (T093, `sources/kik.py`; no client, no request). EKAP v2 queries sit behind a
  Cloudflare Turnstile human verification and an anonymous quota that sends visitors to sign in; no remote adapter,
  the check is not passed and no sign in is made on a user's behalf. The September signing note (`X-Ekap-Sec-1..6`,
  `environment.r8fact`) is outdated: the current shell encrypts with AES-CBC and `environment.rawKey`. Regulatory
  Board decisions: `resmi_gazete_tara(query="Kamu İhale Kurulu")`. A local bridge is a separate task.
- **Sayıştay**: WAF answered 418 to every DataTables POST in September. Re-added on 2026-12-05 (T055): the page's own
  flow (token and cookie from `GET /KararlarTemyiz`) answers from the workstation and from abroad.
- **TÜRKPATENT** — no public decision database; research portal is reCAPTCHA-gated.
- **İSTAÇ** — istac.org.tr did not resolve from Fly nor from the workstation (nor by forced IP) on 2026-09-06.
  Rules PDFs are static; re-add when the host is back (old adapter in git history: `git show db9a7ea^:ArthurLegalTR/sources/istac.py`).
- **Kamu Denetçiliği Kurumu** (not added, 2026-12-05): kararlar.ombudsman.gov.tr timed out from a GitHub machine
  abroad; the working flow from Türkiye is described in `docs/SOURCES.md`.

## Institution adapters (wave 1, 2026-12-05)

`sources/kurum_ortak.py` holds the shared client for new institution adapters: one request per 2 s per host, the
short client name `net.ACIK_UA`, `allowed_domains`, and the unavailable shapes (`erisilemez`, `yapi_degisti`). A
source without `search` but with `crawl` (Reklam Kurulu) is a local index source: `kurum_karari_ara` searches the
index with the kurum filter and `kurum_karari_getir` reads the index first.

## Institution adapters (wave 2, 2026-12-06)

`ysk`, `etik_kurulu`, `hsk`, `aihm_ceviri` are live and crawlable (`canlı + yerel indeks`); `server._tam_metinle`
adds the indexed document's citation and fields to live results and a hybrid search over the full text
(`TAM_METIN_KAYNAKLARI`). `tbmm` is live only; every row carries `yururluk`, read only from the Gazette (never the
Assembly's adoption date), and `tbmm.rg_tamamla` reads the law page for the first rows. `ibk` is a local index built
only from the Gazette fihrist (`resmi_gazete.ibk_alanlari`); it is not in the scheduled crawl (A65; filled by hand with `crawl.py --source ibk --days A:B`, `ibk.tarama_gunleri` picks a window).
YSK's CAPTCHA search is never called. AİHM source lines quote the translation's own note ("gayri resmî çeviri")
and never say "resmî çeviri".

## Institution adapters (wave 3, 2026-12-07)

`bedk` is a local index built from one book (`bedk.kitap_bol`; no live search, a `get` reads the index first).
`epdk_sicil` is a live registry (`tur_etiketi="canlı sicil"`), never stored; it never shows the tax number.
`titck` is live for its three lists (registries, six hour cache); since A171 (2026-12-11) its circulars are closed in
`server.py` (`_titck_genelge_cevap`) and the source registers no crawl, while `titck.search`, `get` and `crawl` still
read them for their tests. `kgk` left `sources.MODULES` with A171 (`KALDIRILAN_KURUMLAR`); its module is live only: the search walks the entry page, the groups and one level of
subpages (12 hour cache); a `get` never walks the tree (`Onbellek.varsa`) and never fetches a Gazette decision
(it points to `resmi_gazete_getir`). `csgb_tsg` is live and crawlable; the crawl ref is `csgb_tsg:<live id>`.
A `Source.uyari` (three languages, `sources/uc_dil.py`) is the source's scope warning: the server adds it to local
index answers and to `get` with `uc_dil.birlestir`, which keeps an error's UYARI line first. Date and number
fields are read from the document or left empty with a warning (C3, T5); never guessed. UYAP Emsal has no
adapter (same Bedesten backend as `ictihat`).

## Aggregator integration

`server.py` exposes module-level `TOOLS` and `_t_status`; arthurlegal-mcp loads this directory first so its
`retrieval.py` (dotless-ı) is the cached copy for every backend.
