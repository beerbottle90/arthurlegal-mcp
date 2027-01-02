# Changelog

## Yayımlanmamış

### Statute texts are fetched once and kept on disk for up to seven days (28.12.2026, arthurlegal-ofis #38 step 2)

- The first article of a statute cost 3 to 4 Bedesten requests and the in-memory copy was lost at every deploy. With
  the store on, the first call fetches the whole text (search, article tree, full text: 3 requests) and
  `mevzuat_onbellek.py` keeps all three on disk; later articles, also after a restart, cost none. Measured on Labour
  Act 4857 (Art. 17, 18, provisional Art. 1): 6 requests before, 3 after, 0 in a new process; texts identical.
- A copy older than 6 hours is served only when the Gazette was read for every day since the fetch and for the 45 days
  before it. `sources/rg_izi.py` does this in the background (contents pages through `rg_onbellek`, statutes from the
  Gazette, annulments from the Constitutional Court's own database), at most 80 Gazette requests a day per machine. If
  the Gazette cannot be read, the old 6 hour (text) and 24 hour (tree, record) limits apply.
- A new statute or annulment that names the law drops its copies on disk and in memory. While the change is not yet in
  the text the answer carries `islenmemis_degisiklik` and a warning in TR, AZ and EN (`RI`), and the text is refetched
  after 6 hours.
- `mevzuat_getir`, `mevzuat_madde_getir`, `mevzuat_icinde_ara` and `mevzuat_guncellik` write `metin_cekildi`; for
  statutes `rg_denetimi` states the Gazette range read and any act whose text could not be read. The top level
  `fetched_at` of `mevzuat_madde_getir` is now the time the text was fetched, not the time of the answer.
- Only records of type KANUN are kept. `MEVZUAT_ONBELLEK_PATH=off` switches the store and the Gazette reading off;
  `MEVZUAT_ONBELLEK_MB` (100) caps the file. `status`: `mevzuat_kaydi`.

### Hierarchy of norms: tier and legal basis on every legislation record (T064)

- `mevzuat_ara`, `mevzuat_getir`, `mevzuat_madde_getir` (`law`), `mevzuat_icindekiler`, `resmi_gazete_fihrist`,
  `resmi_gazete_tara` and `resmi_gazete_getir` write `kademe`, `kademe_sira` and `kademe_kaynagi` on each
  legislation record: Anayasa, milletlerarası andlaşma, kanun, olağan CBK, tüzük, yönetmelik, adsız düzenleyici
  işlem, birel işlem, or `belirsiz` with a UYARI line. Read from the Bedesten type field, the official title or the
  Gazette section heading; Gazette before Bedesten when they disagree.
- Ordinary CBK records carry Art. 104/17's two rules, bylaws the note that Art. 115 is repealed, treaties Art. 90/5;
  `temel_hak_niteligi` marks the 19 listed fundamental rights treaties (list opened 2026-12-28, see below).
- Lower tier records carry `dayanak` read from their own text (Dayanak article, a bylaw's header line, or a basis
  sentence) with `dayanak_normlar`; when it cannot be read, `dayanak_notu: dayanak okunamadı`.
- Same tier records in one list: the newest by Gazette date carries `sonraki_hukum`. The special provision rule is
  not decided in code.
- Warnings in TR, AZ and EN (`sources/normlar.py`, `hukuk_arastirma_rehberi.normlar_uyarilari`): kademe belirsiz,
  yürürlükte değil, temel hak niteliği belirsiz, dayanak okunamadı, aykırılık şüphesi, lehe güvence, aynı kademede
  çatışma. Research guide and server instructions tell the model to start from the top tier and show the lower norm
  with its basis.
- Accuracy items `kademe-anayasa-2709`, `kademe-olagan-cbk-104-17`, `kademe-yonetmelik-dayanak`.

### Binding force of case law and Constitutional Court annulments (T064, second part)

- `ictihat_ara`, `ictihat_getir`, `ictihat_semantik_ara`, `semantik_ara(kaynak="ictihat_onbellek")`, `aym_ara`,
  `aym_getir`, `uyusmazlik_ara`, `uyusmazlik_getir` and the Gazette's Yargı items write `baglayicilik`:
  `bağlayıcı` for AYM decisions (Anayasa Art. 153/6), Court of Cassation and Council of State unification decisions
  (2797 Art. 45/5, 2575 Art. 40/4; articles fetched live on 2026-12-28), Court of Jurisdictional Disputes decisions
  in the dispute they decide (2247 Art. 28/2 and Art. 29, Anayasa Art. 158/1; fetched live on 2026-12-28) with a
  note in TR, AZ and EN that they are persuasive in other similar matters, `yol gösterici` for other chambers and
  boards, `belirsiz` with a UYARI line when the source fields do not say (the Court of Cassation's Grand General
  Assembly).
- A binding decision never drops out of a shortened, threshold filtered or semantically narrowed list: the
  semantic shortlist reads it first and keeps it after ranking, the cache search keeps it below the limit, the
  Gazette topic filter keeps it below the threshold (`baglayici_korundu`).
- `mevzuat_madde_getir` reads Constitutional Court annulments from the article's footnotes (`iptal`):
  an annulment in effect means the annulled part is not in force; a deferred one says "iptal edildi, yürürlükten
  kalkacağı tarih X" until that date, then switches; a deferred date that cannot be read is never guessed.
  `mevzuat_guncellik` AYM candidates carry the same line (`iptal_durumu`).
- New warnings in TR, AZ and EN: iptal (IP), deferred iptal with its date (IE), iptal date unread (IT), binding
  force undetermined (BB).
- Accuracy items `baglayicilik-ibk-rg`, `iptal-edilmis-hukum-4857`.

### T064 second round: independent review findings and the fundamental rights list

- Fundamental rights treaties list open (decision of 2026-12-28): 19 records, 13 from the Assembly's law pages and
  6 older ones from the Gazette archive, each with approval law, Gazette date and number, and source. The ECHR's
  1954 and current names match; protocols and similarly named treaties not on the list do not.
- Annulments (findings 1 and 2): only a realised annulment counts; requests, dismissals, "iptal edilmesi" and
  "iptali istemi" do not, and a cited decision with no clear annulment answers the new IA warning. A deferral whose
  date cannot be read with certainty answers IT, and so does a decision of the last 13 months whose footnote says
  nothing about deferral. Dates in "30/8/2027 tarihinde yürürlüğe" and "30/8/2027 tarihinden itibaren yürürlüğe"
  are read; an implausible date (before the decision or two years after it) is not.
- Field names (finding 7): the article's annulment row says `hukum_bugun_yururlukte` (is the annulled part in force);
  `mevzuat_guncellik` says `iptal_bugun_yururlukte` (is the annulment in force) and keeps the published
  `bugun_yururlukte` with the same value. The duplicate `iptal_notu` line is gone.
- AYM decisions carry the source's outcome label in `karar_sonucu` ("Esas - Ret", "Esas (İhlal)"); without it a note
  says the effect of a dismissal and of an individual application is assessed separately (finding 3). Gazette
  unification items note that the title does not state the outcome (finding 4).
- The court is read from the deciding board, not from another court named earlier in the text; when both appear
  and neither tells, `belirsiz` (finding 5).
- `dayanak_normlar`: one and two digit CBK numbers, and only norms attached to the basis phrase (finding 6). The
  Constitution article pattern now reads "Anayasanın 104 üncü maddesinin".
- Court of Jurisdictional Disputes (finding 8): `bağlayıcı` by Ertuğ's decision of 2026-12-28, with the 2247 and
  Constitution articles as basis and the persuasive note; the interim BU warning is removed.
  `normlar.UYUSMAZLIK_BAGLAYICILIGI` stays the single place to change it.
- The basis sentence search is linear: the review's three synthetic texts (27 s and 43 s before) take under a
  second together (finding 9).
- Smaller answers (finding 11): a `baglayicilik_kaynagi` shared by every row is written once per answer,
  `baglayicilik_dayanaklari` lists only the cited articles, the binding force and tier guides are shorter (the rules
  stay in the server instructions). Measured offline: `ictihat_ara` with 10 rows 8.7 KB to 7.7 KB, `mevzuat_ara`
  with one statute 1.9 KB to 1.5 KB, `mevzuat_madde_getir` İİK Art. 287 7.3 KB to 7.2 KB.
- `arama_dogrulugu`: a number in a dotted `liste` path is a list index (`items.0.iptal`).

### Constitutional Court rulings annulling several provisions are read as annulments (28.12.2026)

- `mevzuat_guncellik` recognised only the singular "İPTALİNE" in the ruling. A decision written with the plural
  "İPTALLERİNE" came back as `okunamadı`, and one that also rejected part of the application as `ret`, which moved it
  to `metni_degistirmeyen`. Both forms are now read (`iptal`, `kısmen iptal`); rejected annulment requests stay `ret`.

### Bedesten budget: refusals counted, unsent requests cost nothing

- Every refusal writes one stderr line
  (`bedesten_butce: <event> kaynak=bedesten pencere=<used>/<window> bekle_s=<wait>`) and is counted by event since
  the process started, in `status.rate_limits.bedesten_butce.geri_cevrilen`: `butce_dolu`, `oturum_dolu`,
  `butce_kapali` (closed after a 429), `yerel_sinir` (the local source limit) and `sunucu_429`. The line holds no
  search text, session label, IP or decision id.
- A request the local source limit refuses gives its bucket token back, and for Bedesten its window and session
  slots; a request whose `urllib.request.Request` cannot be built takes neither the token nor a source limit turn.
- `sinir.py`: the Bedesten row is `bedesten.adalet.gov.tr` (ictihat and mevzuat); BEDK (`bedk.adalet.gov.tr`, 2 s,
  100 a day) and the ECHR translations (`inhak.adalet.gov.tr`, 2 s, 500 a day) have their own rows. The narrowing
  variable is `KAYNAK_GUNLUK_BEDESTEN_ADALET_GOV_TR`.
- The Bedesten row keeps its 3.5 s spacing per machine (`aralik_makine_basina`), like the bucket and the window:
  each machine leaves from its own IP. Its daily cap is still divided by the machine count; other rows unchanged.
- A full or closed budget answers `retry: false`; `retry_after_s` and `yeniden_saat` say when to ask again.

### Bedesten window shared fairly (17.12.2026)

- Each Fly machine keeps its own window of 35 requests / 10 min (each leaves from its own IP; the measured limit is
  about 40 per IP), instead of 20 each. `BEDESTEN_PENCERE_ISTEK`.
- A session past 15 requests goes on only while more than 10 slots stay free for others (`BEDESTEN_OTURUM_ISTEK`,
  `BEDESTEN_ORTAK_PAY`); a session's own budget full answers in TR, AZ, EN (`neden: oturum`).
- Search answers are kept in memory for 24 hours (1 hour newest first) under a salted key; a full budget gives an
  older answer (up to 7 days) with its age and a warning instead of nothing.
- A full window whose next slot opens within 45 s waits once instead of refusing (`BEDESTEN_KISA_BEKLEME_S`).
- `bedesten_butce` shows the machine (`makine`) and the session's use (`oturum_kullanilan`).

### Ankara Chamber of Commerce (ATO) removed from `sirket_ara`

- The ATO member search, its official search link, the `vergi_no` and `sicil_no` arguments (ATO only), its rate
  limit entry and the accuracy case `sirket-ato-sorulan-once` are gone. ATO answered GitHub's machines abroad with a
  different page and kept closing the deploy gate. `sirket_ara` now returns the GLEIF identity and the official
  search links (TTSG, MERSİS, İTO, İZTO).

### Resmî Gazete contents pages of past days are read once (25.12.2026)

- `resmi_gazete_fihrist`, `resmi_gazete_tara` and `mevzuat_guncellik` downloaded every day's page again on every call;
  on 25.12.2026 the daily cap (750 per machine) filled up and the Gazette was closed to all users for the day.
- `rg_onbellek.py` keeps the page on disk next to the case law cache (`RG_ONBELLEK_PATH`, `off` switches it off).
  Today and the two days before are always read live. "No issue that day" (404) is kept for 24 hours, a page for 30
  days; a page without the Gazette heading and at least one item, and every other error, is never kept.
- When the Gazette does not answer, a kept page still does. Answers say so: `okundu` (the day the page was read),
  `kayitli_gun` (how many of the scanned days came from the record). `status`: `rg_fihrist_kaydi`.

### `resmi_gazete_tara` answers within its time budget (26.12.2026)

- 27 of 47 scans in a 60 answer measurement returned nothing: one request per day at the shared 4 s spacing takes
  over 4 minutes for 60 days, the client gives up at 180 s, and the server kept requesting for nobody.
- A scan now reads the newest day first and stops asking for new days after 75 s. It returns what it read, with the
  unread range in `taranmayan`, the arguments to go on in `devam` and a warning (`sure_uyarisi`). If no day was read
  it is an error, never an empty list. Results are still listed oldest first.
- Two scans running at the same time ask for the same past day once. Source limits did not change.
- One day inside a scan may take up to 30 s (was 15 s): a slow day that does answer is no longer dropped. The accuracy
  item `kurum-ibk-rg-tara` scans only the day it checks, so a day the Gazette does not answer is `ERISIM`, not `KALDI`.

### Bedesten request budget (T113 step 2b)

- The shared Bedesten bucket keeps a rolling window next to the 3.5 s spacing: 40 requests per 600 s by default
  (measured limit about 40 to 45 per 10 minutes per IP, 13 and 14.12.2026), divided by the machine count on Fly;
  `BEDESTEN_PENCERE_ISTEK`, `BEDESTEN_PENCERE_S`.
- A full window answers at once "budget full, retry after HH:MM" in TR, AZ, EN with the UYARI line, as an unavailable
  state (`RATE_LIMITED`, `kaynak_butcesi: "dolu"`), never an empty list. Cached decisions still answer.
- A 429 from Bedesten closes the budget for the uncapped Retry-After (and until the window drains); no retry.
- `bedesten_butce` (remaining budget) in `status.rate_limits`, `ictihat_ara` and `ictihat_semantik_ara`.

### Learning cache of court decisions (T113, A188)

- `ictihat_getir` and `ictihat_semantik_ara` keep every decision they read (text, citation, ids, vector) in
  `ictihat_onbellek.db` next to the index; a cached decision is never fetched from Bedesten again.
- `semantik_ara(kaynak="ictihat_onbellek")` searches the decisions read so far (hybrid); every answer says, in TR, AZ
  and EN, that these are only decisions read before.
- `ictihat_semantik_ara` takes up to three phrasings (`ifadeler`), searched sequentially in the Bedesten bucket;
  `initial_keyword` is no longer required when `ifadeler` is given; a repeated question fetches no decision; answers report `bedesten_istek`, `onbellekten`
  and the embedding tokens used (`gomme`). `ictihat_ara` marks rows whose text is cached (`onbellekte`).
- `status.ictihat_onbellek`: decisions, vectors, citation rows, embedding token total. README "Learning cache".

### Metin getirmeyen kaynaklar listeden çıktı (T099, A137)

- 09.12.2026 canlı yoklamasında karar metni getirmeyen 13 kurum anahtarı `sources.MODULES`'tan çıktı: `epdk_sicil`,
  `kik`, `ibk` ve yalnız bağlantı veren 10 spor anahtarı (`spor_baglanti`). Modül dosyaları yerinde. Kurum listesi
  40'tan 27'ye iner, hepsi karar getirir; `ek_tarama.py` İBK planını taramaz.
- Eski masadan gelen kaldırılmış anahtar şema hatası almaz: `KALDIRILAN_KURUMLAR` üç dilde "Arthur bu kaynağı
  okumuyor" cevabını, resmî sayfayı ve `ibk` ile `kik` için Resmî Gazete'deki canlı yolu verir (`SOURCE_REMOVED`);
  veri dönmez.
- Ağ geçidinde `pl_`, `ch_`, `il_` önekleri, `nl_search_legislation`, `nl_search_caselaw` kalktı; Judilibre araçları
  yalnız PISTE anahtarı varken listelenir. Ayrıntı ve geri dönüş şartı: `docs/SOURCES.md`, "Kaldırılanlar 2026-12".

### ABD tam metin: soruyla arama ve en ilgili metinler (T100)

- `us_` araçları artık metin getirir. Soru üç uçta aranır: Federal Register API, eCFR araması (bölüm başına tek
  satır, güncel sürüm önce) ve yeni `us_search_uscode` (govinfo arama, `collection:USCODE`, ilgi sırası). En ilgili
  iki üç sonucun tam metni getirme araçlarıyla okunur: `us_get_federal_register_document` artık `text` verir (govinfo
  HTML baskısı); yeni `us_get_cfr_section` eCFR'den bölüm metnini metin tarihiyle verir, `date` ile geçmiş tarihteki
  metni; eCFR cevap vermezse govinfo yıllık baskısı, baskı tarihi ve üç dilde uyarıyla; yeni `us_get_uscode_section`
  bölüm metnini baskı yılı ve uyarısıyla verir. Metin pencereli (`max_chars` varsayılan 20.000, `next_offset`).
- US Code araması api.data.gov anahtarı ister (`GOVINFO_API_KEY`, yalnız başlıkta gider); anahtar yoksa araç `NO_KEY`
  ve UYARI satırı döner, bölüm atıfla getirilir.
- İstemci: dört host (`www.federalregister.gov`, `www.ecfr.gov`, `www.govinfo.gov`, `api.govinfo.gov`), her biri
  ortak sınır katmanında; yönlendirme yalnız bu hostlara ve https ile, her adım sınırdan geçer; 403, 429 ya da sınama
  sayfasında host durur, UYARI döner, yeniden denenmez; sıkıştırılmış cevap açılır (üst sınırlı); varlık bildirimli
  XML reddedilir.
- Arama kaynağın kendi sözcükleriyle: üç kaynağın araması anlamı değil metin ve başlık sözcüklerini eşler. Talimat
  ve arama açıklamaları modeli kanunun ya da kuralın terimlerine (bölüm başlığı sözcükleri, "under color of law",
  kurumun yazımıyla "non-compete"), isabetlerin başlıklarını okumaya ve hiçbir başlık cevap vermezse ikinci ve üçüncü
  ifadeye yönlendirir. Canlı ölçüm: düz dil ifadeleri üç soruda da ilk ona girmedi; kaynak sözcükleriyle üçü de 1.
- Her metin `ICTIHAT` notunu taşır (TR, AZ, EN): mahkeme kuralı iptal etmiş ya da durdurmuş olabilir, metin
  değişmez; bu kaynak içtihadı denetlemez, cevap bunu söyler.
- Anahtar yalnız verildiği hosta gider: yönlendirme başka bir hosta geçerse `X-Api-Key` (ve öteki kimlik başlıkları)
  düşer, geri gelmez. govinfo sayfasındaki denetim karakterleri (NUL) metinden ayıklanır.
- Doğruluk: `kalite/yabanci_arama_kalemleri.json`'a altı ABD kalemi (S1 FR rekabet yasağı, S2 CFR geç ödeme ücreti,
  S3 42 U.S.C. 1983 ve üç tam metin); `yabanci-dogruluk.yml` `us-federal-mcp/**` değişince de koşar.

