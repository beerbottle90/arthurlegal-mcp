"""Human-readable titles and safety annotations for every tool on the endpoint.

The Claude connector directory requires each tool to carry a ``title`` and the
applicable ``readOnlyHint`` / ``destructiveHint``. Claude also uses the hint: a
read-only tool can run without per-call confirmation.

Every tool here searches or fetches public legal sources and changes nothing,
with one family of exceptions in the land-registry backend. Run locally
(stdio), ``tkgm_`` tools that produce a sketch, map, export, 3D view, Word sheet
or Excel table write that file to the user's disk, and ``tkgm_arayuze_yaz``
writes an answer into the local UI. Those are marked as not read-only and not
destructive (they add files, never delete or overwrite data). On the shared
HTTP endpoint the file-only tools are not listed and the others return their
output inline; the directory profile carries no ``tkgm_`` tool at all.

A tool missing from TITLES still gets a readable title from its name (see
``title_for``), so a new backend tool is never published without one;
``tests/test_profiles.py`` lists any that fell back, so the table stays complete.
"""

from __future__ import annotations

from typing import Any, Dict

# Shown before the action, so a title says which law it answers for.
PREFIX_LABELS = {
    "tr": "Türkiye",
    "fr": "France",
    "tkgm": "Land registry",
    "de": "Germany", "hesap": "Türkiye fees",
    "us": "United States",
    "it": "Italy", "echr": "ECHR",
    "turkic": "Turkic States",
}

