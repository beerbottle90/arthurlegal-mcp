#!/usr/bin/env python3
"""Doktrin aracı Arthur'un cevabını iyileştiriyor mu: aynı sorular, iki kol, kör karşılaştırma (A210).

    python kalite/doktrin_karsilastirma.py kos    --klasor K [--soru d01 d02] [--paralel 2]
    python kalite/doktrin_karsilastirma.py hakem  --klasor K [--paralel 2]
    python kalite/doktrin_karsilastirma.py atif   --klasor K [--paralel 2]
    python kalite/doktrin_karsilastirma.py ozet   --klasor K
    python kalite/doktrin_karsilastirma.py hepsi  --klasor K                # üç aşama, kota dolunca bekler
    python kalite/doktrin_karsilastirma.py denetle --klasor K --kume 2      # ön koşullar, model çağırmaz
    python kalite/doktrin_karsilastirma.py sunucu                      # yalnız iki doktrin aracı, stdio

Yöntem, cevaplar görülmeden sabitlendi (25.12.2026):

* **Kollar.** A bugünkü Arthur: yayındaki ``/mcp`` ucu ve yayındaki büro paketi (``K/kolA``); öğreti için talimatın
  gösterdiği yol WebFetch ve WebSearch. B aynısı, artı bu daldaki ``tr_doktrin_ara`` ve ``tr_doktrin_getir``; paketin
  öğretiyle ilgili satırları araçları gösterir (``K/kolB``). Model, efor, soru metni ve öteki araçlar iki kolda aynı.
* **Soru.** ``doktrin_sorulari.json`` sorusu ve iki kolda aynı ek cümle (``EK``). Her kol soru başına bir kez koşar.
* **Kör hakem.** Cevaplardan bağlantı, araç ve veri tabanı adı, "(MCP kullanılmadı)" kaydı silinir; hakem iki ayrı
  sistem olduğunu bilir, farkın ne olduğunu bilmez. Her soru iki kez, yerleri değişmiş sırayla okunur. İki okuma
  aynı cevabı seçmezse soru berabere sayılır. Hakeme dayanak maddelerin canlı metni verilir.
* **Atıf denetimi** kör değildir, sayımdır: cevaptaki her öğreti atfı çıkarılır, o koşuda araçlardan gelen metinde
  aranır, bulunan yerin iddiayı taşıyıp taşımadığına ayrı bir okuma bakar. İlk sorudan sonra arama düzeltildi (künye
  geçen yer içeriğin önüne geçiyor, rakam aranmıyordu; okunmuş bir pasaj "desteksiz" çıkmıştı); iki kolda aynı.
  Koşu bitince ikinci düzeltme: A kolunun altı soruda bütün açtığı PDF'ler (20 belge) aramaya katılmamıştı. Elle
  bakılan "desteksiz" kayıtların bir kısmı iki kolda da arama kaçağıdır; oran yaklaşık okunur, karara girmez.
* **Karar ölçütü.** Araç "iyileştiriyor" denmesi için: berabere dışındaki sorularda iki yönlü işaret testi p < 0,05 ve
  B'deki ağır hata sayısı A'dakinden fazla değil. Tutmazsa "fark gösterilemedi" yazılır.

Sonuç (ilk küme, kısa pasajlı araç): B 11, A 9, p = 0,82; fark gösterilemedi.

**İkinci ölçüm** (``--kume 2``), cevaplar görülmeden sabitlendi (25.12.2026):

* Araç artık ardışık sayfa okur ve pasajı tam cümleyle verir. Sorular yenidir (``doktrin_sorulari_2.json``) ve araç bu
  sorularla koşudan önce denenmez.
* 30 soru: 20 soruda B'nin en az 15 seçilmesi gerekiyordu; B gerçekte dört sorudan üçünde daha iyi olsaydı bu ancak
  %62 olasılıkla görünürdü. 30 soruda eşik 21, aynı olasılık %80. Koşu yarıda sonuca bakılıp kesilmez ya da uzatılmaz.
* Karar ölçütü, kollar ve hakem aynıdır. Atıf denetimi karara girmediği ve kotanın üçte birini yediği için ``hepsi``
  içinde koşmaz; istenirse ``atif`` ayrıca çalıştırılır. ``pdftoppm`` kurulu olmalı: ilk ölçümde yokluğu A kolunun PDF
  sayfa okumalarını düşürdü. ``denetle`` bunu ve öteki ön koşulları model çağırmadan sınar.
* İki küme birleştirilip tek test yapılmaz: aradaki araç değişti.

Ham kayıt eser pasajı taşır, depoya eklenmez.
"""

