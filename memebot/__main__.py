import argparse
import json
import sys
import time

from .audit import Audit
from .config import Config
from .engine import Bot
from .feeds import LiveFeed, SimFeed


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
    a = ap.parse_args(argv)

    cfg = Config.load(a.config)
    audit = Audit(a.log, echo=not a.quiet)
    sim = a.mode == "sim"
    feed = SimFeed(cfg, a.seed) if sim else LiveFeed(cfg)
    bot = Bot(cfg, feed, audit, a.equity)
    now = 1_700_000_000.0 if sim else time.time()
    end = now + a.hours * 3600
    audit.log(now, "START", "", f"mode={a.mode} equity=${a.equity:.2f} hours={a.hours}")
    try:
        while now < end:
            bot.tick(now)
            if sim:
                now += cfg.poll_sec
            else:
                time.sleep(cfg.poll_sec)
                now = time.time()
    except KeyboardInterrupt:
        print("\ninterrupted")
    s = report(bot)
    audit.log(now, "SUMMARY", "", json.dumps(s))
    audit.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
