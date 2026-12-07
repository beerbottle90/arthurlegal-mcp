"""gleif_search_entities şehir süzgeci (T089 adım 4).

Olay: ``city`` verilince GLEIF HTTP 400 dönüyordu. Neden: istemci ``filter[entity.legalAddress.city]`` gönderiyordu;
GLEIF'in alan kataloğunda (``/api/v1/fields``) bu alan süzgeç değil. Süzülebilir alan ``entity.addresses.city``
(yasal ya da merkez adresinin şehri). GLEIF Latin büyük küçük harfi eşler ama İ ile I'yı ayırır: 07.12.2026'da
``İSTANBUL`` 6.782, ``ISTANBUL`` 760 Türkiye kaydı buldu; TR sorgusunda şehir Türkçe büyük harfle gider.

Ağ yok: ``_get`` sahte işlevle değiştirilir.

    python -m unittest discover -s tests -p "test_gleif_sehir.py"
"""

from __future__ import annotations

import importlib.util
import os
import unittest

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _yukle():
    spec = importlib.util.spec_from_file_location("gleif_istemci_t089", os.path.join(KOK, "gleif-mcp", "gleif.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class GleifSehirTest(unittest.TestCase):
    def setUp(self):
        self.g = _yukle()
        self.cagrilar = []

        def sahte(path, params=None, timeout=40):
            self.cagrilar.append((path, dict(params or {})))
            return {"meta": {"pagination": {"total": 0}}, "data": []}

        self.g._get = sahte

    def test_suzulebilir_alan(self):
        self.g.GleifClient().search(jurisdiction="DE", city="Berlin")
        params = self.cagrilar[0][1]
        self.assertEqual(params["filter[entity.addresses.city]"], "Berlin")
        self.assertNotIn("filter[entity.legalAddress.city]", params)

    def test_tr_sehri_turkce_buyuk_harf(self):
        self.g.GleifClient().search(jurisdiction="tr", city=" istanbul ")
        self.assertEqual(self.cagrilar[0][1]["filter[entity.addresses.city]"], "İSTANBUL")

    def test_yalniz_sehirle_de_arar(self):
        self.g.GleifClient().search(city="Ankara")
        self.assertEqual(self.cagrilar[0][1]["filter[entity.addresses.city]"], "Ankara")


if __name__ == "__main__":
    unittest.main()