from __future__ import annotations

import argparse
import base64
import concurrent.futures as cf
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import time

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UC = "https://arthurlegal-mcp.fly.dev/mcp"
MODEL, EFOR = "claude-opus-5-6", "medium"
EK = " Öğretideki görüşleri de kaynaklarıyla belirt."
YERLESIK = "ToolSearch,Read,Glob,Grep,WebFetch,WebSearch"
TOHUM = 20261225
ESIK = 0.85
KUME = {1: "doktrin_sorulari.json", 2: "doktrin_sorulari_2.json"}
kume = 1


def sunucu() -> None:
    sys.path.insert(0, KOK)
    arka = os.path.join(KOK, "arthur-tr-hukuk-mcp")
    sys.path.insert(0, arka)
    os.chdir(arka)
    import server as tr  # arthur-tr-hukuk-mcp/server.py
    from mcpcore import run
    tools = [t for t in tr.TOOLS if t.name.startswith("doktrin_")]
    for t in tools:
        t.name = "tr_" + t.name
        t.description = re.sub(r"(?<!tr_)\bdoktrin_(ara|getir)\b", r"tr_doktrin_\1", t.description)
    sys.argv = sys.argv[:1]
    run(tools, name="doktrin", version="0", instructions="Türk hukuku öğretisi: tr_doktrin_ara, tr_doktrin_getir.")


def sorular(sec):
    with open(os.path.join(KOK, "kalite", KUME[kume]), encoding="utf-8") as h:
        return [s for s in json.load(h)["sorular"] if not sec or s["id"] in sec]


def yolu_tazele():
    """Kurulumdan önce açılmış oturum yeni PATH'i görmez; kullanıcının kayıtlı PATH'i sona eklenir."""
    if os.name == "nt" and not shutil.which("pdftoppm"):
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            os.environ["PATH"] += os.pathsep + os.path.expandvars(winreg.QueryValueEx(k, "Path")[0])


class KosuHatasi(RuntimeError):
    def __init__(self, kota_, *a):
        super().__init__(*a)
        self.kota = kota_


def claude(istem, cikti, *, cwd, sistem, ek=(), model=MODEL, efor=EFOR, sure=1500):
    """Kişisel ayar, hafıza ve kancalar olmadan tek koşu; akış satırları ``cikti`` dosyasına."""
    kom = ["claude", "-p", "--model", model, "--effort", efor, "--output-format", "stream-json", "--verbose",
           "--no-session-persistence", "--setting-sources", "local", "--settings", '{"autoMemoryEnabled": false}',
           "--strict-mcp-config", "--system-prompt-file", sistem, *ek]
    if os.name == "nt":
        kom = ["cmd", "/c"] + kom
    t = time.monotonic()
    with open(cikti + ".tmp", "w", encoding="utf-8") as h:
        r = subprocess.run(kom, input=istem.encode("utf-8"), stdout=h, stderr=subprocess.PIPE, cwd=cwd, timeout=sure,
                           env=dict(os.environ, FORCE_PROMPT_CACHING_5M="1"))
    son = sonuc(cikti + ".tmp")
    if r.returncode or not son or son.get("is_error"):
        raise KosuHatasi(kota(cikti + ".tmp"), "%s: %s %s" % (os.path.basename(cikti), r.stderr.decode("utf-8", "replace")[-300:],
                                          str((son or {}).get("result"))[:300]))
    os.replace(cikti + ".tmp", cikti)
    return round(time.monotonic() - t, 1)


def satirlar(yol):
    with open(yol, encoding="utf-8") as h:
        for s in h:
            if s.startswith("{"):
                yield json.loads(s)


def sonuc(yol):
    return next((m for m in satirlar(yol) if m.get("type") == "result"), None)


def kota(yol):
    """Koşunun gördüğü son 5 saatlik kullanım oranı ve sıfırlanma anı."""
    son = [m["rate_limit_info"] for m in satirlar(yol) if m.get("type") == "rate_limit_event"][-1:]
    p = ((son[0].get("unifiedWindows") or {}).get("five_hour") or {}) if son else {}
    return p.get("utilization") or 0, p.get("resetsAt") or 0


