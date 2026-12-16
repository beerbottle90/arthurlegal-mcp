# Olay müdahalesi

Bir güvenlik açığı bildirildiğinde ya da canlıda bir araç kötüye kullanıldığında izlenecek adımlar. Amaç önce etkiyi
durdurmak, sonra düzeltmek, sonra kullanıcıya doğru ve zamanında bilgi vermek.

## 1. Bildirim

Bildirim şu yollardan gelir:

- `SECURITY.md`'deki iki adres (ertug@datsproject.io, ec.esracil@gmail.com),
- canlı denetimin açtığı issue (`.github/workflows/fly-dagitim.yml`),
- kullanıcı ya da kurum yazısı,
- kendi ölçümümüz (saldırı seti, fuzzing).

Bildirimi alan kişi ilk saat içinde ikinci kişiye haber verir ve kısa bir kayıt açar: ne bulundu, ne zaman, kim
bildirdi, hangi araç ya da dosya. Herkese açık issue açılmaz.

## 2. Önem derecesi

Dereceler `.oss-scanner/threat_model.md`'deki tanımlarla verilir:

| Derece | Örnek | İlk müdahale |
|---|---|---|
| Kritik | sunucuda kod çalıştırma, gizli değer okuma, bir kullanıcının başkasının sorgusunu ya da masasını görmesi | hemen: ilgili aracı ya da bütün araçları kapat |
| Yüksek | başka bir hosta istek (SSRF), yerel dosya okuma, tek istekle servisi düşürme, masaya betik sokma | aynı gün: aracı kapat ya da düzeltmeyi yayımla |
| Orta | `PRIVACY.md`'nin söylediğinden fazla kayıt, paylaşılan bütçenin tek kişi tarafından tüketilmesi | sıradaki sürümde |
| Düşük | `status` çıktısında fazla bilgi, sürüm sabitleme | planlı |

## 3. Etkiyi durdurma: aracı kapatma

Bir aracı kapatmak yeni bir sürüm gerektirmez. Kapalı araç listede kalır ve her çağrıya "operatör tarafından
kapatıldı, kullanıcıya söyleyin, yinelemeyin" hatası döner (`mcpcore.KAPALI_ARACLAR_ORTAMI`).

    flyctl secrets set MCP_KAPALI_ARACLAR="tkgm_parsel_sorgula" -a arthurlegal-mcp   # tek araç
    flyctl secrets set MCP_KAPALI_ARACLAR="tkgm_*" -a arthurlegal-mcp                # bir aile
    flyctl secrets set MCP_KAPALI_ARACLAR="tkgm_*,tr_semantik_ara" -a arthurlegal-mcp
    flyctl secrets set MCP_KAPALI_ARACLAR="*" -a arthurlegal-mcp                     # bütün araçlar

Fly gizli değeri değişince makineleri yeniden başlatır; birkaç saniye sürer, imaj yeniden derlenmez. Ayarın
geçtiğini doğrulamak için kapalı aracı bir kez çağırın: yanıt "switched off by the operator" ile başlamalı.

Kapatmayı kaldırmak için:

    flyctl secrets unset MCP_KAPALI_ARACLAR -a arthurlegal-mcp

Bu düğme yalnız Fly'daki sunucuyu etkiler. Kullanıcının bilgisayarındaki kurulum (arthurlegal-yerel) kendi
güncelleme kanalıyla düzeltilir.

## 4. Geri alma

Dağıtım hattı canlı denetim başarısız olursa önceki imaja kendisi döner (`README.md`, "Automatic deploys"). Elle
geri almak için:

    python .github/dagitim/canli_denetim.py olc > once.json            # geri almadan önce: araç ve belge sayıları
    flyctl releases -a arthurlegal-mcp --image                         # önceki sürümlerin imaj etiketleri
    flyctl deploy -a arthurlegal-mcp --image registry.fly.io/arthurlegal-mcp:<önceki etiket>
    python .github/dagitim/canli_denetim.py saglik --once once.json    # üç uç cevap veriyor, araç sayısı düşmemiş

Geri alma bir düzeltme değildir: açığı getiren commit `master`'da durduğu sürece sıradaki otomatik dağıtım onu
yeniden yayımlar. Geri almadan sonra commit geri çevrilir ya da düzeltme birleştirilir.

## 5. Düzeltme

- Düzeltme normal bir PR'dır. Açığı gösteren test aynı PR'da gelir ve düzeltmeden önce kırmızı, sonra yeşildir.
- Araç tanımı değiştiyse parmak izi kaydı bir satırla yenilenir (`kalite/arac_parmak_izi.py --yaz --not "neden"`).
- Sürüm `docs/SURUM-KAPISI.md`'deki listeden geçer.
- Bildirim gizliyse PR açıklaması açığın nasıl kullanılacağını anlatmaz; ayrıntı düzeltme yayımlandıktan sonra yazılır.

## 6. Kullanıcıya bildirim

Kullanıcıya bildirim şu durumlarda yapılır:

- bir kullanıcının sorgusu, cevabı ya da masası başkasına açıldıysa (kritik),
- araç bir süre yanlış sonuç verdiyse ve bu sonuç bir dosyaya girmiş olabilirse,
- bir araç bir günden uzun kapalı kalacaksa.

Kişisel veri ihlali şüphesinde KVKK Kurulu'na ve ilgili kişilere bildirim kararı Esra'dadır. Kurul'un 2019/10
sayılı kararı bildirimi "en geç 72 saat" içinde ister; süre ihlalin öğrenildiği andan işler.

Şablon (kısa tutun; bilinmeyeni bilinmiyor diye yazın):

> **Konu:** Arthur: [araç ya da hizmet adı] hakkında bilgilendirme
>
> [Tarih] ile [tarih] arasında [araç adı] [ne oldu, tek cümle, teknik terimsiz].
> Bu durum [kimleri / hangi kullanımları] etkiledi. [Etkilenmediyseniz ne yapmanız gerekmiyor.]
>
> Yaptıklarımız: [aracı kapattık / düzelttik], [tarih saat] itibarıyla [araç] yeniden [çalışıyor / kapalı].
> Sizden istediğimiz: [varsa tek somut adım; yoksa "bir şey yapmanız gerekmiyor"].
>
> Sorunuz olursa bu adrese yazabilirsiniz: [adres].

## 7. Kapanış

- Kayda kapanış tarihi, kök neden ve düzeltmenin commit'i yazılır.
- Bulunmasından düzeltilmesine geçen süre kaydedilir (güvenlik paketinin başarı ölçütlerinden biri).
- Açık bir saldırı vakasına dönüştürülebiliyorsa saldırı setine eklenir.
