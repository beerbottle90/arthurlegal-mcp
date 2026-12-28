# arthur-tr-hukuk-mcp

> Eski adı **ArthurLegalTR** (23.09.2026'da değişti: ArthurLegal paket deposuyla karışıyordu).
> İşlev ve araç adları (`tr_`) aynı.

**Türk hukuku tek MCP ucunda: içtihat, mevzuat, 26 kurumun kararları, Resmî Gazete ve semantik arama.**

Yargıtay · Danıştay · BAM · yerel mahkeme · KYB · Anayasa Mahkemesi · Uyuşmazlık Mahkemesi ·
mevzuat (12 tür, madde ağacı, gerekçe) · Resmî Gazete · **Rekabet Kurumu · EPDK · SPK · BDDK ·
KVKK · BTK · GİB · Sigorta Tahkim Komisyonu · TİHEK · TBB Disiplin Kurulu · RTÜK · Sayıştay Temyiz Kurulu ·
Reklam Kurulu · YSK · Kamu Görevlileri Etik Kurulu · HSK · AİHM kararlarının Türkçe çevirileri · TBMM teklif,
komisyon raporu ve kanunları · İçtihadı birleştirme kararları (RG dizini)**

27 araç. Standart kütüphane; opsiyonel bağımlılıklar `pypdf` (PDF metni) ve `pypdfium2` (taranmış RG eki
sayfaları). Ücretli arama anahtarı yok
(Brave / Tavily / OpenRouter gerekmez). Yerel SQLite indeks: FTS5 + trigram + vektör
(Voyage, OpenAI-uyumlu veya yerel Ollama).

## Neden

Said Sürücü'nün `yargi-mcp` / `mevzuat-mcp` çalışması Türk yargı kaynaklarının hangi uçtan
konuştuğunu ortaya koydu ([ATTRIBUTION.md](ATTRIBUTION.md)). Bu sunucu o bilgiyi alır, çerçeveyi
ve ücretli anahtarları bırakır, enerji/finans pratiğinin gerçekten atıf yaptığı sektör
düzenleyicilerini — EPDK Kurul kararları ağacı, SPK haftalık bültenleri, BDDK'nın iki karar
listesi ve RG'de yayımlanmayan genelge, rehber, taslak ve mülga belgeleri (canlı, dizinsiz), Sigorta Tahkim dergileri — ekler ve hepsinin arkasına, Türkçe sorunun
kelime paylaşmadığı kararı da bulabilen bir yerel indeks koyar.

## Kurulum

```bash
git clone https://github.com/beerbottle90/arthurlegal-mcp
cd arthurlegal-mcp/arthur-tr-hukuk-mcp
pip install pypdf          # opsiyonel ama PDF'ler için gerekli
python server.py           # stdio
```

Claude Desktop / Claude Code (`claude_desktop_config.json` ya da `claude mcp add`):

```json
{ "mcpServers": { "arthur-tr-hukuk-mcp": { "command": "python", "args": ["C:/…/arthur-tr-hukuk-mcp/server.py"] } } }
```

HTTP (claude.ai connector, Copilot Studio): `python server.py --transport http --port 8080` →
`POST /mcp`, `GET /health`. Kimlik doğrulama yoktur; `--host 0.0.0.0` bilinçli bir seçimdir.

## Araçlar

| Aile | Araçlar | Kaynak |
|---|---|---|
| İçtihat | `ictihat_ara` `ictihat_getir` `ictihat_semantik_ara` | Bedesten (5 mahkeme türü, 79 daire kodu) |
| AYM | `aym_ara` `aym_getir` | Kararlar Bilgi Bankası (norm + bireysel) |
| Uyuşmazlık | `uyusmazlik_ara` `uyusmazlik_getir` | kararlar.uyusmazlik.gov.tr |
| Şirket | `sirket_ara` | GLEIF (LEI, MERSİS no); TTSG, MERSİS, İTO, İZTO resmî sorgu bağlantıları |
| Mevzuat | `mevzuat_ara` `mevzuat_getir` `mevzuat_icindekiler` `mevzuat_madde_getir` `mevzuat_gerekce` `mevzuat_icinde_ara` `mevzuat_guncellik` | Bedesten mevzuat (güncellikte RG ve AYM de) |
| Resmî Gazete | `resmi_gazete_fihrist` `resmi_gazete_getir` `resmi_gazete_ek_sayfa` `resmi_gazete_tara` | resmigazete.gov.tr |
| Kurum | `kurum_karari_ara` `kurum_karari_getir` `kurum_listesi` `spk_bulten_icinde_ara` | 26 kurum, tek arayüz, hepsi karar getirir (Reklam Kurulu ve BEDK seçkisi yerel indeksten); spor hukukunda TFF kurulları, CAS ve FIBA BAT canlı; içtihadı birleştirme kararları `resmi_gazete_tara(tur="ibk")` ile Resmî Gazete'den. EPDK lisans sicili, KİK ve yalnız bağlantı veren 10 spor kurumu T099 ile kalktı (`docs/SOURCES.md`, "Kaldırılanlar 2026-12") |
| Yerel indeks | `semantik_ara` `belge_getir` | `data/index.db` |
| Yardımcı | `hukuk_arastirma_rehberi` `status` | — |

Her sonuç `citation` taşır ve kayıttan üretilir; model esas/karar numarası uydurmaz. Erişilemeyen
kaynak `error` (çoğu zaman `error_code` ile) ya da `unavailable` döner — boş liste değil.

### Konu taraması — `resmi_gazete_tara(konu=…)`

```
resmi_gazete_tara(konu="enerji", date_from="2026-09-01", date_to="2026-09-19")
resmi_gazete_tara(konu="icra", query="tarife")      # ikisi VE ile birleşir
resmi_gazete_tara(konu="vergi", esik=0)             # süzgeç kapalı, skorlar yine gelir
```

`query` harfi harfine eşleşir; bir konuyu taramak için bu yetmez, çünkü Resmî Gazete başlıkları
konu adını çoğu zaman taşımaz. Etiketli gövdede ölçüldü:

| konu | gerçek pozitif | başlıkta konu adı geçen |
|---|---|---|
| enerji | 179 | 103 (%58) |
| vergi | 87 | 53 (%61) |
| rekabet | 37 | 5 (%14) |
| icra | 52 | 5 (%10) |

"Konkordato Gider Avansı Tarifesi" icradır ama `icra` yazmaz; "Şarj Hizmeti Yönetmeliği"
enerjidir ama `enerji` yazmaz. `konu` bunları bulur.

Süzgeç yereldir: ağ yok, anahtar yok, ücret yok, ikinci süreç yok — `triyaj.py`, standart
kütüphane. Karakter 3-5 gramı + tf-idf + lojistik regresyon, Platt ile kalibre, üstünde yalnız
yukarı çeken bir kural katmanı. Model `arthurlegal-1.9.1-jev-edition` deposunda eğitildi;
buraya yalnız çıkarım geldi.

**Sınırı:** bu bir ön elemedir. Kat dışı ölçümde 0.20 eşiğinde duyarlılık enerji %97,
rekabet %100, vergi %93, icra %92 — ve eşiği düşürmek kalanı kurtarmıyor. Her yanıt kaç
kalemin elendiğini yazar. **Yayım teyidi gibi eksiksizlik gerektiren işlerde `konu`
kullanmayın**; `query` kullanın ya da `esik=0` ile tam listeyi alın. Modelin durumu ve
ölçülmüş duyarlılığı `status` çıktısındaki `triyaj` bloğundadır.

### Kurum arayüzü

```
kurum_karari_ara(kurum="epdk", query="lisanssız üretim", market="elektrik")
kurum_karari_ara(kurum="rekabet", query="enerji", decision_type="birlesme_devralma")
kurum_karari_ara(kurum="bddk", query="faaliyet izni", year=2026)
kurum_karari_ara(kurum="bddk", tur="genelge", query="2025/1")   # RG'de yayımlanmayan BDDK belgesi: genelge, rehber, hesap_plani, taslak, mulga
kurum_karari_ara(kurum="sigorta_tahkim", query="kasko", issue=66)
kurum_karari_ara(kurum="spk", year=2026)  →  spk_bulten_icinde_ara(bulten="2026/27", query="halka arz")
kurum_karari_getir(kurum="epdk", id="https://www.epdk.gov.tr/Detay/DownloadDocument?id=…")
```

Kuruma özel filtreler `kurum_listesi` ile görülür; `params={…}` ile geçilir.


### Mevzuatın güncelliği ve kaynak sırası (T063)

Okuma sırası: metin Bedesten'den gelir. `mevzuat_getir` ve `mevzuat_madde_getir` metne işlenmiş son değişikliği
ek istek olmadan verir (`last_applied_change`, metnin sonundaki değişiklik tablosundan; tablo yoksa "okunamadı").
Son değişiklik 180 günden yakınsa sonuçta `guncellik_onerisi` çıkar.

```
mevzuat_guncellik(number="2942")            →  adaylar: RG'de yayımlanmış, metne henüz işlenmemiş olabilecek değişiklikler
mevzuat_guncellik(number="2942", rg_date_from="2026-10-03")   ←  önceki çağrının devam alanı
```

Güncellik denetimi yalnız sonuca bağlanan cevapta (görüş, dilekçe, "güncel mi" sorusu) çağrılır: Bedesten'de kanunu
numarasıyla anan yeni kayıtlar, RG'de yayımlanmış AYM kararları (hüküm bölümünden iptal ya da ret, ertelenmiş
iptalin tarihi) ve Bedesten'in kapsam sınırından sonraki RG fihristi. Okunamayan gün ya da kaynak varsa sonuç
"değişiklik yok" demez. Kaynaklar çelişirse önce RG, sonra Bedesten. `mevzuat_ara` boş dönerse
sonraki adımı söyler: Resmî Gazete, teyit için mevzuat.gov.tr bağlantısı; uyarı TR, AZ ve EN (`uyari_diller`).
KAYSİS adımı yok: kaysis.gov.tr 06.12.2026'dan beri DETSİS'e yönleniyor (ayrıntı `docs/SOURCES.md`).

