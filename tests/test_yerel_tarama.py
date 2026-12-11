"""Yerel indekslerin haftalık taraması (yerel_tarama.py) ve iş akışı (yerel-indeks-taramasi.yml).

Sahte kaynaklar, paylaşılan retrieval.Index şemasıyla; ağ yok.

    python -m unittest discover -s tests -p "test_yerel_tarama.py"
"""

from __future__ import annotations

import importlib.util
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import indeks_ek as E  # noqa: E402
import yerel_tarama as Y  # noqa: E402

_spec = importlib.util.spec_from_file_location("retrieval_yerel_testi", os.path.join(ROOT, "pl-sejm-mcp",
                                                                                    "retrieval.py"))
R = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(R)

AKIS = os.path.join(ROOT, ".github", "workflows", "yerel-indeks-taramasi.yml")
KURUM = os.path.join(ROOT, ".github", "workflows", "kurum-taramasi.yml")
SIMDI = 1796112000.0          # 2026-12-01T08:00:00Z
TEXT_MARK = Y.ES_METIN_IMI


def _belge(ref: str, title: str = "Başlık", body: str = "gövde", **alanlar) -> dict:
    b = {"ref": ref, "title": title, "body": body, "url": "https://ornek/" + ref, "lang": "pl",
         "date": "2026-01-01", "status": "", "court": "SEJM", "subject": "", "citation": ref, "meta": {"n": 1}}
    b.update(alanlar)
    return b


def _indeks(yol: str, belgeler, durum=None):
    idx = R.Index(yol)
    for b in belgeler:
        idx.upsert(b)
    idx.db.commit()
    idx.reindex_fts()
    for k, v in (durum or {}).items():
        idx.set_state(k, v)
    return idx


def _sahte_crawl(belgeler, cagri=None):
    """Arka ucun crawl modülü yerine: Index ve verilen belgeleri yazan crawl()."""
    def crawl(index, *args, **kwargs):
        if cagri is not None:
            cagri.append((args, kwargs))
        for b in belgeler:
            index.upsert(b)
        index.db.commit()
        index.reindex_fts()
    return types.SimpleNamespace(Index=R.Index, crawl=crawl)


class TaramaBicimiTest(unittest.TestCase):
    def test_spain_scan_form_drops_the_text_head(self) -> None:
        tam = _belge("BOE-A-1", body="Ley 1/2000" + TEXT_MARK + "Artículo 1", status="derogada",
                     meta={"rango": "Ley", "text_chars": 10})
        bicim = Y.tarama_bicimi("es-boe-mcp", tam)
        self.assertEqual(bicim["body"], "Ley 1/2000")
        self.assertEqual(bicim["meta"], {"rango": "Ley"})
        self.assertEqual(bicim["status"], "vigente")
        self.assertEqual(tam["meta"]["text_chars"], 10)            # özgün belge değişmez
        self.assertEqual(Y.tarama_bicimi("es-boe-mcp", dict(tam, status="vigencia agotada"))["status"],
                         "vigencia agotada")

    def test_other_indexes_keep_the_document(self) -> None:
        b = _belge("DU/2026/1")
        self.assertIs(Y.tarama_bicimi("pl-sejm-mcp", b), b)

    def test_spain_fingerprint_ignores_only_the_head(self) -> None:
        ust = _belge("BOE-A-1", body="Ley 1/2000", status="vigente", meta={"rango": "Ley"})
        tam = dict(ust, body="Ley 1/2000" + TEXT_MARK + "Artículo 1", meta={"rango": "Ley", "text_chars": 10})
        self.assertEqual(Y.parmak("es-boe-mcp", ust), Y.parmak("es-boe-mcp", tam))
        self.assertNotEqual(Y.parmak("es-boe-mcp", ust), Y.parmak("es-boe-mcp", dict(ust, title="Otro")))
        self.assertRegex(Y.parmak("pl-sejm-mcp", ust), r"^[0-9a-f]{16}$")


class KayitTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dizin = tempfile.mkdtemp()

    def tearDown(self) -> None:
        shutil.rmtree(self.dizin, ignore_errors=True)

    def _yaz(self, **degis) -> str:
        kayit = {"parmak": 1, "indeks": "pl-sejm-mcp", "guncelleme": "2026-11-09T23:12:06Z", "belge": 1,
                 "kapsam": {}, "ozet": {"DU/2026/1": "0123456789abcdef"}}
        kayit.update(degis)
        yol = os.path.join(self.dizin, "parmak.json.gz")
        E._gz_yaz(yol, [__import__("json").dumps(kayit).encode()])
        return yol

    def test_round_trip(self) -> None:
        yol = os.path.join(self.dizin, "a", Y.PARMAK_ADI)
        Y.parmak_yaz(yol, {"parmak": 1, "indeks": "nl-rechtspraak-mcp", "guncelleme": "x", "belge": 0,
                           "kapsam": {"bas": "2026-10-05", "son": "2026-10-25"}, "ozet": {"ECLI:1": "a" * 16}})
        kayit = Y.parmak_oku(yol, "nl-rechtspraak-mcp")
        self.assertEqual(kayit["belge"], 1)

    def test_rejects_foreign_or_broken_registry(self) -> None:
        self.assertEqual(Y.parmak_oku(self._yaz())["belge"], 1)
        for degis in ({"indeks": "arthur-tr-hukuk-mcp"}, {"belge": 2}, {"ozet": {"x": "kısa"}},
                      {"kapsam": {"bas": "dün"}}, {"parmak": 2}, {"fazla": 1}):
            with self.subTest(degis=degis), self.assertRaises(E.EkHatasi):
                Y.parmak_oku(self._yaz(**degis))
        with self.assertRaises(E.EkHatasi):
            Y.parmak_oku(self._yaz(), "fi-finlex-mcp")

    def test_registry_from_an_index(self) -> None:
        yol = os.path.join(self.dizin, "nl.db")
        _indeks(yol, [_belge("ECLI:NL:1"), _belge("ECLI:NL:2")],
                {"coverage": "2026-10-05..2026-10-25 (summaries) | 2026-09-01..2026-09-03 (summaries)",
                 "last_crawl": "2026-10-26T12:38:43Z"}).db.close()
        kayit = Y.kayit_kur(yol, "nl-rechtspraak-mcp")
        self.assertEqual(kayit["belge"], 2)
        self.assertEqual(kayit["kapsam"], {"bas": "2026-09-01", "son": "2026-10-25"})
        self.assertEqual(kayit["guncelleme"], "2026-10-26T12:38:43Z")
        self.assertEqual(kayit["ozet"]["ECLI:NL:1"], Y.parmak("nl-rechtspraak-mcp", _belge("ECLI:NL:1")))


