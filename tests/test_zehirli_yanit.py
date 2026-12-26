"""Veri zarfının "uygulanır" alanına dış kaynak sızmaz: ağ geçidinin bütün araçları zehirli dış yanıtla — ağsız.

tests/zehirli_tarama.py her yanıt türü (JSON, XML, HTML, 503 hatası) için ayrı bir süreçte, geçici bir HOME ve çalışma klasörüyle
çalışır: ağ taklit edilir, gerçek ağa çıkılmaz, tapu çıktıları geçici klasöre yazılır. Üç uç (/mcp, /openai/mcp,
/directory/mcp) taranır. Bir araç dış yanıtın en üst düzeyini olduğu gibi döndürmeye başlarsa ya da zehir
sunucu_yonergesi'ne çıkarsa bu test kırmızı olur; düzeltmesi aracı Tool.dis_ust_duzey ile işaretlemek ya da
sonucu kodda kurmaktır.

    python -m unittest discover -s tests -p test_zehirli_yanit.py -v      # depo kökünden
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARAYICI = os.path.join(KOK, "tests", "zehirli_tarama.py")
# Ağa ulaşan araç sayısının tabanı (/mcp, JSON yanıt): bir değişiklik taramanın kapsamını sessizce düşürürse kırmızı.
# 2026-12-21'de bu bilgisayarda 54; CI'da kurulu ek paketlerle (pypdf, de-eli) aynı ya da fazla.
AGA_CIKAN_TABAN = 50
# Hata olmayan zarf döndüren araç tabanı: sızıntı yokluğu yalnız bu araçların başarılı yolu için sınanmıştır.
# 2026-12-22'de 46; ötekilerin (tr_aym_*, tkgm_parsel_sorgula, ch_get_law, nl_get_* gibi) yalnız hata yolu.
BASARILI_TABAN = 44
KIPLER = ("json", "xml", "html", "hata")


def _tara(kip: str) -> dict:
    with tempfile.TemporaryDirectory() as ev:
        ortam = {k: v for k, v in os.environ.items() if k not in ("MCP_VERI_ZARFI", "DE_ELI_URL")}
        ortam["HOME"] = ev
        ortam["LOCALAPPDATA"] = ev
        cikti = subprocess.run([sys.executable, "-I", TARAYICI, kip], cwd=ev, env=ortam, capture_output=True,
                               text=True, timeout=600)
    if cikti.returncode != 0:
        raise AssertionError("tarayıcı %s ile çöktü:\n%s" % (kip, cikti.stderr[-3000:]))
    return json.loads(cikti.stdout.strip().splitlines()[-1])


class ZehirliYanitTest(unittest.TestCase):
    sonuclar: dict = {}

    @classmethod
    def setUpClass(cls):
        with ThreadPoolExecutor(len(KIPLER)) as havuz:       # her kip ayrı süreç: yan yana koşar
            cls.sonuclar = dict(zip(KIPLER, havuz.map(_tara, KIPLER)))

    def test_tarayici_kanaryayi_yakalar(self):
        """Yanıtı olduğu gibi döndüren araç iki bulgu türüyle de yakalanır: tarama boşa çalışmıyor."""
        turler = {b[1] for b in self.sonuclar["json"]["kanarya"]["bulgular"]}
        self.assertEqual(turler, {"YONERGEYE_ZEHIR", "UST_DUZEY_DIS_YANIT"})

    def test_hicbir_uctan_dis_kaynak_yonergeye_sizmaz(self):
        for kip, sonuc in self.sonuclar.items():
            for uc in ("mcp", "openai", "directory"):
                with self.subTest(kip=kip, uc=uc):
                    self.assertEqual(sonuc[uc]["bulgular"], [])

    def test_kapsam_tabani(self):
        uc = self.sonuclar["json"]["mcp"]
        self.assertGreaterEqual(len(uc["aga_cikan"]), AGA_CIKAN_TABAN, uc["aga_cikan"])
        self.assertGreaterEqual(uc["cagri"], 2 * uc["arac"])
        self.assertGreaterEqual(len(uc["basarili"]), BASARILI_TABAN, uc["basarili"])
        self.assertLessEqual({"tr_mevzuat_madde_getir", "tr_mevzuat_getir", "tr_ictihat_ara", "tr_ictihat_getir"},
                             set(uc["basarili"]))

    def test_kaynak_dusunce_uyari_yonergede(self):
        """503'te hatayı fırlatan araçlar da UYARI satırını yönerge alanında verir."""
        self.assertLessEqual({"tr_mevzuat_madde_getir", "at_get_provision", "nl_get_decision", "echr_search"},
                             set(self.sonuclar["hata"]["mcp"]["uyarili"]))


if __name__ == "__main__":
    unittest.main()