Her dış kaynak ana bilgisayar başına tek bir sınırdan geçer (`sinir.py`): istekler arası en az 2 sn (Bedesten
3,5 sn ve ayrıca 10 dakikada en çok 40 istek, aşağıda "Bedesten request budget"), aynı anda tek istek, günlük üst sınır, 429 ve 503'te Retry-After, art arda 3 hatada 5 dk durma. Sınır
dolunca araç `UPSTREAM_RATE_LIMIT` ve UYARI satırı döner. Tablo ve gerekçeler: [docs/SOURCES.md](docs/SOURCES.md).
Zamanlanmış taramada (`ek_tarama.py`) her kaynak art arda 3 hatada durur ve UYARI satırını yazar; kaynak başına
900 sn, bütün plan için 100 dk bütçe vardır ve her kaynağın süresi ile istek sayısı yazılır. İBK dizini T099 ile
taramadan çıktı; İBK kararları `resmi_gazete_tara(tur="ibk")` ile Resmî Gazete'den canlı okunur.

### Normlar hiyerarşisi: kademe ve dayanak (T064)

`mevzuat_ara`, `mevzuat_getir`, `mevzuat_madde_getir` (künye bloğu `law`), `mevzuat_icindekiler` ve Resmî Gazete
araçları (`resmi_gazete_fihrist`, `resmi_gazete_tara`, `resmi_gazete_getir`) her mevzuat kaydına `kademe` ve
`kademe_sira` yazar:

