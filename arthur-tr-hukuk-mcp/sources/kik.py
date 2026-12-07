"""Kamu İhale Kurumu (KİK): a link only source (T093).

KİK's Board decisions, Board decision minutes, complaint (itirazen şikâyet) and debarment (yasak) queries and the
EKAP tender search all live on EKAP. On 07.12.2026 every EKAP query sat behind a Cloudflare Turnstile human
verification and an anonymous quota that sends the visitor to sign in (429 ``API_QUOTA_EXCEEDED`` with
``suggestSignIn``). Arthur does not pass the check or sign in on a user's behalf, so this source sends no request and
has no client: it answers ``kurum_karari_ara`` and ``kurum_karari_getir`` with the official pages, the reason in the
three languages of AL and the Resmî Gazete call for KİK's regulatory Board decisions, which are published in the
Gazette's Kurul Kararları section (checked live on 07.12.2026: RG 23.08.2024, S. 32641, "Kamu İhale Kurulunun
12/06/2024 Tarihli ve 2024/DK.D-105 Sayılı Kararı", found by ``resmi_gazete_tara(query="Kamu İhale Kurulu")``).

Same shape as the T071 link only sources (``spor_baglanti``): never an empty result list, no ``results`` key, so
"not read here" cannot be read as "no decision". A local bridge that reads the page a lawyer opened in their own
browser is a separate task (A123).
"""

from __future__ import annotations

from typing import Any, Dict

from sources import Source
from sources import spor_ortak as so

_EKAP = "https://ekapv2.kik.gov.tr"

BAGLANTILAR = [
    {"ad": "Kurul kararları (EKAP)", "url": _EKAP + "/sorgulamalar/kurul-kararlari"},
    {"ad": "Kurul karar tutanakları (EKAP)", "url": _EKAP + "/sorgulamalar/kurul-karar-tutanaklari"},
    {"ad": "İtirazen şikâyet başvurusu sorgulama (EKAP)",
     "url": _EKAP + "/sorgulamalar/itirazen-sikayet-basvurusu-sorgulama"},
    {"ad": "Yasak sorgulama (EKAP)", "url": _EKAP + "/sorgulamalar/yasak-sorgulama"},
    {"ad": "EKAP ihale araması", "url": _EKAP + "/ekap/search"},
    {"ad": "Kamu İhale Kurumu portalı", "url": "https://www.ihale.gov.tr/"},
]

NEDEN = {
    "tr": "EKAP'taki kurul kararı, karar tutanağı, itirazen şikâyet, yasak ve ihale sorguları insan doğrulamasının "
          "(Cloudflare Turnstile) ve girişe yönlendiren isimsiz kotanın arkasındadır; Arthur doğrulamayı ve girişi "
          "kullanıcı adına yapmaz, sorguyu EKAP'ta kendiniz açınız.",
    "az": "EKAP-dakı şura qərarı, qərar protokolu, etiraz şikayəti, qadağa və tender sorğuları insan yoxlamasının "
          "(Cloudflare Turnstile) və girişə yönləndirən anonim kvotanın arxasındadır; Arthur yoxlamanı və girişi "
          "istifadəçinin adından etmir, sorğunu EKAP-da özünüz açın.",
    "en": "EKAP's queries for Board decisions, decision minutes, complaints, debarments and tenders sit behind a "
          "human verification check (Cloudflare Turnstile) and an anonymous quota that sends visitors to sign in; "
          "Arthur does not pass the check or sign in on a user's behalf, so open the query on EKAP yourself.",
}

# The Gazette route for KİK's regulatory Board decisions; the words match resmi_gazete_tara's literal title filter.
RG_CAGRISI = {"arac": "tr_resmi_gazete_tara", "query": "Kamu İhale Kurulu"}

UYARI_RG = {
    "kod": "KIK1",
    "tr": "Kamu İhale Kurulunun düzenleyici kararları Resmî Gazete'nin Kurul Kararları bölümünde de yayımlanır ve "
          "Arthur'da okunur: tr_resmi_gazete_tara(query=\"Kamu İhale Kurulu\", date_from, date_to). İtirazen "
          "şikâyet kararları için EKAP sorgusunu açınız: {0}",
    "az": "KİK-in (Kamu İhale Kurulu) tənzimləyici qərarları Rəsmi Qəzetin \"Kurul Kararları\" bölməsində də dərc "
          "olunur və Arthur-da oxunur: tr_resmi_gazete_tara(query=\"Kamu İhale Kurulu\", date_from, date_to). "
          "Etiraz şikayəti qərarları üçün EKAP sorğusunu açın: {0}",
    "en": "The regulatory decisions of KİK's Board (Kamu İhale Kurulu) are also published in the \"Kurul Kararları\" "
          "(Board Decisions) section of the Official Gazette and are read in Arthur: tr_resmi_gazete_tara("
          "query=\"Kamu İhale Kurulu\", date_from, date_to). For decisions on complaints, open the EKAP query: {0}",
}


def baglanti(args: Dict[str, Any]) -> Dict[str, Any]:
    adres = BAGLANTILAR[0]["url"]
    out: Dict[str, Any] = {
        "kurum_adi": "Kamu İhale Kurumu (KİK)", "tur": "yalnız bağlantı",
        "baglantilar": [dict(b) for b in BAGLANTILAR], "neden": NEDEN["tr"], "source_url": adres,
        "not": ("Bu kaynakta arama ve getir yoktur: karar Arthur'da okunmaz, kurumun sayfasında açılır. Bu cevap "
                "'karar yok' demek değildir."),
        "resmi_gazete_cagrisi": dict(RG_CAGRISI),
        "ilgili": ("Düzenleyici kurul kararları Resmî Gazete'de: tr_resmi_gazete_tara(query='Kamu İhale Kurulu', "
                   "date_from, date_to); metin tr_resmi_gazete_getir(url) ile."),
    }
    q = str(args.get("query") or args.get("id") or "").strip()
    if q:
        out["query"] = q
    liste = [so.uyari("S8", adres=adres, neden_tr=NEDEN["tr"], neden_az=NEDEN["az"], neden_en=NEDEN["en"]),
             dict({d: UYARI_RG[d].format(BAGLANTILAR[2]["url"]) for d in so.DILLER}, kod=UYARI_RG["kod"])]
    out.update(so.uyari_alanlari(liste))
    return out


SOURCE = Source(
    key="kik",
    label="Kamu İhale Kurumu: Kurul kararları, karar tutanakları, itirazen şikâyet ve yasak sorgulama, EKAP ihale "
          "araması (yalnız bağlantı)",
    kind="kurum",
    notes=("Kamu ihale uyuşmazlıkları (itirazen şikâyet), Kurul kararları ve ihaleden yasaklananlar. Yalnız "
           "bağlantı: karar okunmaz, EKAP sorgusu kullanıcının kendi tarayıcısında açılır. Düzenleyici kurul "
           "kararları Resmî Gazete'de: resmi_gazete_tara(query='Kamu İhale Kurulu')."),
    live=False,
    homepage=BAGLANTILAR[0]["url"],
    baglanti=baglanti,
)
