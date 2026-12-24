#!/usr/bin/env python3
"""網站重建後，把內容真的有改的網址送給 IndexNow（Bing、Naver、Yandex、Seznam 等共用的「這些網址更新了」通知；Google 不收，它看 sitemap）。

為什麼在這裡送：網站的建站環境（Cloudflare）連 IndexNow 會被拒絕（403），同一份請求從 GitHub Actions 送是 200。
做法：網站每次建站會把「要通知的網址」寫在自己的 /lastmod.json（send：這一版改的＋上一版那天改的），這裡等新版上線後讀出來送。
識別碼 KEY 是公開的：網站根目錄有同名的 .txt 檔，對方用它確認通知是這個網站自己發的，不是密碼。全程不用 AI。

用法：
  python3 pipeline/indexnow.py --since=2026-12-25T20:40:00Z   等到網站的版本時間比這個時間新才送（最多等 10 分鐘，等不到就不送，下一次重建會一起列進去）
  python3 pipeline/indexnow.py                                不等，照網站現在那一份清單送
  python3 pipeline/indexnow.py --dry                          只讀清單、印數量，不送
"""
import datetime as dt, json, sys, time, urllib.error, urllib.request

BASE = "https://whentogoseason.com"
KEY = "7dfb489d3fe51d20c4a39943e2b725e8"
ENDPOINT = "https://api.indexnow.org/indexnow"


def ledger():
    with urllib.request.urlopen(urllib.request.Request(BASE + "/lastmod.json", headers={"User-Agent": "seasons-open-data"}), timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def main(argv):
    dry = "--dry" in argv; since = next((a[8:] for a in argv if a.startswith("--since=")), "")
    if since:
        t0 = dt.datetime.fromisoformat(since.replace("Z", "+00:00")); end = time.time() + 600
        while True:
            try: d = ledger()
            except Exception as ex: d = None; print("讀不到網站的紀錄：", str(ex)[:80])
            if d and dt.datetime.fromisoformat(d["built"]) >= t0: break
            if time.time() > end: print("等了 10 分鐘網站還沒換成新版，這次不送；下一次重建會把這些網址再列一次"); return 0
            time.sleep(20)
    else:
        d = ledger()
    urls = [BASE + u for u in d.get("send") or []]
    print("網站版本時間", d.get("built"), "｜要通知", len(urls), "個網址")
    if dry or not urls: return 0
    body = json.dumps({"host": BASE.split("//", 1)[1], "key": KEY, "keyLocation": f"{BASE}/{KEY}.txt", "urlList": urls[:10000]}).encode("utf-8")
    try:
        with urllib.request.urlopen(urllib.request.Request(ENDPOINT, data=body, headers={"Content-Type": "application/json; charset=utf-8"}), timeout=30) as r: code = r.status
    except urllib.error.HTTPError as ex: code = ex.code
    print("IndexNow 回應", code, "（200、202 都是收到了）")
    return 0 if code in (200, 202) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
