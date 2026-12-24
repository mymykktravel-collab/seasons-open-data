// 季節預測文：讀 feed.json，有新的預測就畫圖、寫好每個帳號的主文和留言，存成 data/auto/posts.json。
// 各帳號的雲端發文程式每 5 分鐘讀這個檔，看到沒發過的就發。全程不用 AI，數字只從 feed.json 來。
// 用法：node pipeline/posts/build.js [--today YYYY-MM-DD] [--force]（--force＝圖重畫）
const fs = require('fs'), path = require('path'), os = require('os');
const ROOT = path.resolve(__dirname, '../..'), ARG = process.argv.slice(2), opt = k => { const i = ARG.indexOf(k); return i < 0 ? '' : ARG[i + 1]; };
const RAW = 'https://raw.githubusercontent.com/mymykktravel-collab/seasons-open-data/main/';
const CFG = JSON.parse(fs.readFileSync(path.join(__dirname, 'config.json'), 'utf8'));
const TODAY = opt('--today') || new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 10);
const HUB = 'https://verifiedpromoday.com/t/';

/* ---------- 小工具 ---------- */
const addDays = (d, n) => new Date(Date.parse(d + 'T00:00:00Z') + n * 864e5).toISOString().slice(0, 10);
const age = d => Math.round((Date.parse(TODAY) - Date.parse(d)) / 864e5);
const md = s => s.slice(5, 10).split('-').map(Number).join('/');
const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const mde = s => MON[+s.slice(5, 7) - 1] + ' ' + +s.slice(8, 10);
const dayf = l => l === 'en' ? mde : md;
const lines = a => a.filter(x => x !== null && x !== undefined && x !== false).join('\n').replace(/\n{3,}/g, '\n\n').trim();
/** X 的字數：中日文字算 2、網址算 23 */
function xLen(s) {
  let n = 0; const t = String(s).replace(/https?:\/\/\S+/g, () => { n += 23; return ''; });
  for (const ch of t) { const c = ch.codePointAt(0); n += (c <= 0x10FF || (c >= 0x2000 && c <= 0x200D) || (c >= 0x2010 && c <= 0x201F) || (c >= 0x2032 && c <= 0x2037)) ? 1 : 2; }
  return n;
}
const PICK = ['東京', '福岡', '京都', '大阪', '札幌'];
const pick = e => PICK.map(j => e.cities.find(c => c.ja === j)).filter(Boolean).sort((a, b) => a.bloom < b.bloom ? -1 : a.bloom > b.bloom ? 1 : 0);

/* ---------- 留言：網站連結＋優惠碼入口＋相關商品（各帳號自己的追蹤碼） ---------- */
function product(theme, k, city) {
  const a = CFG.accounts[k];
  const p = (CFG.products[theme] || []).find(x => x.for.includes(k) && (!city || !x.city || x.city === city) && TODAY <= x.until && age(x.checked) <= CFG.product_days);
  if (!p) return null;
  const tail = /klook\.com/.test(p.url) ? 'aid=' + a.aid : /kkday\.com/.test(p.url) && a.cid ? 'cid=' + a.cid : '';
  if (!tail) return null;
  return { raw: p.url, link: p.url + (p.url.includes('?') ? '&' : '?') + tail, text: [p.text, age(p.checked) <= CFG.price_days ? p.price : '', p.tail].filter(Boolean).join(' ') };
}
const HUBT = { zh: '蕭貪優惠碼大全', en: 'Tested promo codes', ja: '使えるクーポンまとめ' };
function comment(k, page, head, p) {
  const a = CFG.accounts[k];
  const site = `${page}?utm_source=${a.x ? 'x' : 'threads'}&utm_medium=social&utm_campaign=forecast&utm_content=${a.utm}`;
  return lines([head, site, '', HUBT[a.lang], HUB + k + '/', p && '', p && p.text, p && p.link]);
}