TITLES: Dict[str, str] = {
    # Türkiye
    "tr_ictihat_ara": "Türkiye: search case law",
    "tr_ictihat_getir": "Türkiye: get a court decision",
    "tr_ictihat_semantik_ara": "Türkiye: re-rank a case-law shortlist by meaning",
    "tr_aym_ara": "Türkiye: search Constitutional Court decisions",
    "tr_aym_getir": "Türkiye: get a Constitutional Court decision",
    "tr_uyusmazlik_ara": "Türkiye: search Court of Jurisdictional Disputes decisions",
    "tr_uyusmazlik_getir": "Türkiye: get a Court of Jurisdictional Disputes decision",
    "tr_mevzuat_ara": "Türkiye: search legislation",
    "tr_mevzuat_getir": "Türkiye: get legislation text",
    "tr_mevzuat_icindekiler": "Türkiye: legislation table of contents",
    "tr_mevzuat_madde_getir": "Türkiye: get a statutory article with citation",
    "tr_mevzuat_gerekce": "Türkiye: get legislative rationale",
    "tr_mevzuat_icinde_ara": "Türkiye: search within one piece of legislation",
    "tr_mevzuat_guncellik": "Türkiye: check legislation for changes not yet applied",
    "tr_resmi_gazete_fihrist": "Türkiye: Official Gazette daily index",
    "tr_resmi_gazete_getir": "Türkiye: get an Official Gazette document",
    "tr_resmi_gazete_ek_sayfa": "Türkiye: read one page of an Official Gazette annex",
    "tr_resmi_gazete_tara": "Türkiye: scan Official Gazette indexes by date range",
    "tr_kurum_karari_ara": "Türkiye: search regulator decisions",
    "tr_kurum_karari_getir": "Türkiye: get a regulator decision",
    "tr_kurum_listesi": "Türkiye: list supported regulators",
    "tr_sirket_ara": "Türkiye: company identity (LEI, MERSİS) and chamber record",
    "tr_spk_bulten_icinde_ara": "Türkiye: search within a Capital Markets Board bulletin",
    "tr_semantik_ara": "Türkiye: hybrid search of the local archive",
    "tr_belge_getir": "Türkiye: get a local archive document",
    "tr_hukuk_arastirma_rehberi": "Türkiye: research guide (which tool for which question)",
    # France (live: Légifrance, Judilibre)
    "fr_search_codes": "France: search codes in force",
    "fr_get_article": "France: get a code article",
    "fr_search_constit": "France: search Conseil constitutionnel decisions",
    "fr_get_constit_decision": "France: get a Conseil constitutionnel decision",
    "fr_search_case_law": "France: search judicial decisions (Judilibre)",
    "fr_get_case_decision": "France: get a judicial decision (Judilibre)",
    # Land registry (main endpoint only; not in the directory profile)
    "tkgm_baslangic": "Land registry: guide and limits",
    "tkgm_parsel_sorgula": "Land registry: live parcel lookup",
    "tkgm_konumdan_parsel": "Land registry: parcel at a coordinate",
    "tkgm_yer_bul": "Land registry: find a place",
    "tkgm_parsel_raporu": "Land registry: parcel report",
    "tkgm_baglanti": "Land registry: Parsel Sorgu links",
    "tkgm_parsel_oku": "Land registry: read a parcel file",
    "tkgm_geometri": "Land registry: parcel measurements",
    "tkgm_kroki": "Land registry: scaled sketch",
    "tkgm_disa_aktar": "Land registry: convert a parcel to another format",
    "tkgm_koordinat_donustur": "Land registry: convert coordinates",
    "tkgm_dayanak_koprusu": "Land registry: legal basis for a parcel question",
    "tkgm_koridor_kesisim": "Land registry: route corridor intersection",
    "tkgm_harita": "Land registry: interactive map",
    "tkgm_tarife_kalemi": "Land registry: fee tariff lookup",
    "tkgm_harc_hesapla": "Land registry: fee estimate",
    "tkgm_arayuze_yaz": "Land registry: write an answer to the local UI",
    # local (stdio) mode only
    "tkgm_arazi_3d": "Land registry: terrain and slope with a 3D view",
    "tkgm_parsel_foyu": "Land registry: Word sheet for one parcel",
    "tkgm_portfoy_tablosu": "Land registry: Excel table for many parcels",
    "tkgm_tapu_kaydi_oku": "Land registry: structure and mask a title record",
    # Germany
    "de_case_search": "Germany: search federal court decisions (NeuRIS)",
    "de_get_decision": "Germany: get decision metadata",
    "de_get_decision_text": "Germany: get decision text",
    "de_oldp_case_search": "Germany: search case law at all court levels (Open Legal Data)",
    "de_oldp_get_case": "Germany: get a decision (Open Legal Data)",
    # T088: official sources read live
    "it_search_articles": "Italy: find articles of the codes (Normattiva open data)",
    "it_search_acts": "Italy: search legislation (Normattiva)",
    "it_get_article": "Italy: get an article (Normattiva)",
    "echr_search": "ECHR: search case law (HUDOC)",
    "echr_get_document": "ECHR: get a judgment or decision (HUDOC)",
    # T115: Switzerland (Fedlex statutes, OpenCaseLaw case law)
    "ch_search_laws": "Switzerland: find a federal act by title or SR number (Fedlex)",
    "ch_get_law": "Switzerland: act details and versions (Fedlex)",
    "ch_get_article": "Switzerland: official text of an article in force (Fedlex)",
    "ch_search_articles": "Switzerland: search the text of federal articles",
    "ch_search_decisions": "Switzerland: search court decisions (OpenCaseLaw)",
    "ch_get_decision": "Switzerland: full text of a court decision (OpenCaseLaw)",
    "at_search_legislation": "Austria: search federal law in force (RIS)",
    "at_get_provision": "Austria: official text of a provision in force (RIS)",
    "at_search_caselaw": "Austria: search judgments of the supreme courts (RIS)",
    "at_get_decision": "Austria: full text of a judgment (RIS)",
    "at_fetch_document": "Austria: read a RIS document file",
    "nl_search_legislation": "Netherlands: search the text of law in force (wetten.overheid.nl)",
    "nl_get_provision": "Netherlands: official text of an article in force (Basiswettenbestand)",
    "nl_search_caselaw": "Netherlands: search court decisions (rechtspraak.nl)",
    "nl_get_decision": "Netherlands: full text of a decision by ECLI (rechtspraak.nl)",
    "uk_search_legislation": "United Kingdom: search the text of legislation (legislation.gov.uk)",
    "uk_get_provision": "United Kingdom: official text of a provision (legislation.gov.uk)",
    "uk_get_contents": "United Kingdom: contents of an Act or instrument (legislation.gov.uk)",
    "uk_search_caselaw": "United Kingdom: search Supreme Court and tribunal decisions",
    "uk_get_decision": "United Kingdom: full text of a Supreme Court or tribunal decision",
    # T122: Turkic States umbrella (first active country: Kyrgyzstan, kg)
    "turkic_guide": "Turkic States: country guide, official sources and norm hierarchy",
    "turkic_search_legislation": "Turkic States: search official legislation by country",
    "turkic_get_provision": "Turkic States: official text of an act or article by country",
    "turkic_search_caselaw": "Turkic States: search official court decisions by country",
    "turkic_get_decision": "Turkic States: full text of a court decision by country",
    # Whole endpoint
    "status": "Status of every jurisdiction",
    "al_masasi": "Arthur desk (interactive view)",
    "al_masaya_yaz": "Show the answer on the Arthur desk",
    "al_dosya": "Build a delivered file for the Arthur desk",
    "al_masada_basla": "Put the question on the Arthur desk",
    # Fee calculator cards (Türkiye)
    "hesap_kalemleri": "Türkiye: fee calculator menu",
    "hesap_vekalet_ucreti": "Türkiye: attorney minimum fee (tariff calculation)",
    "hesap_yargi_harci": "Türkiye: court fees and cost advance (tariff calculation)",
    "hesap_faiz": "Türkiye: statutory and commercial default interest (period breakdown)",
    "hesap_iscilik_alacagi": "Türkiye: severance and notice pay (gross, employment claims)",
    "hesap_icra_kapak": "Türkiye: execution payoff calculation (TBK Art. 100, fees, AAÜT)",
    "hesap_esmm": "Türkiye: attorney fee receipt e-SMM (VAT, withholding, reverse charge)",
    # United States (T090, T100). T099 (A137): Poland, Switzerland and Israel left the gateway.
    "us_search_federal_register": "United States: search the Federal Register",
    "us_get_federal_register_document": "United States: Federal Register document with full text",
    "us_search_uscode": "United States: search the United States Code",
    "us_get_uscode_section": "United States: full text of a United States Code section",
}

