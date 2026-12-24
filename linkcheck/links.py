#!/usr/bin/env python3
"""每天把網站頁面上的對外連結（官方網站、資料來源）一個一個連連看。全程不用 AI。

清單：網站每次建站寫出的 https://whentogoseason.com/links.json（讀不到就用上一次結果裡的清單）。
結果：data/auto/link_check.json
  dead    確定連不上：找不到頁面（404、410）、跳出密碼視窗（401 而且伺服器真的要帳號密碼）、網域不見了（連續 2 天）。
          網站下一次建站會先把這些連結拿掉、只留文字；連得上了會自己恢復。
  unsure  機房判斷不了：被擋（403、429、防火牆的拒絕頁、不帶密碼視窗的 401）、逾時、伺服器錯誤、加密連線談不成。
          這些常常只是網站不接受機房連線，一般讀者打得開，所以網站不動，留給人用瀏覽器確認。
  hand    機房判斷不了、但人用一般瀏覽器開過確定正常的（linkcheck/by_hand.json，附上哪一天看的）。網站不動。
  links   每個連結今天的狀況：s 狀態碼（0 是沒連上）、e 原因、t 頁面標題（前 60 個字）、
          f 被轉去的網址（跟原本不一樣才記）、bad 連續幾天不正常、since 從哪一天開始、skip 不連的、p 出現在哪幾頁。
規矩：同一個主機一次只連一個、間隔 1 秒；每個連結最多試 2 次；自稱 seasons-data-fetch，不假裝成瀏覽器。
這一輪連得上的不到六成，就當作是機房自己的網路有問題，沿用上一次的結果。

用法：python3 linkcheck/links.py data/auto [清單檔，測試用]"""
import concurrent.futures, datetime, html, json, os, pathlib, re, socket, ssl, sys, time, urllib.error, urllib.parse, urllib.request

LIST = "https://whentogoseason.com/links.json"
UA = "Mozilla/5.0 (compatible; seasons-data-fetch/1.0; link check)"
NO_MACHINE = ("facebook.com", "unsplash.com")      # 一律擋機器的（Facebook 要登入、Unsplash 對機器一律回 401）：不連，記成 skip，由人用瀏覽器看
WAF = re.compile(r"Request Rejected|Access Denied|Attention Required|Just a moment|Forbidden")      # 狀態碼是 200、其實是防火牆的拒絕頁
DEAD = (401, 404, 410)
TODAY = os.environ.get("LINKS_TODAY") or datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date().isoformat()


def iri(url):
    """網址裡的中文、日文先編碼，已經編好的 %XX 不動。"""
    p = urllib.parse.urlsplit(url)
    q = lambda s, safe: urllib.parse.quote(s, safe=safe + "%")
    return urllib.parse.urlunsplit((p.scheme, p.netloc.encode("idna").decode("ascii") if not p.netloc.isascii() else p.netloc, q(p.path, "/:@!$&'()*+,;=~-._"), q(p.query, "/:@!$&'()*+,;=~-._?"), ""))


def ctx(legacy=False):
    c = ssl.create_default_context()
    if legacy:      # 少數官方網站的伺服器只會舊式的加密方式：憑證照樣要驗，只放寬加密方式
        c.set_ciphers("DEFAULT:@SECLEVEL=1"); c.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4)
    return c


def kind(e):
    r = getattr(e, "reason", e)
    if isinstance(r, socket.gaierror): return "dns"
    if isinstance(r, ssl.SSLCertVerificationError): return "cert"
    if isinstance(r, ssl.SSLError): return "tls"
    if isinstance(r, (socket.timeout, TimeoutError)) or "timed out" in str(r): return "timeout"
    if isinstance(r, ConnectionRefusedError): return "refused"
    if isinstance(r, ConnectionResetError): return "reset"
    return "conn"


def title(raw, ctype):
    if "pdf" in ctype.lower() or raw[:5] == b"%PDF-": return "PDF"
    m = re.search(rb"charset=[\"']?([\w-]+)", raw[:4000]) or re.search(r"charset=([\w-]+)", ctype)
    encs = ([m.group(1).decode() if isinstance(m.group(1), bytes) else m.group(1)] if m else []) + ["utf-8", "shift_jis", "euc-kr"]
    for enc in encs:
        try: text = raw.decode(enc); break
        except Exception: text = ""
    text = text or raw.decode("utf-8", "replace")
    t = re.search(r"<title[^>]*>(.*?)</title>", text, re.S | re.I)
    return re.sub(r"\s+", " ", html.unescape(t.group(1))).strip()[:60] if t else ""


def same(a, b):
    k = lambda u: (lambda p: (p.netloc.lower().removeprefix("www."), urllib.parse.unquote(p.path).rstrip("/"), p.query))(urllib.parse.urlsplit(u))
    return k(a) == k(b)


