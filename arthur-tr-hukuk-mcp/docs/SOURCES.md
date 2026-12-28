# Sources — what each adapter talks to, and what it cannot do

Verified live on 2026-09-05 unless stated. "Live" = queried upstream at tool
time; "Local" = crawled into `data/index.db` for `semantik_ara`.

| key | Kurum | Upstream | Method | Live | Local | Citation shape |
|---|---|---|---|---|---|---|
| `ictihat` | Yargıtay, Danıştay, BAM, yerel hukuk, KYB | `bedesten.adalet.gov.tr/emsal-karar` | JSON POST, base64 HTML/PDF | ✅ | — | `Yargıtay 9. Hukuk Dairesi, E. 2023/1, K. 2024/2, 01.02.2024` |
| `aym` | Anayasa Mahkemesi (norm + bireysel) | `*kararlarbilgibankasi.anayasa.gov.tr/api/core/public/search` | JSON POST | ✅ | — | `AYM, E. 2007/63, K. 2009/152, 2009-11-05 (RG 2010-04-15/27553)` |
| `uyusmazlik` | Uyuşmazlık Mahkemesi | `kararlar.uyusmazlik.gov.tr` | ASP.NET postback, PDF | ✅ | — | `Uyuşmazlık Mahkemesi, E. 2026/348, K. 2026/356, 15/06/2026` |
| `mevzuat` | 12 mevzuat türü, madde ağacı, gerekçe | `bedesten.adalet.gov.tr/mevzuat` | JSON POST | ✅ | — | `<Ad> (Kanun No. 6446, RG 30.03.2013/28603)` |
| `resmi_gazete` | Resmî Gazete fihrist | `resmigazete.gov.tr/eskiler/yyyy/mm/yyyymmdd.htm` | HTML (cp1254); past days kept on disk (`rg_onbellek.py`) | ✅ | — | `RG 05.09.2026, S. 33361` |
| `rekabet` | Rekabet Kurulu | `rekabet.gov.tr/tr/Kararlar`, `/Karar?kararId=` → PDF | HTML list + PDF | ✅ | ✅ | `Rekabet Kurulu, 27.11.2025 tarih ve 25-44/1086-615 sayılı karar` |
| `epdk` | EPDK Kurul kararları | `/Detay/Icerik/3-0-39-3/son-kurul-kararlari/elektrik` (+dogalgaz, petrol, lpg, denetim) → `POST /Detay/GetFastAccessList {fId}` → `/Detay/DownloadDocument?id=` | HTML tree + JSON + PDF/DOCX | ✅ | ✅ | `EPDK, 18.06.2026 tarihli ve 14681 sayılı Kurul Kararı (RG 20.06.2026/33286)` |
| `spk` | SPK haftalık bülten | `/spk-bultenleri/<yyyy>-yili-spk-bultenleri?s=N` → `spk.gov.tr/data/<id>/<yyyy>-<n>.pdf` | HTML list + PDF | ✅ | ✅ | `SPK Bülteni 2026/27, A. DUYURU VE İLKE KARARLARI` |
| `bddk` | BDDK Kurul kararları | `/Mevzuat/Liste/55` (RG'de yayımlanan), `/56` (yayımlanmayan) → `/Mevzuat/DokumanGetir/<id>` | HTML list + PDF | ✅ (title) | ✅ | `BDDK, 06.08.2026 tarih ve 11548 sayılı Kurul Kararı` |
| `kvkk` | KVK Kurulu karar özetleri | `/Icerik/5406/kurul-karar-ozetleri?page=N` (36 pages) → `/Icerik/<id>/<yyyy>-<no>` | HTML | ✅ (recent pages) | ✅ | `KVK Kurulu, 08/08/2024 tarih ve 2024/1361 sayılı karar özeti` |
| `btk` | BTK Kurul kararları | `btk.tr/api/content/board-decisions` | JSON GET + PDF | ✅ | ✅ | `BTK, 03.08.2026 tarih ve 2026/İK-THD/186 sayılı Kurul Kararı` |
| `gib` | GİB özelgeleri | `gib.gov.tr/api/gibportal/mevzuat/ozelge/list` | JSON POST (HTML inline) | ✅ | — | `GİB, 31.12.2025 tarih ve 62030549-125[6-2024]-1742807 sayılı özelge` |
| `sirket` | Company identity (GLEIF LEI, MERSİS number) | `api.gleif.org/api/v1/lei-records` | JSON:API GET | ✅ | no | `GLEIF LEI kaydı, 7890008XT4M710MU8714, son güncelleme 2026-01-07`; `Ankara Ticaret Odası üye kaydı, sicil no 31177` |
| `sigorta_tahkim` | Sigorta Tahkim Komisyonu | `sigortatahkim.org/content/CmsFiles/karardrgs<N>.pdf` (1–66) | PDF, regex split | ✅ (per issue) | ✅ | `Sigorta Tahkim Komisyonu, 15.06.2026 Tarih ve K-2026/343230 Sayılı Hakem Kararı (Hakem Karar Dergisi S. 66)` |
| `tihek` | TİHEK Kurul ve Daire kararları | `tihek.gov.tr/dinamik/ajax_kararlar.php?lang=0` → `/public/images/kararlar/<file>.pdf` | DataTables POST (JSON) + PDF | ✅ | — | `TİHEK, 1. Daire Kararı, 2026/1128 sayılı karar, toplantı 08.10.2026/74` |
| `tbb_disiplin` | TBB Disiplin Kurulu | `barobirlik.org.tr/disiplin-kararlari?yil=&arama=&page=` → `/disiplin-kararlari/<id>` | HTML | ✅ | — | `TBB Disiplin Kurulu, 12 Eylül 2026 tarihli, E. 2026/549, K. 2026/773 sayılı karar` |
| `rtuk` | RTÜK Üst Kurul kararları | `rtuk.gov.tr/ust-kurul-kararlari` (GET list, POST search form) → `/UstKurulKarar/Detay/<id>` | HTML | ✅ | — | `RTÜK Üst Kurulu, 27.11.2025 tarihli 2025/46 sayılı toplantı, 9 sayılı karar` |
| `sayistay` | Sayıştay Temyiz Kurulu | `sayistay.gov.tr/KararlarTemyiz` (token + cookie) → `POST /KararlarTemyiz/DataTablesList` → `/KararlarTemyiz/Detay/<id>/` | page form + JSON + HTML | ✅ | — | `Sayıştay Temyiz Kurulu, 20.05.2026 tarihli ve 59354 sayılı tutanak (7. Daire, Dosya No: 55299, Yılı: 2023)` |
| `reklam_kurulu` | Reklam Kurulu (Ticaret Bakanlığı) | `ticaret.gov.tr/tuketici/ticari-reklamlar/reklam-kurulu-kararlari` → `/data/5d1c9edd13b87615344cd4c8/<bulletin>` | HTML list + PDF/DOC/DOCX/ZIP | getir only | ✅ | `Reklam Kurulu, 08.10.2026 tarihli 374 sayılı toplantı, Dosya No: 2026/1294` |
| `ysk` | Yüksek Seçim Kurulu kararları ve ilke kararları | `ysk.gov.tr/doc/karar/kararlar.txt`, `/doc/ilkeKarar/ilkeKararlar.txt` → `/doc/karar/dosya/<id>/<file>.pdf` | JSON list + PDF (CAPTCHA search not used) | ✅ | ✅ | `Yüksek Seçim Kurulu, 22.10.2026 tarihli ve 2026/461 sayılı karar` |
| `etik_kurulu` | Kamu Görevlileri Etik Kurulu (published selection) | `etik.gov.tr/kararlar/etik-ihlal-kararlari/`, `/kararlar/ilke-kararlari/` → `/media/<dir>/<file>.pdf` | HTML cards + PDF | ✅ | ✅ | `Kamu Görevlileri Etik Kurulu, 2018/138 sayılı karar` |
| `hsk` | HSK anonymised sample disciplinary decisions and principle decisions | `hsk.gov.tr/disiplin-kararlari_4242`, `/ilke-kararlari` → `/Eklentiler/Dosyalar/<guid>.pdf` | HTML table + PDF | ✅ | ✅ | `Hâkimler ve Savcılar Kurulu, Disiplin Kararları, UYARMA (MADDE 63) A-1 (anonimleştirilmiş örnek karar)` |
| `aihm_ceviri` | ECtHR judgments and decisions on Türkiye, Turkish translations of the Ministry of Justice | `inhak.adalet.gov.tr/Home/TumHaberler/3` → `/Home/SayfaDetay/<slug>` → `/Resimler/SayfaDokuman/<file>.pdf` | HTML list + PDF | ✅ | ✅ | `AİHM, İKİNCİ BÖLÜM, Yaramuş / Türkiye, Başvuru No. 41852/23, 09.06.2026, KABUL EDİLEBİLİRLİK HAKKINDA KARAR, Adalet Bakanlığı Türkçe çevirisi` |
| `tbmm` | TBMM bills, committee reports (sıra sayısı), adopted laws | `tbmm.gov.tr/Yasama/Kanun-Teklifleri-Sonuc-Sayfa`, `/Yasama/KomisyonRaporlari-Sonuc-Sayfa`, `/Yasama/Kanun-Sorgu-Sonuc-Sayfa` → `/Yasama/Kanun/<guid>`, `/Yasama/KanunTeklifi/<guid>`, `cdn.tbmm.gov.tr/KKBSPublicFile/...pdf` | JSON GET + HTML + PDF | ✅ | — | `7429 sayılı ELEKTRİK PİYASASI KANUNU …, TBMM kabul tarihi 22.12.2022, 28.12.2022 tarihli ve 32057 sayılı Resmî Gazete` |
| `ibk` | İçtihadı birleştirme kararları (Yargıtay, Danıştay) as published in the Gazette | the RG fihrist (`resmigazete.gov.tr/eskiler/...`) → the decision's own page or PDF | fihrist filter + HTML/PDF | getir only | ✅ | `Danıştay İçtihatları Birleştirme Kurulu, E. 2021/5, K. 2024/2, RG 16.04.2025, S. 32872` |
| `bedk` | Bilgi Edinme Değerlendirme Kurulu: the Board's own selection (sample decisions under each article of Law 4982, article notes, principle decisions in force) | `bedk.adalet.gov.tr/SayfaDetay/kararlar13072021121109` → `/Resimler/SayfaDokuman/<stamp>BEDK Kararları Işığında ….pdf` (one book, 676 pages) | HTML link + one PDF, split by article | no | ✅ | `Bilgi Edinme Değerlendirme Kurulu, 05.05.2021 tarihli ve 2021/703 sayılı karar (Bilgi Edinme Değerlendirme Kurulu Kararları Işığında Bilgi Edinme Hakkı Kanunu, 4. baskı, Haziran 2026, s. 98)` |
| `epdk_sicil` | EPDK licence and charging station registries (35 registries) | `apigateway.epdk.gov.tr/<name>/` (Swagger 2.0 at `?swagger`, listed on `epdk.gov.tr/Detay/Icerik/3-0-226/web-servisler`) | JSON GET with body | ✅ (registry) | no | `EPDK Şarj Ağı İşletmeci Lisansı sicil kaydı, ŞH/11009-4/00008, ZES DİJİTAL TİCARET ANONİM ŞİRKETİ, durum ONAYLANDI (EPDK web servisi, sorgu tarihi 07.12.2026)` |
| `titck` | TİTCK circulars; licence cancellation, unsafe cosmetics and reference price lists | `titck.gov.tr/mevzuat/liste/genelge?page=N` → `/mevzuat/<slug>` → `/storage/Archive/<yyyy>/legislation/<file>.pdf`; `/dinamikmodul/76`, `/113`, `/100` (Excel or HTML table) | HTML + PDF; stdlib XLSX reader (`xlsx.py`) | ✅ | ✅ (circulars) | `Türkiye İlaç ve Tıbbi Cihaz Kurumu, Ürün Tipi-1 ve Ürün TİP-19 Biyosidal Ürünlere İlişkin 2026/1 Sayılı Genelge, 11.11.2026 tarihli` |
| `kgk` | KGK Board decisions (standards, training and authorisation, oversight, other) | `kgk.gov.tr/DynamicContentDetail/5115/Kurul-Kararları` → group pages → subpages (one level), KGK PDFs, Gazette links | HTML cards (`data-href`) + PDF; Gazette decisions go to `resmi_gazete_getir` | ✅ | no | `Kamu Gözetimi, Muhasebe ve Denetim Standartları Kurumu, Konkordato Denetimlerinin … Kurul Kararı (23.03.2020)` |
| `csgb_tsg` | ÇSGB Directorate General of Labour opinions on public servants' collective agreements | `csgb.gov.tr/cgm/yayinlar/toplu-sozlesme-gorusleri/` → `/Media/<id>/<file>.pdf` | HTML list + PDF | ✅ | ✅ | `Çalışma ve Sosyal Güvenlik Bakanlığı Çalışma Genel Müdürlüğü, toplu sözleşme görüşü, Konu: …` (date and number only when the published letter prints them) |

## Details worth knowing

**The local index is not equally deep.** Measured 2026-09-20: 13,313 of 19,498 documents (BDDK, BTK, Rekabet) were
indexed from their listings, so their body was the title and `semantik_ara` searched titles, not decisions.
`crawl.py --backfill-text` added full text for BDDK (964/964) and BTK (1,897/1,904; seven are scanned PDFs).
"idari para cezası" occurs in the text of 419 BTK decisions and in the title of only 9 — for the other 411 the question
could not be asked before, because BTK's live search is title-only too. (Counted with Turkish-aware case folding:
SQLite's `lower()` leaves "İ" alone and reports no title at all.) EPDK has text for 3,733 of its 3,745 decisions since
2026-10-12 (old Word files read directly, scans by OCR on the crawl workstation; twelve have no extractable document).
SPK and Sigorta Tahkim always had full text; KVKK has had it since 2026-10-10 (before that every KVKK body was the
site's menu page, fetched from a wrong address).

**Rekabet has full text since 2026-09-30.** It was left title-only at first (its live search already matches inside the
PDFs, and ten thousand long PDFs bloat the baked image). But the live search is word-based (an unquoted multi-word query
is not a phrase search, see `sources/rekabet.py`), and questions about the reasoning need ranked retrieval. The index now
carries the text of 10,433 of 10,445 decisions (twelve PDFs yield no text and keep their title;
`--backfill-text --source rekabet`, 7.1 h at one request per second). The baked index grew from 284 MB to 1,353 MB.
Measured on a stratified sample of 101 decisions (period × decision type):

| query | top 10, title-only | top 10, full text |
|---|---:|---:|
| six-word phrase from the reasoning | 2 | 95 (first: 79) |
| three rare words from the reasoning | 0 | 91 |
| decision number | 101 (first: 94) | 101 (first: 96) |
| first six words of the title | 96 (first: 79) | 92 (first: 62) |

The last row is the price: other decisions now name the same undertakings. Six of the nine misses are generic openings
("Rekabet Kurulunun … tarihli … sayılı kararı uyarınca") that mostly missed before too. Rekabet vectors were title
vectors at first, restored after the backfill (the workstation has no Voyage key); since 2026-10-10 they are built from
the title and the first 8,000 characters of the text, like the other regulators'.

Quoted phrases are searched in both ı/i spellings of each word. The dissent heading "KARŞI OY GEREKÇESİ" folds to
"karsi" under unicode61, running text to "karsı": "karşı oy gerekçesi" matched 52 decisions as typed and 733 with the
heading. Spanish and Dutch indexes return the same counts as before.

**The shipped index is packed** (`crawl.py --pack`). SQLite stores a row's columns in order and `body` sits in the middle
of the schema, so reading `subject` or `date` walks the row's whole overflow chain. With Rekabet's text in place a
kurum-filtered search read twice the data (median 170 MB instead of 82) and `status` six times as much (378 MB, 302 ms).
Packing rebuilds `docs` with `body` last (same columns, rows, ids and vectors, checked by fingerprint) and brings both
back to the title-only level or below (82 MB; 44 ms). The code addresses columns by name, and so does FTS5's
external-content read: only the byte layout changes.

**Bedesten** (ictihat + mevzuat). One IP gets ~10 requests per 30 s; the shared
token bucket spaces requests 3.5 s apart and honours `Retry-After`. Result
rows carry no text — `ictihat_getir` per decision. Search syntax: bare words
AND, `"phrase"`, `+must`, `-not`, `AND/OR/NOT`, no wildcards. Mevzuat search
defaults to the title; `search_in="fulltext"` sends `phrase` + `basliktaAra=false`.
Mevzuat page size is capped at **20** by the API (`Kayıt sayısı 20'den fazla olamaz`, HTTP 400 —
verified 2026-09-20; the schema used to say 50). The same holds for case law: `kararTarihiStart` without `kararTarihiEnd` is ignored (52,993 vs 612 for
"işe iade" from 2025), so `ictihat_ara` sends both bounds too.
A one-sided RG date range (`resmiGazeteTarihiStart` without `…End`, or the reverse) is silently
ignored upstream — 917 laws instead of 6 — so the adapter always sends both bounds.
Without a query the API lists by type and RG date
range, which is what `mevzuat_ara(konu=…)` scans.
Date filters are converted to the UTC boundaries Turkey's UTC+3 implies.

**EPDK**. No search API; the portal search needs reCAPTCHA v3. The Kurul
kararları trees (67 categories for elektrik, 18–19 for the others, 3 for
denetim) are fetched category by category and cached for six hours. Documents
come as PDF or DOCX; DOCX is unpacked from `word/document.xml` without a
library. The old guesses `3-0-0-94` / `3-0-0-122` in earlier ArthurLegal notes
are *yönetmelikler* and *YEKDEM* pages, not decisions.

**SPK**. Decisions are only in the weekly bülten PDF. Sections split on
`A. …`, `B. …` headings; the crawler stores one document per section with the
bülten date parsed from the cover.

**KVKK**. Listing pages are server-rendered with `page=N`; each card links
`/Icerik/<id>/<yyyy>-<no>`. Live search scans the newest pages only; the full
archive is a crawl.

**BDDK**. Both lists are single pages (~1,000 and ~900 links) with the date and
decision number inside the title `(dd.mm.yyyy - nnnn) …`. Live search is on
titles; `--fetch-text` crawls the PDFs.

**Sigorta Tahkim**. Issue 4 is `karardergisisayi4.pdf`, 57–61 are
`revizekd<N>.pdf`, the rest `karardrgs<N>.pdf`. Decisions start with
`dd.mm.yyyy Tarih ve K-yyyy/n Sayılı (İtiraz) Hakem (Heyeti) Kararı`.

## Wave 1 of the 2026-12-05 source table (TİHEK, TBB, RTÜK, Sayıştay, Reklam Kurulu)

Checked on 2026-12-05 from the workstation (Türkiye) and once from a GitHub machine in the United States.
Every adapter uses the shared client in `sources/kurum_ortak.py`: one request per two seconds per
host, the short client name `ArthurLegal-mcp/1.0`, `allowed_domains` limited to the institution, and the site's own
forms. When the institution does not answer, the tools return `error_code` with `unavailable: true` and the UYARI
line, never an empty list.

**Client name.** barobirlik.org.tr sits behind a firewall that turned away a client name carrying an address in
parentheses and let the short name `ArthurLegal-mcp/1.0` through. The new adapters therefore send the short name. They
do not send the browser-like default of `net.UA`.

**TİHEK**. The decisions page fills its table from a DataTables POST. `kelime` searches the heading and the summary,
`yil1`/`yil2` bound the year, `konu` takes one of six outcomes. The decision is a PDF; its first page names the
deciding body (Kurul or N. Daire), the meeting date and number and the decision number, which `kurum_karari_getir`
adds to the citation. A PDF without a text layer is reported as `SCANNED_PDF`.

**TBB Disiplin Kurulu**. A server rendered list, ten a page. Each row's link carries all fields in its accessible
label (date, docket and decision number, subject, statutory basis), so search results already have a full
citation. The decision text sits in `<article class="dk-doc">`.

**RTÜK**. Without filters the list pages newest first, thirty a page. Any filter goes through the site's search form
(full text, subject, meeting number, decision number, date range, dissent), which answers the first thirty matches.

**Sayıştay**. Re-added (see the table below). The adapter reads `/KararlarTemyiz`, takes the request token and the
cookie the page sets, and posts the form as the page does; an expired token gets one fresh read. The list has no
minutes number, so a search result's citation stops at the date and the chamber; `kurum_karari_getir` gives the full
one. From the United States the list POST took 18 s; the client timeout is 30 s. Only Temyiz Kurulu decisions; Daire
and Genel Kurul decisions are not in this tool.

**Reklam Kurulu**. No search on the site: 225 bulletins (one per meeting, meetings 150 to 374, 2008 onwards; 109 DOCX, 74 DOC, 39 PDF,
three ZIP that are DOCX inside) on one listing page. The bulletins go into the local index, one document per
complaint file (`Dosya No: 2026/1294` in new bulletins, `1) 2008/104-` in old ones), so a vector covers one file and
not a whole meeting. `kurum_karari_ara(kurum='reklam_kurulu')` searches the index with the institution filter (the
same as `semantik_ara(kurum='reklam_kurulu')`); `kurum_karari_getir` reads the index first and the live bulletin
otherwise. The weekly `kurum-taramasi.yml` adds new bulletins through the `veri/ek` append path, at most 20 a run,
newest first, so the backlog fills over several runs and the steady state is one listing read plus about one
bulletin a month. DOC files need `olefile` (installed on the crawler).

**Kamu Denetçiliği Kurumu (Ombudsman)**: not added. `kararlar.ombudsman.gov.tr` answers from Türkiye (16,724 decisions,
POST `/Arama/IndexPaging`, JSON detail and PDF download) but timed out on all three requests from the GitHub machine
abroad on 2026-12-05. The deployed server runs in Amsterdam, so the adapter waits for a check from that exit.

## Request limit per host (T063, 2026-12-06)

Every upstream request goes through `net.Http`, and `net.Http` passes each attempt through `sinir.py`: one limit
per host (the longest matching row; a row also covers its subdomains, and Bedesten's mevzuat and ictihat requests share the `bedesten.adalet.gov.tr` row), shared by the
whole process, the same way the UYAP bridge limits itself. Scheduled scans (`crawl.py`, `ek_tarama.py`,
`tazele.sh`, the institution scan workflow) use the same clients and so the same limit. Only loopback addresses
(our own test servers) are exempt.

The limit: at least 2 s between the end of one request and the start of the next (Bedesten 3.5 s), one request at
a time (a waiting call gives up after 30 s), a daily cap per host (Türkiye day), the server's `Retry-After` on 429
and 503 (at most 10 min; a 503 that carries it is not retried), and a 5 min stop after 3 consecutive errors (5xx,
429 or no connection). When the limit is reached the request is not sent: the tool returns
`error_code: UPSTREAM_RATE_LIMIT`, `retry_after_s` and the line `UYARI: veri çekilemedi, teyidiniz gerekli: <host>`
(`mcpcore` aligns every source's error to this). The environment variable `KAYNAK_GUNLUK_<DOMAIN>` (for example
`KAYNAK_GUNLUK_BEDESTEN_ADALET_GOV_TR`) can only lower a daily cap.

The values in the table are the total for the whole server. The counter lives in one process, so on more than one
machine each process takes its share: the interval is multiplied by the machine count and the daily cap divided by
it (`sinir.makine_sayisi`: `KAYNAK_MAKINE_SAYISI`, else `TKGM_MAKINE_SAYISI` from `fly.toml`, else 2 on Fly and 1
locally). A row marked `aralik_makine_basina` keeps its interval per machine, because each machine leaves from its
own IP: only Bedesten, whose bucket and window are per machine too. With `fly.toml`'s two machines Bedesten is 3.5 s
and 3000 a day per machine, other hosts 4 s and 500; the daily caps of two machines together stay within the table. This only tightens the limit. GitHub workflows (the institution scan, the
accuracy test) run as their own process with machine count 1 and stay well under the caps (the 2026-12-06 dry run
used less than 20 percent of any daily cap).

| Source | Host | Before: interval | Before: concurrency | Before: daily cap | Before: Retry-After | Before: stop after errors | Before: shared in process | After (all columns) | Daily cap |
|---|---|---|---|---|---|---|---|---|---|
| `mevzuat`, `ictihat` | bedesten.adalet.gov.tr | 3.5 s (`BUCKET`) | not limited | none | 429: bucket penalty, at most 60 s | none | yes (one bucket) | 3.5 s, one at a time, cap, Retry-After 429/503, stop after 3, shared | 6000 |
| `resmi_gazete` | resmigazete.gov.tr | none | not limited | none | none | none | no | 2 s, one at a time, cap, Retry-After, stop after 3, shared | 1500 |
| `aym` | anayasa.gov.tr | none | not limited | none | none | none | no | same | 1000 |
| `uyusmazlik` | uyusmazlik.gov.tr | none | not limited | none | none | none | no | same | 500 |
| `epdk` | epdk.gov.tr | crawl only (`aralik`) | not limited | none | none | none | no | same | 1000 |
| `rekabet` | rekabet.gov.tr | none | not limited | none | none | none | no | same | 1000 |
| `spk` | spk.gov.tr | none | not limited | none | none | none | no | same | 1000 |
| `bddk` | bddk.org.tr | none | not limited | none | none | none | no | same | 1000 |
| `btk` | btk.gov.tr | none | not limited | none | none | none | no | same | 1000 |
| `kvkk` | kvkk.gov.tr | 1 s | not limited | none | 429: bucket penalty | none | yes | same | 1000 |
| `sigorta_tahkim` | sigortatahkim.org | none | not limited | none | none | none | no | same | 1000 |
| `gib` | gib.gov.tr | none | not limited | none | none | none | no | same | 500 |
| `sirket` (new, GLEIF) | api.gleif.org | | | | | | | 2 s, one at a time, cap, Retry-After, stop after 3, shared | 1000 |
| `reklam_kurulu` | ticaret.gov.tr | 2 s (`kurum_ortak.istemci`) | not limited | none | 429: bucket penalty | none | yes (module client) | same | 500 |
| `rtuk` | rtuk.gov.tr | 2 s (`kurum_ortak.istemci`) | not limited | none | 429: bucket penalty | none | yes | same | 500 |
| `sayistay` | sayistay.gov.tr | 2 s (`kurum_ortak.istemci`) | not limited | none | 429: bucket penalty | none | yes | same | 500 |
| `tbb_disiplin` | barobirlik.org.tr | 2 s (`kurum_ortak.istemci`) | not limited | none | 429: bucket penalty | none | yes | same | 500 |
| `tihek` | tihek.gov.tr | 2 s (`kurum_ortak.istemci`) | not limited | none | 429: bucket penalty | none | yes | same | 500 |
| `ysk` | ysk.gov.tr | 2 s (`kurum_ortak.istemci`) | not limited | none | 429: bucket penalty | none | yes (module client) | 2 s and the rest, shared (no own row) | 1000 |
| `etik_kurulu` | etik.gov.tr | 2 s (`kurum_ortak.istemci`) | not limited | none | 429: bucket penalty | none | yes (module client) | 2 s and the rest, shared (no own row) | 1000 |
| `hsk` | hsk.gov.tr | 2 s (`kurum_ortak.istemci`) | not limited | none | 429: bucket penalty | none | yes (module client) | 2 s and the rest, shared (no own row) | 1000 |
| `aihm_ceviri` | inhak.adalet.gov.tr | 2 s (`kurum_ortak.istemci`) | not limited | none | 429: bucket penalty | none | yes (module client) | own row: 2 s, one at a time, cap, Retry-After, stop after 3 | 500 |
| `tbmm` | tbmm.gov.tr, cdn.tbmm.gov.tr | 2 s (`kurum_ortak.istemci`) | not limited | none | 429: bucket penalty | none | yes (module client) | 2 s and the rest; cdn.tbmm.gov.tr counts as its own host | 1000 each |
| `ibk` | resmigazete.gov.tr | 2 s (`kurum_ortak.istemci`) | not limited | none | 429: bucket penalty | none | yes (module client) | the resmigazete.gov.tr row, one cap shared with `resmi_gazete` and the currency check | 1500 (shared) |
| `bedk` (T070) | bedk.adalet.gov.tr | 2 s (`kurum_ortak.istemci`) | | | | | | own row: 2 s, one at a time, cap, Retry-After, stop after 3 | 100 |
| `epdk_sicil` (T070) | apigateway.epdk.gov.tr | 2 s (`kurum_ortak.istemci`) | | | | | | the epdk.gov.tr row (no own row: an own row would loosen nothing but would split the cap) | 1000 (shared) |
| `titck` (T070) | titck.gov.tr | 2 s (`kurum_ortak.istemci`) | | | | | | own row: 2 s, one at a time, cap, Retry-After, stop after 3 | 500 |
| `kgk` (T070) | kgk.gov.tr | 2 s (`kurum_ortak.istemci`) | | | | | | own row: same | 300 |
| `csgb_tsg` (T070) | csgb.gov.tr | 2 s (`kurum_ortak.istemci`) | | | | | | own row: same | 300 |
| `mevzuat_guncellik` (new) | adalet.gov.tr, resmigazete.gov.tr, anayasa.gov.tr | | | | | | | the hosts' own limits above | |
| `tff_tahkim`, `tff_pfdk`, `tff_afdk` (T071) | tff.org | new | | | | | | 2 s and the rest, one host for the three boards | 500 |
| `cas` (T071) | tas-cas.org | new | | | | | | 2 s and the rest; list page and one PDF a question | 200 |
| `fiba_bat` (T071) | about.fiba.basketball, assets.fiba.basketball | new | | | | | | 2 s and the rest; both hosts share the fiba.basketball row | 200 |
| KAYSİS (no hook, no step) | kaysis.gov.tr | | | | | | | reserved in the table | 500 |
| `fr_` (PISTE: Légifrance, Judilibre; T092) | oauth.piste.gouv.fr, api.piste.gouv.fr: one source, `piste.gouv.fr` | `FR_PISTE_RPS`, 2 a second per machine | lock per process | none | 429: waited at most 10 s, then retried once | none | yes (module client) | 2 s and the rest, shared; `FR_PISTE_RPS` only narrows; a 429 is not retried, its Retry-After holds the next request; no limit module, no request | 1000 |
| DILA open data (France index builder `fr-piste-mcp/fr_dila_dizin.py`; workstation or GitHub, never the server) | echanges.dila.gouv.fr | (new) | | | | | | 2 s and the rest; robots.txt answers 404 | 1000 |
| other hosts | any | | | | | | | 2 s and the rest, shared | 1000 |

Scheduled scan (`ek_tarama.py`): on top of the per host limit, every source in the plan stops after 3
consecutive errors (5xx, 429, no connection) and writes the reason with the UYARI line into its errors; later
requests for that source return at once without reaching the network. Each source has a 900 s budget (the
longest source in the 2026-12-06 dry run, EPDK, took 608 s) and the whole plan 100 min, under the job's 150 min
limit. İBK is back in the plan (last 14 Gazette days); `ibk.crawl` stops by itself after 3 unreadable days.

Not in scope: `retrieval.py` calls the embedding provider's API (not a public institution) and `duman_testi.py`
calls our own MCP endpoint. Sources added by later work get the limit without any change of their own, because
they use `net.Http`.

## Statute store (`mevzuat_onbellek.py`, `sources/rg_izi.py`)

All users share one narrow Bedesten budget, and statute articles are the most used tool. The full text, article tree
and record of a statute (type KANUN) are therefore fetched once and kept in `mevzuat.db` next to the case law cache (one
file per machine), for at most 7 days. Every answer states when the text was fetched (`metin_cekildi`).

Legal accuracy comes before saving requests, so age alone does not decide:

| Situation | What happens |
|---|---|
| Copy younger than 6 h (tree and record 24 h) | served, as the memory cache always did |
| Older, and the Gazette was read for every day since the fetch and the 45 days before | served, up to 7 days |
| Older, and one of those days could not be read | not served; fetched live (the call waits up to 15 s for a running check) |
| A new statute or AYM annulment names the law | all its copies are deleted at once, on disk and in memory |
| The published change is not in the text yet | warning `RI` with the Gazette reference; the text lives 6 h |
| Bedesten and the Gazette both fail | error as before; an unverified old copy is never served |

The 45 days cover Bedesten's delay (39 days measured on 26.10.2026): without them a change published before the fetch
could enter Bedesten the next day and be missed for a week. Until a new machine has read them, the 6 hour limit applies.

What is read: contents pages, main and mükerrer issues (today every 3 h, the two days before every 12 h, older days
once, from the `rg_onbellek` record when there), each statute's text once, and each AYM norm review decision by its
number in AYM's own database, because the decision PDFs in the Gazette are scans without text (seen on RG 02.12.2026,
S. 33448). Reading runs in one background thread, only when a statute is asked for, at most 80 Gazette requests a day per
machine (of 750); after an error it pauses 30 minutes. An act whose text cannot be read is tried 4 times, 12 h apart,
and named in `rg_denetimi`. A Presidential decision that names a statute in its title drops the copy without a warning.

Limits: a change the Gazette titles do not reveal (a correction made in Bedesten itself, a Presidential decision that
does not name the statute in its title) can take up to 7 days to show. Kept: official texts and records, references
of Gazette acts, and read times; no search text, user or session data. The file is capped at 100 MB
(`MEVZUAT_ONBELLEK_MB`), oldest first. `MEVZUAT_ONBELLEK_PATH=off` switches it off. If it cannot be opened, tools read live.

## Currency check (`mevzuat_guncellik`, T063)

Reading order: the text comes from Bedesten; the tools `mevzuat_getir` and `mevzuat_madde_getir` show the last
change already applied to it (`last_applied_change`, from the "ek ve değişiklik getiren mevzuat" table at the end of
the text, no extra request; when there is no table the field says "okunamadı"). The currency check runs only in
answers that reach a conclusion. From that last change up to today it looks at Bedesten records that cite the law by
number (ordered by RG number; a record that only mentions the law is listed apart), AYM norm review decisions
published in RG (outcome read from the HÜKÜM section, a deferred annulment's date computed from the RG date), and the
RG index for the days after Bedesten's coverage limit (main and mükerrer issues, with a `devam` field for the next
call). Every candidate carries its RG citation, a link and "metne henüz işlenmemiş olabilir". If a day or a source
could not be read, the result says so and never says "değişiklik yok". When sources conflict: RG first, then
Bedesten.

**KAYSİS** (kaysis.gov.tr) did not answer in the night probe of 2026-12-06, neither from the first workstation in
Türkiye nor from a GitHub machine in the United States (connection timeout on `robots.txt` and on the front page;
probe: `kaynak_yoklama.py`, workflow `kaynak-yoklama.yml`). The daytime probe of 2026-12-06 13:15Z from a second
workstation in Türkiye: every kaysis.gov.tr address, `robots.txt` included, answers 302 to `https://detsis.gov.tr`
(Devlet Teşkilatı Merkezi Kayıt Sistemi, a registry of public bodies, with no legislation on its front page). The
`robots.txt` of detsis.gov.tr disallows everything except the front page and a few information pages. From the
GitHub machine both kaysis.gov.tr and detsis.gov.tr still time out (runs 47654049530 and 47654262583). No hook was
built. Decision A98 (2026-12-06): the KAYSİS step is removed. When Bedesten has nothing, `mevzuat_ara` names the
Resmî Gazete as the next step and gives https://www.mevzuat.gov.tr/ for verification; `uyari` is the Turkish UYARI
line and `uyari_diller` carries it in Turkish, Azerbaijani and English. `mevzuat_guncellik` does the same when it
cannot find the law. Another secondary source is being researched separately. The accuracy test item
`mevzuat-ara-bulunamadi-kaysis-yok` fails if a not found answer points to KAYSİS again.

Same daytime probe for the two other sources: resmigazete.gov.tr answers 200 from the second workstation and from
GitHub (run 47654400619); mevzuat.gov.tr answers 200 from the second workstation, and from GitHub serves
`robots.txt` but times out on the front page (run 47654081671). The text of legislation is read from Bedesten,
not from mevzuat.gov.tr.

## Hierarchy of norms: tier and legal basis (T064)

Every legislation record from Bedesten and every legislation item of the Resmî Gazete carries `kademe` (tier) and
`kademe_sira` (1 Anayasa ... 8 birel işlem). The tier is read, never guessed, from one of three official places:

- **Bedesten type field** (`mevzuatTur.name`): KANUN and KHK are tier 3, CB_KARARNAME tier 4, TUZUK tier 5,
  CB_YONETMELIK, YONETMELIK, KKY and UY tier 6, TEBLIGLER, CB_GENELGE and CB_KARAR tier 7 (CB kararı: A54). Bedesten
  has no treaty type; treaties come from the Gazette.
- **Official title**: the Constitution is filed as KANUN under 2709 "TÜRKİYE CUMHURİYETİ ANAYASASI" and is tier 1; a
  law amending the Constitution is tier 1 with a note. MULGA records and records without a type take the tier from
  the type word at the end of the title ("... Yönetmelik", "... Tebliği (Seri No: 1)"); a title that names no type
  is `belirsiz`. A CB_KARARNAME whose title mentions a state of emergency is `belirsiz` with a note (Art. 119): the
  source does not separate ordinary and emergency decrees.
- **Resmî Gazete section heading** (`KANUNLAR`, `MİLLETLERARASI ANDLAŞMA`, `CUMHURBAŞKANI KARARLARI`,
  `ATAMA KARARLARI`, `YÖNETMELİKLER`, `GENELGE`, `TEBLİĞ` ...). The Yargı and İlân sections are not legislation and
  get no tier. `resmi_gazete_getir` reads the document's own type heading after "Sayı : N"; PDF documents whose text
  layer is garbled come back `belirsiz`.

When two sources disagree the Gazette wins over Bedesten (`kademe_celiskisi`). Treaties carry
`temel_hak_niteligi`: only treaties listed with their official reference (approval law and Gazette) are marked as
concerning fundamental rights (Art. 90/5, last sentence). The list is open since 2026-12-28 with 19 records: 13 read
from the Assembly's law pages, 6 older ones from the Gazette archive PDFs (`TEMEL_HAK_ANDLASMALARI`, each with its
approval law, Gazette date and number, and source). Matching is on the folded title: the ECHR's 1954 and current
names both match, a protocol or a similarly named treaty that is not listed does not and answers "belirsiz". The Constitution articles quoted in the notes (Art. 11, 90/5, 104/17, 115 repealed, 119, 124)
were fetched live with `tr_mevzuat_madde_getir(number="2709")` on 2026-12-28.

`dayanak` (legal basis) is read from the record's own text for tiers 4 to 8: the "Dayanak" article, the "Dayandığı
Kanunun Tarihi ... No" line of a bylaw's header, or a basis sentence that names a higher norm and says "dayanılarak
hazırlanmıştır" or "gereğince karar verilmiştir". A sentence about norms issued under the record ("bu Karara
dayanılarak çıkarılacak tebliğler") is not a basis. `dayanak_normlar` keeps only the norms the basis phrase attaches
to (walking back from "dayanılarak" over article, paragraph and item words and "ile", "ve"), one and two digit CBK
numbers included. The basis sentence is found by first locating the phrase and then reading its sentence, so the
time grows linearly with the text (the old single pattern took 43 s on 20,000 characters of dense text). `mevzuat_madde_getir` opens no extra Bedesten request for it.

### Binding force of decisions and annulments (T064)

`baglayicilik` is read from the source's own fields, never guessed:

- **Bedesten case law**: the chamber field (`birimAdi`). A chamber naming an İçtihat(ları) Birleştirme board is
  binding (Court of Cassation: 2797 Art. 45/5; Council of State: 2575 Art. 40/4). Probed on 2026-12-28: Bedesten's
  chamber filters `IBK` (both courts) and `DBGK` returned no decisions, and the two decisions filed under the Court of
  Cassation's "Büyük Genel Kurulu" were not unification decisions; that chamber is therefore `belirsiz`, to be
  checked in the text. Other chambers are persuasive (`yol gösterici`). `ictihat_getir` reads the chamber from the
  saved citation or the first line of the decision text ("22. Hukuk Dairesi 2013/2801 E. , 2013/3617 K."); a body
  that only cites a unification decision does not count. When the court is read from the text, it comes from the
  deciding board's name or the upper case heading line, not from another court named earlier; when both courts
  appear and neither tells, `belirsiz`.
- **Constitutional Court**: every decision is binding (Art. 153/6). The outcome is the source's own label
  (`kararTuruDosyaSonucuLabel` "Esas - Ret", `kararTuruBasvuruSonucuLabel` "Esas (İhlal)", probed 2026-12-28) in
  `karar_sonucu`; without it a note says the effect of a dismissal and of an individual application is assessed
  separately.
- **Resmî Gazete Yargı section**: unification decisions (read by `ibk_alanlari` from the fihrist title) and AYM
  decisions are binding (the unification item notes that the title does not state the outcome, which may be "no
  ground to unify"); Court of Jurisdictional Disputes decisions are binding in the dispute they settle (2247 Art. 28/2
  and Art. 29; Constitution Art. 158/1), with a note that they are persuasive in other similar cases;
  `normlar.UYUSMAZLIK_BAGLAYICILIGI` is the single place to change it.
- **Annulments**: Bedesten writes AYM annulments as footnotes ("Anayasa Mahkemesinin 25/6/2026 tarihli ve E.: 2026/48,
  K.: 2026/149 sayılı Kararı ile ... iptal edilmiştir. ... dokuz ay sonra (30/8/2027) yürürlüğe gireceği ...").
  Only a realised annulment counts ("iptal edilmiştir", "iptal edilmiş olup", "iptaline karar verilmiştir", the
  "(İptal: ...)" note); a request, a dismissal or "iptal edilmesi" is not one, and a cited decision with no clear
  annulment answers IA. The deferral date is taken from the footnote ("(30/8/2027) yürürlüğe", "30/8/2027 tarihinde
  yürürlüğe", "30/8/2027 tarihinden itibaren yürürlüğe"), or computed from the Gazette date and period it states.
  When "yürürlüğe gir" or "ertelen" appears but no single plausible date is read, or the decision is less than 13
  months old and the footnote says nothing about deferral (Bedesten's TMK Art. 187 note omits it), the answer is IT;
  the date is never guessed.

## Company identity and the trade registry (T089, 2026-12-07)

The Turkish Trade Registry Gazette (TTSG, TOBB) is not the Official Gazette: registry notices are not searched with
the `resmi_gazete_*` tools. Since 2026-12-01 the TTSG notice search needs an e-Devlet or e-signature login, the
MERSİS company search a MERSİS login, and the İTO Bilgi Bankası a reCAPTCHA; the İZTO member search answers through
a DevExpress callback and was not probed (link only). The hosted server reaches none of them and never tries.
`sirket_ara` reads what is open and links the rest:

- GLEIF (`api.gleif.org`, open data): `filter[fulltext]` in Turkish upper case, a second try without Turkish letters
  when the first finds nothing; `filter[entity.registeredAs]` for a MERSİS number; `/lei-records/<LEI>` for an LEI.
  The MERSİS number is taken only when the registration authority is `RA000560` (MERSİS; checked on live records).
  City filters use `entity.addresses.city` (the field GLEIF lets you filter on); GLEIF matches Latin case but tells
  İ from I, so a Turkish city goes in Turkish upper case (2026-12-07: `İSTANBUL` 6,782 Turkish records,
  `ISTANBUL` 760). The same fix is in `gleif-mcp` (`gleif_search_entities`, which returned HTTP 400 with a city).
- ATO member search removed on 16.12.2026: it answered GitHub's machines abroad with a different page and kept
  closing the deploy gate. Do not re-add it.
- Officer and partner names are not returned: GLEIF does not carry them.
- Behind a login: the lawyer opens the page in the browser Arthur opens for UYAP, signs in and solves the CAPTCHA,
  and the local bridge in arthur-uyap (`tr_ticaret_sicili_sayfa_oku`, `tr_ticaret_sicili_pdf_oku`) reads only that
  page or the PDF the lawyer saved. It sends no request to the site (a 2026-12-07 run on the TTSG home page kept the
  tab's resource count at 67 before and after the read). Audit of the terms: the office report
  `departments/engineering/reports/2026-12-07-T089-denetim.md`.

## Wave 2 of the 2026-12-05 source table (YSK, Etik Kurulu, HSK, AİHM translations, TBMM, İBK)

Checked again on 2026-12-05 and 2026-12-06 before any code, from the workstation (Türkiye) and from a GitHub machine
in the United States; Fly Amsterdam was not probed (no requests from the live app). robots.txt: YSK allows the
paths used, etik.gov.tr serves an empty file, hsk.gov.tr answers 404, inhak.adalet.gov.tr redirects, tbmm.gov.tr is
empty, resmigazete.gov.tr answers 200 without a rule against the archive. None of the six sites has a terms of use
page we could find. Same shared client as wave 1 (one request per two seconds per host, `ArthurLegal-mcp/1.0`,
`allowed_domains`).

**YSK**. The decisions page offers a search behind a CAPTCHA; it is never used. The site publishes two plain lists
(`kararlar.txt`, about 550 KB, and `ilkeKararlar.txt`) that the page itself loads; the adapter filters them and
reads the decision PDF. Principle decisions carry a summary, which is searched and indexed; decisions are indexed
from their PDF, at most 80 a scheduled run. From the United States the lists and PDFs answered, robots.txt was
reset once and the principle list gave one 504: YSK is a T060 (Istanbul server) candidate if this repeats from
Amsterdam.

**Kamu Görevlileri Etik Kurulu**. A selection, not the archive: the violation list has 59 decisions and only some
from each year (from 2025 only 2025/44), the principle list four. Every result says so (`kapsam`). The server does
not send its intermediate certificate, so a plain TLS client fails (from the United States too); the adapter pins
the GeoTrust intermediate by its SHA-256 and verifies the chain as usual.

**HSK**. Two pages: anonymised sample disciplinary decisions (39 PDFs in nine penalty groups, docket numbers and
dates blanked in the source) and principle decisions and recommendations (eight documents). The citation is the
group and label the page prints; the scope line says the selection is not the archive.

**AİHM translations**. 572 decisions in the archive table (case name and date). The application number, the
Section and the decision type are printed in the PDF only: search fills them for the first three results (two
requests each, cached) and says where they are for the others; the index carries them for every crawled decision.
The source line quotes the translation's own note verbatim. The translations call themselves "gayri resmî çeviri";
the tool never writes "resmî çeviri". The binding text is on HUDOC, linked by application number.

**TBMM**. Three DataTables endpoints answer plain GET with JSON (no session). Entry into force is read only from the
Gazette: a bill or committee report says "Resmî Gazete'de yayımlanmadı, yürürlükte değil"; an adopted law shows the
Gazette citation the law page prints, or the same "not published" line. The Assembly's adoption date and the bill
date are never given as the date of entry into force. A second query with the Gazette date filter marks which laws
are published; the first three rows get the citation from the law page. `tr_mevzuat_gerekce(kanun_no=...)` uses the
Assembly path (law page, its bill, the sıra sayısı or the bill text) when mevzuat.gov.tr has no gerekçe, and carries
the same line.

**İBK**. İçtihadı birleştirme kararları bind from publication in the Gazette, so the index is built only from the
Gazette: the daily fihrist is filtered (`resmi_gazete_fihrist/tara(tur="ibk")`), court, board, E and K are taken as
the title prints them, and the decision's page or PDF is read. Some are scanned PDFs (16.04.2025 Danıştay E. 2021/5,
K. 2024/2): without OCR the record still enters the index with the fihrist's own words and the page image is one
`resmi_gazete_ek_sayfa` call away; nothing is filled in from elsewhere. The İBK index is **not** in the scheduled
institution crawl (A65, 2026-12-06): in the 2026-12-05 dry run the Gazette timed out from the United States as well,
every unanswered day cost about 3 minutes (90 s timeout, one retry) and the run was cut at 150 minutes before Rekabet
and EPDK. Until the bounded crawl (stop after unanswered days in a row) opens under T063, the index is filled by hand:
`crawl.py --source ibk --days A:B` (`ibk.tarama_gunleri` gives the last 14 days and one 120 day archive window; a
page took 11 s on average from the United States when the Gazette answered). The live path needs no index:
`resmi_gazete_tara(tur="ibk")` and `resmi_gazete_fihrist(tur="ibk")`. resmigazete.gov.tr timed out from the
workstation on both days.

## Sports law (T071, 2026-12-07)

Probed on 2026-12-06 (Kalite, step 1) and read again on 2026-12-07 from the workstation, one request at a time through
the limit layer with the open client name. Nothing is indexed and nothing is crawled: every source reads, at question
time, only the page or the document the question needs, and keeps no copy (names in decisions are shown live only).
Every answer says what the body is (`nitelik`: not a state source, except the Swiss court and GSB) and carries its
warnings in Turkish, Azerbaijani and English (`uyarilar`, `uyari`, `uyari_diller`, the BDDK shape of T085).

**TFF Tahkim Kurulu, PFDK, AFDK** (`tff_tahkim`, `tff_pfdk`, `tff_afdk`, `sources/tff.py`). The list pages
(`pageID=445`, `238`, `623`) show only the latest meetings (20, 40 and 20; no pager, no count). A search reads the list
once and filters by title, date and meeting number; the list carries no decision text, so a person, club or case number
is searched inside one meeting with `kurum_karari_getir(id=<meeting>, query=...)`. A meeting page (`pageID=247`, `246`,
`1272`) holds every decision of the meeting; decisions are split by their running number (1, 2, 3 ...; a line that
starts with an article number is not a new decision) and the Arbitration Board's case and decision numbers are read
from the first line. The page is windows-1254. robots.txt answers 404. Citation: `TFF Tahkim Kurulu, 04.12.2026
tarihli, 66 sayılı toplantı, E.2026/449, K.2026/938`; a disciplinary board's decision is cited by its number in the
meeting. Each answer carries the finality warning (Law No. 5894 Art. 5/3 for PFDK and AFDK, Art. 6/6 for the
Arbitration Board, read live on 2026-12-07) and `dayanak_cagrisi` for `tr_mevzuat_madde_getir`.

**CAS** (`cas`, `sources/cas.py`). The "Recent decisions" page (`/en/jurisprudence/recent-decisions`, about 300 KB,
534 award rows on 2026-12-07; English, French and Spanish awards together) is read once per search and filtered by
title and case number. A get reads one PDF under `/generated/assets/lists/`; by case number it first reads the list
(two requests). The CAS case law application and its interface are not called. The site serves no robots.txt (the
path answers with the home page). Rows without a case number (media releases, bulletins) are left out.

**FIBA BAT** (`fiba_bat`, `sources/fiba_bat.py`). FIBA's awards page shows the 10 newest awards in its HTML ("Load
More" is a script, not called): number, a date, the parties, a summary and the PDF on assets.fiba.basketball. Older
awards are read by their PDF address under `/image/upload/` (the page links over http; the same file is read over
https). robots.txt on both hosts closes only sign in routes. The page's date is shown but kept out of the citation:
the page does not say which date it is.

**Link only** (`sources/spor_baglanti.py`; no client, no request). `fifa` (the decision list loads from `/api/`, which
FIFA's robots.txt disallows; the documents are on digitalhub.fifa.com, whose robots.txt disallows every path), `uefa`
(the list loads from an undocumented interface), `isvicre_federal` (the court's site answers our client name with a
firewall page; the answer recommends the OpenCaseLaw.ch connector and Fedlex, including how OpenCaseLaw.ch is added in
ChatGPT according to its own page), `tff_uck`, `tff_etik`, `tff_kulup_lisans`, `tff_doping`, `gsb_tahkim` (no
decisions published), `wada` (firewall challenge), `tdmk` (the domain did not resolve on 2026-12-06). The answer has no
`results` key, so it cannot be read as "no decision": `tur: yalnız bağlantı`, `baglantilar`, `neden`, the S8 warning
and, where it helps, `dayanak_cagrisi` or `ilgili`.

Addresses a user gives are read only on the source's own host and listed paths (`spor_ortak.izinli`: https, exact host,
port 443, no user info, no `..`). Accuracy items: `kurum-tff-*`, `kurum-cas-*`, `kurum-fiba-bat-getir` and one
`kurum-*-yalniz-baglanti` item per link only source.

## Switzerland and United States (T090, 2026-12-07)

Two backends of their own next to this one, in the hosted endpoint under `ch_` and `us_`: `ch-fedlex-mcp/` and
`us-federal-mcp/`. Both are live, keep no index, and pass every request through this folder's `sinir.py` with their
own host values (a table in each client, `fedlex.SINIRLAR` and `usfed.SINIRLAR`; the machine share is applied as
above). `ch_` gives the citation built from the source's own fields and the permanent official link, not the text.
`us_` (T100, 2026-12-09) searches in the source's own words (its instructions steer the model to heading words and
terms of art, and to a second and third phrasing) and reads the full text of the best hits: Federal Register
documents and United States Code sections from govinfo, CFR sections from the eCFR (the annual CFR edition on govinfo
when the eCFR does not answer). Live smoke tests and recorded fixtures on 2026-12-07 and 2026-12-09 (`duman.py` in
each folder); three items in this folder's accuracy test (`arama_kalemleri.json`, field `arka_uc`) and six in
`kalite/yabanci_arama_kalemleri.json` (T100).

| key | Publisher | Upstream | Method | Interval | Daily cap | Not read | Citation shape |
|---|---|---|---|---|---|---|---|
| `ch` | Swiss Federal Chancellery (Fedlex) | `fedlex.data.admin.ch/sparqlendpoint` | SPARQL POST, JSON results | 2 s | 500 | `/filestore/` (the act files) | `SR 220, Bundesgesetz vom 30. März 1911 … (OR), https://fedlex.data.admin.ch/eli/cc/27/317_321_377` |
| `us` Federal Register | Office of the Federal Register; text GPO | `www.federalregister.gov/api/v1/documents.json`, `/documents/<number>.json`; text `www.govinfo.gov/content/pkg/FR-<date>/html/<number>.htm` | JSON GET, named fields only; HTML GET | 2 s | 500 | the Federal Register's own full text pages (access page) | `Regulations Implementing the Privacy Act, 91 FR 75462 (2026-11-23), document 2026-23762` |
| `us` eCFR | Office of the Federal Register and GPO | `www.ecfr.gov/api/search/v1/results`, `/api/versioner/v1/titles.json`, `/versions/title-<n>.json`, `/full/<date>/title-<n>.xml` | JSON and XML GET (gzip) | 2 s | 500 | the eCFR web pages | `12 CFR 1026.52` with `https://www.ecfr.gov/current/title-12/section-1026.52` and the text date |
| `us` CFR annual edition | GPO (govinfo) | `www.govinfo.gov/link/cfr/<title>/<part>?sectionnum=<n>&year=mostrecent&link-type=xml`, redirect to `content/pkg/CFR-…` | XML GET, only when the eCFR does not answer | 2 s | 500 | | `12 CFR 1026.52`, edition date (e.g. 2026-01-01) and a warning in three languages |
| `us` United States Code | GPO (govinfo) | search `api.govinfo.gov/search` (POST, `collection:USCODE`, key in `X-Api-Key`); text `www.govinfo.gov/link/uscode/<title>/<section>?link-type=html`, redirect to `content/pkg/USCODE-…` | JSON POST; HTML GET | 2 s | 500 | `uscode.house.gov` (firewall answers automated requests) | `42 U.S.C. 1983`, edition year and the date the edition runs to |

Not included, and why: Swiss Federal Supreme Court decisions (`bger.ch`: reuse terms not confirmed, the home page
sits behind a firewall page), bills through Congress.gov, CourtListener (a third party service with its own
account). The United States Code search runs only where `GOVINFO_API_KEY` holds an api.data.gov key; without it the
search answers `NO_KEY` with the warning line and sections are fetched by citation.

## Foreign official sources read live (T088, 2026-12-07)

Five backends read an official source when a question comes; there is no index and nothing is crawled. Each was
probed live on 2026-12-07 before any code (robots.txt, terms of use or licence, the endpoint itself), from the
workstation in Türkiye; the terms pages were read in the built in browser pane because the Brave extension was not
connected that day. Fly Amsterdam was not probed (no requests from the live app). Every source below has a confirmed
licence or condition, so every tool is on by default.

| prefix | source | endpoint | documented or pinned | terms (checked 2026-12-07) | citation fields |
|---|---|---|---|---|---|
| `it_` | Normattiva (IPZS) | `api.normattiva.it/t/normattiva.api/bff-opendata/v1/api/v1/`: `ricerca/semplice`, `atto/dettaglio-atto-urn` (POST, JSON); for the index (T101) `collections/collection-predefinite`, `collections/download/collection-preconfezionata`, `ricerca-asincrona/*` | documented: "Specifiche API Open Data" (rev. 09/01/2025) and `openapi-bff-opendata.json` | CC BY 4.0 since 1 January 2026 | `LEGGE 7 agosto 1990, n. 241, art. 2` from the act's own type, date, number and article; URN and portal link |
| `echr_` | HUDOC (European Court of Human Rights) | `hudoc.echr.coe.int/app/query/results`, `/app/conversion/docx/html/body` (GET) | **pinned**: the endpoints the HUDOC page itself calls; no public API document | "© ECHR-CEDH", free reproduction for information and education, commercial use needs written permission; no robots.txt | case title, application number, date and ECLI as HUDOC prints them; `itemid` link |
| `cz_` (acts) | e-Sbírka (Ministry of the Interior) | `opendata.eselpoint.gov.cz/sparql` (GET, SPARQL JSON) | documented: `opendata.eselpoint.gov.cz/llms.txt` | national catalogue record: CC0 equivalent, no copyright work, no database right, no personal data; attribution "e-Sbírka, Ministerstvo vnitra ČR" | `526/1990 Sb., § 1, ve znění účinném od 13. 5. 2026` from the act citation and version date; ELI and portal link |
| `cz_` (courts) | rozhodnuti.justice.cz (Ministry of Justice) | `/api/opendata/{y}/{m}/{d}?page=N`, `/api/finaldoc/{uuid}` (GET, JSON) | documented tree on `/opendata/`; record fields **pinned** from the 2026-12-07 answer | national catalogue record: CC0 equivalent; the record says it holds personal data (decisions are anonymised, the judge is named); no robots.txt (404) | court, case number, `ze dne D. M. YYYY`, ECLI, decision link |
| `kz_` | Adilet (НЦПС «Әділет») | `adilet.zan.kz/api/documents/by-ngr/{NGR}` (GET, JSON) | **pinned**: the endpoint the Adilet page itself calls | robots.txt `Disallow: /api/` with `Allow: /api/documents/by-ngr/`; terms: texts of normative legal acts are not copyright works, professional use free, source "НЦПС «Әділет»", no overloading robots | official Russian title and adoption line, registration number, article; Russian, Kazakh and English page links |
| `il_` | Knesset OData | `knesset.gov.il/Odata/ParliamentInfo.svc/KNS_IsraelLaw` (GET, OData v3 JSON) | documented `$metadata`; query shape pinned from the 2026-12-07 answers | laws are public domain; non commercial use with the source "אתר הכנסת"; the site invites app developers to the OData service; robots.txt does not close `/Odata/` | Hebrew law name as the source prints it, law id, publication date, validity; Knesset law page link |

**One client, one limit.** All five use one shared client, `canli_kaynak.py` (the master copy lives in
`it-normattiva-mcp`; the others are byte copies, checked by `tests/test_canli_kaynak_kopyalari.py`). No other
module of these backends opens a network connection (the same test checks this). Every request passes through
`arthur-tr-hukuk-mcp/sinir.py` before it is sent and reports back after it: the six hosts have no row of their own,
so the default applies (at least 2 s between requests, one at a time, 1000 a day for the whole server, scaled by the
machine count, the server's `Retry-After`, a 5 min stop after 3 errors in a row). When the limit is reached nothing
is sent and the tool returns `error_code: UPSTREAM_RATE_LIMIT` with the three language UYARI line. The client
sends `Arthur/1.0 (+https://arthurlegal.ai; resmi kaynak, tek istek)`, speaks https only to the backend's
allowlisted hosts, follows no redirect at all (each hop would be a second request the limit layer does not count;
none of these endpoints redirects, all ten tools checked live on 2026-12-07), reads at most 8 MB, waits at most
30 s, never retries, and answers the same request from a 15 minute cache. The cache is shared by the five backends
and capped at 32 MB in all; a response over 1 MB is not kept, expired entries go on every insert, errors are not
cached. HTML from the source is turned into text with scans that stay linear on broken markup (thousands of
unclosed `<script>` or `<h3>` tags).

**Requests per call.** `it_search_articles` 0 (the local index), `it_search_acts` 1, `it_get_article` 1; `echr_search` 1, `echr_get_document` 2 (record and
body); `cz_get_act` 2 (act record and the version's text fragments), `cz_court_decisions_by_date` 1,
`cz_get_court_decision` 1; `kz_get_document` 1; `il_search_laws` 1, `il_get_law` 1 (law, documents and bindings in
one `$expand`).

**Warnings.** When a source cannot be read the result carries `uyari` (Turkish) and `uyarilar` with the same line
in Turkish, Azerbaijani and English, pointing at the official page: `UYARI: veri çekilemedi, teyidiniz gerekli:
<link>`. A record that does not exist answers `found: false` with the `NOT_FOUND` line, never an empty success.

**Known limits.**

- Normattiva: search returns matches in date order, not by relevance, and matches the words anywhere in the text:
  "procedimento amministrativo" gave 2179 acts and Law 241/1990 was not on the first page. The title search of
  `ricerca/avanzata` (`titoloRicerca`) matches the words one by one (884 acts, same date order), so it is not used.
  No order is invented here: the description sends a known act to year and act type code (241/1990 ninth of 15)
  or straight to `it_get_article`. A URN that the service cannot resolve answers HTTP 500 rather than 404; the tool
  turns it into the UYARI line with the portal link. `atto/dettaglio-atto` (lookup by internal code) answered "Errore generico" even
  with the manual's own example body on 2026-12-07 and is not used.
- Normattiva article index (T101): because of the date order above, `it_search_articles` answers from a local
  index of the official open data collections (`collections/download/collection-preconfezionata`, "Codici", AKN,
  current versions; the asynchronous custom collection flow for L. 300/1970, L. 392/1978 and D.lgs. 23/2015; the
  Costituzione article by article from `atto/dettaglio-atto-urn`, since its export comes back empty). The codes sit
  in an annex of their approving decree, so their URN carries the annex number (`;262:2~art2043` for the Codice
  civile); `it_get_article` adds it when the code has one annex of articles and asks for it when there are more.
  The refresh (`kurum-taramasi.yml`, job `italya`, Monday and Thursday) reads the collection list, downloads only a
  newer collection, and stops at once on 403, 409 or 429; it is never retried. A body is a protection page only
  when it is neither JSON nor a zip archive and is HTML or carries the block phrase: the phrase "sistemi di
  protezione" also stands in statute text (Codice della protezione civile art. 11, 17, 18) inside ordinary JSON
  answers, and those are data. On 2026-12-09 the API also answered HTTP 500 "Errore generico della chiamata,
  riprovare più tardi" (code 1000) for a while: an outage, the tool falls back to the dated index text. Articles of
  annexes numbered like "Allegato I.1" and the Costituzione's transitional provisions are not in the index.
- HUDOC: undocumented. If the answer changes shape the tool returns the UYARI line, not an empty list. The
  relevance order is HUDOC's own: its search page sends `rankingModelId=11111111-0000-0000-0000-000000000000`
  (pinned from the 2026-12-07 answers, `hudoc.SIRALAMA_MODELI`). Without it the order is arbitrary: for application
  14305/17 the Grand Chamber judgment (001-207173) was 22nd of 22 and a Polish summary first; with it the judgment is
  first. With a free text query the ranking model also leaves out translations that match only through their
  metadata ("pre-trial detention", Türkiye, Grand Chamber, 2015 to 2026: 13 without, 8 with; the five missing are
  translations, every English and French judgment stays). `newest_first` sorts by date and sends no ranking model. The Turkish
  translations of the Ministry of Justice stay in `tr_kurum_karari_ara(kurum="aihm_ceviri")`; the two tools name
  each other in their descriptions, and HUDOC is the binding text.
- e-Sbírka: the open data does not carry the text of every version (some versions had no fragments on 2026-12-07);
  the tool says so with `METIN_YOK` and does not fall back to an older version. An ordered SPARQL query returns at
  most 10000 rows (30000 gave HTTP 500, Virtuoso SR353), so a whole act longer than that is marked `truncated`;
  ask for a paragraph. Fragment ids may change until 15 January 2027 (llms.txt); the ELI address is the stable
  key. Daily dumps are never downloaded (llms.txt allows one a day after 05.00; this tool asks for one act).
- rozhodnuti.justice.cz: no free text search. The tool lists the decisions published on one day, 100 a page, and
  filters that page by court, keyword or cited provision.
- Adilet: no search. robots.txt keeps search results closed, so the tool takes only the state registration number
  (NGR, for example `K940001000_`) and reads the Russian text; Kazakh and English pages are linked.
  Since 2026-12-10 the server sends only its leaf certificate (CN=zan.kz), without the intermediate; OpenSSL on
  Linux then fails with "unable to get local issuer certificate". The official intermediate (GoGetSSL G2 TLS
  RSA4096 SHA256 2022 CA-1, from the leaf's AIA address, under DigiCert Global Root G2) is pinned in
  `kz-adilet-mcp/guven/` and added for this host only (`canli_kaynak.ara_sertifika_ekle`); verification stays on,
  the chain must still reach a system root.
- Knesset: OData carries the reference, validity and amendment bindings, not the text of the law. The law page on
  `main.knesset.gov.il` asks robots for a challenge; the tool never opens it and gives the link for a person.
  Publication references through `KNS_Law` did not resolve on 2026-12-07 and are not used.
- Matsne (Georgia) is out of scope for T088.

**Accuracy items.** `kalite/yabanci_arama_kalemleri.json` holds seven questions with a known answer, at least one
per source, measured live on 2026-12-07 (all passed on `/mcp`, `/openai/mcp` and `/directory/mcp`). The same
script as the Turkish items measures them through the gateway every day
(`.github/workflows/yabanci-dogruluk.yml`, 08:17 Türkiye time); they are not part of the deploy gate, because an
outage abroad should not stop a deploy of the Turkish tools. A failed item opens one issue. Offline,
`tests/test_yabanci_dogruluk.py` runs six of the items against the recorded answers in each backend's
`tests/fixtures`, so a renamed field fails in CI before the daily run.

## Removed on 2026-09-06 (official endpoint does not answer reliably)

| Kurum | What happened | Evidence |
|---|---|---|
| KİK (EKAP v2; link only since 2026-12-07, see T093 below) | signed JSON API answers HTTP 500 with both the 2026-05 and 2026-09 header schemes | `POST /b_ihalearaclari/api/KurulKararlari/GetKurulKararlari` → 500 "Sunucu hatası oluştu" |
| Sayıştay (re-added 2026-12-05) | WAF answered 418 to every DataTables POST, from Fly and from a workstation; on 2026-12-05 the page's own flow (token and cookie) answers from the workstation and from abroad | `POST /KararlarTemyiz/DataTablesList` → 418 then, 200 now |
| TÜRKPATENT | no decision database; research portal needs a reCAPTCHA v3 token per call | `/yidk-kararlari` 404 shell, `/api/research` 500 |
| İSTAÇ | `istac.org.tr` does not resolve (Fly, workstation) and does not answer by IP | `getaddrinfo failed` / connect timeout |

The adapters live in git history (`git show db9a7ea^:ArthurLegalTR/sources/<name>.py`). Re-adding one requires a
live search **and** fetch to pass from the deployed machine, not from a browser.

## Kaldırılanlar 2026-12 (T099, A137)

On 9 December 2026 every research tool and institution key was probed live once (polite rate, one request per
source). The ones that gave no text, answered every call with the UYARI line or read no decision left the endpoint.
The code stays: modules are dropped from `sources.MODULES` (Turkish keys) or from the gateway's load table
(`server.py` `STDLIB_BACKENDS`, `REMOVED_TOOLS`, `CONDITIONAL_TOOLS`), nothing is deleted, so the shared client
copies and test samples of the remaining tools are untouched.

| Removed | Why (live, 2026-12-09) | Live path that stays |
|---|---|---|
| `epdk_sicil` | `UPSTREAM_FORMAT`, the day before a 429 quota | EPDK Board decisions (`kurum="epdk"`) |
| `ibk` | `INDEX_EMPTY`, semantic search 0 | `resmi_gazete_tara(tur="ibk")`, `resmi_gazete_fihrist(tur="ibk")` |
| `kik` | link only by design (EKAP behind a human verification check) | `resmi_gazete_tara(query="Kamu İhale Kurulu")` |
| `fifa`, `uefa`, `isvicre_federal`, `tff_uck`, `tff_etik`, `tff_kulup_lisans`, `tff_doping`, `gsb_tahkim`, `wada`, `tdmk` | link only by design, no decision read | `tff_tahkim`, `tff_pfdk`, `tff_afdk`, `cas`, `fiba_bat` stay |
| `pl_` (five tools) | Sejm API "Request Rejected" and unparseable JSON on search, raw HTML text, index 2015 to 2026 only | none |
| `ch_` (two tools) | Fedlex gives `text: null` | **back with T115 (2026-12-13)**: official article text from the Fedlex file store, version in force today; case law and article search from OpenCaseLaw (CC0) |
| `il_` (two tools) | Knesset OData gives the reference, not the text | none |
| `cz_` (three tools; T103, 2026-12-10) | e-Sbírka lists the fragments of the 2026-01-01 Civil Code version (89/2012 Sb.) without order, content or text, so the current version has no text; the court tool has no text search | none |
| `nl_search_legislation`, `nl_search_caselaw` | links only; index of summaries for 2026-10-05 to 2026-10-25 | **back with T115 (2026-12-13)** under the same names, live: wetten.overheid.nl text search over the law valid today (phrase first), official article text from the Basiswettenbestand XML (`nl_get_provision`); the courts' own full-text search on uitspraken.rechtspraak.nl (`/api/zoek`, relevance); `nl_get_decision` back, `nl_browse_caselaw` and `nl_list_vocabulary` not |
| `fr_search_case_law`, `fr_get_case_decision` | `configured: false` (no PISTE credentials) | listed again once the credentials exist |
| `az_` (six tools; T105, A150, 2026-12-10) | search puts the amending laws ahead of the Labour Code; a question sentence finds nothing (full text by id works) | none |
| `at_` (three tools; T105) | first semantic hit a section repealed in 2018; case-law hits are legal propositions (text works) | **back with T115 (2026-12-13)**: RIS asked for the version in force today, a search with no hit retried one word left out, official provision text; judgments instead of Rechtssätze, norm searched in the judgment text |
| `es_` (five tools; T105) | a question sentence finds nothing; one word puts an expired 1982 decree first (text works) | none |
| `fi_` (four tools; T105) | index 2025 to 2026 only; the Employment Contracts Act is not found (text by number works) | none |
| `uk_` (five tools; T105) | title search; the Employment Rights Act 1996 not in the first five (section text works) | **back with T112 (2026-12-24)**: search by section over legislation.gov.uk text, official provision text with the amendments not yet applied; UK Supreme Court and GOV.UK tribunal decisions in full text. Court of Appeal and High Court judgments (Find Case Law) are not read |
| `eu_` (four tools; T105) | title search only; a question sentence finds nothing (text works) | none |
| `jp_` (five tools; T105) | the Labour Contracts Act not among the hits for "dismissal" (article text works) | none |
| `de_gesetz_ara`, `de_norm_getir` (`de-gii-mcp`; T105) | law names only, no question search | `de_case_search` (`de_search` left with A171) |
| `de_rii_case_search`, `de_rii_get_case_text` (T105) | no keyword search (court and docket filters only) | `de_case_search` (same courts, full text) |
| `us_search_cfr`, `us_get_cfr_section`, `us_cfr_section_history` (T105) | first hit a section that ended in 2018 | `us_search_federal_register`, `us_search_uscode` |
| `nl_browse_caselaw`, `nl_get_decision`, `nl_list_vocabulary` (T105, A151) | no search with the question (date, court and area filters; text by ECLI) | none |
| `kz_get_document` (T105, A151) | no search; an act only by its state registration number | none |
| `kgk` (A171, 2026-12-11) | two subpages of the decisions page were not read in the 11.12 check; not in Arthur's source claim | `resmi_gazete_tara` for decisions published in the Gazette |
| `titck` circulars, `tur="genelge"` (A171) | most attachments are scanned PDFs without a text layer; not in Arthur's source claim | the three TİTCK lists (`ruhsat_iptal`, `kozmetik_guvensiz`, `referans_fiyat`) |
| `ie_` (four tools; A171), `gleif_`, `scholar_`, `contracts_` (gateway) | not in Arthur's source claim; Ireland: Acts from 2015 on, as first enacted, no amendment applied | `tr_sirket_ara` keeps its GLEIF lookup |
| `de_search`, `de_get_act`, `de_get_text`, `de_list_publishers`, `de_recent_changes`, `de_coverage` (A171) | NeuRIS legislation without the core codes; not in Arthur's source claim | gesetze-im-internet.de, else dejure.org (official pages, no tool); `de_case_search` |

`us_` (T100) and `it_` (T101) were on the same list and were rebuilt to bring full text instead.

A desk released before the change may still send a removed key: `server.KALDIRILAN_KURUMLAR` answers in Turkish,
Azerbaijani and English that Arthur does not read the source, with its official page and, for `ibk` and `kik`, the
live Gazette path. `kgk` and a TİTCK circular (A171) get the same answer, saying the text could not be read in full;
the TİTCK answer also lists the three types that stay. The answer carries no data.

**Return condition.** A removed source comes back when it searches the official source live (or, where the source
has no search, from an index under the A133 rule), brings the **full** text, passes at least one measured item in
the live accuracy test and keeps the institution hook limits (`sinir.py`). Each upgrade path (Fedlex text, Dutch
higher court summaries, Polish general courts, İBK back to 2005 from the Gazette, Judilibre through the DILA dump)
is its own task.

## Wave 3 (T070, 2026-12-07: BEDK, EPDK registry, TİTCK, KGK, ÇSGB; UYAP Emsal measured)

Checked again on 2026-12-07 from the workstation before any code. robots.txt: bedk.adalet.gov.tr and csgb.gov.tr
answer 404, kgk.gov.tr answers its own 404 page with status 200 (no rules), titck.gov.tr answers HTTP 500 (A74: the
pages are read at the polite rate with the open client name), apigateway.epdk.gov.tr is a documented service.
None of the five sites has a terms of use page against reading what they publish; no login, CAPTCHA or firewall
is met on the paths used. Every request goes through the T063 limit (table above): no new row loosens an existing
one.

**BEDK**. The Board publishes no decision database. Its decisions page links one book, "Bilgi Edinme
Değerlendirme Kurulu Kararları Işığında Bilgi Edinme Hakkı Kanunu" (4th edition, June 2026, 3.3 MB, 676 pages).
`bedk.crawl` splits it by article of Law 4982: 199 sample decisions (165 with date and number, older ones without,
cited by the book's page), 28 article notes, 7 principle decisions in force (the same seven as the table of
contents) and the table of contents. Parsing takes about 20 s; the book is downloaded again only when its file
stamp changes (`bedk:kitap:<stamp>` record). Fewer than 20 sample decisions means the layout changed: nothing is
written. Every answer says it is the Board's selection, not the full archive (B1). Decisions are already
anonymised in the book.

**EPDK registry**. EPDK lists its web services on its own page; each registry has a Swagger 2.0 description
without authentication. The client was written from those files and checked against live answers. A registry row
is not a Board decision: every answer says so (S1) and points to `kurum='epdk'`. The tax number column is never
shown (it can identify a sole trader); `vergi_no` still searches. Nothing is stored.

**TİTCK**. Circulars are searched in the live list and indexed with their text (page and PDF). Some circulars are
scanned PDFs with a one line note on the page (2026/1 on 2026-12-07): the answer names the scanned attachment
(`taranmis_ekler`, T5) and the index skips it instead of storing the note as the circular. The three lists are
registries read live once per six hours and never indexed; an Excel file is read with the standard library
(`xlsx.py`, parts over 40 MB refused). The retail drug price list (`/dinamikmodul/88`) asks for a login and is not
read (T3 says so).

**KGK**. The decisions page and its group pages are server rendered; the search reads the entry page, the four
groups and at most 15 subpages one level below (about 30 s at 2 s per request on the first search, then a
12 hour cache) and searches titles. One call reads the tree for at most 60 s (T087 G1, 2026-12-07: the site
accepted the connection and sent nothing, and the caller's timeout ran out before K2): a page's timeout fits the
time left (at most 30 s), no page is asked for with less than 10 s left, and the next search goes on from the
first page not read, so a page is asked for once per 12 hour round (a subpage that fails gets one more try in a
later call). A partial list says so (`eksik`, `okunmayan_sayfa`, K4 and the UYARI line) and never answers "no
decision"; a site that does not answer gets K2 within the 60 s. A `get` never walks the tree: a KGK PDF is one request, a decision published
in the Gazette is not fetched at all and is sent to `resmi_gazete_getir` (K3). No local index: the list is small,
titles carry the subject and the full text is one `get` away.

**ÇSGB**. The list gives the subject of each opinion and its PDF; date and number are read only from the letter's
head (between the number line and the subject line, never an "İlgi" date). Most published letters are the
Ministry's cleaned copies without that head (2026-12-07): the answer says the date and number are not in the
published text (C3) and the citation uses the subject line. Opinions are indexed once (`csgb_tsg:<id>`, the same
id as the live result, so `_tam_metinle` finds the full text).

**UYAP Emsal** (measured, no adapter). The application bundle of emsal.uyap.gov.tr calls
`bedesten.adalet.gov.tr/emsal-karar/` (`getEmsalKarar`, `getKararSayisi`, `getBirimler`, `getDocContent`) with the
decision types KYB, YERELHUKUK, ISTINAFHUKUK and UYUSMAZLIK: the backend `ictihat_ara` already uses. A count by
count comparison would call an undocumented interface and waits for the owner's decision (A72).

Scheduled scan: `bedk` (one book, about 30 s), `titck` (circulars, at most 30 new a run, about 250 s the first
time) and `csgb_tsg` (at most 30 a run, about 45 s) are in `ek_tarama.plan`, far under the 900 s budget per source.
`epdk_sicil` and `kgk` are live only.

## KİK, link only (T093, 2026-12-07)

Probed on 2026-12-07 from the workstation with the open client name, 2.5 s between requests, 16 requests in all
(robots, home pages and the application's public static files; the query interface was never called). EKAP v2
(`ekapv2.kik.gov.tr`) is an Angular application. Its shared module binds a Cloudflare Turnstile human verification to
every service base (`/b_ihalearaclari`, `/b_ihalearama`, `/b_han`): the browser solves the challenge, the token goes
to `/b_han/api/human-verification/verify` in the `X-Turnstile-Token` header and the server recognises the check by a
cookie. An anonymous quota answers 429 `API_QUOTA_EXCEEDED` with `suggestSignIn`, and the shell then sends the
visitor to the sign in page. Every answer sets an F5 application firewall cookie. This is a protection against
automated access: no remote adapter is written, and Arthur does not pass the check or sign in on a user's behalf
(decision A123: link now, a local bridge later as a separate task). `www.kik.gov.tr` did not complete a TLS
handshake with the workstation; `www.ihale.gov.tr`, the KİK portal, links to the EKAP queries.

`kik` (`sources/kik.py`; no client, no request) answers `kurum_karari_ara` and `kurum_karari_getir` in the T071 link
only shape: `tur: yalnız bağlantı`, six `baglantilar` (Board decisions, Board decision minutes, complaint query,
debarment query, EKAP tender search, KİK portal), `neden`, the S8 and KIK1 warnings in three languages, and no
`results` key. KİK's regulatory Board decisions are published in the Resmî Gazete's Kurul Kararları section and are
read with `resmi_gazete_tara(query="Kamu İhale Kurulu")` (`resmi_gazete_cagrisi`). Checked live on 2026-12-07: for
23.08.2024 the call returns one item, RG 23.08.2024, S. 32641, "Kamu İhale Kurulunun 12/06/2024 Tarihli ve
2024/DK.D-105 Sayılı Kararı"; the same day's Kamu İhale Genel Tebliği change does not match. No `sinir.py` line: no
host is called. Accuracy item: `kurum-kik-yalniz-baglanti`.

## Not included (and why)

- Kamu Denetçiliği Kurumu: unreachable from abroad on 2026-12-05 (see wave 1 above).
- SEDDK: no public decision listing found.
- TİTCK retail drug price list (`/dinamikmodul/88`): behind a login (wave 3, 2026-12-07).
- UYAP Emsal: the same Bedesten backend and decision types as `ictihat_ara` (wave 3 above); no second adapter.

## France: DILA open data (T092, 2026-12-07)

PISTE (Légifrance and Judilibre APIs) needs an account with a company code; DILA publishes the same funds as bulk
dumps without one (A115). Checked live on 2026-12-07 at https://echanges.dila.gouv.fr/OPENDATA/ (robots.txt: 404):

| Fund | Full dump | Size | Newest delta | Licence (data.gouv.fr) | In Arthur |
|---|---|---|---|---|---|
| LEGI | 2026-11-08 | 1.26 GB | 2026-12-06 | Licence Ouverte / Open Licence (Etalab) | index: articles in force of the codes in force |
| CONSTIT | 2026-11-08 | 13.5 MB | 2026-11-23 | Licence Ouverte / Open Licence (Etalab) | index: every decision |
| CASS | 2026-11-08 | 251 MB | 2026-12-04 | Licence Ouverte | not indexed (size; Judilibre live once PISTE exists) |
| JADE | 2026-11-08 | 1.2 GB | 2026-12-05 | Licence Ouverte | not indexed (size); ArianeWeb and open data links |

The licence allows reuse, commercial included, if the source and the date of its last update are named and no
official character is suggested: every answer from the index carries `dump_date`, the licence line, a TR AZ EN
source line and the Légifrance link. The server never contacts DILA; the index arrives as update files
(`fr-piste-mcp/ek` on `veri/ek`) and is built at boot. Builder, sizes and daily plan: `fr-piste-mcp/README.md`.
