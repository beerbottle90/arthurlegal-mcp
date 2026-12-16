# Araç tanımı değişiklikleri

Modelin okuduğu araç tanımlarında (ad, başlık, açıklama, girdi şeması, işaretler, sunucu talimatı) her değişiklik
buraya bir satırla girer. Satırı elle yazmayın: `python kalite/arac_parmak_izi.py --yaz --not "neden"` hem
`docs/arac-parmak-izi.json`'ı yeniler hem bu satırı ekler. `tests/test_arac_parmak_izi.py`, tanımlar kayıttan
farklıysa ya da kayıttaki özet son satırda yoksa kırmızı olur.

Satır biçimi: tarih · yeni özetin ilk 16 hanesi · neden · hangi araç hangi uçta eklendi, çıktı ya da değişti.

- 2026-12-16 · `077106d74461c07b` · Araç tanımlarının ilk parmak izi · ilk kayıt (/mcp: 87, /directory/mcp: 57, /openai/mcp: 81 araç)
