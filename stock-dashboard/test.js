// node test.js : 참고 화면(2026-12-23 GOOGL)의 수치 재현과 미래 데이터 배제를 확인한다.
const C = require("./calc.js"), assert = require("assert"), fs = require("fs");
const read = s => JSON.parse(fs.readFileSync(`${__dirname}/data/${s}.json`));
const day = b => new Date(b.t * 1000).toISOString().slice(0, 10);
const g = read("GOOGL"), all = C.toBars(g.bars), bars = all.filter(b => day(b) <= "2026-12-23");
const ind = C.indicators(bars), i = bars.length - 1, p = C.plan(ind, i);
const near = (name, got, want, tol = 0.006) => { assert(Math.abs(got - want) <= tol, `${name}: ${got} ≠ ${want}`); console.log("일치", name, got.toFixed(2), "/ 원본", want); };
near("현재가", p.price, 289.42); near("100일선", ind.ma100[i], 319.75); near("RSI", ind.rsi[i], 53.6, 0.05);
near("1차 매수", p.buy1, 260.78); near("2차 매수", p.buy2, 234.7); near("손절", p.stop, 230.01);
near("1차 목표", p.t1, 295.43); near("2차 목표", p.t2, 301.68); near("손익비", p.rr, 2.1, 0.05); near("현재가 진입 손익비", p.rrNow, 0.1, 0.05);
near("매수평균 대비 목표", (p.t1 / p.avg - 1) * 100, 17.7, 0.05); near("권장 비중", p.weight, 15); near("ATR%", p.atrPct, 3.2, 0.05);
near("20주선", C.last(C.sma(C.group(bars, "week", g.gmtoffset).map(b => b.c), 20)), 314.52);

// 뒤의 봉을 잘라내도 그때까지의 신호가 같아야 한다(신호가 나중에 바뀌지 않음)
for (const [f, m] of [["GOOGL", "us"], ["005930_KS", "kr"], ["BTC_USD", "coin"]]) {
  const b = C.toBars(read(f).bars);
  for (const s of Object.keys(C.STRATEGY)) {
    const full = C.signals(C.indicators(b), s, m);
    for (const cut of [600, 1234, 2000]) assert.deepStrictEqual(C.signals(C.indicators(b.slice(0, cut)), s, m), full.filter(x => x.i < cut), `${f} ${s} ${cut}`);
  }
}
console.log("일치 신호 불변성(3종목 × 4전략 × 3시점)");
