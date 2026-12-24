#!/usr/bin/env python3
"""四季旅遊哪天去：每天自動抓資料。只用 Python 標準函式庫（讀環球影城月曆圖另外要 Pillow），不呼叫任何 AI。

用法：python3 fetch.py <輸出資料夾> [--only id,id] [--watch] [--fixtures 資料夾] [--today YYYY-MM-DD]

每個資料源都走同一條路：抓 → 解析 → 檢查 → 通過才覆蓋舊檔。
檢查沒過就保留上一次的好檔，把原因寫進 status.json，網站照舊用舊資料。
同一個資料源連續 3 天失敗，程式才回傳錯誤（GitHub 會寄信）。
"""
import csv, datetime as dt, gzip, hashlib, html.parser, io, json, pathlib, re, sys, time, urllib.error, urllib.parse, urllib.request

UA = "Mozilla/5.0 (compatible; seasons-data-fetch/1.0)"
JMA = "https://www.data.jma.go.jp"
# 生物季節觀測累年值 CSV 的編號（氣象廳，每年更新一次）
PHENO = {"001": "ume", "004": "sakura_kaika", "005": "sakura_mankai", "009": "ajisai", "011": "susuki", "013": "icho_koyo", "015": "kaede_koyo"}
FIX = None


def get(url, enc="utf-8", tries=2):
    if FIX:  # 測試用：改讀本機樣本檔
        return (FIX / re.sub(r"[^A-Za-z0-9_.]", "_", url.split("//", 1)[1])).read_bytes().decode(enc)
    err = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "ja,en;q=0.5"})
            with urllib.request.urlopen(req, timeout=25) as r:
                return r.read().decode(enc, errors="replace")
        except Exception as e:  # 網路錯誤：等一下再試
            err = e
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"抓不到 {url}: {err}")


def get_bytes(url, tries=2):
    if FIX:
        f = FIX / re.sub(r"[^A-Za-z0-9_.]", "_", url.split("//", 1)[1])
        return f.read_bytes() if f.exists() else None
    err = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404: return None  # 還沒公布
            err = e
        except Exception as e:
            err = e
        time.sleep(3 * (i + 1))
    raise RuntimeError(f"抓不到 {url}: {err}")


def runs(off, named, year):
    """連續 3 天以上放假、而且裡面有節日的區間 = 連假。off 是放假日集合，named 是 {日期: 節日名}。"""
    out, d = [], dt.date(year, 1, 1) - dt.timedelta(days=3)
    end = dt.date(year + 1, 1, 3)
    while d <= end:
        if d.isoformat() in off:
            e = d
            while (e + dt.timedelta(days=1)).isoformat() in off: e += dt.timedelta(days=1)
            names = [named[x.isoformat()] for x in (d + dt.timedelta(days=i) for i in range((e - d).days + 1)) if x.isoformat() in named]
            if (e - d).days >= 2 and names and e.year >= year and d.year <= year:
                out.append([d.isoformat(), e.isoformat(), names[0]])
            d = e
        d += dt.timedelta(days=1)
    return out


def weekends(year):
    d, out = dt.date(year - 1, 12, 25), set()
    while d <= dt.date(year + 1, 1, 7):
        if d.weekday() >= 5: out.add(d.isoformat())
        d += dt.timedelta(days=1)
    return out


def post(url, form, tries=2):
    if FIX:
        return (FIX / re.sub(r"[^A-Za-z0-9_.]", "_", url.split("//", 1)[1])).read_bytes().decode("utf-8")
    body, err = urllib.parse.urlencode(form).encode(), None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=body, headers={"User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded", "Accept-Language": "ko,en;q=0.5"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read().decode("utf-8", errors="replace")
        except Exception as e:
            err = e
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"抓不到 {url}: {err}")


def need(cond, msg):
    if not cond:
        raise ValueError(msg)


# ---------- 1. 氣象廳 生物季節觀測（櫻花、楓葉、銀杏、梅、紫陽花、芒草的歷年日期） ----------
def src_pheno(old, today):
    out = {}
    for no, key in PHENO.items():
        rows = list(csv.reader(io.StringIO(get(f"{JMA}/sakura/data/ruinenchi/{no}.csv", "shift_jis"))))
        need(len(rows) > 60 and rows[0][0].strip() == str(int(no)), f"{no}.csv 格式變了")
        head = [h.strip() for h in rows[1]]
        ycol = {int(h): i for i, h in enumerate(head) if re.fullmatch(r"(19|20)\d\d", h)}
        ncol = head.index("平年値")
        st = {}
        for r in rows[2:]:
            if len(r) <= ncol or not r[1].strip():
                continue
            name = r[1].replace("\u3000", "").strip()
            vals = {str(y): int(r[i]) for y, i in ycol.items() if r[i].strip().isdigit() and int(r[i]) > 0}
            st[name] = dict(y=vals, avg=int(r[ncol]) if r[ncol].strip().isdigit() else 0)
        need(len(st) >= 50, f"{no}.csv 只有 {len(st)} 個地點")
        out[key] = dict(no=no, title=rows[0][1].strip(), stations=st)
    # 已知的官方數字當錨點：東京櫻花開花 2021 = 3/14、2025 = 3/24
    tk = out["sakura_kaika"]["stations"]["東京"]["y"]
    need(tk.get("2021") == 314 and tk.get("2025") == 324, "東京櫻花開花日和已知數字不符")
    if old:  # 新檔的年份數不能比舊檔少
        for k in out:
            a = sum(len(s["y"]) for s in old.get(k, {}).get("stations", {}).values())
            b = sum(len(s["y"]) for s in out[k]["stations"].values())
            need(b >= a, f"{k} 的資料筆數變少（{a} → {b}）")
    return out, sum(len(s["y"]) for k in out for s in out[k]["stations"].values())


# ---------- 2. 氣象廳 今年的櫻花開花、滿開觀測（花季期間每天更新） ----------
class _Rows(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(); self.rows = []; self.cur = None; self.cell = None; self.title = ""; self._t = False
    def handle_starttag(self, tag, a):
        if tag == "tr": self.cur = []
        elif tag in ("td", "th") and self.cur is not None: self.cell = []
        elif tag == "title": self._t = True
    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.cur.append(re.sub(r"\s+", "", "".join(self.cell))); self.cell = None
        elif tag == "tr" and self.cur is not None:
            self.rows.append(self.cur); self.cur = None
        elif tag == "title": self._t = False
    def handle_data(self, d):
        if self.cell is not None: self.cell.append(d)
        if self._t: self.title += d


def _md(s):
    m = re.fullmatch(r"(\d+)月(\d+)日", s)
    return int(m.group(1)) * 100 + int(m.group(2)) if m else 0


def src_season(old, today):
    out = {}
    for kind in ("kaika", "mankai"):
        p = _Rows(); p.feed(get(f"{JMA}/sakura/data/sakura_{kind}.html"))
        m = re.search(r"(20\d\d)年", p.title)
        need(m, f"sakura_{kind}.html 標題沒有年份")
        st = {}
        for r in p.rows:  # 地点名 | 観測日 | 平年差 | 平年日 | 昨年差 | 昨年日 | 種類
            if len(r) >= 6 and _md(r[3]):
                st[r[0]] = dict(obs=_md(r[1]), avg=_md(r[3]), last=_md(r[5]))
        need(len(st) >= 40, f"sakura_{kind}.html 只讀到 {len(st)} 個地點")
        out[kind] = dict(year=int(m.group(1)), stations=st)
    need(out["kaika"]["stations"].get("東京", {}).get("avg") == 324, "東京開花平年日不是 3/24，版面可能變了")
    return out, sum(1 for k in out for s in out[k]["stations"].values() if s["obs"])


# ---------- 3. 氣象廳 現在的積雪深度（每小時更新，我們每天存一筆，累積成自己的每日歷史） ----------
def src_snow(old, today):
    rows = list(csv.reader(io.StringIO(get(f"{JMA}/stats/data/mdrr/snc_rct/alltable/snc00_rct.csv", "shift_jis"))))
    head = rows[0]
    need(len(head) >= 12 and "現在の積雪の深さ(cm)" in head, "積雪 CSV 欄位變了")
    ci, pi, ni = head.index("現在の積雪の深さ(cm)"), head.index("現在の積雪の深さの平年比（%）"), head.index("日平年値")
    st, stamp = {}, ""
    for r in rows[1:]:
        if len(r) <= ni: continue
        name = r[2].split("（")[0].strip()
        stamp = f"{r[4]}-{int(r[5]):02d}-{int(r[6]):02d} {int(r[7]):02d}:00"
        num = lambda x: int(x) if x.strip().lstrip("-").isdigit() else None
        st[f"{r[1]}|{name}"] = dict(cm=num(r[ci]), pct=num(r[pi]), avg=num(r[ni]))
    need(len(st) >= 200, f"積雪 CSV 只有 {len(st)} 個地點")
    need(abs((dt.date.fromisoformat(stamp[:10]) - today).days) <= 2, f"積雪資料時間 {stamp} 不是最近的")
    return dict(time=stamp, stations=st), sum(1 for s in st.values() if s["cm"])


# ---------- 4. 東京迪士尼 官方每日票價與營業時間（園方會陸續公布、調整） ----------
def src_tdr(old, today):
    out = dict(old or {}); out.setdefault("tdl", {}); out.setdefault("tds", {}); out.setdefault("changes", [])
    seen = 0
    for k in range(7):
        ym = f"{today.year + (today.month - 1 + k) // 12}{(today.month - 1 + k) % 12 + 1:02d}"
        for park in ("tdl", "tds"):
            page = get(f"https://www.tokyodisneyresort.jp/{park}/ticket/index/{ym}")
            m = re.search(r"var\s+ticketPopup\s*=\s*(?=\{)", page)
            if not m: continue  # 這個月還沒公布
            for day, v in json.JSONDecoder().raw_decode(page, m.end())[0].items():
                d = v.get(park) or {}
                try:
                    txt = d["info"]["G1"]["list"]["T1"]["ageText"]
                    yen = int(re.search(r"大人[:：]\s*[￥¥]([\d,]+)", txt).group(1).replace(",", ""))
                except Exception:
                    continue
                need(5000 <= yen <= 30000, f"{park} {day} 票價 {yen} 不合理")
                iso = f"{day[:4]}-{day[4:6]}-{day[6:]}"
                rec = dict(yen=yen, open=d.get("openTime", {}).get("open", ""), close=d.get("openTime", {}).get("close", ""))
                prev = out[park].get(iso)
                if prev and prev["yen"] != yen:  # 記下園方改價
                    out["changes"].append([today.isoformat(), park, iso, prev["yen"], yen])
                out[park][iso] = rec; seen += 1
            time.sleep(1.5)  # 慢慢抓，不給對方添麻煩
    need(seen >= 50, f"迪士尼只讀到 {seen} 天的票價")
    return out, seen


# ---------- 4b. 日本環球影城 官方票價等級日曆（官網每個月一張圖，由程式讀圖上的字母，不用 AI） ----------
# 官網頁面：https://www.usj.co.jp/web/ja/jp/tickets/buy/price-calendar
# 圖是白底灰格線的月曆：標題列、星期列，接著每週兩列（日期、等級 A–F）。
# 哪一格是哪一天由月曆本身決定（1 號星期幾），所以不用辨認日期數字，只要辨認等級字母。
# 只存讀出來的字母，圖片本身不存、不轉載。
USJ_IMG = "https://www.usj.co.jp/contentdata/usj/ja/jp/files/images/gds-images/usj-gds-tickets-buy-price-calendar-{m}-{y}-gallery-a.jpg"
USJ_PAGE = "https://www.usj.co.jp/web/ja/jp/tickets/buy/price-calendar"
USJ_MON = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]


def _spans(n, cnt, least, thick=12):
    """連續達標的位置合成一段；太粗的不是格線（是有底色的區塊）。"""
    out, s = [], -1
    for k in range(n + 1):
        on = k < n and cnt(k) >= least
        if on and s < 0: s = k
        if not on and s >= 0:
            if k - s < thick: out.append((s, k - 1))
            s = -1
    return out


def _glyph(B):
    """一個字母的黑白點陣 → A–F。靠形狀特徵：封閉空白的數目、左邊是不是一整條直線、底部多寬。
    兩個特徵互相矛盾就回傳 ?，整個月不採用。"""
    h, w = len(B), len(B[0])
    P = [[0] * (w + 2)] + [[0] + list(r) + [0] for r in B] + [[0] * (w + 2)]

    def fill(sy, sx):
        n, st = 0, [(sy, sx)]; P[sy][sx] = 2
        while st:
            y, x = st.pop(); n += 1
            for yy, xx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                if 0 <= yy < h + 2 and 0 <= xx < w + 2 and P[yy][xx] == 0:
                    P[yy][xx] = 2; st.append((yy, xx))
        return n
    fill(0, 0)
    holes = sum(1 for y in range(1, h + 1) for x in range(1, w + 1) if P[y][x] == 0 and fill(y, x) >= 6)
    left = sum(1 for r in B if r[0] or r[1]) / h                       # 最左邊兩排有墨的列數比例
    tl = bool(B[0][0] or B[0][1] or B[1][0] or B[1][1])                # 左上角有沒有墨
    stem, rnd = left >= 0.9 and tl, left <= 0.75 and not tl            # 左邊是直線／左邊是斜的或圓的
    bb = max(2, round(h * 0.15))
    xs = [x for r in B[h - bb:] for x in range(w) if r[x]]
    bot = (max(xs) - min(xs) + 1) / w if xs else 0                      # 底部墨跡的寬度比例
    if holes == 2 and stem: return "B"
    if holes == 1: return "D" if stem else "A" if rnd else "?"
    if holes == 0:
        if rnd: return "C"
        if stem: return "E" if bot >= 0.75 else "F" if bot <= 0.45 else "?"
    return "?"


