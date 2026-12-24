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
const months = e => /6m/.test(e.kind) ? 6 : /3m/.test(e.kind) ? 3 : 1;
const winter = e => months(e) === 6;      // 寒候期預報：看的是整個冬天（12 月到 2 月）
const periodEnd = e => { if (months(e) === 1) return addDays(e.period_start, 30); const d = new Date(e.period_start + 'T00:00:00Z'); d.setUTCMonth(d.getUTCMonth() + 3); d.setUTCDate(0); return d.toISOString().slice(0, 10); };
function snowText(e, a) {
  const t = snowTop(e), [lo, mid, hi] = t.p, more = hi >= lo;
  return lines([winter(e) ? `日本氣象廳 今年冬天降雪預報 ${md(e.date)} 發表` : `日本氣象廳 ${months(e)} 個月預報 ${md(e.date)} 發表`, '', winter(e) ? `${t.r[1]} 12 月到 2 月` : `${t.r[1]} ${md(e.period_start)} 到 ${md(periodEnd(e))}`,
    ...(more ? [`降雪偏多 ${hi}%`, `接近平年 ${mid}%`, `降雪偏少 ${lo}%`] : [`降雪偏少 ${lo}%`, `接近平年 ${mid}%`, `降雪偏多 ${hi}%`]), '',
    /期間の前半は[^。]*降雪量がかなり多くなる可能性/.test(e.headline || '') ? '前半段雪量可能比平年多很多' : null, '',
    ['想去滑雪還沒選日期的 用「四季旅遊哪天去」選雪場 馬上看哪幾天雪況最好 連結在留言', '雪票和機票還沒訂的 用「四季旅遊哪天去」選雪場和日期 先看往年雪況和現在積雪 連結在留言', '怕去了沒雪的 到「四季旅遊哪天去」點雪場 往年雪況 現在積雪 連假一次看完 連結在留言'][a.v], '',
    e.next ? `下一次 ${md(e.next)} 更新` : null, [t.r === REG[0] ? '有人這段時間要去北海道嗎？' : '有人這段時間要去日本看雪嗎？', '今年冬天你們要去哪裡看雪？', '今年滑雪打算去哪個雪場？'][a.v]]);
}