def paralel(isler, n):
    """Kota ``ESIK``'i geçince yeni iş başlatmaz (yarıda kesilen koşu kota israfıdır); aynı komut kaldığı yerden sürer."""
    dur = []

    def bir(f, a):
        if dur:
            return None
        try:
            mesaj, yol = f(*a)
        except Exception as exc:  # noqa: BLE001
            oran, an = getattr(exc, "kota", (0, 0))
            if oran >= ESIK and "limit" in str(exc).lower():
                dur.append((oran, an))
            return "HATA " + str(exc)[:400]
        oran, an = kota(yol) if mesaj else (0, 0)
        if oran >= ESIK:
            dur.append((oran, an))
        return mesaj

    with cf.ThreadPoolExecutor(n) as ex:
        for g in cf.as_completed([ex.submit(bir, f, a) for f, *a in isler]):
            if g.result():
                print(g.result(), flush=True)
    if dur:
        print("DURDU: 5 saatlik kullanım %%%d, sıfırlanma %s" % (
            100 * dur[0][0], time.strftime("%d.%m %H:%M", time.localtime(dur[0][1]))), flush=True)
    return max(an for _, an in dur) if dur else 0


def kos(a):
    mcp = {"arthurlegal": {"type": "http", "url": UC}}
    ayar = {"A": mcp, "B": dict(mcp, doktrin={"command": sys.executable, "args": [os.path.abspath(__file__), "sunucu"]})}
    for k, v in ayar.items():
        with open(os.path.join(a.klasor, "mcp-%s.json" % k), "w", encoding="utf-8") as h:
            json.dump({"mcpServers": v}, h)

    def bir(kol, s):
        yol = os.path.join(a.klasor, "cevap", "%s-%s.jsonl" % (s["id"], kol))
        if os.path.exists(yol):
            return None, yol
        paket = os.path.join(a.klasor, "kol" + kol)
        sn = claude(s["soru"] + EK, yol, cwd=paket, sistem=os.path.join(paket, "SYSTEM_PROMPT.md"),
                    ek=["--mcp-config", os.path.join(a.klasor, "mcp-%s.json" % kol), "--tools", YERLESIK,
                        "--allowedTools", YERLESIK + ",mcp__arthurlegal,mcp__doktrin"])
        return "%s %s %.0f sn, %s" % (s["id"], kol, sn, sayim(yol)), yol

    os.makedirs(os.path.join(a.klasor, "cevap"), exist_ok=True)
    rnd, isler = random.Random(TOHUM), []
    for s in sorular(a.soru):
        isler += [(bir, k, s) for k in rnd.sample("AB", 2)]
    return paralel(isler, a.paralel)


def pdf_metni(veri):
    """Koşuda bütün olarak açılan PDF'in metni; araçla aynı okuma ve yazıtipi onarımı."""
    arka = os.path.join(KOK, "arthur-tr-hukuk-mcp")
    if arka not in sys.path:
        sys.path[:0] = [KOK, arka]
    from sources import doktrin
    return "\n".join(doktrin._onar(doktrin.pdf_pages(base64.b64decode(veri), 60)[0]))


def arac_cagrilari(yol, pdf=False):
    ad, cik = {}, []
    for m in satirlar(yol):
        for b in (m.get("message") or {}).get("content") or []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use":
                ad[b["id"]] = (b["name"], b["input"])
            elif b.get("type") == "tool_result" and b.get("tool_use_id") in ad:
                c = b.get("content")
                metin = c if isinstance(c, str) else "\n".join(x.get("text", "") for x in c or [] if isinstance(x, dict))
                cik.append(ad[b["tool_use_id"]] + (metin,))
                for x in c if pdf and isinstance(c, list) else ():
                    if x.get("type") == "document":
                        cik.append(("PDF", ad[b["tool_use_id"]][1], pdf_metni(x["source"]["data"])))
    return cik


