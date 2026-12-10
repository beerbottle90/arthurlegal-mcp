"""kz-adilet-mcp: Adilet'in göndermediği ara sertifika zincire eklenir, TLS doğrulaması kapanmaz (10.12.2026).

Olay: 10.12.2026'dan beri adilet.zan.kz TLS el sıkışmasında yalnız yaprak sertifikayı gönderiyor. Windows eksik
halkayı kendi tamamladığı için tek istek 200 dönüyordu; GitHub'ın Linux makinesinde OpenSSL zinciri kuramadı ve
yabancı doğruluk işindeki kz-gk-statya-2 kalemi "CERTIFICATE_VERIFY_FAILED" ile düştü. Bu testler çevrimdışıdır;
canlı kanıt yabancı doğruluk işidir.
"""

from __future__ import annotations

import hashlib
import os
import re
import ssl
import sys
import tempfile
import unittest
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import kz_sahte  # noqa: E402,F401  (arka uç dizinini sys.path'e koyar)
import canli_kaynak as ck  # noqa: E402
import adilet  # noqa: E402

# 10.12.2026'da http://cacerts.digicert.com/GoGetSSLG2TLSRSA4096SHA2562022CA-1.crt adresinden alınan sertifikanın
# SHA256 parmak izi; aynı gün sunulan yaprak sertifika "openssl verify -untrusted" ile bu ara sertifika ve DigiCert
# Global Root G2 üzerinden doğrulandı.
PARMAK_IZI = "8aadf068a1b7c04b3e346f7c97fd9619fff14ecc6c82c2f15594b9732f3f3e72"
ARA_AD = "GoGetSSL G2 TLS RSA4096 SHA256 2022 CA-1"
KOK_AD = "DigiCert Global Root G2"


def _ad(alan) -> dict:
    return {k: v for rdn in alan for (k, v) in rdn}


class AraSertifikaTest(unittest.TestCase):
    def test_dosya_resmi_ara_sertifika(self) -> None:
        with open(adilet.ARA_SERTIFIKA, encoding="utf-8") as fh:
            bloklar = re.findall(r"-----BEGIN CERTIFICATE-----.+?-----END CERTIFICATE-----", fh.read(), re.S)
        self.assertEqual(len(bloklar), 1, "dosyada tek ara sertifika olmalı (kök değil)")
        der = ssl.PEM_cert_to_DER_cert(bloklar[0])
        self.assertEqual(hashlib.sha256(der).hexdigest(), PARMAK_IZI)

    def test_baglam_dogruluyor(self) -> None:
        baglam = ck.tls_baglami("adilet.zan.kz")
        self.assertIsNotNone(baglam)
        self.assertEqual(baglam.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(baglam.check_hostname)
        kismi = getattr(ssl, "VERIFY_X509_PARTIAL_CHAIN", 0)
        if kismi:
            self.assertFalse(baglam.verify_flags & kismi, "ara sertifika güven kökü olmamalı")
        adlar = [(_ad(c["subject"]).get("commonName"), _ad(c["issuer"]).get("commonName"))
                 for c in baglam.get_ca_certs()]
        self.assertIn((ARA_AD, KOK_AD), adlar)

    def test_buyuk_harf_ana_bilgisayar(self) -> None:
        self.assertIs(ck.tls_baglami("ADILET.zan.kz"), ck.tls_baglami("adilet.zan.kz"))

    def test_oteki_kaynaklar_ontanimli(self) -> None:
        self.assertIsNone(ck.tls_baglami("www.normattiva.it"))
        self.assertIsNone(ck.tls_baglami("zan.kz"))
        self.assertIsNone(ck.tls_baglami(""))

    def test_sertifikasiz_dosya_reddedilir(self) -> None:
        with tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False, encoding="utf-8") as fh:
            fh.write("# boş\n")
        try:
            with self.assertRaises(ValueError):
                ck.ara_sertifika_ekle("bos.invalid", fh.name)
        finally:
            os.unlink(fh.name)
        self.assertIsNone(ck.tls_baglami("bos.invalid"))


class GondermeTest(unittest.TestCase):
    """Gerçek gönderici (``_gonder``) Adilet isteğinde bu bağlamı kullanır; ağa çıkmadan, açıcı yakalanarak."""

    def setUp(self) -> None:
        self._asil = urllib.request.build_opener
        self.isleyiciler: list = []

        def yakala(*isleyiciler):
            self.isleyiciler = list(isleyiciler)
            raise ck.KaynakHatasi("UPSTREAM_ERROR", "test: ağa çıkılmadı")

        ck.urllib.request.build_opener = yakala

    def tearDown(self) -> None:
        ck.urllib.request.build_opener = self._asil

    def _gonder(self, url: str) -> None:
        with self.assertRaises(ck.KaynakHatasi):
            ck._gonder("GET", url, None, {"User-Agent": ck.UA}, 5.0, 1024, ("adilet.zan.kz", "www.normattiva.it"))

    def test_adilet_baglamla(self) -> None:
        self._gonder("https://adilet.zan.kz/api/documents/by-ngr/K940001000_")
        https = [h for h in self.isleyiciler if isinstance(h, urllib.request.HTTPSHandler)]
        self.assertEqual(len(https), 1)
        self.assertIs(https[0]._context, ck.tls_baglami("adilet.zan.kz"))

    def test_oteki_kaynak_ontanimli_isleyici(self) -> None:
        self._gonder("https://www.normattiva.it/")
        self.assertFalse([h for h in self.isleyiciler if isinstance(h, urllib.request.HTTPSHandler)])


if __name__ == "__main__":
    unittest.main()