def usj_read(raw, year, month):
    """一張月曆圖 → 這個月每天的等級字串（長度＝當月天數）。任何地方對不上就丟錯誤。"""
    from PIL import Image                                             # 只有這個資料源需要 Pillow
    im = Image.open(io.BytesIO(raw)).convert("L")
    W, H = im.size
    need(W >= 1200 and H >= 500, f"圖片大小 {W}x{H} 不像月曆")
    px = im.tobytes()
    line = bytes(1 if v < 206 else 0 for v in range(256))              # 格線 192、標題底 221、星期底 238、白 255
    ink = bytes(1 if v < 140 else 0 for v in range(256))               # 字 60
    hl = _spans(H, lambda y: px[y * W:(y + 1) * W].translate(line).count(1), W * 0.25)
    first = (dt.date(year, month, 1).weekday() + 1) % 7                # 星期日在第一欄
    nd = ((dt.date(year + (month == 12), month % 12 + 1, 1)) - dt.date(year, month, 1)).days
    weeks = (first + nd + 6) // 7
    need(len(hl) == 3 + 2 * weeks, f"{year}-{month:02d} 橫格線 {len(hl)} 條，應該 {3 + 2 * weeks} 條")
    y0, y1 = hl[2][1], hl[-1][0]
    vl = _spans(W, lambda x: px[y0 * W + x:(y1 + 1) * W:W].translate(line).count(1), (y1 - y0) * 0.8)
    need(len(vl) == 8, f"{year}-{month:02d} 直格線 {len(vl)} 條，應該 8 條")

    def cell(r, k):
        xa, xb, ya, yb = vl[k][1] + 4, vl[k + 1][0] - 4, hl[r][1] + 4, hl[r + 1][0] - 4
        rows = [px[y * W + xa:y * W + xb + 1].translate(ink) for y in range(ya, yb + 1)]
        ys = [i for i, r_ in enumerate(rows) if 1 in r_]
        if sum(r_.count(1) for r_ in rows) < 20: return None
        x0 = min(r_.index(1) for r_ in rows if 1 in r_); x1 = max(r_.rindex(1) for r_ in rows if 1 in r_)
        return [list(r_[x0:x1 + 1]) for r_ in rows[ys[0]:ys[-1] + 1]]

    out = ""
    for w in range(weeks):
        for k in range(7):
            day = w * 7 + k - first + 1
            dq, lq = cell(2 + 2 * w, k), cell(3 + 2 * w, k)
            if not 1 <= day <= nd:
                need(dq is None and lq is None, f"{year}-{month:02d} 月曆外的格子有字，圖和月份對不上")
                continue
            need(dq is not None and lq is not None, f"{year}-{month:02d}-{day:02d} 的格子是空的")
            need(8 <= len(lq[0]) <= 40 and 12 <= len(lq) <= 40, f"{year}-{month:02d}-{day:02d} 的字大小 {len(lq[0])}x{len(lq)} 不對")
            ch = _glyph(lq)
            need(ch != "?", f"{year}-{month:02d}-{day:02d} 的等級認不出來")
            out += ch
    return out


def src_usj(old, today):
    out = dict(old or {}); out.setdefault("days", {}); out.setdefault("changes", []); out.setdefault("read", {})
    got, errs = 0, []
    for k in range(6):                                                 # 這個月起往後 6 個月，官網通常放 3 個月
        y, m = today.year + (today.month - 1 + k) // 12, (today.month - 1 + k) % 12 + 1
        url = USJ_IMG.format(m=USJ_MON[m - 1], y=y)
        try:
            if FIX:
                raw = get_bytes(url)
            else:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60) as r:
                    raw = r.read()
        except Exception as e:                                         # 還沒公布的月份官網回 500
            if k == 0: raise RuntimeError(f"這個月的月曆圖抓不到: {e}")
            continue
        if not raw or raw[:2] != b"\xff\xd8":                          # 不是 JPEG
            need(k > 0, "這個月的月曆圖不是圖片")
            continue
        try:
            s = usj_read(raw, y, m)
        except Exception as e:
            errs.append(str(e)[:120]); continue
        for i, ch in enumerate(s):
            iso = f"{y}-{m:02d}-{i + 1:02d}"
            prev = out["days"].get(iso)
            if prev and prev != ch: out["changes"].append([today.isoformat(), iso, prev, ch])   # 記下園方改等級
            out["days"][iso] = ch
        out["read"][f"{y}-{m:02d}"] = today.isoformat(); got += 1
        time.sleep(1.5)
    need(got >= 1, "一個月都沒讀成功：" + "；".join(errs))
    keep = (today - dt.timedelta(days=45)).isoformat()                 # 過去的日子留 45 天就好
    out["days"] = {d: v for d, v in sorted(out["days"].items()) if d >= keep}
    out["read"] = {k: v for k, v in sorted(out["read"].items()) if k >= keep[:7]}
    out["changes"] = out["changes"][-200:]
    out.update(url=USJ_PAGE, checked=today.isoformat(), errors=errs)
    return out, got


# ---------- 5. 日本內閣府 國定假日 CSV（每年公布下一年） ----------
def src_jp_holidays(old, today):
    rows = list(csv.reader(io.StringIO(get("https://www8.cao.go.jp/chosei/shukujitsu/syukujitsu.csv", "shift_jis"))))
    out = {}
    for r in rows[1:]:
        m = re.fullmatch(r"(\d{4})/(\d{1,2})/(\d{1,2})", r[0].strip()) if r else None
        if m: out[f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"] = r[1].strip()
    need(len(out) >= 900 and out.get("2027-01-01") == "元日", "日本假日 CSV 內容不對")
    return out, len(out)


# ---------- 6. 台灣 行政院人事行政總處 辦公日曆表（官方 CSV，每年公布下一年） ----------
TW_KNOWN = {  # 資料集頁面讀不到時的備用網址
    2026: "https://www.dgpa.gov.tw/FileConversion?filename=dgpa/files/202506/a52331bd-a189-466b-b0f0-cae3062bbf74.csv&nfix=&name=115.csv",
    2027: "https://www.dgpa.gov.tw/FileConversion?filename=dgpa/files/202607/f538b1ff-ba60-4c63-9477-10db8e6612d1.csv&nfix=&name=116.csv",
}


def src_tw_holidays(old, today):
    out = dict(old or {})
    try:  # 先從政府資料開放平臺找最新的檔案網址（新年度的檔案每年網址不同）
        page = get("https://data.gov.tw/api/v2/rest/dataset/14718")
    except Exception:
        page = ""
    found = {}
    for m in re.finditer(r"https://www\.dgpa\.gov\.tw/FileConversion\?filename=(dgpa/files/\d+/[0-9a-f-]+\.csv)[^\"\\\s]*", page):
        url = m.group(0).replace("&amp;", "&")
        name = urllib.parse.unquote(url)
        y = re.search(r"name=(\d{3})", name)
        if y and "Google" not in name:
            found[int(y.group(1)) + 1911] = "https://www.dgpa.gov.tw/FileConversion?filename=" + m.group(1) + "&nfix=&name=cal.csv"  # 後面的檔會蓋掉前面的（更新版）
    got = 0
    for year in (today.year, today.year + 1):
        url = found.get(year) or TW_KNOWN.get(year)
        if not url: continue
        raw = get_bytes(url)
        if not raw: continue
        rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig", errors="replace"))))
        need(rows and rows[0][:3] == ["西元日期", "星期", "是否放假"], f"台灣 {year} 辦公日曆表欄位變了")
        off, named = set(), {}
        for r in rows[1:]:
            if len(r) < 3 or not re.fullmatch(r"\d{8}", r[0]): continue
            iso = f"{r[0][:4]}-{r[0][4:6]}-{r[0][6:]}"
            if r[2].strip() == "2": off.add(iso)
            if len(r) > 3 and r[3].strip() and r[2].strip() == "2" and r[3].strip() != "補假": named[iso] = r[3].strip()
        need(len(rows) >= 365 and 105 <= len(off) <= 130 and all(x.startswith(str(year)) for x in off), f"台灣 {year} 放假天數 {len(off)} 不合理")
        out[str(year)] = dict(off=sorted(off), named=named, runs=runs(off | {x for x in weekends(year) if not x.startswith(str(year))}, named, year))
        got += 1
    need(got >= 1, "台灣辦公日曆表一年都沒抓到")
    if "2027" in out:  # 已知的官方日期當錨點
        need(out["2027"]["named"].get("2027-06-09") == "端午節" and out["2027"]["named"].get("2027-09-15") == "中秋節", "台灣 2027 端午或中秋日期不符")
    return out, sum(len(v["off"]) for v in out.values())


# ---------- 7. 韓國公休日（開源資料庫 Nager.Date，不需金鑰；韓國官方入口只開放韓國國民申請） ----------
def src_kr_holidays(old, today):
    out = dict(old or {})
    for year in (today.year, today.year + 1):
        j = json.loads(get(f"https://date.nager.at/api/v3/PublicHolidays/{year}/KR"))
        named = {h["date"]: h["localName"] for h in j if "Public" in (h.get("types") or ["Public"])}
        need(10 <= len(named) <= 25, f"韓國 {year} 只有 {len(named)} 個公休日")
        out[str(year)] = dict(named=named, runs=runs(set(named) | weekends(year), named, year))
    if "2027" in out:  # 和韓國政府公布的 2027 年月曆要項比對
        r = {(a, b) for a, b, _ in out["2027"]["runs"]}
        need(("2027-02-06", "2027-02-09") in r and ("2027-09-14", "2027-09-16") in r, "韓國 2027 春節或中秋連假和官方公布不符")
    return out, sum(len(v["named"]) for v in out.values())


# ---------- 8. 富士市公所 富士山能見度紀錄（每年一份 PDF；這裡只偵測有沒有新的一份，數字由人核對後更新） ----------
def src_fuji(old, today):
    out = dict(old or {})
    for year in (today.year - 1, today.year):
        raw = get_bytes(f"https://www.city.fuji.shizuoka.jp/documents/7545/fujisan-kiroku{year}.pdf")
        if not raw or raw[:5] != b"%PDF-": continue
        sha = hashlib.sha256(raw).hexdigest()[:12]
        if out.get(str(year), {}).get("sha") != sha:
            out[str(year)] = dict(sha=sha, seen=today.isoformat(), bytes=len(raw))
    need(out, "富士山能見度紀錄一份都沒抓到")
    return out, len(out)


# ---------- 9. 韓國氣象廳 季節觀測（首爾、釜山、大邱、濟州的櫻花、銀杏、楓葉歷年日期） ----------
# 來源是氣象資料開放入口網站的「계절관측」查詢頁，和在網頁上按「조회」送出的是同一張表單，不用登入。
# 該廳公開資料採公共著作物自由利用許可（공공누리）第 1 類型：可以利用，要標示出處。
# 花季（3–5 月、10–12 月）每天查一次，其他月份一週一次；每次只送一個請求。
KMA_URL = "https://data.kma.go.kr/data/seasonObs/seasonObsDataList.do?pgmNo=648"
KMA_STN = [("seoul", "서울", 108, "312_108"), ("busan", "부산", 159, "313_159"), ("daegu", "대구", 143, "314_143"), ("jeju", "제주", 184, "327_184")]
KMA_LEAF = ["단풍시작", "단풍시작(평비)", "단풍절정", "단풍절정(평비)", "단풍끝", "단풍끝(평비)", "낙옆시작", "낙옆시작(평비)", "낙옆끝", "낙옆끝(평비)"]
KMA_HEAD = ["발아", "발아(평비)", "개화", "개화(평비)", "만발", "만발(평비)"] + KMA_LEAF * 2      # 벚나무 6 欄、은행나무 10 欄、단풍나무 10 欄
KMA_COL = dict(cherry_bloom=3, cherry_full=5, ginkgo_start=7, ginkgo_peak=9, maple_start=17, maple_peak=19)   # 第 0 欄是年度


class _KMA(html.parser.HTMLParser):
    """結果頁：每個測站一個 <div class="info_tbl">（裡面寫「지점 測站名」），後面跟一張 <table class="tbl">"""
    def __init__(self):
        super().__init__(); self.tabs = []; self.info = None; self.depth = 0; self.last = ""; self.rows = None; self.cur = None; self.cell = None
    def handle_starttag(self, tag, a):
        cls = (dict(a).get("class") or "").split()
        if tag == "div":
            if self.info is not None: self.depth += 1
            elif "info_tbl" in cls: self.info = []; self.depth = 1
        elif tag == "table" and "tbl" in cls: self.rows = []
        elif self.rows is not None:
            if tag == "tr": self.cur = []
            elif tag in ("td", "th") and self.cur is not None: self.cell = []
    def handle_endtag(self, tag):
        if tag == "div" and self.info is not None:
            self.depth -= 1
            if not self.depth: self.last = re.sub(r"\s+", " ", "".join(self.info)).strip(); self.info = None
        elif self.rows is not None:
            if tag in ("td", "th") and self.cell is not None: self.cur.append(re.sub(r"\s+", "", "".join(self.cell))); self.cell = None
            elif tag == "tr" and self.cur is not None: self.rows.append(self.cur); self.cur = None
            elif tag == "table": self.tabs.append((self.last, self.rows)); self.rows = None
    def handle_data(self, d):
        if self.info is not None: self.info.append(d)
        if self.cell is not None: self.cell.append(d)


def _kr_count(d):
    return sum(1 for s in d.get("stations", {}).values() for k in KMA_COL for v in s.get(k, []) if v)


def src_kr_pheno(old, today):
    season = today.month in (3, 4, 5, 10, 11, 12)
    if old and old.get("checked") and (today - dt.date.fromisoformat(old["checked"])).days < (1 if season else 7):
        return old, _kr_count(old)
    form = dict(pgmNo="648", menuNo="627", lrgClssCd="SFC", mddlClssCd="SFC03", serviceSe="F00102", dataFormCd="F00512", elementCds="DB006205,DB006302,DB006301",
                elementGroupSns="DB038004,DB038005", startDt="1996", endDt=str(today.year), stnIds=",".join(s[3] for s in KMA_STN))
    p = _KMA(); p.feed(post(KMA_URL, form))
    tabs = {name.split("지점")[-1].strip(): rows for name, rows in p.tabs}
    years = list(range(1996, today.year + 1)); st = {}
    for slug, ko, no, _ in KMA_STN:
        rows = tabs.get(ko)
        need(rows and len(rows) > 20, f"韓國 {ko} 的表格不見了")
        need(rows[0][:4] == ["년도", "벚나무", "은행나무", "단풍나무"] and rows[1] == KMA_HEAD, f"韓國 {ko} 的表頭變了")
        by = {int(r[0]): r for r in rows[2:] if len(r) == 27 and re.fullmatch(r"(19|20)\d\d", r[0])}
        rec = dict(ko=ko, no=no)
        for key, i in KMA_COL.items():
            col = []
            for y in years:
                m = re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)", by[y][i]) if y in by else None     # 「결측」（缺測）和空白都算沒有紀錄
                col.append(m.group(2) + m.group(3) if m and int(m.group(1)) == y else None)
            rec[key] = col
        st[slug] = rec
    out = dict(source="기상청 기상자료개방포털 계절관측 (data.kma.go.kr)", checked=today.isoformat(), fields=list(KMA_COL), years=years, stations=st)
    # 已知的官方數字當錨點：首爾櫻花開花 2021 = 3/24、2025 = 4/4、2026 = 3/29（韓國氣象廳新聞稿）
    sb = dict(zip(years, st["seoul"]["cherry_bloom"]))
    need(sb.get(2021) == "0324" and sb.get(2025) == "0404" and sb.get(2026) == "0329", "首爾櫻花開花日和已知數字不符")
    n = _kr_count(out)
    need(n >= 600, f"韓國季節觀測只有 {n} 筆")
    if old:
        need(n >= _kr_count(old), f"韓國季節觀測筆數變少（{_kr_count(old)} → {n}）")
        if old.get("stations") == st and old.get("years") == years and (today - dt.date.fromisoformat(old["checked"])).days < 7:
            return old, n     # 內容沒變：一週才改一次查詢日期，免得每天多一筆沒有意義的存檔
    return out, n


