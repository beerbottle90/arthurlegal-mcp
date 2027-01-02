# Araç adı önekleri

Bu dosya Arthur'un araç adı öneklerinin tek tablosudur. `tests/test_arac_adlari.py` bu tabloyu okur ve CI'da
her uçta (`/mcp`, `/directory/mcp`, `/openai/mcp`) şunları denetler:

1. Her araç adı benzersizdir.
2. Her araç adı bu tabloda `etkin` olan bir önekle başlar (öneksiz tek ad: `status`).
3. Hiçbir önek bir başkasının öneki değildir (`tr_` ile `tkgm_` ayrıdır; `ar_` eklenirse `arthur_mask_` ile
   karışmaz, çünkü karşılaştırma alt çizgiyle yapılır).
4. Her arka uç öneki (`server.py` içindeki `STDLIB_BACKENDS`, `LEGACY_BACKENDS` ve vekil `de_`) burada `etkin`;
   burada `etkin` olan her önekin bir arka ucu var (`al_` masa araçları hariç).
5. `yerel` önekler bu uçta hiç görünmez.
6. Alt ailelerin açıklama kuralı (aşağıda) tutar.
7. Ad biçimi küçük harf, rakam ve alt çizgidir; en çok 64 karakter.
8. `tool_titles.TITLES` içindeki her ad `etkin` ya da `yapımda` bir önekle başlar.
9. Kurum kodları (aşağıda): kodlar benzersiz ve ad biçiminde, arama ve getir aracında aynı; ayrılmış bir kod
   canlıya girdiyse satırı bu tablodan kalkmıştır.

Yeni önek ya da alt aile eklemek: önce bu tabloya satır, sonra kod. Durumlar: **etkin** (bu uçta araçları var),
**yapımda** (açık bir görev ekliyor), **yerel** (yalnız avukatın bilgisayarındaki sunucuda; bu uçta yasak),
**ayrılmış** (envanterde önerildi, henüz görev yok; başka anlamda kullanılmaz).

Önek, ülkede ISO 3166 iki harfli kodudur; ülke olmayan kaynakta kısa ad. İstisna: `uk_` (ISO kodu `gb`), değişmez;
Ukrayna eklenirse `ua_` olur.

## Önekler