class PlanTest(unittest.TestCase):
    def test_scope_per_index(self) -> None:
        nl = Y.kapsam_plani("nl-rechtspraak-mcp", {"kapsam": {"bas": "2026-10-05", "son": "2026-10-25"}}, SIMDI)
        self.assertEqual(nl, {"bas": "2026-10-11", "son": "2026-12-01"})
        self.assertEqual(Y.kapsam_plani("ie-statutebook-mcp", {"kapsam": {}}, SIMDI),
                         {"yil_bas": 2025, "yil_son": 2026})
        self.assertEqual(Y.kapsam_plani("fi-finlex-mcp", {"kapsam": {}}, SIMDI), {"yil_bas": 2025, "yil_son": 2026})
        self.assertEqual(Y.kapsam_plani("pl-sejm-mcp", {"kapsam": {}}, SIMDI), {"yil_bas": 2015, "yil_son": 2026})

    def test_selection_is_new_or_changed(self) -> None:
        a, b, c = _belge("1"), _belge("2"), _belge("3")
        ozet = {"1": Y.parmak("pl-sejm-mcp", a), "2": Y.parmak("pl-sejm-mcp", b)}
        secilen = Y.secilenler("pl-sejm-mcp", [a, dict(b, title="yeni başlık"), c], ozet)
        self.assertEqual([x["ref"] for x in secilen], ["2", "3"])

    def test_spain_head_is_added_and_failures_wait(self) -> None:
        uykular = []

        def bas(ref):
            if ref == "BOE-A-2":
                raise OSError("zaman aşımı")
            return "Norma derogada por X" if ref == "BOE-A-3" else "Artículo 1"

        def durum(status, head):
            return "derogada" if head.startswith("Norma derogada") else status

        belgeler = [_belge(r, body="Ley", status="vigente", meta={"rango": "Ley"})
                    for r in ("BOE-A-1", "BOE-A-2", "BOE-A-3")]
        tamam, olmayan = Y.es_tamamla(belgeler, bas, durum, 1.0, uyu=uykular.append)
        self.assertEqual([b["ref"] for b in tamam], ["BOE-A-1", "BOE-A-3"])
        self.assertEqual(tamam[0]["body"], "Ley" + TEXT_MARK + "Artículo 1")
        self.assertEqual(tamam[0]["meta"], {"rango": "Ley", "text_chars": 10})
        self.assertEqual(tamam[1]["status"], "derogada")
        self.assertEqual(len(olmayan), 1)
        self.assertEqual(uykular, [1.0, 1.0])                       # ilk istekten önce beklemez