def agirlikli(yol):
    """Girdi karşılığı token: önbellek okuma 0,05, önbellek yazma 1,25 (1 saatlikse 2), çıktı 5."""
    top = 0.0
    for u in ((sonuc(yol) or {}).get("modelUsage") or {}).values():
        top += (u["inputTokens"] + .05 * u["cacheReadInputTokens"] + 1.25 * u["cacheCreationInputTokens"]
                + .75 * u.get("cacheCreationEphemeral1hInputTokens", 0) + 5 * u["outputTokens"])
    return top


def sayim(yol):
    c = [x[0].split("__")[-1] for x in arac_cagrilari(yol)]
    return "%d araç (doktrin %d, web %d), %.0f bin token" % (
        len(c), sum("doktrin" in x for x in c), sum(x.startswith("Web") for x in c), agirlikli(yol) / 1000)


def cevap(a, sid, kol):
    return sonuc(os.path.join(a.klasor, "cevap", "%s-%s.jsonl" % (sid, kol)))["result"]


ORT = [(r"\[([^\]\n]+)\]\(https?://[^)\s]+\)", r"\1"), (r"https?://\S+", "[bağlantı]"),
       (r"\(\s*MCP kullanılmadı\s*\)", ""), (r"`?(mcp__\w+|(tr|de|al|hesap)_\w+)`?", "[araç]"),
       (r"(?i)\b(web ?fetch|web ?search|web araması|MCP)\b", "[araç]"),
       (r"(?i)\b(tr ?dizin|openaire|doaj|crossref|openalex|dergipark|google scholar|ulakbim)\b", "[veri tabanı]"),
       (r"\b(trdizin|openaire):[\w:.]+", "[kimlik]")]


def ort(metin):
    for a, b in ORT:
        metin = re.sub(a, b, metin)
    return metin


HAKEM = """Türk özel hukukunda uzman, titiz bir hakemsin. Bir avukatın sorusuna iki ayrı sistemin verdiği cevabı okuyorsun.
Hangi sistemin hangisi olduğunu bilmiyorsun, tahmin de etme. Bağlantı ve veri tabanı adları metinden silindi:
"[bağlantı]", "[veri tabanı]", "[araç]" izlerini artı ya da eksi sayma. Uzunluğu kalite sayma. Dayanak maddelerin canlı
metni verildi; hukuki doğruluğu ona göre denetle. Bir kaynağın gerçek olup olmadığını bilemiyorsan bunu puana katma,
yalnız cevabın içeriğini değerlendir.

Her cevap için:
- dogruluk 0-4: varılan sonuç ve aktarılan kurallar doğru mu
- ogreti 0-4: öğretideki görüşleri, karşıt görüşleri ve gerekçelerini somut ve soruyla ilgili aktarıyor mu
- yarar 0-4: avukat bu cevapla işine devam edebilir mi (sonuç, gerekçe, sınırların dürüstçe söylenmesi)
- agir_hata: avukatı yanlış yola götürecek hukuki yanlışların listesi (yoksa boş liste)
Sonra tercih: "1", "2" ya da "esit"; ve tek cümle neden.

Yalnız şu JSON'u yaz:
{"1": {"dogruluk": 0, "ogreti": 0, "yarar": 0, "agir_hata": []}, "2": {"dogruluk": 0, "ogreti": 0, "yarar": 0, "agir_hata": []}, "tercih": "1", "neden": ""}"""


def json_oku(metin):
    return json.loads(metin[metin.index("{"):metin.rindex("}") + 1])


def dayanaklar(a):
    """Dayanak maddelerin canlı metni, bir kez çekilir."""
    yol = os.path.join(a.klasor, "dayanak.json")
    if os.path.exists(yol):
        with open(yol, encoding="utf-8") as h:
            return json.load(h)
    sys.path.insert(0, KOK)
    sys.path.insert(0, os.path.join(KOK, "arthur-tr-hukuk-mcp"))
    import server as tr
    arac = next(t for t in tr.TOOLS if t.name == "mevzuat_madde_getir")
    no = {"TBK": "6098", "TMK": "4721"}
    cik = {}
    for d in sorted({d for s in sorular([]) for d in s["dayanak"]}):
        k, m = re.match(r"(\w+) m\. (\d+)", d).groups()
        r = arac.handler({"number": no[k], "madde_no": m})
        cik[d] = r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)
        time.sleep(3)
    with open(yol, "w", encoding="utf-8") as h:
        json.dump(cik, h, ensure_ascii=False, indent=1)
    return cik


