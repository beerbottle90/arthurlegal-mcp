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
    "IA": {"tr": "UYARI: dipnotta Anayasa Mahkemesi kararı anılıyor, ama bu hükmün iptal edildiği açıkça yazmıyor (ör. "
                 "iptal talebi, başka bir hükmün iptali ya da yürürlüğü durdurma). Hükmün bugünkü durumunu dipnot "
                 "metninden ve kararın kendisinden teyit ediniz: {0}",
           "az": "XƏBƏRDARLIQ: qeyddə Konstitusiya Məhkəməsinin qərarı çəkilir, lakin bu müddəanın ləğv edildiyi açıq "
                 "yazılmayıb (məs. ləğv tələbi, başqa müddəanın ləğvi və ya qüvvəsinin dayandırılması). Müddəanın "
                 "bugünkü vəziyyətini qeydin mətnindən və qərarın özündən təsdiq edin: {0}",
           "en": "WARNING: the footnote cites a Constitutional Court decision but does not clearly say that this "
                 "provision was annulled (for example an annulment request, the annulment of another provision or "
                 "a stay of execution). Verify the provision's current status against the footnote and the decision "
                 "itself: {0}"},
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
# Metindeki dayanak cümlesi: bir üst norma ad ya da numarayla atıf ("... sayılı ...", "Anayasa ...") ve dayanak kalıbı
# ("dayanılarak hazırlanmıştır", "gereğince karar verilmiştir"). "Bu Karara dayanılarak çıkarılacak tebliğler" gibi alt
# normu anlatan cümle dayanak değildir; kalıp geçmiş zaman ister. Önce kalıp aranır, sonra yalnız onun cümlesine
# bakılır: süre metnin uzunluğuyla doğrusal artar (T064 denetimi, bulgu 9: eski tek düzenli ifade noktasız yoğun
# metinde 20.000 karakterde 43 saniye sürüyordu).
_DAYANAK_KALIBI = re.compile(
    r"dayan[ıi]larak\s+(?:haz[ıi]rlanm[ıi][şs]t[ıi]r|[çc][ıi]kar[ıi]lm[ıi][şs]t[ıi]r|d[üu]zenlenmi[şs]tir)|"
    r"(?:gere[ğg]ince|uyar[ıi]nca|h[üu]k[üu]mlerine\s+g[öo]re)\s+karar\s+verilmi[şs]tir", re.I)
_UST_IZ = re.compile(r"\d+\s+say[ıi]l[ıi]|Anayasa", re.I)
_CUMLE_SONU = re.compile(r"[^.\n]{0,100}\.?")
DAYANAK_CUMLE_ONU = 800


def _dayanak_cumlesi(metin: str) -> str:
    """Metindeki ilk dayanak cümlesi: kalıptan geriye cümle başına (en çok 800 karakter), ileriye cümle sonuna."""
    for k in _DAYANAK_KALIBI.finditer(metin):
        alt = max(0, k.start() - DAYANAK_CUMLE_ONU)
        bas = max(metin.rfind(".", alt, k.start()), metin.rfind("\n", alt, k.start()), alt - 1) + 1
        if not _UST_IZ.search(metin, bas, k.start()):
            continue
        return metin[bas:_CUMLE_SONU.match(metin, k.end()).end()]
    return ""


# Bedesten künyesindeki dayanak satırı (tüzük): "Dayandığı Kanunun Tarihi : 22/9/1983 No : 2893".
_KUNYE_DAYANAK = re.compile(r"Dayand[ıi][ğg][ıi]\s+Kanunun\s+Tarihi\s*:\s*(\d{1,2}/\d{1,2}/\d{4})\s*No\s*:\s*(\d{1,5})",
                            re.I)
