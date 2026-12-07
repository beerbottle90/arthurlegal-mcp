"""Normlar hiyerarşisi terimleri, üç dilde, tek yerde.

Kurum kaynakları (BDDK, T085) bugün kullanıyor; normlar hiyerarşisi aracı (T064) ve SYSTEM_PROMPT (T065) aynı
terimleri buradan alır, böylece aynı kavram her yüzeyde aynı sözcükle görünür.

AZ terimleri Azerbaycan Normativ hüquqi aktlar haqqında Konstitusiya Qanunu'ndan (21-IVKQ, e-qanun 21300):
m. 1.0.27 bir normun ötekilere göre üstünlüğünü ya da bağlılığını belirleyen niteliğe "hüquqi qüvvə" der,
m. 2 ve m. 6 sıralamayı "normativ hüquqi aktların iyerarxiyası" diye anar (Kalite T085 r2, PM 07.12).
"""
from __future__ import annotations

from typing import Dict

DILLER = ("tr", "az", "en")

# Alanın adı ve değeri Türkçe kalır (``kademe``, ``"belirsiz"``); kullanıcıya görünen metin bu sözcüklerle yazılır.
KADEME: Dict[str, str] = {"tr": "kademe", "az": "hüquqi qüvvə", "en": "tier"}
BELIRSIZ: Dict[str, str] = {"tr": "belirsiz", "az": "müəyyən edilməyib", "en": "undetermined"}
HIYERARSI: Dict[str, str] = {"tr": "normlar hiyerarşisi", "az": "normativ hüquqi aktların iyerarxiyası",
                             "en": "hierarchy of norms"}
UYARI: Dict[str, str] = {"tr": "UYARI", "az": "XƏBƏRDARLIQ", "en": "WARNING"}


def kademe_belirsiz(dil: str) -> str:
    """Belirsiz kademe uyarısının başı, istenen dilde (TR: UYARI: kademe: belirsiz.)."""
    return "%s: %s: %s." % (UYARI[dil], KADEME[dil], BELIRSIZ[dil])