### Bekçi açıkları (T087 takipleri)

- Günlük duman testi: getir taranmış bir PDF bulursa (`error_code` SCANNED_PDF) sonuç yeni `TARANMIS` sınıfıdır,
  alarm değildir: arama sonuç verdi, belge kurumun adresinden indi, araç tasarlandığı cevabı verdi. Etik Kurulu ve
  TBMM'nin en yeni belgeleri görüntü PDF'i (ABBYY FineReader ve Adobe Scan çıktısı, metin katmanı 0). Bir koşuda en az
  üç kaynak taranmış dönerse PDF okuyucu şüphelidir ve hepsi `HATA` olur. YSK'nin 504'ü zaten `ERISIM` sınıfındaydı;
  HTTP 500 de artık `ERISIM` (07.12 dal koşusunda KVKK bir kez 500 verdi, hemen sonra cevap verdi). Kalıcıysa üç
  günlük sayaç issue açar.
- Kurum taraması (`kurum-taramasi.yml`) Fransa DILA dizinini de yeniler (`fr_dila_dizin.py gunluk`, ayrı `fransa`
  işi, aynı sınır katmanı); yeni ek aynı yazma kapısından `veri/ek`'e girer. Elle koşuda `kurum: fr` yalnız Fransa.
  `gunluk` yeni eki yayımlanmış eklerin adlarını ezmeden adlandırır.
- Yabancı kaynak doğruluğu (`yabanci-dogruluk.yml`) Fransa kalemlerini de koşar: dizin `veri/ek`'ten kurulur,
  DILA'ya istek gitmez.

### KGK aramasına süre sınırı (T087 G1)

- `kurum_karari_ara(kurum="kgk")`: Kurul kararları ağacını okuma bir çağrıda en çok 60 sn sürer. Sayfanın zaman aşımı
  kalan süreye sığar (en çok 30 sn), yeniden deneme yalnız iki deneme sığarsa gider, 10 sn'den az süreyle istek
  gönderilmez. Site cevap vermezse K2 (UYARI satırı) bu süre içinde döner. Ağaç yarıda kalırsa sonraki arama kaldığı
  yerden devam eder: bir sayfa on iki saatlik turda iki kez istenmez, iki grupta geçen alt sayfa bir kez istenir. Liste
  eksikken cevap bunu söyler (`eksik`, `okunmayan_sayfa`, üç dilde K4 ve UYARI satırı); eşleşme yoksa "karar yok"
  değil erişim hatası döner. Sınırlar ve kaynak satırı değişmedi. Ağsız test `tests/test_kgk_sure.py` (cevap vermeyen
  yerel sunucu ve sahte saat).

### Kamu İhale Kurumu, yalnız bağlantı (T093)

- `kurum_karari_ara(kurum="kik")` ve `kurum_karari_getir(kurum="kik")`: Kamu İhale Kurumu yalnız bağlantı kaynağı
  (T071 kalıbı, `sources/kik.py`; istek yok, istemci yok). Cevap Kurul kararları, Kurul karar tutanakları, itirazen
  şikâyet başvurusu sorgulama, yasak sorgulama, EKAP ihale araması ve KİK portalının resmî sayfalarını, kararın neden
  okunmadığını (EKAP sorguları Cloudflare Turnstile insan doğrulaması ve girişe yönlendiren isimsiz kota arkasında;
  Arthur doğrulamayı ve girişi kullanıcı adına yapmaz) ve düzenleyici kurul kararları için Resmî Gazete çağrısını
  (`resmi_gazete_tara(query="Kamu İhale Kurulu")`, `resmi_gazete_cagrisi`) verir. `results` taşımaz, "karar yok"
  diye okunamaz. Uyarılar üç dilde (S8 ve KIK1).
- Sunucu talimatı ve araştırma rehberindeki "KİK YOK" cümlesi kaldırıldı; TÜRKPATENT, İSTAÇ ve Kamu Denetçiliği
  Kurumu için cümle kalır. Kurum sayısı 29 karar veren ve 11 yalnız bağlantı (40 toplam). Doğruluk testine bir kalem
  (`kurum-kik-yalniz-baglanti`). EKAP'a yerel köprü ayrı görev.

### Spor hukuku kaynakları (T071)

- `kurum_karari_ara` ve `kurum_karari_getir` üç TFF kurulunu kapsar: `tff_tahkim` (Tahkim Kurulu), `tff_pfdk`, `tff_afdk`.
  Canlı ve dizinsiz: arama kurulun liste sayfasını (yalnız son toplantılar) bir kez okur, kişi, kulüp ya da esas
  numarası toplantının kararları içinde `kurum_karari_getir(id, query)` ile aranır. Künye yayımlanan alanlardan:
  toplantı tarihi ve sayısı, Tahkim'de esas ve karar numarası, disiplin kurullarında karar sırası. Her sonuçta
  "devlet kaynağı değil, federasyon kurulu" niteliği, 5894 sayılı Kanun m. 5/3 ya da m. 6/6 kesinlik uyarısı ve
  madde metni için `tr_mevzuat_madde_getir` çağrısı (`dayanak_cagrisi`).