/* ---------- 楓葉銀杏（日本気象株式会社）、名所預測（Weathernews）、韓國山林廳：同一個版型 ---------- */
const CTA = {
  koyo: { zh: ['還沒決定哪天出發的 用「四季旅遊哪天去」選城市和日期 馬上看遇到楓葉正紅的機會 連假和機票也一起比 連結在留言', '機票還沒訂的先別急 用「四季旅遊哪天去」選好日期 就知道近 30 年有幾年遇到楓葉正紅 連假和機票也看得到 連結在留言', '想賞楓又怕撲空 到「四季旅遊哪天去」點城市選日期 楓紅機會 連假 機票一次看完 連結在留言'],
    en: ['No dates yet? "Go in Season" shows how often your dates caught peak color, plus holidays. Link in the replies', 'Before booking, check your dates in "Go in Season": how many of the last 30 years hit peak color. Link in the replies'],
    ja: 'まだ日程を決めていない人は「四季の旅 いつ行く」で都市と日付を選んでみてください 過去30年で何回見頃に当たったか 連休と重なるかがすぐわかります リンクは返信に', x: '行く日が見頃に当たりそうか「四季の旅 いつ行く」で見られます リンクは返信に' },
  sakura: { zh: ['還沒決定哪天出發的 用「四季旅遊哪天去」選城市和日期 馬上看遇到盛開的機會 連假和機票也一起比 連結在留言', '機票還沒訂的先別急 用「四季旅遊哪天去」選好日期 就知道近 30 年有幾年遇到盛開 連假和機票也看得到 連結在留言', '想賞櫻又怕撲空 到「四季旅遊哪天去」點城市選日期 盛開機會 連假 機票一次看完 連結在留言'],
    en: ['No dates yet? "Go in Season" shows how often your dates caught full bloom, plus holidays. Link in the replies', 'Before booking, check your dates in "Go in Season": how many of the last 30 years hit full bloom. Link in the replies'],
    ja: 'まだ日程を決めていない人は「四季の旅 いつ行く」で都市と日付を選んでみてください 過去30年で何回満開に当たったか 連休と重なるかがすぐわかります リンクは返信に', x: '行く日が満開に当たりそうか「四季の旅 いつ行く」で見られます リンクは返信に' }
};
const cta = (t, a) => a.x ? CTA[t].x : a.lang === 'ja' ? CTA[t].ja : CTA[t][a.lang][a.v];
const ASK = {
  koyo: { zh: ['你們今年想去哪一站賞楓？', '今年秋天你會選京都還是東京？', '有人已經訂好賞楓的機票了嗎？'], en: ['Which city would you pick?', 'Kyoto or Tokyo this fall?'], ja: '今年の紅葉はどこに行きますか？' },
  sakura: { zh: ['這幾個地方你們最想去哪一個？', '賞櫻你會選東京還是京都？', '有人已經訂好賞櫻的機票了嗎？'], en: ['Which one is on your list?', 'Tokyo or Kyoto for blossoms?'], ja: 'どこの桜を見に行きますか？' },
  krkoyo: { zh: ['今年秋天有人要去韓國賞楓嗎？', '韓國賞楓你會選山上還是市區？', '有人訂好秋天去韓國的機票了嗎？'], en: ['Anyone hiking in Korea this fall?', 'Mountains or Seoul for fall color?'], ja: '韓国の紅葉 どこで見たいですか？' },
  krsakura: { zh: ['今年春天有人要去韓國賞櫻嗎？', '韓國賞櫻你會選首爾還是釜山？', '有人訂好春天去韓國的機票了嗎？'], en: ['Seoul or Busan for blossoms?', 'Anyone heading to Korea this spring?'], ja: '韓国の桜 見に行きますか？' }
};
const ask = (t, a) => a.x ? null : a.lang === 'ja' ? ASK[t].ja : ASK[t][a.lang][a.v];
const KPICK = ['札幌', '東京', '京都', '大阪', '福岡'];
const kpick = e => KPICK.map(j => e.cities.find(c => c.ja === j)).filter(c => c && c.maple && c.ginkgo).sort((a, b) => a.maple < b.maple ? -1 : a.maple > b.maple ? 1 : 0);
/** 和平年比：[早的個數, 晚的個數, 文中差最多的城市] */
const vsN = (all, L, k) => [all.filter(c => c[k] < 0).length, all.filter(c => c[k] > 0).length, L.filter(c => c[k] !== null).sort((x, y) => Math.abs(y[k]) - Math.abs(x[k]))[0]];
const mv2 = (L, k) => L.filter(c => c[k] !== null && Math.abs(c[k]) >= 2).sort((x, y) => Math.abs(y[k]) - Math.abs(x[k])).slice(0, 2);
const PUB_EN = { '日本気象株式会社': 'Japan Meteorological Corporation' };
function koyoText(e, a, short) {
  const l = a.lang, L = kpick(e), T = e.cities.length, [n, m, far] = vsN(e.cities, L, 'maple_vs_normal'), k = 'maple_vs_normal', mv = mv2(L, 'maple_vs_prev'), v = 'maple_vs_prev';
  if (l === 'zh') return lines([`${e.year} ${e.publisher} 楓葉銀杏預測 第 ${e.round} 回`, '', '最佳觀賞日', ...L.map(c => `${c.zh} 楓葉 ${md(c.maple)} 銀杏 ${md(c.ginkgo)}`), '',
    mv.length ? '楓葉和上一回比 ' + mv.map(c => `${c.zh}${c[v] < 0 ? '早' : '晚'} ${Math.abs(c[v])} 天`).join(' ') : null,
    `${T} 個城市有 ${Math.max(n, m)} 個楓葉比平年${m > n ? '晚' : '早'}` + (Math.abs(far[k]) >= 2 ? ` ${far.zh}${far[k] < 0 ? '早' : '晚'} ${Math.abs(far[k])} 天` : ''), '',
    cta('koyo', a), '', `${e.publisher} ${md(e.date)} 第 ${e.round} 回預測` + (e.next ? ` 下一次 ${md(e.next)} 更新` : e.last ? ' 今年最後一回' : ''), ask('koyo', a)]);
  if (l === 'en') return lines([`Japan's ${e.year} autumn leaves forecast, round ${e.round}`, '', 'Best viewing dates' + (short ? ' (maple / ginkgo)' : ''), ...L.map(c => short ? `${c.en}: ${mde(c.maple)} / ${mde(c.ginkgo)}` : `${c.en}: maple ${mde(c.maple)}, ginkgo ${mde(c.ginkgo)}`), '',
    mv.length ? 'Maple since last round: ' + mv.map(c => `${c.en} ${Math.abs(c[v])} days ${c[v] < 0 ? 'earlier' : 'later'}`).join(', ') : null,
    `${Math.max(n, m)} of ${T} cities are ${m > n ? 'later' : 'earlier'} than average` + (!short && Math.abs(far[k]) >= 2 ? `, ${far.en} by ${Math.abs(far[k])} days` : ''), '',
    short ? 'See how often your dates caught peak color on "Go in Season". Link in the replies' : cta('koyo', a), '', `${PUB_EN[e.publisher]}, ${mde(e.date)}` + (e.next ? `. Next update ${mde(e.next)}` : e.last ? '. Last round of the season' : ''), ask('koyo', a)]);
  const sum = `${T}都市のうち${Math.max(n, m)}都市が平年より${m > n ? '遅め' : '早め'}`;
  if (a.x) return lines([`${e.year}年 紅葉の見頃予想 第${e.round}回`, '', 'もみじ／いちょう', ...L.map(c => `${c.ja} ${md(c.maple)}／${md(c.ginkgo)}`), '', sum, '', cta('koyo', a), '', `${e.publisher} ${md(e.date)}発表` + (e.next ? ` 次回${md(e.next)}` : '')]);
  return lines([`${e.year}年 紅葉・黄葉の見頃予想 第${e.round}回（${e.publisher}）`, '', ...L.map(c => `${c.ja} もみじ${md(c.maple)} いちょう${md(c.ginkgo)}`), '',
    mv.length ? 'もみじは前回と比べて ' + mv.map(c => `${c.ja}が${Math.abs(c[v])}日${c[v] < 0 ? '早く' : '遅く'}`).join(' ') : null, sum + (Math.abs(far[k]) >= 2 ? ` ${far.ja}は${Math.abs(far[k])}日${far[k] < 0 ? '早い' : '遅い'}予想` : ''), '',
    cta('koyo', a), '', `${e.publisher} ${md(e.date)}発表` + (e.next ? ` 次回は${md(e.next)}` : e.last ? ' 今シーズン最後の予想' : ''), ask('koyo', a)]);
}
/** Weathernews 的名所：英文版只寫有英文名的 */
const spotsOf = (e, l) => e.spots.filter(s => l !== 'en' || s.en).slice(0, 6);
const sn = (s, l) => l === 'zh' ? s.zh || s.ja : l === 'en' ? s.en : s.ja;
const isK = e => /^koyo/.test(e.kind);
function spotText(e, a) {
  const l = a.lang, k = isK(e), th = k ? 'koyo' : 'sakura', L = spotsOf(e, l), mv = mv2(L, 'vs_prev'), v = 'vs_prev';
  if (l === 'zh') return lines([k ? `${e.year} Weathernews 楓葉預測` : `${e.year} Weathernews 櫻花預測 第 ${e.round} 回`, '', ...L.map(s => `${sn(s, l)} ${md(s.day)} ${k ? '開始進入最佳觀賞期' : '開花'}`), '',
    mv.length ? '和上一回比 ' + mv.map(s => `${sn(s, l)}${s[v] < 0 ? '早' : '晚'} ${Math.abs(s[v])} 天`).join(' ') : null, '', cta(th, a), '', `Weathernews ${md(e.date)} 發表` + (e.next ? ` 下一次 ${md(e.next)} 更新` : ''), ask(th, a)]);
  if (l === 'en') return lines([k ? `Japan's ${e.year} autumn leaves forecast by Weathernews` : `Japan's ${e.year} cherry blossom forecast by Weathernews, round ${e.round}`, '', ...L.map(s => `${s.en}: ${k ? 'peak color from' : 'first bloom'} ${mde(s.day)}`), '',
    mv.length ? 'Since last round: ' + mv.map(s => `${s.en} ${Math.abs(s[v])} days ${s[v] < 0 ? 'earlier' : 'later'}`).join(', ') : null, '', cta(th, a), '', `Weathernews, ${mde(e.date)}` + (e.next ? `. Next update ${mde(e.next)}` : ''), ask(th, a)]);
  return lines([k ? `${e.year}年 紅葉の見頃予想（ウェザーニュース）` : `${e.year}年 桜の開花予想 第${e.round}回（ウェザーニュース）`, '', ...L.map(s => `${s.ja} ${md(s.day)}${k ? '頃から見頃' : '開花'}`), '',
    mv.length && !a.x ? '前回と比べて ' + mv.map(s => `${s.ja}は${Math.abs(s[v])}日${s[v] < 0 ? '早く' : '遅く'}`).join(' ') : null, '', cta(th, a), '', `${md(e.date)}発表` + (e.next ? ` 次回は${md(e.next)}` : ''), ask(th, a)]);
}
const doy = s => Math.round((Date.parse(s) - Date.parse(s.slice(0, 4) + '-01-01')) / 864e5) - (s.slice(5) > '02-29' && +s.slice(0, 4) % 4 === 0 ? 1 : 0);
/** 和去年實際比差幾天（照月日算） */
const vsLy = f => f && f.last_year ? doy(f.full) - doy(f.last_year) : null;
function krSakuraText(e, a) {
  const l = a.lang, s = e.flowers.sakura, z = e.flowers.azalea, d = vsLy(s), D = Math.abs(d);
  if (l === 'zh') return lines([`${e.year} 韓國山林廳 櫻花預測`, '', '全國平均滿開日', `櫻花 ${md(s.full)}`, z ? `杜鵑 ${md(z.full)}` : null, '', d === null ? null : d ? `櫻花比去年實際${d < 0 ? '早' : '晚'} ${D} 天` : '櫻花和去年實際同一天', '南部和濟州通常先開 首爾比較晚', '', cta('sakura', a), '', `韓國山林廳 ${md(e.date)} 發表`, ask('krsakura', a)]);
  if (l === 'en') return lines([`Korea's ${e.year} cherry blossom forecast`, '', `Full bloom, national average: ${mde(s.full)}`, z ? `Azaleas: ${mde(z.full)}` : null, '', d === null ? null : d ? `Cherry blossoms ${D} day${D > 1 ? 's' : ''} ${d < 0 ? 'earlier' : 'later'} than last year` : 'Same day as last year', 'Jeju and the south usually bloom first, Seoul later', '', cta('sakura', a), '', `Korea Forest Service, ${mde(e.date)}`, ask('krsakura', a)]);
  return lines([`${e.year}年 韓国の桜 満開予想（韓国山林庁）`, '', `桜 ${md(s.full)}（全国平均）`, z ? `ツツジ ${md(z.full)}` : null, '', d === null ? null : d ? `桜は昨年の実績より${D}日${d < 0 ? '早い' : '遅い'}` : '桜は昨年の実績と同じ日', a.x ? null : '済州島や南部から咲き始め ソウルは遅めです', '', cta('sakura', a), '', `${md(e.date)}発表`, ask('krsakura', a)]);
}
const mt = (s, l) => l === 'zh' ? s.zh || s.ko : l === 'en' ? s.en : s.ja || s.ko;
const mts = (e, l) => e.spots.filter(s => l === 'en' ? s.en : l === 'ja' ? s.ja : s.zh).slice(0, 6);
function krKoyoText(e, a) {
  const l = a.lang, L = mts(e, l), v = e.average;
  if (l === 'zh') return lines([`${e.year} 韓國山林廳 楓葉預測`, '', '各山最佳觀賞日', ...L.map(s => `${mt(s, l)} ${md(s.day)}`), '', `全國平均 楓葉 ${md(v.maple)}` + (v.ginkgo ? ` 銀杏 ${md(v.ginkgo)}` : ''), '', cta('koyo', a), '', `韓國山林廳 ${md(e.date)} 發表`, ask('krkoyo', a)]);
  if (l === 'en') return lines([`Korea's ${e.year} autumn leaves forecast`, '', 'Peak color', ...L.map(s => `${s.en}: ${mde(s.day)}`), '', `National average: maple ${mde(v.maple)}` + (v.ginkgo ? `, ginkgo ${mde(v.ginkgo)}` : ''), '', cta('koyo', a), '', `Korea Forest Service, ${mde(e.date)}`, ask('krkoyo', a)]);
  return lines([`${e.year}年 韓国の紅葉 見頃予想（韓国山林庁）`, '', ...L.map(s => `${s.ja} ${md(s.day)}`), '', `全国平均 もみじ${md(v.maple)}` + (v.ginkgo ? ` いちょう${md(v.ginkgo)}` : ''), '', cta('koyo', a), '', `${md(e.date)}発表`, ask('krkoyo', a)]);
}
/* ---------- 日本気象協会（tenki.jp）：櫻花是新聞稿點名的城市，楓葉只有三個大區和平年比 ---------- */
const JPICK = ['東京', '京都', '大阪', '福岡', '札幌', '名古屋', '仙台', '広島', '青森', '金沢', '高知'];
const jday = c => c.bloom && !c.bloom_done ? c.bloom : c.full || c.bloom;
const jpick = e => [...JPICK.map(j => e.cities.find(c => c.ja === j)), ...e.cities.filter(c => !JPICK.includes(c.ja))].filter(c => c && c.en).slice(0, 6).sort((a, b) => jday(a) < jday(b) ? -1 : jday(a) > jday(b) ? 1 : 0);
/** 還沒發生、算得上預測的城市數 */
const ahead = e => jpick(e).filter(c => (c.bloom && !c.bloom_done) || (c.full && !c.full_done)).length;
function jwaText(e, a, short) {
  const l = a.lang, L = jpick(e), mv = mv2(L.filter(c => !c.bloom_done), 'bloom_vs_prev'), v = 'bloom_vs_prev';
  if (l === 'zh') return lines([`${e.year} ${e.publisher} 櫻花預測 第 ${e.round} 回`, '', ...L.map(c => [c.zh, c.bloom && `${md(c.bloom)} ${c.bloom_done ? '已開花' : '開花'}`, c.full && `${md(c.full)} ${c.full_done ? '已滿開' : '滿開'}`].filter(Boolean).join(' ')), '',
    mv.length ? '開花和上一回比 ' + mv.map(c => `${c.zh}${c[v] < 0 ? '早' : '晚'} ${Math.abs(c[v])} 天`).join(' ') : null, '', cta('sakura', a), '', `${e.publisher}（tenki.jp）${md(e.date)} 發表` + (e.next ? ` 下一次 ${md(e.next)} 更新` : ''), ask('sakura', a)]);
  if (l === 'en') return lines([`Japan's ${e.year} cherry blossom forecast by tenki.jp, round ${e.round}`, '', ...L.map(c => `${c.en}: ` + [c.bloom && `${c.bloom_done ? 'opened' : 'first bloom'} ${mde(c.bloom)}`, c.full && `${c.full_done ? 'reached full bloom' : 'full bloom'} ${mde(c.full)}`].filter(Boolean).join(', ')), '',
    mv.length && !short ? 'Since last round: ' + mv.map(c => `${c.en} ${Math.abs(c[v])} day${Math.abs(c[v]) > 1 ? 's' : ''} ${c[v] < 0 ? 'earlier' : 'later'}`).join(', ') : null, '', short ? 'See how often your dates caught full bloom on "Go in Season". Link in the replies' : cta('sakura', a), '', `Japan Weather Association, ${mde(e.date)}` + (e.next ? `. Next update ${mde(e.next)}` : ''), ask('sakura', a)]);
  return lines([a.x ? `${e.year}年 桜の開花予想 第${e.round}回` : `${e.year}年 桜の開花予想 第${e.round}回（${e.publisher}）`, '', ...L.map(c => [c.ja, c.bloom && `${md(c.bloom)}開花${c.bloom_done ? '済み' : ''}`, c.full && `${md(c.full)}満開${c.full_done ? '済み' : ''}`].filter(Boolean).join(' ')), '',
    mv.length && !a.x ? '開花は前回と比べて ' + mv.map(c => `${c.ja}が${Math.abs(c[v])}日${c[v] < 0 ? '早く' : '遅く'}`).join(' ') : null, '', cta('sakura', a), '', `${e.publisher} ${md(e.date)}発表` + (e.next ? ` 次回は${md(e.next)}` : ''), ask('sakura', a)]);
}
const RG = { 北日本: { zh: '北海道 東北', en: 'Hokkaido, Tohoku', ja: '北海道・東北' }, 東日本: { zh: '關東 北陸 東海', en: 'Kanto, Hokuriku, Tokai', ja: '関東甲信・北陸・東海' }, 西日本: { zh: '關西 中國 四國 九州', en: 'Kansai, Chugoku, Shikoku, Kyushu', ja: '近畿・中国・四国・九州' } };
const TREND = { zh: { e: '比平年早', n: '和平年差不多', l: '比平年晚', en: '和平年差不多或比較早', nl: '和平年差不多或比較晚' }, en: { e: 'earlier than average', n: 'about average', l: 'later than average', en: 'average or earlier', nl: 'average or later' }, ja: { e: '平年より早い', n: '平年並み', l: '平年より遅い', en: '平年並みか早い', nl: '平年並みか遅い' } };
const tr = (r, l) => (r.many ? { zh: '多數地方', en: 'mostly ', ja: '' }[l] : '') + TREND[l][r.trend] + (r.many && l === 'ja' ? '所が多い' : '');
function trendText(e, a) {
  const l = a.lang, no = e.named ? { zh: ` 第 ${e.round} 回`, en: `, round ${e.round}`, ja: ` 第${e.round}回` }[l] : '', R = e.regions.map(r => [RG[r.ja][l], tr(r, l)]);
  if (l === 'zh') return lines([`${e.year} ${e.publisher} 楓葉預測${no}`, '', '最佳觀賞期', ...R.map(r => `${r[0]}　${r[1]}`), '', cta('koyo', a), '', `${e.publisher}（tenki.jp）${md(e.date)} 發表`, ask('koyo', a)]);
  if (l === 'en') return lines([`Japan's ${e.year} autumn leaves forecast by tenki.jp${no}`, '', 'When peak color comes', ...R.map(r => `${r[0]}: ${r[1]}`), '', cta('koyo', a), '', `Japan Weather Association, ${mde(e.date)}`, ask('koyo', a)]);
  return lines([`${e.year}年 紅葉の見頃予想${no}` + (a.x ? '' : `（${e.publisher}）`), '', ...R.map(r => a.x ? `${r[0]} ${r[1]}` : `${r[0]}　${r[1]}`), '', cta('koyo', a), '', `${e.publisher} ${md(e.date)}発表`, ask('koyo', a)]);
}
const KLINE = { zh: '查你的日期會不會遇到楓葉正紅 撞不撞連假 機票哪天便宜', en: 'Check your dates: peak color record, holidays, flights', ja: '行く日が見頃に当たるかチェック' };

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
const RED = '--bg:#fff8f3;--ink:#2a1a12;--sub:#7b5c4b;--line:#f0dccf;--ac:#c03c10';
/** 通用的表格卡：T＝{標題, 副標, 欄名, 列, 出處} */
const table = (l, vars, photo, pos, T) => shell(l, vars, photo, pos, `<h1${T.fs ? ` style="font-size:${T.fs}px"` : ''}>${T.t}</h1><div class=s>${T.s}</div><table><tr>${T.h.map(x => `<th${T.h.length === 2 || T.d === undefined ? ' style="text-align:left"' : ''}>${x}`).join('')}</tr>${T.r.map(c => `<tr>${c.map((x, i) => `<td${i === T.f ? ' class=f' : i === T.d ? ' class=d' : ''}>${x}`).join('')}</tr>`).join('')}</table><div class=src>${T.src}</div>`);
const BY = { zh: '整理：四季旅遊哪天去', en: 'Chart: Go in Season', ja: 'まとめ：四季の旅 いつ行く' };
const REL = { zh: (e, r) => `${r ? `第 ${e.round} 回 ` : ''}${md(e.date)} 發表${e.next ? `　下一次 ${md(e.next)} 更新` : ''}`, en: (e, r) => `${r ? `Round ${e.round}, r` : 'R'}eleased ${mde(e.date)}${e.next ? `. Next update ${mde(e.next)}` : ''}`, ja: (e, r) => `${r ? `第${e.round}回 ` : ''}${md(e.date)}発表${e.next ? `　次回は${md(e.next)}` : ''}` };
const nm = (c, l) => l === 'zh' ? c.zh : l === 'ja' ? c.ja : c.en;
const card = {
  sakura(e, l) { const w = W[l], d = dayf(l); return shell(l, PINK, 'sakura-band.webp', '50% 45%', `<h1>${w.t(e)}</h1><div class=s>${w.s(e)}</div><table><tr>${w.h.map(x => `<th>${x}`).join('')}</tr>${pick(e).map(c => `<tr><td>${nm(c, l)}<td>${d(c.bloom)}<td class=f>${d(c.full)}<td class=d>${w.vs(c.bloom_vs_normal)}</tr>`).join('')}</table><div class=src>${w.src}</div>`); },
  obs(e, l, fc) { const w = W[l], d = dayf(l); return shell(l, PINK, 'sakura-band.webp', '50% 45%', `<h1>${w.ot(e)}</h1><div class=s>${w.os}</div><div class=big><b>${d(e.date)}</b><p>${e.vs_normal === null ? '' : w.ov(e.vs_normal)}${e.what === 'bloom' && fc && fc.full > e.date ? '<br>' + w.f(d(fc.full)) : ''}</p></div><div class=src>${w.osrc}</div>`); },
  snow(e, l) { const t = e.terms[0].snow; return shell(l, BLUE, 'snow-band.webp', '50% 50%', `<h1>${winter(e) ? '日本今年冬天' : `日本未來${months(e) === 1 ? '一' : '三'}個月`} 雪多不多</h1><div class=s>氣象廳 ${md(e.date)} 發表　預報期間 ${winter(e) ? '12 月到 2 月' : `${md(e.period_start)} 到 ${md(periodEnd(e))}`}</div><div style="flex:1;display:flex;flex-direction:column;justify-content:center">${REG.filter(r => t[r[0]]).map(([k, , z, n]) => `<div class=row><b>${z}</b><span>${n}</span><div class=bar>${['偏少', '平年', '偏多'].map((x, i) => `<i style="flex:${t[k][i]}">${x} ${t[k][i]}%</i>`).join('')}</div></div>`).join('')}</div><div class=src>資料：気象庁「季節予報」加工製作，降雪量和平年比的機率　整理：四季旅遊哪天去</div>`); }
};
Object.assign(card, {
  koyo(e, l) { const d = dayf(l); return table(l, RED, 'koyo-band.webp', '50% 50%', { t: { zh: `${e.year} 日本楓葉預測`, en: `Japan autumn leaves ${e.year}`, ja: `${e.year}年 紅葉の見頃予想` }[l], s: REL[l](e, true),
    h: { zh: ['城市', '楓葉', '銀杏', '楓葉和平年比'], en: ['City', 'Maple', 'Ginkgo', 'Maple vs average'], ja: ['都市', 'もみじ', 'いちょう', 'もみじの平年差'] }[l], f: 1, d: 3, r: kpick(e).map(c => [nm(c, l), d(c.maple), d(c.ginkgo), c.maple_vs_normal === null ? '' : W[l].vs(c.maple_vs_normal)]),
    src: (l === 'en' ? 'Forecast: Japan Meteorological Corporation (日本気象株式会社)' : `${l === 'ja' ? '予想' : '資料'}：日本気象株式会社`) + (l === 'en' ? '<br>n-kishou.com/corp/news-contents/autumn/　' : ' n-kishou.com/corp/news-contents/autumn/<br>') + BY[l] }); },
  spot(e, l) { const d = dayf(l), k = isK(e), L = spotsOf(e, l), ch = L.some(s => s.vs_prev !== null); return table(l, k ? RED : PINK, k ? 'koyo-band.webp' : 'sakura-band.webp', '50% 45%', {
    t: { zh: `${e.year} ${k ? '楓葉' : '櫻花'}名所預測`, en: k ? 'When autumn leaves peak' : 'When cherry blossoms open', ja: k ? `${e.year}年 紅葉名所の見頃予想` : `${e.year}年 桜名所の開花予想` }[l], s: 'Weathernews　' + REL[l](e, !k),
    h: { zh: ['名所', k ? '開始進入最佳觀賞期' : '開花'], en: ['Spot', k ? 'Peak color from' : 'First bloom'], ja: ['名所', k ? '見頃の始まり' : '開花'] }[l].concat(ch ? { zh: '和上一回比', en: 'vs last round', ja: '前回との差' }[l] : []), f: 1, d: 2,
    r: L.map(s => [sn(s, l), d(s.day)].concat(ch ? s.vs_prev === null ? '' : s.vs_prev === 0 ? { zh: '一樣', en: 'same', ja: '変わらず' }[l] : W[l].vs(s.vs_prev) : [])), src: { zh: '資料：', en: 'Forecast: ', ja: '予想：' }[l] + `Weathernews ${e.source.replace(/^https:\/\/|\/$/g, '')}<br>` + BY[l] }); },
  jwa(e, l) { const d = dayf(l), L = jpick(e), f = L.some(c => c.full), dn = { zh: '（已開）', en: ' (done)', ja: '（済）' }[l], x = (v, o) => v ? d(v) + (o ? `<small style="font-size:26px;font-weight:700">${dn}</small>` : '') : '<span style="color:var(--line)">—</span>'; return table(l, PINK, 'sakura-band.webp', '50% 45%', { t: W[l].t(e), s: REL[l](e, true),
    h: { zh: ['城市', '開花', '滿開'], en: ['City', 'First bloom', 'Full bloom'], ja: ['都市', '開花', '満開'] }[l].slice(0, f ? 3 : 2), f: 1, r: L.map(c => [nm(c, l), x(c.bloom, c.bloom_done), x(c.full, c.full_done)].slice(0, f ? 3 : 2)),
    src: { zh: '資料：日本気象協会（tenki.jp）', en: 'Forecast: Japan Weather Association (tenki.jp)', ja: '予想：日本気象協会（tenki.jp）' }[l] + ` ${e.source.replace(/^https:\/\/www\.|\/$/g, '')}<br>` + BY[l] }); },
  trend(e, l) { return table(l, RED, 'koyo-band.webp', '50% 50%', { t: { zh: `${e.year} 日本楓葉預測`, en: `Japan autumn leaves ${e.year}`, ja: `${e.year}年 紅葉の見頃予想` }[l], s: { zh: '最佳觀賞期和平年比　', en: 'Peak color vs an average year. ', ja: '見頃の平年との比較　' }[l] + REL[l](e, e.named),
    h: [], f: 1, r: e.regions.map(r => [`<div style="font-size:34px;color:var(--sub)">${RG[r.ja][l]}</div><div style="font-size:${l === 'zh' ? 56 : 50}px;color:var(--ac)">${tr(r, l).replace(/^m/, 'M')}</div>`]),
    src: { zh: '資料：日本気象協会（tenki.jp）', en: 'Forecast: Japan Weather Association (tenki.jp)', ja: '予想：日本気象協会（tenki.jp）' }[l] + ` ${e.source.replace(/^https:\/\/www\.|\/$/g, '')}<br>` + BY[l] }); },
  krsakura(e, l) { const d = dayf(l), F = [['sakura', { zh: '櫻花', en: 'Cherry blossom', ja: '桜' }], ['azalea', { zh: '杜鵑', en: 'Azalea', ja: 'ツツジ' }]].filter(x => e.flowers[x[0]]); return table(l, PINK, 'kr-sakura-band.webp', '50% 50%', {
    t: { zh: `${e.year} 韓國櫻花預測`, en: `Korea cherry blossoms ${e.year}`, ja: `${e.year}年 韓国の桜 満開予想` }[l], s: { zh: '全國平均滿開日　', en: 'Full bloom, national average. ', ja: '全国平均の満開日　' }[l] + REL[l](e, false),
    h: { zh: ['花', '滿開', '去年實際'], en: ['Flower', 'Full bloom', 'Last year'], ja: ['花', '満開', '昨年の実績'] }[l], f: 1, d: 2, r: F.map(([k, n]) => [n[l], d(e.flowers[k].full), e.flowers[k].last_year ? d(e.flowers[k].last_year) : '']),
    src: { zh: '資料：韓國山林廳', en: 'Forecast: Korea Forest Service', ja: '予想：韓国山林庁' }[l] + ' korea.kr<br>' + BY[l] }); },
  krkoyo(e, l) { const d = dayf(l), v = e.average; return table(l, RED, 'kr-koyo-band.webp', '50% 50%', { t: { zh: `${e.year} 韓國楓葉預測`, en: `Korea autumn leaves ${e.year}`, ja: `${e.year}年 韓国の紅葉 見頃予想` }[l], s: REL[l](e, false),
    h: { zh: ['地點', '最佳觀賞日'], en: ['Place', 'Peak color'], ja: ['場所', '見頃'] }[l], f: 1, r: mts(e, l).slice(0, 5).map(s => [mt(s, l), d(s.day)]).concat([[{ zh: '全國平均 楓葉', en: 'National average', ja: '全国平均 もみじ' }[l], d(v.maple)]]),
    src: { zh: '資料：韓國山林廳', en: 'Forecast: Korea Forest Service', ja: '予想：韓国山林庁' }[l] + ' korea.kr<br>' + BY[l] }); }
});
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
  const dir = e.date.slice(2).replace(/-/g, ''), k = e.kind === 'koyo_forecast', base = `https://n-kishou.com/corp/news-contents/${k ? 'autumn' : 'sakura'}/images/${dir}/` + (k ? `kaede${e.year}` : 'map');
  const [ja, en] = k ? [base + 'v.png', base + 'env.png'] : [base + '.png', base + '_en.png'];
  for (const u of (l === 'en' ? [en, ja] : [ja])) {
    try { const r = await fetch(u, { method: 'HEAD', signal: AbortSignal.timeout(15000) }); if (r.ok && /image/.test(r.headers.get('content-type') || '')) return u; } catch (x) { /* 換下一個 */ }
  }
  console.log('官方地圖抓不到，這次不放：', base); return '';
}

