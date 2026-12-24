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

A second workflow (`forecast-watch`) checks the forecast sources every hour during the Japanese daytime and saves only when something changed. The site itself makes no forecast of its own.
