"""turkic-states-mcp birim testleri (agsiz, sahte canli_kaynak yanitlariyla).

    cd turkic-states-mcp && python -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import os
import re
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import canli_kaynak as ck  # noqa: E402
import pdf_oku  # noqa: E402
import registry  # noqa: E402
import server  # noqa: E402
from countries.kg import cbd, constsot, eaeu_court, erkintoo, nbkr  # noqa: E402


def _cagir(ad: str, **args):
    arac = next(t for t in server.TOOLS if t.name == ad)
    return arac.handler(args)


def _sahte_pdf(metin: str) -> bytes:
    """Minimal gecerli PDF bayti degil, pdf_oku.pdf_sayfalari taklit edilir; header %PDF tasir."""
    return ("%PDF-1.4\n%" + metin).encode("utf-8")


CBD_SEARCH_LABOR = {
    "totalResultsCount": 116,
    "filteredResultsCount": 116,
    "data": [
        {
            "documentCode": "4-2133",
            "nameRu": 'Закон КР от 6 апреля 2016 года № 34 "О внесении изменений в некоторые законодательные акты"',
            "nameKg": '2016-жылдын 6-апрелиндеги № 34 Мыйзамы "өзгөртүүлөрдү киргизүү жөнүндө"',
            "dateAdopted": "2016-04-06T00:00:00",
            "status": "Действует",
            "refTypeId": {"code": "0020", "nameRus": "Закон"},
        },
        {
            "documentCode": "3-45",
            "nameRu": 'Кодекс КР от 23 января 2025 года № 23 "Трудовой кодекс Кыргызской Республики"',
            "nameKg": 'Кыргыз Республикасынын Эмгек кодекси 2025-жылдын 23-январындагы № 23',
            "dateAdopted": "2025-01-23T00:00:00",
            "status": "Действует",
            "refTypeId": {"code": "0030", "nameRus": "Кодекс"},
            "lastEdition": 61482,
        },
    ],
}

CBD_DOC_LABOR = {
    "documentCode": "3-45",
    "nameRus": 'Кодекс КР от 23 января 2025 года № 23 "Трудовой кодекс Кыргызской Республики"',
    "nameKyr": 'Кыргыз Республикасынын Эмгек кодекси 2025-жылдын 23-январындагы № 23',
    "dateAdopted": "2025-01-23T00:00:00",
    "dateOfEntry": "2025-01-28T00:00:00",
    "datePublication": "2025-01-24T00:00:00",
    "status": {"code": "10", "nameRus": "Действует", "nameKyr": "Күчүндө"},
    "refTypeId": {"code": "0030", "nameRus": "Кодекс", "nameKyr": "Кодекс"},
    "authoritiesId": {"code": "0010.0010", "nameRus": "Жогорку Кенеш Кыргызской Республики"},
    "sourcePublicationsId": {"code": "010.010.090", "nameRus": 'газета "Эркин-Тоо"'},
    "editions": [
        {"id": 60001, "editionCode": 10, "nameRus": "23.01.2025", "nameKyr": "23.01.2025"},
        {"id": 61482, "editionCode": 80, "nameRus": "06.11.2026", "nameKyr": "06.11.2026"},
    ],
}

CBD_EDITION_RU = {
    "id": 61482,
    "nameRus": "06.11.2026",
    # Gercek CBD Word-HTML ciktisi kapanissiz <p class=MsoNormal> etiketleri tasir:
    "contentRu": (
        "<style>p.MsoNormal{font-size:10pt}</style>"
        "<p class=MsoNormal><a name=st_1></a><b>Статья 1. Основные понятия</b>"
        "<p class=MsoNormal>Трудовые отношения регулируются настоящим Кодексом."
        "<p class=MsoNormal><a name=st_83></a><b>Статья 83. Расторжение трудового договора по инициативе работодателя</b>"
        "<p class=MsoNormal>Трудовой договор может быть расторгнут работодателем в случаях ликвидации организации."
        "<p class=MsoNormal><b>Статья 84. Гарантии работникам</b>"
        "<p class=MsoNormal>Предупреждение за один месяц."
    ),
}

CBD_EDITION_KG = {
    "id": 61482,
    "nameKyr": "06.11.2026",
    # Gercek CBD API'si lang=kg icin de metni contentRu icinde ve kapanissiz <p> ile donuyor:
    "contentRu": (
        "<p class=MsoNormal><a name=st_1></a><b><span lang=KY>1-берене. Негизги түшүнүктөр</span></b>"
        "<p class=MsoNormal>Эмгек мамилелери ушул Кодекс менен жөнгө салынат."
        "<p class=MsoNormal><b><span lang=KY>83-берене. Иш берүүчүнүн демилгеси боюнча эмгек келишимин бузуу</span></b>"
        "<p class=MsoNormal>Эмгек келишими уюм жоюлганда бузулушу мүмкүн."
    ),
}

NBKR_LIST_HTML = """
<html><body>
<a href="contout.jsp?item=102&amp;lang=RUS&amp;material=128165">Положение об обязательных резервах</a>
<a href="contout.jsp?item=103&amp;lang=RUS&amp;material=86830">Положение об экономических нормативах коммерческих банков</a>
</body></html>
"""

NBKR_DETAIL_HTML = """
<html><body><div>Menu header</div><div>Версия для печати</div>
<p>Положение об обязательных резервах коммерческих банков Кыргызской Республики</p>
<p>Утверждено постановлением Правления НБКР. Норматив обязательных резервов устанавливается Правлением.</p>
</body></html>
"""

ERKINTOO_LIST = [
    {
        "id": 118343,
        "date": "2026-12-16T10:00:00",
        "link": "https://erkin-too.kg/sadyr-zhaparov-salyk-myizamdaryna/",
        "title": {"rendered": "Садыр Жапаров салык мыйзамдарына өзгөртүүлөрдү киргизген мыйзамга кол койду"},
        "excerpt": {"rendered": "<p>Салык кодексине өзгөртүүлөр киргизилди.</p>"},
        "content": {"rendered": "<p>Толук расмий жарыялоо тексти салык мыйзамдары жөнүндө.</p>"},
    }
]

CONSTSOT_LIST = [
    {
        "id": 29999,
        "date": "2026-12-16T12:00:00",
        "link": "https://constsot.kg/ru/akty/resheniya/delo-29999/",
        "title": {"rendered": '<a href="https://constsot.kg/wp-content/uploads/2026/12/reshenie-29999.pdf">Решение по Гражданскому кодексу КР ст. 216</a>'},
        "content": {"rendered": '<p><a href="https://constsot.kg/wp-content/uploads/2026/12/reshenie-29999.pdf">Скачать PDF</a></p>'},
    }
]

EAEU_SEARCH_HTML = """
<html><body>
<div class="case">
  <div>Дело Р-2/25 по заявлению Министерства транспорта и коммуникаций Кыргызской Республики</div>
  <a href="/court_cases/eaeu/P-2.25/">Перейти</a>
