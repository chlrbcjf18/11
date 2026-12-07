import unittest

from memebot.audit import Audit
from memebot.config import Config
from memebot.engine import Bot, slip_for
from memebot.feeds import SimFeed


def run(seed, hours=7, **over):
    cfg = Config()
    for k, v in over.items():
        setattr(cfg, k, v)
    audit = Audit(None, echo=False)
    bot = Bot(cfg, SimFeed(cfg, seed), audit, 126.90)
    now = 1_700_000_000.0
    for _ in range(int(hours * 3600 / cfg.poll_sec)):
        bot.tick(now)
        assert bot.cash >= -1e-9
        assert len(bot.positions) <= cfg.max_positions
        now += cfg.poll_sec
    return bot, audit, cfg


class BotInvariants(unittest.TestCase):
    def test_accounting(self):
        for seed in range(1, 6):
            bot, audit, cfg = run(seed)
            s = bot.summary()
            self.assertGreater(s["executed"], 0)
            self.assertEqual(s["analyzed"], s["filtered"] + s["passed"] + s["executed"] + s["pending"])
            self.assertEqual(s["executed"], s["closed"] + s["open"])
            self.assertEqual(s["closed"], s["wins"] + s["losses"])
            pnl = sum(t["pnl"] for t in bot.closed)
            open_cost = sum(p.cost for p in bot.positions.values())
            self.assertAlmostEqual(bot.cash, 126.90 + pnl - open_cost, places=6)

    def test_slippage_cap_and_rug_refusal(self):
        bot, audit, cfg = run(3)
        entries = [e for e in audit.entries if e["kind"] == "ENTRY"]
        self.assertTrue(entries)
        feed = bot.feed
        for e in entries:
            self.assertLessEqual(e["slippage"], cfg.max_slippage + 1e-9)
            t = feed.tokens[e["token"]]
            self.assertFalse(t["rug_flagged"])
            self.assertGreaterEqual(t["lp"], cfg.min_lp_locked_pct)
        self.assertEqual(len({e["allocated"] for e in entries}) > 1, len(entries) > 1)

    def test_every_setup_has_logged_outcome(self):
        bot, audit, _ = run(2)
        kinds = [e["kind"] for e in audit.entries]
        self.assertEqual(kinds.count("SETUP"), bot.stats["analyzed"])
        self.assertEqual(kinds.count("FILTER"), bot.stats["filtered"])
        self.assertEqual(kinds.count("PASS"), bot.stats["passed"])
        self.assertEqual(kinds.count("EXIT"), len(bot.closed))

    def test_holder_filter_and_min_age(self):
        bot, audit, cfg = run(3)
        for e in audit.entries:
            if e["kind"] == "ENTRY":
                self.assertLessEqual(bot.feed.tokens[e["token"]]["top1"], cfg.max_top_holder_pct)
        self.assertTrue(any("top holder" in e["msg"] for e in audit.entries if e["kind"] == "FILTER"))
        from memebot.models import Snapshot
        young = Snapshot("x", "X", "x", 1.0, 50000, 9000, 12000, cfg.min_pair_age_min - 1, 0)
        old = Snapshot("x", "X", "x", 1.0, 50000, 9000, 12000, cfg.min_pair_age_min + 1, 0)
        self.assertIsNone(bot._scan(young))
        self.assertTrue(bot._scan(old))

    def test_trailing_stop(self):
        from memebot.models import Position, Snapshot
        cfg = Config()
        audit = Audit(None, echo=False)
        bot = Bot(cfg, SimFeed(cfg, 1), audit, 100.0)
        bot.cash = 90.0
        bot.positions["x"] = Position("x", "X", "x", 0, 1.0, 10.0, 10.0, 50000, 5000, 1.0, 50000, 0, 1.0)
        snap = lambda price, t: {"x": Snapshot("x", "X", "x", price, 50000, 5000, 12000, 30, t)}
        bot._manage_positions(snap(1.10, 10), 10)      # +10%: 아직 가동 전
        bot._manage_positions(snap(1.00, 20), 20)      # 고점 대비 -9%지만 가동 전이라 보유
        self.assertIn("x", bot.positions)
        bot._manage_positions(snap(1.50, 30), 30)      # +50%: 고정 익절 없이 계속 보유
        self.assertIn("x", bot.positions)
        bot._manage_positions(snap(1.40, 40), 40)      # 고점 대비 -6.7%: 보유
        self.assertIn("x", bot.positions)
        bot._manage_positions(snap(1.30, 50), 50)      # 고점 대비 -13.3%: 청산
        self.assertNotIn("x", bot.positions)
        self.assertIn("trailing stop", bot.closed[-1]["reason"])
        self.assertGreater(bot.closed[-1]["pnl"], 0)

    def test_slip_model(self):
        self.assertAlmostEqual(slip_for(100, 20000), 100 / 10100)
        self.assertEqual(slip_for(100, 0), 1.0)


if __name__ == "__main__":
    unittest.main()