- `cas` (Spor Tahkim Mahkemesi) ve `fiba_bat` (FIBA Basketbol Tahkim Mahkemesi): yalnız sorulan karar canlı okunur.
  Arama kurumun kendi liste sayfasını bir kez okur, getir yalnız o kararın PDF'ini; dizin ve toplu tarama yok,
  kullanıcının verdiği adres yalnız kurumun kendi PDF yolunda okunur. Metin özgün dilde.
- Yalnız bağlantı (istek yok, karar okunmaz): `fifa`, `uefa`, `isvicre_federal` (OpenCaseLaw.ch ve Fedlex bağlayıcı
  önerisi, ChatGPT notuyla), `tff_uck`, `tff_etik`, `tff_kulup_lisans`, `tff_doping`, `gsb_tahkim`, `wada`, `tdmk`.
  Cevap resmî sayfayı ve kararın neden okunmadığını verir; `results` taşımaz, "karar yok" diye okunamaz.
- Bütün uyarılar üç dilde (`uyarilar`, `uyari`, `uyari_diller`). Kanca sınırı `sinir.py`'de: tff.org 500, tas-cas.org
  200, fiba.basketball 200 günlük; en az 2 sn, tek istek. `Source` iki alan kazandı: `nitelik` ve `baglanti`
  (yalnız bağlantı); bir modül birden çok kaynağı `SOURCES` ile verebilir. Kurum sayısı 24 (karar veren) ve 10
  yalnız bağlantı. Doğruluk testine 16 kalem (`kurum_karari_getir` kalemi de ölçülür).

### İsviçre ve ABD, araç adı denetimi (T090)

- Ağ geçidine iki yeni arka uç, `server.py` yükleme tablosunda birer satır: `ch-fedlex-mcp` (`ch_search_laws`,
  `ch_get_law`; Fedlex SPARQL: İsviçre federal mevzuatının künyesi, yürürlük durumu, bugünkü ve önceki sürümler,
  ileri tarihli sürümler, resmî bağlantı) ve `us-federal-mcp` (`us_search_federal_register`,
  `us_get_federal_register_document`, `us_search_cfr`, `us_cfr_section_history`; Federal Register ve eCFR resmî
  API'leri: künye, özet, tarihli sürümler, resmî bağlantı). Anahtar ve hesap yok; metin okunmaz (robots.txt ya da
  erişim sayfası), cevap resmî bağlantıyı verir ve bunu TR, AZ, EN notla söyler. Her ana bilgisayar bu klasörün
  `sinir.py` sınırından geçer (2 sn, günlük 500, Retry-After, art arda 3 hatada durma); sınır dolunca UYARI satırı
  üç dilde. Üç profilde de (`/mcp`, `/directory/mcp`, `/openai/mcp`) aynı araçlar, aynı açıklama ve aynı cevap.
- Araç adı denetimi: önek tablosu kökte `docs/ONEKLER.md` (etkin, yapımda, yerel, ayrılmış önekler; T088'in `it_`,
  `echr_`, `cz_`, `kz_`, `il_` önekleri, T089'un `tr_ticaret_sicili_` ailesi, T092'nin `fr_` kullanımı) ve
  `tests/test_arac_adlari.py`: adlar benzersiz, her ad kayıtlı bir önekle başlar, önekler birbirinin öneki değil;
  `tr_` içinde adında `gazete` geçen araç Resmî Gazete ya da Ticaret Sicili Gazetesi ailesindedir ve açıklaması
  hangisi olduğunu söyler. Kurum kararları önek açmaz, `tr_kurum_karari_ara` içinde kod olur: tablonun "Kurum
  kodları" bölümü ayrılmış kodları tutar (`kik`, Kamu İhale Kurulu kararları için yer); test kodların benzersiz,
  arama ve getir aracında aynı olduğunu ve ayrılmış kodun canlıda olmadığını denetler.
- Arama doğruluk testi: kalemin `arka_uc` alanı (yoksa `tr`), `--arka-uc` ve `--gecit` seçenekleri; İsviçre ve ABD
  için kaynak başına bir ölçülmüş kalem (Fedlex, Federal Register, eCFR). Günlük iş bu kalemleri kendi arka
  uçlarında ayrı adımda ölçer. Talimatta yargı çevresi sayısı 15, önek listesinde `ch_` ve `us_`.

### Fransa: DILA açık veri dizini, PISTE hesabı olmadan (T092, A115)

* `fr_search_codes`, `fr_get_article`, `fr_search_constit`, `fr_get_constit_decision` PISTE yapılandırılmamışken
  DILA'nın hesapsız açık veri dökümlerinden kurulan dizinden cevap verir (`fr-piste-mcp/fr_dila.py`): yürürlükteki
  kanunnamelerin yürürlükteki maddeleri (LEGI, 168.123 madde sürümü, 75 kanunname) ve bütün Anayasa Konseyi
  kararları (CONSTIT, 7.429). Her cevapta `mode: index`, `dump_date`, Licence Ouverte satırı, TR, AZ, EN `source_line`
  ve Légifrance bağlantısı; geçmiş tarih sorulursa `as_of_note`, ileride yürürlüğe girecek sürüm `upcoming_version`,
  dizin 10 günden eskiyse `warning_stale`. PISTE varsa canlı Légifrance önce, canlı çağrı düşerse dizin.
* Dizin sunucuya ek dosyalarıyla gelir (`veri/ek` dalında `fr-piste-mcp/ek`, `indeks_ek.py` biçimi, dosya başına en
  çok 12 MB açık, 31 dosya, 56 MB sıkışık); `start.sh` açılışta arka planda `fr_dila.py build` ile geçici dosyaya
  kurar, tamamı uygulanınca yerine koyar (iş istasyonunda 28 sn, en yüksek bellek 198 MB, dizin 597 MB). Sunucu
  DILA'ya hiç gitmez. Kurucu `fr_dila_dizin.py` (iş istasyonu ya da GitHub): arşivi akış olarak okur, her isteği kaynak sınırından geçirir; `gunluk` yalnız yeni deltaları indirir.
* Cour de cassation (CASS) ve idari yargı (JADE) dökümleri güncel ama dizine alınmadı (sıkışık 1,45 GB, 1 GB
  bellekli makine; yargı kararları PISTE gelince Judilibre'den canlı): `fr-piste-mcp/README.md`.
* PISTE istemcisi kaynak sınırına alındı (`FR_PISTE_RPS` düzeltmesi): token ve API istekleri `sinir.py`'den geçer
  (en az 2 sn, tek istek, günlük sınır, Retry-After, art arda 3 hatada durma; iki PISTE ana bilgisayarı tek kaynak).
  `FR_PISTE_RPS` yalnız daraltır; 429 çağrı içinde yeniden denenmez; sınır modülü yüklenemezse istek gitmez.
* Doğruluk testine Fransa kalemleri: `fr-piste-mcp/arama_kalemleri.json` (7 kalem, `yerel_indeks`, betik `--kalemler`).
* `indeks_ek.py`: ek dosyası 1 MB'lık parçalarla okunur (her dosyada 512 MB'lık tek okuma yerine; Windows'ta MemoryError
  veriyordu); açılmış boy sınırı aynı.

### Şirket kimliği ve oda kaydı (T089)

- Yeni araç `sirket_ara` (`tr_sirket_ara`; `/mcp`, `/directory/mcp` ve `/openai/mcp`; `sources/sirket.py`): GLEIF'ten
  LEI kimliği ve MERSİS numarası (sicil otoritesi `RA000560`), ATO'nun herkese açık üye sorgusundan oda kaydı (yalnız
  Ankara, yalnız sorulan şirket, tek istek), TTSG, MERSİS, İTO, İZTO ve ATO resmî sorgu bağlantıları. "TTSG Resmî
  Gazete değildir" notu ve LEI ile oda kaydının devlet sicil kaydı olmadığını söyleyen etiket üç dilde. Gerçek kişi
  olabilecek oda kaydı gizlenir, sayısı söylenir; sorulan şirketin kaydı öne alınır.
- Sınır tablosuna `gleif.org` (2 sn, günde 1000) ve `atonet.org.tr` (2 sn, günde 300).
- Sunucu talimatı: TTSG Resmî Gazete araçlarıyla aranmaz; giriş arkasındaki sicil sayfası arthur-uyap'taki yerel
  köprüyle (`tr_ticaret_sicili_*`) okunur; teyit bağlantılarına TTSG, MERSİS ve GLEIF.
- `gleif-mcp`: `gleif_search_entities` şehir süzgecindeki HTTP 400 giderildi. Süzülebilir alan
  `entity.addresses.city`; TR sorgusunda şehir Türkçe büyük harfle gider (GLEIF İ ile I'yı ayırır: 07.12.2026'da
  `İSTANBUL` 6.782, `ISTANBUL` 760 kayıt).

### Yabancı resmî kaynaklar canlı (T088)

- Ağ geçidine beş arka uç, on araç; hepsi resmî kaynağı soru gelince canlı okur, indeks ve toplu indirme yok:
  `it_search_acts`, `it_get_article` (İtalya, Normattiva API Open Data, CC BY 4.0); `echr_search`,
  `echr_get_document` (AİHM, HUDOC); `cz_get_act` (Çekya, e-Sbírka SPARQL), `cz_court_decisions_by_date`,
  `cz_get_court_decision` (rozhodnuti.justice.cz açık verisi); `kz_get_document` (Kazakistan, Adilet, yalnız devlet
  kayıt numarasıyla); `il_search_laws`, `il_get_law` (İsrail, Knesset OData, yasa künyesi). `/mcp`, `/openai/mcp` ve
  `/directory/mcp` aynı.
- Ortak istemci `canli_kaynak.py` (asıl kopya `it-normattiva-mcp`'de, ötekiler bayt bayt aynı): her istek `sinir.py`
  sınır katmanından geçer (en az 2 sn, tek istek, günlük üst sınır, Retry-After, art arda 3 hatada durma), yalnız
  https ve izinli ana bilgisayar, yönlendirme hiç izlenmez, 8 MB ve 30 sn sınırı, yeniden deneme yok, 15 dk
  önbellek (beş arka uçta toplam 32 MB, 1 MB üstü yanıt saklanmaz). Kaynak okunamazsa UYARI satırı üç dilde
  (TR, AZ, EN) ve resmî sayfanın bağlantısıyla.
- Güvenlik incelemesi (07.12.2026): önbellek bayt sınırı, yönlendirme reddi, bozuk HTML'de doğrusal tarama
  (`canli_kaynak.html_metne`, Adilet başlık taraması), doğrulayıcılarda yalnız ASCII rakam, e-Sbírka sürüm adresi
  ikinci sorguya girmeden denetlenir, `yabanci-dogruluk.yml`'de belirteç `.git/config`'te kalmaz ve issue izni yalnız
  işte. Fikstürden AİHM bildirim ekindeki başvurucu tablosu (doğum tarihi ve yeri) çıkarıldı.
- Künye kaynağın kendi alanlarından, kalıcı resmî bağlantıyla. Belgelenmemiş uçlar (HUDOC, Adilet, Çek mahkeme kaydı
  alanları) 07.12.2026 canlı yanıtlarıyla sabitlendi; kodda ve `docs/SOURCES.md`'de yazılı.
- AİHM: `echr_search` HUDOC arayüzünün kendi sıralama modelini gönderir; göndermeyince başvuru numarasıyla aramada
  Büyük Daire kararı 22 sonucun sonuncusuydu, şimdi ilki. `tr_kurum_karari_ara(kurum="aihm_ceviri")` ile
  `echr_search` ve `echr_get_document` açıklamalarında birbirini adıyla anar.
- İtalya: Normattiva ilgi sırası vermez, tarih sırası verir; açıklama ve talimat bunu söyler, bilinen işleme yıl ve
  tür koduyla ya da doğrudan `it_get_article` ile gidilir. Sıralama uydurulmaz.
- Doğruluk: `kalite/yabanci_arama_kalemleri.json` (yedi kalem, her kaynaktan en az biri, 07.12.2026 canlı ölçüldü)
  ve günlük `yabanci-dogruluk.yml`; dağıtım kapısına girmez. Kayıtlı yanıtlarla çevrimdışı denetim
  `tests/test_yabanci_dogruluk.py`.

### Kaynak sırası, güncellik denetimi ve kaynak sınırı (T063)

- Her dış kaynağa ana bilgisayar başına, işlem genelinde sınır (`sinir.py`, `net.Http` içinde): istekler arası en
  az 2 sn (Bedesten 3,5 sn), aynı anda tek istek, günlük üst sınır, 429 ve 503'te Retry-After (Retry-After taşıyan
  503 yeniden denenmez), art arda 3 hatada 5 dk durma. Zamanlanmış taramalar da aynı sınırdan geçer. Sınır dolunca
  `error_code: UPSTREAM_RATE_LIMIT`, `retry_after_s` ve UYARI satırı (`mcpcore.sinir_esitle`). Yerel adresler
  sınırsız. Denetim tablosu `docs/SOURCES.md`.