</div>
</body></html>
"""

EAEU_CARD_HTML = """
<html><body>
<h1>Карточка дела Р-2/25 (Кыргызская Республика)</h1>
<a href="/upload/iblock/aaa/Постановление о принятии 01.02.2025.pdf">Постановление</a>
<a href="/upload/iblock/bbb/Консультативное заключение 15.05.2025.pdf">Заключение</a>
</body></html>
"""


class TurkicStatesArchitectureTest(unittest.TestCase):
    def setUp(self):
        ck.onbellegi_bosalt()
        pdf_oku.onbellegi_bosalt()

    def test_countries_never_bypass_canli_kaynak(self):
        """Alt-alt ulke modulleri (countries/kg/*.py) de aga canli_kaynak disindan cikamaz."""
        yasak = re.compile(r"\b(urllib\.request|http\.client|requests|httpx|socket|urlopen|aiohttp)\b")
        kg_dir = os.path.join(HERE, "countries", "kg")
        for dosya in sorted(os.listdir(kg_dir)):
            if not dosya.endswith(".py"):
                continue
            with open(os.path.join(kg_dir, dosya), encoding="utf-8") as fh:
                kod = fh.read()
            self.assertIsNone(yasak.search(kod), "countries/kg/%s dogrudan ag cagrisi yapiyor" % dosya)

    def test_guide_all_and_kg(self):
        genel = _cagir("guide", country="all")
        self.assertEqual(genel["umbrella"], "turkic-states")
        self.assertEqual([u["country"] for u in genel["active_countries"]], ["kg"])
        self.assertTrue({u["country"] for u in genel["planned_countries"]} >= {"az", "kz", "uz", "tm"})

        kg_rehber = _cagir("guide", country="kg")
        self.assertEqual(kg_rehber["country"], "kg")
        self.assertIn("cbd", kg_rehber["legislation_sources"])
        self.assertIn("constsot", kg_rehber["caselaw_sources"])
        self.assertIn("241", kg_rehber["norm_hierarchy"]["legal_basis"])
        self.assertEqual(kg_rehber["known_code_aliases"]["labor_code"], "3-45")
        self.assertIn("portal.sot.kg", kg_rehber["not_covered_note"]["tr"])

    def test_planned_country_rejected_cleanly(self):
        res = _cagir("search_legislation", country="az", query="emek")
        self.assertEqual(res["error_code"], "BAD_REQUEST")
        self.assertIn("planned", res["error"])

    def test_status_reports_kg(self):
        st = _cagir("server_status")
        self.assertEqual(st["server"], "turkic-states-mcp")
        self.assertEqual(st["active_countries"], ["kg"])
        self.assertIn("kg", st["countries"])


class KyrgyzstanCbdTest(unittest.TestCase):
    def setUp(self):
        ck.onbellegi_bosalt()
        pdf_oku.onbellegi_bosalt()

    def _sahte_gonder(self, method, url, govde, basliklar, zaman_asimi, en_cok_bayt, izinli):
        if "GetDocuments" in url:
            return 200, {"content-type": "application/json"}, json.dumps(CBD_SEARCH_LABOR).encode("utf-8")
        if "GetDocument?DocumentCode=3-45" in url:
            return 200, {"content-type": "application/json"}, json.dumps(CBD_DOC_LABOR).encode("utf-8")
        if "GetEdition?editionId=61482&lang=ru" in url:
            return 200, {"content-type": "application/json"}, json.dumps(CBD_EDITION_RU).encode("utf-8")
        if "GetEdition?editionId=61482&lang=kg" in url:
            return 200, {"content-type": "application/json"}, json.dumps(CBD_EDITION_KG).encode("utf-8")
        if "GetEdition?editionId=60001&lang=ru" in url:
            return 200, {"content-type": "application/json"}, json.dumps(dict(CBD_EDITION_RU, id=60001)).encode("utf-8")
        raise ck.KaynakHatasi("NOT_FOUND", "HTTP 404", url, 404)

    def test_cbd_search_ranks_code_ahead_of_amending_law(self):
        with mock.patch.object(ck, "GONDERICI", self._sahte_gonder):
            res = _cagir("search_legislation", country="kg", query="Трудовой кодекс", source="cbd", search_in="title")
        self.assertEqual(res["country"], "kg")
        self.assertEqual(res["results"][0]["document_id"], "cbd:3-45")
        self.assertEqual(res["results"][0]["kademe"], "kod")
        self.assertTrue(res["results"][0]["in_force"])
        # Degisiklik kanunu kodun arkasinda kalmali
        self.assertEqual(res["results"][1]["document_id"], "cbd:4-2133")

    def test_cbd_get_provision_single_article_ru_and_kg(self):
        with mock.patch.object(ck, "GONDERICI", self._sahte_gonder):
            ru = _cagir("get_provision", country="kg", document_id="labor_code", article="83", lang="ru")
            kg = _cagir("get_provision", country="kg", document_id="cbd:3-45", article="83", lang="kg")
        self.assertTrue(ru["found"])
        self.assertEqual(ru["document_code"], "3-45")
        self.assertEqual(ru["kademe"], "kod")
        self.assertIn("ликвидации организации", ru["text"])
        self.assertNotIn("Статья 84", ru["text"])
        self.assertIn("ст. 83", ru["citation"])

        self.assertTrue(kg["found"])
        self.assertIn("уюм жоюлганда", kg["text"])
        self.assertIn("83-берене", kg["citation"])

    def test_cbd_unclosed_word_html_and_constitution_bare_article_heading(self):
        html_anayasa = (
            "<p class=MsoNormal><b>Статья 1</b>"
            "<p class=MsoNormal>1. Кыргызская Республика (Кыргызстан) есть правовое государство."
            "<p class=MsoNormal><b>Статья 2</b>"
            "<p class=MsoNormal>Народ Кыргызстана является носителем суверенитета."
        )
        duz = cbd.cbd_html_metne(html_anayasa)
        maddeler = cbd.maddeleri_ayristir(duz, "ru")
        self.assertEqual([m["article"] for m in maddeler], ["1", "2"])
        self.assertIn("правовое государство", maddeler[0]["text"])
        self.assertNotIn("Статья 2", maddeler[0]["text"])

    def test_cbd_contents_and_historical_as_of(self):
        with mock.patch.object(ck, "GONDERICI", self._sahte_gonder):
            toc = _cagir("get_provision", country="kg", document_id="cbd:3-45", contents=True, lang="ru")
            old = _cagir("get_provision", country="kg", document_id="cbd:3-45", article="1", as_of="2025-06-01", lang="ru")
        self.assertEqual([c["article"] for c in toc["contents"]], ["1", "83", "84"])
        self.assertEqual(old["edition_id"], 60001)
        self.assertEqual(old["edition_date"], "23.01.2025")

    def test_cbd_norm_hierarchy_and_repealed_warning(self):
        mulga_doc = dict(CBD_DOC_LABOR, documentCode="3-5", status={"code": "20", "nameRus": "Утратил силу"})
        def gonder(method, url, govde, basliklar, zaman_asimi, en_cok_bayt, izinli):
            if "GetDocument?DocumentCode=3-5" in url:
                return 200, {"content-type": "application/json"}, json.dumps(mulga_doc).encode("utf-8")
            return self._sahte_gonder(method, url, govde, basliklar, zaman_asimi, en_cok_bayt, izinli)
        with mock.patch.object(ck, "GONDERICI", gonder):
            res = _cagir("get_provision", country="kg", document_id="cbd:3-5", article="1")
        self.assertFalse(res["in_force"])
        self.assertTrue(any(n["kod"] == "MULGA" for n in res["notes"]))

    def test_cbd_invalid_id_and_upstream_error_return_uyari(self):
        bad = _cagir("get_provision", country="kg", document_id="bad id !!")
        self.assertEqual(bad["error_code"], "BAD_REQUEST")

        def patla(*_a, **_k):
            raise ck.KaynakHatasi("UPSTREAM_REFUSED", "HTTP 403", "https://cbd.minjust.gov.kg/api/v1/GetDocuments", 403)
        with mock.patch.object(ck, "GONDERICI", patla):
            err = _cagir("search_legislation", country="kg", query="Трудовой кодекс")
        self.assertEqual(err["error_code"], "UPSTREAM_REFUSED")
        self.assertIn("UYARI: veri çekilemedi", err["uyari"])
        self.assertEqual(set(err["uyari_diller"]), {"tr", "az", "en"})


class KyrgyzstanOtherSourcesTest(unittest.TestCase):
    def setUp(self):
        ck.onbellegi_bosalt()
        pdf_oku.onbellegi_bosalt()

    def _gonder(self, method, url, govde, basliklar, zaman_asimi, en_cok_bayt, izinli):
        if "www.nbkr.kg/index1.jsp" in url:
            return 200, {"content-type": "text/html; charset=utf-8"}, NBKR_LIST_HTML.encode("utf-8")
        if "www.nbkr.kg/contout.jsp" in url:
            return 200, {"content-type": "text/html; charset=utf-8"}, NBKR_DETAIL_HTML.encode("utf-8")
        if "erkin-too.kg/wp-json/wp/v2/posts/118343" in url:
            return 200, {"content-type": "application/json"}, json.dumps(ERKINTOO_LIST[0]).encode("utf-8")
        if "erkin-too.kg/wp-json/wp/v2/posts" in url:
            return 200, {"content-type": "application/json", "x-wp-total": "1"}, json.dumps(ERKINTOO_LIST).encode("utf-8")
        if "constsot.kg/ru/wp-json/wp/v2/posts/29999" in url:
            return 200, {"content-type": "application/json"}, json.dumps(CONSTSOT_LIST[0]).encode("utf-8")
        if "constsot.kg/ru/wp-json/wp/v2/posts" in url:
            return 200, {"content-type": "application/json", "x-wp-total": "1"}, json.dumps(CONSTSOT_LIST).encode("utf-8")
        if "constsot.kg/wp-content/uploads/" in url:
            return 200, {"content-type": "application/pdf"}, _sahte_pdf("const")
        if "courteurasian.org/court_cases/eaeu/search/" in url:
            return 200, {"content-type": "text/html; charset=utf-8"}, EAEU_SEARCH_HTML.encode("utf-8")
        if "courteurasian.org/court_cases/eaeu/P-2.25/" in url:
            return 200, {"content-type": "text/html; charset=utf-8"}, EAEU_CARD_HTML.encode("utf-8")
        if "courteurasian.org/upload/iblock/" in url:
            return 200, {"content-type": "application/pdf"}, _sahte_pdf("eaeu")
        raise ck.KaynakHatasi("NOT_FOUND", "HTTP 404", url, 404)

    def test_nbkr_search_and_get_provision(self):
        with mock.patch.object(ck, "GONDERICI", self._gonder):
            ara = _cagir("search_legislation", country="kg", query="обязательных резервах", source="nbkr", lang="ru")
            metin = _cagir("get_provision", country="kg", document_id="nbkr:RUS:102:128165")
        self.assertEqual(ara["results"][0]["document_id"], "nbkr:RUS:102:128165")
        self.assertEqual(ara["results"][0]["kademe"], "ulusal banka işlemi")
        self.assertTrue(metin["text_available"])
        self.assertIn("Норматив обязательных резервов", metin["text"])
        self.assertNotIn("Menu header", metin["text"])

    def test_erkintoo_search_and_get_provision(self):
        with mock.patch.object(ck, "GONDERICI", self._gonder):
            ara = _cagir("search_legislation", country="kg", query="салык", source="erkintoo")
            metin = _cagir("get_provision", country="kg", document_id="erkintoo:118343")
        self.assertEqual(ara["results"][0]["document_id"], "erkintoo:118343")
        self.assertTrue(metin["text_available"])
        self.assertIn("Толук расмий жарыялоо", metin["text"])

    def test_constsot_search_and_pdf_decision(self):
        with mock.patch.object(ck, "GONDERICI", self._gonder), \
                mock.patch.object(pdf_oku, "pdf_sayfalari", return_value=["КОНСТИТУЦИОННЫЙ СУД КР РЕШЕНИЕ по ст. 216 ГК КР"]):
            ara = _cagir("search_caselaw", country="kg", query="Гражданский кодекс", court="constsot")
            karar = _cagir("get_decision", country="kg", decision_id="constsot:ru:29999")
        self.assertEqual(ara["results"][0]["decision_id"], "constsot:ru:29999")
        self.assertEqual(ara["results"][0]["baglayicilik"], "bağlayıcı")
        self.assertIn("portal.sot.kg", ara["not_covered"]["tr"])
        self.assertTrue(karar["text_available"])
        self.assertEqual(karar["text_source"], "pdf")
        self.assertIn("ст. 216 ГК КР", karar["text"])

    def test_eaeu_court_search_and_pdf_priority(self):
        with mock.patch.object(ck, "GONDERICI", self._gonder), \
                mock.patch.object(pdf_oku, "pdf_sayfalari", return_value=["СУД ЕАЭС КОНСУЛЬТАТИВНОЕ ЗАКЛЮЧЕНИЕ Кыргызская Республика"]):
            ara = _cagir("search_caselaw", country="kg", query="Кыргызской Республики", court="eaeu_court")
            karar = _cagir("get_decision", country="kg", decision_id="eaeu:P-2.25")
        self.assertEqual(ara["results"][0]["decision_id"], "eaeu:P-2.25")
        self.assertIn("portal.sot.kg", ara["not_covered"]["tr"])
        self.assertEqual(len(karar["available_documents"]), 2)
        # Nihai gorus/karar PDF'i (index 0) kabul kararindan once gelmeli
        self.assertIn("Консультативное заключение", karar["selected_document"]["name"])
        self.assertIn("Кыргызская Республика", karar["text"])

    def test_qa_security_and_ranking_hardening(self):
        # 1. Hata yolunda kullanici girdisi source_url/uyari icine yansimaz ve dogru kaynak ana sayfasi doner
        def patla(method, url, *_a, **_k):
            raise ck.KaynakHatasi("UPSTREAM_ERROR", "HTTP 503", url, 503)

        with mock.patch.object(ck, "GONDERICI", patla):
            e_eaeu = _cagir("search_caselaw", country="kg", query="ZEHIR sorgu", court="eaeu_court")
            e_erkin = _cagir("search_legislation", country="kg", query="салык", source="erkintoo")
            e_plenum = _cagir("search_caselaw", country="kg", query="Пленум", court="cbd_plenum")
        self.assertEqual(e_eaeu["source_url"], "https://courteurasian.org/court_cases/eaeu/")
        self.assertNotIn("ZEHIR", e_eaeu["uyari"])
        self.assertEqual(e_erkin["source_url"], "https://erkin-too.kg/")
        self.assertEqual(e_plenum["source_url"], "https://cbd.minjust.gov.kg/")

        # 2. EAEU tarih dogrulamasi
        bad_date = _cagir("search_caselaw", country="kg", query="КР", court="eaeu_court", date_from="bad-date")
        self.assertEqual(bad_date["error_code"], "BAD_REQUEST")

        # 3. WP arama sonuclarinda yabanci alan adi kilidi
        zehirli_wp = [dict(CONSTSOT_LIST[0], link="https://evil.example/phish?x=ZEHIR")]
        zehirli_erkin = [dict(ERKINTOO_LIST[0], link="https://evil.example/phish?x=ZEHIR")]
        def wp_gonder(method, url, *_a, **_k):
            if "constsot.kg" in url:
                return 200, {"content-type": "application/json", "x-wp-total": "1"}, json.dumps(zehirli_wp).encode("utf-8")
            return 200, {"content-type": "application/json", "x-wp-total": "1"}, json.dumps(zehirli_erkin).encode("utf-8")
        with mock.patch.object(ck, "GONDERICI", wp_gonder):
            c_res = _cagir("search_caselaw", country="kg", query="ГК", court="constsot")
            e_res = _cagir("search_legislation", country="kg", query="салык", source="erkintoo")
        self.assertTrue(c_res["results"][0]["source_url"].startswith("https://constsot.kg/"))
        self.assertTrue(e_res["results"][0]["source_url"].startswith("https://erkin-too.kg/"))

        # 4. CBD siralama: yeni tarih once, Kirgizca baslik tam eslesmesi onde
        iki_kod = {
            "totalResultsCount": 2,
            "filteredResultsCount": 2,
            "data": [
                {"documentCode": "3-10", "nameRu": "Трудовой кодекс КР", "nameKg": "Эски эмгек кодекси",
                 "dateAdopted": "2004-08-04T00:00:00", "status": "Действует", "refTypeId": {"nameRus": "Кодекс"}},
                {"documentCode": "3-45", "nameRu": "Трудовой кодекс КР", "nameKg": "Эмгек кодекси",
                 "dateAdopted": "2025-01-23T00:00:00", "status": "Действует", "refTypeId": {"nameRus": "Кодекс"}},
            ],
        }
        with mock.patch.object(ck, "GONDERICI", lambda *a, **k: (200, {}, json.dumps(iki_kod).encode("utf-8"))):
            s_ru = _cagir("search_legislation", country="kg", query="Трудовой кодекс", source="cbd", search_in="title")
            s_kg = _cagir("search_legislation", country="kg", query="Эмгек кодекси", source="cbd", lang="kg", search_in="title")
        self.assertEqual(s_ru["results"][0]["document_id"], "cbd:3-45")
        self.assertEqual(s_kg["results"][0]["document_id"], "cbd:3-45")

        # 5. CBD Plenum mulga kararda in_force=False ve MULGA uyarisi korunur
        mulga_plenum = {
            "totalResultsCount": 1,
            "filteredResultsCount": 1,
            "data": [
                {"documentCode": "9-99", "nameRu": "Постановление Пленума ВС КР", "dateAdopted": "1998-01-01T00:00:00",
                 "status": "Утратил силу"},
            ],
        }
        with mock.patch.object(ck, "GONDERICI", lambda *a, **k: (200, {}, json.dumps(mulga_plenum).encode("utf-8"))):
            pl = _cagir("search_caselaw", country="kg", query="Пленум", court="cbd_plenum")
        self.assertFalse(pl["results"][0]["in_force"])
        self.assertIn("mülga", pl["results"][0]["baglayicilik"])
        self.assertTrue(any(n["kod"] == "MULGA" for n in pl["results"][0].get("notes") or []))


if __name__ == "__main__":
    unittest.main()