/* ---------- 文案：版型是 M 12/24 核准的那一篇，三個語言同一個結構 ---------- */
const SAKURA = {
  zh(e, a) {
    const L = pick(e), n = e.cities.filter(c => c.bloom_vs_normal < 0).length, m = e.cities.filter(c => c.bloom_vs_normal > 0).length, T = e.cities.length, first = e.cities[0];
    const far = [...L].sort((x, y) => Math.abs(y.bloom_vs_normal) - Math.abs(x.bloom_vs_normal))[0], mv = moved(e);
    return lines([`${e.year} ${e.publisher} 櫻花預測 第 ${e.round} 回`, '', `${first.zh} ${md(first.bloom)} 最早開`,
      ...L.map(c => `${c.zh} ${md(c.bloom)} 開花 ${md(c.full)} 滿開`), '',
      mv.length ? '和上一回比 ' + mv.map(c => `${c.zh}${c.bloom_vs_prev < 0 ? '早' : '晚'} ${Math.abs(c.bloom_vs_prev)} 天`).join(' ') : null,
      (n >= m ? `${T} 個城市有 ${n} 個比平年早` : `${T} 個城市有 ${m} 個比平年晚`) + (Math.abs(far.bloom_vs_normal) >= 2 ? ` ${far.zh}${far.bloom_vs_normal < 0 ? '早' : '晚'} ${Math.abs(far.bloom_vs_normal)} 天` : ''), '',
      ['還沒決定哪天出發的 用「四季旅遊哪天去」選城市和日期 馬上看遇到盛開的機會 連假和機票也一起比 連結在留言',
        '機票還沒訂的先別急 用「四季旅遊哪天去」選好日期 就知道過去 30 年有幾年遇到盛開 連假和機票也看得到 連結在留言',
        '想賞櫻又怕撲空 到「四季旅遊哪天去」點城市選日期 盛開機會 連假 機票一次看完 連結在留言'][a.v], '',
      `${e.publisher} ${md(e.date)} 第 ${e.round} 回預測` + (e.next ? ` 下一次 ${md(e.next)} 更新` : ''),
      ['你們明年想去哪一站賞櫻？', '明年春天你會選東京還是京都？', '有人已經訂好明年賞櫻的機票了嗎？'][a.v].replace(/明年/g, e.year > +TODAY.slice(0, 4) ? '明年' : '今年')]);
  },
  en(e, a, short) {
    const L = pick(e), n = e.cities.filter(c => c.bloom_vs_normal < 0).length, m = e.cities.filter(c => c.bloom_vs_normal > 0).length, T = e.cities.length, first = e.cities[0], mv = moved(e);
    const far = [...L].sort((x, y) => Math.abs(y.bloom_vs_normal) - Math.abs(x.bloom_vs_normal))[0];
    return lines([`Japan's ${e.year} cherry blossom forecast, round ${e.round}`, '', short ? null : `${first.en} opens first, ${mde(first.bloom)}`, '',
      ...L.map((c, i) => i ? `${c.en}: ${mde(c.bloom)}, full ${mde(c.full)}` : `${c.en}: first bloom ${mde(c.bloom)}, full bloom ${mde(c.full)}`), '',
      mv.length ? 'Since last round: ' + mv.map(c => `${c.en} ${Math.abs(c.bloom_vs_prev)} days ${c.bloom_vs_prev < 0 ? 'earlier' : 'later'}`).join(', ') : null,
      `${Math.max(n, m)} of ${T} cities are ${n >= m ? 'earlier' : 'later'} than average` + (!short && Math.abs(far.bloom_vs_normal) >= 2 ? `, ${far.en} by ${Math.abs(far.bloom_vs_normal)} days` : ''), '',
      short ? 'See how often your dates caught full bloom on "Go in Season". Link in the replies' : ['No dates yet? "Go in Season" shows how often your dates caught full bloom, plus holidays. Link in the replies',
        'Before booking, check your dates in "Go in Season": how many of the last 30 years hit full bloom. Link in the replies'][a.v], '',
      `Japan Meteorological Corporation, ${mde(e.date)}.` + (e.next ? ` Next update ${mde(e.next)}` : ''),
      ['Which city would you pick?', 'Tokyo or Kyoto this spring?'][a.v].replace('this spring', e.year > +TODAY.slice(0, 4) ? 'next spring' : 'this spring')]);
  },
  ja(e, a) {
    const L = pick(e), n = e.cities.filter(c => c.bloom_vs_normal < 0).length, m = e.cities.filter(c => c.bloom_vs_normal > 0).length, T = e.cities.length, first = e.cities[0], mv = moved(e);
    const far = [...L].sort((x, y) => Math.abs(y.bloom_vs_normal) - Math.abs(x.bloom_vs_normal))[0], yr = e.year > +TODAY.slice(0, 4) ? '来年' : '今年';
    const sum = `${T}都市のうち${Math.max(n, m)}都市が平年より${n >= m ? '早め' : '遅め'}`;
    if (a.x) return lines([`${e.year}年 桜の開花予想 第${e.round}回`, '', ...L.map((c, i) => i ? `${c.ja} ${md(c.bloom)}→${md(c.full)}` : `${c.ja} ${md(c.bloom)}開花→${md(c.full)}満開`), '', sum, '',
      '行く日が満開に当たりそうか「四季の旅 いつ行く」で見られます リンクは返信に', '', `${e.publisher} ${md(e.date)}発表` + (e.next ? ` 次回${md(e.next)}` : '')]);
    return lines([`${e.year}年 桜の開花予想 第${e.round}回（${e.publisher}）`, '', `いちばん早いのは${first.ja} ${md(first.bloom)}`, '', ...L.map(c => `${c.ja} ${md(c.bloom)}開花 ${md(c.full)}満開`), '',
      mv.length ? '前回と比べて ' + mv.map(c => `${c.ja}は${Math.abs(c.bloom_vs_prev)}日${c.bloom_vs_prev < 0 ? '早く' : '遅く'}`).join(' ') : null,
      sum + (Math.abs(far.bloom_vs_normal) >= 2 ? ` ${far.ja}は${Math.abs(far.bloom_vs_normal)}日${far.bloom_vs_normal < 0 ? '早い' : '遅い'}予想` : ''), '',
      'まだ日程を決めていない人は「四季の旅 いつ行く」で都市と日付を選んでみてください 過去30年で何回満開に当たったか 連休と重なるかがすぐわかります リンクは返信に', '',
      `${e.publisher} ${md(e.date)}発表` + (e.next ? ` 次回は${md(e.next)}` : ''), `${yr}はどこの桜を見に行きますか？`]);
  }
};
/** 和上一回差 2 天以上的城市（只列文中的 5 個，最多 2 個） */
const moved = e => pick(e).filter(c => c.bloom_vs_prev !== null && Math.abs(c.bloom_vs_prev) >= 2).sort((x, y) => Math.abs(y.bloom_vs_prev) - Math.abs(x.bloom_vs_prev)).slice(0, 2);
const SITE_LINE = { zh: '查你的日期會不會遇到盛開 撞不撞連假 機票哪天便宜', en: 'Check your dates: full bloom record, holidays, flights', ja: '行く日が満開に当たるかチェック' };

