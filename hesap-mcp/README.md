# hesap-mcp: hesap kartları

Türk avukatları için hesap kartları: avukatlık asgari ücreti, yargı harcı ve gider avansı, faiz dökümü (kanuni
faiz, ticari işlerde temerrüt faizi, sabit oran), kıdem ve ihbar tazminatı, icra kapak hesabı ve Serbest Meslek
Makbuzu (e-SMM). Hesabı model değil kod yapar. Her kalem dayanağını ve Resmî Gazete kaynağını taşır; her sonuç
verinin tazeliğini de söyler.

| Araç (birleştiricide) | Ne yapar |
|---|---|
| `hesap_kalemleri` | İşlem menüsü ve her işlemin istediği girdiler |
| `hesap_vekalet_ucreti` | Avukatlık Asgari Ücret Tarifesi'ne göre asgari ücret |
| `hesap_yargi_harci` | 492 sayılı Kanun (1) sayılı tarife ve HMK gider avansı tarifesine göre harç |
| `hesap_faiz` | 3095 sayılı Kanuna göre faiz dökümü: dönem dönem, gün sayılı, her dönemin oranı ve RG kaynağıyla |
| `hesap_iscilik_alacagi` | Kıdem (1475 m. 14, tavanlı) ve ihbar (4857 m. 17) tazminatı, brüt |
| `hesap_icra_kapak` | İcra kapak hesabı: TBK m. 100 kısmi ödeme mahsubu, 3095 faiz, AAÜT m. 11, 492 harçları, 2548 cezaevi harcı, İcra Dairesi ve Haricen Anlaşma (492 m. 23) |
| `hesap_esmm` | Serbest Meslek Makbuzu (e-SMM): brütten, netten, KDV dahilden; GVK m. 94 stopaj, KDV ve danışmanlık KDV tevkifatı |

## Veri

`veri/tarife_2026.json` (`surum: "2027-01"`). Kodda tarife tutarı ya da oranı yoktur; tutar, oran, eşik ve çarpanlar
bu dosyadadır. Her satır kaynağın metninden alıntı taşır.