# ---------- 10. 煙火大會：每天看主辦單位的網頁上有沒有出現今年、明年的日期 ----------
# 煙火大會的日期是主辦單位公布的，通常春天才公布。這裡只記「網頁上出現了哪些日期」，不判斷哪一個才是舉辦日：
# 網站那邊會拿它和往年的規則（固定幾月幾號、幾月最後一個星期六）比對，對得上才標成官方已公布。
# 一場一天只讀一次首頁，讀不到就沿用上一次的紀錄。
HANABI = [("makomanai", "https://www.makomanai-hanabi.com/", "花火"), ("tenjin", "https://osakatemmangu.or.jp/saijireki/tjm", "天神祭"), ("sumida", "https://www.sumidagawa-hanabi.com/", "隅田川"),
          ("nagaoka", "https://nagaokamatsuri.com/", "長岡"), ("sendai", "https://sendai-tanabatahanabi.com/", "花火"), ("biwako", "https://www.biwako-visitors.jp/hanabi/", "花火"),
          ("aomori", "https://www.nebuta.jp/", "ねぶた"), ("kanmon", "https://kanmon-hanabi.love/", "花火"), ("suwako", "https://suwako-hanabi.com/", "花火"),
          ("omagari", "https://www.omagari-hanabi.com/", "花火"), ("atami", "https://www.ataminews.gr.jp/event/8/", "花火"), ("yodogawa", "https://www.yodohanabi.com/", "花火"),
          ("tsuchiura", "https://www.tsuchiura-hanabi.jp/", "花火"), ("seoul", "https://www.hanwhafireworks.com/", "불꽃"), ("busan", "https://www.bfo.or.kr/", "불꽃")]
_HD = [(re.compile(r"(20\d\d)\s*[年년]\s*(\d{1,2})\s*[月월]\s*(\d{1,2})\s*[日일]"), None),
       (re.compile(r"令和\s*(\d{1,2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日"), 2018),
       (re.compile(r"(?<![\d.])(20\d\d)\s*[./-]\s*(\d{1,2})\s*[./-]\s*(\d{1,2})(?![\d])"), None)]
_HNEXT = re.compile(r"\s*(?:[（(][^）)]{1,4}[）)])?\s*[・、,~〜～\-]\s*(\d{1,2})\s*[日일]")     # 「8月2日（月）・3日（火）」的第二天


def get_page(url, timeout=25):
    """讀一個網頁，照它自己宣告的編碼解讀（日本的老網站不少還是 Shift_JIS、EUC-JP）。"""
    if FIX:
        return get(url)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "ja,ko;q=0.8,en;q=0.5"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(); enc = r.headers.get_content_charset()
    if raw[:2] == b"\x1f\x8b":     # 有些主機不管有沒有要求都回壓縮過的內容
        raw = gzip.decompress(raw)
    if not enc:
        m = re.search(rb"charset=[\"']?([A-Za-z0-9_\-]+)", raw[:4000])
        enc = m.group(1).decode("ascii") if m else "utf-8"
    try:
        return raw.decode(enc, errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")


def hanabi_dates(text, years):
    out = set()
    for rx, base in _HD:
        for m in rx.finditer(text):
            y, mo, d = int(m.group(1)) + (base or 0), int(m.group(2)), int(m.group(3))
            days = [d]
            n = _HNEXT.match(text, m.end()) if base is not None or rx is _HD[0][0] else None
            if n: days.append(int(n.group(1)))
            for dd in days:
                try:
                    if y in years: out.add(dt.date(y, mo, dd).isoformat())
                except ValueError:
                    pass
    return sorted(out)


def src_hanabi(old, today):
    out = dict(old or {}); years = (today.year, today.year + 1); okn = 0
    for slug, url, key in HANABI:
        prev = out.get(slug, {})
        try:
            raw = get_page(url)
            text = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)))
            need(key in text, "網頁上找不到關鍵字，可能不是原本那一頁")
            found = hanabi_dates(text, years); seen = dict(prev.get("seen", {}))
            for d in found: seen.setdefault(d, today.isoformat())
            out[slug] = dict(url=url, ok=True, dates=found, seen={d: seen[d] for d in found}, error="")
            okn += 1
        except Exception as e:     # 讀不到：保留上一次看到的日期，只記錯誤
            out[slug] = dict(url=url, ok=False, dates=prev.get("dates", []), seen=prev.get("seen", {}), error=f"{type(e).__name__}: {e}"[:120])
        time.sleep(1)
    need(okn >= 5, f"煙火大會的官方網頁只讀到 {okn} 個")
    return out, okn


# ---------- 11. 推薦連結的搜尋字（每週查一次：城市加主題字搜得到東西嗎、搜到的是不是那個城市） ----------
# 網站在查完日期後會放「京都賞櫻行程」這種連結，連到訂購平台的搜尋結果。平台商品跟著季節上下架，
# 所以每週用同樣的字去搜一次：結果太少或搜到別的城市，那個城市那個主題就改成只用城市名搜。
# 只讀公開的搜尋結果，一週一輪、每次間隔 1.2 秒。KKday 會擋機房連線，不在這裡查。
REC_CITY = [("tokyo", "東京"), ("yokohama", "橫濱"), ("kyoto", "京都"), ("osaka", "大阪"), ("nara", "奈良"), ("kobe", "神戶"), ("nagoya", "名古屋"),
            ("kanazawa", "金澤"), ("nagano", "長野"), ("shizuoka", "靜岡"), ("niigata", "新潟"), ("sendai", "仙台"), ("aomori", "青森"), ("sapporo", "札幌"),
            ("hakodate", "函館"), ("hiroshima", "廣島"), ("takamatsu", "高松"), ("matsuyama", "松山"), ("fukuoka", "福岡"), ("kumamoto", "熊本"), ("kagoshima", "鹿兒島"),
            ("seoul", "首爾"), ("busan", "釜山"), ("daegu", "大邱"), ("jeju", "濟州")]   # 韓國四個城市（2026-12-24 加入）
REC_ALIAS = {"matsuyama": "愛媛 松山", "jeju": "濟州島"}   # 只搜「松山」會出現台北松山
REC_ALSO = {  # 標題出現這些字也算那個城市的商品（縣名和最有名的景點）
    "kyoto": ["嵐山", "伏見", "清水寺", "金閣寺"], "kobe": ["有馬", "六甲"], "nagoya": ["愛知"], "kanazawa": ["兼六園", "石川"],
    "nagano": ["輕井澤", "松本", "白馬", "上高地", "善光寺", "地獄谷", "戶隱"], "shizuoka": ["伊豆", "熱海", "濱松", "御殿場"], "niigata": ["越後", "佐渡", "湯澤", "苗場"],
    "sendai": ["松島", "宮城"], "aomori": ["弘前", "奧入瀨", "八甲田", "十和田"], "hiroshima": ["宮島", "嚴島"], "takamatsu": ["香川", "小豆島", "直島", "栗林"],
    "matsuyama": ["愛媛", "道後"], "fukuoka": ["博多", "太宰府", "柳川", "糸島"], "kumamoto": ["阿蘇"], "kagoshima": ["櫻島", "指宿", "屋久島", "霧島"],
    "seoul": ["南怡島", "愛寶", "京畿", "景福宮", "明洞", "樂天世界"], "busan": ["海雲台", "甘川", "松島"], "daegu": ["八公山"], "jeju": ["城山", "牛島", "漢拏"]}
REC_NOT = {"matsuyama": ["台北", "臺北", "台灣", "九份", "平溪"]}
REC_THEME = [("s", "賞櫻"), ("k", "賞楓"), ("i", "銀杏")]
REC_SAME = str.maketrans("横浜戸沢児広静竜嶋黒徳桜臺", "橫濱戶澤兒廣靜龍島黑德櫻台")   # 日文漢字和異體字先換成同一種寫法再比
REC_MIN, REC_HIT, REC_TOP = 8, 7, 12      # 至少 8 筆結果，而且前 12 筆裡至少 7 筆是那個城市的


def get_zh(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "zh-TW,zh;q=0.9", "Accept": "text/html,application/json;q=0.9,*/*;q=0.5"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read().decode("utf-8", errors="replace")


# ---------- 祭典：主辦單位網頁上出現的日期 ----------
# 和煙火同一個做法：每天讀一次各祭典的官方網頁，把看到的今年、明年的日期記下來。網站那邊拿來和自己的行事曆對：
# 起迄兩天都出現才標「官方已公布」，對不上的只提醒，不自動改日期。清單和網站的 data/matsuri.json 是同一份（代號、官方網頁、用來確認沒讀錯頁的關鍵字）。
MATSURI = [("sounkyo", "https://sounkyo.net/hyoubaku/", "氷瀑"), ("shikotsu", "https://hyoutou-special.asia/", "氷濤"), ("sapporo-yuki", "https://www.snowfes.com/", "雪まつり"),
           ("nagasaki-lantern", "https://www.at-nagasaki.jp/festival/lantern", "ランタン"), ("hirosaki-yuki", "https://www.hirosaki-kanko.or.jp/", "弘前"), ("asahikawa-fuyu", "https://www.visit-hokkaido.jp/event/detail_11013.html", "冬まつり"),
           ("otaru-yukiakari", "http://yukiakarinomichi.org/", "雪あかり"), ("yokote-kamakura", "https://www.yokotekamakura.com/", "かまくら"), ("takayama-haru", "https://www.hidatakayama.or.jp/", "高山"),
           ("dontaku", "https://www.dontaku.fukunet.or.jp/", "どんたく"), ("sanja", "https://www.asakusajinja.jp/sanjamatsuri/", "三社祭"), ("kanda", "https://www.kandamyoujin.or.jp/", "神田"),
           ("aoi", "https://ja.kyoto.travel/event/major/aoi/", "葵祭"), ("yamakasa", "https://www.hakatayamakasa.com/", "山笠"), ("gion", "https://ja.kyoto.travel/event/major/gion/", "祇園祭"),
           ("tenjin-matsuri", "https://osakatemmangu.or.jp/saijireki/tjm", "天神祭"), ("sansa", "https://sansaodori.jp/", "さんさ"), ("neputa", "https://www.hirosaki-kanko.or.jp/", "弘前"),
           ("nebuta", "https://www.nebuta.jp/", "ねぶた"), ("kanto", "https://www.kantou.gr.jp/", "竿燈"), ("tachineputa", "https://www.tachineputa.jp/", "立佞武多"),
           ("hanagasa", "https://www.hanagasa.jp/", "花笠"), ("tanabata", "https://www.sendaitanabata.com/", "七夕"), ("yosakoi", "https://www.cciweb.or.jp/kochi/yosakoiweb/", "よさこい"),
           ("awaodori", "https://www.awaodorimirai.com/", "阿波おどり"), ("gujo", "http://www.gujohachiman.com/kanko/odori.html", "おどり"), ("gozan", "https://www.gozan-okuribi.com/", "送り火"),
           ("owara", "https://www.yatsuo.net/kazenobon/", "おわら"), ("kishiwada", "https://www.city.kishiwada.lg.jp/site/danjiri/", "だんじり"), ("kunchi", "https://nagasaki-kunchi.com/", "くんち"),
           ("takayama-aki", "https://www.hidatakayama.or.jp/", "高山"), ("kawagoe", "https://kawagoematsuri.jp/", "川越"), ("jidai", "https://www.kyokanko.or.jp/jidai/", "時代祭"),
           ("karatsu", "https://www.karatsu-kankou.jp/", "唐津"), ("chichibu", "https://www.chichibu-matsuri.jp/", "秩父"), ("hwacheon", "https://www.narafestival.com/", "산천어"),
           ("jinhae", "https://www.changwon.go.kr/", "창원"), ("yeondeung", "https://www.llf.or.kr/", "연등"), ("boryeong", "https://www.mudfestival.or.kr/", "머드"),
           ("andong", "https://www.maskdance.com/", "탈춤"), ("jinju", "https://www.yudeung.com/", "유등")]
_MNEXT = re.compile(r"\s*(?:[（(][^）)]{1,6}[）)])?\s*(?:(?:[~〜～\-–—―－‐]|から)\s*(?:(?P<m>\d{1,2})\s*[月월]\s*)?(?P<d>\d{1,2})\s*[日일]|(?P<m2>\d{1,2})\s*[月월]\s*(?P<d2>\d{1,2})\s*[日일])")   # 期間的最後一天：「2月4日（木）～11日」「1月30日〜2月23日」，或中間沒有符號的「2月4日(木) 2月11日(木・祝)」
_MNEXT2 = re.compile(r"\s*\.?\s*(?:[（(][^）)]{1,6}[）)])?\s*[~〜～\-–—]\s*(?:20\d\d\s*[./]\s*)?(\d{1,2})\s*[./]\s*(\d{1,2})(?![\d])")   # 「2027.01.09 ~ 01.31」「2027. 1. 9.(토) ~ 1. 31.」的最後一天


def matsuri_dates(text, years):
    """祭典常寫成一段期間：除了 hanabi_dates 找得到的日期，再補上期間的最後一天（可以跨月）。"""
    out = set(hanabi_dates(text, years))
    for i, (rx, base) in enumerate(_HD):
        for m in rx.finditer(text):
            y, mo = int(m.group(1)) + (base or 0), int(m.group(2))
            if y not in years: continue
            n = (_MNEXT2 if i == 2 else _MNEXT).match(text, m.end())
            if not n: continue
            try:
                g = n.groupdict() if i < 2 else dict(m=n.group(1), d=n.group(2))
                out.add(dt.date(y, int(g.get("m") or g.get("m2") or mo), int(g.get("d") or g.get("d2"))).isoformat())
            except ValueError:
                pass
    return sorted(out)


def src_matsuri(old, today):
    out = dict(old or {}); years = (today.year, today.year + 1); okn = 0; pages = {}
    for slug, url, key in MATSURI:
        prev = out.get(slug, {})
        try:
            if url not in pages:     # 同一個網頁（例如弘前、高山各有兩個祭典）只讀一次
                raw = get_page(url, 15); time.sleep(1)
                pages[url] = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)))
            text = pages[url]
            need(key in text, "網頁上找不到關鍵字，可能不是原本那一頁")
            found = matsuri_dates(text, years); seen = dict(prev.get("seen", {}))
            for d in found: seen.setdefault(d, today.isoformat())
            out[slug] = dict(url=url, ok=True, dates=found, seen={d: seen[d] for d in found}, error="")
            okn += 1
        except Exception as e:     # 讀不到：保留上一次看到的日期，只記錯誤
            pages.setdefault(url, "")
            out[slug] = dict(url=url, ok=False, dates=prev.get("dates", []), seen=prev.get("seen", {}), error=f"{type(e).__name__}: {e}"[:120])
    out = {k: v for k, v in out.items() if k in {m[0] for m in MATSURI}}     # 清單拿掉的祭典不留
    need(okn >= 12, f"祭典的官方網頁只讀到 {okn} 個")
    return out, okn


