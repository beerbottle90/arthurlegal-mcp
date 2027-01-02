"""Turk Devletleri ulke kayit defteri (ulke alt modulu yonlendiricisi, T122).

Her yeni Turk devleti ``countries/<iso2>/`` alt modulu olarak eklenir ve burada etkinlestirilir.
Ag gecidindeki arac sayisi ulke eklendikce artmaz; sabit bes ``turkic_`` araci ulke koduna gore yonlenir.
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

from countries import kg

ETKIN_ULKELER: Dict[str, Any] = {
    "kg": kg,
}

PLANLANAN_ULKELER: List[Dict[str, str]] = [
    {"country": "az", "name_tr": "Azerbaycan", "name_az": "Azərbaycan", "name_en": "Azerbaijan", "status": "planned",
     "note": "Mevcut eqanun-api ve 13.12 kanca haritası ikinci fazda bu çatıya taşınacak."},
    {"country": "kz", "name_tr": "Kazakistan", "name_az": "Qazaxıstan", "name_en": "Kazakhstan", "status": "planned",
     "note": "Mevcut kz-adilet-mcp üçüncü fazda arama yeteneğiyle bu çatıya taşınacak."},
    {"country": "uz", "name_tr": "Özbekistan", "name_az": "Özbəkistan", "name_en": "Uzbekistan", "status": "planned",
     "note": "lex.uz ve publication.sud.uz dördüncü faz adayı."},
    {"country": "tm", "name_tr": "Türkmenistan", "name_az": "Türkmənistan", "name_en": "Turkmenistan", "status": "planned",
     "note": "minjust.gov.tm ve mejlis.gov.tm beşinci faz adayı."},
]


def ulke_kodlari() -> Tuple[str, ...]:
    return tuple(sorted(ETKIN_ULKELER))


def ulke_modulu(kod: str) -> Any:
    temiz = (kod or "").strip().lower()
    if temiz not in ETKIN_ULKELER:
        planli = {u["country"] for u in PLANLANAN_ULKELER}
        if temiz in planli:
            raise ValueError(
                "selected country (%s) is planned for a later phase and is not active yet. Active countries: %s."
                % (temiz, ", ".join(ulke_kodlari()))
            )
        raise ValueError(
            "unsupported country code. Active countries: %s." % ", ".join(ulke_kodlari())
        )
    return ETKIN_ULKELER[temiz]


def rehber(country: str = "all") -> Dict[str, Any]:
    temiz = (country or "all").strip().lower()
    if temiz == "all":
        return {
            "umbrella": "turkic-states",
            "active_countries": [mod.ozet() for _, mod in sorted(ETKIN_ULKELER.items())],
            "planned_countries": list(PLANLANAN_ULKELER),
            "usage": {
                "tr": "Belirli bir ülkenin ayrı kaynak listesi, normlar hiyerarşisi ve arama kuralları için "
                      "turkic_guide(country='kg') çağırın.",
                "az": "Müəyyən ölkənin mənbə siyahısı, normalar iyerarxiyası və axtarış qaydaları üçün "
                      "turkic_guide(country='kg') çağırın.",
                "en": "Call turkic_guide(country='kg') for that country's source list, norm hierarchy, "
                      "query language rules, and coverage boundaries.",
            },
        }
    return ulke_modulu(temiz).rehber()
