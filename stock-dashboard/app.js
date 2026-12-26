{
const C = Calc, $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const store = { get(k, d) { try { return JSON.parse(localStorage.getItem("td." + k)) ?? d; } catch { return d; } }, set(k, v) { try { localStorage.setItem("td." + k, JSON.stringify(v)); } catch {} } };

const S = Object.assign({ symbol: "GOOGL", tf: "day", strategy: "reversal", span: 120, auto: 15, fg: "^IXIC", show: { ma: 1, bb: 1, sig: 1, level: 1, trend: 1, log: 1 } }, store.get("state", {}));
let live = false, watch = [], markets = [], data = {}, view = null, end = 0, hover = null, timer = 0, busy = false, turn = 0;
const save = () => store.set("state", S);

/* ---------- 데이터 ---------- */
const file = (s, i) => s.replace(/[^A-Za-z0-9]/g, "_") + (i === "1d" ? "" : "_5m") + ".json";
async function load(symbol, interval = "1d", fresh = false) {
  const key = symbol + "|" + interval;
  if (data[key] && !(fresh && live)) return data[key];
  const r = await fetch(live ? `/api/chart?symbol=${encodeURIComponent(symbol)}&interval=${interval}` : "data/" + file(symbol, interval));
  if (!r.ok) throw Error(`${nameOf(symbol)} 시세를 불러오지 못했습니다 (${r.status})`);
  const d = await r.json();
  d.bars = C.toBars(d.bars);
  if (!d.bars.length) throw Error(`${nameOf(symbol)} 시세가 비어 있습니다`);
  return (data[key] = d);
}
const nameOf = s => watch.find(w => w.symbol === s)?.name || s;
const isCoin = d => d.type === "CRYPTOCURRENCY";
const marketOf = d => (/\.K[SQ]$/.test(d.symbol) ? "kr" : isCoin(d) ? "coin" : "us");
// 마지막 일봉이 아직 확정되지 않았는가(정규장 중이거나 24시간 거래되는 코인)
const forming = d => (isCoin(d) ? true : d.fetched >= d.open && d.fetched < d.close && C.last(d.bars).t >= d.open);

/* ---------- 표기 ---------- */
const num = (x, n = 2) => x.toLocaleString("ko-KR", { minimumFractionDigits: n, maximumFractionDigits: n });
const money = (x, d) => (d.currency === "KRW" ? "₩" + num(x, 0) : (d.currency === "USD" ? "$" : "") + num(x));
const pct = (x, n = 1) => (x > 0 ? "+" : "") + num(x, n) + "%";
const tone = x => (x > 0 ? "up" : x < 0 ? "down" : "");
const date = (t, off, time) => new Date((t + off) * 1000).toISOString().slice(...(time ? [5, 16] : [0, 10])).replace("T", " ");
const kst = t => new Date(t * 1000).toLocaleString("ko-KR", { timeZone: "Asia/Seoul", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false });
const chip = (label, on, attr) => `<button class="chip${on ? " on" : ""}" aria-pressed="${!!on}" ${attr}>${label}</button>`;
const tile = (label, value, sub, color = "", cls = "") => `<div class="tile ${cls}" style="--c:${color || "var(--ink)"}"><span class="sub">${label}</span><b>${value}</b><span class="sub">${sub}</span></div>`;
const meter = (p, color, marks = []) => `<div class="meter" style="--c:${color}"><i style="width:${C.clamp(p)}%"></i>${marks.map(m => `<u style="left:${m}%"></u>`).join("")}</div>`;
const LABEL = { pb: "볼린저 %B", k: "스토캐스틱 %K", cci: "CCI(20)", rsi: "RSI(14)" };
const TF = { day: "일봉", week: "주봉", month: "월봉", min: "5분봉" };

/* ---------- 분석 ---------- */
function analyse() {
  const d = data[S.symbol + "|1d"], bars = d.bars, ind = C.indicators(bars), i = bars.length - 1, m = marketOf(d);
  const week = C.group(bars, "week", d.gmtoffset), w20 = C.last(C.sma(week.map(b => b.c), 20));
  const env = {};
  for (const s of ["QQQ", "^GSPC", "^KS11", "^KQ11"]) if (data[s + "|1d"]) env[s] = C.indexEnv(data[s + "|1d"].bars, data[s + "|1d"].gmtoffset);
  const now = s => C.last(data[s + "|1d"].bars).c;
  const bench = m === "kr" ? "^KS11" : "QQQ";
  const mac = C.macro({ vix: now("^VIX"), dxy: now("DX-Y.NYB"), tnx: now("^TNX"), env: env[bench] });
  const rule = C.buyRule(ind, i, m), buy = C.checks(ind, i, rule), sell = C.checks(ind, i, "sell");
  return { d, bars, ind, i, m, w20, env, bench, mac, rule, buy, sell, plan: C.plan(ind, i), score: C.scorecard(ind, i, w20, mac.score, m), sigs: C.signals(ind, S.strategy, m), forming: forming(d) };
}
const RULE = { panic: "패닉", dip: "눌림", kr: "찐공포" };
function verdict(a) {
  const nb = C.count(a.buy), ns = C.count(a.sell), n = a.mac.exitN, t = a.score.total;
  if (nb === 4 && C.rangePos(a.ind, a.i) <= 15) return ["분할 매수 검토", `${RULE[a.rule]} 4/4 충족${n >= 2 ? `, 다만 시장은 탈출 ${n}단계` : ""}`, "var(--green)"];
  if (ns >= 3) return ["분할 매도 검토", `과열 조건 ${ns}/4 충족`, "var(--down)"];
  if (n >= 2) return ["관망 · 현금 사수", `탈출 ${n}단계, 물타기 금지`, "var(--amber)"];
  if (t >= 60) return ["매수 우위 · 분할 접근", "추격 대신 진입가를 기다립니다", "var(--green)"];
  if (t < 40) return ["관망 · 비중 축소", "점수가 회피 구간입니다", "var(--down)"];
  return ["대기", "매수·매도 근거가 팽팽합니다", "var(--amber)"];
}

/* ---------- 카드 ---------- */
function render() {
  const a = (view = analyse()), { d, bars, ind, i, plan: p, mac } = a, $$ = x => money(x, d), b = bars[i], prev = bars[i - 1] || b;
  const nb = C.count(a.buy), from = x => "현재가 " + pct((x / p.price - 1) * 100), avg = x => "매수평균 " + pct((x / p.avg - 1) * 100);
  const [v1, v2, vc] = verdict(a), t = a.score.total, long = ind.ma100[i], nm = esc(nameOf(d.symbol));
  $("verdict").style.setProperty("--c", vc);
  const regime = long == null ? "상장 초기라 100일선이 없습니다. 추세 판단은 중립으로 둡니다." : p.price < long ? `100일선(${$$(long)}) 아래, 하락 추세 구간입니다. ${a.m === "kr" ? "찐공포" : "눌림 매수는 쓰지 않고 패닉"} 4/4만 봅니다.` : `100일선(${$$(long)}) 위, 상승 추세 구간입니다. ${RULE[a.rule]} 4/4에서 분할 매수합니다.`;
  $("verdict").innerHTML = `<div class="split"><div><span class="sub">3초 판단</span><div class="big">${v1}</div><span class="sub">${v2}</span></div><div class="right"><div class="pt">${num(t, 0)}<small>/100</small></div><span class="sub">${t >= 60 ? "매수 우위" : t < 40 ? "매도 우위" : "중립 구간"}</span></div></div>
  <div class="tags"><span class="tag ${mac.exitN >= 2 ? "bad" : ""}">탈출 ${mac.exitN}/4</span><span class="tag ${mac.backN === 3 ? "good" : ""}">회복 ${mac.backN}/3</span><span class="sub">${nm} · 일봉</span></div>
  <div class="grid4">${tile("1차 진입가", $$(p.buy1), from(p.buy1))}${tile("손절가", $$(p.stop), from(p.stop))}${tile("1차 목표가", $$(p.t1), `손익비 1:${num(p.rr, 1)}`)}${tile("권장 비중", `≤${p.weight}%`, `ATR ${num(p.atrPct, 1)}% · 손실 1%`)}</div>
  <p class="alert">${regime} 현재 ${nb}/4.${a.forming ? " 마지막 봉은 장중이라 신호가 바뀔 수 있습니다." : ""}</p>`;

  const ch = b.c - prev.c;
  $("quote").innerHTML = `<div class="tags" style="margin-top:0"><strong style="font-size:20px">${nm}</strong><span class="sub">${esc(d.symbol)}</span><span class="tag">${esc(d.exchange || "")}</span><span class="tag ${a.forming ? "amber" : ""}">${isCoin(d) ? "24시간" : a.forming ? "장중" : "장 마감"}</span></div>
  <div class="split" style="align-items:baseline;flex-wrap:wrap"><span class="price ${tone(ch)}">${$$(b.c)}</span><strong class="${tone(ch)}">${ch >= 0 ? "▲" : "▼"} ${num(Math.abs(ch), d.currency === "KRW" ? 0 : 2)} (${pct((ch / prev.c) * 100, 2)})</strong><span class="sub">전일 ${$$(prev.c)}</span></div>
  <div class="ohlc">${[["시가", $$(b.o)], ["고가", $$(b.h)], ["저가", $$(b.l)], ["거래량", b.v ? Intl.NumberFormat("ko-KR", { notation: "compact", maximumFractionDigits: 1 }).format(b.v) : "없음"]].map(x => `<div><span>${x[0]}</span>${x[1]}</div>`).join("")}</div>`;

  $("watch").innerHTML = watch.map(w => `<span class="pair">${chip(esc(w.name), w.symbol === S.symbol, `data-sym="${esc(w.symbol)}"`)}<button class="chip${w.symbol === S.symbol ? " on" : ""}" data-del="${esc(w.symbol)}" aria-label="${esc(w.name)} 삭제">×</button></span>`).join("") + (base.every(w => watch.some(x => x.symbol === w.symbol)) ? "" : chip("기본 목록 복원", 0, "data-reset"));

  $("tf").innerHTML = Object.entries(TF).map(([k, n]) => `<button class="${S.tf === k ? "on" : ""}" aria-pressed="${S.tf === k}" data-tf="${k}">${n}</button>`).join("");
  $("strategy").innerHTML = Object.entries(C.STRATEGY).map(([k, s]) => chip(s.name, S.strategy === k, `data-str="${k}"`)).join("");
  $("span").innerHTML = [60, 120, 250, 500, 0].map(n => chip(n ? n + "봉" : "전체", S.span === n, `data-span="${n}"`)).join("");
  $("show").innerHTML = [["ma", "이동평균"], ["bb", "볼린저"], ["sig", "신호"], ["level", "기준선"], ["trend", "추세선"], ["log", "로그"]].map(([k, n]) => chip(n, S.show[k], `data-show="${k}"`)).join("");
  $("regime").textContent = regime;

  const list = (x, r) => x.map(c => tile(`${c.ok ? "● " : "○ "}${LABEL[c.key]}`, c.value == null ? "–" : num(c.value, 1), `기준 ${r === "sell" ? "≥" : "≤"} ${c.limit}`, c.ok ? (r === "sell" ? "var(--down)" : "var(--green)") : "")).join("");
  $("rules").innerHTML = `<div class="head"><h2>매수·매도 기준 (역추세)</h2><span class="sub">일봉 · ${date(b.t, d.gmtoffset)}</span></div>
  <h3>매수: ${RULE[a.rule]} 4개 동시 + 20봉 하위 15% <span class="tag ${nb === 4 ? "good" : ""}">${nb}/4</span></h3><div class="grid4">${list(a.buy)}</div>
  <h3 style="margin-top:16px">매도: 과열 4개 중 3개 이상 <span class="tag ${C.count(a.sell) >= 3 ? "blue" : ""}">${C.count(a.sell)}/4</span></h3><div class="grid4">${list(a.sell, "sell")}</div>
  <p class="note">20봉 안에서 현재 위치 ${num(C.rangePos(ind, i), 0)}% · 재신호 대기 매수 20봉, 매도 10봉${a.w20 == null ? "" : ` · 20주선 ${$$(a.w20)} 대비 ${pct((p.price / a.w20 - 1) * 100)}`}</p>`;

  $("plan").innerHTML = `<div class="head"><h2>어디서 사고 어디서 파나</h2><span class="sub">손익비 <strong style="color:var(--ink)">1 : ${num(p.rr, 1)}</strong> (지금 사면 1 : ${num(p.rrNow, 2)})</span></div>
  <div class="grid2">${tile("1차 매수 · 50%", $$(p.buy1), from(p.buy1) + "<br>볼린저 하단", "var(--green)")}${tile("2차 매수 · 30%", $$(p.buy2), from(p.buy2) + "<br>1차보다 10% 아래", "var(--green)")}${tile("1차 목표", $$(p.t1), avg(p.t1) + "<br>확정된 직전 고점", "var(--amber)")}${tile("2차 목표", $$(p.t2), avg(p.t2) + "<br>20봉 최고", "var(--amber)")}${tile("손절", $$(p.stop), from(p.stop) + ` · 매수평균 ${pct((p.stop / p.avg - 1) * 100)}<br>2차 매수가에서 0.5 ATR 아래. 종가로 깨지면 계획 무효`, "var(--up)", "wide")}</div>
  <p class="alert">${p.price > p.buy1 * 1.01 ? `지금은 매수 자리가 아닙니다. 1차까지 ${num((1 - p.buy1 / p.price) * 100, 1)}% 더 내려와야 합니다.` : `1차 매수가 근처입니다. 4개 조건(현재 ${nb}/4)이 함께 맞는지 확인하세요.`}</p>`;

  renderMarket(a); renderScore(a); renderSize(); renderFear(); renderRecent(a); renderProof(); renderBar(); draw();
}

function renderMarket(a) {
  const get = s => data[s + "|1d"], q = s => { const b = get(s).bars; return [C.last(b).c, (C.last(b).c / b[b.length - 2].c - 1) * 100]; };
  const { mac } = a, [vix, vd] = q("^VIX"), [dxy, dd] = q("DX-Y.NYB"), [tnx, td] = q("^TNX"), [btc, bd] = q("BTC-USD"), [krw] = q("KRW=X");
  const btcW = C.last(C.sma(C.group(get("BTC-USD").bars, "week").map(b => b.c), 200));
  const vs = vix < 18 ? ["안정", "변동성 낮음", "good"] : vix < 22 ? ["보통", "평소 수준", ""] : vix < 28 ? ["경계", "신규 매수 축소", "amber"] : vix < 40 ? ["공포", "분할 매수 후보 구간", "bad"] : ["패닉", "투매 구간", "bad"];
  const cell = (n, v, ch, [tag, txt, cls], m) => `<div class="tile"><div class="split"><span class="sub">${n}</span><span class="tag ${cls}">${tag}</span></div><b>${v} <small class="${tone(ch)}" style="font-size:13px">${pct(ch, 2)}</small></b><span class="sub">${txt}</span>${m}</div>`;
  const ends = (l, c, r) => `<div class="ends"><span>${l}</span><span>${c}</span><span>${r}</span></div>`;
  const step = (name, list, n, color, txt) => `<div class="box"><div class="split"><span>${name}</span><strong>${n}/${list.length}</strong></div><div class="steps" style="--c:${color}">${list.map((_, k) => `<i class="${k < n ? "on" : ""}"></i>`).join("")}</div><span class="sub">${list.map(x => (x[1] ? "● " : "○ ") + x[0]).join(" · ")}<br>${txt}</span></div>`;
  const IDX = { QQQ: "나스닥100(QQQ)", "^GSPC": "S&P 500", "^KS11": "코스피", "^KQ11": "코스닥" };
  $("market").innerHTML = `<div class="head"><h2>시장 환경</h2><span class="sub">${kst(get("^VIX").fetched)}</span></div>
  <div class="tags" style="margin-top:0"><span class="tag ${mac.exitN >= 2 ? "bad" : mac.exitN ? "amber" : "good"}">${mac.exitN >= 2 ? "현금 사수 대기 (추격 금지)" : mac.exitN ? "선별 대응" : "정상 운용"}</span><span class="tag">지수환경 ${num(a.env[a.bench].score, 0)}</span></div>
  <div class="grid2">
  ${cell("VIX", num(vix), vd, vs, meter(vix / 45 * 100, "var(--gold)", [22, 28, 40].map(x => x / 45 * 100)) + ends(0, "22 / 28 / 40", 45))}
  ${cell("달러인덱스", num(dxy), dd, dxy >= 106 ? ["106 돌파", "달러 강세, 위험자산 압박", "bad"] : ["106 아래", "달러 압박 제한적", "good"], meter((dxy - 90) / 20 * 100, "var(--cyan)", [80]) + ends(90, "106", 110))}
  ${cell("미 10년물", num(tnx, 3) + "%", td, tnx >= 5 ? ["5%대", "할인율 상승, 성장주 부담", "bad"] : tnx >= 4.5 ? ["4.5% 이상", "금리 부담 구간", "amber"] : ["4.5% 아래", "금리 부담 제한적", "good"], meter((tnx - 3) / 3 * 100, "var(--violet)", [50, 66.7]) + ends("3%", "4.5 / 5", "6%"))}
  ${cell("비트코인", "$" + num(btc, 0), bd, btc < btcW ? ["200주선 아래", "장기 저평가 또는 약세", "amber"] : ["200주선 위", "장기 추세 유지", "good"], `<span class="sub">200주선 $${num(btcW, 0)}<br>환율 ${num(krw, 0)}원</span>`)}
  </div>
  ${step("탈출 단계", mac.exit, mac.exitN, "var(--up)", mac.exitN >= 2 ? "현금 50% 이상 · 신규 비중 30% 이하" : "평소 비중 유지")}
  ${step("회복 단계", mac.back, mac.backN, "var(--green)", mac.backN === 3 ? "회복 확인" : "모두 켜질 때까지 비중 확대 보류")}
  <table style="margin-top:12px"><tr><th>지수</th><th>현재</th><th>등락</th><th>환경</th><th>고점 대비</th></tr>${Object.entries(a.env).map(([s, e]) => { const c = (e.price / e.prev - 1) * 100; return `<tr><td>${IDX[s]}</td><td>${num(e.price)}</td><td class="${tone(c)}">${pct(c, 2)}</td><td>${num(e.score, 0)}</td><td>${pct(e.drawdown)}</td></tr>`; }).join("")}</table>`;
}

function renderScore({ score: s, bars, i, d }) {
  const color = v => (v === "매수" ? "var(--green)" : v === "회피" ? "var(--down)" : "var(--gold)");
  $("score").innerHTML = `<div class="head"><h2>네 관점 합의</h2><span class="sub">일봉 · ${date(bars[i].t, d.gmtoffset)}</span></div>
  <p class="finding">${s.vote} · 일치도 ${num(s.agree, 0)}%</p>
  ${s.rows.map(r => `<div class="line"><strong>${r.name}</strong>${meter(r.score, color(r.vote))}<span class="right sub">${num(r.score, 0)}</span><span class="tag ${{ 매수: "good", 회피: "blue", 대기: "" }[r.vote]}">${r.vote}</span></div>`).join("")}`;
}

function renderSize() {
  const { plan: p, d } = view, cap = +$("cap").value, risk = +$("risk").value, unit = d.currency === "KRW" ? "원" : "달러";
  $("cap-unit").textContent = `(${unit})`;
  if (!(cap > 0 && risk > 0)) return void ($("size").innerHTML = `<p class="note">투자금과 손실 한도를 입력하세요.</p>`);
  const digits = isCoin(d) ? 4 : 0, f = 10 ** digits, raw = Math.min((cap * risk) / 100 / (p.avg - p.stop), cap * p.weight / 100 / p.avg);
  const q = Math.floor(raw * f) / f;
  $("size").innerHTML = `<div class="grid2">${tile("최대 수량", num(q, digits) + (digits ? "" : "주"), `평균 ${money(p.avg, d)} 매수 기준`)}${tile("투입 금액", money(q * p.avg, d), `비중 ${num((q * p.avg / cap) * 100, 1)}% (상한 ${p.weight}%)`)}${tile("손절 시 손실", money(q * (p.avg - p.stop), d), `한도 ${money(cap * risk / 100, d)}`, "var(--up)")}${tile("1차 목표 시 이익", money(q * (p.t1 - p.avg), d), `손익비 1:${num(p.rr, 1)}`, "var(--green)")}</div>${q ? "" : `<p class="note">이 투자금으로는 한도 안에서 1주도 살 수 없습니다.</p>`}`;
}

const FG = { "^KS11": "코스피", "^KQ11": "코스닥", "BTC-USD": "비트코인", "^IXIC": "나스닥", "^DJI": "다우존스" };
const fgColor = x => (x < 25 ? "#3b73ff" : x < 45 ? "#6aa0ff" : x <= 55 ? "#94a3b8" : x <= 75 ? "#f5a524" : "#ff5263");
function renderFear() {
  const d = data[S.fg + "|1d"], volSym = { "^IXIC": "^VXN", "^DJI": "^VIX" }[S.fg];
  let vol = null;
  if (volSym) { // 날짜로 맞춘다. 빠진 날은 직전 값
    const by = new Map(data[volSym + "|1d"].bars.map(b => [date(b.t, d.gmtoffset), b.c]));
    let v = null; vol = d.bars.map(b => (v = by.get(date(b.t, d.gmtoffset)) ?? v));
  }
  const f = C.fearGreed(d.bars, vol), x = C.last(f), n = f.length - 1, yr = S.fg === "BTC-USD" ? 365 : 252, wk = yr === 365 ? 7 : 5, mo = yr === 365 ? 30 : 21;
  const pt = (v, r) => { const a = Math.PI * (1 - v / 100); return `${80 + r * Math.cos(a)} ${80 - r * Math.sin(a)}`; };
  const arc = [[0, 25], [25, 45], [45, 55], [55, 75], [75, 100]].map(([s, e]) => `<path d="M${pt(s + 0.6, 64)}A64 64 0 0 1 ${pt(e - 0.6, 64)}" fill="none" stroke="${fgColor((s + e) / 2)}" stroke-width="13" opacity="${x.score >= s && x.score <= e ? 1 : 0.35}"/>`).join("");
  const past = [["전일", 1], ["1주", wk], ["1개월", mo], ["1년", yr]].filter(([, k]) => f[n - k]), h = f.slice(-30), hs = h.map(y => y.score);
  $("fear").innerHTML = `<div class="head"><h2>공포탐욕 지수 (자체 산출)</h2><span class="sub">${date(x.t, d.gmtoffset)}</span></div>
  <div class="chips">${Object.entries(FG).map(([s, nm]) => chip(nm, S.fg === s, `data-fg="${s}"`)).join("")}</div>
  <div class="fg"><svg viewBox="0 0 160 100" role="img" aria-label="${num(x.score, 0)}점, ${C.fgLabel(x.score)}">${arc}<circle cx="${pt(x.score, 64).split(" ")[0]}" cy="${pt(x.score, 64).split(" ")[1]}" r="8" fill="#060910" stroke="#fff" stroke-width="3"/><text x="80" y="76" text-anchor="middle" fill="#fff" font-size="32" font-weight="800">${num(x.score, 0)}</text><text x="80" y="95" text-anchor="middle" fill="#93a1b8" font-size="13">0 공포 · 탐욕 100</text></svg>
  <div><strong style="font-size:24px">${C.fgLabel(x.score)}</strong><div class="sub">${past.map(([l, k]) => `${l} <strong style="color:${fgColor(f[n - k].score)}">${num(f[n - k].score, 0)}</strong>`).join(" · ")}</div></div></div>
  ${x.parts.filter(p => p[1] != null).map(([l, v]) => `<div class="split" style="margin-top:8px"><span class="sub">${l}</span><strong>${num(v, 0)}</strong></div>${meter(v, fgColor(v))}`).join("")}
  <div class="bars" aria-hidden="true">${h.map(y => `<i style="height:${Math.max(3, y.score)}%;background:${fgColor(y.score)}"></i>`).join("")}</div>
  <div class="ends"><span>최근 30봉</span><span>최저 ${num(Math.min(...hs), 0)} · 최고 ${num(Math.max(...hs), 0)}</span></div>`;
}

function renderRecent({ sigs, bars, d, i }) {
  const rows = sigs.slice(-8).reverse();
  $("recent").innerHTML = `<div class="head"><h2>최근 신호</h2><span class="sub">일봉 · ${C.STRATEGY[S.strategy].name}</span></div>` + (rows.length ? `<table><tr><th>날짜</th><th>신호</th><th>종가</th><th>이후 현재까지</th></tr>${rows.map(s => { const r = (bars[i].c / bars[s.i].c - 1) * 100; return `<tr><td>${date(bars[s.i].t, d.gmtoffset)}</td><td style="color:var(--${s.side === "buy" ? "green" : "down"})">${s.side === "buy" ? "매수" : "매도"} (${s.why})</td><td>${money(bars[s.i].c, d)}</td><td class="${tone(r)}">${pct(r)}</td></tr>`; }).join("")}</table>` : `<p class="note">조건을 만족한 날이 없습니다.</p>`);
}

/* 신호 검증: 확정된 봉만 쓴다 */
function tested(d) {
  const bars = forming(d) ? d.bars.slice(0, -1) : d.bars;
  return C.backtest(bars, C.signals(C.indicators(bars), S.strategy, marketOf(d)));
}
let pool = { key: "" };
function renderProof() {
  const all = watch.map(w => data[w.symbol + "|1d"]).filter(Boolean), key = S.strategy + all.map(d => d.symbol + d.bars.length).join();
  if (pool.key !== key) {
    const r = all.map(tested), join = k => r.flatMap(x => x[k]);
    pool = { key, n: all.length, buy: C.stats(join("buy")), sell: C.stats(join("sell")), base: C.stats(join("base")) };
    // 종목마다 평소 수익률이 다르므로, 신호 수익률에서 그 종목의 평소 평균을 뺀 값으로 견준다
    const over = k => C.stats(r.flatMap(x => { const m = C.stats(x.base).mean; return x[k].map(v => v - m); }));
    pool.overBuy = over("buy"); pool.overSell = over("sell");
  }
  const own = tested(view.d), o = { buy: C.stats(own.buy), sell: C.stats(own.sell), base: C.stats(own.base) };
  const row = (l, s) => `<tr><td>${l}</td><td>${num(s.n, 0)}</td><td>${s.n ? num(s.win, 0) + "%" : "–"}</td><td class="${tone(s.mean)}">${s.n ? pct(s.mean) : "–"}</td><td>${s.n ? pct(s.worst) : "–"}</td></tr>`;
  const table = x => `<table><tr><th>20봉 뒤</th><th>횟수</th><th>오른 비율</th><th>평균</th><th>최악</th></tr>${row("매수 신호", x.buy)}${row("아무 날", x.base)}${row("매도 신호", x.sell)}</table>`;
  const say = (e, side) => { // 표준오차 2배를 넘어야 차이가 있다고 본다
    const noun = side + " 신호";
    if (e.n < 30) return `${noun}는 ${e.n}번뿐이라 판단할 수 없습니다`;
    const d = `아무 날보다 평균 ${num(Math.abs(e.mean), 1)}%p ${e.mean > 0 ? "높았" : "낮았"}`;
    return Math.abs(e.mean) < 2 * e.se ? `${noun} 뒤 수익률은 ${d}지만, 우연과 구분되지 않습니다` : `${noun} 뒤 수익률은 ${d}습니다`;
  };
  const text = say(pool.overBuy, "매수"), text2 = say(pool.overSell, "매도") + (pool.overSell.n >= 30 && pool.overSell.mean > 2 * pool.overSell.se ? ". 팔고 나서 오히려 더 올랐다는 뜻입니다." : ".");
  $("proof").innerHTML = `<div class="head"><h2>이 신호, 과거에 맞았나</h2><span class="sub">${C.STRATEGY[S.strategy].name} · 최근 10년</span></div><p class="finding">${text}</p><p class="note">${text2}</p>
  <h3>관심종목 ${pool.n}개 합산</h3>${table(pool)}<h3 style="margin-top:16px">${esc(nameOf(S.symbol))}</h3>${table(o)}
  <p class="note">신호 다음 봉 시가에 사서 20봉째 종가까지의 수익률입니다. 위 결론은 종목별 평소 평균을 뺀 값으로 냈고, 가까운 날짜의 신호끼리는 서로 겹칠 수 있어 실제 확실성은 더 낮습니다.</p>`;
}

function renderBar() {
  const t = view.d.fetched;
  $("mode").textContent = live ? "실시간 조회" : `저장된 시세 · ${kst(t)}`;
  $("bar").innerHTML = live ? chip("새로고침", 1, "data-refresh") + [[0, "끔"], [15, "15초"], [30, "30초"]].map(([n, l]) => chip(l, S.auto === n, `data-auto="${n}"`)).join("") + `<time>${new Date(t * 1000).toLocaleTimeString("ko-KR", { hour12: false })}</time>` : `<span class="sub">${kst(t)} 기준으로 저장된 화면입니다. 실시간은 PC에서 server.py로 실행합니다.</span>`;
}

/* ---------- 차트 ---------- */
let geo = null, series = { key: "" };
function current() {
  const src = S.tf === "min" ? data[S.symbol + "|5m"] : view.d;
  if (!src) return null;
  const key = [S.symbol, S.tf, S.strategy, src.fetched].join();
  if (series.key !== key) {
    const bars = S.tf === "week" || S.tf === "month" ? C.group(src.bars, S.tf, src.gmtoffset) : src.bars, ind = C.indicators(bars);
    series = { key, src, bars, ind, sigs: C.signals(ind, S.strategy, marketOf(view.d)) };
  }
  return series;
}
function draw() {
  const cv = $("chart"), W = cv.clientWidth, H = cv.clientHeight, s = view && W && current();
  if (!s) return;
  const r = devicePixelRatio || 1, g = cv.getContext("2d"), { bars, ind } = s, N = bars.length;
  cv.width = W * r; cv.height = H * r; g.scale(r, r); g.clearRect(0, 0, W, H);
  const n = Math.min(S.span || N, N); end = Math.max(0, Math.min(end, N - n));
  const z = N - end, a = z - n, L = 4, R = W - 82, T = 10, B = H - 132, RT = H - 112, RB = H - 24, p = view.plan;
  const main = S.tf === "day" && end === 0;
  const levels = S.show.level && main ? [["돌파", p.t2, "#22d3ee"], ["목표", p.t1, "#fb923c"], ["현재", p.price, "#4f8dff"], ["지지", p.buy1, "#34d399"], ["손절", p.stop, "#ff5263"]] : [["현재", C.last(bars).c, "#4f8dff"]];
  let lo = Infinity, hi = -Infinity;
  for (let i = a; i < z; i++) { lo = Math.min(lo, bars[i].l, S.show.bb && ind.lo[i] > 0 ? ind.lo[i] : Infinity); hi = Math.max(hi, bars[i].h, S.show.bb ? ind.up[i] ?? 0 : 0); }
  if (main) levels.forEach(l => { if (l[1] > 0) { lo = Math.min(lo, l[1]); hi = Math.max(hi, l[1]); } });
  const f = S.show.log ? Math.log : x => x, y0 = f(lo * 0.99), y1 = f(hi * 1.01), y = v => B - ((f(v) - y0) / (y1 - y0)) * (B - T);
  const bw = (R - L) / n, x = i => L + (i - a + 0.5) * bw, fmt = v => (view.d.currency === "KRW" ? num(v, 0) : num(v, v >= 1000 ? 0 : 2));
  g.font = '12px "Pretendard Variable",sans-serif'; g.textBaseline = "middle"; g.lineWidth = 1;
  const inv = S.show.log ? Math.exp : v => v;
  for (let k = 0; k <= 4; k++) { const v = inv(y0 + ((y1 - y0) * k) / 4), yy = y(v); g.strokeStyle = "#1c2739"; g.beginPath(); g.moveTo(L, yy); g.lineTo(R, yy); g.stroke(); }
  const path = (arr, c, w = 1.6, dash = []) => { g.strokeStyle = c; g.lineWidth = w; g.setLineDash(dash); g.beginPath(); let on = 0; for (let i = a; i < z; i++) if (arr[i] != null && arr[i] > 0) { on ? g.lineTo(x(i), y(arr[i])) : g.moveTo(x(i), y(arr[i])); on = 1; } g.stroke(); g.setLineDash([]); };
  g.save(); g.beginPath(); g.rect(L, T - 6, R - L, B - T + 12); g.clip();
  if (S.show.bb) {
    g.fillStyle = "#8aa0c414"; g.beginPath(); const ok = []; for (let i = a; i < z; i++) if (ind.up[i] != null && ind.lo[i] > 0) ok.push(i);
    ok.forEach((i, k) => (k ? g.lineTo(x(i), y(ind.up[i])) : g.moveTo(x(i), y(ind.up[i])))); ok.reverse().forEach(i => g.lineTo(x(i), y(ind.lo[i]))); g.fill();
    path(ind.up, "#64748b", 1); path(ind.lo, "#64748b", 1);
  }
  for (let i = a; i < z; i++) {
    const b = bars[i]; g.strokeStyle = g.fillStyle = b.c >= b.o ? "#ff5263" : "#4f8dff"; g.lineWidth = 1;
    g.beginPath(); g.moveTo(x(i), y(b.h)); g.lineTo(x(i), y(b.l)); g.stroke();
    const t = y(Math.max(b.o, b.c)), w = Math.max(1, bw * 0.65); g.fillRect(x(i) - w / 2, t, w, Math.max(1, y(Math.min(b.o, b.c)) - t));
  }
  if (S.show.ma) { path(ind.ma5, "#f5a524"); path(ind.ma20, "#22d3ee"); path(ind.ma60, "#a78bfa"); path(ind.ma100, "#d5dce8", 1.3, [4, 4]); }
  if (S.show.trend && n > 20) { // 최고점에서 이후 고점들을 넘지 않게 잇는 저항선. 최고점이 최근이면 최저점 지지선
    let m = a; for (let i = a; i < z; i++) if (bars[i].h > bars[m].h) m = i;
    let k = "h", sg = 1; if (z - m < n * 0.2) { k = "l"; sg = -1; m = a; for (let i = a; i < z; i++) if (bars[i].l < bars[m].l) m = i; }
    if (z - m > 6) { let sl = -Infinity; for (let i = m + 5; i < z; i++) sl = Math.max(sl, (sg * (f(bars[i][k]) - f(bars[m][k]))) / (i - m)); g.strokeStyle = "#f5a524"; g.setLineDash([7, 5]); g.lineWidth = 1.4; g.beginPath(); g.moveTo(x(m), y(bars[m][k])); g.lineTo(x(z - 1), y(inv(f(bars[m][k]) + sg * sl * (z - 1 - m)))); g.stroke(); g.setLineDash([]); }
  }
  levels.forEach(([, v, c]) => { if (v < lo * 0.98 || v > hi * 1.02) return; g.strokeStyle = c; g.setLineDash([6, 5]); g.lineWidth = 1; g.beginPath(); g.moveTo(L, y(v)); g.lineTo(R, y(v)); g.stroke(); }); g.setLineDash([]);
  if (S.show.sig) {
    const vis = s.sigs.filter(q => q.i >= a && q.i < z), text = vis.length <= 8;
    vis.forEach(q => { const buy = q.side === "buy", b = bars[q.i], X = x(q.i), Y = buy ? y(b.l) + 5 : y(b.h) - 5, d = buy ? 7 : -7; g.fillStyle = buy ? "#34d399" : "#7fb0ff"; g.beginPath(); g.moveTo(X, Y); g.lineTo(X - 5, Y + d); g.lineTo(X + 5, Y + d); g.fill(); if (text) { g.textAlign = "center"; g.font = '700 12px "Pretendard Variable",sans-serif'; const s2 = buy ? "매수" : "매도"; g.fillText(s2, Math.max(L + 14, Math.min(R - 14, X)), Y + d * 2.1); } });
  }
  g.restore();
  // 오른쪽 가격표: 겹치지 않게 아래로 민다
  g.textAlign = "left"; g.font = '600 12px "Pretendard Variable",sans-serif';
  const tags = levels.filter(l => l[1] >= lo * 0.98 && l[1] <= hi * 1.02).map(l => [...l, y(l[1])]).sort((p, q) => p[3] - q[3]);
  tags.forEach((t, k) => { if (k) t[3] = Math.max(t[3], tags[k - 1][3] + 20); });
  for (let k = tags.length - 1, m = B + 4; k >= 0; k--, m -= 20) tags[k][3] = Math.min(tags[k][3], m);
  tags.forEach(([l, v, c, yy]) => { g.fillStyle = c; g.beginPath(); g.roundRect(R + 3, yy - 9, 78, 18, 4); g.fill(); g.fillStyle = "#07101c"; g.fillText((view.d.currency === "KRW" || v >= 1000 ? "" : l + " ") + fmt(v), R + 7, yy + 1, 71); });
  if (!main) { g.font = '12px "Pretendard Variable",sans-serif'; g.fillStyle = "#93a1b8"; for (let k = 0; k <= 4; k++) { const v = inv(y0 + ((y1 - y0) * k) / 4); if (tags.every(t => Math.abs(t[3] - y(v)) > 16)) g.fillText(fmt(v), R + 7, y(v)); } }
  // RSI
  const ry = v => RB - (v / 100) * (RB - RT); g.font = '12px "Pretendard Variable",sans-serif';
  [[70, "#ff5263"], [30, "#4f8dff"]].forEach(([v, c]) => { g.strokeStyle = c; g.setLineDash([5, 5]); g.beginPath(); g.moveTo(L, ry(v)); g.lineTo(R, ry(v)); g.stroke(); g.fillStyle = c; g.fillText(v, R + 7, ry(v)); }); g.setLineDash([]);
  g.strokeStyle = "#f5a524"; g.lineWidth = 1.5; g.beginPath(); let on = 0; for (let i = a; i < z; i++) if (ind.rsi[i] != null) { on ? g.lineTo(x(i), ry(ind.rsi[i])) : g.moveTo(x(i), ry(ind.rsi[i])); on = 1; } g.stroke();
  g.fillStyle = "#93a1b8"; g.fillText("RSI 14", L + 2, RT + 4);
  const off = s.src.gmtoffset, dt = i => (S.tf === "min" ? date(bars[i].t, off, 1) : date(bars[i].t, off));
  [[a, "left", L], [a + (n >> 1), "center", (L + R) / 2], [z - 1, "right", R]].forEach(([i, al, X]) => { g.textAlign = al; g.fillText(dt(i), X, H - 8); });
  if (hover != null && hover >= a && hover < z) { g.strokeStyle = "#8a98b0"; g.lineWidth = 1; g.beginPath(); g.moveTo(x(hover), T); g.lineTo(x(hover), RB); g.stroke(); }
  geo = { a, z, bw, L };
  const h = hover != null && bars[hover] ? hover : z - 1, b = bars[h];
  $("tip").innerHTML = `${dt(h)} · 시 ${fmt(b.o)} · 고 ${fmt(b.h)} · 저 ${fmt(b.l)} · <strong style="color:var(--ink)">종 ${fmt(b.c)}</strong>${ind.rsi[h] == null ? "" : ` · RSI ${num(ind.rsi[h], 1)}`}`;
  $("legend").innerHTML = [["#f5a524", "MA5"], ["#22d3ee", "MA20"], ["#a78bfa", "MA60"], ["#d5dce8", "MA100(점선)"], ["#64748b", "볼린저(20,2)"], ["#ff5263", "상승"], ["#4f8dff", "하락"]].map(([c, l]) => `<span><i style="background:${c}"></i>${l}</span>`).join("");
  $("range").textContent = `${TF[S.tf]} ${n}봉 표시 · 전체 ${N}봉 · 차트를 짚으면 그날 값이 나옵니다`;
}

/* ---------- 동작 ---------- */
let base = [];
function fail(e) { $("error").hidden = !e; $("error").textContent = e ? e.message || "시세를 불러오지 못했습니다" : ""; }
async function refresh(fresh = true) {
  const my = ++turn; busy = true;
  try {
    await Promise.all([load(S.symbol, "1d", fresh), S.tf === "min" && load(S.symbol, "5m", fresh), ...markets.map(s => load(s, "1d", fresh))]);
    if (my !== turn) return;
    fail(null); render();
  } catch (e) { if (my === turn) fail(e instanceof TypeError ? Error("서버에 연결하지 못했습니다. server.py가 켜져 있는지 확인하세요.") : e); }
  finally { if (my === turn) busy = false; }
}
async function loadRest() { // 합산 검증용. 하나가 실패해도 나머지는 쓴다
  await Promise.allSettled(watch.map(w => load(w.symbol)));
  if (view) renderProof();
}
function schedule() { clearInterval(timer); if (live && S.auto) timer = setInterval(() => { if (!document.hidden && !busy) refresh(); }, S.auto * 1000); }
const saveWatch = () => store.set("watch", watch);

document.addEventListener("click", async ev => {
  const b = ev.target.closest("button"); if (!b || !view) return;
  const t = b.dataset;
  if (t.sym) { S.symbol = t.sym; end = 0; hover = null; save(); return refresh(false); }
  if (t.del) { if (watch.length < 2) return; watch = watch.filter(w => w.symbol !== t.del); saveWatch(); if (S.symbol === t.del) { S.symbol = watch[0].symbol; end = 0; hover = null; save(); return refresh(false); } return render(); }
  if ("reset" in t) { watch = [...base, ...watch.filter(w => !base.some(x => x.symbol === w.symbol))]; saveWatch(); render(); return loadRest(); }
  if (t.add) { if (!watch.some(w => w.symbol === t.add)) watch.push({ symbol: t.add, name: t.name }); saveWatch(); $("found").innerHTML = ""; $("find-text").value = ""; S.symbol = t.add; end = 0; hover = null; save(); return refresh(false); }
  if (t.tf) { S.tf = t.tf; end = 0; hover = null; save(); return refresh(false); }
  if (t.str) { S.strategy = t.str; save(); return render(); }
  if (t.span) { S.span = +t.span; end = 0; save(); return render(); }
  if (t.show) { S.show[t.show] = S.show[t.show] ? 0 : 1; save(); return render(); }
  if (t.fg) { S.fg = t.fg; save(); return renderFear(); }
  if (t.auto) { S.auto = +t.auto; save(); schedule(); return renderBar(); }
  if ("refresh" in t) return refresh();
  const N = current()?.bars.length; if (!N) return;
  if (t.move) { end = Math.max(0, end - t.move * Math.round((S.span || N) / 3)); draw(); }
  if (t.zoom) { S.span = Math.max(20, Math.min(N, Math.round((S.span || N) * t.zoom))); save(); render(); }
});
$("find").addEventListener("submit", async ev => {
  ev.preventDefault(); const q = $("find-text").value.trim(); if (!q) return;
  try { const r = await (await fetch("/api/search?q=" + encodeURIComponent(q))).json(); $("found").innerHTML = Array.isArray(r) && r.length ? r.map(x => chip(`${esc(x.name)} · ${esc(x.symbol)}`, 0, `data-add="${esc(x.symbol)}" data-name="${esc(x.name)}"`)).join("") : `<span class="sub">검색 결과가 없습니다. 영문 이름이나 코드(예: 005380.KS)로 찾아보세요.</span>`; } catch { fail(Error("종목 검색에 실패했습니다")); }
});
for (const id of ["cap", "risk"]) { $(id).value = store.get(id, $(id).value); $(id).addEventListener("input", () => { store.set(id, $(id).value); if (view) renderSize(); }); }
const point = ev => { if (!geo) return; const i = geo.a + Math.floor((ev.offsetX - geo.L) / geo.bw); hover = Math.max(geo.a, Math.min(geo.z - 1, i)); draw(); };
$("chart").addEventListener("pointermove", point); $("chart").addEventListener("pointerdown", point);
$("chart").addEventListener("pointerleave", () => { hover = null; if (view) draw(); });
const resized = new ResizeObserver(() => view && draw()); resized.observe($("chart"));

(async () => {
  try { live = (await (await fetch("/api/ping")).json()).live === true; } catch { live = false; }
  try {
    const cfg = await (await fetch("symbols.json")).json();
    base = cfg.watch; markets = cfg.market;
    watch = store.get("watch", null) || [...base];
    if (!live) watch = watch.filter(w => base.some(x => x.symbol === w.symbol)); // 저장본에는 기본 종목만 있다
    if (!watch.length) watch = [...base];
    if (!watch.some(w => w.symbol === S.symbol)) S.symbol = watch[0].symbol;
    $("find").hidden = !live;
    await refresh(); schedule(); loadRest();
  } catch (e) { fail(e); }
})();
}
