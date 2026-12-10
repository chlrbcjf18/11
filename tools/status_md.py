"""감사 로그로 현황 문서(마크다운)를 만든다. 사용: python tools/status_md.py part1.jsonl [part2.jsonl ...] > STATUS.md"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from export_dashboard import load  # noqa: E402

KIND = {"START": "시작", "RESUME": "재개", "SEED": "이어받기", "PLAN": "일정", "FEED": "시세 연결", "SETUP": "후보 포착", "FILTER": "필터 탈락",
        "PASS": "패스", "ENTRY": "진입", "PARTIAL": "분할 익절", "EXIT": "청산", "SUMMARY": "종료"}
rows = load(sys.argv[1:])
n = lambda k: sum(1 for r in rows if r["kind"] == k)
exits = [r for r in rows if r["kind"] == "EXIT"]
start = next(r["equity"] for r in rows if r["kind"] == "START")
eq = [r["equity"] for r in rows if r["equity"] is not None][-1]
wins = sum(1 for r in exits if r["pnl"] > 0)
done = rows[-1]["kind"] == "SUMMARY"
cell = lambda s: str(s).replace("|", "/")
out = [
    "# memebot 모의매매 현황", "",
    f"갱신: {time.strftime('%Y-%m-%d %H:%M', time.gmtime(time.time() + 9 * 3600))} (한국시간) · "
    f"상태: {'종료' if done else '실행 중'} · 마지막 기록 {rows[-1]['day']} {rows[-1]['time']}", "",
    "실자금이 아닌 모의매매 기록이다. 체결가는 추정값이며, 자산은 마지막 청산 시점 기준이다.", "",
    "| 시작 자산 | 현재 자산 | 수익률 | 청산 | 승 | 패 | 승률 | 보유 중 |", "|--:|--:|--:|--:|--:|--:|--:|--:|",
    f"| ${start:,.2f} | ${eq:,.2f} | {(eq / start - 1) * 100:+.1f}% | {len(exits)} | {wins} | {len(exits) - wins} | "
    f"{(wins / len(exits) * 100 if exits else 0):.1f}% | {n('ENTRY') - len(exits)} |", "",
    "| 포착한 후보 | 필터 탈락 | 패스 | 진입 |", "|--:|--:|--:|--:|",
    f"| {n('SETUP')} | {n('FILTER')} | {n('PASS')} | {n('ENTRY')} |", "",
    "## 청산 완료 거래 (최신순, 최근 30건)", "",
    "| 시각 | 종목 | 투입 | 손익 | 수익률 | 자산 | 사유 |", "|--|--|--:|--:|--:|--:|--|"]
for r in exits[::-1][:30]:
    out.append(f"| {r['day']} {r['time']} | {cell(r['symbol'])} | ${r['allocated']:.2f} | {r['pnl']:+.2f} | "
               f"{r['pnl_pct']:+.1f}% | ${r['equity']:,.2f} | {cell(r['reason'])} |")
out += ["", "## 결정 기록 (최신순, 최근 40건)", "", "| 시각 | 구분 | 종목 | 내용 |", "|--|--|--|--|"]
for r in rows[::-1][:40]:
    out.append(f"| {r['day']} {r['time']} | {KIND.get(r['kind'], r['kind'])} | {cell(r['symbol'])} | {cell(r['msg'])} |")
print("\n".join(out))