- `mevzuat_getir` ve `mevzuat_madde_getir`: `last_applied_change` (metne işlenmiş son değişiklik, metnin sonundaki
  değişiklik tablosundan, ek istek yok; tablo yoksa "okunamadı"). Madde getirmede tam metin bu çağrıda yoksa alan
  "okunamadı" der. Son değişiklik 180 günden yakınsa `guncellik_onerisi`.
- Yeni araç `mevzuat_guncellik` (`tr_mevzuat_guncellik`, `/mcp` ve `/openai/mcp`; `sources/mevzuat_guncellik.py`): Bedesten'de kanunu numarasıyla
  anan yeni kayıtlar (RG sayısıyla sıralı; yalnız anan kayıt `yalniz_anan`), AYM norm denetimi kararları (tırnaklı
  arama, bütün sayfalar, konu tam metin; hüküm bölümünden iptal ya da ret; ertelenmiş iptalin tarihi RG tarihinden
  hesaplanır), Bedesten'in kapsam sınırından sonraki RG fihristi (asıl ve mükerrer, kısa zaman aşımı, art arda 2
  okunamayan günde durur, `devam`). Aday RG künyesi, bağlantı ve "metne henüz işlenmemiş olabilir" notu taşır.
- `mevzuat_ara` boş dönerse `sonraki_adim`: Resmî Gazete; teyit için https://www.mevzuat.gov.tr/ bağlantısı.
  `uyari` TR UYARI satırıdır, `uyari_diller` aynı uyarıyı TR, AZ ve EN verir. `mevzuat_guncellik` kanunu
  bulamazsa aynı yönlendirmeyi verir. KAYSİS adımı yok (A98): kaysis.gov.tr 06.12.2026 gündüz yoklamasında
  Türkiye'den bütün adresleri mevzuat içermeyen detsis.gov.tr'ye yönleniyor, yurt dışından zaman aşımı; kanca
  kurulmadı, yerine ikincil kaynak ayrı görevde aranıyor. Doğruluk testine kalem: bulunamadı yanıtı KAYSİS'e
  yönlendirmez (`bos_liste`, `yanit_icermez`; doğruluk betiği bu iki alanı okur).
- `kaynak_yoklama.py` ve `kaynak-yoklama.yml`: yeni kaynağa kanca atmadan önce robots, giriş, CAPTCHA ve WAF
  yoklaması (GitHub makinesinden).
- Rehber ve sunucu talimatı: okuma sırası (Bedesten, yoksa RG, teyit için mevzuat.gov.tr), çelişki sırası (RG,
  sonra Bedesten) ve güncellik denetiminin ne zaman çağrılacağı. Doğruluk testine iki kalem (2942: metne işlenmemiş AYM
  iptali aday; 2004: metne işlenmiş iptal aday değil); doğruluk betiği `adaylar` listesini ve `liste` alanıyla
  noktalı yolu okur.
- Zamanlanmış tarama (`ek_tarama.py`): taramadaki her kaynak art arda 3 hatada (5xx, 429, bağlantı yok) durur ve
  UYARI satırını hataya yazar; kaynak başına 900 sn, plan için 100 dk bütçe; her kaynak için başlangıç ve bitiş
  satırı (süre, istek sayısı). İBK taraması geri geldi (son 14 RG günü); `ibk.crawl` art arda 3 okunamayan günde
  kendisi de durur, zaman aşımı 90 sn yerine 45 sn.
- r3: tablodaki sınır bütün sunucunun toplamıdır; birden çok makinede her işlem payını alır (aralık makine
  sayısıyla çarpılır, günlük sınır bölünür; `sinir.makine_sayisi`, `KAYNAK_MAKINE_SAYISI`, yoksa
  `TKGM_MAKINE_SAYISI`, yoksa Fly'da 2). Bu bir sıkılaştırmadır. `net.Http`'de istek kurulumu da `try` içinde:
  kurulamayan istek sınırı kilitli bırakmaz. Doğruluk testine kalem: Bedesten'de olmayan yönetmelik RG
  taramasıyla bulunur (`rg-bedestende-olmayan-yonetmelik`). `docs/SOURCES.md` denetim tablosunda dalga 2
  kaynakları (YSK, Etik Kurulu, HSK, AİHM çevirileri, TBMM, İBK) tek tek.

### Kurum kararları dalga 3 (T070)

- `kurum_karari_ara`, `kurum_karari_getir` ve `kurum_listesi` beş yeni kaynağı kapsar (T071 spor kaynaklarıyla birlikte 29 karar veren kurum):
  - **BEDK** (yerel indeks): Bilgi Edinme Değerlendirme Kurulunun kitabı (4. baskı, Haziran 2026) 4982 madde madde
    bölünür: 199 örnek karar, 28 madde açıklaması, 7 yürürlükteki ilke kararı. Kurulun seçkisidir, tam arşiv
    değildir; her yanıt bunu söyler (B1). Künye kitabın baskısı ve sayfasıyla; kitap değişmedikçe yeniden indirilmez.
  - **EPDK lisans sicili** (canlı sicil, `epdk_sicil`): EPDK'nın resmî web servisleri (Swagger şemasından, 35
    sicil). "Sicil kaydıdır, kurul kararı değildir" uyarısı (S1); vergi numarası gösterilmez. Kayıt tutulmaz.
  - **TİTCK** (canlı + yerel indeks): genelgeler (sayfa ve PDF metni indekslenir) ile ruhsat iptal, güvensiz
    kozmetik ürün ve referans fiyat listeleri (canlı sicil, Excel standart kütüphaneyle okunur: `xlsx.py`).
    Taranmış ekli genelge söylenir (T5), sayfanın tek satırlık notu genelge diye indekslenmez. Perakende İlaç Fiyat
    Listesi giriş istediği için okunmaz.
  - **KGK** (canlı): Kurul Kararları sayfası, dört grup ve bir alt düzey; on iki saatlik önbellek. Resmî Gazete'de
    yayımlanan karar getirilmez, `resmi_gazete_getir`e yönlendirilir (K3). Getirme ağacı dolaşmaz.
  - **ÇSGB toplu sözleşme görüşleri** (canlı + yerel indeks, `csgb_tsg`): konu listesi ve görüş PDF'i. Tarih ve sayı
    yalnız yazının başından; yayımlanan metinde yoksa bu söylenir (C3), tahmin edilmez.
- UYAP Emsal ölçüldü, adaptör yazılmadı: emsal.uyap.gov.tr aynı Bedesten arka ucunu ve aynı karar türlerini kullanır.
- `uc_dil.birlestir`: yerel indeks yanıtlarına ve getirmeye kaynağın kendi kapsam uyarısı üç dilde eklenir; hata
  yanıtında UYARI satırı başta kalır. `kurum_ortak.Onbellek.varsa`: önbellekteki listeyi istek göndermeden verir.
- `sinir.py`: titck.gov.tr 500, kgk.gov.tr 300, csgb.gov.tr 300 günlük sınırla kendi satırında (2 sn, tek istek);
  BEDK ve EPDK sicili mevcut daha sıkı satırlarda kalır. `ek_tarama.py` planına bedk, titck (30) ve csgb_tsg (30).
- Arama doğruluk testine beş ölçülmüş kalem (BEDK `yerel_indeks`), duman testine dört kaynak. Araç sayıları
  değişmedi; `/openai/mcp` aynı kurumları listeler.

### 0.10.0: kurum kararları dalga 2 (T062)

- `kurum_karari_ara`, `kurum_karari_getir` ve `kurum_listesi` altı yeni kaynağı kapsar (19 kurum):
  - **YSK** (canlı + yerel indeks): kararlar ve ilke kararları sitenin kendi düz listelerinden; CAPTCHA'lı aramaya
    gidilmez. Künye listedeki alanlardan, metin karar PDF'inden.
  - **Kamu Görevlileri Etik Kurulu** (canlı + yerel indeks): yayımlanan seçki (59 ihlal, 4 ilke kararı); her sonuçta
    kapsam uyarısı. Site ara sertifikasını göndermediği için GeoTrust ara sertifikası parmak iziyle sabitlendi.
  - **HSK** (canlı + yerel indeks): anonimleştirilmiş örnek disiplin kararları (ceza grubuyla) ve ilke, tavsiye
    kararları; kapsam uyarısı.
  - **AİHM kararlarının Türkçe çevirileri** (canlı + yerel indeks): Adalet Bakanlığı İnsan Hakları Dairesi arşivi
    (572 karar). Her sonuçta kaynak satırı: bağlayıcı metin HUDOC'ta, çevirinin kendi notu aynen ("gayri resmî
    çeviri"). Başvuru numarası, Bölüm ve karar türü PDF'ten; aramada ilk üç sonuçta doldurulur.
  - **TBMM** (canlı): kanun teklifleri, komisyon raporları (sıra sayısı) ve kabul edilen kanunlar (`tur`, `kanun_no`).
    Yürürlük yalnız Resmî Gazete'den: teklif ve rapor "Resmî Gazete'de yayımlanmadı, yürürlükte değil" der; kanunun
    RG künyesi kanun sayfasından, yoksa aynı satır. TBMM kabul tarihi ya da teklif tarihi yürürlük diye yazılmaz.
  - **İBK dizini** (yerel indeks): Yargıtay ve Danıştay içtihadı birleştirme kararları yalnız Resmî Gazete
    fihristinden; künye başlıktaki E ve K ile RG tarih ve sayısı. Taranmış PDF OCR'sız makinede fihrist künyesiyle
    dizine girer (`metin: taranmis_pdf`), sayfa görüntüsü `resmi_gazete_ek_sayfa` ile.
- `resmi_gazete_fihrist` ve `resmi_gazete_tara` `tur="ibk"` süzgecini alır (tarama yalnız bu süzgeçle de koşar).
- `resmi_gazete_tara` Resmî Gazete cevap vermeyince boş liste dönmez: hiç gün okunamazsa `error_code`
  (`UPSTREAM_UNAVAILABLE`) ve UYARI satırı, kısmen okunursa `okunamayan_gunler` ve `eksik_uyari`; art arda üç gün
  cevapsızsa kalan günler beklenmez. Yayım olmayan gün (404) eksik sayılmaz. `resmi_gazete_fihrist` de aynı kodu verir.
- `mevzuat_gerekce` `kanun_no` alır: mevzuat.gov.tr'de gerekçe yoksa ya da yalnız `kanun_no` verilirse TBMM yolu
  (kanun sayfası, teklifi, sıra sayısı ya da teklif metni) aynı yürürlük satırıyla.
- `ek_tarama.py`: dalga 2 kaynakları koşu başına sınırla (YSK 80, Etik 40, HSK 60, AİHM 100) ve yalnız yenileri.
  Kayıt döndürmeyen ama sayfa okuyan kaynak alarm vermez (`okunan_sayfa`). İBK dizini zamanlanmış taramada yok
  (A65): 05.12 kuru koşusunda Resmî Gazete zaman aşımına düşünce İBK gün başına yaklaşık 3 dakika bekledi ve koşu
  150 dakikada kesildi. Dizin elle `crawl.py --source ibk --days A:B` ile dolar; sınırlı tarama T063'te.
- Arama doğruluk testine yedi ölçülmüş kalem (İBK için `resmi_gazete_tara`), duman testine beş kaynak. Araç sayıları
  değişmedi; `/openai/mcp` aynı
  kurumları listeler.

### mevzuat_ara: aynı adlı kanunlar (T061)