# ── 水果月曆：採果期的來源網頁有沒有改，水果節的日期公布了沒 ──
# 採果期是各地官方觀光網站寫的，網站照著整理。這裡每天讀一次來源網頁，把網頁上所有「幾月上旬／中旬／下旬」「幾月～幾月」的寫法
# 收成一份清單、算成指紋（fp）。指紋和上一次不一樣，就記下是哪一天變的（changed），網站會在那個產地提醒「官方網頁改過，請以官方為準」。
# 這裡不解讀網頁、也不改任何期間。水果節和祭典同一套做法：記下主辦單位網頁上出現的今年、明年日期。
# 清單要和網站的 data/fruit.json 一致（產地、來源網址、網頁上一定會有的字）。
FRUIT_SRC = [("yoichi", "https://www.visit-hokkaido.jp/spot/detail_13137.html", "果"), ("hirosaki", "https://www.tohokukanko.jp/attractions/detail_1003099.html", "りんご"),
             ("yamagata", "https://yamagatakanko.com/fruits", "さくらんぼ"), ("fukushima", "https://www.f-kankou.jp/spot/1650", "果"), ("tochigi", "https://www.tochigiji.or.jp/features/strawberry-picking", "いちご"),
             ("nagano", "https://www.go-nagano.net/food-and-drink/id19569", "狩り"), ("yamanashi", "https://www.yamanashi-kankou.jp/taste/fruits.html", "ぶどう"),
             ("yamanashi", "https://www.yamanashi-kankou.jp/special/fruits/grape-picking_sp.html", "ぶどう"), ("shizuoka", "https://www.city.shizuoka.lg.jp/s5984/s005520.html", "いちご"),
             ("tottori", "https://www.tottori-guide.jp/806/16421.html", "梨"), ("okayama", "https://www.okayama-kanko.jp/feature/momo/top", "桃"), ("okayama", "https://www.okayama-kanko.jp/feature/budou/top", "ぶどう"),
             ("wakayama", "https://www.wakayama-kanko.or.jp/events/detail_3941.html", "みかん"), ("ehime", "https://www.iyokannet.jp/feature/mikan/event", "みかん"),
             ("fukuoka", "https://www.crossroadfukuoka.jp/feature/fruitpicking", "いちご"), ("jeju", "https://www.visitjeju.net/kr/detail/view?contentsid=CNTS_200000000012807", "귤")]
FRUIT_FEST = [("nonsan", "https://www.nonsan.go.kr/nsfestival/", "딸기"), ("hirosaki-hana", "https://www.hirosaki-kanko.or.jp/edit.html?id=cat02_spring_ringohana", "りんご"),
              ("katsunuma", "https://www.city.koshu.yamanashi.jp/docs/2026061800012/", "ぶどうまつり"), ("hirosaki-shukaku", "https://www.hirosaki-kanko.or.jp/edit.html?id=cat02_autumn_apple", "りんご"),
              ("jeju-expo", "https://agri.jeju.go.kr/agri/notice/press/news.htm?act=view&seq=62211", "감귤")]
FRUIT_FP_V = 2      # 找期間的寫法（下面的 _FTOK）有改就加 1：指紋會全部不一樣，不能當成官方網頁改了
_FJ = r"(?:上旬|中旬|下旬|初旬|末)"
_FTOK = re.compile(r"\d{1,2}\s*月\s*" + _FJ + r"?\s*(?:[~〜～\-–—―－‐]|から)\s*\d{1,2}\s*月\s*" + _FJ + r"?|\d{1,2}\s*月\s*" + _FJ + r"|\d{1,2}\s*월\s*(?:상순|중순|하순|초|말)")


def page_text(url, timeout=15):
    raw = get_page(url, timeout); time.sleep(1)
    return html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)))


def fruit_tokens(text):
    """網頁上所有寫期間的字（6月上旬、7月～9月 這些），去掉空白、排好、不重複。"""
    return sorted({re.sub(r"\s+", "", m.group(0)) for m in _FTOK.finditer(text)})


def src_fruit(old, today):
    old = old or {}; src = dict(old.get("src") or {}); fest = dict(old.get("fest") or {}); okn = 0; years = (today.year, today.year + 1)
    for slug, url, key in FRUIT_SRC:
        prev = src.get(url, {})
        try:
            text = page_text(url)
            need(key in text, "網頁上找不到關鍵字，可能不是原本那一頁")
            toks = fruit_tokens(text)
            need(toks, "網頁上找不到寫期間的字")
            fp = hashlib.sha1("|".join(toks).encode("utf-8")).hexdigest()[:12]
            same = prev.get("v") == FRUIT_FP_V     # 指紋的算法改版過：舊指紋不能比，當成第一次讀到
            changed = today.isoformat() if same and prev.get("fp") and prev["fp"] != fp else (prev.get("changed", "") if same else "")     # 第一次讀到只記指紋，不算「改過」
            src[url] = dict(r=slug, ok=True, v=FRUIT_FP_V, fp=fp, n=len(toks), changed=changed, error="")
            okn += 1
        except Exception as e:     # 讀不到：指紋和上次變動的日期都留著
            src[url] = dict(r=slug, ok=False, v=prev.get("v", 0), fp=prev.get("fp", ""), n=prev.get("n", 0), changed=prev.get("changed", "") if prev.get("v") == FRUIT_FP_V else "", error=f"{type(e).__name__}: {e}"[:120])
    for slug, url, key in FRUIT_FEST:
        prev = fest.get(slug, {})
        try:
            text = page_text(url)
            need(key in text, "網頁上找不到關鍵字，可能不是原本那一頁")
            found = matsuri_dates(text, years); seen = dict(prev.get("seen", {}))
            for d in found: seen.setdefault(d, today.isoformat())
            fest[slug] = dict(url=url, ok=True, dates=found, seen={d: seen[d] for d in found}, error="")
            okn += 1
        except Exception as e:
            fest[slug] = dict(url=url, ok=False, dates=prev.get("dates", []), seen=prev.get("seen", {}), error=f"{type(e).__name__}: {e}"[:120])
    src = {u: v for u, v in src.items() if u in {x[1] for x in FRUIT_SRC}}; fest = {k: v for k, v in fest.items() if k in {x[0] for x in FRUIT_FEST}}
    need(okn >= 8, f"水果的來源網頁只讀到 {okn} 個")
    return dict(src=src, fest=fest), okn


def rec_hits(slug, name, texts):
    words = [w.translate(REC_SAME) for w in [name] + REC_ALSO.get(slug, [])]
    bad = REC_NOT.get(slug, [])
    return sum(1 for t in (x.translate(REC_SAME) for x in texts) if any(w in t for w in words) and not any(b in t for b in bad))


def rec_klook(q):
    j = json.loads(get_zh("https://www.klook.com/v1/cardinfocenterservicesrv/search/platform/complete_search_v3?query=" + urllib.parse.quote(q) + f"&size={REC_TOP}&start=1&k_lang=zh_TW&k_currency=TWD"))
    sr = j["result"]["search_result"]
    rows = [(x.get("data") or {}) for x in (sr.get("data_list") or [])][:REC_TOP]
    return int(sr.get("total") or 0), [((d.get("title_slot") or {}).get("title") or "") + " " + ((d.get("sub_title_slot") or {}).get("sub_title") or "") for d in rows]


def rec_trip(q, slug):
    h = get_zh("https://tw.trip.com/things-to-do/list?keyword=" + urllib.parse.quote(q))
    m = re.search(r"找到\s*([\d,]+)\s*項", h)
    cards = re.split(r'testID="all-all-\d+"', h)[1:REC_TOP + 1]
    texts = []
    for c in cards:
        c = c[:6000]
        t = re.search(r'Title_titleText[^"]*"[^>]*>(.*?)</', c, re.S)
        a = re.search(r'href="https://tw\.trip\.com(/[^"?]*)', c)
        texts.append(re.sub(r"<[^>]+>|\s+", " ", t.group(1)).strip() + " " + (a.group(1) if a else "") if t else (a.group(1) if a else ""))
    return int(m.group(1).replace(",", "")) if m else 0, texts


REC_X_MIN = 3      # 雪場、祭典、水果產地這種很專門的字：至少 3 筆才留（和人工整理時同一個標準）


def _rec_extra(old, today, wf, sha):
    """雪季、煙火、祭典、水果頁用到的搜尋字（清單由網站那邊產生，放在 rec_extra_words.json）：各搜一次，只記筆數。
    筆數太少的字，網站會拿掉那個按鈕或改用出發城市的字。這一輪如果大半查不到或一下子很多字都沒結果，多半是平台改了格式，整輪不採用。"""
    W = json.loads(wf.read_text(encoding="utf-8")); ox = (old or {}).get("extra") or {}
    res, fail = {"klook": {}, "trip": {}}, []
    for p, fn in (("klook", lambda q: rec_klook(q)[0]), ("trip", lambda q: rec_trip(q, "")[0])):
        for q in W.get(p, []):
            try:
                res[p][q] = fn(q)
            except Exception as e:
                fail.append(f"{p} {q}: {type(e).__name__}")
                if q in ox.get(p, {}): res[p][q] = ox[p][q]
            time.sleep(1.2)
    n, want = sum(len(v) for v in res.values()), sum(len(W.get(p, [])) for p in res)
    bad = {p: sorted(q for q, t in v.items() if t < REC_X_MIN) for p, v in res.items()}
    nb = sum(len(v) for v in bad.values())
    if n < 0.7 * want or nb > 0.3 * max(n, 1):
        return dict(ox, error=f"{today.isoformat()} 這一輪不採用：查到 {n}/{want} 個字，其中 {nb} 個筆數太少", failed=fail[:10])
    return dict(checked=today.isoformat(), sha=sha, rule=f"至少 {REC_X_MIN} 筆才留", klook=res["klook"], trip=res["trip"], bad=bad, failed=fail[:10], error="")


def src_rec_words(old, today):
    wf = pathlib.Path(__file__).parent / "rec_extra_words.json"
    sha = hashlib.sha256(wf.read_bytes()).hexdigest()[:12] if wf.exists() else ""
    week = lambda d: bool(d) and (today - dt.date.fromisoformat(d)).days < 7
    fresh = bool(old) and week(old.get("checked")) and all(s in old.get("klook", {}) for s, _ in REC_CITY)     # 一週內查過、城市清單也沒變，就不重查
    ox = (old or {}).get("extra") or {}
    xfresh = not sha or (week(ox.get("checked")) and ox.get("sha") == sha)                                         # 搜尋字清單有改就馬上重查
    out = old if fresh else _rec_city(old, today)
    if not xfresh: out = dict(out, extra=_rec_extra(old, today, wf, sha))
    elif ox: out = dict(out, extra=ox)
    return out, len(out.get("klook", {}))


def _rec_city(old, today):
    kl, tr, fail = {}, {}, []
    for slug, name in REC_CITY:
        q0 = REC_ALIAS.get(slug, name); row = {}
        for key, q in [("c", q0)] + [(k, q0 + " " + w) for k, w in REC_THEME]:
            try:
                total, texts = rec_klook(q); row[key] = [total, rec_hits(slug, name, texts), (texts[0][:36] if texts else "")]
            except Exception as e:
                fail.append(f"klook {q}: {type(e).__name__}")
            time.sleep(1.2)
        if len(row) == 4: kl[slug] = row
        elif old and slug in old.get("klook", {}): kl[slug] = old["klook"][slug]     # 這一輪沒查完整，沿用上一輪
        try:
            n, texts = rec_trip(q0, slug)
            tr[slug] = [n, (texts[0].split(" /")[0][:30] if texts else "")]     # Trip.com 的標題是景點名，沒辦法從字面判斷城市，只記筆數和第一筆
        except Exception as e:
            fail.append(f"trip {q0}: {type(e).__name__}")
            if old and slug in old.get("trip", {}): tr[slug] = old["trip"][slug]
        time.sleep(1.2)
    need(len(kl) >= 18, f"Klook 只查到 {len(kl)} 個城市：{fail[:3]}")
    ok = lambda v: v[0] >= REC_MIN and v[1] >= REC_HIT
    only = {s: "".join(k for k, _ in REC_THEME if not ok(r[k])) for s, r in kl.items()}
    warn = [f"klook {s} 只用城市名也不夠：{r['c'][0]} 筆、前 {REC_TOP} 筆有 {r['c'][1]} 筆是這個城市" for s, r in kl.items() if not ok(r["c"])]
    warn += [f"trip {s}：只有 {v[0]} 筆" for s, v in tr.items() if v[0] < REC_MIN]
    return dict(checked=today.isoformat(), rule=f"至少 {REC_MIN} 筆，且前 {REC_TOP} 筆有 {REC_HIT} 筆是該城市，才用主題字", klook=kl, trip=tr,
                city_only=dict(klook={s: v for s, v in only.items() if v}), warn=warn, failed=fail[:20])


# 東京迪士尼官網不回應機房連線（2026-12-23 實測逾時），所以不放進每天的自動清單。
# 要更新時在一般網路的電腦上跑：python3 fetch.py <輸出資料夾> --only tdr
MANUAL = [("tdr", "tdr.json", src_tdr, "官網擋機房連線，改由一般網路更新", "東京迪士尼兩園每日票價與營業時間")]

# ───────── 今年最新預測：別人發表的第一手預測（本站自己不做預測） ─────────
# 櫻花：日本気象株式会社每一回的「桜の開花・満開予想」。該公司在頁面上寫明：使用頁面內容時註明出處「日本気象株式会社」並附上頁面網址
# （大量地點或連結頁的資料、加工圖片要先聯絡）。這裡只讀新聞稿主表的十幾個城市，不讀約 1,000 個景點的資料。
FC_JMC = "https://n-kishou.com/corp/news-contents/sakura/"
FC_WATCH = [   # 只記「今年的預測發表了沒」，不讀內容：slug, 發表單位, 網址, 標題裡要有的字
    ("wni", "Weathernews", "https://weathernews.jp/sakura/news/kaikaforecast/", "開花予想"),
]

def _cell(x):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x))).strip()

