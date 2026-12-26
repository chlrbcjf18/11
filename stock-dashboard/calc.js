// 지표·신호·점수 계산. 화면과 무관한 순수 함수만 둔다(브라우저와 Node 테스트가 함께 쓴다).
// 봉은 {t,o,h,l,c,v}. 모든 지표는 i번째 값에 i번째 봉까지만 사용한다(미래 데이터 배제).
(function (root) {
  const toBars = rows => rows.map(([t, o, h, l, c, v]) => ({ t, o, h, l, c, v }));
  const clamp = (x, a = 0, b = 100) => Math.min(b, Math.max(a, x));
  const last = a => a[a.length - 1];

  function sma(a, n) {
    const out = Array(a.length).fill(null);
    let s = 0;
    for (let i = 0; i < a.length; i++) {
      s += a[i];
      if (i >= n) s -= a[i - n];
      if (i >= n - 1) out[i] = s / n;
    }
    return out;
  }
  // 최근 n개 구간의 최대(최소). 값이 n개 미만이면 null
  function extreme(a, n, pick) {
    return a.map((_, i) => (i < n - 1 ? null : pick(...a.slice(i - n + 1, i + 1))));
  }
  function wilder(a, n, from) {
    const out = Array(a.length).fill(null);
    if (a.length < from + n) return out;
    let v = 0;
    for (let i = from; i < from + n; i++) v += a[i] / n;
    out[from + n - 1] = v;
    for (let i = from + n; i < a.length; i++) out[i] = v = (v * (n - 1) + a[i]) / n;
    return out;
  }
  function rsi(c, n = 14) {
    const d = c.map((x, i) => (i ? x - c[i - 1] : 0));
    const up = wilder(d.map(x => Math.max(x, 0)), n, 1), dn = wilder(d.map(x => Math.max(-x, 0)), n, 1);
    return c.map((_, i) => (up[i] == null ? null : up[i] + dn[i] === 0 ? 50 : (100 * up[i]) / (up[i] + dn[i])));
  }

  function indicators(bars) {
    const c = bars.map(b => b.c), h = bars.map(b => b.h), l = bars.map(b => b.l), v = bars.map(b => b.v);
    const n = bars.length, blank = () => Array(n).fill(null);
    const ma5 = sma(c, 5), ma20 = sma(c, 20), ma60 = sma(c, 60), ma100 = sma(c, 100), vol20 = sma(v, 20);
    const up = blank(), lo = blank(), pb = blank(), cci = blank();
    const tp = bars.map(b => (b.h + b.l + b.c) / 3), tpm = sma(tp, 20);
    for (let i = 19; i < n; i++) {
      let s = 0, md = 0;
      for (let j = i - 19; j <= i; j++) { s += (c[j] - ma20[i]) ** 2; md += Math.abs(tp[j] - tpm[i]); }
      const sd = Math.sqrt(s / 20);
      up[i] = ma20[i] + 2 * sd; lo[i] = ma20[i] - 2 * sd;
      pb[i] = sd ? (100 * (c[i] - lo[i])) / (up[i] - lo[i]) : 50;
      cci[i] = md ? (tp[i] - tpm[i]) / ((0.015 * md) / 20) : 0;
    }
    const h14 = extreme(h, 14, Math.max), l14 = extreme(l, 14, Math.min);
    const k = c.map((x, i) => (h14[i] == null ? null : h14[i] === l14[i] ? 50 : (100 * (x - l14[i])) / (h14[i] - l14[i])));
    const h20 = extreme(h, 20, Math.max), l20 = extreme(l, 20, Math.min);
    const tr = bars.map((b, i) => (i ? Math.max(b.h - b.l, Math.abs(b.h - c[i - 1]), Math.abs(b.l - c[i - 1])) : b.h - b.l));
    return { c, h, l, v, ma5, ma20, ma60, ma100, vol20, up, lo, pb, cci, k, h20, l20, h10: extreme(h, 10, Math.max), l10: extreme(l, 10, Math.min), h40: extreme(h, 40, Math.max), l40: extreme(l, 40, Math.min), rsi: rsi(c), atr: wilder(tr, 14, 0) };
  }

  // 원본 화면에 적힌 임계값. kr 의 RSI 30 은 일부 가려져 있어 추정값이다.
  const RULES = {
    panic: { pb: 2, k: 15, cci: -130, rsi: 28 },
    dip: { pb: 12, k: 22, cci: -100, rsi: 36 },
    kr: { pb: 2, k: 15, cci: -130, rsi: 30 },
    sell: { pb: 96, k: 88, cci: 140, rsi: 75 },
    buyCooldown: 20, sellCooldown: 10,
  };
  const KEYS = ["pb", "k", "cci", "rsi"];

  function buyRule(ind, i, market) {
    if (market === "kr") return "kr";
    return ind.ma100[i] != null && ind.c[i] >= ind.ma100[i] ? "dip" : "panic";
  }
  function checks(ind, i, rule) {
    const r = RULES[rule], sell = rule === "sell";
    return KEYS.map(key => ({ key, value: ind[key][i], limit: r[key], ok: ind[key][i] != null && (sell ? ind[key][i] >= r[key] : ind[key][i] <= r[key]) }));
  }
  const count = list => list.filter(x => x.ok).length;
  const rangePos = (ind, i) => (ind.h20[i] === ind.l20[i] ? 50 : (100 * (ind.c[i] - ind.l20[i])) / (ind.h20[i] - ind.l20[i]));

  // 전략별 i번째 봉의 매수·매도 조건. 역추세만 원본 규칙, 나머지 셋은 직접 정한 규칙이다.
  const STRATEGY = {
    reversal: {
      name: "역추세(찐공포)",
      buy(ind, i, m) {
        const r = buyRule(ind, i, m), n = count(checks(ind, i, r));
        const extremePanic = r !== "dip" && n >= 3 && ind.rsi[i] <= 22; // "극단 패닉 예외" 정의는 가정
        return (n === 4 || extremePanic) && rangePos(ind, i) <= 15 && { dip: "눌림", panic: "패닉", kr: "찐공포" }[r];
      },
      sell: (ind, i) => count(checks(ind, i, "sell")) >= 3 && "과열",
    },
    trend: {
      name: "추세매매(정배열)",
      buy(ind, i) {
        const ok = j => ind.ma5[j] > ind.ma20[j] && ind.ma20[j] > ind.ma60[j] && ind.c[j] > ind.ma100[j];
        return ok(i) && !ok(i - 1) && "정배열";
      },
      sell: (ind, i) => ind.ma5[i] < ind.ma20[i] && ind.ma5[i - 1] >= ind.ma20[i - 1] && "데드크로스",
    },
    breakout: {
      name: "전환돌파",
      buy: (ind, i) => ind.c[i] > ind.h20[i - 1] && ind.c[i - 1] <= ind.h20[i - 2] && ind.v[i] >= 1.5 * ind.vol20[i] && "돌파",
      sell: (ind, i) => ind.c[i] < ind.l10[i - 1] && "10봉 저점 이탈",
    },
    box: {
      name: "박스권",
      buy: (ind, i) => box(ind, i) && ind.c[i] <= ind.l40[i] + 0.15 * (ind.h40[i] - ind.l40[i]) && ind.rsi[i] <= 42 && "박스 하단",
      sell: (ind, i) => box(ind, i) && ind.c[i] >= ind.h40[i] - 0.15 * (ind.h40[i] - ind.l40[i]) && ind.rsi[i] >= 58 && "박스 상단",
    },
  };
  const box = (ind, i) => ind.h40[i] - ind.l40[i] <= 8 * ind.atr[i]; // 40봉 폭이 8 ATR 이내면 횡보로 본다

  function signals(ind, strategy, market) {
    const s = STRATEGY[strategy], out = [];
    let lastBuy = -99, lastSell = -99;
    for (let i = 100; i < ind.c.length; i++) {
      const b = i - lastBuy >= RULES.buyCooldown && s.buy(ind, i, market);
      if (b) { out.push({ i, side: "buy", why: b }); lastBuy = i; continue; }
      const x = i - lastSell >= RULES.sellCooldown && s.sell(ind, i, market);
      if (x) { out.push({ i, side: "sell", why: x }); lastSell = i; }
    }
    return out;
  }

  // 신호 다음 봉 시가에 사서 hold 봉째 종가에 판 수익률. base 는 같은 기간 "아무 날에나" 샀을 때.
  function backtest(bars, sigs, hold = 20) {
    const ret = i => (i + hold < bars.length ? (bars[i + hold].c / bars[i + 1].o - 1) * 100 : null);
    const base = [];
    for (let i = 100; i + hold < bars.length; i++) base.push(ret(i));
    const pick = side => sigs.filter(s => s.side === side).map(s => ret(s.i)).filter(x => x != null);
    return { buy: pick("buy"), sell: pick("sell"), base };
  }
  function stats(a) {
    if (!a.length) return { n: 0, mean: null, win: null, worst: null, se: null };
    const mean = a.reduce((x, y) => x + y, 0) / a.length;
    const se = a.length > 1 ? Math.sqrt(a.reduce((x, y) => x + (y - mean) ** 2, 0) / (a.length - 1) / a.length) : null;
    return { n: a.length, mean, se, win: (100 * a.filter(x => x > 0).length) / a.length, worst: a.reduce((x, y) => Math.min(x, y)) };
  }

  // 진입 계획: 가격·비중 산식은 원본 수치(12/23 GOOGL)를 역산해 확인했다.
  function plan(ind, i) {
    const price = ind.c[i], atr = ind.atr[i];
    const buy1 = Math.min(ind.lo[i], price), buy2 = buy1 * 0.9, stop = buy2 - 0.5 * atr;
    const top = ind.h20[i];
    let swing = null; // 좌우 3봉으로 확정된 스윙 고점 가운데 현재가 바로 위의 것
    for (let j = i - 3; j >= Math.max(3, i - 60); j--) {
      const h = ind.h[j], peak = [1, 2, 3].every(d => h > ind.h[j - d] && h > ind.h[j + d]);
      if (peak && h > price && (swing == null || h < swing)) swing = h;
    }
    let t1 = swing ?? top, t2 = top;
    if (t1 <= price) t1 = price + 1.5 * atr;
    if (t2 < t1) [t1, t2] = [t2 > price ? t2 : t1, t1];
    if (t2 <= t1 * 1.001) t2 = t1 + atr;
    const avg = (buy1 * 50 + buy2 * 30) / 80; // 1차 50%, 2차 30%
    return { price, atr, atrPct: (100 * atr) / price, buy1, buy2, stop, t1, t2, avg, rr: (t1 - avg) / (avg - stop), rrNow: (t1 - price) / (price - stop), weight: Math.min(30, Math.floor(100 / (2 * ((100 * atr) / price)))) };
  }

  // 봉 묶기: 주봉(월요일 시작)·월봉
  function group(bars, unit, offset = 0) {
    const out = [];
    let key = null;
    for (const b of bars) {
      const d = new Date((b.t + offset) * 1000);
      const k = unit === "month" ? d.getUTCFullYear() * 12 + d.getUTCMonth() : Math.floor((Math.floor(d / 864e5) + 3) / 7);
      if (k !== key) { out.push({ ...b }); key = k; continue; }
      const g = last(out);
      g.h = Math.max(g.h, b.h); g.l = Math.min(g.l, b.l); g.c = b.c; g.v += b.v; g.t = b.t;
    }
    return out;
  }

  function percentile(a, i, n = 252) { // 최근 n개 중 현재 값보다 작은 비율
    let less = 0, all = 0;
    for (let j = Math.max(0, i - n + 1); j <= i; j++) if (a[j] != null) { all++; if (a[j] < a[i]) less++; }
    return all < 60 ? null : (100 * less) / (all - 1);
  }
  // 공포탐욕 6축. vol 은 같은 날짜에 맞춘 변동성지수(없으면 20일 하락 변동성)
  function fearGreed(bars, vol) {
    const c = bars.map(b => b.c), r = rsi(c), m20 = sma(c, 20), m125 = sma(c, 125), m200 = sma(c, 200), h252 = extreme(bars.map(b => b.h), 252, Math.max);
    const dn = c.map((x, i) => (i ? Math.min(x / c[i - 1] - 1, 0) ** 2 : 0));
    const v = vol || sma(dn, 20).map(x => (x == null ? null : Math.sqrt(x)));
    const ratio = m => c.map((x, i) => (m[i] == null ? null : x / m[i]));
    const a = ratio(m125), s = ratio(m20), g = ratio(m200), out = [];
    for (let i = Math.max(252, bars.length - 300); i < bars.length; i++) {
      const vp = v[i] == null ? null : percentile(v, i);
      const parts = [
        ["지수 모멘텀", percentile(a, i)], ["하락 변동성", vp == null ? null : 100 - vp],
        ["RSI", clamp(((r[i] - 30) / 40) * 100)], ["52주 고점", clamp((c[i] / h252[i] - 0.8) * 500)],
        ["단기 추세", percentile(s, i)], ["장기 추세", percentile(g, i)],
      ];
      const ok = parts.filter(p => p[1] != null);
      out.push({ t: bars[i].t, score: ok.reduce((x, p) => x + p[1], 0) / ok.length, parts });
    }
    return out;
  }
  const fgLabel = x => (x < 25 ? "극단공포" : x < 45 ? "공포" : x <= 55 ? "중립" : x <= 75 ? "탐욕" : "극단탐욕");

  // 지수 환경 0~100: 20주선·100일선·20일선·RSI·52주 고점 (가정한 산식)
  function indexEnv(bars, offset) {
    const ind = indicators(bars), i = bars.length - 1, wk = group(bars, "week", offset), w20 = last(sma(wk.map(b => b.c), 20)), p = ind.c[i];
    const high = Math.max(...ind.h.slice(-252));
    const score = (p > w20 ? 30 : 0) + (p > ind.ma100[i] ? 20 : 0) + (p > ind.ma20[i] ? 15 : 0) + clamp((ind.rsi[i] - 30) / 40, 0, 1) * 20 + clamp(p / high * 5 - 4, 0, 1) * 15;
    return { price: p, prev: ind.c[i - 1], w20, above20w: p > w20, above100: p > ind.ma100[i], score, drawdown: (p / high - 1) * 100 };
  }

  function macro({ vix, dxy, tnx, env }) {
    const exit = [["VIX 22 이상", vix >= 22], ["달러인덱스 106 이상", dxy >= 106], ["미 10년물 5% 이상", tnx >= 5], ["지수 20주선 이탈", !env.above20w]];
    const n = exit.filter(x => x[1]).length;
    const back = [["지수 20주선 위", env.above20w], ["지수환경 60 이상", env.score >= 60], ["탈출 1단계 이하", n <= 1]];
    const score = env.score * 0.5 + (4 - n) * 12.5;
    return { exit, back, exitN: n, backN: back.filter(x => x[1]).length, score };
  }

  // 네 관점 점수. 추세·역발상·수급은 종목, 매크로는 시장 전체 (가정한 산식)
  function scorecard(ind, i, w20, mac, market) {
    // 상장 초기라 이동평균이 없으면 중립(절반)으로 둔다
    const p = ind.c[i], over = (a, b, n) => (a == null || b == null ? n / 2 : a > b ? n : 0);
    const trend = over(p, ind.ma20[i], 20) + over(ind.ma5[i], ind.ma20[i], 15) + over(ind.ma20[i], ind.ma60[i], 15) + over(p, ind.ma100[i], 25) + over(p, w20, 25);
    const b = count(checks(ind, i, buyRule(ind, i, market))), s = count(checks(ind, i, "sell"));
    const mean = clamp(50 + (50 - ind.rsi[i]) * 0.6 + b * 8 - s * 8);
    let up = 0, dn = 0;
    for (let j = i - 19; j <= i; j++) if (ind.c[j] >= ind.c[j - 1]) up += ind.v[j]; else dn += ind.v[j];
    const flow = up + dn ? clamp(0.6 * ((100 * up) / (up + dn)) + 0.4 * rangePos(ind, i)) : rangePos(ind, i);
    const rows = [["추세 추종", trend, 0.25], ["평균 회귀·역발상", mean, 0.25], ["수급·가격행동", flow, 0.21], ["매크로·리스크", mac, 0.29]]
      .map(([name, score, w]) => ({ name, score, w, vote: score >= 60 ? "매수" : score < 40 ? "회피" : "대기" }));
    const sum = {};
    rows.forEach(r => (sum[r.vote] = (sum[r.vote] || 0) + r.w));
    const [vote, agree] = Object.entries(sum).sort((x, y) => y[1] - x[1])[0];
    return { rows, vote, agree: agree * 100, total: rows.reduce((x, r) => x + r.score * r.w, 0) };
  }

  const api = { toBars, clamp, last, sma, indicators, RULES, STRATEGY, buyRule, checks, count, rangePos, signals, backtest, stats, plan, group, fearGreed, fgLabel, indexEnv, macro, scorecard };
  if (typeof module !== "undefined") module.exports = api; else root.Calc = api;
})(this);