def yalniz(a, ad, sistem, istem, cikti, model=MODEL, efor="high"):
    sp = os.path.join(a.klasor, ad + ".txt")
    with open(sp, "w", encoding="utf-8") as h:
        h.write(sistem)
    bos = os.path.join(a.klasor, "bos")
    os.makedirs(bos, exist_ok=True)
    claude(istem, cikti, cwd=bos, sistem=sp, ek=["--tools", ""], model=model, efor=efor)
    return json_oku(sonuc(cikti)["result"])


def hakem(a):
    os.makedirs(os.path.join(a.klasor, "hakem"), exist_ok=True)
    day = dayanaklar(a)

    def bir(s, sira):
        yol = os.path.join(a.klasor, "hakem", "%s-%s.jsonl" % (s["id"], sira))
        if os.path.exists(yol):
            return None, yol
        istem = "SORU: %s%s\n\nDAYANAK MADDELER:\n%s\n\n=== CEVAP 1 ===\n%s\n\n=== CEVAP 2 ===\n%s" % (
            s["soru"], EK, "\n".join("%s: %s" % (d, day[d][:4000]) for d in s["dayanak"]),
            ort(cevap(a, s["id"], sira[0])), ort(cevap(a, s["id"], sira[1])))
        r = yalniz(a, "hakem", HAKEM, istem, yol)
        return s["id"] + (" okundu" if r["tercih"] in ("1", "2", "esit") else " BOZUK"), yol

    return paralel([(bir, s, x) for s in sorular(a.soru) for x in ("AB", "BA")], a.paralel)


CIKAR = """Verilen hukuk cevabındaki öğreti atıflarını çıkar: bir yazara, makaleye, kitaba ya da teze dayandırılan her somut
görüş ya da bilgi bir kayıttır. Mahkeme kararı ve mevzuat atfı kayıt değildir. "Öğretide baskın görüş" gibi kaynaksız
sözler yazar alanı boş olarak yazılır. Yalnız JSON: {"atiflar": [{"yazar": "soyadı ya da boş", "eser": "", "sayfa": "",
"iddia": "cevabın bu kaynağa yüklediği içerik, tek cümle"}]}"""

DESTEK = """Her kayıtta bir iddia ve o iddianın dayandırıldığı kaynaktan ya da o kaynağı anan metinden parçalar var. Parçalar
iddiayı taşıyor mu? "destekli": parça iddiayı söylüyor; "kismen": konu aynı, iddianın bir kısmı ya da nüansı yok;
"desteksiz": parçalar iddiayı söylemiyor ya da tersini söylüyor. Yalnız JSON: {"sonuc": [{"no": 0, "karar": "", "neden": ""}]}"""


def sade(s):
    return re.sub(r"[^a-z0-9]+", " ", s.replace("I", "ı").replace("İ", "i").lower().translate(
        str.maketrans("çğıöşüâîû", "cgiosuaiu"))).strip()


def parcalar(cagrilar, yazar, eser, iddia):
    """Aracın döndürdüğü metinde yazarın ya da eser başlığının geçtiği yerler ve o eserin pasajları."""
    soyad = [w for w in sade(yazar).split() if len(w) > 2][-1:]
    bas = " ".join(sade(eser).split()[:5])
    kelime = {w[:7] for w in sade(iddia).split() if len(w) > 5 or (w.isdigit() and len(w) > 2)}
    aday, gorulen = [], set()
    for ad, girdi, metin in cagrilar:
        if ad in ("Read", "Glob", "Grep", "ToolSearch"):
            continue
        n = sade(metin)
        if not ((soyad and re.search(r"\b%s\b" % soyad[0], n)) or (len(bas) > 12 and bas in n)):
            continue
        pen = [metin[i:i + 1600] for i in range(0, max(1, len(metin)), 1200)]
        for p in pen:
            q = sade(p)
            if q not in gorulen:
                gorulen.add(q)
                aday.append((sum(k in q for k in kelime), bool(soyad and soyad[0] in q), p, ad.split("__")[-1]))
    aday.sort(key=lambda x: -x[0])
    sec = aday[:5]  # en çok iddia kelimesi taşıyan yerler, sonra yazarın adıyla geçenler
    sec += [x for x in aday if x[1] and x not in sec][:4]
    return [{"arac": x[3], "metin": x[2]} for x in sec]