| Önek | Durum | Kaynak | Arka uç | Görev ve not |
|---|---|---|---|---|
| `tr_` | etkin | Türkiye: içtihat, mevzuat, kurum kararları, Resmî Gazete | `arthur-tr-hukuk-mcp` | alt aileler aşağıda |
| `nl_` | etkin | Hollanda: wetten.overheid.nl mevzuatı ve rechtspraak.nl içtihadı | `nl-rechtspraak-mcp` | T099 ve T105 (A151) ile uçtan kalktı; T115 (13.12.2026, 2. tur) ile döndü: mevzuatta kanunun kendi kelimeleriyle metin araması (önce tam ifade, sonra bütün kelimeler, sonra birer kelime bırakarak), bugün yürürlükteki resmî madde metni Basiswettenbestand XML'inden (`nl_get_provision`); içtihatta mahkemelerin kendi tam metin araması (ilgiye göre, mahkeme ve tarih süzgeci), ECLI ile karar metni; yerel dizin yok |
| `pl_` | ayrılmış | Polonya: Sejm ELI | `pl-sejm-mcp` (klasör yerinde, yüklenmiyor) | T099 (A137, 09.12.2026) ile uçtan kalktı: arama güvenlik duvarında, metin ham HTML; geri dönüş şartı `docs/SOURCES.md` |
| `at_` | etkin | Avusturya: RIS (Federal Başbakanlık) mevzuatı ve içtihadı | `at-ris-mcp` | T105 (A150) ile uçtan kalktı; T115 (13.12.2026, 2. tur) ile döndü: bugün yürürlükteki sürüm (tarih her istekte gönderilir), bütün kelimelerle sonuç yoksa birer kelime bırakarak yeniden arama, resmî madde metni (`at_get_provision`); varsayılan yalnız kararlar (Rechtssatz değil), esas numarasıyla karar metni (`at_get_decision`) |
| `ie_` | ayrılmış | İrlanda: Irish Statute Book | `ie-statutebook-mcp` (klasör yerinde, yüklenmiyor) | A171 (11.12.2026, Ertuğ kararı) ile uçtan kalktı: Arthur'un kaynak iddiasında yok; yalnız 2015 sonrası Act'ler, ilk kabul hâli, değişiklikler işlenmemiş |
| `fi_` | ayrılmış | Finlandiya: Finlex | `fi-finlex-mcp` (klasör yerinde, yüklenmiyor) | T105 (A150, 10.12.2026, Ertuğ kararı) ile uçtan kalktı: metin geliyor ama arama soruyu ilgili kayda götürmüyor (10.12 canlı yoklama: dizin yalnız 2025 ile 2026) |
| `es_` | ayrılmış | İspanya: BOE | `es-boe-mcp` (klasör yerinde, yüklenmiyor) | T105 (A150, 10.12.2026, Ertuğ kararı) ile uçtan kalktı: metin geliyor ama arama soruyu ilgili kayda götürmüyor (10.12 canlı yoklama: soru cümlesinde sonuç yok, süresi bitmiş kayıt önde) |
| `fr_` | etkin | Fransa: Légifrance ve Judilibre (PISTE) | `fr-piste-mcp` | T092 Fransa DILA dizini aynı `fr_` adlarını kullanır, yeni önek yok (A115); T099: Judilibre araçları yalnız PISTE anahtarı varken listelenir (`server.CONDITIONAL_TOOLS`) |
| `uk_` | etkin | Birleşik Krallık: legislation.gov.uk mevzuatı; Supreme Court ve kurul kararları | `uk-legislation-mcp` | ISO dışı kod, yukarıda; T105 (A150) ile uçtan kalktı; T112 (24.12.2026) ile döndü: kanunun kendi kelimeleriyle metin araması madde düzeyinde, resmî madde metni ve metne işlenmemiş değişiklikler (`uk_get_provision`); içtihatta Supreme Court (supremecourt.uk) ve kurullar (GOV.UK) tam metin, Court of Appeal ve High Court okunmaz, sonuç bunu bağlantısıyla söyler |
| `turkic_` | etkin | Türk Devletleri alt aracı (ilk etkin ülke: Kırgızistan `kg`) | `turkic-states-mcp` | T122 (02.01.2027): beş sabit araç (`turkic_guide`, `turkic_search_legislation`, `turkic_get_provision`, `turkic_search_caselaw`, `turkic_get_decision`) ülke koduna göre ülke alt modüllerine yönlenir; Kırgızistan için CBD (cbd.minjust.gov.kg), NBKR, Erkin-Too, Anayasa Mahkemesi (constsot.kg) ve EAEU Mahkemesi (courteurasian.org) canlı, genel mahkemeler kapsam dışı notuyla |
| `eu_` | ayrılmış | AB: CELLAR | `eu-cellar-mcp` (klasör yerinde, yüklenmiyor) | T105 (A150, 10.12.2026, Ertuğ kararı) ile uçtan kalktı: metin geliyor ama arama soruyu ilgili kayda götürmüyor (10.12 canlı yoklama: yalnız başlık araması) |
| `jp_` | ayrılmış | Japonya: e-Gov | `jp-egov-mcp` (klasör yerinde, yüklenmiyor) | T105 (A150, 10.12.2026, Ertuğ kararı) ile uçtan kalktı: metin geliyor ama arama soruyu ilgili kayda götürmüyor (10.12 canlı yoklama: ilgili kanun sonuçlarda yok) |
| `de_` | etkin | Almanya: NeuRIS içtihadı, OLDP (vekil `de-eli`) | vekil süreç | T105 (A150): `de-gii-mcp` (`de_gesetz_ara`, `de_norm_getir`) yüklenmiyor, RII araçları uçta yok (`server.REMOVED_TOOLS`): anahtar sözcük araması yok; A171 (11.12.2026): mevzuat araçları (`de_search`, `de_get_act`, `de_get_text`, `de_list_publishers`, `de_recent_changes`, `de_coverage`) uçta yok, Alman kanun maddesi için talimat gesetze-im-internet.de, bağlanmazsa dejure.org gösterir; 15.12.2026: Bundestag DIP araçları (`de_dip_search`, `de_dip_get_document`) uçta yok |
| `az_` | ayrılmış | Azerbaycan: e-qanun | `eqanun-api` (klasör yerinde, yüklenmiyor) | T105 (A150, 10.12.2026, Ertuğ kararı) ile uçtan kalktı: metin geliyor ama arama soruyu ilgili kayda götürmüyor (10.12 canlı yoklama: değişiklik kanunları Kodun önünde) |
| `ch_` | etkin | İsviçre: Fedlex (Federal Şansölyelik) mevzuatı ve OpenCaseLaw içtihadı | `ch-fedlex-mcp` | T090; T099 (A137) ile uçtan kalktı; T115 (13.12.2026) ile döndü: resmî madde metni bugün yürürlükteki sürümden (ileri tarihli sürüm kullanılmaz), madde metninde arama ve karar araması OpenCaseLaw (CC0, resmî yayın değil, mahkeme bağlantısıyla) |
| `us_` | etkin | ABD: Federal Register, United States Code (govinfo) | `us-federal-mcp` | T090; T100 tam metin; US Code araması `GOVINFO_API_KEY` ister, Congress.gov yok; T105 (A150): CFR araçları uçta yok (`server.REMOVED_TOOLS`), ilk sonuç sona ermiş bölüm |
| `gleif_` | ayrılmış | Tüzel kişi kimliği (LEI) | `gleif-mcp` (klasör yerinde, yüklenmiyor) | ülke değil; A171 (11.12.2026, Ertuğ kararı) ile uçtan kalktı: kaynak iddiasında yok (`tr_sirket_ara` kendi GLEIF sorgusunu sürdürür) |
| `scholar_` | ayrılmış | Açık erişimli hukuk doktrini | `lex-scholar-api` (klasör yerinde, yüklenmiyor) | ülke değil; A171 (11.12.2026, Ertuğ kararı) ile uçtan kalktı: kaynak iddiasında yok |
| `contracts_` | ayrılmış | ResourceContracts.org | `resourcecontracts-api` (klasör yerinde, yüklenmiyor) | ülke değil; A171 (11.12.2026, Ertuğ kararı) ile uçtan kalktı: kaynak iddiasında yok |
| `tkgm_` | etkin | Türkiye tapu kadastro, TKGM Parsel Sorgu | `tkgm-mcp` | yerel `arthur-tapu` aynı araçları öneksiz taşır |
| `hesap_` | etkin | Türkiye ücret, harç ve faiz hesap kartları | `hesap-mcp` | |
| `al_` | etkin | Arthur masası (görünüm ve teslim araçları) | `server.py` | yerel `arthurlegal-yerel` de `al_` kullanır; aynı masa |
| `it_` | etkin | İtalya: Normattiva (madde dizini ve canlı metin) | `it-normattiva-mcp` | T088, T101 |
| `echr_` | etkin | AİHM HUDOC özgün kararları | `echr-hudoc-mcp` | T088; Türkçe çeviriler `tr_kurum_karari_ara(kurum="aihm_ceviri")` olarak kalır, iki açıklama birbirini adıyla anar |
| `cz_` | ayrılmış | Çekya: e-Sbírka ve mahkeme kararları | `cz-esbirka-mcp` (klasör yerinde, yüklenmiyor) | T088; T103 (10.12.2026, Ertuğ kararı) ile uçtan kalktı: e-Sbírka güncel Medeni Kanun sürümünün metnini vermiyor, mahkeme aracında metin araması yok |
| `kz_` | ayrılmış | Kazakistan: Adilet | `kz-adilet-mcp` (klasör yerinde, yüklenmiyor) | T088; T105 (A151, 10.12.2026, Ertuğ kararı) ile uçtan kalktı: arama yok, yalnız devlet kayıt numarasıyla getirme |
| `il_` | ayrılmış | İsrail: Knesset | `il-knesset-mcp` (klasör yerinde, yüklenmiyor) | T088; T099 (A137) ile uçtan kalktı: yalnız künye, metin yok; A138 eklenmez |
| `uyap_` | yerel | UYAP, avukatın kendi oturumu | `arthur-uyap` deposu | bu uçta yasak |
| `arthur_mask_` | yerel | ArthurMask belgeleri | `arthur-mask` deposu | bu uçta yasak |
| `hafiza_` | yerel | Arthur Hafıza | `arthurlegal-yerel` | bu uçta yasak |
| `arthurlegal_` | yerel | yerel talimat ve bilgi dosyaları | `arthurlegal-yerel` | bu uçta yasak |
| `lu_` | ayrılmış | Lüksemburg: Legilux SPARQL | | T090 envanteri, sonraki görev adayı |
| `dk_` | ayrılmış | Danimarka: Retsinformation | | T090 envanteri |
| `se_` | ayrılmış | İsveç: Riksdagen açık veri | | T090 envanteri |
| `be_` | ayrılmış | Belçika: Justel, Moniteur belge | | T090 envanteri |
| `ca_` | ayrılmış | Kanada: Justice Laws | | T090 envanteri |
| `au_` | ayrılmış | Avustralya: Federal Register of Legislation | | T090 envanteri |
| `br_` | ayrılmış | Brezilya: LexML, DataJud ve mahkeme açık verileri | | T090 envanteri |
| `cl_` | ayrılmış | Şili: BCN | | T090 envanteri |
| `co_` | ayrılmış | Kolombiya: Anayasa Mahkemesi açık verisi | | T090 envanteri |
| `hr_` | ayrılmış | Hırvatistan: Narodne novine | | T090 envanteri |
| `hu_` | ayrılmış | Macaristan: Nemzeti Jogszabálytár | | T090 envanteri |
| `lt_` | ayrılmış | Litvanya: TAR | | T090 envanteri |
| `mt_` | ayrılmış | Malta: legislation.mt | | T090 envanteri |
| `my_` | ayrılmış | Malezya: Laws of Malaysia Online | | T090 envanteri |
| `pk_` | ayrılmış | Pakistan: Pakistan Code | | T090 envanteri |
| `sg_` | ayrılmış | Singapur: Singapore Statutes Online | | T090 envanteri |
| `sk_` | ayrılmış | Slovakya: Slov-Lex | | T090 envanteri |
| `kr_` | ayrılmış | Güney Kore: Mevzuat Bakanlığı Open API | | T090 envanteri |
| `tw_` | ayrılmış | Tayvan: Kanunlar ve Yargı Yuanı | | T090 envanteri |
| `ar_` | ayrılmış | Arjantin: SAIJ, Boletín Oficial | | T090 envanteri |
| `mx_` | ayrılmış | Meksika: Cámara de Diputados | | T090 envanteri |

