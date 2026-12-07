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

    def test_slip_model(self):
        self.assertAlmostEqual(slip_for(100, 20000), 100 / 10100)
        self.assertEqual(slip_for(100, 0), 1.0)


if __name__ == "__main__":
    unittest.main()