const OBS = { // 氣象台的實際觀測；fc＝最近一回預測裡同一個城市
  zh: (e, a, fc) => lines([`${e.city.zh} 櫻花${e.what === 'bloom' ? '開花了' : '滿開了'} ${md(e.date)}`, '',
    `日本氣象廳 ${md(e.date)} 觀測` + (e.vs_normal === null ? '' : e.vs_normal === 0 ? ' 和平年同一天' : ` 比平年${e.vs_normal < 0 ? '早' : '晚'} ${Math.abs(e.vs_normal)} 天`),
    e.what === 'bloom' && fc && fc.full > e.date ? `日本気象株式会社預測 ${md(fc.full)} 滿開` : null, '',
    ['還沒決定哪天出發的 用「四季旅遊哪天去」選日期 馬上看遇到盛開的機會 連假和機票也一起比 連結在留言', '這幾天想衝的 用「四季旅遊哪天去」看你的日期會不會遇到盛開 連結在留言', '日期還能改的 到「四季旅遊哪天去」選城市和出發日 盛開機會和連假一次看完 連結在留言'][a.v], '',
    [`有人現在就在${e.city.zh}嗎？`, `這幾天有人要飛${e.city.zh}嗎？`, `今年有要去${e.city.zh}賞櫻的嗎？`][a.v]]),
  en: (e, a, fc) => lines([`${e.city.en} cherry blossoms ${e.what === 'bloom' ? 'have opened' : 'are in full bloom'}, ${mde(e.date)}`, '',
    'Confirmed by the Japan Meteorological Agency' + (e.vs_normal === null ? '' : e.vs_normal === 0 ? ', same day as average' : `, ${Math.abs(e.vs_normal)} day${Math.abs(e.vs_normal) > 1 ? 's' : ''} ${e.vs_normal < 0 ? 'earlier' : 'later'} than average`),
    e.what === 'bloom' && fc && fc.full > e.date ? `Japan Meteorological Corporation expects full bloom around ${mde(fc.full)}` : null, '',
    'Dates still flexible? "Go in Season" shows how often yours caught full bloom. Link in the replies', '',
    [`Anyone in ${e.city.en} right now?`, `Who is heading to ${e.city.en}?`][a.v]]),
  ja: (e, a, fc) => lines([`${e.city.ja}の桜が${e.what === 'bloom' ? '開花' : '満開'} ${md(e.date)}`, '',
    '気象庁の観測' + (e.vs_normal === null ? '' : e.vs_normal === 0 ? ' 平年と同じ日' : ` 平年より${Math.abs(e.vs_normal)}日${e.vs_normal < 0 ? '早い' : '遅い'}`),
    e.what === 'bloom' && fc && fc.full > e.date ? `満開は${md(fc.full)}ごろの予想（日本気象株式会社）` : null, '',
    '行く日が満開に当たりそうか「四季の旅 いつ行く」で見られます リンクは返信に', '', `${e.city.ja}の桜 もう見ましたか？`])
};