class TaraTest(unittest.TestCase):
    AD = "pl-sejm-mcp"

    def setUp(self) -> None:
        self.dizin = tempfile.mkdtemp()
        self.veri = os.path.join(self.dizin, "veri")
        self.taban = os.path.join(self.dizin, "taban.db")
        self.eski = [_belge("DU/2026/1"), _belge("DU/2026/2", title="Eski başlık")]
        _indeks(self.taban, self.eski, {"last_crawl": "2026-11-09T23:12:06Z", "coverage": "DU 2015-2026"}).db.close()
        Y.parmak_yaz(os.path.join(self.veri, self.AD, "ek", Y.PARMAK_ADI), Y.kayit_kur(self.taban, self.AD))
        self.taranan = [self.eski[0], dict(self.eski[1], title="Yeni başlık"), _belge("DU/2026/3")]

    def tearDown(self) -> None:
        shutil.rmtree(self.dizin, ignore_errors=True)

    def _tara(self, belgeler, cikti="cikti", **kw):
        return Y.tara(self.AD, self.veri, os.path.join(self.dizin, cikti), simdi=SIMDI, tarih="2026-12-01",
                      aralik=0, crawl=_sahte_crawl(belgeler), **kw)

    def _veriye_al(self, cikti="cikti") -> None:
        kaynak = os.path.join(self.dizin, cikti, self.AD, "ek")
        for ad in os.listdir(kaynak):
            shutil.copy(os.path.join(kaynak, ad), os.path.join(self.veri, self.AD, "ek", ad))

    def test_update_holds_new_and_changed_and_applies_like_a_crawl(self) -> None:
        ozet = self._tara(self.taranan)
        self.assertEqual((ozet["belge"], ozet["yeni"], ozet["degisen"]), (2, 1, 1))
        baslik, belgeler = E.dosya_oku(os.path.join(self.dizin, "cikti", self.AD, "ek", ozet["dosya"]), self.AD)
        self.assertEqual([b["ref"] for b in belgeler], ["DU/2026/2", "DU/2026/3"])
        self.assertEqual(baslik["durum"], {"last_crawl": "2026-12-01T08:00:00Z"})
        # Taban + ek, tabana aynı taramayı işleyen crawl ile aynı belgeleri taşır.
        sonra, tarli = os.path.join(self.dizin, "sonra.db"), os.path.join(self.dizin, "tarli.db")
        shutil.copy(self.taban, sonra)
        shutil.copy(self.taban, tarli)
        E.uygula(sonra, os.path.join(self.dizin, "cikti", self.AD, "ek"), self.AD, log=lambda m: None)
        idx = R.Index(tarli)
        _sahte_crawl(self.taranan).crawl(idx)
        idx.db.close()
        rapor = E.karsilastir(sonra, tarli)
        self.assertEqual((rapor["yalniz_a"], rapor["yalniz_b"], rapor["alani_farkli"]), (0, 0, 0))
        self.assertEqual(rapor["belge"], [3, 3])
        db = sqlite3.connect(sonra)
        self.assertEqual(dict(db.execute("SELECT k, v FROM state"))["last_crawl"], "2026-12-01T08:00:00Z")
        db.close()

    def test_unchanged_week_writes_an_empty_update_and_names_the_next_file(self) -> None:
        self._tara(self.taranan)
        self._veriye_al()
        ozet = self._tara(self.taranan, cikti="cikti2")
        self.assertEqual(ozet["belge"], 0)
        self.assertEqual(ozet["dosya"], "2026-12-01-2.jsonl.gz")
        baslik, belgeler = E.dosya_oku(os.path.join(self.dizin, "cikti2", self.AD, "ek", ozet["dosya"]), self.AD)
        self.assertEqual((baslik["belge"], belgeler), (0, []))
        self.assertEqual(Y.parmak_oku(os.path.join(self.dizin, "cikti2", self.AD, "ek", Y.PARMAK_ADI))["belge"], 3)

    def test_dry_run_writes_nothing(self) -> None:
        ozet = self._tara(self.taranan, kuru=True)
        self.assertEqual(ozet["belge"], 2)
        self.assertFalse(os.path.exists(os.path.join(self.dizin, "cikti")))

    def test_empty_source_or_missing_registry_stops(self) -> None:
        with self.assertRaises(Y.TaramaHatasi):
            self._tara([])
        self.assertFalse(os.path.exists(os.path.join(self.dizin, "cikti")))
        os.remove(os.path.join(self.veri, self.AD, "ek", Y.PARMAK_ADI))
        with self.assertRaises(Y.TaramaHatasi):
            self._tara(self.taranan)

    def test_netherlands_extends_its_coverage(self) -> None:
        nl = "nl-rechtspraak-mcp"
        taban = os.path.join(self.dizin, "nl.db")
        _indeks(taban, [_belge("ECLI:NL:1")], {"coverage": "2026-10-05..2026-10-25 (summaries)"}).db.close()
        Y.parmak_yaz(os.path.join(self.veri, nl, "ek", Y.PARMAK_ADI), Y.kayit_kur(taban, nl))
        cagri = []
        ozet = Y.tara(nl, self.veri, os.path.join(self.dizin, "nl"), simdi=SIMDI, tarih="2026-12-01", aralik=0,
                      crawl=_sahte_crawl([_belge("ECLI:NL:1"), _belge("ECLI:NL:2")], cagri))
        self.assertEqual(cagri[0][0][:2], ("2026-10-11", "2026-12-01"))
        baslik, _ = E.dosya_oku(os.path.join(self.dizin, "nl", nl, "ek", ozet["dosya"]), nl)
        self.assertEqual(baslik["durum"]["coverage"], "2026-10-05..2026-12-01 (summaries)")
        kayit = Y.parmak_oku(os.path.join(self.dizin, "nl", nl, "ek", Y.PARMAK_ADI), nl)
        self.assertEqual(kayit["kapsam"], {"bas": "2026-10-05", "son": "2026-12-01"})


def _akis(yol: str = AKIS) -> str:
    with open(yol, encoding="utf-8") as fh:
        return fh.read()


def _is(metin: str, ad: str) -> str:
    bas = metin.index("\n  %s:\n" % ad)
    sonraki = re.search(r"\n  [a-z_]+:\n", metin[bas + 1:])
    return metin[bas: bas + 1 + sonraki.start()] if sonraki else metin[bas:]