- Başlık aramasında başlığı sorguyla birebir aynı kayıtlar torba ve benzer adlı kanunların önüne gelir
  (`title_match`). "İş Kanunu" aramasında 6552 (torba) ve 1475, RG tarihi kayıtta boş olan 4857'nin önündeydi.
- Aynı adlı birden çok kayıt RG sayısına göre dizilir (resmî alan, yeni yayım önce; kayıtta yürürlük alanı yok),
  sonuca `same_title` ve `same_title_note` eklenir. Bir kaydın RG sayısı yoksa sıra değişmez, not yine eklenir.
- Bu kayıtlarda boş RG tarihi kanun metninin künye satırından tamamlanır ("Yayımlandığı Resmî Gazete : Tarih: …
  Sayı: …"), yalnız oradaki sayı kayıttakiyle eşleşirse (`rg_date_kaynak`, `rg_date_completed`); tahmin yok.
- Arama doğruluk testine `mevzuat-ara-is-kanunu` kalemi (4857 birinci).
- Küçük `page_size` aynı adlı grubu bölmez: ilk sayfada sonraki sayfalarda kayıt varsa ve toplam 20'yi aşmıyorsa
  aynı arama bir kez 20'lik sayfayla yapılır, sorguyla birebir aynı adlı kayıtlar bu sayfaya eklenir
  (`same_title_added`, kayıtta `moved_from_later_page`); ek istekler 3 sınırı içinde. Toplam 20'yi aşarsa ek
  istek yok, `same_title_page_note` uyarır. Doğruluk kalemi `mevzuat-ara-is-kanunu-kucuk-sayfa` (page_size 2).
- Aynı adlı grupta önce resmî tür (MULGA kayıt sonda), sonra RG sayısı. Grup kanun değilse not "mevzuat kaydı"
  der.
- Başlık aramasında sayfa 1'de sorguyla birebir aynı başlıklı kayıt yoksa ve toplam sayfadan büyükse
  `title_match: 0` ve `title_match_note`: bu sayfada (ya da 20'ye sığan aramada hiç) tam bu başlıkta kayıt yok,
  kanunu `types=['KANUN']` ya da `number` ile arayın. Ek istek yok, sıra değişmez ("Vergi Usul Kanunu" türsüz
  total 201, ilk sayfa yalnız tebliğ). Not metninde "Doğru kanunu / kaydı numarasıyla".
- `title_match_note` "Bu aramada" (tümü tarandı) yalnız 20'lik grup araması hatasız koştuysa der; hata yolunda
  "Bu sayfada … sonraki sayfalarda olabilir" ve `same_title_page_note` ile çelişmez. Sorgu "kanunu" ile bitmiyorsa
  not tarafsızdır ("Kaydın kendisini uygun types ya da number ile arayın").
- Arama doğruluk testi kalemi isteğe bağlı `yanit_icerir` alır (üst düzey alanda beklenen metin); kalem
  `mevzuat-ara-vuk-tursuz-not`.

### 0.9.0: kurum kararları dalga 1 (T055)

- `kurum_karari_ara`, `kurum_karari_getir` ve `kurum_listesi` beş yeni kurumu kapsar (13 kurum):
  - **TİHEK** (canlı): Kurul ve Daire kararları; arama başlık ve özette, sonuç ve yıl süzgeci; tam metin karar
    PDF'inden, künyeye PDF'in kendi baş satırları eklenir (`TİHEK, 1. Daire Kararı, 2026/1128 sayılı karar,
    toplantı 08.10.2026/74`). Metin katmanı olmayan PDF `SCANNED_PDF` ile bildirilir.
  - **TBB Disiplin Kurulu** (canlı): arama konu, karar no ve esas noda; satırdaki alanlardan tam künye
    (`TBB Disiplin Kurulu, 12 Eylül 2026 tarihli, E. 2026/549, K. 2026/773 sayılı karar`).
  - **RTÜK Üst Kurulu** (canlı): süzgeçsiz liste sayfa sayfa; metin, konu, toplantı no, karar no, tarih ve şerh
    süzgeçleri sitenin kendi formundan (ilk 30 eşleşme).
  - **Sayıştay Temyiz Kurulu** (canlı, yeniden): sayfanın kendi formu, jetonu ve çerezi; süresi geçen jeton bir kez
    yenilenir. Liste künyesi tarih ve daireyle sınırlı, getir tutanak numarasıyla tam künye verir.
  - **Reklam Kurulu** (yerel indeks): sitede arama yok; 225 toplantı bülteni (2008'den bu yana; PDF, DOC, DOCX,
    ZIP) dosya dosya indekslenir. `kurum_karari_ara(kurum='reklam_kurulu')` indekste kurum süzgeciyle arar, indekste
    kayıt yoksa `INDEX_EMPTY` (boş liste değil); `kurum_karari_getir` önce indeksi, yoksa canlı bülteni okur.
    Yeni bültenler zamanlanmış taramayla (`ek_tarama.py`, koşu başına en çok 20) `veri/ek` yolundan gelir.
- `kurum_listesi` her kurumun türünü yazar: `canlı`, `canlı + yerel indeks` ya da `yerel indeks`.
- Yeni adaptörlerin ortak istemcisi `sources/kurum_ortak.py`: sunucu başına iki saniyede en çok bir istek, kısa
  açık istemci adı `ArthurLegal-mcp/1.0` (`net.ACIK_UA`), yalnız kurumun alan adı. Kurum cevap vermezse
  `error_code` (`UPSTREAM_UNAVAILABLE`, 429'da `UPSTREAM_RATE_LIMIT`, sayfa biçimi değişmişse `UPSTREAM_FORMAT`),
  `unavailable: true` ve UYARI satırı.
- Kamu Denetçiliği Kurumu eklenmedi: 05.12.2026'da yurt dışındaki bir GitHub makinesinden üç isteğin üçü de zaman
  aşımına uğradı (`docs/SOURCES.md`).
- Arama doğruluk testine beş ölçülmüş kalem (her yeni kurum için bir). `"yerel_indeks": true` taşıyan kalem
  (Reklam Kurulu) yalnız `--yerel-indeks` ile, dolu indeksi olan uçta koşar.
- Duman testine TİHEK, TBB Disiplin Kurulu, RTÜK ve Sayıştay eklendi (17 kaynak).

### Daha önce

- `duman_testi.py`: çalışan bir MCP ucuna karşı her kaynakta bir arama ve bir getir (13 kaynak). Sonuç sınıfları
  TAMAM, ADRES (istemci alan dışı adresi reddetti: kurum başka alana taşınmış olabilir), ERISIM (kurum o an
  erişilemez), BOS, HATA; çıkış kodu 0/2/1. Ağ geçidinde `--onek tr_`. Yalnız standart kütüphane.
  `.github/workflows/duman-testi.yml` bunu her gün GitHub'ın makinesinde, arka ucu yerelde başlatarak koşar.
  EPDK tek piyasa ve üç kategoriyle denenir (piyasa verilmeyen arama soğuk önbellekte ~131 istek atar).
- `duman_nobetci.py`: duman testinin issue adımı, tarife nöbetçisiyle aynı kalıp. ADRES, BOS ya da HATA veren
  kaynak için tek issue; aynı kaynağa üç farklı günde üst üste erişilemezse tek issue; aynı başlıklı açık issue
  varsa yenisi açılmaz. Sayaç Actions önbelleğinde; dallarda kuru koşu (issue açmaz, sayaca yazmaz).

## 0.8.2 · 2026-12-01

- KVKK sertifika zinciri (#78; değişiklik 24.11.2026'dan beri canlıda, sürüm numarası şimdi verildi): kvkk.gov.tr
  17.11.2026'daki sertifika yenilemesinden beri yalnız yaprak sertifikayı gönderiyor. KVKK istemcisi eksik ara
  sertifikayı (GlobalSign GCC R46 OV TLS CA 2025) yalnız kendi deposuna ekler (`net.chain_context`): doğrulama ve ad
  denetimi açık, kök sistem deposundan gelir, başka kaynak etkilenmez.
- Bu istemci `HTTP_TLS_FALLBACK=1` açık olsa da doğrulamasız bağlantıya düşmez (`pinned_chain`): zincir
  doğrulanamazsa hata kalır.
- KVKK okunamazsa araçlar boş liste yerine `error_code: UPSTREAM_UNAVAILABLE`, `unavailable: true`, `source_url` ve
  "UYARI: veri çekilemedi, teyidiniz gerekli: <adres>" satırı (`uyari`) döndürür. Arama doğruluk testine ölçülmüş
  KVKK kalemi eklendi.

## 0.8.1 — 2026-11-19

- **`ictihat_ara` `kelime_modu="hepsi"` artık VEYA'ya düşmez.** Hiçbir karar kelimelerin hepsini içermeyince araç
  sorguyu sessizce "kelimelerden herhangi biri" kipine genişletiyordu; şema ise "hepsi = her kelime geçsin" diyordu.
  Ölçüm (19.11.2026, Yargıtay + Danıştay + istinaf, `yapay zeka performans fesih`): hepsi 0, araç VEYA ile 146.718
  ilgisiz karar döndürdü. Artık yalnız her kelimenin geçtiği kararlar aranır; sonuç yoksa `total` 0 ve yanıt
  `sonuc_notu` taşır ("karar olmadığını göstermez": daha az kelime, eş anlamlı ya da başka çekim, geniş tarama için
  `kelime_modu="herhangi"`). Varsayılan `ifade` kipi tam ifade → her kelime → herhangi biri merdivenini korur; son
  basamağa inince yanıt `genisleme_notu` taşır (toplam konuyla ilgili karar sayısı değildir).
- **Sorgudaki işaretler Bedesten'e gitmeden çevrilir.** Bedesten yalnız harf, rakam, boşluk ve `" + - ( ) ! & |`
  kabul eder; `.`, `/`, `,`, `'`, `:` vb. içeren her sorguyu "Sadece harf ve rakam içeren aramalar yapılabilir"
  hatasıyla reddediyordu (ör. `muris muvazaası 01.04.1974 1/2 içtihadı birleştirme`). Reddedilen işaret boşluğa,
  alfabe dışı harf aksansız biçimine (`zekâ` → `zeka`), Word'ün eğri tırnağı düz tırnağa çevrilir. Dizin bu
  işaretlerde kelimeyi böler: tırnaklı `"01 04 1974"` 193 karar, `+muris +muvazaası +01 +04 +1974` 169 karar bulur
  (19.11.2026). Gönderilen biçim `uygulanan_sorgu`da, çevrilenler `sorgu_notu`nda. 0.8.0'daki esas numarası çevirisi
  (`2014/27629` → `2014 27629`) bu kuralın bir hâli olarak sürer.
- **`resmi_gazete_fihrist` ve `resmi_gazete_tara` kanunları da listeler.** Yasama Bölümü'nde kanunlar "––" ile değil
  kanun numarasıyla başlar ("7554 Bazı Kanunlarda …"); ayrıştırıcı yalnız "––" satırlarını okuduğu için hiçbir kanun
  fihristte görünmüyordu (ör. RG 12.03.2024, S. 32487'de 7499 sayılı Kanun). KANUN/KANUNLAR başlığı altındaki
  numaralı satırlar artık kalemdir; başlık sayfadaki gibidir, numara ayrıca `kanun_no` alanında.

## 0.8.0 — 2026-11-18

- **`ictihat_ara` artık ilgiye göre sıralar** (`sort="ilgi"`, varsayılan). 0.7.0'a kadar her arama Bedesten'e
  `sortFields=KARAR_TARIHI` ile gidiyordu: soruya, kelimeleri paylaşan en yeni kararlar geliyor, meseleyi çözen karar
  yüzlerce satır aşağıda kalıyordu. Bedesten sıralama alanı gönderilmeyince kendi ilgi sırasını verir. Ölçüm
  (18.11.2026, Yargıtay + Danıştay, tek bir icra hukuku sorusu için altı düz kelimeli sorgu, toplamlar 13 ile 1.230
  arası): tarihe göre sıralıyken belirleyici kararlardan biri altı sorgunun hiçbirinde ilk onda değildi; sıralama
  alanı olmadan beşinde ilk ondaydı, dördünde birinci sıradaydı. En yeni karar için `sort="yeni"`, en eski için
  `sort="eski"`; eski `desc` ve `asc` değerleri kabul edilir. Yanıt `siralama` alanını ve sonuç tek sayfaya
  sığmıyorsa öteki sıralamayı hatırlatan `siralama_notu`nu taşır.
- **`ictihat_semantik_ara` adayları aynı ilgi sayfasından alır**; önceden en yeni beş kararı sıralıyordu. Okunmayan
  aday kaldığında yanıt `uyari` taşır ("1230 adaydan yalnız ilk 5 karar okundu... burada çıkmaması karar olmadığını
  göstermez"). Araç açıklaması ve ağ geçidindeki başlığı keşif vaat etmez: "re-rank a case-law shortlist by meaning".
- Esas ya da karar numarası atıftaki gibi yazılabilir: `2014/27629` → `2014 27629` (Bedesten yalnız harf ve rakam
  kabul eder; önceden "Lütfen Arama Kriterlerini Kontrol Ediniz" hatası dönüyordu). Çevrilen sorgu `sorgu_notu`nda.
- Tırnaklı ifadenin yanında işaretsiz terim varsa (`"takas mahsup" "dosya alacağı" haciz`) yanıt `arama_notu` ve
  `onerilen_sorgu` (`+"takas mahsup" +"dosya alacağı" +haciz`) taşır: Bedesten bu terimleri VEYA ile birleştirir
  (ölçüm: 1.290.298'e karşı 395). Sorgu yazıldığı gibi gönderilir; açık AND/OR/NOT içeren sorguya dokunulmaz.
- Sunucu talimatına ve `hukuk_arastirma_rehberi`ne içtihat arama yöntemi eklendi: mahkemenin kendi diliyle ve en az
  üç ifadeyle arama, bulunan kararın kalıp cümlesini tırnak içinde yeniden aratma, aksi yöndeki kararı ayrıca arama,
  "karar bulunamadı" derken kaç sorgu ve kaç adaydan kaçının okunduğunu yazma, kıyasla varılan sonucu yerleşik
  içtihat gibi sunmama.

## 0.7.0 — 2026-11-10

- İndeks ekleri: yeni kurum kararları tam imaj (2,3 GB, ~3 saat) beklemeden canlıya gider. Tabandan bu yana eklenen ya
  da düzeltilen belgeler küçük, bir kez yazılan dosyalarda (`ek/YYYY-MM-DD.jsonl.gz`, sıkıştırılmış JSON satırları)
  durur; ağ geçidinin `start.sh`'i açılışta onları gömülü indeksin üstüne işler (kök `indeks_ek.py`), sonra eksik
  vektörleri doldurur. Eşgüçlü: içeriği aynı belge yeniden yazılmaz. Başlığı ya da gövdesi değişen belgenin vektörü
  silinir; yalnız tarih, atıf, durum, adres, kurum, konu ya da meta alanı düzeltilen belge yerinde güncellenir, vektörü
  kalır. Arama dizinleri (FTS5) belge belge güncellenir: bu indekste baştan kurmak (`reindex_fts`) yerelde 72 sn ve
  932 MB WAL sürdü, 103 belgelik ek 0,45 sn ve 11 MB. Bozuk, yarım ya da başka indekse ait dosya atlanır ve günlüğe
  yazılır. `status` → `local_index.index_updates`: uygulanan ek dosyası ve belge sayısı, en yeni ekin tarihi.
- `ek_tarama.py`: zamanlanmış tarama (GitHub Actions, Pazartesi ve Perşembe 03.30 UTC). Gömülü indeks olmadan,
  veri dalındaki kayıttan (bilinen ref'ler, Rekabet'te metni gelmemiş kararlar) kurulan iskelet indeksle
  `crawl.py`'nin yalnız-yeni yolunu ve Rekabet metin tamamlamayı koşturur, yeni kararları ek dosyası olarak yazar.
  Sayfa sınırları haftada iki koşuya göre (Rekabet 10, KVKK 3, BTK 2 sayfa); aynı sunucuya iki istek arası en az 1 sn.
  `crawl.tara_kurum`: `main` ile tarama aynı kurum yolunu kullanır (davranış değişmedi).
- 10.11.2026 taramasının eki (103 belge: EPDK 12, Rekabet 28 + metni gelen 2, SPK 55, BDDK 3, BTK 3; 757 KB)
  tabana uygulanınca bugünkü taranmış indeksle belge, ref, bütün alanlar, vektörler, state ve anahtar kelime
  aramalarında aynı; `integrity_check` ve FTS5 bütünlük denetimi temiz; ikinci uygulama dosyayı değiştirmiyor.

## 0.6.1 — 2026-11-10

- **BTK'nın yeni kararlarında tarih bir gün erken okunuyordu.** btk.tr Nisan 2026'dan beri girilen kararlarda tarihi Türkiye saatiyle gece yarısının UTC karşılığı olarak veriyor (`2026-09-14T21:00:00.000Z` = 15.09.2026); ilk on karakter alındığı için `date` ve atıf (`BTK, … tarih ve … sayılı Kurul Kararı`) bir gün erkendi. Damga artık Türkiye'deki güne çevriliyor (`sources/btk.py`, `_gun`). Etkilenen kayıt 8'dir (02.04.2026 ile 15.09.2026 arası kararlar; liste düzeltilmiş okumayla baştan dolaşılarak ölçüldü, kalan 1.899 kayıt aynı kaldı); bunlar ek dosyasıyla düzeltilir.
- EPDK (F-067): soğuk önbellekte ilk `kurum_karari_ara(kurum="epdk")` beş piyasa sayfasını ve ~126 kategori listesini
  art arda çekiyordu (canlı ölçüm: 39,6 sn; aynı çağrı ikinci kez 0,4 sn). Barındırılan sunucu (`MCP_TRANSPORT=http`)
  açılıştan sonra listeleri tek bir arka plan işçisiyle bir kez çeker, iki istek arası 4 sn (makine başına ~131 istek,
  ~9 dk; iki makine toplamı dakikada en çok 30 istek). Süresi (6 saat) geçen liste aramada beklenmeden verilir ve aynı işçi onu aynı hızla tazeler; tazeleme yalnız
  EPDK arandığında olur. 24 saatten eski liste verilmez, arama kendisi çeker. Üst üste üç hatada işçi sıradaki işleri
  bırakır. `EPDK_ISITMA=0` kapatır, `EPDK_ISITMA=1` her taşımada açar; yerel stdio kurulumu ısıtmaz. Ağ geçidi
  açılışta `sources.epdk.acilista_isit()`'ı çağırır.
- `status` (F-017): tarihsiz kayıt (EPDK 8, KVKK 1) kurumun `from` tarihini boşaltıyordu; artık en eski dolu tarih.
- Talimat (F-070): `error` / `error_code` taşıyan yanıt da erişilemeyen kaynak sayılır.

## 0.6.0 — 2026-11-07

Sürüm numarası 0.5.1'den sonra ilk kez burada (#45) yükseldi. Aşağıdaki kayıtların çoğu 29.09–27.10.2026 arasında,
sürüm hâlâ 0.5.1 yazarken canlıya çıktı.

- `resmi_gazete_ek_sayfa(url, sayfa)` (#44): Resmî Gazete ek PDF'inin tek sayfası. Metni olan sayfa metin, taranmış
  sayfa MCP görüntü bloğu olarak döner. JPEG taraması bağımlılıksız okunur; JBIG2 gibi kodlamalar isteğe bağlı
  `pypdfium2` (5.14.0) ister, o yoksa sayfa UYARI satırıyla döner. Yalnız www.resmigazete.gov.tr adresleri; dizin
  profilinde (`/directory/mcp`) sunulmaz. `resmi_gazete_getir` HTML sayfada ek bağlantılarını `ekler`, ek PDF'inde
  metin katmanı olmayan sayfaları `taranmis_sayfalar` olarak verir.
- Güvenlik (#35): `net.Http` her isteği ve yönlendirmeyi kaynağın kendi alan adında tutar; yanıt ve açılmış gövde
  64 MB ile sınırlı. EPDK'da 64 MB'tan büyük zip üyesi okunmaz, arşiv içindeki arşiv açılmaz.
- `mevzuat_madde_getir`: kademeli kenar başlıkları (TBK, TMK, TTK). TBK m.344 tek başına istenince başlıksız,
  listeyle istenince "II. BELİRLENMESİ2" dönüyordu. Üç kusur: (1) başlık, maddenin nasıl istendiğine bağlıydı
  (Bedesten ağacında TBK'nın hiçbir maddesinin başlığı yok; tam metne yalnız liste yolu bakıyordu); (2) dipnot işareti
  Bedesten metninde kelimeye yapışık rakam ("…MESİ2") ve silinmiyordu; (3) kat kat başlıklardan ("E. KİRA BEDELİ" /
  "II. BELİRLENMESİ") yalnız son satır alınıyor, üst satırlar önceki maddenin metnine kalıyordu: TMK m.23'ün metni
  m.24'ün "II. Saldırıya karşı / 1. İlke" başlıklarıyla bitiyordu. Şimdi maddenin üstündeki etiketli başlık satırları
  (A., I., 1., a.) tek blok olarak o maddeye verilir; `heading_path` üst kademeleri taşır (m.344:
  ["E. KİRA BEDELİ", "II. BELİRLENMESİ"]); yapı başlığı (KISIM, BÖLÜM, AYIRIM) yolu sıfırlar. Ağaçta başlığı olmayan
  madde tek başına istense de tam metinden okunur (önbellekte değilse bir istek). Yapışık ve köşeli dipnotlar
  `heading_footnote_refs`'e ayrılır. Numaralı liste başlık sayılmaz: üstte aynı kademeden kardeş ya da iki noktayla
  biten giriş varsa satır metinde kalır. Tamamı büyük harfli tek harf etiketi ("A. HAZIR OLANLAR ARASINDA", resmî
  metinde "a.") kademesini alfabe sırasından ve rakamlı üst başlıktan alır. Düğüm sonundaki "&NBSP;" artığı atılır.
  12 kanunun tam metninde (5.392 madde): 1.241 başlık eklendi (TBK 213, TMK 518, TTK 510), 1.540 maddenin metninden
  bir sonraki maddenin başlığı çıktı, 5 başlıktan dipnot rakamı silindi; kaybolan ya da değişen başlık ve uzayan metin
  yok. Etiketsiz başlık kullanan 9 kanunda (İİK, HMK, TCK, CMK, İş K., SMK, KVKK, İYUK, KMK) değişiklik yok.
  `tests/test_madde_baslik.py`.
- `mevzuat_ara` tarih süzgeci: Eylül–Ekim 2026 aralığı boş dönüyordu. İki ayrı neden (canlı, 2026-10-27):
  (1) Bedesten yeni mevzuatı haftalarca geç işliyor; en yeni RG tarihli kayıt 17.09.2026 (RG 33373), 24.09.2026'daki
  Türkiye Yeşil Taksonomisi Yönetmeliği yok. Tarih aralığı son 120 günü kapsıyorsa yanıt Bedesten'in kapsam sınırını
  (`kapsam_siniri`) verir; aralık sınırı 7 günden fazla aşarsa `coverage_warning` boş dönemi ve
  `tr_resmi_gazete_tara` çağrısını yazar. Sınır bir istekle bulunur ve 6 saat saklanır; kayıtlarda yanlış tarih
  olduğu için (RG 32913 "2027-05-28") aralık bugünle biter ve ilk beş kayıttan RG sayısı en büyük olan alınır.
  (2) RG tarihi boş kayıtlar (7578, 7552 İklim, 7545 Siber Güvenlik) Bedesten'in tarih süzgecine hiç girmiyordu. Aynı
  süzgeçlerle mevzuat numarasına göre ilk iki sayfa taranır; RG sayısı, aralığın RG fihristinden bulunan sayı
  aralığına düşen tarihsiz kayıt sonuca `rg_date_bos: true` ile eklenir (`rg_tarihsiz_notu`). 2026 kanun listesinde
  7578, 2025'te 7552 ve 7545 artık geliyor. Ek istek yalnız ilk sayfada; RG fihristi ya da Bedesten cevap vermezse
  ana sonuç döner, neden `tamamlama_hatasi`'nda. Fihristin eski sayfalarında sayı yanlış okunuyor (10.06.2003: 25134
  yerine 4736); okunan sayı RG'nin yayım hızına göre beklenenden uzaksa tamamlama yapılmaz ve bu söylenir.
- `mevzuat_madde_getir` (F-196): TBK m.428 getirilemiyordu; Bedesten metninde başlık "MADDE 428 İşyerinin…" diye
  tiresiz. Tiresiz başlık artık yalnız güvenli durumda kabul edilir: satır başında büyük harfli MADDE, ardından
  büyük harf ya da "(", numara iki komşu başlığın arasında (komşu yoksa metnin ilk satırı). "Madde 12 uyarınca…"
  başlık sayılmaz. TBK m.464'te tireden önce yumuşak tire (U+00AD) vardı; o da tanınır. Tam metin modunda m.427
  artık 428'in metnini almaz; tam metinde başlığı bulunamayan madde maddenin kendi düğümünden denenir. Fıkra
  araması "(8)" yanında "8." biçimini de tanır (İYUK m.45/8): yalnız maddede "(1)" biçimi yoksa ve gövde doğrudan
  "1." ile başlıyorsa; "Mücbir sebepler: 1. …" gibi bent listeleri fıkra sayılmaz. 12 kanunun tam metninde
  (5.985 başlık) eklenen başlık yalnız TBK 428 ve 464, kaybolan yok.
- EPDK: 3.745 kararın 2.019'unun gövdesi yalnız liste kaydıydı (konu + kategori). 2016 öncesinin ~%97'si böyleydi;
  belgeler eski Word (.doc) ya da taranmış PDF olduğu için metin çıkmıyordu. 2.007'sine metin eklendi: 1.722 Word
  dosyası (`textx.doc_to_text`, olefile), 281 taranmış belge OCR'la (`ocr.py`: pypdfium2 + Tesseract 5, Türkçe
  tessdata_best, 300 dpi; 11'i Word'e resim olarak konmuş sayfa), 4 arşiv. Kalan 12: elektronik tablo, portal sayfası,
  bir RTF, bir indirilemeyen belge. Okuma biçimi `meta.metin`'de. `crawl.py --backfill-text --source epdk --ocr`
  aynı işi yapar. Canlı belgeden metin çıkmazsa `kurum_karari_getir` metni indeksten verir (sunucuda olefile ve
  OCR yok); taranmış belgede OCR uyarısıyla. Portalın kendi sayfası (menü) artık karar metni sayılmaz. Ölçüm:
  bağımsız 16 soruluk set (Sonnet yazdı, soruları sonuçları görmeden, metindeki içerikten): hybrid ilk 10 %12 -> %81,
  ilk sıra %0 -> %38, MRR 0,02 -> 0,56. Bedel: ilk ölçüm setinin 12 anlam sorusundan 3'ünde hedef geriledi (ilk 10
  %92 -> %83): aynı konudaki eski kararlar artık metinleriyle bulunuyor; ikisinde öne geçenler aynı kuralın önceki
  sürümleri. İkinci set değişmedi. Veri değişikliği: dağıtıma giden dizinde.
- Tarihler: kurum çözümleyicileri yalnız iki haneli gün ve ayı tanıyordu; "28.6.2005" boş kalıyordu. 11.10.2026'da
  tarihi boş olan: Rekabet'te 10.445 kararın 8.529'u, Sigorta Tahkim'de 77, BDDK'da 17 karar. Tarih süzgeci onları
  görmüyordu: `date_from` verilince düşüyor, yalnız `date_to` verilince yılına bakılmadan giriyordu. Ortak
  `textx.iso_tarih` tek haneyi ve eğik çizgiyi tanır; BDDK başlığında numaradan sonra boşluk ve eğik çizgili tarih
  de çözülür. Rekabet'in liste sayfası 41 kararda kararın kendi "Karar Tarihi" satırından farklı tarih yazıyor
  (biri 17.8.2029; karar 17.08.2023). `rekabet.karar_tarihi` karar sayısının yılıyla (23-39/… → 2023) denetler.
  37 atıf karar metnindeki tarihle yeniden yazıldı, liste tarihi `meta.liste_tarihi`'nde. `crawl.py --tarih-onar`
  mevcut indeksi vektörlere dokunmadan onarır. Ölçüm (107 kararlık örnek, başlıkla arama, yıl aralığı süzgeci):
  süzgeçle bulunan %0 → %100, üst sınırın dışındayken yanlışlıkla gelen %100 → %0; iki ölçüm setinin 120 sonuç
  listesi birebir aynı. Tarihsiz kalan: EPDK 8, KVKK 1 (kaynakta tarih yok). Veri değişikliği: dağıtıma giden dizinde.
- `retrieval.py`: `SEMANTIC_RESIDENT_MB` ile vektörler bellekte float16 tutulur (bütün indeksler için ortak bütçe;
  yoksa eskisi gibi SQLite'tan okunur). Sorgu başına 4 KB'lık vektör okumak taramanın çoğuydu. v21 indekslerinde,
  iki ölçüm setinin 480 sonuç listesinin 474'ü birebir aynı (kalan 6'sında ilk 3 aynı, fark puanı eşit alt sıralarda).
  Sunucu tarafı hybrid medyanı (yerel): PL 536 → 204 ms, ES 238 → 100, NL 144 → 57, TR 395 → 292. Altı indeks
  ~141 MB. Başka bir bağlantı yazınca (`PRAGMA data_version`) ya da bu bağlantı vektör yazınca kopya yenilenir.
  Barındırılan sunucuda açık: makineler 1 GB, `SEMANTIC_RESIDENT_MB=160` (10.10.2026; canlı `status`: resident
  140 MB). 512 MB'lık makinede kapalı kalmalı: 141 MB vektörle boş bellek 77-117 MB'a indi, SQLite dosyaları işletim
  sistemi önbelleğinden düştü ve TR ile PL aramaları ~1,2 sn'den 7-8 sn'ye çıktı (kelime araması dahil).
- KVKK: karar metni yanlış adresten isteniyordu (`/Icerik/<id>/x`). Site bu adresi `/error`'a yönlendiriyor, o sayfanın
  menüsü 291 kararın hepsine gövde olarak yazılmıştı (4.672 karakter, hepsi aynı); `kurum_karari_getir(kurum="kvkk")`
  de karar yerine menüyü döndürüyordu. Adres artık karar numarasını taşır (`/Icerik/8887/2026-1183`; arama sonucundaki
  `id` de böyle). Yalnız numara verilirse adres önce yerel indeksten, sonra son liste sayfalarından bulunur. Metin
  yalnız karar bölümünden (`news__detail-article`) okunur. Karar bölümü olmayan sayfa metin sayılmaz, açık hata döner.
  Taramada başlık kararın konu özeti olur ("… hakkında (KVKK Kurul Kararı 2026/1183)"). Karar tarihi ve atıf
  sayfadan tamamlanır. İstek sınırı saniyede bir.
- Rekabet: vektörler artık başlık + metnin ilk 8.000 karakterinden (öteki kurumlar gibi). 30.09'da tam metin eklenirken
  başlık vektörleri geri konmuştu (saklanan vektör, başlığın tek başına vektörüyle 0,993, başlık + metinle 0,774
  benzerdi). Başlıkta çoğu zaman yalnız taraf adları vardı; içerikle sorulan soru ıskalıyordu. 10.10.2026 ölçüm
  setinde (12 anlam sorusu, Rekabet + EPDK + BTK + BDDK) hybrid ilk 10 %83 -> %92, MRR 0,57 -> 0,61; ilk 50'de bile
  olmayan bir karar 1. sıraya çıktı, bir usul kararı (sözlü savunmaya katılma talebi) 1. sıradan 4.'ye indi; kelime
  soruları değişmedi. Veri değişikliği: dağıtıma giden dizinde.
- `retrieval.py` (bütün arka uçların paylaştığı kopya, artık 11 dizinde birebir aynı; `tests/test_retrieval.py`
  denetler). 09.10.2026 ölçümü (6 yerel indeks, 120 bilinen-belge sorusu): varsayılan `hybrid`, düz cümleyle sorulan sorularda `semantic`ten kötüydü (hedef 1. sırada %19'a karşı %79).
  Sebep: kelime merdiveni bu soruların 72'sinde de "kelimelerden biri" basamağına düşüp 50 gürültü aday getiriyordu.
  Artık kelime kanalı yalnız bütün kelimeler (ya da önekleri) eşleştiğinde sıralamaya girer; aksi hâlde anlam
  sonuçlarının arkasına dolgu olarak eklenir. Anlam kanalı yoksa (anahtar, vektör) eski davranış sürer. Sorgu bir
  belgenin `ref`'i ise (ECLI, BOE kimliği) o belge 1. sıraya konur. Aynı kanal listeleriyle yeniden oynatma: düz cümle
  sorularında 1. sıra %19 → %82, ilk 10 %83 → %94; kelime ve numara sorularında %96 → %100. Yanıtta
  `retrieval.keyword_match`, `ranking`, `exact_ref`.
- Anlam taraması parça parça okur (2.048 vektör) ve numpy kuruluysa onunla puanlar: 16.545 vektörde 1.304 → 217 ms
  (aynı makine; numpy'siz 3.12'de `math.sumprod` ile 682 ms). Sıralama değişmez. Sorgunun embedding çağrısı canlılık
  denetimi yerine geçer: bir dakikalık sessizlikten sonraki her aramada ayrıca "ping" atılmaz; yalnız kelime araması
  hiç ping atmaz.
- Ortak kopyadan alınanlar: sağlayıcının hata mesajı `status`'ta görünür (Voyage 401/403 ayrımı), onarım ipucu
  sağlayıcıya göre, istekte adlandırılmış `User-Agent`.
- İçtihat araması (`ictihat_ara`): Bedesten çıplak kelimeleri VEYA ile birleştiriyor (kaynak notu "VE" diyordu).
  09.10.2026 ölçümü, Yargıtay + Danıştay: "kira tespit davası" tırnaksız 2.514.700 karar (ilk sonuç mera davası),
  her kelime zorunlu (+) 53.830, tırnaklı 2.127 (3. Hukuk Dairesi kira kararları). Tırnak ve işleç içermeyen çok
  kelimeli sorgu artık önce tam ifade, sonuç yoksa her kelime zorunlu, o da yoksa olduğu gibi aranır; ilk sonuç veren
  basamakta durur. Yanıtta `uygulanan_sorgu`, `arama_modu`, `denenenler`. `kelime_modu` (ifade | hepsi | herhangi) ile
  değiştirilir. Her basamak bir Bedesten isteğidir (yerel kova 3,5 sn/istek).
- Rekabet: Kurum'un PdfText araması kelime bazlıdır; tırnaksız çok kelimeli sorgu ifade aramaz ve `total` şişer
  (29.09.2026 ölçümü: 'karşı oy' 2.737, 'farklı gerekçe' 5.222 karar; tırnaklı "karşı oy gerekçesi" 61). Kaynak notu
  ve `query` açıklaması bunu söyler; tırnaksız çok kelimeli sorgunun yanıt notuna DİKKAT satırı eklenir ("UYARI"
  önekini kullanmaz: o, çekilemeyen veriye ayrılmıştır).
- Rekabet: yerel indeks tam metinli (30.09.2026): 10.445 kararın 10.433'ü (`crawl.py --backfill-text --source rekabet`,
  saniyede bir istek, 7,1 saat; metni çıkmayan 12 PDF başlıkla kalır). Tabakalı 101 kararlık örnekte gerekçeden altı
  kelimelik ifade kararını ilk 10'da 95/101 buluyor (önce 2), üç nadir kelime 91/101 (önce 0), karar sayısı 101/101
  (değişmedi). Bedeli: başlığın ilk altı kelimesi 96 yerine 92/101 (birinci sırada 79 yerine 62), çünkü aynı
  teşebbüsleri anan başka kararlar öne geçiyor; dokuz ıskanın altısı "Rekabet Kurulunun … sayılı kararı uyarınca" gibi
  genel açılışlar. Rekabet vektörleri başlık vektörü olarak kaldı. Kaynak notu artık indeksin tam metinli olduğunu
  söyler; `tazele.sh` yeni kararlara metin ekler ve dizini paketler.
- `crawl.py --pack`: dağıtım paketi. `docs` gövde sonda yeniden kurulur (sütunlar, satırlar, id'ler ve vektörler aynı;
  parmak iziyle denetlenir), FTS baştan kurulup birleştirilir, VACUUM. Gövde ortadayken kurum süzgeçli arama her adayın
  bütün metnini okuyordu: Rekabet metniyle okunan veri 82 → 170 MB (medyan), `status` 52 → 302 ms; paketli dizinde
  82 MB ve 44 ms.
- Tırnaklı ifade her kelimenin ı/i yazımıyla aranır (en çok 16 bileşim; fazlasında bütün ifadenin üç yazımı). Büyük
  harfli başlık "KARŞI OY GEREKÇESİ" unicode61'de "karsi", akan metin "karsı" olur: "karşı oy gerekçesi" yazıldığı gibi
  52 kararda, başlıkla birlikte 733 kararda geçiyor. İspanyolca ve Felemenkçe dizinlerde sonuç sayıları değişmedi.

## 0.5.1 — 2026-09-27

- Talimat: çekilemeyen madde ve erişilemeyen kaynak için "doğrulanmadı" işareti yerine açıkça `UYARI: veri çekilemedi, teyidiniz gerekli: <bağlantı>` (madde için https://www.mevzuat.gov.tr/). ArthurLegal paketlerindeki (1.10.1) canlı veri uyarısıyla aynı biçim; bağlantı aracın `source_url`'si ya da resmî giriş sayfasıdır, uydurulmaz.
- Talimata TEYİT BAĞLANTISI listesi: mevzuat, Resmî Gazete, Yargıtay, Danıştay, BAM ve yerel mahkeme, AYM, Uyuşmazlık Mahkemesi ve sekiz kurumun resmî giriş sayfaları.
- Madde getirilemediğinde araç mesajı (`DOGRULANMADI`) ve `ok=false` notu aynı uyarı satırını söyler.

## Ad — 2026-09-23

- Depo ve klasör adı `ArthurLegalTR` → `arthur-tr-hukuk-mcp`: ArthurLegal paket deposuyla karışıyordu.
  İşlev değişmedi, araç adları (`tr_`) aynı; `status`taki `server` alanı ve talimat başlığı yeni adı taşır.

## 0.5.0 — 2026-09-22

SMK m.120 olayı (protokole "ŞİRKET'in önalım hakkı" yazıldı; m.120 çalışanın önalım hakkıdır) üzerine:

- `mevzuat_madde_getir` tek çağrıda madde okur: `number="6769", madde_no="120"` (ya da en çok 10 maddelik liste;
  `geçici 1`, `ek 3`, `169/a`, `12/3`). Her kalem başlık, metin, durum (mülga, iptal, başka kanuna işlenmiş) ve yalnız
  kayıt alanlarından kurulan `citation` taşır: `SINAİ MÜLKİYET KANUNU (Kanun No. 6769, RG 10.01.2017/29944) m. 120`.
  Olmayan madde `NOT_FOUND` döner, komşu madde asla dönmez; aynı numaralı birden çok kayıt `AMBIGUOUS_LAW`.
  Eski `madde_id` kullanımı aynı anahtarlarla çalışır. Ağaçta düğümü olmayan geçici/ek maddeler barındıran düğümden
  ya da tam metinden kesilir; SMK m.166-184 gibi aralık düğümleri çözülür.
- `mevzuat_icinde_ara`: madde başlığı artık bir ÖNCEKİ maddenin sonuna eklenmiyor ("önalım" araması 119'u
  120'nin başlığıyla eşliyordu); sonuçlar madde_no ve başlık taşır, başlığı eşleşen madde önce gelir; 169/a,
  mükerrer ve "MADDE 166 ila 184" başlıkları doğru bölünür; dipnot ve değişiklik tabloları son maddeye yapışmaz.
- `mevzuat_icindekiler`: `number`, `compact`, `madde_from`/`madde_to`, `heading_query` (hepsi isteğe bağlı).
- Atıf: RG tarihi eksik kayıtta RG sayısı korunur (`RG sayı 25134`), `citation_missing` listesi; mükerrer RG.
- Önbellek: TTL'li, bayt sınırlı, eşzamanlı yüklemede tek istek; boş metin önbelleğe alınmaz.
- `textx.html_to_text`: kaynak satır kırılmaları ve satır içi etiketlerin böldüğü kelimeler birleştirilir.
- Talimat: "MADDE ATFI KURALI" hem bu sunucunun hem birleştiricinin talimatının EN BAŞINDA (istemciler uzun
  talimatı ~2.000 karakterde kesiyordu); hız kuralı "tempo kuralıdır, doğrulanacak madde sayısına sınır değildir".
- Testler: `tests/test_madde.py` (canlı Bedesten yanıtlarından kısaltılmış fikstürle SMK m.120 regresyonu).

## 0.4.0 — 2026-09-20

- `mevzuat_ara` takes `konu` (`enerji` · `rekabet` · `vergi` · `icra`), `esik` and `max_pages`, and no
  longer needs a query: Bedesten lists by `types` and/or RG date range without one (verified live).
  That turns "which laws amended the İİK in the last two years" into a question that can be asked.
  - **Omnibus laws.** "Bazı Kanunlarda Değişiklik Yapılmasına Dair Kanun" says nothing about what it
    amends; Law 7531 amends the İİK and the HMK. When the title does not pass, the names of the
    amended laws are read from the first page of the text and scored. An omnibus law whose names
    cannot be read (request cap of 5 per call, fetch error, "İlgili Kanunlara işlenmiştir") is
    **never dropped** — it comes back with `konu_kaynak: "belirsiz"` and is counted in `konu_belirsiz`.
  - **Measured separately, not copied from the gazette numbers.** 187 Bedesten titles, 6 types,
    RG 2024-09…2026-09 (`arthurlegal-1.9.1-jev-edition/olc_mevzuat.py`). 127 of them are training
    examples of the gazette model, so that slice measures format transfer only: 26/26 positives
    kept, 3 false positives. On the 60 unseen titles: **vergi 4/4, icra 2/2, enerji 0/3** (two are
    the gazette golden set's known traps — solid fuels, street-lighting deductions — one is new:
    wind power monitoring), 2 false positives; without the omnibus pass vergi 3/4, icra 1/2. The
    schema, the guide, every response and `status` repeat these numbers. Do not rely on `konu`
    for energy in legislation; combine it with `query`.
- Fixed: **`ictihat_ara` / `ictihat_semantik_ara` with only `date_from` (or only `date_to`) were
  unfiltered.** Bedesten ignores a one-sided `kararTarihi` range without saying so: "işe iade" with
  `date_from=2025-01-01` returned 52,993 decisions, the same as with no date; with both bounds, 612
  (verified live 2026-09-20). `ictihat_semantik_ara` only takes `date_from`, so its date filter never
  worked. The adapter now fills the missing bound.
- Fixed: a one-sided RG date range was **silently ignored** by Bedesten — `rg_date_from="2024-09-01"`
  alone returned all 917 laws instead of 6 (verified live 2026-09-20; the same with `rg_date_to`
  alone). The adapter now fills the missing bound. Every earlier `mevzuat_ara` call that passed one
  bound got unfiltered results without being told.
- Fixed: `mevzuat_ara` allowed `page_size` up to 50, but Bedesten answers HTTP 400 above **20**
  ("Kayıt sayısı 20'den fazla olamaz"). Clamped; schema and docs corrected.
- `crawl.py --only-new` and `tazele.sh`: a refresh mode that skips refs already in the index
  *before downloading them*. `upsert` replaces a body and drops its vector, so re-running the EPDK
  crawl (first done with `--fetch-text`) would have overwritten 3,745 full texts with listing stubs.
  First refresh, 2026-09-20: +94 documents (rekabet 77, spk 14, bddk 2, epdk 1), 0 overwritten,
  19,404 vectors intact.
- `crawl.py --backfill-text`: BDDK, BTK and Rekabet were first indexed from their listings, so 13,313 of 19,498
  archive documents had a body equal to their title and `semantik_ara` searched titles, not decisions. The backfill
  fetches full text for exactly those rows (resumable; the vector of a changed row is dropped). 2026-09-20: BDDK
  964/964, BTK 1,897/1,904. "idari para cezası" occurs in the text of 419 BTK decisions and in the title of 9; "dolaylı pay sahipliği" in the text
  of 60 BDDK decisions and in the title of none.
  Rekabet is left title-only on purpose — its upstream search already matches inside the PDFs. The regulators'
  `notes` (what `kurum_listesi` returns) now say which side holds the text.
- `triyaj.hazirla()` validates `konu`/`esik` in one place, before any request; `status.triyaj`
  carries the legislation measurement.

## 0.3.0 — 2026-09-20

- `resmi_gazete_tara` and `resmi_gazete_fihrist` take a `konu` filter
  (`enerji` · `rekabet` · `vergi` · `icra`): a local, network-free topic triage
  that finds items whose titles never mention the topic. This is a capability
  the tools did not have — `query` matches literally, and in the labelled
  corpus the topic word appears in only 10% of `icra` items, 14% of `rekabet`,
  58% of `enerji`, 61% of `vergi`. "Konkordato Gider Avansı Tarifesi" is an
  enforcement matter that no `icra` query will ever return.
  - `query` is no longer required; `query` or `konu` is. Given both, they AND.
  - New `triyaj.py` — standard library only, no numpy, no network, no key, no
    second process. Character 3–5-grams + tf-idf + logistic regression, Platt
    calibrated, over a rule layer that only ever raises a score. Trained in
    `arthurlegal-1.9.1-jev-edition`; only inference ships here.
  - **It is a pre-filter, not a guarantee.** Out-of-fold sensitivity at the
    measured 0.20 threshold: enerji 97%, rekabet 100%, vergi 93%, icra 92% —
    and lowering the threshold does not recover the rest. Every response says
    how many items were dropped; `esik=0` disables the filter and returns the
    full list with scores. Do not use `konu` for publication verification.
  - `status` now reports the triage model's presence, threshold and measured
    sensitivity, so a missing model is visible before it is relied on.

## 0.2.0 — 2026-09-06

- Removed KİK, Sayıştay, TÜRKPATENT and İSTAÇ: their official endpoints do not answer reliably
  (EKAP 500 after the signing change, Sayıştay WAF 418, reCAPTCHA, istac.org.tr DNS). Eight regulators
  remain, each verified live for both search and fetch. `aes_min.py` went with KİK.
- `mevzuat_gerekce` now calls `/getGerekceContent` (was returning "Content bulunmadı").
- SPK archive years (2005–2024) and every Sigorta Tahkim heading spelling are parsed.
- TLS fallback for hosts whose chain the container CA store cannot verify (BDDK, Resmî Gazete).
- Full index: 19,4xx documents across 8 regulators, vectorised with voyage-4-lite.

## 0.1.0 — 2026-09-05

First cut. 25 tools, 17 source adapters, standard library + optional `pypdf`.

- Bedesten içtihat (Yargıtay, Danıştay, BAM, yerel, KYB) and mevzuat (12 türler, madde ağacı,
  gerekçe) on a shared rate-limit bucket.
- AYM Kararlar Bilgi Bankası, Uyuşmazlık Mahkemesi, Resmî Gazete fihrist (+ aralık taraması).
- Regulators behind one `kurum_karari_*` interface: Rekabet, EPDK (Kurul kararları ağacı,
  5 piyasa), SPK (haftalık bülten + bölüm içi arama), BDDK (iki liste), KVKK (karar özetleri),
  BTK, KİK, Sayıştay, GİB, Sigorta Tahkim (66 dergi), İSTAÇ (kurallar), TÜRKPATENT (rota).
- Local hybrid index (`crawl.py`): FTS5 + trigram + vectors; dotless-ı query expansion;
  `semantik_ara` with per-kurum filter; `status` reports coverage per kurum.
- No paid search keys anywhere.

Known gaps: KİK API answers 500 after the 2026-09 signing-header change; Sayıştay WAF 418;
TÜRKPATENT reCAPTCHA. See docs/SOURCES.md.