def jmc_sakura(raw):
    """讀新聞稿：標題（年、第幾回）、發表日、下次發表日、主表每個城市的開花和滿開預測日與平年差。"""
    t = re.search(r"<h2[^>]*>\s*((\d{4})年桜の開花・満開予想（第(\d+)回）[^<]*)</h2>", raw)
    need(t, "找不到「桜の開花・満開予想（第N回）」的標題")
    year, rnd = int(t.group(2)), int(t.group(3))
    d = re.search(r"(\d{4})年(\d{1,2})月(\d{1,2})日", raw[t.end():t.end() + 600])
    need(d, "標題後面找不到發表日")
    pub = dt.date(int(d.group(1)), int(d.group(2)), int(d.group(3)))
    tb = next((x for x in re.findall(r"(?is)<table[^>]*>(.*?)</table>", raw) if "開花予想日" in x and "満開予想日" in x), None)
    need(tb, "找不到有開花予想日、満開予想日的表")
    trs = [[_cell(c) for c in re.findall(r"(?is)<t[hd][^>]*>(.*?)</t[hd]>", tr)] for tr in re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", tb)]
    head = trs[0]; ik, im = head.index("開花予想日"), head.index("満開予想日")
    idk = head.index("開花平年差") if "開花平年差" in head else None; idm = head.index("満開平年差") if "満開平年差" in head else None
    def day(x):
        m = re.match(r"(\d{1,2})/(\d{1,2})", x); need(m, f"讀不懂日期 {x!r}")
        return dt.date(year, int(m.group(1)), int(m.group(2)))
    def diff(x):
        m = re.match(r"([+\-−±]?)\s*(\d+)\s*日", x)
        return None if not m else (-1 if m.group(1) in "-−" and m.group(1) else 1) * int(m.group(2))
    rows = {}
    for c in trs[1:]:
        if len(c) <= max(ik, im) or not c[0]: continue
        a, b = day(c[ik]), day(c[im])
        need(a <= b and (b - a).days <= 20 and 1 <= a.month <= 6, f"{c[0]} 的日期不合理：{c[ik]} / {c[im]}")
        rows[c[0]] = dict(kaika=a.isoformat(), mankai=b.isoformat(), dk=diff(c[idk]) if idk is not None else None, dm=diff(c[idm]) if idm is not None else None)
    need(len(rows) >= 8, f"主表只讀到 {len(rows)} 個城市")
    nx = re.search(r"次の発表は\s*(\d{1,2})/(\d{1,2})", _cell(raw)); nxt = ""
    if nx:
        n = dt.date(pub.year, int(nx.group(1)), int(nx.group(2)))
        nxt = (n if n > pub else dt.date(pub.year + 1, n.month, n.day)).isoformat()
    return dict(year=year, round=rnd, date=pub.isoformat(), next=nxt, title=_cell(t.group(1)), rows=rows)

def src_forecast(old, today):
    old = old or {}; sk = dict((old.get("sakura") or {}))
    prev = sk.get("jmc") or {}
    try:
        cur = jmc_sakura(get_page(FC_JMC)); time.sleep(1)
        cur.update(pub="日本気象株式会社", url=FC_JMC, ok=True, error="")
        same = (prev.get("year"), prev.get("round")) == (cur["year"], cur["round"])
        cur["seen"] = prev.get("seen", today.isoformat()) if same else today.isoformat()      # 我們第一次讀到這一回的日子
        # 上一回的數字留著：網站可以說「比上一回早幾天」。換季（年不同）就不留
        cur["prev"] = prev.get("prev") if same else (dict(round=prev["round"], date=prev["date"], rows=prev["rows"]) if prev.get("rows") and prev.get("year") == cur["year"] else None)
        log = [x for x in prev.get("rounds", []) if x["year"] == cur["year"]] if prev.get("year") == cur["year"] else []
        if not any(x["round"] == cur["round"] for x in log): log.append(dict(year=cur["year"], round=cur["round"], date=cur["date"]))
        cur["rounds"] = log
        sk["jmc"] = cur
    except Exception as e:      # 讀不到：上一份留著，只記錯誤
        need(prev.get("rows"), f"日本気象株式会社的預測讀不到，也沒有上一份：{type(e).__name__}: {e}")
        sk["jmc"] = dict(prev, ok=False, error=f"{type(e).__name__}: {e}"[:160])
    season = today.year + (1 if today.month >= 7 else 0)      # 7 月起看的是明年春天的預測
    oth = dict(sk.get("others") or {})
    for slug, pub, url, kw in FC_WATCH:
        o = oth.get(slug) or {}
        try:
            raw = get_page(url, 15); time.sleep(1)
            m = re.search(r"(?is)<title[^>]*>(.*?)</title>", raw); title = _cell(m.group(1)) if m else ""
            need(kw in title, f"標題沒有「{kw}」，可能不是原本那一頁")
            y = max([int(v) for v in re.findall(r"20\d\d", title)] or [0])      # 標題寫「【2026】」或「2026年」
            oth[slug] = dict(pub=pub, url=url, ok=True, error="", title=title[:80], year=y, seen=o.get("seen", today.isoformat()) if o.get("year") == y else today.isoformat())
        except Exception as e:
            oth[slug] = dict(pub=pub, url=url, ok=False, error=f"{type(e).__name__}: {e}"[:160], title=o.get("title", ""), year=o.get("year", 0), seen=o.get("seen", ""))
    sk["others"] = oth
    return dict(season=season, sakura=sk), len(sk["jmc"].get("rows", {}))


# ───────── 其他公開發表的預測：Weathernews 櫻花／楓葉、日本気象株式会社紅葉、韓國山林廳春花／楓葉 ─────────
# 各自一個檔、各自一個資料源，壞掉一家不影響別家。只在發表的季節去讀，其他時候留著上一份。
FCJ_KOYO = "https://n-kishou.com/corp/news-contents/autumn/"
WNI = "https://weathernews.jp"
KORK = "https://www.korea.kr"      # 大韓民國政策簡報：公家機關新聞稿，文字是공공누리第 1 類（註明出處可用），圖片不在範圍內
_KN = {c: i for i, c in enumerate("一二三四五六七八九", 1)}

def _kanji(s):
    """第N回的 N：一、十、十二、二十，或阿拉伯數字"""
    if s.isdigit(): return int(s)
    a, ten, b = s.partition("十")
    return (_KN.get(a, 1) * 10 + _KN.get(b, 0)) if ten else _KN[s]

def _day(y, m, d):
    return dt.date(y, int(m), int(d)).isoformat()

def _round(prev, cur, today, **meta):
    """同一回：seen、prev 留著。新的一回：把上一回的數字放進 prev（同一年才留）"""
    prev = prev or {}; cur.update(ok=True, error="", **meta)
    same = (prev.get("year"), prev.get("round")) == (cur["year"], cur["round"]); year = prev.get("year") == cur["year"]
    cur["seen"] = prev.get("seen", today.isoformat()) if same else today.isoformat()
    cur["prev"] = prev.get("prev") if same else (dict(round=prev["round"], date=prev["date"], rows=prev["rows"]) if year and prev.get("rows") else None)
    log = list(prev.get("rounds", [])) if year else []
    if not any(x["round"] == cur["round"] for x in log): log.append(dict(year=cur["year"], round=cur["round"], date=cur["date"]))
    cur["rounds"] = log
    return cur

def _try(old, key, today, season, fn):
    """讀一家。不在季節裡、讀不到、還沒發表（fn 回 None）都留上一份"""
    prev = old.get(key) or {}
    if today.month not in season: return prev
    try:
        cur = fn(prev); time.sleep(1)
        return cur or (dict(prev, ok=True, error="") if prev else {})
    except Exception as e:
        return dict(prev, ok=False, error=f"{type(e).__name__}: {e}"[:160])

def _soft_done(out):
    """這個資料源底下每一家都讀失敗，才算失敗"""
    bad = [v for v in out.values() if v.get("ok") is False]
    need(not bad or len(bad) < len(out), "；".join(v["error"] for v in bad))
    return out, sum(len(v.get("rows") or {}) for v in out.values())

def jmc_koyo(raw):
    """紅葉（楓）、黄葉（銀杏）見頃予想日：標題的年和第幾回、發表日、兩張主表"""
    t = re.search(r"(\d{4})年紅葉・黄葉見頃予想（第(\d+)回）", raw); need(t, "找不到「紅葉・黄葉見頃予想（第N回）」的標題")
    year, rnd = int(t.group(1)), int(t.group(2)); txt = _cell(raw)
    d = re.search(r"［(\d{4})年(\d{1,2})月(\d{1,2})日発表］", txt); need(d and int(d.group(1)) == year, "找不到發表日")
    pub, rows = _day(*map(int, d.groups())), {}
    for key, head in (("maple", "紅葉予想日"), ("ginkgo", "黄葉予想日")):
        tb = next((x for x in re.findall(r"(?is)<table[^>]*>(.*?)</table>", raw) if head in x), None); need(tb, f"找不到{head}的表")
        trs = [[_cell(c) for c in re.findall(r"(?is)<t[hd]\b[^>]*>(.*?)</t[hd]>", tr)] for tr in re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", tb)]
        i, j = trs[0].index(head), trs[0].index("平年差")
        for c in trs[1:]:
            m = re.match(r"(\d{1,2})/(\d{1,2})", c[i]) if len(c) > max(i, j) else None
            if not m or not c[0]: continue
            mo = int(m.group(1)); need(mo >= 9 or mo <= 1, f"{c[0]} 的日期不合理：{c[i]}")
            v = re.match(r"([+\-−]?)\s*(\d+)\s*日", c[j])
            rows.setdefault(c[0], {}).update({key: _day(year + (mo <= 1), mo, m.group(2)), key + "_d": (-1 if v.group(1) in ("-", "−") else 1) * int(v.group(2)) if v else None})
    need(sum(1 for r in rows.values() if "maple" in r and "ginkgo" in r) >= 8, "主表讀到的城市太少")
    nx = re.search(r"次(?:回)?の発表は\s*(\d{1,2})[/月](\d{1,2})", txt)
    return dict(year=year, round=rnd, date=pub, next=_day(year, *nx.groups()) if nx else "", last="今回で最後" in txt, title=t.group(0), rows=rows)

def _wni_article(url):
    raw = get_page(url); h = re.search(r"(?is)<h1[^>]*>(.*?)</h1>", raw); need(h, "新聞頁沒有標題")
    tm = re.search(r'<time[^>]+datetime="(\d{4}-\d\d-\d\d)', raw); need(tm, "新聞頁沒有發表時間")
    body = re.sub(r"(?is)<(script|style)\b.*?</\1>", "", raw[h.end():])
    return _cell(re.sub(r"(?i)<br\s*/?>", " ", h.group(1))), tm.group(1), html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"(?i)<br\s*/?>|</p>|</div>|</h\d>", "\n", body)))

def _wni_links(path, pat):
    """新聞列表裡標題符合的文章，新的在前（網址是日期＋流水號，直接排序）"""
    raw = get_page(WNI + path); time.sleep(1); got = {}
    for m in re.finditer(r'(?is)<a[^>]+href="(?:https://weathernews\.jp)?(/news/\d{6}/\d+/)[^"]*"[^>]*>(.*?)</a>', raw):
        t = _cell(m.group(2)) + " " + " ".join(re.findall(r'alt="([^"]*)"', m.group(2)))
        if re.search(pat, t): got[m.group(1)] = t
    top = re.search(r'(?is)id="top_ttl"[^>]*>(.*?)</h2>(.*?)</article>', raw)      # 最上面那一則沒有連結，文章編號在配圖的檔名裡（202612/202612230021_…）
    a = top and re.search(pat, _cell(top.group(1))) and re.search(r"/topics/img/(\d{6})/\1(\d{6})_", top.group(2))
    if a: got[f"/news/{a.group(1)}/{a.group(2)}/"] = _cell(top.group(1))
    return sorted(got, reverse=True)

def wni_sakura(prev, today):
    ls = _wni_links("/sakura/news/", r"第[一二三四五六七八九十\d]+回\s*桜開花予想")
    if not ls: return None
    if prev.get("url") == WNI + ls[0] and prev.get("rows"): return None      # 這一回讀過了
    title, date, txt = _wni_article(WNI + ls[0])
    t = re.search(r"(\d{4})年\s*第([一二三四五六七八九十\d]+)回\s*桜開花予想", title); need(t, "標題不是第N回桜開花予想")
    year = int(t.group(1)); need(year == int(date[:4]), "標題的年和發表日不同年")
    if year < today.year: return None      # 列表上還是去年的
    rows = {m.group(1).strip(): dict(pref=m.group(2), bloom=_day(year, m.group(3), m.group(4))) for m in re.finditer(r"・\s*([^・（(\n]{2,20})[（(]([^）)]{2,5})[）)][\s　]*(\d{1,2})月(\d{1,2})日", txt)}
    need(len(rows) >= 3, f"名所的預測日只讀到 {len(rows)} 個")
    nx = re.search(r"次回、?[^。]{0,20}桜開花予想は(\d{1,2})月(\d{1,2})日", txt)
    return _round(prev, dict(year=year, round=_kanji(t.group(2)), date=date, next=_day(year, *nx.groups()) if nx else "", title=title, rows=rows), today, pub="Weathernews", url=WNI + ls[0])

def wni_koyo(prev, today):
    ls = _wni_links("/koyo/news/", r"紅葉見頃予想を発表")
    if not ls or prev.get("url") == WNI + ls[0]: return None
    title, date, txt = _wni_article(WNI + ls[0]); year = int(date[:4])
    if year < today.year: return None
    rows = {m.group(1): dict(pref=m.group(2), peak=_day(year, m.group(3), m.group(4))) for m in re.finditer(r"([^・。、\s（）]{2,15})（([^）]{2,5})）は(\d{1,2})月(\d{1,2})日頃", txt)}
    rnd = (prev.get("round", 0) if prev.get("year") == year else 0) + 1      # 標題沒寫第幾回：自己數，只用來分辨，不寫進文案
    return _round(prev, dict(year=year, round=rnd, date=date, next="", title=title, rows=rows), today, pub="Weathernews", url=WNI + ls[0])

def hwpx_text(b):
    """韓文公文檔 .hwpx（zip 裡的 XML）的純文字"""
    import zipfile
    z = zipfile.ZipFile(io.BytesIO(b)); xs = [z.read(n).decode("utf-8", "replace") for n in sorted(z.namelist()) if re.search(r"section\d+\.xml$", n)]
    need(xs, "hwpx 裡沒有內文")
    return html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"</hp:p>", "\n", "\n".join(xs))))

def kfs_release(word, title_pat, today, back=75):
    """政策簡報裡山林廳最近一篇標題符合的新聞稿：(標題, 頁面網址, 內文)。沒有就 None"""
    q = urllib.parse.urlencode(dict(srchWord=word, srchKey="title", period="direct", startDate=(today - dt.timedelta(days=back)).isoformat(), endDate=today.isoformat()))
    raw = get_page(f"{KORK}/briefing/pressReleaseList.do?{q}"); time.sleep(1)
    for m in re.finditer(r'(?is)<a[^>]+href="/briefing/pressReleaseView\.do\?newsId=(\d+)[^"]*"[^>]*>(.*?)</a>', raw):
        t = _cell(m.group(2))
        if not re.search(title_pat, t) or "산림청" not in t: continue
        url = f"{KORK}/briefing/pressReleaseView.do?newsId={m.group(1)}"; page = get_page(url); time.sleep(1)
        f = next((h for h, n in re.findall(r'(?is)<a[^>]+href="(/common/download\.do\?[^"]+)"[^>]*>(.*?)</a>', page) if _cell(n).endswith(".hwpx")), None)
        need(f, "新聞稿沒有 hwpx 附件"); og = re.search(r'property="og:title"\s+content="([^"]+)"', page)
        return html.unescape(og.group(1)) if og else t[:80], url, hwpx_text(get_bytes(KORK + html.unescape(f)))
    return None

def _kfs_date(txt):
    d = re.search(r"배포\s*(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})", txt); need(d, "新聞稿沒有發佈日")
    return dt.date(*map(int, d.groups()))

