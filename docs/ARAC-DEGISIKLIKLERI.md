# Araç tanımı değişiklikleri

Modelin okuduğu araç tanımlarında (ad, başlık, açıklama, girdi şeması, işaretler, sunucu talimatı) her değişiklik
buraya bir satırla girer. Satırı elle yazmayın: `python kalite/arac_parmak_izi.py --yaz --not "neden"` hem
`docs/arac-parmak-izi.json`'ı yeniler hem bu satırı ekler. `tests/test_arac_parmak_izi.py`, tanımlar kayıttan
farklıysa ya da kayıttaki özet son satırda yoksa kırmızı olur.

Tanımlar iki kipte ayrı kaydedilir: `http` canlı sunucunun kipi (Dockerfile `MCP_TRANSPORT=http`), `stdio` yerelde
çalıştırılan kip; uç adları `http:/mcp`, `stdio:/mcp` biçimindedir.

Satır biçimi: tarih · yeni özetin ilk 16 hanesi · neden · hangi araç hangi uçta eklendi, çıktı ya da değişti.

- 2026-12-16 · `27cd5ebeaabaafcc` · Araç tanımlarının ilk parmak izi (canlı http ve yerel stdio kipleri) · ilk kayıt (http:/mcp: 83, http:/directory/mcp: 57, http:/openai/mcp: 77, stdio:/mcp: 87, stdio:/directory/mcp: 57, stdio:/openai/mcp: 81 araç)