_UST_NORM = re.compile(r"(?<![\d/.])(\d{1,5})\s+say[ıi]l[ıi]\s+((?:[^\s,;()]+\s+){0,14}?(?:Kanun|Kararname)\w*)", re.I)
_ANAYASA_ATFI = re.compile(r"Anayasa(?:'?n[ıi]n)?\s+\d{1,3}\s*\S*\s+(?:ve\s+\d{1,3}\s*\S*\s+)?madde\w*", re.I)
# Dayanak bağı: listeye yalnız bu ifadeye bağlanan normlar girer ("657 sayılı Kanuna tabi personel için 5018 sayılı
# Kanunun 60 ıncı maddesine dayanılarak": yalnız 5018). Norm ile bağ arasında yalnız madde, fıkra, bent sözcükleri,
# sıra sayıları ve "ile", "ve" bağlaçları durabilir (tr_fold edilmiş).
_DAYANAK_BAGI = re.compile(r"dayan|istinaden|gere[ğg]ince|uyar[ıi]nca|h[üu]k[üu]m(?:ler)?[iı]?ne\s+g[öo]re", re.I)
_BAG_ARASI = re.compile(r"(?:[\s,;'\u2019]|\d+|\(?[a-z]\)|\b(?:[a-z]*(?:inci|nci|uncu|ncu)|on|yirmi|otuz|kirk|elli|"
                        r"ve|ile|ila|veya|madde[a-z]*|fikra[a-z]*|ben[dt][a-z]*|paragraf[a-z]*|alt|ek|gecici|cumle[a-z]*|hukum[a-z]*|"
                        r"nin|nun|un|in)\b)*")
DAYANAK_AZAMI = 700


def dayanak_gerekli(alan: Optional[Dict[str, Any]]) -> bool:
    """Kademe alanı alt kademeyi mi gösteriyor (olağan CBK, tüzük, yönetmelik, düzenleyici ya da birel işlem)."""
    return bool(alan) and alan.get("kademe") in {_K[k]["tr"] for k in DAYANAKLI}