def kfs_spring(prev, today):
    r = kfs_release("봄꽃", r"(만개|개화)[^.]{0,12}예측", today)
    if not r or r[1] == prev.get("url"): return None
    d = _kfs_date(r[2]); s = re.search(r"평균 만개 시기[^\n]*?예측", r[2]); need(s, "找不到全國平均滿開日")
    ly = re.search(r"지난해 실제 관측[^\n]*?빠른|지난해 실제 관측[^\n]*?늦은|지난해 실제 관측[^\n]*", r[2]); rows = {}
    for key, ko in (("sakura", "벚나무류"), ("azalea", "진달래")):
        m = re.search(ko + r"(?:가|는|이|은)?\s*(\d{1,2})월\s*(\d{1,2})일", s.group(0)); need(m, f"找不到{ko}的日期")
        p = re.search(ko + r"(?:가|는|이|은)?\s*(\d{1,2})월\s*(\d{1,2})일", ly.group(0)) if ly else None
        rows[key] = dict(full=_day(d.year, *m.groups()), last_year=_day(d.year - 1, *p.groups()) if p else None)
    return _round(prev, dict(year=d.year, round=1, date=d.isoformat(), next="", title=r[0], rows=rows), today, pub="산림청", url=r[1])

def kfs_koyo(prev, today):
    r = kfs_release("단풍", r"단풍\s*절정\s*예측지도", today)
    if not r or r[1] == prev.get("url"): return None
    d, rows, avg = _kfs_date(r[2]), {}, {}
    for key, ko in (("maple", "단풍나무류"), ("ginkgo", "은행나무")):
        m = re.search(ko + r"(?:가|는|이|은)?\s*(\d{1,2})월\s*(\d{1,2})일", r[2])
        if m: avg[key] = _day(d.year, *m.groups())
    for m in re.finditer(r"([가-힣]{1,4}산)\s*(\d{1,2})월\s*(\d{1,2})일", r[2]): rows[m.group(1)] = dict(peak=_day(d.year, m.group(2), m.group(3)))
    need(len(rows) >= 3 and avg.get("maple"), f"山的日期只讀到 {len(rows)} 個")
    return _round(prev, dict(year=d.year, round=1, date=d.isoformat(), next="", title=r[0], rows=rows, avg=avg), today, pub="산림청", url=r[1])

def src_fc_wni(old, today):
    old = old or {}
    return _soft_done(dict(sakura=_try(old, "sakura", today, (1, 2, 3, 4), lambda p: wni_sakura(p, today)), koyo=_try(old, "koyo", today, (9, 10, 11), lambda p: wni_koyo(p, today))))

JWA = "https://www.jwa.or.jp"
JWA_CITY = {  # 日本気象協会新聞稿內文會點名、上面 CITY 沒有的氣象台：(中文, 英文)
    "岐阜": ("岐阜", "Gifu"), "甲府": ("甲府", "Kofu"), "山形": ("山形", "Yamagata"), "秋田": ("秋田", "Akita"), "盛岡": ("盛岡", "Morioka"), "福島": ("福島", "Fukushima"),
    "水戸": ("水戶", "Mito"), "宇都宮": ("宇都宮", "Utsunomiya"), "前橋": ("前橋", "Maebashi"), "熊谷": ("熊谷", "Kumagaya"), "富山": ("富山", "Toyama"), "福井": ("福井", "Fukui"),
    "岡山": ("岡山", "Okayama"), "松江": ("松江", "Matsue"), "鳥取": ("鳥取", "Tottori"), "徳島": ("德島", "Tokushima"), "佐賀": ("佐賀", "Saga"), "長崎": ("長崎", "Nagasaki"),
    "大分": ("大分", "Oita"), "宮崎": ("宮崎", "Miyazaki"), "旭川": ("旭川", "Asahikawa"), "帯広": ("帶廣", "Obihiro"), "釧路": ("釧路", "Kushiro"), "室蘭": ("室蘭", "Muroran"),
}

def _jwa_news(pat, today):
    """官網新聞稿列表裡標題符合、今天以前最新的一篇：(網址, 標題, 發表日, 內文)。沒有就 None"""
    raw = get_page(f"{JWA}/news/?news_cat=press-release&more=1"); time.sleep(1); got = []
    for u, b in re.findall(r'(?is)<a[^>]+href="(?:https://www\.jwa\.or\.jp)?(/news/\d{4}/\d\d/\d+/)"[^>]*>(.*?)</a>', raw):
        d = re.search(r'<time[^>]+datetime="(\d{4}-\d\d-\d\d)"', b); t = _cell(re.sub(r"(?i)<br\s*/?>", " ", b))
        if d and re.search(pat, t) and d.group(1) <= today.isoformat(): got.append((d.group(1), JWA + u))
    if not got: return None
    date, url = max(got); raw = get_page(url); h = re.search(r'(?is)<h1[^>]*un_newsDetail[^>]*>(.*?)</h1>', raw); need(h, "新聞稿沒有標題")
    body = re.sub(r"(?is)<(script|style)\b.*?</\1>", "", raw[h.end():]); body = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</h\d>", "\n", body)
    txt = html.unescape(re.sub(r"<[^>]+>", "", body)); cut = re.search(r"【言葉の説明】|よくあるご質問", txt)
    return url, _cell(re.sub(r"(?i)<br\s*/?>", " ", h.group(1))), date, txt[:cut.start()] if cut else txt, txt

def jwa_dates(txt, date):
    """新聞稿內文點名的城市 → 開花日、滿開日。
    兩種寫法：「3月21日に福岡と東京」（先日期）、「高知と名古屋は22日」（先城市）；只寫「22日」的沿用前面提到的月份。"""
    names = sorted([*CITY, *JWA_CITY], key=len, reverse=True); year, month, rows = int(date[:4]), int(date[5:7]), {}
    tok = re.compile(r"(?:(\d{1,2})月)?(\d{1,2})日|(\d{1,2})月|(" + "|".join(names) + r")(?![都府県])")
    for s in re.split(r"[。\n]", txt):
        s = re.sub(r"東京都|平年(?:より|と比べて)[^、。]{0,6}\d+日(?:程度|ほど|前後)?(?:早|遅)[いく]|\d+日(?:間|ほど|程度|前後)", lambda m: "＿" * len(m.group(0)), s)
        kw = [(m.start(), "full" if m.group(0) == "満開" else "bloom") for m in re.finditer("開花|満開", s)]
        seq = []      # ("d", 日期, 起, 迄) 和 ("c", [城市…], 起, 迄)
        for m in tok.finditer(s):
            if m.group(3): month = int(m.group(3)); continue
            if m.group(2):
                if m.group(1): month = int(m.group(1))
                seq.append(["d", (month, int(m.group(2))), m.start(), m.end()])
            elif seq and seq[-1][0] == "c" and re.fullmatch(r"と|や|、|・|と、|および", s[seq[-1][3]:m.start()]): seq[-1][1].append(m.group(4)); seq[-1][3] = m.end()
            else: seq.append(["c", [m.group(4)], m.start(), m.end()])
        if not kw or not any(x[0] == "d" for x in seq) or not any(x[0] == "c" for x in seq) or re.search(r"日[～〜~]|発表|行います", s): continue
        used, first = set(), seq[0][0]
        for i, x in enumerate(seq):
            if x[0] != "d": continue
            order = [i + 1, i - 1] if first == "d" else [i - 1]      # 先日期的句子，最後一個日期後面沒有城市時，往前找還沒配到的
            j = next((k for k in order if 0 <= k < len(seq) and seq[k][0] == "c" and k not in used), None)
            if j is None: continue
            used.add(j); end = max(x[3], seq[j][3]); what = next((w for p, w in kw if p >= end), kw[-1][1]); day = _day(year, *x[1])
            need(dt.date(year, 3, 1) <= dt.date.fromisoformat(day) <= dt.date(year, 5, 31), f"{seq[j][1]} 的日期不合理：{day}")
            for c in seq[j][1]:
                r = rows.setdefault(c, {}); r[what] = day
                if day < date or (day == date and re.search(r"(ました|ています)$", s)): r[what + "_obs"] = True      # 已經開了的，不是預測
    return rows

def jwa_sakura(prev, today):
    r = _jwa_news(r"桜開花(?:・満開)?予想\s*（第\d+回）", today)
    if not r or r[0] == prev.get("url") or int(r[2][:4]) < today.year: return None
    url, title, date, txt, full = r; t = re.search(r"(\d{4})年\s*桜開花(?:・満開)?予想\s*（第(\d+)回）", title); need(t and t.group(1) == date[:4], "標題不是今年的第N回")
    year, rnd, rows = int(t.group(1)), int(t.group(2)), jwa_dates(txt, date); need(rnd > 2 or len(rows) >= 3, f"內文只讀到 {len(rows)} 個城市")      # 季末的幾回常常不點名城市，讀不到是正常的
    nx = re.search(r"次回の桜[^。\n]{0,30}?は(?:\d{4}年)?(\d{1,2})月(\d{1,2})日", txt); pr = re.search(rf"第{rnd + 1}回[\s　]*(\d{{1,2}})月(\d{{1,2}})日", full)      # nx＝下一次更新；pr＝下一篇新聞稿
    a, b = (_day(year, *m.groups()) if m else "" for m in (nx, pr))
    return _round(prev, dict(year=year, round=rnd, date=date, next=a, next_press=b or a, title=title, rows=rows), today, pub="日本気象協会", url=url)

def jwa_koyo(prev, today):
    """紅葉見頃予想的新聞稿只寫三個大區和平年比，沒有各地日期"""
    r = _jwa_news(r"紅葉見頃予想", today)
    if not r or r[0] == prev.get("url") or int(r[2][:4]) < today.year: return None
    url, title, date, txt, _ = r; rows = {}; year = int(date[:4])
    for a in ("北日本", "東日本", "西日本"):
        m = re.search(a + r"（[^）]*）\s*紅葉の見頃は、([^。]*)。", txt); need(m, f"找不到{a}的見頃"); p = m.group(1)
        k = "".join(x for x, w in (("e", "早"), ("n", "平年並"), ("l", "遅")) if w in p); need(k in ("e", "n", "l", "en", "nl"), f"{a} 的說法看不懂：{p[:40]}")
        rows[a] = dict(trend=k, many="所が多" in p, text=p)
    t = re.search(r"第(\d+)回", title); n = (prev.get("round", 0) if prev.get("year") == year else 0) + 1
    return _round(prev, dict(year=year, round=int(t.group(1)) if t else n, named=bool(t), date=date, next="", title=title, rows=rows), today, pub="日本気象協会", url=url)

def src_fc_jwa(old, today):
    old = old or {}
    return _soft_done(dict(sakura=_try(old, "sakura", today, (1, 2, 3, 4, 5), lambda p: jwa_sakura(p, today)), koyo=_try(old, "koyo", today, (9, 10, 11), lambda p: jwa_koyo(p, today))))

def src_fc_koyo(old, today):
    def one(p):
        c = jmc_koyo(get_page(FCJ_KOYO))
        return _round(p, c, today, pub="日本気象株式会社", url=FCJ_KOYO)
    return _soft_done(dict(jmc=_try(old or {}, "jmc", today, (8, 9, 10, 11, 12), one)))

def src_fc_kr(old, today):
    old = old or {}
    return _soft_done(dict(sakura=_try(old, "sakura", today, (2, 3), lambda p: kfs_spring(p, today)), koyo=_try(old, "koyo", today, (9, 10), lambda p: kfs_koyo(p, today))))


# ───────── 氣象廳的季節預報（1 個月、3 個月）：氣溫和日本海側降雪量「偏少／接近平年／偏多」的機率 ─────────
JMA_SEASON = "https://www.jma.go.jp/bosai/season/data/{}/010000.json"

def jma_season(j, want):
    out = dict(report=j["reportDatetime"], start=j["targetDatetime"][:10], head=(j.get("headlineText") or "").strip()[:200], terms=[])
    for m in j.get("metInfos", []):
        t = dict(name=m.get("termName", ""), temp={}, snow={}, rain={})
        for x in m.get("items", []):
            k = {"気温": "temp", "降雪量": "snow", "降水量": "rain"}.get(x.get("kind"))
            if not k or "below" not in x: continue
            v = [int(x["below"]), int(x["normal"]), int(x["above"])]
            need(sum(v) == 100, f"{x.get('areaName')} {x.get('kind')} 的機率加起來不是 100")
            t[k][x["areaCode"]] = dict(n=x.get("areaName", ""), p=v)
        out["terms"].append(t)
    need(out["terms"] and out["terms"][0]["temp"], "季節預報裡沒有氣溫的機率")
    nx = [a.get("datetime", "") for a in j.get("additionalInfos", []) if want in a.get("target", "") and a.get("datetime", "") > j["reportDatetime"]]
    out["next"] = min(nx) if nx else ""      # 這一種預報下一次發表的時間
    return out

def src_outlook(old, today):
    out = {}
    for k, want in (("P1M", "１か月"), ("P3M", "３か月"), ("P6M", "候期")):      # P6M＝暖候期（2 月發表，看夏天）、寒候期（9 月發表，看冬天）
        out[k.lower()] = jma_season(json.loads(get(JMA_SEASON.format(k))), want); time.sleep(1)
    need(out["p1m"]["report"][:4] >= str(today.year - 1), "1 個月預報的發表時間太舊")
    return out, sum(len(t["temp"]) + len(t["snow"]) for v in out.values() for t in v["terms"])



# ---------- 台灣（英文版、日文版用）：觀光署活動、氣象署氣候平均和颱風警報紀錄 ----------
TW_EV = "https://media.taiwan.net.tw/XMLReleaseAll_public/v2.0/Zh_tw/Event-json.zip"   # 交通部觀光署「活動 - 觀光資訊資料庫」，每天更新，政府資料開放授權條款第 1 版
TW_MM = "https://www.cwa.gov.tw/V8/C/C/Statistics/MonthlyMean/MOD/Taiwan_{}.html"        # 中央氣象署 氣候月平均（各測站 12 個月）
TW_TY = "https://rdc28.cwa.gov.tw/TDB/public/warning_typhoon_list/"                     # 中央氣象署 颱風資料庫「有發警報颱風列表」（1958 年起）


TW_FLOWER = re.compile(r"櫻|桐花|海芋|繡球|金針|杜鵑|紫藤|梅花|賞梅|荷花|蓮花季|賞蓮|向日葵|菊花|芒花|落羽松|賞楓|楓葉|楓紅|花季|花海|花節|花祭|花毯|花彩|賞螢|螢火|螢饗|火金姑|蝴蝶|賞蝶|藍眼淚")


