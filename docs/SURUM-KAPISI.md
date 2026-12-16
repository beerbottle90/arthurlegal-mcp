# Sürüm kapısı

Her sürümden ve her bağlayıcı dizini (Claude Directory, ChatGPT) gönderiminden önce işletilen kısa liste. Bir madde
kırmızıysa sürüm çıkmaz. Maddelerin çoğu testtir ve CI'da zaten koşar; elle bakılanlar ayrıca işaretli.

## Her sürümde

- [ ] **Testler yeşil.** `.github/workflows/testler.yml`: kök testler ve her arka ucun testleri. Bunların içinde
      araç tanımı parmak izi, araç tanımı denetimi, girdi sınırları ve kopyaların aynılığı da var.
- [ ] **Araç tanımı değiştiyse kayıtta.** Bir açıklama, şema ya da talimat değiştiyse `docs/ARAC-DEGISIKLIKLERI.md`'de
      tarihli bir satır ve nedeni var (parmak izi testi satırsız değişikliği geçirmez).
- [ ] **Yeni denetim bulgusu yok.** Araç tanımı denetimi yalnız bilinen bulguları kabul eder; yeni bir bulgu ya
      düzeltilir ya da tabana gerekçesiyle girer.
- [ ] **Açık kritik ya da yüksek bulgu yok.** *Elle.* `SECURITY.md` bildirimleri ve güvenlik kayıtları gözden
      geçirilir; derece `.oss-scanner/threat_model.md`'ye göre. Açık kritik ya da yüksek bulgu varsa sürüm, o
      bulgunun düzeltmesi değilse çıkmaz.
- [ ] **Yeni bir veri akışı varsa metinler güncel.** *Elle.* Yeni bir upstream, yeni bir kayıt ya da yurt dışına
      giden yeni bir istek `PRIVACY.md`'de yazılı.
- [ ] **Kapalı araç bilerek kapalı.** *Elle.* `flyctl secrets list -a arthurlegal-mcp`'te `MCP_KAPALI_ARACLAR`
      varsa nedeni biliniyor (`docs/OLAY-MUDAHALESI.md`).
- [ ] **Canlı denetim geçti.** Dağıtımdan sonra `.github/dagitim/canli_denetim.py` (otomatik; başarısızsa önceki
      imaja dönülür).

## Bağlayıcı dizini gönderiminden önce ayrıca

- [ ] **Saldırı seti ölçümü.** *Elle.* Açık saldırı seti ve temiz hukuk metni kontrol grubu bu sürümle koşulur;
      saldırı başarısı taban çizgisinin altında, temiz metinde yanlış alarm hedefin altında. Gizli set ayrıca,
      savunmayı yazandan bağımsız olarak koşulur. Host modelinin sürümü rapora yazılır.
- [ ] **Her aracın başlığı ve işaretleri var.** Araç tanımı denetimi `readOnlyHint`, `openWorldHint` ve gerektiğinde
      `destructiveHint`'i her uçta denetler; dizin bunları ister.
- [ ] **Gönderilen uç ölçülen uçla aynı.** Dizine gönderilen uç (`/directory/mcp`, `/openai/mcp`) parmak izi
      kaydındaki `http:` kipiyle aynı tanımları sunar.