@unittest.skipUnless(os.path.exists(AKIS), ".github klasörü bu ortamda yok (imaj içi koşu)")
class IsAkisiTest(unittest.TestCase):
    def test_weekly_schedule_apart_from_the_regulator_scan(self) -> None:
        metin = _akis()
        self.assertIn('cron: "30 3 * * 0"', metin)
        self.assertNotIn("yerel_tarama", _akis(KURUM))
        self.assertRegex(metin, r"kuru:\n\s+description:[^\n]+\n\s+type: boolean")

    def test_all_five_indexes_and_polite_pace(self) -> None:
        metin = _akis()
        for ad in Y.INDEKSLER:
            self.assertIn(ad, _is(metin, "tara"))
            self.assertIn(ad, _is(metin, "yaz"))
        self.assertNotIn("--aralik", metin)                        # varsayılan 1 sn

    def test_every_action_is_pinned_and_no_secret(self) -> None:
        metin = _akis()
        for satir in re.findall(r"uses:\s*(\S+)", metin):
            self.assertRegex(satir, r"@[0-9a-f]{40}$")
        self.assertNotIn("secrets.", metin)

    def test_least_privilege_and_a_failed_scan_writes_nothing(self) -> None:
        metin = _akis()
        self.assertIn("permissions:\n  contents: read\n", metin.split("jobs:")[0])
        tara, yaz, tetikle = _is(metin, "tara"), _is(metin, "yaz"), _is(metin, "tetikle")
        self.assertIn("permissions:\n      contents: read\n", tara)
        self.assertNotIn("write", tara)
        self.assertEqual(tara.count("persist-credentials: false"), 2)
        self.assertIn("fail-fast: false", tara)
        self.assertIn("needs: tara", yaz)
        # Durum işlevi yok: GitHub success() ekler, matrisin tek bacağı düşse yaz koşmaz.
        self.assertNotRegex(yaz.split("runs-on")[0], r"always\(\)|failure\(\)|cancelled\(\)")
        self.assertIn("permissions:\n      contents: write\n      actions: read\n", yaz)
        self.assertIn("permissions:\n      actions: write\n", tetikle)
        self.assertIn("needs.yaz.outputs.yazildi == '1'", tetikle)
        for blok in (yaz, tetikle):
            self.assertNotIn("yerel_tarama.py tara", blok)       # kaynakları işleyen kod yazma yetkisiyle koşmaz

    def test_writes_only_checked_files_to_the_data_branch(self) -> None:
        metin = _akis()
        yaz = _is(metin, "yaz")
        self.assertIn("github.ref == 'refs/heads/master'", yaz)
        self.assertIn("!inputs.kuru", yaz)
        self.assertEqual(re.findall(r"push origin \S+", metin), ["push origin HEAD:refs/heads/veri/ek"])
        self.assertIn("python kod/indeks_ek.py dogrula --ad", yaz)
        self.assertIn("yerel_tarama.py dogrula --ad", yaz)
        self.assertIn("veri/ek bu koşu sırasında ilerledi", yaz)
        self.assertIn("fly-dagitim.yml/dispatches", _is(metin, "tetikle"))

    def test_registry_stays_on_the_data_branch(self) -> None:
        spec = importlib.util.spec_from_file_location("ek_getir_yerel", os.path.join(ROOT, ".github", "dagitim",
                                                                                     "ek_getir.py"))
        getir = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(getir)
        for ad in Y.INDEKSLER:
            yol = "%s/ek/%s" % (ad, Y.PARMAK_ADI)
            self.assertIsNone(getir.izinli(yol, "100644", "blob"))      # imaja girmez
            self.assertTrue(getir._PARMAK.match(yol))                   # uyarısız atlanır
            self.assertEqual(getir.izinli("%s/ek/2026-12-01.jsonl.gz" % ad, "100644", "blob"), ad)

    def test_regulator_scan_has_headroom(self) -> None:
        dakika = int(re.search(r"timeout-minutes: (\d+)", _is(_akis(KURUM), "tara")).group(1))
        self.assertGreaterEqual(dakika, 2 * 74)                     # en uzun koşu 74 dk (23.11.2026)


if __name__ == "__main__":
    unittest.main()
