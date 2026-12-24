#!/usr/bin/env python3
"""台灣的山林季節資料：每天讀林業及自然保育署「台灣山林悠遊網」的開放資料。全程不用 AI。

來源（https://recreation.forest.gov.tw/Service/OpenData，適用政府資料開放平臺資料使用規範）：
  國家森林遊樂區基本資料（中、英）  /mis/api/BasicInfo/RA、/mis/api/EN/BasicInfo/RA
  步道基本資料（中、英）            /mis/api/BasicInfo/Trail、/mis/api/EN/BasicInfo/Trail
  園區訊息公告                      /mis/api/news?startDate=YYYY-MM-DD&endDate=YYYY-MM-DD
結果：data/auto/tw_forest.json
  areas   19 個國家森林遊樂區：代碼、中英文名稱、所在地、海拔、網址、介紹原文（copy），和介紹裡提到季節景觀的句子。
  trails  介紹或「特殊景觀」提到楓紅、變葉、賞雪、雲海、日出、櫻花的步道：中英文名稱、所在地、海拔、最佳造訪期、
          特殊景觀原文、介紹原文（guide）、提到的句子、從原文讀出來的月份（spans）。
  news    最近 15 個月標題提到這些季節景觀的官方公告：日期、標題、網址。
  kinds   每一筆屬於哪幾種：leaf 楓紅與變葉、snow 雪、cloud 雲海、sunrise 日出、cherry 櫻花、plum 梅花、azalea 杜鵑、firefly 螢火蟲。
規矩：只記官方寫的字，不自己推估日期。任何一個來源讀不到、或筆數少得不合理，就沿用上一次的檔案。

用法：python3 tw/forest.py data/auto"""
import datetime, json, pathlib, re, sys, time, urllib.request

BASE = "https://recreation.forest.gov.tw"
UA = "Mozilla/5.0 (compatible; seasons-data-fetch/1.0)"
NOW = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
# 地名裡的「雪」（大雪山、雪山、雪霸、雪見）和「櫻花鉤吻鮭」不算
KIND = [("leaf", r"楓紅|賞楓|楓葉|楓香|紅葉|槭|山毛櫸|變葉|變色葉|落羽松|銀杏"),
        ("snow", r"賞雪|雪景|白雪|瑞雪|積雪|降雪|下雪|雪季|追雪|霧淞|霧凇|銀白世界"),
        ("cloud", r"雲海|雲瀑"), ("sunrise", r"日出|曙光"),
        ("cherry", r"櫻花(?!鉤吻鮭)|山櫻|賞櫻|櫻(?=季|王|木|林)"), ("plum", r"梅花(?!鹿)|賞梅|寒梅"), ("azalea", r"杜鵑"), ("firefly", r"螢")]
KRE = [(k, re.compile(p)) for k, p in KIND]
Q = r"(上旬|中旬|下旬|初|底|中)?"
SPAN = re.compile(r"(\d{1,2})\s*(?:月\s*" + Q + r")?\s*[～~\-–—至到]\s*(?:翌年|隔年)?\s*(\d{1,2})\s*(?:月\s*" + Q + r"|(?=賞))")     # 原文偶爾漏了「月」字（3～4賞螢火蟲）
ONE = re.compile(r"(?<![\d～~\-–至到])(\d{1,2})\s*月(?:左右|份|間|時)?")


def get(path, tries=3):
    last = None
    for i in range(tries):
        try:
            rq = urllib.request.Request(BASE + path, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(rq, timeout=60) as r: return json.loads(r.read().decode("utf-8-sig"))
        except Exception as e:      # noqa: BLE001
            last = e; time.sleep(4 * (i + 1))
    raise RuntimeError(f"{path}: {last}")


def clean(t): return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t or "")).strip()
def kinds(t): return [k for k, r in KRE if r.search(t)]
def sents(t):
    """提到季節景觀的句子（原文，一句最長 120 字，最多 4 句）。"""
    out = []
    for s in re.split(r"(?<=[。！？!?])", clean(t)):
        s = s.strip()
        if s and kinds(s) and len(s) <= 120: out.append(s)
    return out[:4]
def spans(t):
    """原文寫明的月份：「11～1 月楓紅景觀」→ [11, 1, 原文, ["leaf"], "", ""]；「10月底至11月初…山毛櫸」→ [10, 11, 原文, ["leaf"], "底", "初"]。
    用頓號列舉的每一小段各看各的；沒有列舉的句子看整句。"""
    out = []
    for sent in re.split(r"[；;。]", clean(t)):
        parts = re.split(r"[、]", sent)
        for part in parts:
            ks = kinds(part) if len(parts) > 1 else kinds(sent)      # 一串用頓號列舉的，各看各的；整句只講一件事的，看整句
            if not ks: continue
            for m in SPAN.finditer(part):                              # 一句裡寫兩段月份的（3-6 月…及 10-12 月…）兩段都留
                if 1 <= int(m.group(1)) <= 12 and 1 <= int(m.group(3)) <= 12: out.append([int(m.group(1)), int(m.group(3)), part.strip()[:60], ks, m.group(2) or "", m.group(4) or ""])
    return out
