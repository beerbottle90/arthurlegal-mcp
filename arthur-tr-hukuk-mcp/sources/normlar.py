"""Normlar hiyerarşisi, üç dilde, tek yerde: terimler, kademe tablosu, dayanak okuma ve uyarılar.

Kurum kaynakları (BDDK, T085) terimleri buradan alır; mevzuat ve Resmî Gazete araçları (T064) her kayda
``kademe`` alanını buradan yazar; SYSTEM_PROMPT (T065) aynı terimleri kullanır. Böylece aynı kavram her
yüzeyde aynı sözcükle görünür.

AZ terimleri Azerbaycan Normativ hüquqi aktlar haqqında Konstitusiya Qanunu'ndan (21-IVKQ, e-qanun 21300):
m. 1.0.27 bir normun ötekilere göre üstünlüğünü ya da bağlılığını belirleyen niteliğe "hüquqi qüvvə" der,
m. 2 ve m. 6 sıralamayı "normativ hüquqi aktların iyerarxiyası" diye anar (Kalite T085 r2, PM 07.12).

Kademe tahminle doldurulmaz. Üç resmî kaynaktan biri okunur: Bedesten'in tür alanı (``mevzuatTur.name``),
kaydın resmî adı (Anayasa Bedesten'de KANUN türünde, 2709 "TÜRKİYE CUMHURİYETİ ANAYASASI" adıyla kayıtlı) ya
da Resmî Gazete fihristinin bölüm başlığı. Kaynaklar çelişirse önce RG, sonra Bedesten (``birlestir``).
Hiçbiri kademeyi söylemiyorsa ``kademe: belirsiz`` yazılır ve KB uyarısı çıkar.

Anayasa atıfları 28.12.2026'da ``tr_mevzuat_madde_getir(number="2709")`` ile canlı çekilen metinden yazıldı
(m. 11, 90/5, 104/17, 115 mülga, 119, 124).
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, Dict, Iterable, List, Optional, Tuple

from textx import tr_fold

DILLER = ("tr", "az", "en")

# Alanın adı ve değeri Türkçe kalır (``kademe``, ``"belirsiz"``); kullanıcıya görünen metin bu sözcüklerle yazılır.
KADEME: Dict[str, str] = {"tr": "kademe", "az": "hüquqi qüvvə", "en": "tier"}
BELIRSIZ: Dict[str, str] = {"tr": "belirsiz", "az": "müəyyən edilməyib", "en": "undetermined"}
HIYERARSI: Dict[str, str] = {"tr": "normlar hiyerarşisi", "az": "normativ hüquqi aktların iyerarxiyası",
                             "en": "hierarchy of norms"}
UYARI: Dict[str, str] = {"tr": "UYARI", "az": "XƏBƏRDARLIQ", "en": "WARNING"}
NOT: Dict[str, str] = {"tr": "NOT", "az": "QEYD", "en": "NOTE"}


def kademe_belirsiz(dil: str) -> str:
    """Belirsiz kademe uyarısının başı, istenen dilde (TR: UYARI: kademe: belirsiz.)."""
    return "%s: %s: %s." % (UYARI[dil], KADEME[dil], BELIRSIZ[dil])


# --------------------------------------------------------------------------- #
# Kademe tablosu                                                               #
# --------------------------------------------------------------------------- #
# ``kademe`` alanının değeri ``tr``'dir (BDDK satırlarıyla aynı sözcükler: "kanun", "yönetmelik",
# "adsız düzenleyici işlem"); ``sira`` küçükten büyüğe üstten alta; ``aciklama`` kademenin kapsamı;
# ``atif`` kademenin Anayasa'daki yeri.
KADEMELER: Tuple[Dict[str, Any], ...] = (
    {"kod": "anayasa", "sira": 1, "atif": "Anayasa m. 11",
     "tr": "Anayasa", "az": "Konstitusiya", "en": "Constitution",
     "aciklama": {"tr": "Anayasa", "az": "Konstitusiya", "en": "Constitution"}},
    {"kod": "andlasma", "sira": 2, "atif": "Anayasa m. 90/5",
     "tr": "milletlerarası andlaşma", "az": "beynəlxalq müqavilə", "en": "international treaty",
     "aciklama": {"tr": "usulüne göre yürürlüğe konulmuş milletlerarası andlaşma (kanun hükmünde)",
                  "az": "qaydasına uyğun qüvvəyə minmiş beynəlxalq müqavilə (qanun qüvvəsində)",
                  "en": "international treaty duly put into effect (has the force of statute)"}},
    {"kod": "kanun", "sira": 3, "atif": "Anayasa m. 119",
     "tr": "kanun", "az": "qanun", "en": "statute",
     "aciklama": {"tr": "kanun ve kanun hükmündeki normlar (kanun, KHK, olağanüstü hal CBK'sı)",
                  "az": "qanun və qanun qüvvəsində olan normalar (qanun, KHK, fövqəladə vəziyyət CBK'sı)",
                  "en": "statutes and norms with the force of statute (statute, decree law, state of "
                        "emergency Presidential Decree)"}},
    {"kod": "olagan_cbk", "sira": 4, "atif": "Anayasa m. 104/17",
     "tr": "olağan CBK", "az": "adi CBK", "en": "ordinary Presidential Decree",
     "aciklama": {"tr": "olağan Cumhurbaşkanlığı kararnamesi", "az": "adi Prezident kararnaməsi (CBK)",
                  "en": "ordinary Presidential Decree (CBK)"}},
    {"kod": "tuzuk", "sira": 5, "atif": "Anayasa m. 115 (mülga)",
     "tr": "tüzük", "az": "tüzük (nizamnamə)", "en": "bylaw (tüzük)",
     "aciklama": {"tr": "tüzük (2017 öncesi)", "az": "tüzük (2017 ilindən əvvəl)", "en": "bylaw (before 2017)"}},
    {"kod": "yonetmelik", "sira": 6, "atif": "Anayasa m. 124",
     "tr": "yönetmelik", "az": "yönetmelik (əsasnamə)", "en": "regulation",
     "aciklama": {"tr": "yönetmelik (Cumhurbaşkanlığı, kurum ve üniversite yönetmeliği)",
                  "az": "yönetmelik (Prezident, qurum və universitet yönetmeliyi)",
                  "en": "regulation (Presidential, institutional and university regulations)"}},
    {"kod": "adsiz", "sira": 7, "atif": "",
     "tr": "adsız düzenleyici işlem", "az": "adsız tənzimləyici akt", "en": "unnamed regulatory act",
     "aciklama": {"tr": "adsız düzenleyici işlem (tebliğ, genelge, yönerge, Cumhurbaşkanı kararı)",
                  "az": "adsız tənzimləyici akt (tebliğ, genelge, yönerge, Prezident qərarı)",
                  "en": "unnamed regulatory act (communiqué, circular, directive, Presidential decision)"}},
    {"kod": "birel", "sira": 8, "atif": "",
     "tr": "birel işlem", "az": "fərdi akt", "en": "individual act",
     "aciklama": {"tr": "birel işlem (atama kararı gibi)", "az": "fərdi akt (təyinat qərarı kimi)",
                  "en": "individual act (such as an appointment decision)"}},
    {"kod": "belirsiz", "sira": None, "atif": "",
     "tr": BELIRSIZ["tr"], "az": BELIRSIZ["az"], "en": BELIRSIZ["en"],
     "aciklama": dict(BELIRSIZ)},
)
_K: Dict[str, Dict[str, Any]] = {k["kod"]: k for k in KADEMELER}
SIRA: Dict[str, Optional[int]] = {k["tr"]: k["sira"] for k in KADEMELER}

# Kademeye bağlı notlar (kullanıcıya görünür, üç dilde). Metinler canlı çekilen madde metninden.
KADEME_NOTU: Dict[str, Dict[str, str]] = {
    "olagan_cbk": {
        "tr": "Anayasa m. 104/17: Cumhurbaşkanlığı kararnamesi ile kanunlarda farklı hükümler bulunması halinde, "
              "kanun hükümleri uygulanır. Türkiye Büyük Millet Meclisinin aynı konuda kanun çıkarması durumunda, "
              "Cumhurbaşkanlığı kararnamesi hükümsüz hale gelir.",
        "az": "Konstitusiya m. 104/17: Prezident kararnaməsi ilə qanunlarda fərqli müddəalar olduqda qanun "
              "müddəaları tətbiq edilir. Türkiyə Böyük Millət Məclisi eyni məsələ üzrə qanun qəbul etdikdə "
              "Prezident kararnaməsi qüvvəsini itirir.",
        "en": "Constitution Art. 104/17: where a Presidential Decree and a statute contain different provisions, "
              "the statute applies. Where the Grand National Assembly enacts a statute on the same matter, the "
              "Presidential Decree becomes null and void."},
    "tuzuk": {
        "tr": "Tüzüklerin dayanağı olan Anayasa m. 115, 21/1/2017 tarihli 6771 sayılı Kanunun 16 ncı maddesiyle "
              "mülgadır; yeni tüzük çıkmaz. Yürürlükteki tüzük kendi kademesindedir: kanun ve olağan CBK'nın "
              "altında, yönetmeliğin üstünde.",
        "az": "Tüzüklərin əsası olan Konstitusiya m. 115, 21/1/2017 tarixli 6771 saylı Qanunun m. 16 ilə "
              "ləğv edilib; yeni tüzük qəbul edilmir. Qüvvədə olan tüzük öz pilləsindədir: qanun və "
              "adi CBK pilləsindən aşağı, yönetmelik pilləsindən yuxarı.",
        "en": "Article 115 of the Constitution, the basis of bylaws, was repealed by Article 16 of Law No. 6771 "
              "of 21/1/2017; no new bylaw is issued. A bylaw in force keeps its own tier: below statutes and "
              "ordinary Presidential Decrees, above regulations."},
    "andlasma": {
        "tr": "Anayasa m. 90/5: Usulüne göre yürürlüğe konulmuş milletlerarası andlaşmalar kanun hükmündedir.",
        "az": "Konstitusiya m. 90/5: Qaydasına uyğun qüvvəyə minmiş beynəlxalq müqavilələr qanun qüvvəsindədir.",
        "en": "Constitution Art. 90/5: international treaties duly put into effect have the force of statute."},
    "temel_hak": {
        "tr": "Anayasa m. 90/5 son cümle: Usulüne göre yürürlüğe konulmuş temel hak ve özgürlüklere ilişkin "
              "milletlerarası andlaşmalarla kanunların aynı konuda farklı hükümler içermesi nedeniyle çıkabilecek "
              "uyuşmazlıklarda milletlerarası andlaşma hükümleri esas alınır.",
        "az": "Konstitusiya m. 90/5, son cümlə: qaydasına uyğun qüvvəyə minmiş əsas hüquq və azadlıqlara dair "
              "beynəlxalq müqavilələrlə qanunlar eyni məsələ üzrə fərqli müddəalar ehtiva etdikdə yarana biləcək "
              "mübahisələrdə beynəlxalq müqavilənin müddəaları əsas götürülür.",
        "en": "Constitution Art. 90/5, last sentence: in disputes arising because duly effected international "
              "treaties on fundamental rights and freedoms and statutes contain different provisions on the same "
              "matter, the provisions of the international treaty prevail."},
    "ohal": {
        "tr": "Resmî ad olağanüstü hali anıyor. Olağanüstü hal CBK'sı kanun hükmündedir (Anayasa m. 119); resmî "
              "kaynak olağan ve olağanüstü hal kararnamesini ayırmadığı için kademe yazılmadı.",
        "az": "Rəsmi adda fövqəladə vəziyyət çəkilir. Fövqəladə vəziyyət CBK'sı qanun qüvvəsindədir (Konstitusiya "
              "m. 119); rəsmi mənbə adi və fövqəladə kararnaməni ayırmadığı üçün pillə yazılmadı.",
        "en": "The official title mentions a state of emergency. A state of emergency Presidential Decree has the "
              "force of statute (Constitution Art. 119); the official source does not separate ordinary and "
              "emergency decrees, so no tier was written."},
    "anayasa_degisikligi": {
        "tr": "Resmî adı Anayasayı değiştiren kanun olduğunu söylüyor; değişiklik Anayasa metnine işlenir.",
        "az": "Rəsmi ad bunun Konstitusiyanı dəyişdirən qanun olduğunu göstərir; dəyişiklik Konstitusiya mətninə "
              "daxil edilir.",
        "en": "The official title says this statute amends the Constitution; the amendment becomes part of the "
              "constitutional text."},
}

# --------------------------------------------------------------------------- #
# Uyarılar (kullanıcıya görünen her uyarı üç dilde; uc_dil.alanlar biçimi)     #
# --------------------------------------------------------------------------- #
# {0}: uyarının işaret ettiği adres ya da tarih.
UYARILAR: Dict[str, Dict[str, str]] = {
    "KB": {"tr": kademe_belirsiz("tr") + " Kaydın %sndeki yeri resmî kaynaktan (Bedesten tür alanı, resmî ad, "
                 "Resmî Gazete bölüm başlığı) çıkarılamadı; Resmî Gazete künyesinden teyit ediniz: {0}"
                 % HIYERARSI["tr"],
           "az": kademe_belirsiz("az") + " Qeydin %snda yeri rəsmi mənbədən (Bedesten növ sahəsi, rəsmi ad, "
                 "Rəsmi Qəzet bölmə başlığı) müəyyən edilmədi; Rəsmi Qəzet rekvizitlərindən təsdiq edin: {0}"
                 % HIYERARSI["az"],
           "en": kademe_belirsiz("en") + " The record's place in the %s could not be derived from an official "
                 "source (Bedesten type field, official title, Official Gazette section heading); verify it "
                 "against the Official Gazette reference: {0}" % HIYERARSI["en"]},
    "YD": {"tr": "UYARI: yürürlükte değil. Bu kayıt mülga ya da yürürlükten kalkmış hükümleri taşır; güncel hüküm "
                 "için yürürlükteki metni okuyunuz.",
           "az": "XƏBƏRDARLIQ: qüvvədə deyil. Bu qeyd ləğv edilmiş və ya qüvvədən düşmüş müddəaları ehtiva edir; "
                 "cari müddəa üçün qüvvədə olan mətni oxuyun.",
           "en": "WARNING: not in force. This record carries repealed or expired provisions; read the text in "
                 "force for the current rule."},
    "TH": {"tr": "UYARI: temel hak niteliği: belirsiz. Bu andlaşmanın temel hak ve özgürlüklere ilişkin olduğu "
                 "resmî künyesiyle listelenmiş andlaşmalardan çıkarılamadı; kanunla çatışmada Anayasa m. 90/5 son "
                 "cümlesinin uygulanıp uygulanmayacağını avukat değerlendirir.",
           "az": "XƏBƏRDARLIQ: əsas hüquq xarakteri: müəyyən edilməyib. Bu müqavilənin əsas hüquq və azadlıqlara "
                 "dair olduğu rəsmi rekvizitləri ilə siyahıya alınmış müqavilələrdən müəyyən edilmədi; qanunla "
                 "ziddiyyətdə Konstitusiya m. 90/5 son cümləsinin tətbiq olunub olunmayacağını "
                 "vəkil qiymətləndirir.",
           "en": "WARNING: fundamental rights character: undetermined. This treaty is not on the list of treaties "
                 "identified by their official references as concerning fundamental rights and freedoms; whether "
                 "the last sentence of Constitution Art. 90/5 applies in a conflict with a statute is for the "
                 "lawyer to assess."},
    "DO": {"tr": "UYARI: dayanak okunamadı. Kaydın Dayanak maddesi ya da resmî metindeki dayanak cümlesi bu "
                 "yanıtta okunamadı; alt normu dayandığı üst normla birlikte göstermek için metni okuyunuz.",
           "az": "XƏBƏRDARLIQ: hüquqi əsas oxunmadı. Qeydin Dayanak maddəsi və ya rəsmi mətndəki əsas cümləsi bu "
                 "cavabda oxunmadı; alt normanı əsaslandığı üst normla birlikdə göstərmək üçün mətni oxuyun.",
           "en": "WARNING: legal basis could not be read. The record's Dayanak article or the basis sentence in the "
                 "official text was not read in this answer; read the text to show the lower norm together with "
                 "the higher norm it rests on."},
    "AS": {"tr": "UYARI: aykırılık şüphesi. Alt norm üst normu daraltıyor ya da genişletiyor görünüyor; bu kesin "
                 "hüküm değildir, değerlendirme avukatındır.",
           "az": "XƏBƏRDARLIQ: uyğunsuzluq şübhəsi. Alt norma üst normanı daraldır və ya genişləndirir kimi "
                 "görünür; bu qəti hökm deyil, qiymətləndirmə vəkilə aiddir.",
           "en": "WARNING: suspected conflict. The lower norm appears to narrow or widen the higher norm; this is "
                 "not a definitive finding, the assessment is the lawyer's."},
    "LG": {"tr": "NOT: alt norm kişi lehine ek bir güvence getiriyor; bu norm kendiliğinden geçersiz sayılmaz.",
           "az": "QEYD: alt norma şəxsin xeyrinə əlavə təminat gətirir; bu norma özlüyündə etibarsız sayılmır.",
           "en": "NOTE: the lower norm adds a safeguard in the person's favour; it is not void on that account."},
    "AK": {"tr": "NOT: aynı kademede çatışma. Sonraki hüküm işareti Resmî Gazete tarihinden konur; özel hüküm "
                 "değerlendirmesi modelin değerlendirmesidir. İki ölçüt ters yöne gidiyorsa seçim yapılmaz, iki "
                 "hüküm yan yana konur: karar avukatındır.",
           "az": "QEYD: eyni pillədə ziddiyyət. Sonrakı müddəa işarəsi Rəsmi Qəzet tarixindən qoyulur; xüsusi "
                 "müddəa qiymətləndirməsi modelin qiymətləndirməsidir. İki meyar əks istiqamətə gedirsə seçim "
                 "edilmir, iki müddəa yanaşı qoyulur: qərar vəkilə aiddir.",
           "en": "NOTE: conflict within one tier. The later provision mark comes from Official Gazette dates; the "
                 "special provision assessment is the model's own. Where the two criteria point in opposite "
                 "directions no choice is made, both provisions are set side by side: the decision is the "
                 "lawyer's."},
    "IP": {"tr": "UYARI: iptal. Bu hükmün dipnotta belirtilen kısmı Anayasa Mahkemesi kararıyla iptal edilmiş ve "
                 "iptal yürürlüğe girmiştir; iptal edilen kısım yürürlükte değildir, yürürlükteki hüküm gibi atıf "
                 "yapmayınız.",
           "az": "XƏBƏRDARLIQ: ləğv (iptal). Bu müddəanın qeyddə göstərilən hissəsi Konstitusiya Məhkəməsinin "
                 "qərarı ilə ləğv edilib və ləğv qüvvəyə minib; ləğv edilən hissə qüvvədə deyil, ona qüvvədə olan "
                 "müddəa kimi istinad etməyin.",
           "en": "WARNING: annulled. The part of this provision named in the footnote was annulled by the "
                 "Constitutional Court and the annulment has taken effect; the annulled part is not in force, do "
                 "not cite it as a provision in force."},
    "IE": {"tr": "UYARI: iptal edildi, yürürlükten kalkacağı tarih {0}. Anayasa Mahkemesi iptalin yürürlüğe "
                 "gireceği tarihi ertelemiştir (Anayasa m. 153/3); hüküm o tarihe kadar uygulanır, o tarihten "
                 "sonrası için yürürlükte değildir.",
           "az": "XƏBƏRDARLIQ: ləğv edilib, qüvvədən düşəcəyi tarix {0}. Konstitusiya Məhkəməsi ləğvin qüvvəyə "
                 "minəcəyi tarixi təxirə salıb (Konstitusiya m. 153/3); müddəa həmin tarixə qədər tətbiq olunur, "
                 "həmin tarixdən sonra qüvvədə deyil.",
           "en": "WARNING: annulled, to cease to have effect on {0}. The Constitutional Court deferred the date on "
                 "which the annulment takes effect (Constitution Art. 153/3); the provision applies until that "
                 "date and is not in force after it."},
    "IT": {"tr": "UYARI: iptal edildi; iptalin yürürlüğe gireceği tarih bu yanıtta okunamadı. Anayasa Mahkemesi "
                 "kararından ve Resmî Gazete yayımından teyit ediniz: {0}",
           "az": "XƏBƏRDARLIQ: ləğv edilib; ləğvin qüvvəyə minəcəyi tarix bu cavabda oxunmadı. Konstitusiya "
                 "Məhkəməsinin qərarından və Rəsmi Qəzetdəki dərcindən təsdiq edin: {0}",
           "en": "WARNING: annulled; the date on which the annulment takes effect could not be read in this "
                 "answer. Verify it against the Constitutional Court decision and its Official Gazette "
                 "publication: {0}"},
    "BB": {"tr": "UYARI: bağlayıcılık: belirsiz. Kararın bağlayıcı olup olmadığı kaynağın kendi alanlarından "
                 "(mahkeme, daire, kurul) çıkarılamadı; karar metninden ve Resmî Gazete yayımından teyit ediniz.",
           "az": "XƏBƏRDARLIQ: məcburilik: müəyyən edilməyib. Qərarın məcburi olub olmadığı mənbənin öz "
                 "sahələrindən (məhkəmə, kollegiya, şura) müəyyən edilmədi; qərarın mətnindən və Rəsmi Qəzetdəki "
                 "dərcindən təsdiq edin.",
           "en": "WARNING: binding force: undetermined. Whether the decision is binding could not be derived from "
                 "the source's own fields (court, chamber, board); verify it against the decision text and its "
                 "Official Gazette publication."},
}


# --------------------------------------------------------------------------- #
# Kademe çıkarma                                                               #
# --------------------------------------------------------------------------- #
# Bedesten tür alanı -> kademe kodu. MULGA'nın kademesi tür alanından çıkmaz; resmî addan okunur.
BEDESTEN_TUR: Dict[str, str] = {
    "KANUN": "kanun", "KHK": "kanun", "CB_KARARNAME": "olagan_cbk", "TUZUK": "tuzuk",
    "CB_YONETMELIK": "yonetmelik", "YONETMELIK": "yonetmelik", "KKY": "yonetmelik", "UY": "yonetmelik",
    "TEBLIGLER": "adsiz", "CB_GENELGE": "adsiz", "CB_KARAR": "adsiz",
}

# RG fihristinin bölüm başlığı (tr_fold edilmiş, tam eşleşme) -> kademe kodu.
RG_BOLUM: Dict[str, str] = {
    "kanun": "kanun", "kanunlar": "kanun",
    "kanun hukmunde kararname": "kanun", "kanun hukmunde kararnameler": "kanun",
    "milletlerarasi andlasma": "andlasma", "milletlerarasi andlasmalar": "andlasma",
    "milletlerarasi anlasma": "andlasma", "milletlerarasi anlasmalar": "andlasma",
    "cumhurbaskanligi kararnamesi": "olagan_cbk", "cumhurbaskanligi kararnameleri": "olagan_cbk",
    "tuzuk": "tuzuk", "tuzukler": "tuzuk",
    "yonetmelik": "yonetmelik", "yonetmelikler": "yonetmelik",
    "cumhurbaskanligi yonetmeligi": "yonetmelik", "cumhurbaskanligi yonetmelikleri": "yonetmelik",
    "teblig": "adsiz", "tebligler": "adsiz", "genelge": "adsiz", "genelgeler": "adsiz",
    "yonerge": "adsiz", "yonergeler": "adsiz",
    "cumhurbaskani karari": "adsiz", "cumhurbaskani kararlari": "adsiz",
    "atama karari": "birel", "atama kararlari": "birel",
}
# Yargı Bölümü (karar) ve İlân Bölümü kalemleri mevzuat kaydı değildir; kademe yazılmaz (kararın bağlayıcılığı
# ayrı alandır).
RG_YARGI = re.compile(r"^(?:yargi bolumu|ilan bolumu|(?:anayasa mahkemesi|yargitay|danistay|uyusmazlik mahkemesi|"
                      r"yuce divan)(?:nin)?\s+karar(?:i|lari)?)$")

ANAYASA_ADI = "turkiye cumhuriyeti anayasasi"
_ANAYASA_DEGISIKLIGI = re.compile(r"\banayasas[iı]nda\s+degisiklik\b")
_OHAL = re.compile(r"olaganustu\s+hal")
# Resmî addaki tür sözcüğü (tr_fold edilmiş). Adın sonundaki ilk tür sözcüğü kademeyi verir.
_AD_TURU: Tuple[Tuple[re.Pattern, str], ...] = (
    (re.compile(r"kanun hukmunde kararname(?:si|ler)?\b"), "kanun"),
    (re.compile(r"cumhurbaskanligi kararnamesi\b"), "olagan_cbk"),
    (re.compile(r"\b(?:kanun|kanunu)\b"), "kanun"),
    (re.compile(r"\b(?:tuzuk|tuzugu)\b"), "tuzuk"),
    (re.compile(r"\b(?:yonetmelik|yonetmeligi)\b"), "yonetmelik"),
    (re.compile(r"\b(?:teblig|tebligi|genelge|genelgesi|yonerge|yonergesi)\b"), "adsiz"),
)
_SON_PARANTEZ = re.compile(r"\s*\([^()]*\)\s*$")


def _ad_kodu(ad: str) -> Optional[str]:
    """Resmî addaki tür sözcüğünden kademe kodu: adın sonundaki tür sözcüğü ("... Kanununun Uygulanmasına
    İlişkin Yönetmelik" yönetmeliktir). Sondaki parantez (Seri No, Sıra No) atılır. Bulunamazsa None."""
    k = " ".join(tr_fold(ad or "").split())
    while _SON_PARANTEZ.search(k):
        k = _SON_PARANTEZ.sub("", k)
    en_son, kod = -1, None
    for desen, kd in _AD_TURU:
        for m in desen.finditer(k):
            # Aynı yerde başlayan uzun eşleşme (kanun hükmünde kararname) kısa olana (kanun) üstün gelir.
            if m.start() > en_son or (m.start() == en_son and kod == "kanun" and kd != "kanun"):
                en_son, kod = m.start(), kd
    if kod is not None and en_son + 40 < len(k):
        # Tür sözcüğü adın sonunda değilse ("Kanun ile ilgili Karar") ad kademeyi söylemiyor.
        return None
    return kod


def _alan(kod: str, kaynak: str, notlar: Iterable[str] = ()) -> Dict[str, Any]:
    k = _K[kod]
    out: Dict[str, Any] = {"kademe": k["tr"], "kademe_sira": k["sira"],
                           "kademe_diller": {d: k[d] for d in DILLER},
                           "kademe_aciklamasi": dict(k["aciklama"]),
                           "kademe_kaynagi": kaynak}
    if k["atif"]:
        out["kademe_atfi"] = k["atif"]
    notlar = [n for n in notlar if n in KADEME_NOTU]
    if not notlar and kod in KADEME_NOTU:
        notlar = [kod]
    if notlar:
        out["kademe_notu"] = {d: " ".join(KADEME_NOTU[n][d] for n in notlar) for d in DILLER}
    if kod == "belirsiz":
        out["uyari_kodlari"] = ["KB"]
    return out


def kademe_bedesten(tur: Any, ad: Any, numara: Any = None) -> Dict[str, Any]:
    """Bedesten kaydının kademesi: tür alanından; Anayasa, MULGA ve tür alanı boş kayıtta resmî addan."""
    tur = str(tur or "").strip().upper()
    ad_k = " ".join(tr_fold(str(ad or "")).split())
    if tur in ("KANUN", "") and ad_k == ANAYASA_ADI:
        return _alan("anayasa", "resmî ad: TÜRKİYE CUMHURİYETİ ANAYASASI (Bedesten tür alanı %s)" % (tur or "boş"))
    if tur == "CB_KARARNAME" and _OHAL.search(ad_k):
        return _alan("belirsiz", "Bedesten tür alanı: CB_KARARNAME; resmî ad olağanüstü hali anıyor", ["ohal"])
    kod = BEDESTEN_TUR.get(tur)
    if kod:
        out = _alan(kod, "Bedesten tür alanı: %s" % tur)
        if kod == "kanun" and _ANAYASA_DEGISIKLIGI.search(ad_k):
            out = _alan("anayasa", "resmî ad: Anayasa değişikliği (Bedesten tür alanı %s)" % tur,
                        ["anayasa_degisikligi"])
        return out
    kod = _ad_kodu(str(ad or ""))
    if kod:
        out = _alan(kod, "resmî ad (Bedesten tür alanı %s)" % (tur or "boş"))
        if tur == "MULGA":
            out["uyari_kodlari"] = ["YD"]
        return out
    out = _alan("belirsiz", "Bedesten tür alanı: %s; resmî ad türü söylemiyor" % (tur or "boş"))
    if tur == "MULGA":
        out["uyari_kodlari"] = ["KB", "YD"]
    return out


def kademe_rg(bolum: Any, baslik: Any = "") -> Optional[Dict[str, Any]]:
    """RG fihrist kaleminin kademesi, bölüm başlığından. Yargı Bölümü kalemi (karar) için None."""
    b = " ".join(tr_fold(str(bolum or "")).split())
    if RG_YARGI.match(b):
        return None
    kod = RG_BOLUM.get(b)
    bas_k = " ".join(tr_fold(str(baslik or "")).split())
    if kod == "kanun" and _ANAYASA_DEGISIKLIGI.search(bas_k):
        return _alan("anayasa", "RG bölüm başlığı: %s; resmî ad: Anayasa değişikliği" % bolum,
                     ["anayasa_degisikligi"])
    if kod == "olagan_cbk" and _OHAL.search(bas_k):
        return _alan("belirsiz", "RG bölüm başlığı: %s; resmî ad olağanüstü hali anıyor" % bolum, ["ohal"])
    if kod:
        return _alan(kod, "RG bölüm başlığı: %s" % bolum)
    return _alan("belirsiz", "RG bölüm başlığı: %s" % (bolum or "yok"))


# RG belge sayfasının üst bilgisinden sonraki tür başlığı ("Sayı : 32965" satırından sonra "YÖNETMELİK").
_RG_BELGE_BASLIGI = re.compile(r"Say[ıi]\s*:\s*\d+(?:\s*\(\s*M[üu]kerrer\s*\))?\s*\n+\s*([^\n]{3,60})\n")


def kademe_rg_metin(metin: str) -> Optional[Dict[str, Any]]:
    """RG belge sayfasının kademesi, belgenin kendi tür başlığından; okunamazsa belirsiz. Yargı ve İlân
    Bölümü belgesi (karar, ilan) için None."""
    m = _RG_BELGE_BASLIGI.search((metin or "")[:1500])
    if m:
        baslik = m.group(1).strip()
        sonuc = kademe_rg(baslik)
        if sonuc is None:
            return None
        if sonuc["kademe"] != BELIRSIZ["tr"]:
            sonuc["kademe_kaynagi"] = "RG belgesinin tür başlığı: %s" % baslik
            return sonuc
    return _alan("belirsiz", "RG belgesinin tür başlığı okunamadı")


def rg_belge_basligi(metin: str) -> str:
    """RG belge sayfasının tür başlığı ("Sayı : N" satırından sonraki satır); yoksa boş."""
    m = _RG_BELGE_BASLIGI.search((metin or "")[:1500])
    return m.group(1).strip() if m else ""


def birlestir(rg: Optional[Dict[str, Any]], bedesten: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """İki kaynağın kademesi: belirsiz olmayan RG önce, sonra Bedesten (06.12 kaynak önceliği). Çelişki
    ``kademe_celiskisi`` alanında görünür."""
    adaylar = [a for a in (rg, bedesten) if a and a.get("kademe") != BELIRSIZ["tr"]]
    if not adaylar:
        return rg or bedesten
    secilen = dict(adaylar[0])
    if len(adaylar) == 2 and adaylar[0]["kademe"] != adaylar[1]["kademe"]:
        secilen["kademe_celiskisi"] = {"rg": adaylar[0]["kademe"], "bedesten": adaylar[1]["kademe"],
                                       "uygulanan": "RG (kaynak önceliği: RG, Bedesten, KAYSİS)"}
    return secilen


# --------------------------------------------------------------------------- #
# Andlaşmalar                                                                  #
# --------------------------------------------------------------------------- #
# Temel hak ve özgürlüklere ilişkin andlaşmalar: yalnız resmî künyesiyle listelenenler (Ertuğ'un kararı,
# 28.12.2026: liste açık). Künye onay kanunundur (sayı, RG tarihi ve sayısı); kayıtlar ve kaynakları T064 yapım
# raporundan birebir: 13 kayıt TBMM kanun sayfasından, 1995 öncesi 6 kayıt Resmî Gazete arşiv PDF'inden.
# Her kayıt: ``ad`` (raporun adı; 1995 öncesi 6 kayıtta RG'deki resmî ad), ``desen`` (tr_fold edilmiş adda aranır; eski ve yeni adlar), ``haric`` (tutarsa
# kayıt tutmaz: listede olmayan protokol ya da benzer adlı andlaşma), ``kunye``, ``kaynak``.
TEMEL_HAK_LISTESI_ONAYLI = True
_TBMM_KAYNAK = "TBMM kanun sayfası (onay kanununun RG tarihi ve sayısıyla)"
_NOLU = r"\s*(?:no\s*\.?\s*'?\s*l[iu]|nolu|numarali|sayili)\s+(?:ek\s+)?protokol"
_NUMARALI_PROTOKOL = r"(?<![\d/.])\d{1,2}" + _NOLU + r"|protokol\s*(?:no\s*\.?|numara)\s*\d"
_EK_PROTOKOL = r"protokol"
_AIHS = (r"(?:insan\s+haklarini\s+ve\s+ana\s+hurriyetleri\s+koruma|insan\s+haklarinin\s+ve\s+temel\s+ozgurluklerin\s+"
         r"korunmas|avrupa\s+insan\s+haklari\s+sozlesme|\baihs\b)")
_COCUK = r"cocuk\s+haklarina\s+dair\s+sozlesme"
_SECMELI = r"(?:ihtiyari|secmeli)\s+protokol"
_ISKENCE_BM = r"iskenceye\s+ve\s+diger\s+zalimane"
_ISKENCE_AVRUPA = r"iskencenin\s+ve\s+gayri\s*insani\s+ya\s+da\s+kucultucu\s+ceza\s+veya\s+muamelenin\s+onlenmesine"
_CEDAW = r"(?:kadinlara\s+karsi\s+her\s+turlu\s+ayi?rimcilig|\bcedaw\b)"


def _protokol_no(n: str, soz: str) -> str:
    return r"(?:(?<![\d/.])%s|\b%s)%s|protokol\s*(?:no\s*\.?|numara)\s*%s(?!\d)" % (n, soz, _NOLU, n)


def _thk(ad: str, desen: str, haric: Optional[str], kunye: str, kaynak: str = _TBMM_KAYNAK) -> Dict[str, Any]:
    return {"ad": ad, "desen": re.compile(desen), "haric": re.compile(haric) if haric else None, "kunye": kunye,
            "kaynak": kaynak}


TEMEL_HAK_ANDLASMALARI: Tuple[Dict[str, Any], ...] = (
    _thk("Medeni ve Siyasi Haklar Sözleşmesi", r"medeni\s+ve\s+siyasi\s+haklar", _EK_PROTOKOL,
         "4868 sayılı onay kanunu, RG 18.06.2003, sayı 25142"),
    _thk("Ekonomik, Sosyal ve Kültürel Haklar Sözleşmesi", r"ekonomik\s*,?\s+sosyal\s+ve\s+kulturel\s+haklar",
         _EK_PROTOKOL, "4867 sayılı onay kanunu, RG 18.06.2003, sayı 25142"),
    _thk("Irk Ayrımcılığının Ortadan Kaldırılması Sözleşmesi", r"irk\s+ayi?rimcilig", _EK_PROTOKOL,
         "4750 sayılı onay kanunu, RG 09.04.2002, sayı 24721"),
    _thk("Engellilerin Haklarına İlişkin Sözleşme", r"engellilerin\s+haklarina", _EK_PROTOKOL,
         "5825 sayılı onay kanunu, RG 18.12.2008, sayı 27084"),
    _thk("Gözden Geçirilmiş Avrupa Sosyal Şartı", r"gozden\s+gecirilmis\s+avrupa\s+sosyal\s+sart", _EK_PROTOKOL,
         "5547 sayılı onay kanunu, RG 03.10.2006, sayı 26308"),
    _thk("Kişisel Verilerin Otomatik İşlenmesi Karşısında Bireylerin Korunması Sözleşmesi (108)",
         r"kisisel\s+verilerin\s+otomatik\s+isle\w*(?:\s+tabi\s+tutulmasi)?\s+karsisinda\s+bireylerin\s+korunmasi",
         _EK_PROTOKOL, "6669 sayılı onay kanunu, RG 18.02.2016, sayı 29628"),
    _thk("CEDAW İhtiyari Protokolü", _CEDAW + r".*" + _SECMELI, None,
         "4770 sayılı onay kanunu, RG 02.08.2002, sayı 24834"),
    _thk("Çocuk Hakları, silahlı çatışma İhtiyari Protokolü", _COCUK + r".*silahli\s+catisma", None,
         "4991 sayılı onay kanunu, RG 21.10.2003, sayı 25266"),
    _thk("Çocuk Hakları, çocuk satışı İhtiyari Protokolü", _COCUK + r".*cocuk\s+satis", None,
         "4755 sayılı onay kanunu, RG 14.05.2002, sayı 24755"),
    _thk("Çocuk Hakları, başvuru usulü İhtiyari Protokolü",
         _COCUK + r".*(?:basvuru|bildirim|iletisim)\w*\s+(?:usul|prosedur)", None,
         "6976 sayılı onay kanunu, RG 03.04.2017, sayı 30027"),
    _thk("BM İşkence Sözleşmesi İhtiyari Protokolü", _ISKENCE_BM + r".*" + _SECMELI, r"avrupa",
         "6167 sayılı onay kanunu, RG 12.03.2011, sayı 27872"),
    _thk("AİHS 15 No.lu Protokol", _AIHS + r".*(?:" + _protokol_no("15", r"on\s+bes") + ")", None,
         "6668 sayılı onay kanunu, RG 18.02.2016, sayı 29628"),
    _thk("AİHS 7 No.lu Protokol", _AIHS + r".*(?:" + _protokol_no("7", "yedi") + ")", None,
         "6684 sayılı onay kanunu, RG 25.03.2016, sayı 29664"),
    _thk("İnsan Haklarını ve Ana Hürriyetleri Koruma Sözleşmesi (AİHS) ve buna Ek Protokol", _AIHS,
         _NUMARALI_PROTOKOL + r"|" + _SECMELI, "6366 sayılı onay kanunu, RG 19.03.1954, sayı 8662",
         "https://www.resmigazete.gov.tr/arsiv/8662.pdf (kanun metni)"),
    _thk("Mültecilerin Hukuki Durumuna Dair Sözleşme (1951)", r"multecilerin\s+hukuki\s+durumuna", _EK_PROTOKOL,
         "359 sayılı onay kanunu, RG 05.09.1961, sayı 10898",
         "https://www.resmigazete.gov.tr/arsiv/10898.pdf (içindekiler)"),
    _thk("Kadınlara Karşı Her Türlü Ayırımcılığın Önlenmesi Sözleşmesi (CEDAW)", _CEDAW, _EK_PROTOKOL,
         "3232 sayılı onay kanunu, RG 25.06.1985, sayı 18792",
         "https://www.resmigazete.gov.tr/arsiv/18792.pdf (fihrist)"),
    _thk("İşkencenin ve Gayriinsanî ya da Küçültücü Ceza veya Muamelenin Önlenmesine Dair Avrupa Sözleşmesi",
         _ISKENCE_AVRUPA, _EK_PROTOKOL, "3411 sayılı onay kanunu, RG 26.02.1988, sayı 19737 (mükerrer)",
         "https://www.resmigazete.gov.tr/arsiv/19737_1.pdf (kanun metni)"),
    _thk("İşkenceye ve Diğer Zalimane, Gayriinsanî veya Küçültücü Muamele veya Cezaya Karşı BM Sözleşmesi",
         _ISKENCE_BM, _EK_PROTOKOL + r"|avrupa", "3441 sayılı onay kanunu, RG 29.04.1988, sayı 19799",
         "https://www.resmigazete.gov.tr/arsiv/19799.pdf (kanun metni)"),
    _thk("Çocuk Haklarına Dair Sözleşme", _COCUK, _EK_PROTOKOL, "4058 sayılı onay kanunu, RG 11.12.1994, sayı 22138",
         "https://www.resmigazete.gov.tr/arsiv/22138.pdf (içindekiler)"),
)


def temel_hak_niteligi(ad: Any) -> Dict[str, Any]:
    """Andlaşmanın temel hak niteliği: onaylı listedeki tek bir kayıtla tutuyorsa işaret ve m. 90/5 son cümle notu;
    tutmuyorsa ya da birden çok kayıtla tutuyorsa (ayırt edilemiyor) belirsiz."""
    k = " ".join(tr_fold(str(ad or "")).split())
    if TEMEL_HAK_LISTESI_ONAYLI and k:
        tutan = [a for a in TEMEL_HAK_ANDLASMALARI
                 if a["desen"].search(k) and not (a["haric"] and a["haric"].search(k))]
        if len(tutan) == 1:
            a = tutan[0]
            return {"temel_hak_niteligi": "temel hak ve özgürlüklere ilişkin",
                    "temel_hak_andlasmasi": {"ad": a["ad"], "kunye": a["kunye"], "kaynak": a["kaynak"]},
                    "temel_hak_notu": dict(KADEME_NOTU["temel_hak"])}
    return {"temel_hak_niteligi": BELIRSIZ["tr"], "uyari_kodlari": ["TH"]}


_ONAY_KANUNU = re.compile(r"(?:onaylanmasinin|katilmamizin|onaylanmasi(?:nin)?)\s+uygun\s+bulundugun")


def andlasma_onay_kanunu_mu(ad: Any) -> bool:
    """Kanunun resmî adı bir andlaşmanın onayını uygun bulduğunu söylüyor mu (Anayasa m. 90/1)."""
    return bool(_ONAY_KANUNU.search(" ".join(tr_fold(str(ad or "")).split())))


# --------------------------------------------------------------------------- #
# Dayanak                                                                      #
# --------------------------------------------------------------------------- #
DAYANAKLI = {"olagan_cbk", "tuzuk", "yonetmelik", "adsiz", "birel"}
_DAYANAK_BASLIGI = re.compile(r"(?im)^[ \t]*Dayanak[ \t]*:?[ \t]*\n+[ \t]*MADDE[ \t]+(\d+)[ \t]*[\-\u2013\u2014]?[ \t]*")
_SONRAKI_MADDE = re.compile(r"(?m)^[ \t]*(?:[^\n]{1,90}\n+[ \t]*)?MADDE[ \t]+\d+")
# Metindeki dayanak cümlesi: bir üst norma ad ya da numarayla atıf ("... sayılı ...", "Anayasanın ...") ve
# dayanak kalıbı ("dayanılarak hazırlanmıştır", "gereğince karar verilmiştir"). "Bu Karara dayanılarak
# çıkarılacak tebliğler" gibi alt normu anlatan cümle dayanak değildir; kalıp geçmiş zaman ister.
_DAYANAK_CUMLESI = re.compile(
    r"[^.\n]{0,400}?(?:\d+\s+say[ıi]l[ıi]|Anayasa)[^.\n]{0,400}?"
    r"(?:dayan[ıi]larak\s+(?:haz[ıi]rlanm[ıi][şs]t[ıi]r|[çc][ıi]kar[ıi]lm[ıi][şs]t[ıi]r|d[üu]zenlenmi[şs]tir)|"
    r"(?:gere[ğg]ince|uyar[ıi]nca|h[üu]k[üu]mlerine\s+g[öo]re)\s+karar\s+verilmi[şs]tir)[^.\n]{0,100}\.?", re.I)
# Bedesten künyesindeki dayanak satırı (tüzük): "Dayandığı Kanunun Tarihi : 22/9/1983 No : 2893".
_KUNYE_DAYANAK = re.compile(r"Dayand[ıi][ğg][ıi]\s+Kanunun\s+Tarihi\s*:\s*(\d{1,2}/\d{1,2}/\d{4})\s*No\s*:\s*(\d{1,5})",
                            re.I)
_UST_NORM = re.compile(r"(\d{3,5})\s+say[ıi]l[ıi]\s+((?:[^\s,;()]+\s+){0,14}?(?:Kanun|Kararname)\w*)", re.I)
_ANAYASA_ATFI = re.compile(r"Anayasa(?:'?n[ıi]n)?\s+\d{1,3}\s*\S*\s+(?:ve\s+\d{1,3}\s*\S*\s+)?maddeler?\w*", re.I)
DAYANAK_AZAMI = 700


def dayanak_gerekli(alan: Optional[Dict[str, Any]]) -> bool:
    """Kademe alanı alt kademeyi mi gösteriyor (olağan CBK, tüzük, yönetmelik, düzenleyici ya da birel işlem)."""
    return bool(alan) and alan.get("kademe") in {_K[k]["tr"] for k in DAYANAKLI}


def _ust_normlar(cumle: str) -> List[Dict[str, str]]:
    """Dayanak cümlesinin andığı üst normlar, yazıldığı gibi (numara ve tür cümleden; ad tamamlanmaz)."""
    ust: List[Dict[str, str]] = []
    am = _ANAYASA_ATFI.search(cumle)
    if am:
        ust.append({"tur": "Anayasa", "numara": "2709", "ifade": " ".join(am.group(0).split())})
    for u in _UST_NORM.finditer(cumle):
        ifade = " ".join(u.group(0).split())
        f = tr_fold(ifade)
        tur = ("KHK" if "kanun hukmunde kararname" in f else "CBK" if "cumhurbaskanligi kararname" in f
               else "Kararname" if "kararname" in f else "Kanun")
        if not any(x["numara"] == u.group(1) and x["tur"] == tur for x in ust):
            ust.append({"tur": tur, "numara": u.group(1), "ifade": ifade})
    return ust


def dayanak_oku(metin: Optional[str]) -> Dict[str, Any]:
    """Kaydın dayanağı, kendi metninden: önce "Dayanak" başlıklı madde, sonra künyedeki "Dayandığı Kanun"
    satırı (tüzük), sonra metindeki dayanak cümlesi ("... sayılı Kanunun ... maddesine dayanılarak
    hazırlanmıştır", "... gereğince karar verilmiştir"). Okunamazsa boş ``dayanak`` ve DO uyarısı."""
    metin = metin or ""
    m = _DAYANAK_BASLIGI.search(metin)
    cumle, kaynak = "", ""
    if m:
        govde = metin[m.end():m.end() + 3000]
        s = _SONRAKI_MADDE.search(govde)
        cumle = " ".join((govde[:s.start()] if s else govde).split())
        kaynak = "Dayanak maddesi (m. %s)" % m.group(1)
    if not cumle:
        k = _KUNYE_DAYANAK.search(metin[:3000])
        if k:
            cumle = "%s tarihli ve %s sayılı Kanun" % (k.group(1), k.group(2))
            kaynak = "künyedeki dayandığı kanun satırı"
            out: Dict[str, Any] = {"dayanak": cumle, "dayanak_kaynagi": kaynak,
                                   "dayanak_normlar": [{"tur": "Kanun", "numara": k.group(2), "ifade": cumle}]}
            return out
    if not cumle:
        c = _DAYANAK_CUMLESI.search(metin[:20000])
        if c:
            cumle = " ".join(c.group(0).split())
            kaynak = "resmî metindeki dayanak cümlesi"
    if not cumle:
        return {"dayanak": "", "dayanak_notu": "dayanak okunamadı", "uyari_kodlari": ["DO"]}
    if len(cumle) > DAYANAK_AZAMI:
        cumle = cumle[:DAYANAK_AZAMI].rsplit(" ", 1)[0] + " …"
    out = {"dayanak": cumle, "dayanak_kaynagi": kaynak}
    ust = _ust_normlar(cumle)
    if ust:
        out["dayanak_normlar"] = ust
    return out


# --------------------------------------------------------------------------- #
# Aynı kademede sonraki hüküm                                                  #
# --------------------------------------------------------------------------- #
def sonraki_hukum_isaretle(kayitlar: List[Dict[str, Any]], tarih_alani: str = "rg_date") -> bool:
    """Aynı kademedeki birden çok kayıtta en yeni RG tarihlisine ``sonraki_hukum: True`` koyar. Yalnız RG
    tarihinden; tarihi olmayan kayıt işaretlenmez, en yeni tarih birden çok kayıttaysa işaret konmaz.
    "Özel hüküm" burada değerlendirilmez. Bir işaret konduysa True."""
    gruplar: Dict[str, List[Dict[str, Any]]] = {}
    for r in kayitlar:
        kd = r.get("kademe")
        if kd and kd != BELIRSIZ["tr"] and str(r.get(tarih_alani) or "")[:10]:
            gruplar.setdefault(kd, []).append(r)
    konuldu = False
    for liste in gruplar.values():
        if len(liste) < 2:
            continue
        en = max(str(r[tarih_alani])[:10] for r in liste)
        enler = [r for r in liste if str(r[tarih_alani])[:10] == en]
        if len(enler) == 1:
            enler[0]["sonraki_hukum"] = True
            konuldu = True
    return konuldu


# --------------------------------------------------------------------------- #
# İçtihadın bağlayıcılığı                                                      #
# --------------------------------------------------------------------------- #
# Alan ``baglayicilik``; değeri Türkçe kalır ("bağlayıcı", "yol gösterici", "belirsiz"). Bağlayıcılık tahminle
# doldurulmaz: kaynağın kendi alanından (Bedesten mahkeme ve daire alanı, Resmî Gazete bölüm başlığı ve fihrist
# başlığı, AYM kaynağı, karar metninin başlığı) okunur. Atıflar 28.12.2026'da tr_mevzuat_madde_getir ile canlı
# çekilen metinden (Anayasa m. 153, 2797 m. 45, 2575 m. 40).
BAGLAYICILIK: Dict[str, str] = {"tr": "bağlayıcılık", "az": "məcburilik", "en": "binding force"}
BAGLAYICILIK_DEGERLERI: Dict[str, Dict[str, str]] = {
    "baglayici": {"tr": "bağlayıcı", "az": "məcburi", "en": "binding"},
    "yol_gosterici": {"tr": "yol gösterici", "az": "istiqamətverici", "en": "persuasive"},
    "belirsiz": dict(BELIRSIZ),
}
BAGLAYICILIK_DAYANAGI: Dict[str, Dict[str, Any]] = {
    "aym": {"atif": "Anayasa m. 153/6",
            "metin": "Anayasa Mahkemesi kararları Resmî Gazetede hemen yayımlanır ve yasama, yürütme ve yargı "
                     "organlarını, idare makamlarını, gerçek ve tüzelkişileri bağlar."},
    "yargitay_ibk": {"atif": "2797 sayılı Yargıtay Kanunu m. 45/5",
                     "metin": "İçtihadı birleştirme kararları benzer hukuki konularda Yargıtay Genel Kurullarını, "
                              "dairelerini ve adliye mahkemelerini bağlar."},
    "danistay_ibk": {"atif": "2575 sayılı Danıştay Kanunu m. 40/4",
                     "metin": "Bu kararlara, Danıştay daire ve kurulları ile idari mahkemeler ve idare uymak "
                              "zorundadır."},
}
BAGLAYICILIK_NOTU: Dict[str, Dict[str, str]] = {
    "yol_gosterici": {
        "tr": "Yol gösterici: kanun bu karara bağlayıcılık tanımaz; içtihat olarak yol gösterir, somut olayda "
              "değerlendirme avukatındır.",
        "az": "İstiqamətverici: qanun bu qərara məcburilik tanımır; presedent kimi yol göstərir, konkret işdə "
              "qiymətləndirmə vəkilə aiddir.",
        "en": "Persuasive: the law gives this decision no binding force; it guides as case law, and the assessment "
              "in the case at hand is the lawyer's."},
    "bgk": {
        "tr": "Yargıtay Büyük Genel Kurulu içtihadı birleştirme dışındaki işlere de bakar; bu kararın içtihadı "
              "birleştirme kararı olup olmadığı daire adından çıkmaz, karar metninden teyit edilir (ictihat_getir).",
        "az": "Yargıtay Böyük Ümumi Şurası presedentlərin birləşdirilməsindən başqa işlərə də baxır; bu qərarın "
              "presedent birləşdirmə qərarı olub olmadığı kollegiyanın adından çıxmır, qərarın mətnindən təsdiq "
              "edilir (ictihat_getir).",
        "en": "The Grand General Assembly of the Court of Cassation also hears matters other than unification of "
              "case law; whether this decision is a unification decision does not follow from the chamber name "
              "and is verified from the decision text (ictihat_getir)."},
    "uyusmazlik": {
        "tr": "Uyuşmazlık Mahkemesi kararı: bağlayıcılığı bu araçta sınıflandırılmaz; kararın etkisini karar "
              "metninden ve kendi kanunundan değerlendiriniz.",
        "az": "Uyuşmazlık Mahkemesi qərarı: məcburiliyi bu alətdə təsnif edilmir; qərarın təsirini qərarın "
              "mətnindən və öz qanunundan qiymətləndirin.",
        "en": "Court of Jurisdictional Disputes decision: its binding force is not classified by this tool; assess "
              "its effect from the decision text and the court's own statute."},
}
_IBK_IZI = re.compile(r"ictiha(?:d|t)(?:i|lari|larin|in)?\s+birlestirme")
_BGK = re.compile(r"\bbuyuk\s+genel\s+kurul")


def _bag(deger: str, kaynak: str, dayanak: Optional[str] = None, notu: Optional[str] = None) -> Dict[str, Any]:
    out: Dict[str, Any] = {"baglayicilik": BAGLAYICILIK_DEGERLERI[deger]["tr"],
                           "baglayicilik_diller": dict(BAGLAYICILIK_DEGERLERI[deger]),
                           "baglayicilik_kaynagi": kaynak}
    if dayanak:
        out["baglayicilik_atfi"] = BAGLAYICILIK_DAYANAGI[dayanak]["atif"]
        out["baglayicilik_dayanagi"] = BAGLAYICILIK_DAYANAGI[dayanak]["metin"]
    if notu or deger == "yol_gosterici":
        out["baglayicilik_notu"] = dict(BAGLAYICILIK_NOTU[notu or "yol_gosterici"])
    if deger == "belirsiz":
        out["uyari_kodlari"] = ["BB"]
    return out


def _mahkeme(metin: str) -> str:
    f = tr_fold(metin or "")
    if "danistay" in f:
        return "danistay"
    if "yargitay" in f:
        return "yargitay"
    return ""


def baglayicilik_aym(kaynak: str = "Anayasa Mahkemesi kararı") -> Dict[str, Any]:
    """AYM kararı: bağlayıcı (Anayasa m. 153/6)."""
    return _bag("baglayici", kaynak, "aym")


def baglayicilik_ictihat(court_type: Any = "", court: Any = "", chamber: Any = "") -> Dict[str, Any]:
    """Bedesten satırı: daire adında içtihadı birleştirme kurulu geçiyorsa bağlayıcı (Yargıtay 2797 m. 45/5,
    Danıştay 2575 m. 40/4); Yargıtay Büyük Genel Kurulu belirsiz (metinden teyit); öteki daire ve mahkemeler yol
    gösterici; mahkeme alanı yoksa belirsiz."""
    daire = tr_fold(str(chamber or ""))
    mahkeme = _mahkeme("%s %s" % (court or "", court_type or ""))
    kaynak = "Bedesten mahkeme ve daire alanı"
    if _IBK_IZI.search(daire):
        mahkeme = mahkeme or _mahkeme(daire)
        if mahkeme:
            return _bag("baglayici", kaynak, mahkeme + "_ibk")
        return _bag("belirsiz", kaynak)
    if mahkeme == "yargitay" and _BGK.search(daire):
        return _bag("belirsiz", kaynak, notu="bgk")
    if court_type or court:
        return _bag("yol_gosterici", kaynak)
    return _bag("belirsiz", kaynak)


_BIRIM_SATIRI = re.compile(r"^\s*(.{3,120}?)\s+\d{4}\s*/\s*\d+\s*E\s*\.")


def baglayicilik_metin(metin: Any, court: Any = "") -> Optional[Dict[str, Any]]:
    """Bedesten karar metninin ilk satırından (\"22. Hukuk Dairesi 2013/2801 E. , 2013/3617 K.\") daire ya da kurul
    adı; mahkeme ``court``'tan ya da metnin başından (\"Y A R G I T A Y K A R A R I\" gibi aralıklı yazım dahil).
    İlk satır bu biçimde değilse None. Karar gövdesinde bir İBK'ya yapılan atıf sayılmaz, yalnız ilk satır okunur."""
    metin = str(metin or "")
    m = _BIRIM_SATIRI.match(metin.split("\n", 1)[0])
    if not m:
        return None
    birim = m.group(1)
    mahkeme = str(court or "") or {"yargitay": "Yargıtay", "danistay": "Danıştay"}.get(
        _mahkeme(re.sub(r"\s+", "", tr_fold(metin[:1500]))), "")
    out = baglayicilik_ictihat("", mahkeme, birim)
    out["baglayicilik_kaynagi"] = "karar metninin ilk satırı"
    return out


def baglayicilik_rg(bolum: Any, baslik: Any = "", ibk: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Resmî Gazete Yargı Bölümü kalemi: İBK (fihrist başlığından ``ibk_alanlari``) bağlayıcı, Anayasa Mahkemesi
    kararı bağlayıcı, Uyuşmazlık Mahkemesi kararı belirsiz (notlu), öteki yargı kararları yol gösterici. Yargı
    kalemi değilse None."""
    b = " ".join(tr_fold(str(bolum or "")).split())
    kaynak = "Resmî Gazete bölüm başlığı"
    if ibk:
        mahkeme = _mahkeme(ibk.get("mahkeme") or "") or _mahkeme("%s %s" % (bolum or "", baslik or ""))
        if mahkeme:
            return _bag("baglayici", "Resmî Gazete fihrist başlığı", mahkeme + "_ibk")
        return _bag("belirsiz", "Resmî Gazete fihrist başlığı")
    if not b or b == "ilan bolumu" or not RG_YARGI.match(b):
        return None
    if b.startswith("anayasa mahkemesi"):
        return baglayicilik_aym(kaynak)
    if b.startswith("uyusmazlik"):
        return _bag("belirsiz", kaynak, notu="uyusmazlik")
    if b.startswith(("yargitay", "danistay", "yuce divan")):
        return _bag("yol_gosterici", kaynak)
    return _bag("belirsiz", kaynak)


def baglayicilik_uyusmazlik() -> Dict[str, Any]:
    """Uyuşmazlık Mahkemesi kararı: bu araçta sınıflandırılmaz, belirsiz ve notlu (karar Ertuğ'da)."""
    return _bag("belirsiz", "Uyuşmazlık Mahkemesi kaynağı", notu="uyusmazlik")


def karar_alanlari(out: Dict[str, Any], alan: Dict[str, Any], adres: str = "") -> Dict[str, Any]:
    """Tek karar yanıtına bağlayıcılık alanları ve (belirsizse) BB uyarısı."""
    alan = dict(alan)
    kodlar = alan.pop("uyari_kodlari", [])
    out.update(alan)
    return uc_dil_ekle(out, kodlar, adres)


def liste_baglayiciligi(out: Dict[str, Any], satirlar: List[Dict[str, Any]], alan: Dict[str, Any],
                        adres: str = "") -> Dict[str, Any]:
    """Aynı bağlayıcılığı taşıyan liste (AYM, Uyuşmazlık): her satıra alan, başa sözlük, gerekirse uyarı."""
    for r in satirlar:
        r.update({k: (dict(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v)
                  for k, v in alan.items()})
    baglayicilik_ozeti(out, satirlar)
    uc_dil_ekle(out, kayit_uyari_kodlari(satirlar), adres)
    for r in satirlar:
        r.pop("uyari_kodlari", None)
    return out


def belirsiz_baglayicilik_uyarisi(out: Dict[str, Any], satirlar: Iterable[Dict[str, Any]], adres: str = "") -> None:
    """Satırlardan biri bağlayıcılık: belirsiz ise BB uyarısı (üç dil)."""
    if any(r.get("baglayicilik") == BELIRSIZ["tr"] for r in satirlar):
        uc_dil_ekle(out, ["BB"], adres)


def baglayici_mi(r: Dict[str, Any]) -> bool:
    return r.get("baglayicilik") == BAGLAYICILIK_DEGERLERI["baglayici"]["tr"]


def baglayicilari_koru(tam: Iterable[Dict[str, Any]], kisa: List[Dict[str, Any]],
                       anahtar: str = "document_id") -> List[Dict[str, Any]]:
    """Kısaltılmış, eşikle süzülmüş ya da anlamca daraltılmış listeye, tam listede olup düşen bağlayıcı kararları
    sona ekler (``baglayici_korundu: true``). Bağlayıcı karar hiçbir daraltmada düşmez."""
    var = {str(r.get(anahtar)) for r in kisa if r.get(anahtar) is not None}
    out = list(kisa)
    for r in tam:
        if baglayici_mi(r) and str(r.get(anahtar)) not in var:
            out.append(dict(r, baglayici_korundu=True))
            var.add(str(r.get(anahtar)))
    return out


BAGLAYICILIK_REHBERI = ("Her kararda 'baglayicilik' alanı: bağlayıcı (AYM, Anayasa m. 153/6; Yargıtay İBK, 2797 "
                        "m. 45/5; Danıştay İBK, 2575 m. 40/4), yol gösterici (öteki daire ve kurullar) ya da "
                        "belirsiz (teyit edin). Bağlayıcı karar kısaltılmış ya da süzülmüş listeden düşmez "
                        "(baglayici_korundu).")


def baglayicilik_ozeti(out: Dict[str, Any], kayitlar: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Liste yanıtı için: üç dilli değer ve notları yanıtın başına bir kez taşır, satırda değer, kaynak ve atıf
    kalır; belirsiz satır varsa BB uyarısı."""
    kayitlar = list(kayitlar)
    if not any("baglayicilik" in r for r in kayitlar):
        return out
    sozluk: Dict[str, Any] = {}
    notlar: List[Dict[str, str]] = []
    for r in kayitlar:
        if "baglayicilik" not in r:
            continue
        sozluk.setdefault(r["baglayicilik"], r.pop("baglayicilik_diller", None))
        r.pop("baglayicilik_diller", None)
        r.pop("baglayicilik_dayanagi", None)
        n = r.pop("baglayicilik_notu", None)
        if n:
            if n not in notlar:
                notlar.append(n)
            r["baglayicilik_not"] = notlar.index(n) + 1
    out["baglayicilik_rehberi"] = BAGLAYICILIK_REHBERI
    out["baglayicilik_sozlugu"] = {k: v for k, v in sozluk.items() if v}
    out["baglayicilik_dayanaklari"] = {d["atif"]: d["metin"] for d in BAGLAYICILIK_DAYANAGI.values()}
    if notlar:
        out["baglayicilik_notlari"] = [dict(n, no=i + 1) for i, n in enumerate(notlar)]
    return out


# --------------------------------------------------------------------------- #
# AYM iptali: madde dipnotları                                                 #
# --------------------------------------------------------------------------- #
# Bedesten metni AYM iptalini dipnotta yazar (canlı, 28.12.2026):
#   4857 [42] "Anayasa Mahkemesinin 8/11/2023 tarihli ve E.: 2020/75; K.: 2023/188 sayılı Kararı ile ... ibaresi
#   iptal edilmiştir."
#   2004 [88] "... iptal edilmiştir. Bu Kararın Resmî Gazete'de yayımlanmasından başlayarak dokuz ay sonra
#   (30/8/2027) yürürlüğe gireceği hüküm altına alınmıştır."
#   6100 [1] "... iptal edilmiş olup, kararın Resmi Gazete'de yayımlandığı 23/2/2016 tarihinden başlayarak dokuz ay
#   sonra yürürlüğe girmesi hüküm altına alınmıştır."
# Tarih metinde yazılıysa o, RG tarihi ve süre yazılıysa hesaplanır; ikisi de yoksa tarih uydurulmaz (IT).
_AYM_IPTAL = re.compile(r"anayasa\s+mahkemesi\S*\s+(\d{1,2}/\d{1,2}/\d{4})\s+tarihli\s+ve\s+e\s*\.?\s*:?\s*"
                        r"(\d{4}/\d+)\s*[,;]?\s*k\s*\.?\s*:?\s*(\d{4}/\d+)\s+sayili\s+karari\s+ile\b(.*?)"
                        r"\biptal\s+edil")
# Metin içi şerh: "(İptal: Anayasa Mahkemesinin 17/4/2008 tarihli ve E.: 2005/27, K.: 2008/93 sayılı Kararı ile.)"
_SERH_IPTAL = re.compile(r"\(\s*iptal[^:()]{0,40}:\s*anayasa\s+mahkemesi\S*\s+(\d{1,2}/\d{1,2}/\d{4})\s+tarihli\s+ve\s+"
                         r"e\s*\.?\s*:?\s*(\d{4}/\d+)\s*[,;]?\s*k\s*\.?\s*:?\s*(\d{4}/\d+)\s+sayili\s+karari\s+ile")
_ERTELEME_TARIHI = re.compile(r"sonra\s*\(\s*(\d{1,2}/\d{1,2}/\d{4})\s*\)\s*yururluge\s+gir")
_ERTELEME_RG = re.compile(r"yayimlandigi\s+(\d{1,2}/\d{1,2}/\d{4})\s+tarihinden\s+(?:itibaren|baslayarak)\s+"
                          r"(\d{1,3}|[a-z]+(?:\s+[a-z]+)?)\s+(ay|yil|gun)\s+sonra\s+yururluge\s+gir")
_ERTELEME_VAR = re.compile(r"(?:ay|yil|gun)\s+sonra\s*(?:\([^)]*\)\s*)?yururluge\s+gir")
IPTAL_YURURLUKTE_DEGIL = "iptal edildi, yürürlükte değil"


def bugun_tarihi() -> date:
    """Bugün (testler sabitler)."""
    return date.today()

_SOZ_SAYI = {"bir": 1, "iki": 2, "uc": 3, "dort": 4, "bes": 5, "alti": 6, "yedi": 7, "sekiz": 8, "dokuz": 9,
             "on": 10, "on bir": 11, "on iki": 12}


def _tarih(s: str):
    g, a, y = (int(x) for x in s.split("/"))
    try:
        return date(y, a, g)
    except ValueError:
        return None


def _sure_ekle(bas, n: int, birim: str):
    if birim == "gun":
        return bas + timedelta(days=n)
    aylar = n * 12 if birim == "yil" else n
    y, a = divmod(bas.month - 1 + aylar, 12)
    for gun in (bas.day, 30, 29, 28):
        try:
            return date(bas.year + y, a + 1, gun)
        except ValueError:
            continue
    return None


def iptal_dipnotu(metin: Any, bugun=None) -> Optional[Dict[str, Any]]:
    """Bir dipnot ya da şerhte AYM iptali varsa künyesi ve yürürlüğü; yoksa None.

    ``durum``: "iptal edildi, yürürlükte değil" (iptal yürürlüğe girdi, iptal edilen kısım yürürlükte değil; IP), "iptal edildi,
    yürürlükten kalkacağı tarih GG.AA.YYYY" (ertelenmiş, tarih gelmedi; IE) ya da "iptal edildi, iptalin yürürlüğe
    gireceği tarih okunamadı" (IT)."""
    f = tr_fold(str(metin or ""))
    m = _AYM_IPTAL.search(f) or _SERH_IPTAL.search(f)
    if not m:
        return None
    bugun = bugun or bugun_tarihi()
    out: Dict[str, Any] = {"aym_karar_tarihi": m.group(1).replace("/", "."), "esas_no": m.group(2),
                           "karar_no": m.group(3),
                           "kunye": "AYM, E. %s, K. %s, %s" % (m.group(2), m.group(3), m.group(1).replace("/", "."))}
    kalan = f[m.end():]
    t = None
    e = _ERTELEME_TARIHI.search(kalan)
    if e:
        t = _tarih(e.group(1))
    else:
        r = _ERTELEME_RG.search(kalan)
        if r:
            k = " ".join(r.group(2).split())
            n = int(k) if k.isdigit() else _SOZ_SAYI.get(k)
            rg = _tarih(r.group(1))
            if n and rg:
                out["aym_rg_tarihi"] = rg.strftime("%d.%m.%Y")
                t = _sure_ekle(rg, n, r.group(3))
    if t is None and _ERTELEME_VAR.search(kalan):
        out.update(ertelendi=True, durum="iptal edildi, iptalin yürürlüğe gireceği tarih okunamadı",
                   bugun_yururlukte=None, uyari_kodlari=["IT"])
        return out
    if t is None:
        out.update(ertelendi=False, durum=IPTAL_YURURLUKTE_DEGIL, bugun_yururlukte=False, uyari_kodlari=["IP"])
        return out
    out.update(ertelendi=True, iptal_yururluk_tarihi=t.isoformat())
    if t > bugun:
        out.update(durum="iptal edildi, yürürlükten kalkacağı tarih %s" % t.strftime("%d.%m.%Y"),
                   bugun_yururlukte=True, uyari_kodlari=["IE"])
    else:
        out.update(durum="%s (iptal %s tarihinde yürürlüğe girdi)" % (IPTAL_YURURLUKTE_DEGIL, t.strftime("%d.%m.%Y")),
                   bugun_yururlukte=False, uyari_kodlari=["IP"])
    return out


def iptaller(dipnotlar: Dict[str, Any], bugun=None) -> List[Dict[str, Any]]:
    """Madde dipnotlarındaki AYM iptalleri, dipnot numarasıyla."""
    out = []
    for no, metin in (dipnotlar or {}).items():
        ip = iptal_dipnotu(metin, bugun)
        if ip:
            out.append(dict(ip, dipnot=str(no)))
    return out


def iptal_adresleri(kayitlar: Iterable[Dict[str, Any]]) -> Dict[str, str]:
    """IE uyarısının tarih yeri: ertelenmiş iptallerin yürürlükten kalkış tarihleri (birden çoksa virgülle)."""
    tarihler: List[str] = []
    for r in kayitlar:
        for ip in r.get("iptal") or []:
            if "IE" in (ip.get("uyari_kodlari") or []):
                g = "%s.%s.%s" % tuple(reversed(ip["iptal_yururluk_tarihi"].split("-")))
                if g not in tarihler:
                    tarihler.append(g)
    return {"IE": ", ".join(tarihler)} if tarihler else {}


def iptal_satiri(yururluk: Dict[str, Any], bugun=None) -> Optional[Dict[str, Any]]:
    """mevzuat_guncellik AYM adayı için aynı satır: ``iptal_yururlugu`` sonucundan "iptal edildi, yürürlükten
    kalkacağı tarih X" ya da "iptal edildi, yürürlükte değil"."""
    t = yururluk.get("iptal_yururluk_tarihi")
    if not yururluk.get("okundu"):
        return {"iptal_durumu": "iptal edildi, iptalin yürürlüğe gireceği tarih okunamadı", "uyari_kodlari": ["IT"]}
    if not t:
        return {"iptal_durumu": IPTAL_YURURLUKTE_DEGIL, "uyari_kodlari": ["IP"]}
    g = date.fromisoformat(t)
    if g > (bugun or bugun_tarihi()):
        return {"iptal_durumu": "iptal edildi, yürürlükten kalkacağı tarih %s" % g.strftime("%d.%m.%Y"),
                "iptal_yururluk_tarihi": t, "uyari_kodlari": ["IE"]}
    return {"iptal_durumu": "%s (iptal %s tarihinde yürürlüğe girdi)" % (IPTAL_YURURLUKTE_DEGIL, g.strftime("%d.%m.%Y")),
            "iptal_yururluk_tarihi": t, "uyari_kodlari": ["IP"]}



def uyari_alanlari(kodlar: Iterable[str], adres: str = "",
                   adresler: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Kodların üç dilli uyarı alanları (``uc_dil.alanlar`` biçimi); ``adresler`` koda özgü değer (IE: tarih)."""
    from sources import uc_dil
    return uc_dil.alanlar(UYARILAR, kodlar, adres, adresler)


_AGIR = ("kademe_diller", "kademe_aciklamasi", "kademe_notu")


def liste_ozeti(kayitlar: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Liste yanıtı için: satırlardaki üç dilli kademe alanlarını yanıtın başına bir kez taşır.

    Satırda ``kademe``, ``kademe_sira``, ``kademe_kaynagi`` (ve varsa ``kademe_atfi``) kalır; kademenin üç
    dildeki adı ve açıklaması ``kademe_sozlugu``'nde, notlar ``kademe_notlari``'nda (satırda ``kademe_not``
    sırası) bir kez durur. Böylece 60 günlük tarama her satırda aynı üç dilli metni taşımaz."""
    sozluk: Dict[str, Any] = {}
    notlar: List[Dict[str, str]] = []
    for r in kayitlar:
        if "kademe" not in r:
            continue
        kd = r["kademe"]
        if kd not in sozluk and "kademe_diller" in r:
            sozluk[kd] = {"sira": r.get("kademe_sira"), "diller": r["kademe_diller"],
                          "aciklama": r.get("kademe_aciklamasi")}
        n = r.get("kademe_notu")
        if n:
            if n not in notlar:
                notlar.append(n)
            r["kademe_not"] = notlar.index(n) + 1
        for k in _AGIR:
            r.pop(k, None)
    out: Dict[str, Any] = {}
    if sozluk:
        out["kademe_sozlugu"] = sozluk
    if notlar:
        out["kademe_notlari"] = [dict(n, no=i + 1) for i, n in enumerate(notlar)]
    return out


def uc_dil_ekle(out: Dict[str, Any], kodlar: Iterable[str], adres: str = "",
                adresler: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Yanıta kodların uyarılarını ekler. Yanıtta yalnız düz bir uyarı (``uyari`` ve ``uyari_diller``, ör.
    "veri çekilemedi") varsa o önde kalır, öteki dillerdeki karşılığı da korunur."""
    from sources import uc_dil
    yeni = uc_dil.alanlar(UYARILAR, kodlar, adres, adresler)
    if not yeni:
        return out
    eski_diller = out.get("uyari_diller") if out.get("uyari") and not out.get("uyarilar") else None
    uc_dil.birlestir(out, yeni)
    if isinstance(eski_diller, dict):
        out["uyari_diller"] = {d: " ".join(x for x in (eski_diller.get(d, ""), out["uyari_diller"].get(d, ""))
                                           if x) for d in DILLER}
    return out


def kayit_uyari_kodlari(kayitlar: Iterable[Dict[str, Any]]) -> List[str]:
    """Kayıtların ``uyari_kodlari`` birleşimi, tablo sırasıyla."""
    gorulen = set()
    for r in kayitlar:
        gorulen.update(r.get("uyari_kodlari") or [])
    return [k for k in UYARILAR if k in gorulen]


__all__ = ["DILLER", "KADEME", "BELIRSIZ", "HIYERARSI", "UYARI", "NOT", "KADEMELER", "SIRA", "KADEME_NOTU",
           "UYARILAR", "kademe_belirsiz", "kademe_bedesten", "kademe_rg", "kademe_rg_metin", "birlestir",
           "temel_hak_niteligi", "andlasma_onay_kanunu_mu", "dayanak_oku", "dayanak_gerekli", "DAYANAKLI",
           "sonraki_hukum_isaretle", "uyari_alanlari", "uc_dil_ekle", "liste_ozeti", "kayit_uyari_kodlari", "TEMEL_HAK_ANDLASMALARI",
           "TEMEL_HAK_LISTESI_ONAYLI", "BAGLAYICILIK", "BAGLAYICILIK_DEGERLERI", "BAGLAYICILIK_DAYANAGI",
           "baglayicilik_aym", "baglayicilik_ictihat", "baglayicilik_metin", "baglayicilik_rg", "baglayici_mi",
           "baglayicilik_uyusmazlik", "karar_alanlari", "liste_baglayiciligi", "rg_belge_basligi",
           "belirsiz_baglayicilik_uyarisi",
           "baglayicilari_koru", "baglayicilik_ozeti", "iptal_dipnotu", "iptaller", "iptal_adresleri", "iptal_satiri"]