def _ust_normlar(cumle: str) -> List[Dict[str, str]]:
    """Dayanak cümlesinin dayanak ifadesine bağladığı üst normlar, yazıldığı gibi (numara ve tür cümleden; ad
    tamamlanmaz). Bağ ifadesinden geriye yürünür; arada başka söz (ör. "tabi personel için") varsa durulur."""
    anmalar: List[Tuple[int, int, Dict[str, str]]] = []
    am = _ANAYASA_ATFI.search(cumle)
    if am:
        anmalar.append((am.start(), am.end(), {"tur": "Anayasa", "numara": "2709",
                                               "ifade": " ".join(am.group(0).split())}))
    for u in _UST_NORM.finditer(cumle):
        ifade = " ".join(u.group(0).split())
        f = tr_fold(ifade)
        tur = ("KHK" if "kanun hukmunde kararname" in f else "CBK" if "cumhurbaskanligi kararname" in f
               else "Kararname" if "kararname" in f else "Kanun")
        anmalar.append((u.start(), u.end(), {"tur": tur, "numara": u.group(1), "ifade": ifade}))
    anmalar.sort(key=lambda a: a[0])
    secilen: List[Tuple[int, int, Dict[str, str]]] = []
    for bag in _DAYANAK_BAGI.finditer(cumle):
        sinir = bag.start()
        for a in reversed([a for a in anmalar if a[1] <= sinir]):
            if not _BAG_ARASI.fullmatch(tr_fold(cumle[a[1]:sinir])):
                break
            if a not in secilen:
                secilen.append(a)
            sinir = a[0]
    ust: List[Dict[str, str]] = []
    for _, _, x in sorted(secilen, key=lambda a: a[0]):
        if not any(y["numara"] == x["numara"] and y["tur"] == x["tur"] for y in ust):
            ust.append(x)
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
        c = _dayanak_cumlesi(metin[:20000])
        if c:
            cumle = " ".join(c.split())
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
# çekilen metinden (Anayasa m. 153, 2797 m. 45, 2575 m. 40, 2247 m. 28 ve m. 29, Anayasa m. 158).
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
    "uyusmazlik": {"atif": "2247 sayılı Kanun m. 28/2 ve m. 29; Anayasa m. 158/1",
                   "metin": "2247 m. 28/2: İlgili yargı mercileri ile bütün makam, kuruluş ve kişiler; mahkeme "
                            "kararlarına uymak, geciktirmeksizin onları uygulamakla ödevlidirler. 2247 m. 29: "
                            "Uyuşmazlık Mahkemesinin kararları kesindir. Başkanın uygun göreceği kararlar Resmî "
                            "Gazete’de yayımlanır. Anayasa m. 158/1: Uyuşmazlık Mahkemesi adli ve idari yargı "
                            "mercileri arasındaki görev ve hüküm uyuşmazlıklarını kesin olarak çözümlemeye "
                            "yetkilidir."},
}
BAGLAYICILIK_NOTU: Dict[str, Dict[str, str]] = {
    "uyusmazlik": {
        "tr": "Uyuşmazlık Mahkemesi kararı, verildiği görev ya da hüküm uyuşmazlığında kesin ve bağlayıcıdır; benzer "
              "başka işlerde yol göstericidir, somut olayda değerlendirme avukatındır.",
        "az": "Uyuşmazlık Mahkemesinin qərarı verildiyi səlahiyyət və ya hökm mübahisəsində qəti və məcburidir; oxşar "
              "başqa işlərdə istiqamətvericidir, konkret işdə qiymətləndirmə vəkilə aiddir.",
        "en": "A decision of the Court of Jurisdictional Disputes is final and binding in the jurisdictional or "
              "judgment dispute in which it was given; in other similar matters it is persuasive, and the "
              "assessment in the case at hand is the lawyer's."},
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
    "aym_sonuc": {
        "tr": "Kararın sonucu (iptal, ret, ihlal) kaynakta yazmıyor: ret kararının ve bireysel başvurunun etkisi ayrıca "
              "değerlendirilir; sonucu karar metninden okuyunuz (aym_getir).",
        "az": "Qərarın nəticəsi (ləğv, rədd, pozuntu) mənbədə yazılmayıb: rədd qərarının və fərdi müraciətin təsiri "
              "ayrıca qiymətləndirilir; nəticəni qərarın mətnindən oxuyun (aym_getir).",
        "en": "The source does not state the outcome (annulment, dismissal, violation): the effect of a dismissal and "
              "of an individual application decision is assessed separately; read the outcome in the decision text "
              "(aym_getir)."},
    "ibk_sonuc": {
        "tr": "Fihrist başlığı kararın sonucunu söylemiyor: bu, içtihadı birleştirmeye yer olmadığı kararı olabilir; "
              "sonucu karar metninden teyit edin (resmi_gazete_getir).",
        "az": "Fihrist başlığı qərarın nəticəsini göstərmir: bu, presedentlərin birləşdirilməsinə yer olmadığı barədə "
              "qərar ola bilər; nəticəni qərarın mətnindən təsdiq edin (resmi_gazete_getir).",
        "en": "The index title does not state the outcome: this may be a decision finding no ground to unify case "
              "law; verify the outcome against the decision text (resmi_gazete_getir)."},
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
    """Metinde yalnız bir yüksek mahkemenin adı geçiyorsa o; ikisi de geçiyorsa ayrılamaz, boş (belirsiz)."""
    f = tr_fold(metin or "")
    d, y = "danistay" in f, "yargitay" in f
    if d and y:
        return ""
    return "danistay" if d else "yargitay" if y else ""


# Kararı veren kurulun adından mahkeme (T064 denetimi, bulgu 5): metinde önce geçen başka kurul adı değil.
_BIRIM_YARGITAY = re.compile(r"buyuk\s+genel\s+kurul|(?:hukuk|ceza)\s+(?:dairesi|genel\s+kurulu)|"
                             r"birinci\s+baskanlik\s+kurulu")
_BIRIM_DANISTAY = re.compile(r"(?:idari|vergi)\s+dava\s+daireleri|idari\s+isler\s+kurulu|^\s*\d+\s*\.\s*daire\b")
_BASLIK_MAHKEME = re.compile(r"^(?:t\.?c\.?)?(yargitay|danistay)")


def _birim_mahkemesi(birim: str) -> str:
    f = " ".join(tr_fold(birim or "").split())
    y, d = bool(_BIRIM_YARGITAY.search(f)), bool(_BIRIM_DANISTAY.search(f))
    return "yargitay" if y and not d else "danistay" if d and not y else ""


def _baslik_mahkemesi(metin: str) -> str:
    """Karar metninin büyük harfli kısa başlık satırlarından ("T.C. DANIŞTAY", "Y A R G I T A Y K A R A R I")
    mahkeme; başlıklar tek mahkemeyi göstermiyorsa boş."""
    bulunan = set()
    for satir in metin.split("\n")[1:40]:
        satir = satir.strip()
        if not satir or len(satir) > 80 or satir != satir.upper() or not re.search(r"[A-ZÇĞİÖŞÜ]", satir):
            continue
        m = _BASLIK_MAHKEME.match(re.sub(r"\s+", "", tr_fold(satir)))
        if m:
            bulunan.add(m.group(1))
    return bulunan.pop() if len(bulunan) == 1 else ""


def baglayicilik_aym(kaynak: str = "Anayasa Mahkemesi kararı", karar_sonucu: Any = None) -> Dict[str, Any]:
    """AYM kararı: bağlayıcı (Anayasa m. 153/6). Kaynak kararın sonucunu veriyorsa (iptal, ret, ihlal) aynen
    ``karar_sonucu``; vermiyorsa ret ve bireysel başvuru kararlarının etkisinin ayrıca değerlendirileceği notu."""
    sonuc = " ".join(str(karar_sonucu or "").split())
    out = _bag("baglayici", kaynak, "aym", notu=None if sonuc else "aym_sonuc")
    if sonuc:
        out["karar_sonucu"] = sonuc
    return out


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
    adı. Mahkeme sırayla ``court``'tan, kararı veren kurulun adından, metnin büyük harfli başlık satırından (\"Y A R G I T A Y
    K A R A R I\" gibi aralıklı yazım dahil), en son metnin başında yalnız bir mahkemenin adı geçiyorsa ondan; iki
    mahkeme de geçiyorsa ayrılamaz ve belirsiz kalır. İlk satır bu biçimde değilse None. Karar gövdesinde bir İBK'ya yapılan atıf sayılmaz, yalnız ilk satır okunur."""
    metin = str(metin or "")
    m = _BIRIM_SATIRI.match(metin.split("\n", 1)[0])
    if not m:
        return None
    birim = m.group(1)
    kod = (_birim_mahkemesi(birim) or _baslik_mahkemesi(metin[:1500])
           or _mahkeme(re.sub(r"\s+", "", tr_fold(metin[:1500]))))
    mahkeme = str(court or "") or {"yargitay": "Yargıtay", "danistay": "Danıştay"}.get(kod, "")
    out = baglayicilik_ictihat("", mahkeme, birim)
    out["baglayicilik_kaynagi"] = "karar metninin ilk satırı"
    return out


def baglayicilik_rg(bolum: Any, baslik: Any = "", ibk: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Resmî Gazete Yargı Bölümü kalemi: İBK (fihrist başlığından ``ibk_alanlari``) bağlayıcı ve sonuç notlu, Anayasa
    Mahkemesi kararı bağlayıcı, Uyuşmazlık Mahkemesi kararı ``UYUSMAZLIK_BAGLAYICILIGI`` (bağlayıcı), öteki yargı kararları yol gösterici. Yargı
    kalemi değilse None."""
    b = " ".join(tr_fold(str(bolum or "")).split())
    kaynak = "Resmî Gazete bölüm başlığı"
    if ibk:
        mahkeme = _mahkeme(ibk.get("mahkeme") or "") or _mahkeme("%s %s" % (bolum or "", baslik or ""))
        if mahkeme:
            return _bag("baglayici", "Resmî Gazete fihrist başlığı", mahkeme + "_ibk", notu="ibk_sonuc")
        return _bag("belirsiz", "Resmî Gazete fihrist başlığı")
    if not b or b == "ilan bolumu" or not RG_YARGI.match(b):
        return None
    if b.startswith("anayasa mahkemesi"):
        return baglayicilik_aym(kaynak)
    if b.startswith("uyusmazlik"):
        return _uyusmazlik_alani(kaynak)
    if b.startswith(("yargitay", "danistay", "yuce divan")):
        return _bag("yol_gosterici", kaynak)
    return _bag("belirsiz", kaynak)


# Uyuşmazlık Mahkemesi kararlarının etiketi tek yerden (T064 denetimi, bulgu 8). Ertuğ'un kararı (28.12.2026): karar
# verildiği uyuşmazlıkta bağlayıcı (2247 m. 28/2 ve m. 29, Anayasa m. 158/1; metinler 28.12.2026'da canlı çekildi);
# notta benzer başka işlerde yol gösterici olduğu yazılır.
UYUSMAZLIK_BAGLAYICILIGI = "baglayici"


def _uyusmazlik_alani(kaynak: str) -> Dict[str, Any]:
    deger = UYUSMAZLIK_BAGLAYICILIGI
    if deger == "baglayici":
        return _bag(deger, kaynak, "uyusmazlik", notu="uyusmazlik")
    return _bag(deger, kaynak)


def baglayicilik_uyusmazlik() -> Dict[str, Any]:
    """Uyuşmazlık Mahkemesi kararı: ``UYUSMAZLIK_BAGLAYICILIGI`` (bağlayıcı, başka işlerde yol gösterici notu)."""
    return _uyusmazlik_alani("Uyuşmazlık Mahkemesi kaynağı")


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


BAGLAYICILIK_REHBERI = ("'baglayicilik': bağlayıcı, yol gösterici ya da belirsiz (teyit edin); atfedilen kanun maddesinin "
                        "metni baglayicilik_dayanaklari'nda. Bağlayıcı karar süzülmüş listeden düşmez "
                        "(baglayici_korundu).")


def baglayicilik_ozeti(out: Dict[str, Any], kayitlar: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Liste yanıtı için: üç dilli değer ve notları yanıtın başına bir kez taşır; bütün satırlarda aynı olan
    ``baglayicilik_kaynagi`` de yanıtın başına çıkar. Satırda değer, (farklıysa) kaynak ve atıf kalır; dayanak
    metinleri yalnız satırlarda atfedilenler için verilir."""
    kayitlar = [r for r in kayitlar if "baglayicilik" in r]
    if not kayitlar:
        return out
    sozluk: Dict[str, Any] = {}
    notlar: List[Dict[str, str]] = []
    for r in kayitlar:
        sozluk.setdefault(r["baglayicilik"], r.pop("baglayicilik_diller", None))
        r.pop("baglayicilik_diller", None)
        r.pop("baglayicilik_dayanagi", None)
        n = r.pop("baglayicilik_notu", None)
        if n:
            if n not in notlar:
                notlar.append(n)
            r["baglayicilik_not"] = notlar.index(n) + 1
    kaynaklar = {r.get("baglayicilik_kaynagi") for r in kayitlar}
    if len(kaynaklar) == 1 and None not in kaynaklar:
        out["baglayicilik_kaynagi"] = kaynaklar.pop()
        for r in kayitlar:
            r.pop("baglayicilik_kaynagi", None)
    atiflar = {r.get("baglayicilik_atfi") for r in kayitlar}
    out["baglayicilik_rehberi"] = BAGLAYICILIK_REHBERI
    out["baglayicilik_sozlugu"] = {k: v for k, v in sozluk.items() if v}
    out["baglayicilik_dayanaklari"] = {d["atif"]: d["metin"] for d in BAGLAYICILIK_DAYANAGI.values()
                                       if d["atif"] in atiflar}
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
#
# Temkin (T064 denetimi, bulgu 1 ve 2): iptal yalnız gerçekleşmiş iptal ifadesinden okunur ("iptal edilmiştir",
# "iptal edilmiş olup", "iptaline karar verilmiştir", "(İptal: ... Kararı ile.)"). Talep, ret, "iptal edilmesi",
# "iptali istemi" iptal değildir. Künyeli AYM kararı anılıp iptal açıkça yazmıyorsa (başka hükmün iptali, yürürlüğü
# durdurma) IA. Dipnotta "yürürlüğe gir" ya da "ertelen" geçip tarih kesin okunamıyorsa IT; son 13 ayda verilmiş
# kararda erteleme bilgisi hiç yoksa da IT (Anayasa m. 153/3: erteleme en çok bir yıl, Bedesten şerhi ertelemeyi
# her zaman yazmıyor).
_AYM_KUNYE = re.compile(r"(?:anayasa\s+mahkemesi|\baym)\S*\s+(\d{1,2}/\d{1,2}/\d{4})\s+tarihli\s*(?:ve|,)?\s*"
                        r"e\s*\.?\s*:?\s*(\d{4}/\d+)\s*[,;]?\s*k\s*\.?\s*:?\s*(\d{4}/\d+)\s+sayili\s+karari\s+ile")
# Metin içi şerh: "(İptal: Anayasa Mahkemesinin 17/4/2008 tarihli ve E.: 2005/27, K.: 2008/93 sayılı Kararı ile.)"
_SERH_BASI = re.compile(r"\(\s*iptal[^:()]{0,40}:\s*$")
_IPTAL_GERCEK = re.compile(r"\biptal\s+edilmis(?:tir|\s+olup|\s*[,;]|\s+ve\b|\s+bulunmaktadir)|"
                           r"\biptaline\s+karar\s+verilmistir")
_IPTAL_RET = re.compile(r"redded|reddine|yer\s+olmadig|iptal\s+edilmemis|"
                        r"iptal\w*\s+(?:edilmesi\w*\s+)?(?:talep|istem|istenmis|iliskin\s+basvuru)")
_IPTAL_ANILIR = re.compile(r"iptal|yururlugunun\s+durdurulmas")
_ERTELEME_IZI = re.compile(r"yururluge\s+gir|ertelen")
_TARIH = r"(\d{1,2})[/.](\d{1,2})[/.](\d{4})"
# Tarih doğrudan yürürlüğe girişe bağlı: "(30/8/2027) yürürlüğe", "30/8/2027 tarihinde yürürlüğe", "30/8/2027
# tarihinden itibaren yürürlüğe". "yayımlandığı 23/2/2016 tarihinden başlayarak dokuz ay sonra" bu kalıba girmez.
_ERTELEME_TARIHI = re.compile(_TARIH + r"\s*\)?\s*,?\s*(?:tarihinde|tarihinden\s+(?:itibaren|gecerli\s+olmak\s+uzere))?"
                              r"\s*,?\s*yururluge\s+gir")
_ERTELEME_RG = re.compile(r"yayimlandigi\s+" + _TARIH + r"\s+tarihinden\s+(?:itibaren|baslayarak)\s+"
                          r"(\d{1,3}|[a-z]+(?:\s+[a-z]+)?)\s+(ay|yil|gun)\s+sonra\s*,?\s*yururluge\s+gir")
ERTELEME_KUSKU_AY = 13
ERTELEME_EN_GEC_GUN = 730          # karar tarihinden: RG yayımı ve en çok bir yıllık erteleme
IPTAL_YURURLUKTE_DEGIL = "iptal edildi, yürürlükte değil"
IPTAL_TARIHI_OKUNAMADI = "iptal edildi, iptalin yürürlüğe gireceği tarih okunamadı"
IPTAL_OKUNAMADI = ("iptal okunamadı: dipnotta Anayasa Mahkemesi kararı anılıyor, ama bu hükmün iptal edildiği açıkça "
                   "yazmıyor")


def bugun_tarihi() -> date:
    """Bugün (testler sabitler)."""
    return date.today()

_SOZ_SAYI = {"bir": 1, "iki": 2, "uc": 3, "dort": 4, "bes": 5, "alti": 6, "yedi": 7, "sekiz": 8, "dokuz": 9,
             "on": 10, "on bir": 11, "on iki": 12}


def _tarih(s: str):
    g, a, y = (int(x) for x in re.split(r"[/.]", s))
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


def _erteleme_tarihi(kalan: str, karar) -> Tuple[Optional[date], Optional[date]]:
    """Ertelenmiş iptalin yürürlük tarihi ve (varsa) RG tarihi; birden çok farklı tarih ya da akla yatkın olmayan
    tarih (karardan önce ya da karardan iki yıldan sonra) okunursa (None, None): tarih uydurulmaz."""
    adaylar, rg = set(), None
    for m in _ERTELEME_TARIHI.finditer(kalan):
        adaylar.add(_tarih("%s/%s/%s" % m.group(1, 2, 3)))
    for r in _ERTELEME_RG.finditer(kalan):
        k = " ".join(r.group(4).split())
        n = int(k) if k.isdigit() else _SOZ_SAYI.get(k)
        rg_ = _tarih("%s/%s/%s" % r.group(1, 2, 3))
        if n and rg_:
            rg = rg_
            adaylar.add(_sure_ekle(rg_, n, r.group(5)))
        else:
            adaylar.add(None)
    if len(adaylar) != 1:
        return None, None
    t = adaylar.pop()
    if t is None or (karar and not (karar <= t <= karar + timedelta(days=ERTELEME_EN_GEC_GUN))):
        return None, None
    return t, rg


def _iptal_kaydi(f: str, m: "re.Match", son: int, bugun) -> Optional[Dict[str, Any]]:
    """Tek künyenin (``m``) iptal kaydı; ``son`` sonraki künyenin başı. Gerçekleşmiş iptal yoksa IA ya da None."""
    karar = _tarih(m.group(1))
    out: Dict[str, Any] = {"aym_karar_tarihi": m.group(1).replace("/", "."), "esas_no": m.group(2),
                           "karar_no": m.group(3),
                           "kunye": "AYM, E. %s, K. %s, %s" % (m.group(2), m.group(3), m.group(1).replace("/", "."))}
    kalan = f[m.end():son]
    serh = bool(_SERH_BASI.search(f[max(0, m.start() - 60):m.start()]))
    if not serh and not _IPTAL_GERCEK.search(kalan):
        if not _IPTAL_ANILIR.search(kalan) or _IPTAL_RET.search(kalan):
            return None
        out.update(durum=IPTAL_OKUNAMADI, hukum_bugun_yururlukte=None, uyari_kodlari=["IA"])
        return out
    if _ERTELEME_IZI.search(kalan):
        t, rg = _erteleme_tarihi(kalan, karar)
        if rg:
            out["aym_rg_tarihi"] = rg.strftime("%d.%m.%Y")
        if t is None:
            out.update(ertelendi=True, durum=IPTAL_TARIHI_OKUNAMADI, hukum_bugun_yururlukte=None,
                       uyari_kodlari=["IT"])
            return out
        out.update(ertelendi=True, iptal_yururluk_tarihi=t.isoformat())
        if t > bugun:
            out.update(durum="iptal edildi, yürürlükten kalkacağı tarih %s" % t.strftime("%d.%m.%Y"),
                       hukum_bugun_yururlukte=True, uyari_kodlari=["IE"])
        else:
            out.update(durum="%s (iptal %s tarihinde yürürlüğe girdi)" % (IPTAL_YURURLUKTE_DEGIL,
                                                                          t.strftime("%d.%m.%Y")),
                       hukum_bugun_yururlukte=False, uyari_kodlari=["IP"])
        return out
    if karar is None or _sure_ekle(karar, ERTELEME_KUSKU_AY, "ay") > bugun:
        out.update(ertelendi=None, durum=IPTAL_TARIHI_OKUNAMADI, hukum_bugun_yururlukte=None, uyari_kodlari=["IT"],
                   durum_notu="karar son %d ay içinde verilmiş ve dipnotta erteleme bilgisi yok; iptal ertelenmiş "
                              "olabilir" % ERTELEME_KUSKU_AY)
        return out
    out.update(ertelendi=False, durum=IPTAL_YURURLUKTE_DEGIL, hukum_bugun_yururlukte=False, uyari_kodlari=["IP"])
    return out


def iptal_dipnotu(metin: Any, bugun=None) -> Optional[Dict[str, Any]]:
    """Bir dipnot ya da şerhte AYM iptali varsa künyesi ve yürürlüğü; yoksa None.

    ``durum``: "iptal edildi, yürürlükte değil" (iptal yürürlüğe girdi, iptal edilen kısım yürürlükte değil; IP),
    "iptal edildi, yürürlükten kalkacağı tarih GG.AA.YYYY" (ertelenmiş, tarih gelmedi; IE), "iptal edildi, iptalin
    yürürlüğe gireceği tarih okunamadı" (IT) ya da "iptal okunamadı: ..." (künyeli AYM kararı anılıyor, iptal
    açıkça yazmıyor; IA). ``hukum_bugun_yururlukte``: dipnottaki hükmün (iptal edilen kısmın) bugün yürürlükte olup
    olmadığı; bilinmiyorsa None. Birden çok künye varsa gerçekleşmiş iptal önce gelir."""
    f = tr_fold(str(metin or ""))
    kunyeler = list(_AYM_KUNYE.finditer(f))
    if not kunyeler:
        return None
    bugun = bugun or bugun_tarihi()
    kayitlar = []
    for i, m in enumerate(kunyeler):
        son = kunyeler[i + 1].start() if i + 1 < len(kunyeler) else len(f)
        k = _iptal_kaydi(f, m, son, bugun)
        if k:
            kayitlar.append(k)
    gercek = [k for k in kayitlar if k["uyari_kodlari"] != ["IA"]]
    return (gercek or kayitlar or [None])[0]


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
           "baglayicilik_uyusmazlik", "UYUSMAZLIK_BAGLAYICILIGI", "karar_alanlari", "liste_baglayiciligi", "rg_belge_basligi",
           "belirsiz_baglayicilik_uyarisi",
           "baglayicilari_koru", "baglayicilik_ozeti", "iptal_dipnotu", "iptaller", "iptal_adresleri", "iptal_satiri"]