def span1(sentence):
    ms = [int(x) for x in ONE.findall(sentence) if 1 <= int(x) <= 12]
    return [ms[0], ms[-1]] if ms else None


def main(out):
    out = pathlib.Path(out); f = out / "tw_forest.json"
    try:
        ra, ra_en = get("/mis/api/BasicInfo/RA"), get("/mis/api/EN/BasicInfo/RA")
        tr, tr_en = get("/mis/api/BasicInfo/Trail"), get("/mis/api/EN/BasicInfo/Trail")
        news = []; end = NOW.date()
        for _ in range(5):      # 一次要 90 天，往回 15 個月：去年同一季的公告也留著對照
            a = end - datetime.timedelta(days=89)
            news += get(f"/mis/api/news?startDate={a.isoformat()}&endDate={end.isoformat()}"); end = a - datetime.timedelta(days=1); time.sleep(1)
    except Exception as e:      # noqa: BLE001
        print("讀不到，沿用上一次的檔案：", e); return 0
    if len(ra) < 10 or len(tr) < 50: print("筆數太少，沿用上一次的檔案：", len(ra), len(tr)); return 0
    g = lambda r, *ks: next((r[k] for k in ks if r.get(k) not in (None, "")), "")
    en_ra = {g(r, "TYP_ID"): r for r in ra_en}; en_tr = {g(r, "TRAILID"): r for r in tr_en}
    areas = []
    for r in ra:
        i = g(r, "TYP_ID"); e = en_ra.get(i, {}); ss = sents(g(r, "RA_COPY"))
        areas.append(dict(id=i, zh=clean(g(r, "RA_name", "RA_NAME")), en=clean(g(e, "RA_name", "RA_NAME")), pos=clean(g(r, "ADMIN_Name", "ADMIN_NAME")), alt=clean(str(g(r, "RA_ALT"))), url=g(r, "URL"), url_en=g(e, "URL"), copy=clean(g(r, "RA_COPY"))[:2000],
                          say=[dict(t=s, k=kinds(s), m=span1(s), sp=spans(s)) for s in ss]))
    trails = []
    for r in tr:
        i = g(r, "TRAILID"); e = en_tr.get(i, {}); sp = clean(g(r, "TR_SPECIAL")); guide = g(r, "GUIDE_CONTENT"); ss = sents(guide); ks = sorted(set(kinds(sp)) | {k for s in ss for k in kinds(s)})
        if not ks: continue
        trails.append(dict(id=i, zh=clean(g(r, "TR_CNAME")), en=clean(g(e, "TR_CNAME")), pos=clean(g(r, "TR_POSITION")), pos_en=clean(g(e, "TR_POSITION")), alt=clean(str(g(r, "TR_ALT"))),
                           season=clean(g(r, "TR_BEST_SEASON")), season_en=clean(g(e, "TR_BEST_SEASON")), special=sp, spans=spans(sp), say=ss[:2], guide=clean(guide)[:1500], k=ks, kd=kinds(sp), url=g(r, "URL"), url_en=g(e, "URL")))
    seen = set(); nw = []
    for r in news:
        t = clean(g(r, "TITLE")); d = str(g(r, "ANN_DATE")); u = g(r, "URL"); ks = kinds(t)
        if not ks or len(d) != 8 or (d, t) in seen: continue
        seen.add((d, t)); nw.append(dict(d=f"{d[:4]}-{d[4:6]}-{d[6:]}", t=t, k=ks, url=u))
    nw.sort(key=lambda x: x["d"], reverse=True)
    doc = dict(source=dict(name="林業及自然保育署 台灣山林悠遊網 開放資料", url=BASE + "/Service/OpenData", terms="政府資料開放平臺資料使用規範"), fetched=NOW.strftime("%Y-%m-%dT%H:%M+08:00"),
               counts=dict(areas=len(areas), trails_all=len(tr), trails=len(trails), news_all=len(news), news=len(nw)), areas=areas, trails=trails, news=nw)
    old = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    same = all(old.get(k) == doc[k] for k in ("areas", "trails", "news"))
    if same: print("內容沒有變，不存檔"); return 0
    f.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(json.dumps(doc["counts"], ensure_ascii=False))
    for a in areas:
        if a["say"]: print("區", a["zh"], "|", a["en"], "|", [(s["m"], s["k"]) for s in a["say"]])
    for t in trails[:60]: print("道", t["id"], t["zh"], "|", t["en"], "|", t["season"], "|", t["special"], "|", t["spans"], t["k"])
    for n in nw[:40]: print("告", n["d"], n["k"], n["t"])
    return 0


if __name__ == "__main__": sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "data/auto"))