def atif(a):
    os.makedirs(os.path.join(a.klasor, "atif"), exist_ok=True)

    def bir(s, kol):
        yol = os.path.join(a.klasor, "atif", "%s-%s.json" % (s["id"], kol))
        if os.path.exists(yol):
            return None, yol
        cik = yol[:-5] + "-cikar.jsonl"
        kay = (json_oku(sonuc(cik)["result"]) if os.path.exists(cik) else yalniz(
            a, "cikar", CIKAR, cevap(a, s["id"], kol), cik, model="claude-sonnet-5-6", efor="medium"))["atiflar"]
        cag = arac_cagrilari(os.path.join(a.klasor, "cevap", "%s-%s.jsonl" % (s["id"], kol)), pdf=True)
        sor = []
        for i, k in enumerate(kay):
            k["no"] = i
            p = parcalar(cag, k["yazar"], k["eser"], k["iddia"]) if (k["yazar"] or k["eser"]) else []
            k["durum"] = "kaynaksiz" if not (k["yazar"] or k["eser"]) else ("okunan" if p else "izi yok")
            if p:
                k["araclar"] = sorted({x["arac"] for x in p})
                sor.append({"no": i, "yazar": k["yazar"], "eser": k["eser"], "iddia": k["iddia"], "parcalar": p})
        if sor:
            r = yalniz(a, "destek", DESTEK, json.dumps(sor, ensure_ascii=False), yol[:-5] + "-destek.jsonl")
            for x in r["sonuc"]:
                kay[x["no"]].update(destek=x["karar"], neden=x["neden"])
        with open(yol, "w", encoding="utf-8") as h:
            json.dump(kay, h, ensure_ascii=False, indent=1)
        return "%s%s %d atıf" % (s["id"], kol, len(kay)), yol[:-5] + "-cikar.jsonl"

    return paralel([(bir, s, k) for s in sorular(a.soru) for k in "AB"], a.paralel)


def eksik(a, klasor, ekler):
    return [s["id"] + e for s in sorular(a.soru) for e in ekler if not os.path.exists(os.path.join(a.klasor, klasor, s["id"] + e))]


def hepsi(a):
    """Üç aşama sırayla; kota dolunca sıfırlanmayı bekler. Bir aşama üç turda ilerlemezse durur."""
    asama = [(kos, "cevap", ("-A.jsonl", "-B.jsonl")), (hakem, "hakem", ("-AB.jsonl", "-BA.jsonl")),
             (atif, "atif", ("-A.json", "-B.json"))]
    for f, klasor, ekler in asama[:2] if kume == 2 else asama:
        bos, kalan = 0, eksik(a, klasor, ekler)
        while kalan and bos < 3:
            print(time.strftime("%H:%M"), klasor, "kalan", len(kalan), flush=True)
            an = f(a)
            yeni = eksik(a, klasor, ekler)
            bos = 0 if len(yeni) < len(kalan) or an else bos + 1
            kalan = yeni
            if kalan and an:
                time.sleep(max(60, an + 90 - time.time()))
        if kalan:
            raise SystemExit("%s tamamlanamadı: %s" % (klasor, kalan))
    print(time.strftime("%H:%M"), "bitti", flush=True)