## Alt aileler

Bir önekin içinde, adı karışabilecek kaynaklar için aile. Ailenin araçları açıklamalarında kaynağı adıyla söyler.

| Aile | Durum | Kaynak | Açıklama kuralı |
|---|---|---|---|
| `tr_resmi_gazete_` | etkin | T.C. Resmî Gazete (resmigazete.gov.tr) | açıklama "Resmî Gazete" ya da "Official Gazette" adını taşır |
| `tr_ticaret_sicili_` | yerel | Türkiye Ticaret Sicili Gazetesi ve MERSİS, avukatın kendi oturumu (T089, `arthur-uyap` köprüsü) | açıklama "Ticaret Sicili Gazetesi" adını ve "Resmî Gazete değildir" (EN: "not the Official Gazette") cümlesini taşır; bu uçta yok |

`tr_` içinde adında `gazete` geçen her araç bu iki aileden birindedir; adında `ticaret_sicil` geçen her araç
`tr_ticaret_sicili_` ailesindedir. Böylece "gazete" diye aranan bir araç Resmî Gazete ile Ticaret Sicili Gazetesi'ni
adıyla ayırır.

## Kurum kodları

Kurum ve kurul kararları yeni önek ya da yeni araç açmaz: `tr_kurum_karari_ara` ve `tr_kurum_karari_getir` içinde
bir `kurum` kodu olur (araç şemasındaki `kurum` listesi; canlı liste `tr_kurum_listesi`; sıra
`arthur-tr-hukuk-mcp/sources/__init__.py` içindeki `MODULES`). Kod küçük harf, rakam ve alt çizgidir, benzersizdir.
Canlıdaki kodlar burada yazılmaz, şemadan okunur (iki liste birbirinden kopmasın). Bu tablo yalnız yeri ayrılmış
ya da yapımda olan kodları tutar; kod canlıya girince satırı buradan silinir.