const REG = [['北日本日本海側', '北海道和東北的日本海側', '北海道、東北', '日本海側'], ['東日本日本海側', '新潟 富山 石川 福井', '新潟、富山、石川、福井', ''], ['西日本日本海側（九州北部地方を除く）', '近畿北部和山陰的日本海側', '近畿北部、山陰', '日本海側']];
/** 值不值得發：有一區偏多或偏少到 50%，或概況提到大雪 */
function snowTop(e) {
  const t = (e.terms[0] || {}).snow || {}, R = REG.filter(r => t[r[0]]).map(r => ({ r, p: t[r[0]], m: Math.max(t[r[0]][0], t[r[0]][2]) }));
  if (!R.length) return null;
  const hot = R.filter(x => x.m >= 50); if (hot.length) return hot.sort((a, b) => b.m - a.m)[0];
  return /大雪|降雪量がかなり多く/.test(e.headline || '') ? R.sort((a, b) => b.p[2] - a.p[2])[0] : null;
}
const months = e => /3m/.test(e.kind) ? 3 : 1;
const periodEnd = e => { if (months(e) === 1) return addDays(e.period_start, 30); const d = new Date(e.period_start + 'T00:00:00Z'); d.setUTCMonth(d.getUTCMonth() + 3); d.setUTCDate(0); return d.toISOString().slice(0, 10); };
function snowText(e, a) {
  const t = snowTop(e), [lo, mid, hi] = t.p, more = hi >= lo;
  return lines([`日本氣象廳 ${months(e)} 個月預報 ${md(e.date)} 發表`, '', `${t.r[1]} ${md(e.period_start)} 到 ${md(periodEnd(e))}`,
    ...(more ? [`降雪偏多 ${hi}%`, `接近平年 ${mid}%`, `降雪偏少 ${lo}%`] : [`降雪偏少 ${lo}%`, `接近平年 ${mid}%`, `降雪偏多 ${hi}%`]), '',
    /期間の前半は[^。]*降雪量がかなり多くなる可能性/.test(e.headline || '') ? '前半段雪量可能比平年多很多' : null, '',
    ['想去滑雪還沒選日期的 用「四季旅遊哪天去」選雪場 馬上看哪幾天雪況最好 連結在留言', '雪票和機票還沒訂的 用「四季旅遊哪天去」選雪場和日期 先看往年雪況和現在積雪 連結在留言', '怕去了沒雪的 到「四季旅遊哪天去」點雪場 往年雪況 現在積雪 連假一次看完 連結在留言'][a.v], '',
    e.next ? `下一次 ${md(e.next)} 更新` : null, [t.r === REG[0] ? '有人這段時間要去北海道嗎？' : '有人這段時間要去日本看雪嗎？', '今年冬天你們要去哪裡看雪？', '今年滑雪打算去哪個雪場？'][a.v]]);
}

