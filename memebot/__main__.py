import argparse
import json
import os
import pickle
import sys
import time

from .audit import Audit
from .config import Config
from .engine import Bot
from .feeds import LiveFeed, SimFeed


STATE_KEYS = ("cash", "positions", "watch", "history", "setups", "cooldown", "closed", "stats", "equity_curve", "mtm", "last_discover")


def report(bot):
    s = bot.summary()
    print("\n" + "=" * 60)
    print(f"Analyzed {s['analyzed']} setups  = Filtered {s['filtered']} + Passed {s['passed']} "
          f"+ Executed {s['executed']} + Pending {s['pending']}")
    print(f"Closed {s['closed']} trades: {s['wins']} wins / {s['losses']} losses "
          f"(open {s['open']})")
    print(f"Execution rate {s['execution_rate']:.2%} | Win rate {s['win_rate']:.2%} (wins / closed)")
    print(f"Equity ${s['start_equity']:,.2f} -> ${s['equity']:,.2f} "
          f"({s['equity'] / s['start_equity'] - 1:+.1%}) | log entries {s['log_entries']}")
    print("=" * 60)
    return s


def main(argv=None):
    ap = argparse.ArgumentParser(prog="memebot")
    ap.add_argument("--mode", choices=["paper", "sim"], default="paper",
                    help="paper: 실시간 시세 모의매매 / sim: 가상 시장으로 로직 검증")
    ap.add_argument("--equity", type=float, default=126.90)
    ap.add_argument("--hours", type=float, default=7.0)
    ap.add_argument("--config")
    ap.add_argument("--log", default="audit.jsonl")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--serve", type=int, metavar="PORT", help="실시간 화면 포트 (예: 8080)")
    ap.add_argument("--host", default="127.0.0.1", help="화면 접속 허용 주소 (기본: 본인 PC만)")
    ap.add_argument("--until", metavar="HH:MM", help="이 시각(PC 현지 시각, 다음에 오는 것)까지 실행. \"YYYY-MM-DD HH:MM\" 도 된다. --hours 대신 사용")
    ap.add_argument("--carry", help="이전 실행 결과(JSON)를 이어받아 시작한다: 현금, 청산 거래, 집계")
    ap.add_argument("--state-lite", action="store_true", help="체크포인트에서 가격 이력을 빼 파일을 작게 유지")
    ap.add_argument("--state", help="체크포인트 파일. 있으면 이어서 실행한다 (paper 모드)")
    a = ap.parse_args(argv)

    cfg = Config.load(a.config)
    audit = Audit(a.log, echo=not a.quiet)
    sim = a.mode == "sim"
    feed = SimFeed(cfg, a.seed) if sim else LiveFeed(cfg)
    bot = Bot(cfg, feed, audit, a.equity)
    now = 1_700_000_000.0 if sim else time.time()
    elapsed = 0.0
    if a.state and os.path.exists(a.state):
        with open(a.state, "rb") as f:
            st = pickle.load(f)
        for k in STATE_KEYS:
            if k in st:
                setattr(bot, k, st[k])
        elapsed, audit.seq = st["elapsed"], st["seq"]
        audit.log(now, "RESUME", "", f"resumed after {(now - st['saved_at']) / 60:.0f}m pause; "
                  f"{elapsed / 3600:.2f}h of {a.hours}h done")
    else:
        audit.log(now, "START", "", f"mode={a.mode} equity=${a.equity:.2f} hours={a.hours}")
        if a.carry:
            with open(a.carry, encoding="utf-8") as f:
                seed = json.load(f)
            bot.start_equity = seed["start_equity"]
            bot.cash = seed["cash"]
            bot.closed = list(seed.get("closed", []))
            bot.stats.update(seed.get("stats", {}))
            bot.equity_curve = [(None, bot.start_equity), (now, bot.cash)]
            wins = sum(1 for t in bot.closed if t["pnl"] > 0)
            audit.log(now, "SEED", "", f"{seed.get('note', a.carry)} 이어받음: 자산 ${bot.cash:.2f}, "
                      f"청산 {len(bot.closed)}건 ({wins}승 {len(bot.closed) - wins}패)")
    server = None
    if a.serve:
        from .web import LiveServer
        server = LiveServer(a.host, a.serve)
        print(f"실시간 화면: http://localhost:{a.serve}  (끄려면 Ctrl+C)")

    def publish(running):
        if server:
            server.update(dict(bot.snapshot(now), mode=a.mode, hours=a.hours, elapsed=elapsed, running=running))

    until_ts = None
    if a.until and not sim:
        if " " in a.until.strip():  # "YYYY-MM-DD HH:MM": 그 시각까지 (여러 날에 걸친 실행)
            until_ts = time.mktime(time.strptime(a.until.strip(), "%Y-%m-%d %H:%M"))
        else:
            hh, mm = (int(x) for x in a.until.split(":"))
            lt = time.localtime(now)
            until_ts = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, hh, mm, 0, 0, 0, -1))
            if until_ts <= now:
                until_ts += 86400
        a.hours = round((elapsed + until_ts - now) / 3600, 2)
        audit.log(now, "PLAN", "", "run until " + time.strftime("%Y-%m-%d %H:%M", time.localtime(until_ts)))
    if os.name == "nt":  # Windows: 실행 중 절전 진입 방지 (노트북 덮개를 닫으면 막지 못한다)
        try:
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
        except Exception:
            pass

    try:
        while (now < until_ts) if until_ts else (elapsed < a.hours * 3600):
            bot.tick(now)
            publish(True)
            if a.state:
                st = {k: getattr(bot, k) for k in STATE_KEYS if not (a.state_lite and k == "history")}
                st.update(elapsed=elapsed, seq=audit.seq, saved_at=now)
                with open(a.state + ".tmp", "wb") as f:
                    pickle.dump(st, f)
                os.replace(a.state + ".tmp", a.state)
            if sim:
                now += cfg.poll_sec
                elapsed += cfg.poll_sec
            else:
                time.sleep(30 if bot.feed_down_since else cfg.poll_sec)  # 조회 실패 중에는 천천히 재시도
                step = time.time() - now
                now += step
                elapsed += min(step, 45)  # 일시정지된 시간은 실행 시간에서 제외
    except KeyboardInterrupt:
        print("\ninterrupted")
    s = report(bot)
    audit.log(now, "SUMMARY", "", json.dumps(s))
    audit.close()
    publish(False)
    if server and not sim:
        print("실행이 끝났다. 화면은 계속 열려 있다. 닫으려면 Ctrl+C.")
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