def src_tw_events(old, today):
    """觀光署活動資料：(c) 觀光署自己登錄的活動＝台灣觀光雙年曆的國際級、全國級活動；(f) 其他機關登錄、名稱是花季或自然季節的活動。
    每筆：名稱、起訖日、縣市、地點、官網、登錄機關。留最近 400 天內結束和之後的。"""
    import zipfile
    b = get_bytes(TW_EV); need(b, "活動檔抓不到")
    d = json.loads(zipfile.ZipFile(io.BytesIO(b)).read("EventList.json").decode("utf-8-sig"))
    lo, rows, ok, seen = (today - dt.timedelta(days=400)).isoformat(), [], re.compile(r"\d{4}-\d\d-\d\d").fullmatch, set()
    for r in d["Events"]:
        name = re.sub(r"\s+", " ", str(r.get("EventName") or "")).strip()
        cal = str(r.get("EventID", "")).startswith("Event_A15010000H_")
        if not name or not (cal or TW_FLOWER.search(name)): continue
        s, e = str(r.get("StartDateTime") or "")[:10], str(r.get("EndDateTime") or "")[:10]
        if not ok(s) or not ok(e) or e < s or e < lo or (dt.date.fromisoformat(e) - dt.date.fromisoformat(s)).days > 370: continue
        pa = r.get("PostalAddress") or {}; org = ((r.get("Organizations") or [{}])[0] or {}).get("Name") or ""
        key = (name, s, e)
        if key in seen: continue
        seen.add(key)
        rows.append(["c" if cal else "f", name, s, e, pa.get("City") or "", pa.get("Town") or "", re.sub(r"\s+", " ", pa.get("StreetAddress") or "")[:60],
                     (r.get("WebsiteURL") or "").strip(), round(float(r.get("PositionLat") or 0), 4), round(float(r.get("PositionLon") or 0), 4), org[:40]])
    cal = [x for x in rows if x[0] == "c"]
    need(len(cal) >= 60, f"觀光署登錄的活動只有 {len(cal)} 筆")
    need(sum(1 for x in cal if x[3] >= today.isoformat()) >= 20, "今天以後的活動不到 20 筆")
    rows.sort(key=lambda x: (x[2], x[3], x[1]))
    return dict(source=TW_EV, cols=["kind", "name", "start", "end", "city", "town", "place", "url", "lat", "lon", "org"], events=rows), len(rows)


def src_tw_climate(old, today):
    """氣象署氣候月平均：平均氣溫、最高、最低、降水量、降水日數（>=0.1mm）。每個測站 12 個月，統計期間照網頁寫的。"""
    items = dict(tx="t", meantxmax="hi", meantxmin="lo", precp="rain", precpday="rd"); st, period = {}, set()
    for it, key in items.items():
        t = get(TW_MM.format(it)); n = 0
        for m in re.finditer(r"<tr[^>]*>\s*<th[^>]*>\s*([^<]+?)\s*</th>(.*?)</tr>", t, re.S):
            v = dict(re.findall(r'headers="m(\d+)"[^>]*>\s*([-\d.]+)\s*<', m.group(2))); per = re.search(r'headers="period"[^>]*>\s*([^<]+?)\s*<', m.group(2))
            if len(v) != 12: continue
            st.setdefault(m.group(1), {})[key] = [float(v[str(i)]) for i in range(12)]; n += 1
            st[m.group(1)].setdefault("p", {})[key] = per.group(1) if per else ""
            if per: period.add(per.group(1))
        need(n >= 20, f"{it} 只讀到 {n} 個測站")
    full = {k: v for k, v in st.items() if all(x in v for x in items.values())}
    for k in ("臺北", "臺中", "高雄", "花蓮", "臺東", "恆春", "阿里山", "日月潭", "臺南"):
        need(k in full, f"少了測站 {k}")
    tp = full["臺北"]; need(26 <= tp["t"][6] <= 32 and 12 <= tp["t"][0] <= 20 and tp["rain"][5] > tp["rain"][0], "臺北的數字不合理")
    need(all(-10 <= x <= 40 for v in full.values() for x in v["t"]), "有不合理的氣溫")
    return dict(source="https://www.cwa.gov.tw/V8/C/C/Statistics/monthlymean.html", periods=sorted(period), stations=full), len(full)


def src_tw_typhoon(old, today):
    """氣象署有發警報的颱風：最近 30 個完整年，照海上警報發布的月份數幾個；其中氣象署有給侵臺路徑分類的另外數。"""
    req = urllib.request.Request(TW_TY + "get_warning_typhoon", data=urllib.parse.urlencode({"year": "all"}).encode(),
                                 headers={"User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8", "X-Requested-With": "XMLHttpRequest", "Accept": "application/json", "Referer": TW_TY})
    if FIX: raw = (FIX / "tw_typhoon.json").read_bytes()
    else:
        with urllib.request.urlopen(req, timeout=60) as r: raw = r.read()
    rows = json.loads(raw.decode("utf-8-sig")); need(len(rows) >= 400, f"只有 {len(rows)} 筆")
    y1 = today.year - 1; y0 = y1 - 29; fmt = "%Y-%m-%d %H:%M:%S"
    mon = {m: [0, 0, 0.0] for m in range(1, 13)}; per_year = {y: 0 for y in range(y0, y1 + 1)}; recent = []
    for r in rows:
        try: a = dt.datetime.strptime(r["sea_start_datetime"], fmt); b = dt.datetime.strptime(r["sea_end_datetime"], fmt)
        except Exception: continue
        hit = bool(str(r.get("official_path_category") or "").strip())
        if a.year >= today.year - 3: recent.append([r["id"], r.get("eng_name") or "", r.get("cht_name") or "", a.strftime("%Y-%m-%d"), b.strftime("%Y-%m-%d"), r.get("max_intensity") or "", str(r.get("official_path_category") or "")])
        if not (y0 <= a.year <= y1): continue
        mon[a.month][0] += 1; mon[a.month][1] += hit; mon[a.month][2] += max(0.0, (b - a).total_seconds() / 86400); per_year[a.year] += 1
    tot = sum(v[0] for v in mon.values()); need(90 <= tot <= 300, f"30 年共 {tot} 個，不合理")
    need(mon[8][0] > mon[1][0] and mon[8][0] + mon[9][0] + mon[7][0] >= tot * 0.5, "月份分布不合理")
    recent.sort(reverse=True)
    return dict(source=TW_TY, years=[y0, y1], total=tot, months={str(m): [v[0], v[1], round(v[2], 1)] for m, v in mon.items()}, per_year=per_year, recent=recent[:12]), tot


def src_tw_fruit(old, today):
    """農糧署「每月盛產農產品產地」資料集有沒有更新（政府資料開放平臺的資料集資訊）。資料本身的主機常連不上，這裡只記更新日期。"""
    t = json.loads(get("https://data.gov.tw/api/v2/rest/dataset/8120"))["result"]
    need(t.get("title") and t.get("modifiedDate"), "資料集資訊不完整")
    return dict(source="https://data.gov.tw/dataset/8120", title=t["title"], modified=t["modifiedDate"], urls=[x.get("resourceDownloadUrl") for x in t.get("distribution", [])][:4]), 1


SOURCES = [  # id, 檔名, 函式, 多久查一次, 說明
    ("pheno", "pheno.json", src_pheno, "每天查，氣象廳每年更新一次", "櫻花、楓葉、銀杏、梅、紫陽花、芒草歷年日期"),
    ("season", "season_sakura.json", src_season, "每天查，花季期間每天有新觀測", "今年櫻花開花與滿開觀測"),
    ("snow", "snow_now.json", src_snow, "每天查，氣象廳每小時更新", "全日本現在積雪深度與平年比"),
    ("jp_holidays", "holidays_jp.json", src_jp_holidays, "每天查，內閣府每年更新", "日本國定假日"),
    ("tw_holidays", "holidays_tw.json", src_tw_holidays, "每天查，人事行政總處每年公布", "台灣辦公日曆表與連假"),
    ("kr_holidays", "holidays_kr.json", src_kr_holidays, "每天查，每年更新", "韓國公休日與連假"),
    ("fuji", "fuji.json", src_fuji, "每天查，富士市每年一份", "富士山能見度紀錄（偵測新年度檔案）"),
    ("kr_pheno", "kr_pheno.json", src_kr_pheno, "花季每天查，其他月份每週查", "韓國首爾、釜山、大邱、濟州的櫻花、銀杏、楓葉歷年日期（韓國氣象廳）"),
    ("hanabi", "hanabi_watch.json", src_hanabi, "每天查，主辦單位通常春天公布", "煙火大會主辦單位網頁上出現的日期（日本 13 場、韓國 2 場）"),
    ("matsuri", "matsuri_watch.json", src_matsuri, "每天查，各主辦單位公布的時間不一樣", "祭典和節慶主辦單位網頁上出現的日期（日本 35 個、韓國 6 個）"),
    ("fruit", "fruit_watch.json", src_fruit, "每天查，採果期每年大致相同", "水果採果期的官方來源網頁有沒有改（16 頁），和 5 個水果節主辦單位網頁上出現的日期"),
    ("forecast", "forecast.json", src_forecast, "每天查，花季前每幾週發表一回", "今年的櫻花開花、滿開預測（日本気象株式会社新聞稿主表的城市；其他發表單位只記發表了沒）"),
    ("fc_wni", "forecast_wni.json", src_fc_wni, "1 到 4 月、9 到 11 月每天查", "Weathernews 的櫻花開花預測（每一回新聞列出的名所）和紅葉見頃預測"),
    ("fc_jwa", "forecast_jwa.json", src_fc_jwa, "1 到 5 月、9 到 11 月每天查", "日本気象協会（tenki.jp 的發表單位）官網新聞稿：內文點名的城市的櫻花開花、滿開預測日，和紅葉見頃三個大區和平年比"),
    ("fc_koyo", "forecast_koyo.json", src_fc_koyo, "8 到 12 月每天查", "日本気象株式会社的楓葉、銀杏見頃預測（新聞稿主表的城市）"),
    ("fc_kr", "forecast_kr.json", src_fc_kr, "2、3、9、10 月每天查", "韓國山林廳的春花滿開預測和楓葉盛期預測（政策簡報的新聞稿文字）"),
    ("outlook", "outlook.json", src_outlook, "每天查，1 個月預報每週四、3 個月預報每月發表", "氣象廳季節預報：氣溫和日本海側降雪量偏少、接近平年、偏多的機率"),
    ("usj", "usj.json", src_usj, "每天查，園方通常每個月公布新的一個月", "日本環球影城官方票價等級日曆（讀官網月曆圖上的 A–F，約 3 個月）"),
    ("tw_events", "tw_events.json", src_tw_events, "每天查，觀光署每天更新", "台灣觀光雙年曆的國際級、全國級活動日期和地點（交通部觀光署活動資料）"),
    ("tw_climate", "tw_climate.json", src_tw_climate, "每天查，平均值約十年換一次", "台灣各測站的氣候月平均：氣溫、降水量、降水日數（中央氣象署）"),
    ("tw_typhoon", "tw_typhoon.json", src_tw_typhoon, "每天查，有新的颱風警報才會變", "最近 30 年有發警報的颱風，照月份統計（中央氣象署颱風資料庫）"),
    ("tw_fruit", "tw_fruit_watch.json", src_tw_fruit, "每天查，農糧署不定期更新", "農糧署「每月盛產農產品產地」資料集有沒有更新"),
    ("rec_words", "rec_words.json", src_rec_words, "每週查一次", "推薦連結的搜尋字：日本、韓國各城市，和雪季、煙火、祭典、水果頁用的字，在 Klook、Trip.com 搜尋結果夠不夠、對不對"),
]
SOFT = {"rec_words", "kr_pheno", "hanabi", "matsuri", "fruit", "forecast", "outlook", "fc_wni", "fc_jwa", "fc_koyo", "fc_kr", "usj", "tw_events", "tw_climate", "tw_typhoon", "tw_fruit"}   # 不是網站的主要資料：連續失敗 10 天才報錯

# ───────── 給發文和其他程式讀的兩個檔（每次執行最後重算，不另外抓網路） ─────────
# feed.json：有新一回櫻花預測、新一期季節預報、今年觀測到開花或滿開，就多一則。照 id 不重複，新的在前，留 80 則。
# calendar.json：各家預測什麼時候發表。pipeline/forecast_calendar.json 是人查好寫下來的，資料裡讀得到的「下一次發表」自動帶進來。
SITE = "https://whentogoseason.com"
CITY = {  # 氣象廳、日本気象株式会社用的地名：(本站網址代稱, 中文, 英文)。代稱空的＝本站沒有這個城市的頁
    "札幌": ("sapporo", "札幌", "Sapporo"), "函館": ("hakodate", "函館", "Hakodate"), "青森": ("aomori", "青森", "Aomori"), "仙台": ("sendai", "仙台", "Sendai"),
    "新潟": ("niigata", "新潟", "Niigata"), "東京": ("tokyo", "東京", "Tokyo"), "横浜": ("yokohama", "橫濱", "Yokohama"), "静岡": ("shizuoka", "靜岡", "Shizuoka"),
    "長野": ("nagano", "長野", "Nagano"), "金沢": ("kanazawa", "金澤", "Kanazawa"), "名古屋": ("nagoya", "名古屋", "Nagoya"), "京都": ("kyoto", "京都", "Kyoto"),
    "大阪": ("osaka", "大阪", "Osaka"), "奈良": ("nara", "奈良", "Nara"), "神戸": ("kobe", "神戶", "Kobe"), "和歌山": ("", "和歌山", "Wakayama"),
    "広島": ("hiroshima", "廣島", "Hiroshima"), "高松": ("takamatsu", "高松", "Takamatsu"), "松山": ("matsuyama", "松山", "Matsuyama"), "高知": ("", "高知", "Kochi"),
    "福岡": ("fukuoka", "福岡", "Fukuoka"), "熊本": ("kumamoto", "熊本", "Kumamoto"), "鹿児島": ("kagoshima", "鹿兒島", "Kagoshima"),
}
SPOT = {  # Weathernews 新聞裡常列的名所：(中文, 英文)。沒列到的，中文版用原名、英文版不寫
    "上野恩賜公園": ("上野公園", "Ueno Park"), "熊本城": ("熊本城", "Kumamoto Castle"), "高知公園": ("高知公園", "Kochi Park"), "嵐山": ("嵐山", "Arashiyama"), "弘前公園": ("弘前公園", "Hirosaki Park"),
    "大阪城公園": ("大阪城公園", "Osaka Castle Park"), "五稜郭公園": ("五稜郭公園", "Goryokaku Park"), "高尾山": ("高尾山", "Mt. Takao"), "日光": ("日光", "Nikko"), "清水寺": ("清水寺", "Kiyomizu-dera"),
}
KMT = {  # 韓國的山：(中文, 英文, 日文)
    "설악산": ("雪嶽山", "Seoraksan", "雪岳山"), "속리산": ("俗離山", "Songnisan", "俗離山"), "내장산": ("內藏山", "Naejangsan", "内蔵山"), "한라산": ("漢拏山", "Hallasan", "漢拏山"),
    "지리산": ("智異山", "Jirisan", "智異山"), "오대산": ("五臺山", "Odaesan", "五台山"), "북한산": ("北漢山", "Bukhansan", "北漢山"), "계룡산": ("雞龍山", "Gyeryongsan", "鶏龍山"),
    "가야산": ("伽倻山", "Gayasan", "伽耶山"), "주왕산": ("周王山", "Juwangsan", "周王山"), "치악산": ("雉岳山", "Chiaksan", "雉岳山"), "월악산": ("月岳山", "Woraksan", "月岳山"),
}
JMA_CREDIT = "出典：気象庁ホームページ「季節予報」（https://www.jma.go.jp/bosai/season/）を加工して作成"
JMA_SAKURA = JMA + "/sakura/data/sakura_{}.html"