| Sıra | `kademe` | Kapsam | Anayasa |
| ---: | --- | --- | --- |
| 1 | Anayasa | Anayasa (Bedesten'de KANUN türünde, 2709) | m. 11 |
| 2 | milletlerarası andlaşma | usulüne göre yürürlüğe konulmuş andlaşma (kanun hükmünde) | m. 90/5 |
| 3 | kanun | kanun, KHK, olağanüstü hal CBK'sı | m. 119 |
| 4 | olağan CBK | Cumhurbaşkanlığı kararnamesi | m. 104/17 |
| 5 | tüzük | 2017 öncesi tüzükler (yeni tüzük çıkmaz) | m. 115 (mülga) |
| 6 | yönetmelik | Cumhurbaşkanlığı, kurum ve üniversite yönetmeliği | m. 124 |
| 7 | adsız düzenleyici işlem | tebliğ, genelge, yönerge, Cumhurbaşkanı kararı | |
| 8 | birel işlem | atama kararları | |
| | belirsiz | resmî kaynak kademeyi söylemiyor (KB uyarısı) | |

Kademe tahmin edilmez: Bedesten tür alanı, kaydın resmî adı ya da RG fihristinin bölüm başlığı okunur
(`kademe_kaynagi`). Kaynaklar çelişirse önce RG, sonra Bedesten (`kademe_celiskisi`). Yargı ve İlân Bölümü
kalemleri mevzuat kaydı değildir, kademe almaz. Olağan CBK'nın `kademe_notu` Anayasa m. 104/17'nin iki kuralını,
tüzüğün notu m. 115'in mülga olduğunu taşır. Andlaşmada `temel_hak_niteligi` yalnız resmî künyesiyle listelenmiş
andlaşmalardan gelir: 19 kayıt (28.12.2026'da açıldı), künyesi onay kanunu ve Resmî Gazete'den. AİHS'in 1954'teki
adı ("İnsan Haklarını ve Ana Hürriyetleri Koruma Sözleşmesi") ve bugünkü adı tutar; listede olmayan protokol ya da
benzer adlı andlaşma tutmaz ve "temel hak niteliği: belirsiz" (TH) döner.

Alt kademedeki kayıtta (olağan CBK, tüzük, yönetmelik, düzenleyici ve birel işlem) `dayanak` kaydın kendi metninden
okunur: önce "Dayanak" başlıklı madde, sonra künyedeki "Dayandığı Kanun" satırı (tüzük), sonra "... dayanılarak
hazırlanmıştır" ya da "... gereğince karar verilmiştir" cümlesi; `dayanak_normlar` yalnız dayanak ifadesine
("dayanılarak", "uyarınca", "gereğince") bağlanan üst normlardır, tek ve iki haneli CBK numaraları dahil ("657 sayılı
Kanuna tabi personel için 5018 sayılı Kanunun 60 ıncı maddesine dayanılarak": yalnız 5018).
Okunamazsa `dayanak` boş, `dayanak_notu` "dayanak okunamadı" ve DO uyarısı. `mevzuat_madde_getir` dayanağı ek istek
açmadan okur (istenen maddeler, önbellekteki tam metin ya da Dayanak düğümü); okuyamazsa hangi maddeyle okunacağını
yazar. Liste yanıtlarında üç dilli kademe adları ve notlar yanıtın başında bir kez durur (`kademe_sozlugu`,
`kademe_notlari`); aynı kademedeki kayıtlardan en yeni RG tarihlisi `sonraki_hukum` taşır. Uyarılar (KB, YD, TH, DO,
AS, LG, AK, IP, IE, IT, IA, BB) TR, AZ ve EN; metinleri `sources/normlar.py` ve `hukuk_arastirma_rehberi` yanıtında
(`normlar_uyarilari`).

### İçtihadın bağlayıcılığı ve AYM iptali (T064)

İçtihat araçları (`ictihat_ara`, `ictihat_getir`, `ictihat_semantik_ara`, önbellek araması), `aym_ara`, `aym_getir`,
`uyusmazlik_ara`, `uyusmazlik_getir` ve Resmî Gazete Yargı Bölümü kalemleri her karara `baglayicilik` yazar:

| `baglayicilik` | Ne zaman | Dayanak |
| --- | --- | --- |
| bağlayıcı | AYM kararı | Anayasa m. 153/6 |
| bağlayıcı | Yargıtay içtihadı birleştirme kararı | 2797 sayılı Kanun m. 45/5 |
| bağlayıcı | Danıştay içtihadı birleştirme kararı | 2575 sayılı Kanun m. 40/4 |
| bağlayıcı | Uyuşmazlık Mahkemesi kararı, verildiği uyuşmazlıkta; not (TR, AZ, EN): benzer başka işlerde yol gösterici (`normlar.UYUSMAZLIK_BAGLAYICILIGI` tek yer) | 2247 sayılı Kanun m. 28/2 ve m. 29; Anayasa m. 158/1 |
| yol gösterici | öteki daire ve kurul kararları | |
| belirsiz | kaynak alanı söylemiyor (BB); Yargıtay Büyük Genel Kurulu (İBK dışında da karar verir) | |

Bağlayıcılık Bedesten mahkeme ve daire alanından, karar metninin ilk satırından, Resmî Gazete bölüm ve fihrist
başlığından okunur (`baglayicilik_kaynagi`; listede bütün satırlarda aynıysa yanıtın başında bir kez); dayanak
maddenin metni `baglayicilik_dayanagi`'ndadır (28.12.2026'da canlı çekildi; listede yalnız atfedilenler,
`baglayicilik_dayanaklari`). Mahkeme metnin başında önce geçen kurul adından değil, kararı veren kuruldan okunur;
ayrılamıyorsa belirsiz. AYM kararında kaynak sonucu veriyorsa (norm denetiminde "Esas - Ret", bireysel başvuruda
"Esas (İhlal)") `karar_sonucu` alanı, vermiyorsa ret ve bireysel başvuru kararlarının etkisinin ayrıca
değerlendirileceği notu. Resmî Gazete fihristindeki İBK kaleminde sonuç başlıktan bilinmez: kararın içtihadı
birleştirmeye yer olmadığı kararı olabileceği, metinden teyit edilmesi notu. Bağlayıcı karar kısaltılmış, eşikle süzülmüş ya da anlamca daraltılmış listeden düşmez
(`baglayici_korundu`): `ictihat_semantik_ara` onu önce okur ve sıralamadan sonra korur, önbellek araması sınırın
altında kalanı ekler, Resmî Gazete konu süzgeci eşiğin altında kalanı tutar.

`mevzuat_madde_getir` maddenin dipnotundaki AYM iptalini `iptal` alanında verir (künye, dipnot, durum,
`hukum_bugun_yururlukte`: iptal edilen kısım bugün yürürlükte mi). İptal yalnız gerçekleşmiş iptal ifadesinden okunur
("iptal edilmiştir", "iptal edilmiş olup", "iptaline karar verilmiştir", "(İptal: ...)"); "iptal edilmesi talebi
reddedilmiştir" gibi talep ve ret iptal değildir, künyeli karar anılıp iptal açıkça yazmıyorsa IA uyarısı. İptal
yürürlüğe girdiyse iptal edilen kısım yürürlükte değildir (IP); ertelenmiş iptalde tarih dipnottan ya da RG tarihi
ve süreden okunur ve "iptal edildi, yürürlükten kalkacağı tarih X" yazılır (IE). Belirsizde temkinli taraf: dipnotta
"yürürlüğe gir" ya da "ertelen" geçip tarih kesin okunamıyorsa, ya da karar son 13 ayda verilmiş ve erteleme bilgisi
yoksa IT; tarih uydurulmaz. `mevzuat_guncellik` AYM adayında aynı satır `iptal_durumu`'ndadır; orada
`yururluk.iptal_bugun_yururlukte` iptalin kendisi içindir (eski adı `bugun_yururlukte` aynı değerle durur).

### Mevzuatta konu taraması — `mevzuat_ara(konu=…)`

```
mevzuat_ara(types=["KANUN"], rg_date_from="2024-09-01", konu="icra", max_pages=3)
mevzuat_ara(types=["TEBLIGLER"], rg_date_from="2026-06-01", konu="vergi")
```

Sorgu kelimesi gerekmez: Bedesten tür ve/veya RG tarih aralığıyla listeler, `konu` bu listeyi yerel
olarak eler. Asıl kazanç **torba kanunlar**dır. 7531 sayılı Kanun İcra ve İflas Kanununu ve HMK'yı
değiştirir; adı "Bazı Kanunlarda Değişiklik Yapılmasına Dair Kanun"dur. Başlık eşiği geçemezse
değiştirilen kanun adları metnin ilk sayfasından okunur ve onlar skorlanır. Adları okunamayan torba
kanun (çağrı başına en çok 5 metin açılır) **elenmez**; `konu_kaynak: "belirsiz"` ile döner.

Resmî Gazete'deki duyarlılık buraya kopyalanmadı, ayrıca ölçüldü (187 başlık, 6 tür):

| dilim | ne ölçer | sonuç |
|---|---|---|
| eğitimde görülmüş 127 başlık | yalnız Bedesten biçimine aktarım | 26/26 pozitif, 3 yanlış pozitif |
| görülmemiş 60 başlık | genelleme | vergi 4/4 · icra 2/2 · **enerji 0/3** · 2 yanlış pozitif |
| aynı, torba geçişi kapalı | başlığın tek başına yettiği yer | vergi 3/4 · icra 1/2 |

Enerjideki üç kaçağın ikisi RG altın kümesinin bilinen tuzağıdır (katı yakıt, aydınlatma gideri),
biri yenidir (Rüzgâr Gücü İzleme ve Tahmin Merkezine Bağlantı Yönetmeliği). Kural eklenerek
kapatılmadı: sınav kümesine bakarak kural yazmak sınavı anlamsızlaştırır. **Enerji taramasında
`konu`'ya güvenmeyin; `query` ile birlikte kullanın.** Pozitif sayısı azdır; yüzde değil sayı okuyun.

Sayfa başı en çok 20 kayıt gelir (Bedesten sınırı; 20'den büyüğü HTTP 400 döndürür).

### Şirket kimliği (`sirket_ara`, T089)

```
sirket_ara(unvan="aselsan elektronik", il="Ankara")
sirket_ara(mersis_no="0086004225000018")
```

Türkiye Ticaret Sicili Gazetesi (TTSG) Resmî Gazete değildir; sicil ilanı `resmi_gazete_*` araçlarıyla aranmaz.
TTSG ilan araması 01.12.2026'dan beri e-Devlet ya da e-imza girişi, MERSİS firma sorgusu MERSİS girişi, İTO Bilgi
Bankası reCAPTCHA ister; bu araç bunların hiçbirini aşmaz ve açmaz. Açık olanı okur:

- **Kimlik (GLEIF).** `api.gleif.org` LEI kaydı: tam unvan, LEI, sicil otoritesi MERSİS (`RA000560`) ise MERSİS
  numarası, yasal ve merkez adresi, şirket ve LEI durumu, son güncelleme. Unvan Türkçe büyük harfle aranır; sonuç
  yoksa Türkçe harfsiz bir kez daha. LEI kaydı devlet sicil kaydı değildir; `etiket` alanı bunu üç dilde söyler.
- **Resmî sorgu bağlantıları.** TTSG İlan Görüntüleme ve Unvan Sorgulama, MERSİS, MERSİS belge doğrulama, İTO Bilgi
  Bankası ve İZTO üye sorgusu; her biri giriş ya da CAPTCHA gerekip gerekmediğini söyler. `sayfaya_yazilacak`
  avukatın o sayfalara yazacağı unvanı ve MERSİS numarasını verir.
- **Yerel köprü.** Giriş arkasındaki sayfayı avukat kendi açar; arthur-uyap'taki `tr_ticaret_sicili_sayfa_oku` ve
  `tr_ticaret_sicili_pdf_oku` yalnız onun açtığını okur (`yerel_kopru`).

Yetkili ve ortak adı getirilmez (GLEIF taşımaz). İstekler `sinir.py`'den geçer: `gleif.org` için 2 sn
aralık, günde 1000. Ankara Ticaret Odası üye sorgusu 16.12.2026'da kaldırıldı. Kaynak erişilemezse boş liste değil `unavailable` ve UYARI
satırı döner.

## Yerel indeks ve semantik arama

Canlı kaynaklar indeks olmadan da çalışır. `semantik_ara` için:

```bash
python crawl.py --source kvkk,bddk,btk,rekabet,epdk,spk,sigorta_tahkim --embed
python crawl.py --source sigorta_tahkim --issues 1-66 --embed      # 16 yıl hakem kararı
python crawl.py --source spk --years 2023,2024,2025,2026 --embed
python crawl.py --source bddk,rekabet --fetch-text --embed         # karar PDF metinleri (yavaş)
```

Gömme ucu ortam değişkenleriyle seçilir; hiçbiri yoksa `127.0.0.1:11434` (Ollama, `bge-m3`) denenir:

| Değişken | Örnek |
|---|---|
| `EMBEDDINGS_URL` | `https://api.voyageai.com/v1/embeddings` |
| `EMBEDDINGS_MODEL` | `voyage-4-lite` (çok dilli, 1024) |
| `EMBEDDINGS_API_KEY` | Voyage / OpenAI anahtarı |

Vektör yoksa `semantik_ara` yine cevap verir ve `retrieval.semantic: "off"` der; anahtar kelime
eşleşmesini kavramsal eşleşme gibi sunmaz.

### Learning cache of court decisions (T113, A188)

Bedesten searches by keyword and its result rows carry no text, so every decision read costs a request at the
shared 3.5 s bucket. `ictihat_onbellek.py` keeps each decision that `ictihat_getir` or `ictihat_semantik_ara` reads
(full text, citation, ids) and its vector in `ictihat_onbellek.db`, a SQLite file next to the index:

* a decision read once is served from the cache (`onbellek: true`); it is never fetched again, and its vector is
  reused, so a repeated shortlist costs only its searches and the question's embedding;
* `semantik_ara(query, kaynak="ictihat_onbellek")` searches every decision read so far with the hybrid rule. Every
  answer carries `kapsam_uyarisi` and `uyari_diller` (TR, AZ, EN): only decisions read before, so a missing
  decision is never read as "no case law";
* `ictihat_semantik_ara` takes up to three court language phrasings (`initial_keyword` and `ifadeler`) and searches
  them one after another inside the Bedesten bucket; new fetches stop once `max_docs` decisions are read (cached
  ones count), so a repeated question costs only its searches;
* the citation of a decision comes from the search rows seen (`kunye` table), never from inference; a decision read
  before its row was seen gets its citation when the row appears;
* embedding tokens are taken from the provider's `usage` field, logged per call on stderr
  (`ictihat_onbellek: gomme ...`), returned in `gomme` and summed in `status.ictihat_onbellek.gomme_token_toplam`.

No bulk download, no new upstream. `ICTIHAT_ONBELLEK_PATH` moves the file (`off` switches the
cache off). The file is git ignored. On Fly the cache survives a restart or deploy only when that path is on a
mounted volume; each machine keeps its own cache.

### Bedesten request budget (T113 step 2b)

Measured on 13 and 14 December 2026, Bedesten answers HTTP 429 after about 40 to 45 requests in 10 minutes from one
IP, even at a 3.6 s gap; at a 15 s gap 706 requests had no error. The 3.5 s spacing alone keeps a burst safe but not
a long session, so the shared Bedesten bucket (`bedesten_ictihat.BUCKET`, ictihat and mevzuat) also keeps a rolling
window:

* every request that leaves (a retry too) takes a slot; by default 35 per 600 s per process. Bedesten counts per IP
  and each Fly machine leaves from its own egress IP (measured 17.12.2026), so each machine keeps its own window under
  the measured 40. `BEDESTEN_PENCERE_ISTEK` and `BEDESTEN_PENCERE_S` change it; `BEDESTEN_PENCERE_ISTEK=0` switches the
  window off;
* the window is shared among sessions (the gateway gives every client a random `Mcp-Session-Id`, kept in memory
  only): a session past `BEDESTEN_OTURUM_ISTEK` (15) requests goes on only while more than `BEDESTEN_ORTAK_PAY` (10)
  slots are free for the others, so a lone lawyer on a quiet machine is not held to 15 and a busy one cannot take
  every slot. A client without a session id is not held to the share;
* the same search is answered from memory (`ARAMA_ONBELLEGI`) for 24 hours (1 hour when sorted newest first),
  under a key salted with a secret drawn at start, so the search text is never stored. When the budget is full an
  older answer to the same search (up to 7 days) is given with its coarse age and a warning in TR, AZ and EN
  (`bayat_uyari_diller`) instead of nothing;
* a full window whose next slot opens within `BEDESTEN_KISA_BEKLEME_S` (45 s) is waited for, once per call;
  otherwise the call returns at once with `error_code: RATE_LIMITED`, `unavailable: true`,
  `kaynak_butcesi: "dolu"`, `yeniden_saat` (HH:MM, Istanbul time), `retry_after_s`, the message in TR, AZ and EN
  (`hata_diller`) and the UYARI line (`uyari_diller`). Never an empty result list;
* a 429 from Bedesten stops (A140): one request, no retry, and the budget stays closed until both the server's
  Retry-After (uncapped) and the oldest slot of the window have passed;
* decisions in the learning cache still answer while the budget is full (`ictihat_getir`, cached candidates of
  `ictihat_semantik_ara`, `semantik_ara(kaynak="ictihat_onbellek")`); a refused fetch is not counted in
  `bedesten_istek`, and the answer says why in `butce_notu`;
* the remaining budget is in `status.rate_limits.bedesten_butce` and next to `bedesten_istek` in search answers
  (`bedesten_butce`: `kalan`, `kullanilan`, `pencere_istek`, `pencere_s`, and when full `yeniden_saat`).

## Durum (2026-09-06)

| Kaynak | Durum |
|---|---|
| Bedesten içtihat + mevzuat (madde ağacı, gerekçe), AYM, Uyuşmazlık, RG, Rekabet, EPDK, SPK, BDDK, KVKK, BTK, GİB, Sigorta Tahkim | ✅ canlı uçta arama + getirme doğrulandı (2026-09-06) |
| TİHEK, TBB Disiplin Kurulu, RTÜK, Sayıştay Temyiz Kurulu (canlı), Reklam Kurulu (yerel indeks) | ✅ 05.12.2026'da eklendi; Türkiye'den ve yurt dışından birer yoklama, ayrıntı `docs/SOURCES.md` |
| TÜRKPATENT, İSTAÇ | ❌ **kaldırıldı**: resmi uçları güvenilir cevap vermiyor (reCAPTCHA, istac.org.tr DNS). Çalışıyormuş gibi gösterilmez; ayrıntı `docs/SOURCES.md` |
| KİK (Kamu İhale Kurumu), EPDK lisans sicili, İBK dizini, 10 yalnız bağlantı spor kurumu | ❌ 09.12.2026'da T099 ile kalktı: karar metni getirmiyorlardı. Eski masadan gelen anahtar üç dilde "Arthur bu kaynağı okumuyor" cevabı alır; KİK düzenleyici kararları `resmi_gazete_tara(query="Kamu İhale Kurulu")`, İBK kararları `resmi_gazete_tara(tur="ibk")` ile; ayrıntı `docs/SOURCES.md` |
| YSK, Kamu Görevlileri Etik Kurulu, HSK, AİHM Türkçe çevirileri (canlı + yerel indeks), TBMM (canlı) | ✅ 06.12.2026'da eklendi; Türkiye'den ve yurt dışından yoklama, TBMM sonuçlarında yürürlük yalnız Resmî Gazete'den; ayrıntı `docs/SOURCES.md` |
| Kamu Denetçiliği Kurumu | ❌ eklenmedi: 05.12.2026'da yurt dışından zaman aşımı |

Ayrıntı ve endpoint'ler: [docs/SOURCES.md](docs/SOURCES.md).

## Dağıtım

**Üretim yolu: arthurlegal-mcp aggregator'ı.** Bu repo, `beerbottle90/arthurlegal-mcp`
içinde `tr_` önekiyle bir backend olarak yüklenir (`server.py` modül düzeyinde `TOOLS`
verir; aggregator `status`'u kendi durumuna katlar). Tek uç: `https://arthurlegal-mcp.fly.dev/mcp`
→ `tr_ictihat_ara`, `tr_kurum_karari_ara`, `tr_semantik_ara` … TR indeksi belgeleriyle imaja gömülür;
vektörler (voyage-4-lite) açılışta ağ geçidinin `start.sh`'ı tarafından Fly'daki anahtarla hesaplanır; bitene kadar
`tr_semantik_ara` `semantic: off` döner.

Tek başına: `Dockerfile` + `fly.toml` (Fly.io, `fra`). İndeks imaja gömülür; açılan konteyner
asla crawl yapmaz. `flyctl secrets set EMBEDDINGS_API_KEY=…` semantik kanalı açar.

## Test

```bash
PYTHONIOENCODING=utf-8 python tests/test_offline.py     # ağ yok, 56 test
```

## Lisans

MIT. Üçüncü taraf bileşenler ve veri kaynakları için [ATTRIBUTION.md](ATTRIBUTION.md).
Çıktılar hukuki tavsiye değildir; her atıf birincil kaynaktan teyit edilmelidir.
