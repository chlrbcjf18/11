"""감사 로그 여러 개를 이어 붙여 화면용 행으로 만든다.
사용: python tools/export_dashboard.py part1.jsonl [part2.jsonl ...] out.json"""
import json
import os
import sys
import time

KO = [("new pair", "신규 페어"), ("volume surge", "거래량 급증"),
      ("no breakout above 1h high within", "1시간 고가 돌파 없음, 대기"),
      ("1h high unavailable within", "1시간 고가 확인 불가, 대기"), ("max open positions reached", "동시 보유 한도 도달"),
      ("liquidity pulled", "유동성 이탈"), ("liquidity", "유동성"), ("take profit", "익절"),
      ("trailing stop", "추적 손절"), ("breakeven stop", "본전 청산"), ("scale out", "분할 익절"), ("recovered", "회수"), ("from high", "(최고가 대비)"), ("stop loss", "손절"),
      ("volume dropped", "거래량 감소"), ("from peak", "(정점 대비)"), ("peak", "최고 수익"), ("max hold", "최대 보유시간"),
      ("rug check unavailable", "러그체크 조회 불가"), ("rug score", "러그 점수"), ("LP lock", "LP 락"), ("danger:", "위험:"),
      ("top10 holders", "상위 10개 지갑"), ("top holder", "최대 보유 지갑"), ("insider holders", "내부자 지갑"),
      ("holder data unavailable", "보유자 정보 없음"), ("run until", "종료 예정"), ("resumed after", "재개, 정지 시간"),
      ("BUY", "매수"), ("SELL", "매도"), ("breakout", "돌파"), ("1h high", "1시간 고가"), ("of equity", "(자산 대비)"),
      ("price feed failing", "시세 조회 실패"), ("price feed recovered after", "시세 조회 복구, 중단 시간"),
      ("price feed lost: written off", "시세 끊김: 전손 처리"), ("slip", "슬리피지"), ("pnl", "손익"), ("equity", "자산"),
      ("age", "생성 후")]


def ko(s):
    for a, b in KO:
        s = s.replace(a, b)
    return s


def load(srcs):
    srcs = [s for s in srcs if os.path.exists(s)]
    rows = []
    for part, src in enumerate(srcs):
        for line in open(src, encoding="utf-8"):
            line = line.strip()
            if not line:
                continue
            e = json.loads(line)
            kind = e["kind"]
            if kind == "SUMMARY" and part < len(srcs) - 1:
                continue
            kst = time.gmtime(e["ts"] + 9 * 3600)
            r = dict(seq=len(rows) + 1, ts=e["ts"], time=time.strftime("%H:%M:%S", kst),
                     day=time.strftime("%m-%d", kst), kind=kind, symbol=e.get("symbol", ""), msg=ko(e.get("msg", "")),
                     allocated=e.get("allocated"), pnl=e.get("pnl"), equity=e.get("equity"), pnl_pct=None, reason="")
            if kind == "EXIT":
                r["pnl_pct"] = round(100 * e["pnl"] / e["allocated"], 1) if e.get("allocated") else None
                parts = e["msg"].split("|")
                r["reason"] = ko(parts[1].strip()) if len(parts) > 1 else ""
            elif kind == "START" and part == 0:
                r["equity"] = float(e["msg"].split("equity=$")[1].split()[0])
                r["msg"] = "모의매매 시작"
            elif kind == "START":
                r["kind"] = "RESUME"
                r["msg"] = "새 규칙으로 이어서 시작 (GitHub 서버)"
            elif kind == "PARTIAL":
                r["reason"] = "분할 익절"
            elif kind == "SUMMARY":
                r["equity"] = round(json.loads(e["msg"])["equity"], 2)
                r["msg"] = "실행 종료"
            rows.append(r)
    return rows


if __name__ == "__main__":
    rows = load(sys.argv[1:-1])
    json.dump(rows, open(sys.argv[-1], "w", encoding="utf-8"), ensure_ascii=False)
    print(len(rows), "rows", rows[-1]["day"], rows[-1]["time"],
          {k: sum(1 for r in rows if r["kind"] == k) for k in ("SETUP", "FILTER", "PASS", "ENTRY", "EXIT")})