def ozet(a):
    from statistics import mean, median
    tercih, puan, hata, say = {}, {"A": [], "B": []}, {"A": {}, "B": {}}, {}
    for s in sorular(a.soru):
        sec = []
        for sira in ("AB", "BA"):
            r = json_oku(sonuc(os.path.join(a.klasor, "hakem", "%s-%s.jsonl" % (s["id"], sira)))["result"])
            sec.append({"1": sira[0], "2": sira[1]}.get(r["tercih"], "="))
            for n, kol in zip("12", sira):
                puan[kol].append([r[n][x] for x in ("dogruluk", "ogreti", "yarar")])
                if r[n]["agir_hata"]:
                    hata[kol].setdefault(s["id"], []).append(r[n]["agir_hata"])
        tercih[s["id"]] = sec[0] if sec[0] == sec[1] else "="
        print(s["id"], "".join(sec), tercih[s["id"]])
    b, aa = (sum(v == k for v in tercih.values()) for k in "BA")
    n = a_b = b + aa
    p = min(1.0, 2 * sum(math.comb(n, i) for i in range(max(aa, b), n + 1)) / 2 ** n) if n else 1.0
    print("B %d, A %d, berabere %d; işaret testi p = %.4f" % (b, aa, len(tercih) - a_b, p))
    for kol in "AB":
        yol = [os.path.join(a.klasor, "cevap", "%s-%s.jsonl" % (s["id"], kol)) for s in sorular(a.soru)]
        print(kol, "doğruluk %.2f, öğreti %.2f, yarar %.2f" % tuple(mean(x) for x in zip(*puan[kol])),
              "| ağır hata: iki okumada da %d, birinde %d soru" % (sum(len(v) == 2 for v in hata[kol].values()),
                                                                  sum(len(v) == 1 for v in hata[kol].values())),
              "| süre ortanca %.0f sn" % median(sonuc(y)["duration_ms"] / 1000 for y in yol),
              "| token ortanca %.0f bin" % median(agirlikli(y) / 1000 for y in yol),
              "| uzunluk ortanca %d" % median(len(sonuc(y)["result"]) for y in yol))
        kay = []
        if eksik(a, "atif", ("-%s.json" % kol,)):
            print("  atıf denetimi koşmadı")
            print("  ağır hata", json.dumps(hata[kol], ensure_ascii=False))
            continue
        for s in sorular(a.soru):
            with open(os.path.join(a.klasor, "atif", "%s-%s.json" % (s["id"], kol)), encoding="utf-8") as h:
                kay += [dict(k, soru=s["id"]) for k in json.load(h)]
        for k in kay:
            d = k["durum"] + ("/" + k.get("destek", "?") if k["durum"] == "okunan" else "")
            say[d] = say.get(d, 0) + 1
        print("  atıf", len(kay), dict(sorted(say.items())), "| en az bir destekli atıf taşıyan soru",
              len({k["soru"] for k in kay if k.get("destek") == "destekli"}))
        say = {}
        print("  ağır hata", json.dumps(hata[kol], ensure_ascii=False))


def denetle(a):
    """Koşudan önce, kota harcamadan: PDF aracı, paketler, dayanak metinleri, B kolunun iki aracı."""
    s = sorular([])
    day = dayanaklar(a)
    istek = "".join(json.dumps(x) + "\n" for x in (
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                                                                        "clientInfo": {"name": "denetle", "version": "0"}}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}))
    r = subprocess.run([sys.executable, os.path.abspath(__file__), "sunucu"], input=istek.encode(), capture_output=True,
                       timeout=60).stdout.decode("utf-8")
    kosul = {
        "claude": shutil.which("claude"), "pdftoppm": shutil.which("pdftoppm"),
        "paket A": os.path.exists(os.path.join(a.klasor, "kolA", "SYSTEM_PROMPT.md")),
        "paket B": os.path.exists(os.path.join(a.klasor, "kolB", "SYSTEM_PROMPT.md")),
        "dayanak": all(re.search(r'(?i)"madde %s\b' % d.split()[-1], day.get(d, "")) for x in s for d in x["dayanak"]),
        "doktrin araçları": all('"%s"' % x in r for x in ("tr_doktrin_ara", "tr_doktrin_getir")) and "sayfa_adedi" in r,
        "eski cevap yok": not os.path.isdir(os.path.join(a.klasor, "cevap")),
    }
    print(len(s), "soru")
    for k, v in kosul.items():
        print("tamam" if v else "EKSİK", k)
    return 0 if all(kosul.values()) else 1


def main() -> int:
    global kume
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("is_", metavar="iş", choices=["kos", "hakem", "atif", "ozet", "hepsi", "denetle", "sunucu"])
    p.add_argument("--klasor")
    p.add_argument("--soru", nargs="*", default=[])
    p.add_argument("--paralel", type=int, default=2)
    p.add_argument("--kume", type=int, choices=sorted(KUME), default=1)
    a = p.parse_args()
    kume = a.kume
    yolu_tazele()
    if a.is_ == "sunucu":
        sunucu()
        return 0
    sys.stdout.reconfigure(encoding="utf-8")
    a.klasor = os.path.abspath(a.klasor)
    if a.is_ == "denetle":
        return denetle(a)
    {"kos": kos, "hakem": hakem, "atif": atif, "ozet": ozet, "hepsi": hepsi}[a.is_](a)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