/* ---------- 圖 ---------- */
const FONTS = path.join(__dirname, 'node_modules/@fontsource'), A = f => 'file://' + path.join(__dirname, 'assets', f);
const shell = (lang, vars, photo, pos, body) => `<!doctype html><html lang="${lang === 'zh' ? 'zh-Hant' : lang}"><meta charset=utf8><style>${['tc', 'jp'].flatMap(f => ['400', '700', '900'].map(w => `@import url("file://${FONTS}/noto-sans-${f}/${w}.css");`)).join('')}
*{box-sizing:border-box;margin:0}:root{${vars}}body{width:1080px;height:1350px;font-family:${lang === 'ja' ? "'Noto Sans JP','Noto Sans TC'" : "'Noto Sans TC','Noto Sans JP'"};font-weight:700;background:var(--bg);color:var(--ink);display:flex;flex-direction:column;font-variant-numeric:tabular-nums}
.p{height:380px;background:url('${A(photo)}') ${pos}/cover;flex:none}main{flex:1;padding:40px 64px 44px;display:flex;flex-direction:column}
h1{font-weight:900;font-size:${lang === 'zh' ? 76 : 66}px;line-height:1.18;letter-spacing:-1px}.s{font-size:32px;color:var(--sub);margin-top:10px}
table{width:100%;border-collapse:collapse;margin-top:26px;flex:1}th{font-size:28px;color:var(--sub);text-align:left;padding:0 0 8px}
td{border-top:2px solid var(--line);font-size:50px;font-weight:900}td:first-child{font-size:46px}td.f{color:var(--ac)}td.d{font-size:34px;font-weight:700;text-align:right}th:last-child{text-align:right}
.src{font-size:25px;line-height:1.5;color:var(--sub);margin-top:22px;font-weight:400}
.row{margin-top:34px}.row b{font-size:40px;font-weight:900}.row span{font-size:27px;color:var(--sub);margin-left:16px}.bar{display:flex;height:84px;margin-top:12px;gap:4px;font-size:34px}
.bar i{font-style:normal;display:flex;align-items:center;justify-content:center;white-space:nowrap}.bar i:nth-child(1){background:#dbe3ea;color:#33475a}.bar i:nth-child(2){background:#a9bfd1;color:#14283a}.bar i:nth-child(3){background:var(--ac);color:#fff}
.big{flex:1;display:flex;flex-direction:column;justify-content:center}.big b{font-size:230px;font-weight:900;color:var(--ac);line-height:1}.big p{font-size:46px;margin-top:26px;line-height:1.4}</style><div class=p></div><main>${body}</main>`;
const PINK = '--bg:#fff8f8;--ink:#2b1a20;--sub:#7a5b66;--line:#f0d5dc;--ac:#c8305f', BLUE = '--bg:#f5f8fb;--ink:#10202e;--sub:#51677a;--line:#d5e0e9;--ac:#0f5fa8';
const W = {
  zh: { t: e => `${e.year} 日本櫻花預測`, s: e => `第 ${e.round} 回 ${md(e.date)} 發表${e.next ? `　下一次 ${md(e.next)} 更新` : ''}`, h: ['城市', '開花', '滿開', '開花和平年比'], vs: n => n === 0 ? '和平年一樣' : n < 0 ? `早 ${-n} 天` : `晚 ${n} 天`, src: '資料：日本気象株式会社 n-kishou.com/corp/news-contents/sakura/<br>整理：四季旅遊哪天去',
    ot: e => `${e.city.zh}櫻花${e.what === 'bloom' ? '開花了' : '滿開了'}`, os: '日本氣象廳觀測', ov: n => n === 0 ? '和平年同一天' : `比平年${n < 0 ? '早' : '晚'} ${Math.abs(n)} 天`, osrc: '資料：気象庁 data.jma.go.jp/sakura/<br>整理：四季旅遊哪天去', f: d => `預測 ${d} 滿開（日本気象株式会社）` },
  en: { t: e => `Japan cherry blossom forecast ${e.year}`, s: e => `Round ${e.round}, released ${mde(e.date)}${e.next ? `. Next update ${mde(e.next)}` : ''}`, h: ['City', 'First bloom', 'Full bloom', 'vs average'], vs: n => n === 0 ? 'average' : `${Math.abs(n)} day${Math.abs(n) > 1 ? 's' : ''} ${n < 0 ? 'early' : 'late'}`, src: 'Forecast: Japan Meteorological Corporation (日本気象株式会社)<br>n-kishou.com/corp/news-contents/sakura/　Chart: Go in Season',
    ot: e => `${e.city.en} cherry blossoms ${e.what === 'bloom' ? 'have opened' : 'are in full bloom'}`, os: 'Observed by the Japan Meteorological Agency', ov: n => n === 0 ? 'Same day as average' : `${Math.abs(n)} day${Math.abs(n) > 1 ? 's' : ''} ${n < 0 ? 'earlier' : 'later'} than average`, osrc: 'Data: 気象庁 data.jma.go.jp/sakura/<br>Chart: Go in Season', f: d => `Full bloom expected ${d} (Japan Meteorological Corporation)` },
  ja: { t: e => `${e.year}年 桜の開花予想`, s: e => `第${e.round}回 ${md(e.date)}発表${e.next ? `　次回は${md(e.next)}` : ''}`, h: ['都市', '開花', '満開', '開花の平年差'], vs: n => n === 0 ? '平年並み' : `${Math.abs(n)}日${n < 0 ? '早い' : '遅い'}`, src: '予想：日本気象株式会社 n-kishou.com/corp/news-contents/sakura/<br>まとめ：四季の旅 いつ行く',
    ot: e => `${e.city.ja}の桜が${e.what === 'bloom' ? '開花' : '満開'}`, os: '気象庁の観測', ov: n => n === 0 ? '平年と同じ日' : `平年より${Math.abs(n)}日${n < 0 ? '早い' : '遅い'}`, osrc: '出典：気象庁 data.jma.go.jp/sakura/ を加工して作成<br>まとめ：四季の旅 いつ行く', f: d => `満開は${d}ごろの予想（日本気象株式会社）` }
};
const nm = (c, l) => l === 'zh' ? c.zh : l === 'ja' ? c.ja : c.en;
const card = {
  sakura(e, l) { const w = W[l], d = dayf(l); return shell(l, PINK, 'sakura-band.webp', '50% 45%', `<h1>${w.t(e)}</h1><div class=s>${w.s(e)}</div><table><tr>${w.h.map(x => `<th>${x}`).join('')}</tr>${pick(e).map(c => `<tr><td>${nm(c, l)}<td>${d(c.bloom)}<td class=f>${d(c.full)}<td class=d>${w.vs(c.bloom_vs_normal)}</tr>`).join('')}</table><div class=src>${w.src}</div>`); },
  obs(e, l, fc) { const w = W[l], d = dayf(l); return shell(l, PINK, 'sakura-band.webp', '50% 45%', `<h1>${w.ot(e)}</h1><div class=s>${w.os}</div><div class=big><b>${d(e.date)}</b><p>${e.vs_normal === null ? '' : w.ov(e.vs_normal)}${e.what === 'bloom' && fc && fc.full > e.date ? '<br>' + w.f(d(fc.full)) : ''}</p></div><div class=src>${w.osrc}</div>`); },
  snow(e, l) { const t = e.terms[0].snow; return shell(l, BLUE, 'snow-band.webp', '50% 50%', `<h1>日本未來${months(e) === 1 ? '一' : '三'}個月 雪多不多</h1><div class=s>氣象廳 ${md(e.date)} 發表　預報期間 ${md(e.period_start)} 到 ${md(periodEnd(e))}</div><div style="flex:1;display:flex;flex-direction:column;justify-content:center">${REG.filter(r => t[r[0]]).map(([k, , z, n]) => `<div class=row><b>${z}</b><span>${n}</span><div class=bar>${['偏少', '平年', '偏多'].map((x, i) => `<i style="flex:${t[k][i]}">${x} ${t[k][i]}%</i>`).join('')}</div></div>`).join('')}</div><div class=src>資料：気象庁「季節予報」加工製作，降雪量和平年比的機率　整理：四季旅遊哪天去</div>`); }
};
async function draw(jobs) {
  if (!jobs.length) return;
  const { chromium } = require('playwright-core');
  const b = await chromium.launch(process.env.CHROME ? { executablePath: process.env.CHROME } : { channel: 'chrome' });
  try {
    const p = await b.newPage({ viewport: { width: 1080, height: 1350 }, deviceScaleFactor: 1.5 });
    for (const j of jobs) {
      const h = path.join(os.tmpdir(), 'card.html'); fs.writeFileSync(h, j.html); await p.goto('file://' + h); await p.evaluate(() => document.fonts.ready);
      const s = await p.evaluate(() => [document.body.scrollWidth, document.body.scrollHeight]);
      if (s[0] > 1080 || s[1] > 1350) throw new Error('圖超出版面 ' + j.out + ' ' + s);
      fs.mkdirSync(path.dirname(j.out), { recursive: true }); await p.screenshot({ path: j.out, type: 'jpeg', quality: 92 });
    }
  } finally { await b.close(); }
}
/** 發表單位的地圖：用他們自己的網址、原檔不加工。抓不到就少放這一張 */
async function officialMap(e, l) {
  const dir = e.date.slice(2).replace(/-/g, ''), base = `https://n-kishou.com/corp/news-contents/sakura/images/${dir}/map`;
  for (const u of (l === 'en' ? [base + '_en.png', base + '.png'] : [base + '.png'])) {
    try { const r = await fetch(u, { method: 'HEAD', signal: AbortSignal.timeout(15000) }); if (r.ok && /image/.test(r.headers.get('content-type') || '')) return u; } catch (x) { /* 換下一個 */ }
  }
  console.log('官方地圖抓不到，這次不放：', base); return '';
}