| Kaynak | Künye |
|---|---|
| Avukatlık Asgari Ücret Tarifesi | RG 03.11.2026, S. 33419 |
| Harçlar Kanunu Genel Tebliği (Seri No: 100) eki | RG 31.12.2026, S. 33477 (5. Mükerrer), yürürlük 01.01.2027 (31.12.2026'ya kadar Seri No: 98) |
| HMK Gider Avansı Tarifesi | RG 26.12.2026, S. 33472 (01.01.2027'den itibaren; 31.12.2026'ya kadar RG 28.10.2025, S. 33061) |
| Kanuni faiz | BKK 2005/9831 (RG 30.12.2005, S. 26039; %9), CB Kararı 8485 (RG 21.05.2024, S. 32552; %24), 7589 s. K. m. 10 (RG 31.07.2026, S. 33326; reeskont oranının %80'i) |
| TCMB reeskont ve avans oranları | 33 tebliğ, 20.12.2005 ile 17.12.2026 arası; her biri kendi RG künyesi ve SHA-256'sıyla (`faiz.tcmb`) |
| Kıdem tazminatı tavanı | ÇSGB tablosu (Resmî Gazete'de yayımlanmaz), 01.01.2016 ile 31.12.2026 arası, 22 dönem |
| İcra kapak kanun hükümleri | 492 s.K. m. 23 ve m. 29, 2548 s.K. m. 1 (%2 cezaevi harcı, borçluya yükletilemez), 6098 s. TBK m. 100 |
| Serbest Meslek Makbuzu (e-SMM) oranları | GVK m. 94 ve BKK 2009/14592 (RG 03.02.2009, S. 27130; %20 stopaj), 3065 s.K., CB Kararı 7346 (%20/%10 KDV), CB Kararı 1594 (%10 indirimli avukatlık KDV), KDV GUT I/C-2.1.3.2.2 ve Seri No: 50 (9/10 danışmanlık KDV tevkifatı), VUK Tebliği Sıra No: 602 (RG 31.12.2026, S. 33477, 5. Mükerrer; 2027 fatura ve tevkifat alt sınırı 15.000 TL) |

Faiz kuralı kodda, oranlar veride: kanuni faiz ve ticari temerrüt faizi önceki yılın 31 Aralık günü uygulanan TCMB
oranına bağlıdır; 30 Haziran'daki oran beş puan ya da daha çok farklıysa yılın ikinci yarısında o oran geçerlidir
(3095 m. 1 ve m. 2/2). Bu yüzden iki tarih dışındaki oran değişiklikleri hesabı etkilemez, ama tamlık için 33 tebliğin
hepsi kayıtlıdır. Kanuni ve ticari faiz 01.01.2006 ile 30.06.2027 arası için hesaplanır; 2027 ikinci yarısı 30.06.2027
tarihindeki TCMB oranına bağlıdır.

Metinden açıkça çıkmayan kurallar hesaba girmez. Toplamın dışında `ayrica` ya da `teyit_edin`
olarak görünürler; listesi verideki `dogrulanamayanlar` alanında.

Yeni yıl tarifesi gelince yalnız veri ve testlerdeki sabit tutarlar güncellenir.

## Tazelik: Resmî Gazete nöbetçisi

Kayıtlı tarife sessizce eskiyebilir. Her hesap sonucu bu yüzden `tazelik` taşır (`tazelik.py`):

| Durum | Ne zaman | Sonuç |
|---|---|---|
| `guncel` | Fihrist tarandı, kartı etkileyebilecek bilinmeyen yayım yok | Toplam verilir |
| `yeni_duzenleme` | Desene uyan ve `izlenen.bilinen`de olmayan yayım var | Başta UYARI satırı; `toplam_tl` null, tutarlar `teyit_bekleyen_tutarlar`da |
| `kontrol_edilemedi` | Resmî Gazete'ye ulaşılamadı ya da tarama tamamlanmadı | Başta UYARI satırı; toplam "teyit edilmedi" diye işaretli |

- **Ne zaman taranır:** bir hesap aracı çağrılınca, son başarılı tarama 24 saatten eskiyse ya da bugünkü sayı henüz
  taranmadıysa. Aralık: verinin derlendiği gün ile 7 gün öncesinin geç olanından bugüne; o günlerin mükerrer
  sayıları dahil. Bitmiş ve taranmış günler yeniden istenmez.
- **Nezaket:** yalnız `https://www.resmigazete.gov.tr`; istekler arası en az 1 sn; süreç başına günde en çok 20
  istek; aynı anda tek tarama; başarısız denemeden sonra 30 dk beklenir. Hesap girdileri hiçbir yere gönderilmez.
- **Desenler ve bilinen yayımlar:** `veri/tarife_2026.json` → `izlenen`. Hangi kartın hangi yayımdan etkilendiği
  (`kartlar`) orada: yeni bir AAÜT vekâlet ve icra kapak kartlarını, harç tebliği harç ve icra kapak kartlarını,
  TCMB reeskont/avans tebliği ya da kanuni faiz kararı faiz ve icra kapak kartlarını, KDV ve GVK stopaj
  düzenlemeleri e-SMM kartını, İş Kanunu değişikliği ya da Kamu Görevlileri Hakem Kurulu kararı işçilik kartını
  kilitler (VUK m. 232 tevkifat alt sınırı yıl sonu takvim kilidiyle izlenir).
- **Geçerlilik tarihi (takvim kilidi):** `izlenen.gecerlilik`. Kıdem tavanı Resmî Gazete'de yayımlanmaz (Hazine ve
  Maliye Bakanlığı genelgesi), yeni dönem faiz oranı 30 Haziran ve 31 Aralık TCMB oranına bağlıdır, VUK m. 232
  tevkifat sınırı yıl sonunda yenilenir. İlgili kartlar geçerlilik tarihinden sonra yeni dönem verisi işlenene kadar
  kesin toplam vermez; GitHub nöbetçisi aynı gün bir kez issue açar.
- **Günlük GitHub nöbetçisi:** `.github/workflows/tarife-nobetcisi.yml` her gün 06.00 UTC'de son 3 günü aynı kodla
  tarar ve bilinmeyen her yayım için bir kez issue açar (`nobetci.py`). Üç farklı günde üst üste erişemezse ayrıca
  issue açar; kırmızıya düşmez, master'a commit atmaz.
- **Yeni yayım veriye işlenince:** tutarlar resmî ekten ikinci okumayla güncellenir, yayım `izlenen.bilinen`e eklenir.
- **Sınırlar:** torba kanunlar başlıktan yakalanamaz; süreç yeniden başlarsa yalnız son 7 gün yeniden taranır.
- `HESAP_RG_NOBETCI=kapali` ağı kapatır; kartlar `kontrol_edilemedi` döner.

## Çalıştırma

    python server.py                                 # stdio
    python server.py --transport http --port 8070    # HTTP
    python -m unittest discover -s tests             # testler (ağsız)
    python tazelik.py --gun 3                        # son 3 günün fihristini tara (canlı)

Süre (son gün) hesabı bu sunucuda yok.