# Tools that can change something (locally: write a file or the UI answer).
# Everything else is read-only.
NOT_READ_ONLY = {
    "tkgm_arayuze_yaz", "tkgm_kroki", "tkgm_harita", "tkgm_disa_aktar",
    "tkgm_arazi_3d", "tkgm_parsel_foyu", "tkgm_portfoy_tablosu",
}


def title_for(name: str) -> str:
    """The table entry, or a readable fallback built from the tool name."""
    if name in TITLES:
        return TITLES[name]
    prefix, _, rest = name.partition("_")
    label = PREFIX_LABELS.get(prefix)
    if label and rest:
        return "%s: %s" % (label, rest.replace("_", " "))
    return name.replace("_", " ")


# Tools that never leave this server: the desk tools and the health report. Every other tool
# queries an official public source, which OpenAI counts as the open world even when the call
# only reads ("openWorldHint: true when a tool accesses the public internet ... including
# through read-only actions"). All three hints are explicit booleans on every tool: the OpenAI
# directory rejects a listing with a missing one.
CLOSED_WORLD = {"status", "al_masasi", "al_masaya_yaz", "al_masada_basla", "al_dosya"}


def annotations_for(name: str) -> Dict[str, Any]:
    title = title_for(name)
    open_world = name not in CLOSED_WORLD
    if name in NOT_READ_ONLY:
        return {"title": title, "readOnlyHint": False, "destructiveHint": False, "openWorldHint": open_world}
    return {"title": title, "readOnlyHint": True, "destructiveHint": False, "openWorldHint": open_world}


def annotate(tool: Any) -> None:
    """Set ``title`` and ``annotations`` on an mcpcore.Tool in place."""
    tool.title = title_for(tool.name)
    tool.annotations = annotations_for(tool.name)