def _pages(path):
    return dict(zh=SITE + path, en=SITE + "/en" + path, ja=SITE + "/ja" + path)

def feed_events(out):
    """照現在的資料檔算出「現在成立的每一則」。同一回預測、同一期預報、同一地同一種觀測，id 永遠一樣。"""
    rd = lambda fn: json.loads((out / fn).read_text(encoding="utf-8")) if (out / fn).exists() else {}
    days = lambda a, b: (dt.date.fromisoformat(a) - dt.date.fromisoformat(b)).days
    ev = []
    fc = rd("forecast.json"); sk = fc.get("sakura") or {}; j = sk.get("jmc") or {}
    if j.get("rows"):
        pv = (j.get("prev") or {}).get("rows") or {}
        cities = []
        for n, r in j["rows"].items():
            slug, zh, en = CITY.get(n, ("", n, n))
            c = dict(ja=n, zh=zh, en=en, bloom=r["kaika"], full=r["mankai"], bloom_vs_normal=r.get("dk"), full_vs_normal=r.get("dm"),
                     bloom_vs_prev=days(r["kaika"], pv[n]["kaika"]) if n in pv else None, full_vs_prev=days(r["mankai"], pv[n]["mankai"]) if n in pv else None)
            if slug: c["pages"] = _pages(f"/sakura/{slug}/")
            cities.append(c)
        cities.sort(key=lambda c: (c["bloom"], c["ja"]))
        ev.append(dict(id=f"sakura-forecast-jmc-{j['year']}-r{j['round']}", kind="sakura_forecast", date=j["date"], publisher=j.get("pub", "日本気象株式会社"),
                       title=j.get("title", ""), year=j["year"], round=j["round"], next=j.get("next", ""), source=j.get("url", FC_JMC), use="numbers",
                       credit=f"出處：日本気象株式会社 {j.get('url', FC_JMC)}", pages=_pages("/sakura/"), cities=cities))
    for slug, o in (sk.get("others") or {}).items():      # 其他發表單位：只說「發表了」，不抄數字
        if o.get("ok") and o.get("year") and o.get("year") == fc.get("season") and o.get("seen"):
            ev.append(dict(id=f"sakura-forecast-{slug}-{o['year']}", kind="sakura_forecast_notice", date=o["seen"], publisher=o["pub"], title=o.get("title", ""),
                           year=o["year"], source=o["url"], use="link", credit="", pages=_pages("/sakura/")))
    ol = rd("outlook.json")
    for k, name in (("p1m", "1か月予報"), ("p3m", "3か月予報"), ("p6m", "暖候期・寒候期予報")):
        o = ol.get(k)
        if not o or not o.get("report"): continue
        terms = [dict(name=t.get("name", ""), temp={v["n"]: v["p"] for v in t.get("temp", {}).values()}, snow={v["n"]: v["p"] for v in t.get("snow", {}).values()}) for t in o.get("terms", [])]
        ev.append(dict(id=f"jma-outlook-{k[1:]}-{o['report'][:10]}", kind=f"jma_outlook_{k[1:]}", date=o["report"][:10], time=o["report"], publisher="気象庁", title=name,
                       headline=o.get("head", ""), period_start=o.get("start", ""), next=o.get("next", ""), source="https://www.jma.go.jp/bosai/season/", use="numbers", credit=JMA_CREDIT,
                       p_order=["偏低或偏少", "接近平年", "偏高或偏多"], terms=terms, pages=dict(zh=SITE + "/snow/")))
    dd = lambda a, b: days(a, b) if a and b else None
    base = lambda o, **k: dict(date=o["date"], publisher=o["pub"], title=o.get("title", ""), year=o["year"], round=o["round"], next=o.get("next", ""), source=o["url"], use="numbers", **k)
    j = rd("forecast_koyo.json").get("jmc") or {}
    if j.get("rows"):      # 日本的楓葉、銀杏
        pv, cities = (j.get("prev") or {}).get("rows") or {}, []
        for n, x in j["rows"].items():
            slug, zh, en = CITY.get(n, ("", n, n)); o = pv.get(n) or {}
            c = dict(ja=n, zh=zh, en=en, maple=x.get("maple"), maple_vs_normal=x.get("maple_d"), maple_vs_prev=dd(x.get("maple"), o.get("maple")),
                     ginkgo=x.get("ginkgo"), ginkgo_vs_normal=x.get("ginkgo_d"), ginkgo_vs_prev=dd(x.get("ginkgo"), o.get("ginkgo")))
            if slug: c["pages"] = _pages(f"/koyo/{slug}/")
            cities.append(c)
        ev.append(base(j, id=f"koyo-forecast-jmc-{j['year']}-r{j['round']}", kind="koyo_forecast", last=bool(j.get("last")), credit=f"出處：日本気象株式会社 {j['url']}", pages=_pages("/koyo/"), cities=cities))
    for th, key in (("sakura", "bloom"), ("koyo", "peak")):      # Weathernews：新聞裡列出的名所
        o = rd("forecast_wni.json").get(th) or {}
        if not o.get("rows"): continue
        pv = (o.get("prev") or {}).get("rows") or {}
        spots = sorted((dict(ja=n, zh=SPOT.get(n, ("", ""))[0], en=SPOT.get(n, ("", ""))[1], pref=x["pref"], day=x[key], vs_prev=dd(x[key], (pv.get(n) or {}).get(key))) for n, x in o["rows"].items()), key=lambda x: (x["day"], x["ja"]))
        ev.append(base(o, id=f"{th}-forecast-wni-{o['year']}-r{o['round']}", kind=f"{th}_spot_forecast", credit=f"出處：Weathernews {o['url']}", pages=_pages(f"/{th}/"), spots=spots))
    o, avg = rd("forecast_jwa.json").get("sakura") or {}, ((rd("season_sakura.json").get("kaika") or {}).get("stations") or {})      # 日本気象協会：新聞稿點名的城市
    if o.get("rows"):
        pv, cities = (o.get("prev") or {}).get("rows") or {}, []
        for n, x in o["rows"].items():
            slug, zh, en = CITY.get(n) or ("", *JWA_CITY.get(n, (n, ""))); q, v = pv.get(n) or {}, (avg.get(n) or {}).get("avg")
            if v and x.get("bloom") and abs(dd(x["bloom"], _day(o["year"], v // 100, v % 100))) > 25: continue      # 和平年差太多，多半是句子讀錯：寧可不放
            cities.append(dict(ja=n, zh=zh, en=en, bloom=x.get("bloom"), full=x.get("full"), bloom_done=bool(x.get("bloom_obs")), full_done=bool(x.get("full_obs")),
                               bloom_vs_prev=dd(x.get("bloom"), q.get("bloom")), full_vs_prev=dd(x.get("full"), q.get("full")), **(dict(pages=_pages(f"/sakura/{slug}/")) if slug else {})))
        cities.sort(key=lambda c: (c["bloom"] or c["full"], c["ja"]))
        ev.append(base(o, id=f"sakura-forecast-jwa-{o['year']}-r{o['round']}", kind="sakura_jwa_forecast", credit=f"出處：日本気象協会 {o['url']}", pages=_pages("/sakura/"), cities=cities))
    o = rd("forecast_jwa.json").get("koyo") or {}
    if o.get("rows"):
        ev.append(base(o, id=f"koyo-forecast-jwa-{o['date']}", kind="koyo_trend_forecast", named=o["named"], credit=f"出處：日本気象協会 {o['url']}", pages=_pages("/koyo/"),
                       regions=[dict(ja=n, trend=x["trend"], many=x["many"]) for n, x in o["rows"].items()]))
    kr = rd("forecast_kr.json"); o = kr.get("sakura") or {}
    if o.get("rows"):
        ev.append(base(o, id=f"kr-sakura-forecast-kfs-{o['year']}", kind="kr_sakura_forecast", credit=f"出處：산림청（공공누리 제1유형） {o['url']}", pages=_pages("/korea/sakura/"), flowers=o["rows"]))
    o = kr.get("koyo") or {}
    if o.get("rows"):
        ev.append(base(o, id=f"kr-koyo-forecast-kfs-{o['year']}", kind="kr_koyo_forecast", credit=f"出處：산림청（공공누리 제1유형） {o['url']}", pages=_pages("/korea/koyo/"), average=o["avg"],
                       spots=sorted((dict(ko=n, zh=KMT.get(n, ("",) * 3)[0], en=KMT.get(n, ("",) * 3)[1], ja=KMT.get(n, ("",) * 3)[2], day=x["peak"]) for n, x in o["rows"].items()), key=lambda x: (x["day"], x["ko"]))))
    ss = rd("season_sakura.json")
    for kind, what in (("kaika", "bloom"), ("mankai", "full")):
        d = ss.get(kind) or {}; y = d.get("year")
        for n, v in (d.get("stations") or {}).items():
            slug, zh, en = CITY.get(n, ("", "", ""))
            if not slug or not v.get("obs") or not y: continue
            md = lambda x: dt.date(y, x // 100, x % 100)
            ev.append(dict(id=f"sakura-observed-{y}-{slug}-{what}", kind="sakura_observed", date=md(v["obs"]).isoformat(), publisher="気象庁", what=what, year=y,
                           city=dict(ja=n, zh=zh, en=en), vs_normal=(md(v["obs"]) - md(v["avg"])).days if v.get("avg") else None, source=JMA_SAKURA.format(kind), use="numbers",
                           credit=f"出處：気象庁ホームページ {JMA_SAKURA.format(kind)}", pages=_pages(f"/sakura/{slug}/")))
    return ev

def make_feed(out, today):
    f = out / "feed.json"
    old = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    seen = {e["id"]: e for e in old.get("events", [])}
    cur = []
    for e in feed_events(out):
        if e["id"] not in seen and (today - dt.date.fromisoformat(e["date"])).days > 45: continue      # 第一次看到就已經是很久以前的事：不當成新消息
        e["seen"] = seen[e["id"]].get("seen", today.isoformat()) if e["id"] in seen else today.isoformat()
        cur.append(e)
    ids = {e["id"] for e in cur}
    ev = sorted(cur + [e for e in old.get("events", []) if e["id"] not in ids], key=lambda e: (e["date"], e.get("seen", ""), e["id"]), reverse=True)[:80]
    data = dict(note="每一則是一件新發表的預測或觀測。date＝發表單位的發表日（觀測就是觀測日），seen＝這裡第一次讀到的日子。use 是 numbers 的可以引用數字並照 credit 註明出處；是 link 的只能說發表了並附 source 連結。本站不做自己的預測。",
                site=SITE, events=ev)
    txt = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if not f.exists() or f.read_text(encoding="utf-8") != txt: f.write_text(txt, encoding="utf-8")
    return len(ev)

def make_calendar(out, today):
    base = json.loads((pathlib.Path(__file__).parent / "forecast_calendar.json").read_text(encoding="utf-8"))
    rd = lambda fn: json.loads((out / fn).read_text(encoding="utf-8")) if (out / fn).exists() else {}
    fc, ol = rd("forecast.json"), rd("outlook.json")
    live = {"forecast.sakura.jmc.next": (((fc.get("sakura") or {}).get("jmc")) or {}).get("next", ""),
            "outlook.p1m.next": (ol.get("p1m") or {}).get("next", ""), "outlook.p3m.next": (ol.get("p3m") or {}).get("next", ""),
            "wni.sakura.next": (rd("forecast_wni.json").get("sakura") or {}).get("next", ""), "jwa.sakura.next": (rd("forecast_jwa.json").get("sakura") or {}).get("next_press", ""), "koyo.jmc.next": (rd("forecast_koyo.json").get("jmc") or {}).get("next", "")}
    items = []
    for it in base["items"]:
        it = dict(it); nx = live.get(it.pop("live_next", ""), "")
        fut = sorted(d for d in it.get("known", []) if d >= today.isoformat())
        it["next"] = nx if nx[:10] >= today.isoformat() else (fut[0] if fut else "")      # 發表單位公布過的下一次；空的＝還沒公布，看 expect
        items.append(it)
    data = dict(note=base["_note"], tz="Asia/Tokyo", items=items)
    f = out / "calendar.json"; txt = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if not f.exists() or f.read_text(encoding="utf-8") != txt: f.write_text(txt, encoding="utf-8")
    return len(items)


def main():
    global FIX
    a = sys.argv[1:]
    out = pathlib.Path(a[0]); out.mkdir(parents=True, exist_ok=True); (out / "history").mkdir(exist_ok=True)
    only = a[a.index("--only") + 1].split(",") if "--only" in a else None
    watch = "--watch" in a      # 白天每小時的偵測：讀不到就當這一次沒看，不記失敗次數（失敗次數是照「天」算的，留給每天那一次）
    FIX = pathlib.Path(a[a.index("--fixtures") + 1]) if "--fixtures" in a else None
    today = dt.date.fromisoformat(a[a.index("--today") + 1]) if "--today" in a else (dt.datetime.utcnow() + dt.timedelta(hours=9)).date()
    sp = out / "status.json"
    status = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else {}
    bad = 0
    for sid, fn, fun, cadence, desc in SOURCES + MANUAL:
        if (sid not in only) if only else (sid in [m[0] for m in MANUAL]): continue
        f = out / fn
        norm = lambda x: json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        old = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
        old_txt = norm(old) if old is not None else None  # 先記下舊內容，函式可能會直接改 old
        s = status.setdefault(sid, dict(fails=0, changed=""))
        s.update(file=fn, cadence=cadence, desc=desc, checked=today.isoformat())
        try:
            data, n = fun(old, today)
            txt = norm(data)
            if txt != old_txt:
                f.write_text(txt, encoding="utf-8"); s["changed"] = today.isoformat()
            s.update(ok=True, fails=0, count=n, error="", sha=hashlib.sha256(txt.encode()).hexdigest()[:12])
            if sid == "snow":  # 每天一行，累積自己的每日積雪歷史
                h = out / "history" / f"snow_{today.year}.csv"
                line = today.isoformat() + "," + ";".join(f"{k.split('|')[1]}={v['cm']}" for k, v in data["stations"].items() if v["cm"])
                prev = h.read_text(encoding="utf-8").splitlines() if h.exists() else []
                h.write_text("\n".join([x for x in prev if not x.startswith(today.isoformat())] + [line]) + "\n", encoding="utf-8")
        except Exception as e:
            if watch:
                print(sid, "這一次讀不到，略過：", type(e).__name__, e); continue
            s.update(ok=False, fails=s.get("fails", 0) + 1, error=f"{type(e).__name__}: {e}"[:300])
            if s["fails"] >= (10 if sid in SOFT else 3): bad += 1
        print(sid, "OK" if s["ok"] else "保留舊檔", s.get("count", ""), s.get("error", ""))
    sp.write_text(json.dumps(status, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    try:      # 這兩個檔是從上面的資料算出來的；算不出來不影響資料本身
        print("feed", make_feed(out, today), "calendar", make_calendar(out, today))
    except Exception as e:
        print("feed / calendar 沒有更新：", type(e).__name__, e)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
