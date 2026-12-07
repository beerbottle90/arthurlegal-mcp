"""Sports law bodies whose decisions are not read here: link only sources (T071).

Each one answers ``kurum_karari_ara`` and ``kurum_karari_getir`` with the body's official pages, the reason in the
three languages of AL and, where it helps, the tool call for the rule that governs it. Never an empty result list:
a link only answer has no ``results`` key, so "not read here" cannot be read as "no decision".

The reasons are technical and as found on 06 and 07.12.2026: a body publishes no decisions (TFF UÇK, Etik, Kulüp
Lisans, Doping; GSB Tahkim), its list is loaded from a path its robots.txt closes (FIFA) or from an undocumented
interface (UEFA), or its site answers the open client name with a firewall page (Swiss Federal Supreme Court, WADA)
or did not resolve (TDMK). No request is sent: these sources have no client.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from sources import Source
from sources import spor_ortak as so

_TFF = "https://www.tff.org/default.aspx?pageID=%d"


def _kaynak(key: str, label: str, kurum_adi: str, nitelik: str, baglantilar: List[Dict[str, str]],
            neden: Dict[str, str], notes: str, dayanak: Optional[Dict[str, Any]] = None, ilgili: str = "",
            ek_uyari: Optional[Dict[str, str]] = None) -> Source:
    adres = baglantilar[0]["url"]

    def baglanti(args: Dict[str, Any]) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "kurum_adi": kurum_adi, "tur": "yalnız bağlantı", "baglantilar": [dict(b) for b in baglantilar],
            "neden": neden["tr"], "source_url": adres,
            "not": ("Bu kaynakta arama ve getir yoktur: karar Arthur'da okunmaz, kurumun sayfasında açılır. Bu cevap "
                    "'karar yok' demek değildir."),
        }
        if nitelik:
            out["nitelik"] = nitelik
        q = str(args.get("query") or args.get("id") or "").strip()
        if q:
            out["query"] = q
        if dayanak:
            out["dayanak_cagrisi"] = dict(dayanak)
        if ilgili:
            out["ilgili"] = ilgili
        liste = [so.uyari("S8", adres=adres, neden_tr=neden["tr"], neden_az=neden["az"], neden_en=neden["en"])]
        if ek_uyari:
            liste.append(ek_uyari)
        out.update(so.uyari_alanlari(liste))
        return out

    return Source(key=key, label=label, kind="kurum", notes=notes, live=False, homepage=adres, nitelik=nitelik,
                  baglanti=baglanti)


SOURCES = [
    _kaynak(
        "fifa", "FIFA: Futbol Mahkemesi (DRC, Oyuncu Statüsü, Ajan dairesi), Disiplin, Temyiz ve Etik kurulları "
                "(yalnız bağlantı)",
        "FIFA (Fédération Internationale de Football Association)",
        "devlet kaynağı değil, uluslararası futbol federasyonu (İsviçre derneği) kurulları",
        [{"ad": "FIFA Legal: kararlar ve kurallar", "url": "https://inside.fifa.com/legal"},
         {"ad": "FIFA Dispute Resolution Chamber kararları",
          "url": "https://inside.fifa.com/legal/football-tribunal/dispute-resolution-chamber-decisions"}],
        {"tr": "FIFA'nın karar listesi /api/ yolundan yüklenir ve FIFA'nın robots.txt'i bu yolu kapatır; karar "
               "belgeleri digitalhub.fifa.com'dadır ve o adresin robots.txt'i bütün yolları kapatır.",
         "az": "FIFA-nın qərar siyahısı /api/ yolundan yüklənir və FIFA-nın robots.txt faylı bu yolu bağlayır; qərar "
               "sənədləri digitalhub.fifa.com ünvanındadır və həmin ünvanın robots.txt faylı bütün yolları bağlayır.",
         "en": "FIFA's decision list loads from the /api/ path, which FIFA's robots.txt disallows; the decision "
               "documents are on digitalhub.fifa.com, whose robots.txt disallows every path."},
        "Futbolcu, kulüp ve menajer sözleşme uyuşmazlıkları ile disiplin kararları. Yalnız bağlantı: karar okunmaz. "
        "FIFA kararlarına itiraz CAS'ta görülür (kurum='cas').",
        ilgili="FIFA kararına karşı CAS'a başvurulur: kurum_karari_ara(kurum='cas', query=<taraf ya da karar no>)."),
    _kaynak(
        "uefa", "UEFA: Kontrol, Etik ve Disiplin Kurulu (CEDB), Temyiz Kurulu, CFCB kararları (yalnız bağlantı)",
        "UEFA (Union of European Football Associations)",
        "devlet kaynağı değil, Avrupa futbol federasyonları birliği (İsviçre derneği) kurulları",
        [{"ad": "UEFA disiplin kararları", "url": "https://www.uefa.com/running-competitions/disciplinary/"},
         {"ad": "UEFA dosya belgeleri", "url": "https://www.uefa.com/running-competitions/disciplinary/case-documents/"}],
        {"tr": "UEFA'nın karar listesi sayfaya belgelenmemiş bir arayüzden yüklenir; Arthur belgelenmemiş arayüz "
               "kullanmaz.",
         "az": "UEFA-nın qərar siyahısı səhifəyə sənədləşdirilməmiş interfeysdən yüklənir; Arthur sənədləşdirilməmiş "
               "interfeysdən istifadə etmir.",
         "en": "UEFA's decision list loads into the page from an undocumented interface; Arthur does not use "
               "undocumented interfaces."},
        "Avrupa kupalarında disiplin ve finansal sürdürülebilirlik kararları. Yalnız bağlantı: karar okunmaz. UEFA "
        "kararlarına itiraz CAS'ta görülür (kurum='cas').",
        ilgili="UEFA kararına karşı CAS'a başvurulur: kurum_karari_ara(kurum='cas', query=<taraf ya da karar no>)."),
    _kaynak(
        "isvicre_federal", "İsviçre Federal Mahkemesi (Bundesgericht): CAS kararlarına karşı iptal başvuruları "
                           "(yalnız bağlantı ve bağlayıcı önerisi)",
        "İsviçre Federal Mahkemesi (Schweizerisches Bundesgericht)", "",
        [{"ad": "İsviçre Federal Mahkemesi", "url": "https://www.bger.ch"},
         {"ad": "OpenCaseLaw.ch bağlayıcı kurulumu", "url": "https://opencaselaw.ch/mcp/en/"},
         {"ad": "Fedlex: İsviçre federal mevzuatı", "url": "https://www.fedlex.admin.ch"}],
        {"tr": "Mahkemenin sitesi Arthur'un açık istemci adına güvenlik duvarı sayfası döndürüyor; Arthur güvenlik "
               "duvarını aşmaz.",
         "az": "Məhkəmənin saytı Arthur-un açıq müştəri adına təhlükəsizlik divarı səhifəsi qaytarır; Arthur "
               "təhlükəsizlik divarını keçmir.",
         "en": "The court's site answers Arthur's open client name with a firewall page; Arthur does not get past a "
               "firewall."},
        "CAS kararlarına karşı iptal başvurularında İsviçre Federal Mahkemesi'nin kararları için OpenCaseLaw.ch, "
        "İsviçre federal mevzuatı için Fedlex bağlayıcısı önerilir (tavsiye). Yalnız bağlantı: karar okunmaz.",
        ek_uyari=so.uyari("S7")),
    _kaynak(
        "tff_uck", "TFF Uyuşmazlık Çözüm Kurulu (yalnız bağlantı; kararları Tahkim Kurulu'na itirazla görünür)",
        "TFF Uyuşmazlık Çözüm Kurulu", "devlet kaynağı değil, federasyon kurulu (Türkiye Futbol Federasyonu)",
        [{"ad": "TFF Uyuşmazlık Çözüm Kurulu", "url": _TFF % 667}],
        {"tr": "TFF bu kurulun kararlarını yayımlamıyor; sayfada sık sorulan sorular ve başvuru ücretleri var. Kurulun "
               "itiraz edilen kararları TFF Tahkim Kurulu kararlarında görünür (kurum='tff_tahkim').",
         "az": "TFF bu qurumun qərarlarını dərc etmir; səhifədə tez-tez verilən suallar və müraciət haqları var. Qurumun "
               "etiraz edilən qərarları TFF Arbitraj Şurasının qərarlarında görünür (kurum='tff_tahkim').",
         "en": "TFF does not publish this board's decisions; the page holds FAQs and application fees. Its decisions "
               "that were appealed appear in the TFF Arbitration Board's decisions (kurum='tff_tahkim')."},
        "Kulüp, futbolcu ve menajer alacak uyuşmazlıkları. Yalnız bağlantı. İtiraz edilen kararlar tff_tahkim'de.",
        dayanak=dict(so.DAYANAK_5894),
        ilgili="Tahkim Kurulu'na itiraz edilen kararlar: kurum_karari_ara(kurum='tff_tahkim')."),
    _kaynak(
        "tff_etik", "TFF Etik Kurulu (yalnız bağlantı; karar yayımlanmıyor)",
        "TFF Etik Kurulu", "devlet kaynağı değil, federasyon kurulu (Türkiye Futbol Federasyonu)",
        [{"ad": "TFF Etik Kurulu", "url": _TFF % 912}],
        {"tr": "TFF bu kurulun kararlarını yayımlamıyor; sayfada yalnız kurul üyeleri var.",
         "az": "TFF bu qurumun qərarlarını dərc etmir; səhifədə yalnız qurumun üzvləri var.",
         "en": "TFF does not publish this board's decisions; the page lists only its members."},
        "Futbolda etik ihlaller. Yalnız bağlantı. İtiraz edilen kararlar tff_tahkim'de görünebilir.",
        dayanak=dict(so.DAYANAK_5894)),
    _kaynak(
        "tff_kulup_lisans", "TFF Kulüp Lisans Kurulu (yalnız bağlantı; lisans sonuçları duyurularda)",
        "TFF Kulüp Lisans Kurulu", "devlet kaynağı değil, federasyon kurulu (Türkiye Futbol Federasyonu)",
        [{"ad": "TFF Kulüp Lisans Kurulu", "url": _TFF % 913},
         {"ad": "TFF kulüp lisans duyuruları", "url": _TFF % 1080}],
        {"tr": "TFF bu kurulun karar listesini yayımlamıyor; lisans sonuçları ve talimat değişiklikleri TFF'nin "
               "duyurularındadır.",
         "az": "TFF bu qurumun qərar siyahısını dərc etmir; lisenziya nəticələri və təlimat dəyişiklikləri TFF-nin "
               "elanlarındadır.",
         "en": "TFF does not publish this board's decision list; licensing results and changes to the regulations "
               "are in TFF's announcements."},
        "Kulüp lisansı ve finansal kriterler. Yalnız bağlantı.",
        dayanak=dict(so.DAYANAK_5894)),
    _kaynak(
        "tff_doping", "TFF Dopingle Mücadele Kurulu (yalnız bağlantı; yasaklı madde listeleri ve talimat)",
        "TFF Dopingle Mücadele Kurulu", "devlet kaynağı değil, federasyon kurulu (Türkiye Futbol Federasyonu)",
        [{"ad": "TFF doping sayfası", "url": _TFF % 348}],
        {"tr": "TFF'nin doping sayfası yasaklı madde listelerini ve talimatı yayımlar, karar yayımlamaz.",
         "az": "TFF-nin dopinq səhifəsi qadağan olunmuş maddələrin siyahılarını və təlimatı dərc edir, qərar dərc "
               "etmir.",
         "en": "TFF's doping page publishes the prohibited lists and the regulations, not decisions."},
        "Futbolda doping kuralları. Yalnız bağlantı."),
    _kaynak(
        "gsb_tahkim", "Gençlik ve Spor Bakanlığı Tahkim Kurulu (futbol dışı federasyon kararları; yalnız bağlantı)",
        "Gençlik ve Spor Bakanlığı Tahkim Kurulu", "",
        [{"ad": "GSB Tahkim Kurulu Başkanlığı", "url": "https://gsb.gov.tr/tr/sayfa/5039-tahkim-kurulu-baskanligi"}],
        {"tr": "Kurul kararlarını yayımlamıyor; sayfada görev, başvuru süresi ve ücret bilgisi var.",
         "az": "Şura qərarlarını dərc etmir; səhifədə vəzifələr, müraciət müddəti və haqq barədə məlumat var.",
         "en": "The board does not publish its decisions; the page gives its remit, the filing period and the fee."},
        "Futbol dışı federasyonların yönetim, disiplin ve ceza kurulu kararlarına itiraz. Yalnız bağlantı. Kesinlik ve "
        "başvuru süresi için 3289 sayılı Kanun ek m. 9 ve ek m. 9/A tr_mevzuat_madde_getir ile okunur.",
        dayanak={"arac": "tr_mevzuat_madde_getir", "number": "3289", "madde_no": ["ek 9", "ek 9/A"]}),
    _kaynak(
        "wada", "WADA: Dünya Dopingle Mücadele Ajansı (Kod ve uluslararası standartlar; yalnız bağlantı)",
        "WADA (World Anti-Doping Agency)", "devlet kaynağı değil, Dünya Dopingle Mücadele Ajansı",
        [{"ad": "WADA", "url": "https://www.wada-ama.org"}],
        {"tr": "WADA'nın sitesi Arthur'un açık istemci adına güvenlik duvarı sınaması döndürüyor; Arthur sınamayı "
               "aşmaz.",
         "az": "WADA-nın saytı Arthur-un açıq müştəri adına təhlükəsizlik divarı yoxlaması qaytarır; Arthur yoxlamanı "
               "keçmir.",
         "en": "WADA's site answers Arthur's open client name with a firewall challenge; Arthur does not get past it."},
        "Doping kuralları. Yalnız bağlantı. Doping kararlarına itiraz CAS'ta görülür (kurum='cas').",
        ilgili="Doping kararına karşı CAS'a başvurulur: kurum_karari_ara(kurum='cas', query=<taraf ya da karar no>)."),
    _kaynak(
        "tdmk", "Türkiye Dopingle Mücadele Komisyonu (TDMK; yalnız bağlantı)",
        "Türkiye Milli Olimpiyat Komitesi Dopingle Mücadele Komisyonu",
        "devlet kaynağı değil, Türkiye Milli Olimpiyat Komitesi bünyesinde komisyon",
        [{"ad": "TDMK", "url": "https://www.tdmk.org.tr"},
         {"ad": "TFF sık sorulan sorular (ulusal dopingle mücadele kuruluşu)", "url": _TFF % 1678}],
        {"tr": "Komisyonun sitesi bu sunucudan okunmuyor (06.12.2026'da alan adı çözülmedi). Doping ihlallerinde "
               "uygulanacak mevzuat için Spor Disiplin Yönetmeliği m. 52'yi tr_mevzuat_madde_getir ile okuyun.",
         "az": "Komissiyanın saytı bu serverdən oxunmur (06.12.2026-da domen adı həll olunmadı). Dopinq pozuntularında "
               "tətbiq olunan qaydalar üçün İdman İntizam Əsasnaməsinin 52-ci maddəsini tr_mevzuat_madde_getir ilə "
               "oxuyun.",
         "en": "The commission's site cannot be read from this server (its domain did not resolve on 06.12.2026). For "
               "the rules that apply to doping violations, read Art. 52 of the Sports Disciplinary Regulation with "
               "tr_mevzuat_madde_getir."},
        "Ulusal doping kuralları ve cezaları. Yalnız bağlantı.",
        dayanak={"arac": "tr_mevzuat_madde_getir", "mevzuat_id": "105516", "madde_no": ["52"],
                 "ad": "Spor Disiplin Yönetmeliği"}),
]
