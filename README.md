# seasons-open-data

Daily snapshots of public seasonal travel data (Japan / Korea / Taiwan), fetched once a day by `pipeline/fetch.py` and stored under `data/auto/`.

Each source is fetched, parsed and validated; a file is replaced only when the new data passes its checks. `data/auto/status.json` records the last check and the last change of every source.

Sources and credits

- 気象庁ホームページ (https://www.data.jma.go.jp/) の生物季節観測・積雪データを加工して作成
- 内閣府「国民の祝日」CSV
- 行政院人事行政總處「中華民國政府行政機關辦公日曆表」（政府資料開放授權條款第 1 版）
- Nager.Date (public holidays, MIT)
- 富士市「富士山が見えた日の記録」
- 기상청 기상자료개방포털 (https://data.kma.go.kr/) 계절관측 자료를 가공하여 작성 (공공누리 제1유형: 출처표시)

This repository is not affiliated with any of the organisations above.

## Files for other programs

- `data/auto/feed.json`: one entry per newly published forecast or observation (a new cherry blossom forecast round, a new seasonal outlook from the Japan Meteorological Agency, a first-bloom or full-bloom observation). Each entry has a stable `id`, the publisher, the publication date, the credit line to show, and the matching pages on whentogoseason.com. Entries marked `use: "link"` carry no numbers on purpose.
- `data/auto/calendar.json`: when each publisher releases its forecasts (known dates, usual timing, next release when it has been announced). The hand-checked part lives in `pipeline/forecast_calendar.json`.

Other forecasts are kept one file per publisher group: `forecast_koyo.json` (autumn leaves and ginkgo, Japan Meteorological Corporation), `forecast_wni.json` (Weathernews, the famous spots named in each release), `forecast_jwa.json` (Japan Weather Association, publisher of tenki.jp: the cities named in the text of its press releases, and the three-region outlook for autumn leaves) and `forecast_kr.json` (Korea Forest Service, spring flowers and autumn leaves).

A second workflow (`forecast-watch`) checks the forecast sources every hour during the Japanese daytime and saves only when something changed. The site itself makes no forecast of its own.

## 預測文（posts.json）

`feed.json` 有新的預測時，`pipeline/posts/build.js` 會畫好圖（`data/posts/<id>/`）、寫好各帳號的主文和留言，存成 `data/auto/posts.json`；雲端發文程式每 5 分鐘讀一次，沒發過的就發。
設定都在 `pipeline/posts/config.json`：商品（`checked` 是最後確認可以訂的日期，太舊就不寫價格或不放）、`hold`（先不發的）、`allow`（舊消息例外發到哪一天）。
已知的發表日由 `pipeline/release_wait.py` 每 2 到 3 分鐘看一次。
