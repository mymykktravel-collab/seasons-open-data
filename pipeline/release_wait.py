"""發表日的加密檢查：今天有已知的發表，就在發表時間前後每 2 到 3 分鐘看一次，看到新的馬上結束。
用法：python3 pipeline/release_wait.py data/auto
沒有要等的就立刻結束。只等「可以引用數字、而且 fetch.py 有在追」的那幾種。"""
import datetime as dt, json, pathlib, subprocess, sys, time

JST = dt.timezone(dt.timedelta(hours=9))
KIND = {"sakura-jmc": ("sakura_forecast", "forecast"), "jma-1m": ("jma_outlook_1m", "outlook"), "jma-3m": ("jma_outlook_3m", "outlook"),
        "jma-warm": ("jma_outlook_6m", "outlook"), "jma-cold": ("jma_outlook_6m", "outlook"), "sakura-wni": ("sakura_spot_forecast", "fc_wni"), "koyo-jmc": ("koyo_forecast", "fc_koyo"),
        "sakura-jwa": ("sakura_jwa_forecast", "fc_jwa"), "koyo-jwa": ("koyo_trend_forecast", "fc_jwa")}
LEAD, TAIL = 125, 45      # 有時間的發表：前 125 分鐘內就先等著（排程常晚到），過了 45 分鐘還沒有就交回每小時那一次
DAY_END = 21              # 沒寫時間的發表：等到日本時間 21 點，最多 5 小時
MAX_HOURS = 5


def pending(out, now):
    """今天要發表、但 feed 裡還沒有的：[(kind, 資料源, 開始看的時間, 放棄的時間, 間隔秒)]"""
    cal = json.loads((out / "calendar.json").read_text(encoding="utf-8"))["items"]
    ev = json.loads((out / "feed.json").read_text(encoding="utf-8"))["events"]
    res = []
    for it in cal:
        nx = it.get("next", "") or next((d for d in it.get("watch", []) if d == now.date().isoformat()), "")      # watch＝還沒公布、照往年推的日子
        if it["id"] not in KIND or nx[:10] != now.date().isoformat(): continue
        kind, src = KIND[it["id"]]
        if any(e["kind"] == kind and e["date"] == nx[:10] for e in ev): continue
        if "T" in nx:
            at = dt.datetime.fromisoformat(nx)
            if now < at - dt.timedelta(minutes=LEAD) or now > at + dt.timedelta(minutes=TAIL): continue
            res.append((kind, src, at, at + dt.timedelta(minutes=TAIL), 120))
        else:
            res.append((kind, src, now, min(now + dt.timedelta(hours=MAX_HOURS), now.replace(hour=DAY_END, minute=0, second=0)), 180))
    return res


def main():
    out = pathlib.Path(sys.argv[1])
    while True:
        now = dt.datetime.now(JST); p = pending(out, now)
        p = [x for x in p if now < x[3]]
        if not p: print("沒有要等的發表"); return
        due = [x for x in p if now >= x[2]]
        if not due:
            s = max(5, (min(x[2] for x in p) - now).total_seconds()); print("等到發表時間，還有", int(s), "秒", flush=True); time.sleep(s); continue
        before = len(p)
        subprocess.run([sys.executable, str(pathlib.Path(__file__).parent / "fetch.py"), str(out), "--only", ",".join(sorted({x[1] for x in due})), "--watch"], stdout=subprocess.DEVNULL)
        if len(pending(out, dt.datetime.now(JST))) < before: print("有新的了", dt.datetime.now(JST).isoformat(timespec="seconds")); return
        time.sleep(min(x[4] for x in due))


if __name__ == "__main__":
    main()