/* ---------- 主流程 ---------- */
async function main() {
  const feed = JSON.parse(fs.readFileSync(path.join(ROOT, 'data/auto/feed.json'), 'utf8')).events, outF = path.join(ROOT, 'data/auto/posts.json');
  const old = fs.existsSync(outF) ? JSON.parse(fs.readFileSync(outF, 'utf8')).posts : [];
  const lastFc = feed.filter(e => e.kind === 'sakura_forecast' && e.use === 'numbers').sort((a, b) => a.date < b.date ? 1 : -1)[0];
  const live = feed.filter(e => !CFG.hold.includes(e.id) && e.use === 'numbers').map(e => ({ e, until: CFG.allow[e.id] || addDays(e.date, 3) })).filter(x => TODAY <= x.until && TODAY >= x.e.date);
  const jobs = [], posts = [], mapCache = {};
  // 某個帳號的文案有問題就只跳過那個帳號，其他帳號照發；最後讓工作顯示失敗，才會有人知道
  const add = (e, until, k, name, main, com, prod, images, tag) => {
    try { add1(e, until, k, name, main, com, prod, images, tag); } catch (x) { console.error(x.message); process.exitCode = 2; }
  };
  const add1 = (e, until, k, name, main, com, prod, images, tag) => {
    const x = CFG.accounts[k].x;
    if (x ? xLen(main) > 280 || xLen(com) > 280 : main.length > 500 || com.length > 500) throw new Error(`字數超過 ${k} ${e.id} ${x ? xLen(main) + '/' + xLen(com) : main.length + '/' + com.length}`);
    if (/undefined|null|NaN/.test(main + com)) throw new Error('文案有空值 ' + k + ' ' + e.id);
    posts.push({ id: e.id, acct: k, until, name, main, comment: com, url: prod ? prod.raw : '', images: images.filter(Boolean), tag });
  };
  const img = (e, l, html) => { const f = `data/posts/${e.id}/${l}.jpg`; if (!fs.existsSync(path.join(ROOT, f)) || ARG.includes('--force')) if (!jobs.some(j => j.out === path.join(ROOT, f))) jobs.push({ out: path.join(ROOT, f), html }); return RAW + f; };
  const site = f => RAW + 'pipeline/posts/assets/' + f + '.jpg', TAG = { zh: '日本賞櫻', en: 'Japan Travel', ja: '桜' };
  // 觀測：一天最多 2 則，照城市順序；已經排進去的照留
  const obsAll = live.filter(x => x.e.kind === 'sakura_observed' && CFG.obs_cities.includes(x.e.city.ja)).sort((a, b) => a.e.date.localeCompare(b.e.date) || CFG.obs_cities.indexOf(a.e.city.ja) - CFG.obs_cities.indexOf(b.e.city.ja));
  const per = {}, obs = obsAll.filter(x => { const had = old.some(p => p.id === x.e.id); if (had || (per[x.e.date] || 0) < 2) { per[x.e.date] = (per[x.e.date] || 0) + 1; return true; } return false; });
  for (const { e, until } of live) {
    if (e.kind === 'sakura_forecast') {
      for (const k of Object.keys(CFG.accounts)) {
        const a = CFG.accounts[k], l = a.lang, p = product('sakura', k);
        if (!(l in mapCache)) mapCache[l] = await officialMap(e, l);
        const full = SAKURA[l](e, a), text = !a.x && full.length > 500 ? SAKURA[l](e, a, true) : full;
        add(e, until, k, `${e.year} 櫻花預測第 ${e.round} 回`, text, comment(k, e.pages[l], SITE_LINE[l], p), p, [img(e, l, card.sakura(e, l)), mapCache[l], site('site-sakura-' + l)], TAG[l]);
      }
    } else if (/^jma_outlook/.test(e.kind) && snowTop(e)) {
      for (const k of Object.keys(CFG.accounts).filter(x => CFG.accounts[x].lang === 'zh')) {      // 雪季頁只有中文版
        const p = product('snow', k);
        add(e, until, k, `氣象廳 ${months(e)} 個月降雪預報 ${md(e.date)}`, snowText(e, CFG.accounts[k]), comment(k, e.pages.zh, '查各雪場幾月去最好 現在積雪多少', p), p, [img(e, 'zh', card.snow(e, 'zh')), site('site-snow-zh')], '日本滑雪');
      }
    }
  }
  for (const { e, until } of obs) {
    const fc = lastFc && lastFc.year === e.year ? lastFc.cities.find(c => c.ja === e.city.ja) : null;
    for (const k of Object.keys(CFG.accounts)) {
      const a = CFG.accounts[k], l = a.lang, p = product('sakura', k, e.city.ja);
      add(e, until, k, `${e.city.zh} 櫻花${e.what === 'bloom' ? '開花' : '滿開'}`, OBS[l](e, a, fc), comment(k, e.pages[l], SITE_LINE[l], p), p, [img(e, l, card.obs(e, l, fc)), site('site-sakura-' + l)], TAG[l]);
    }
  }
  await draw(jobs);
  const txt = JSON.stringify({ note: '季節預測文的成品：各帳號的雲端發文程式每 5 分鐘讀這個檔，沒發過的就發。until 是最晚發到哪一天（日本時間）。', posts }, null, 1) + '\n';
  if (!fs.existsSync(outF) || fs.readFileSync(outF, 'utf8') !== txt) fs.writeFileSync(outF, txt);
  console.log('posts', posts.length, '新圖', jobs.length);
}
main().catch(e => { console.error(e); process.exit(1); });