/* ---------- 其他預測的設定：什麼時候值得發、用哪個文案、圖、商品、網站截圖 ---------- */
const TK = { zh: '日本賞楓', en: 'Japan Travel', ja: '紅葉' }, TS = { zh: '日本賞櫻', en: 'Japan Travel', ja: '桜' }, TR = { zh: '韓國旅遊', en: 'Korea Travel', ja: '韓国旅行' };
const KINDS = {
  koyo_forecast: { ok: e => kpick(e).length >= 3, text: koyoText, card: 'koyo', site: 'koyo', product: 'koyo', koyo: true, map: true, tag: TK, name: e => `${e.year} 楓葉預測第 ${e.round} 回` },
  sakura_spot_forecast: { ok: e => spotsOf(e, 'en').length >= 3, text: spotText, card: 'spot', site: 'sakura', product: 'sakura', tag: TS, name: e => `${e.year} Weathernews 櫻花預測第 ${e.round} 回` },
  koyo_spot_forecast: { ok: e => spotsOf(e, 'en').length >= 2, text: spotText, card: 'spot', site: 'koyo', product: 'koyo', koyo: true, tag: TK, name: e => `${e.year} Weathernews 楓葉預測 ${md(e.date)}` },
  sakura_jwa_forecast: { ok: e => ahead(e) >= 2, text: jwaText, card: 'jwa', site: 'sakura', product: 'sakura', tag: TS, name: e => `${e.year} 日本気象協会 櫻花預測第 ${e.round} 回` },
  koyo_trend_forecast: { ok: e => e.regions.length === 3, text: trendText, card: 'trend', site: 'koyo', product: 'koyo', koyo: true, tag: TK, name: e => `${e.year} 日本気象協会 楓葉預測 ${md(e.date)}` },
  kr_sakura_forecast: { ok: e => e.flowers.sakura, text: krSakuraText, card: 'krsakura', site: 'kr-sakura', product: 'kr_sakura', tag: TR, name: e => `${e.year} 韓國櫻花預測` },
  kr_koyo_forecast: { ok: e => mts(e, 'en').length >= 3, text: krKoyoText, card: 'krkoyo', site: 'kr-koyo', product: 'kr_koyo', koyo: true, tag: TR, name: e => `${e.year} 韓國楓葉預測` }
};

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
        const mk = e.id + l; if (!(mk in mapCache)) mapCache[mk] = await officialMap(e, l);
        const full = SAKURA[l](e, a), text = !a.x && full.length > 500 ? SAKURA[l](e, a, true) : full;
        add(e, until, k, `${e.year} 櫻花預測第 ${e.round} 回`, text, comment(k, e.pages[l], SITE_LINE[l], p), p, [img(e, l, card.sakura(e, l)), mapCache[mk], site('site-sakura-' + l)], TAG[l]);
      }
    } else if (KINDS[e.kind] && KINDS[e.kind].ok(e)) {
      const K = KINDS[e.kind];
      for (const k of Object.keys(CFG.accounts)) {
        const a = CFG.accounts[k], l = a.lang, p = product(K.product, k), mk = e.id + l;
        if (K.map && !(mk in mapCache)) mapCache[mk] = await officialMap(e, l);
        const full = K.text(e, a), text = !a.x && full.length > 500 ? K.text(e, a, true) : full;
        add(e, until, k, K.name(e), text, comment(k, e.pages[l], (K.koyo ? KLINE : SITE_LINE)[l], p), p, [img(e, l, card[K.card](e, l)), K.map && mapCache[mk], site(`site-${K.site}-${l}`)], K.tag[l]);
      }
    } else if (/^jma_outlook/.test(e.kind) && snowTop(e)) {
      for (const k of Object.keys(CFG.accounts).filter(x => CFG.accounts[x].lang === 'zh')) {      // 雪季頁只有中文版
        const p = product('snow', k);
        add(e, until, k, `氣象廳${winter(e) ? '冬季' : ` ${months(e)} 個月`}降雪預報 ${md(e.date)}`, snowText(e, CFG.accounts[k]), comment(k, e.pages.zh, '查各雪場幾月去最好 現在積雪多少', p), p, [img(e, 'zh', card.snow(e, 'zh')), site('site-snow-zh')], '日本滑雪');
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
  if (ARG.includes('--print')) posts.forEach(p => console.log(`\n■ ${p.acct} ${p.id} ${CFG.accounts[p.acct].x ? xLen(p.main) : p.main.length}字 圖${p.images.length}\n${p.main}\n--\n${p.comment}`));
  console.log('posts', posts.length, '新圖', jobs.length);
}
main().catch(e => { console.error(e); process.exit(1); });