| Kod | Durum | Kurum | Not |
|---|---|---|---|
| `epdk_sicil` | ayrılmış | EPDK lisans ve şarj istasyonu sicili | T099 (A137): `UPSTREAM_FORMAT` ve kota; EPDK Kurul kararları `epdk` olarak kalır |
| `kik` | ayrılmış | Kamu İhale Kurumu | T093 ile yalnız bağlantı girdi, T099 ile kalktı; düzenleyici kararlar Resmî Gazete taramasında |
| `ibk` | ayrılmış | İçtihadı birleştirme kararları dizini | T099: dizin boştu; canlı yol `tr_resmi_gazete_tara(tur="ibk")` |
| `fifa` | ayrılmış | FIFA kurulları | T099: yalnız bağlantıydı |
| `uefa` | ayrılmış | UEFA kurulları | T099: yalnız bağlantıydı |
| `isvicre_federal` | ayrılmış | İsviçre Federal Mahkemesi | T099: yalnız bağlantıydı |
| `tff_uck` | ayrılmış | TFF Uyuşmazlık Çözüm Kurulu | T099: yalnız bağlantıydı |
| `tff_etik` | ayrılmış | TFF Etik Kurulu | T099: yalnız bağlantıydı |
| `tff_kulup_lisans` | ayrılmış | TFF Kulüp Lisans Kurulu | T099: yalnız bağlantıydı |
| `tff_doping` | ayrılmış | TFF Dopingle Mücadele Kurulu | T099: yalnız bağlantıydı |
| `gsb_tahkim` | ayrılmış | GSB Tahkim Kurulu | T099: yalnız bağlantıydı |
| `wada` | ayrılmış | WADA | T099: yalnız bağlantıydı |
| `tdmk` | ayrılmış | Türkiye Dopingle Mücadele Komisyonu | T099: yalnız bağlantıydı |
| `kgk` | ayrılmış | KGK Kurul kararları | A171 (11.12.2026): kurum denetiminde iki alt sayfa okunmadı, kaynak iddiasında yok |

İlk 13 kod T099 (A137, 09.12.2026) ile canlıdan çıktı: hiçbiri karar metni getirmiyordu. `kgk` A171 (11.12.2026) ile
çıktı. TİTCK kodu kalır; A171 ile yalnız genelgeleri (`tur="genelge"`, taranmış PDF, metin yok) kapandı, ilaç ve
kozmetik listeleri sürer. Kodlar başka anlamda
kullanılmaz; eski bir masa birini gönderirse `arthur-tr-hukuk-mcp/server.py` `KALDIRILAN_KURUMLAR` üç dilde "Arthur bu
kaynağı okumuyor" cevabını verir. Bir kod, kaynağı karar metnini getirip canlı doğruluk testinde ölçülmüş bir kalemi
geçince geri döner ve satırı buradan silinir.