def one(url):
    last = {"s": 0, "e": "conn"}
    for i in range(2):
        try:
            req = urllib.request.Request(iri(url), headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,application/pdf;q=0.9,*/*;q=0.5", "Accept-Language": "zh-TW,ja;q=0.8,ko;q=0.7,en;q=0.5"})
            with urllib.request.urlopen(req, timeout=25, context=ctx(last.get("e") == "tls")) as r:
                raw = r.read(200000); out = {"s": r.status, "t": title(raw, r.headers.get("Content-Type", ""))}
                if WAF.match(out["t"]): out["e"] = "waf"
                if not same(r.geturl(), iri(url)): out["f"] = r.geturl()[:200]
            return out
        except urllib.error.HTTPError as e:
            last = {"s": e.code}
            if e.code == 401 and not e.headers.get("WWW-Authenticate"): last["e"] = "bot"       # 沒有要帳號密碼的 401：是在擋機器，不是頁面壞了
            if e.code < 500 and e.code != 429: break       # 找不到、要密碼、被擋：再試也一樣
        except Exception as e:
            last = {"s": 0, "e": kind(e)}
        if i == 0: time.sleep(4)
    return last


def host_run(urls):
    out = {}
    for i, u in enumerate(urls):
        if i: time.sleep(1)
        out[u] = one(u)
    return out


def main():
    dst = pathlib.Path(sys.argv[1]) / "link_check.json"
    try: old = json.loads(dst.read_text(encoding="utf-8"))
    except Exception: old = {}
    prev = old.get("links") or {}
    try: hand = json.loads((pathlib.Path(__file__).parent / "by_hand.json").read_text(encoding="utf-8"))
    except Exception: hand = {}
    try:
        if len(sys.argv) > 2: src = json.loads(pathlib.Path(sys.argv[2]).read_text(encoding="utf-8"))
        else:
            with urllib.request.urlopen(urllib.request.Request(LIST, headers={"User-Agent": UA}), timeout=30) as r: src = json.loads(r.read().decode("utf-8"))
        pages = src["links"]; assert isinstance(pages, dict) and len(pages) >= 20 and all(u.startswith(("http://", "https://")) for u in pages)
        print("清單：網站", src.get("built"), "建站時的", len(pages), "個連結")
    except Exception as e:
        pages = {u: v.get("p") or [] for u, v in prev.items()}
        print("網站的清單讀不到（", type(e).__name__, "），用上一次的", len(pages), "個連結")
        if not pages: return
    by = {}; res = {}
    for u in sorted(pages):
        h = urllib.parse.urlsplit(u).netloc.lower()
        if any(h == k or h.endswith("." + k) for k in NO_MACHINE): res[u] = {"skip": 1}
        else: by.setdefault(h, []).append(u)
    with concurrent.futures.ThreadPoolExecutor(8) as ex:
        for r in ex.map(host_run, by.values()): res.update(r)
    tried = [u for u in res if not res[u].get("skip")]; good = [u for u in tried if 200 <= res[u].get("s", 0) < 300 and not res[u].get("e")]
    if len(good) < 0.6 * len(tried):
        print("這一輪只連上", len(good), "/", len(tried), "個，當作機房網路有問題，沿用上一次的結果"); return
    inc = 0 if old.get("checked") == TODAY else 1       # 同一天重跑不重複累計天數
    for u in tried:
        if u in good: continue
        p = prev.get(u) or {}
        res[u]["bad"] = max(1, int(p.get("bad") or 0) + inc); res[u]["since"] = p.get("since") or TODAY
    for u in res: res[u]["p"] = (pages[u] or [])[:3]
    byh = [u for u in tried if u not in good and u in hand]
    for u in byh: res[u]["seen"] = hand[u].get("seen", "")
    dead = [u for u in tried if u not in good and u not in hand and ((res[u]["s"] in DEAD and not res[u].get("e")) or (res[u].get("e") == "dns" and res[u]["bad"] >= 2))]
    unsure = [u for u in tried if u not in good and u not in dead and u not in hand]
    head = {"checked": TODAY, "n": len(res), "ok": len(good), "skip": len(res) - len(tried), "dead": dead, "unsure": unsure, "hand": byh}
    body = ",\n".join(" " + json.dumps(u, ensure_ascii=False) + ": " + json.dumps(res[u], ensure_ascii=False, sort_keys=True) for u in sorted(res))
    dst.write_text(json.dumps(head, ensure_ascii=False, indent=1)[:-2] + ',\n "links": {\n' + body + "\n }\n}\n", encoding="utf-8")
    json.loads(dst.read_text(encoding="utf-8"))
    print("連結", len(res), "個：正常", len(good), "，確定連不上", len(dead), "，機房判斷不了", len(unsure), "，人用瀏覽器確認過的", len(byh), "，不連的", head["skip"])
    for u in dead: print("  連不上", res[u].get("s") or res[u].get("e"), u)
    for u in unsure: print("  判斷不了", res[u].get("s") or res[u].get("e"), u)
    for u in good:
        if res[u].get("f"): print("  轉址", u, "→", res[u]["f"])


if __name__ == "__main__":
    main()
