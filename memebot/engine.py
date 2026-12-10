from collections import deque

from .models import Position, Setup


def slip_for(value, liq_usd):
    """상수곱(x*y=k) 풀 기준 가격충격. 풀의 한쪽 준비금 = 유동성/2."""
    reserve = liq_usd / 2
    return 1.0 if reserve <= 0 else value / (reserve + value)


class Bot:
    def __init__(self, cfg, feed, audit, start_equity):
        self.cfg, self.feed, self.audit = cfg, feed, audit
        self.start_equity = start_equity
        self.cash = start_equity
        self.positions = {}
        self.watch = {}
        self.history = {}
        self.setups = {}
        self.cooldown = {}
        self.closed = []
        self.stats = dict(analyzed=0, filtered=0, passed=0, executed=0)
        self.equity_curve = [(None, start_equity)]
        self.last_discover = 0.0
        self.feed_down_since = None    # 시세 조회 실패가 시작된 시각
        self.mtm = []                  # (ts, 평가 포함 자산) 실시간 화면용

    # ---------- helpers ----------
    def equity(self):
        return self.cash + sum(p.tokens * p.last_price for p in self.positions.values())

    def _resolve(self, token, outcome, now, symbol, msg, **data):
        self.setups.pop(token, None)
        self.stats[outcome] += 1
        self.cooldown[token] = now + self.cfg.cooldown_min * 60
        kind = {"filtered": "FILTER", "passed": "PASS", "executed": "ENTRY"}[outcome]
        self.audit.log(now, kind, symbol, msg, token=token, **data)

    def _prior_high(self, snap, now):
        h = self.history.get(snap.token)
        if h and now - h[0][0] >= self.cfg.min_history_min * 60:
            prior = [p for t, p in h if now - 3600 <= t < now]
            if prior:
                return max(prior), "own-history"
        return self.feed.hour_high(snap, now), "ohlcv"

    # ---------- main loop ----------
    def tick(self, now):
        cfg = self.cfg
        if now - self.last_discover >= cfg.discover_sec:
            self.last_discover = now
            for a in self.feed.discover(now):
                if a not in self.watch and len(self.watch) < cfg.max_watch:
                    self.watch[a] = now
        addrs = list(dict.fromkeys(list(self.positions) + list(self.watch)))
        snaps = self.feed.snapshots(addrs, now) if addrs else {}
        err = getattr(self.feed, "last_error", None) if addrs else None
        if err and not snaps:
            if self.feed_down_since is None:
                self.feed_down_since = now
                self.audit.log(now, "FEED", "", f"price feed failing: {err}")
        elif self.feed_down_since is not None and snaps:
            self.audit.log(now, "FEED", "", f"price feed recovered after {(now - self.feed_down_since) / 60:.0f}m")
            self.feed_down_since = None
        for a, s in snaps.items():
            h = self.history.setdefault(a, deque())
            h.append((now, s.price))
            while h and now - h[0][0] > 3900:
                h.popleft()

        self._manage_positions(snaps, now)

        for a, s in snaps.items():
            if a in self.positions or self.cooldown.get(a, 0) > now:
                continue
            if a not in self.setups:
                rationale = self._scan(s)
                if not rationale:
                    continue
                self.stats["analyzed"] += 1
                self.setups[a] = Setup(a, s.symbol, now, rationale)
                self.audit.log(now, "SETUP", s.symbol, "; ".join(rationale), token=a,
                               price=s.price, liq_usd=round(s.liq_usd))
                fail = self._filters(s, now)
                if fail:
                    self._resolve(a, "filtered", now, s.symbol, "; ".join(fail))
                    continue
            self._evaluate(self.setups[a], s, now)

        self.mtm.append((round(now), round(self.equity(), 2)))
        if len(self.mtm) > 1500:
            self.mtm = self.mtm[::2]

        for a, t0 in list(self.watch.items()):
            if now - t0 > cfg.watch_ttl_min * 60 and a not in self.positions:
                if a in self.setups:
                    continue
                del self.watch[a]
                self.history.pop(a, None)

    # ---------- 1. scanner ----------
    def _scan(self, s):
        cfg = self.cfg
        if s.vol_m5 < cfg.min_vol_m5_usd:
            return None
        if s.age_min is not None and s.age_min < cfg.min_pair_age_min:
            return None  # 생성 직후 구간은 건너뛰고, 나이가 차면 다시 본다
        why = []
        if s.age_min is not None and s.age_min <= cfg.new_pair_max_age_min:
            why.append(f"new pair (age {s.age_min:.0f}m)")
        base = s.vol_h1 / 12
        if base > 0 and s.vol_m5 >= cfg.surge_mult * base:
            why.append(f"volume surge x{s.vol_m5 / base:.1f} (m5 ${s.vol_m5:,.0f})")
        return why or None

    # ---------- 2. rug check / liquidity ----------
    def _filters(self, s, now):
        if s.liq_usd < self.cfg.min_liquidity_usd:
            return [f"liquidity ${s.liq_usd:,.0f} < ${self.cfg.min_liquidity_usd:,.0f}"]
        rep = self.feed.rug_check(s.token, now)
        return None if rep.ok else rep.reasons

    # ---------- 3. signal + 4. sizing + 5. execution ----------
    def _evaluate(self, setup, s, now):
        cfg = self.cfg
        high, src = self._prior_high(s, now)
        if high is None or s.price <= high * (1 + cfg.breakout_buffer):
            if now - setup.ts > cfg.setup_ttl_min * 60:
                why = "1h high unavailable" if high is None else "no breakout above 1h high"
                self._resolve(s.token, "passed", now, s.symbol, f"{why} within {cfg.setup_ttl_min:.0f}m")
            return
        if len(self.positions) >= cfg.max_positions:
            return self._resolve(s.token, "passed", now, s.symbol, "max open positions reached")

        equity = self.equity()
        base = s.vol_h1 / 12
        strength = min(1.0, max(0.5, (s.vol_m5 / base) / (2 * cfg.surge_mult))) if base > 0 else 0.5
        size = equity * cfg.risk_frac * strength
        reserve = s.liq_usd / 2
        size = min(size, self.cash * 0.98, s.liq_usd * cfg.max_pool_frac,
                   cfg.max_slippage * reserve / (1 - cfg.max_slippage))
        if size < cfg.min_order_usd:
            return self._resolve(s.token, "passed", now, s.symbol,
                                 f"size ${size:.2f} < min order (cash/liquidity/slippage cap)")
        slip = slip_for(size, s.liq_usd)
        if slip > cfg.max_slippage + 1e-12:
            return self._resolve(s.token, "passed", now, s.symbol, f"slippage {slip:.2%} > cap")
        fill = s.price / (1 - slip)
        tokens = size * (1 - cfg.fee_pct) / fill
        self.cash -= size
        self.positions[s.token] = Position(s.token, s.symbol, s.pair, now, fill, size, tokens,
                                           s.liq_usd, s.vol_m5, s.price, s.liq_usd, 0, fill)
        self._resolve(s.token, "executed", now, s.symbol,
                      f"BUY ${size:.2f} @ {fill:.6g} (breakout {s.price:.6g} > 1h high {high:.6g} [{src}], "
                      f"slip {slip:.2%}, {size / equity:.1%} of equity)",
                      entry_price=fill, allocated=round(size, 2), slippage=round(slip, 5),
                      rationale=setup.rationale)

    # ---------- exits ----------
    def _manage_positions(self, snaps, now):
        cfg = self.cfg
        for a, p in list(self.positions.items()):
            s = snaps.get(a)
            if s is None:
                p.missing += 1
                if p.missing >= cfg.max_missing_ticks:
                    self._close(p, now, 0.0, 0.0, "price feed lost: written off")
                continue
            p.missing = 0
            p.last_price, p.last_liq = s.price, s.liq_usd
            p.peak_vol_m5 = max(p.peak_vol_m5, s.vol_m5)
            p.peak_price = max(p.peak_price or p.entry_price, s.price)
            peak_gain = p.peak_price / p.entry_price - 1
            off_peak = s.price / p.peak_price - 1
            held = (now - p.entry_ts) / 60
            chg = s.price / p.entry_price - 1
            reason = None
            if s.liq_usd < p.entry_liq * (1 - cfg.liq_drop_exit):
                reason = f"liquidity pulled ({s.liq_usd / p.entry_liq - 1:+.0%})"
            elif cfg.take_profit_pct > 0 and chg >= cfg.take_profit_pct:
                reason = f"take profit ({chg:+.1%})"
            elif p.scaled and off_peak <= -cfg.trail_pct:
                reason = f"trailing stop ({off_peak:+.1%} from high, peak {peak_gain:+.1%})"
            elif p.scaled and chg <= 0:
                reason = f"breakeven stop (peak {peak_gain:+.1%})"
            elif not cfg.scale_out_pct and peak_gain >= cfg.trail_arm_pct and off_peak <= -cfg.trail_pct:
                reason = f"trailing stop ({off_peak:+.1%} from high, peak {peak_gain:+.1%})"
            elif chg <= -cfg.stop_loss_pct:
                reason = f"stop loss ({chg:+.1%})"
            elif (held >= cfg.min_hold_min and s.vol_m5 <= p.peak_vol_m5 * (1 - cfg.volume_drop_exit)
                  and not (cfg.volume_exit_losing_only and chg > 0)):
                reason = f"volume dropped {1 - s.vol_m5 / p.peak_vol_m5:.0%} from peak"
            elif held >= cfg.max_hold_min:
                reason = f"max hold {cfg.max_hold_min:.0f}m"
            if reason:
                self._close(p, now, s.price, s.liq_usd, reason)
            elif cfg.scale_out_pct and not p.scaled and chg >= cfg.scale_out_pct:
                self._scale_out(p, now, s.price, s.liq_usd, chg)

    def _scale_out(self, p, now, price, liq, chg):
        """이익 구간에서 일부를 먼저 팔아 수익을 확정한다. 남은 물량은 본전 아래로 내려가면 청산한다."""
        sell = p.tokens * self.cfg.scale_out_frac
        slip = slip_for(sell * price, liq)
        proceeds = sell * price * (1 - slip) * (1 - self.cfg.fee_pct)
        p.tokens -= sell
        p.realized += proceeds
        p.scaled = True
        self.cash += proceeds
        self.audit.log(now, "PARTIAL", p.symbol,
                       f"SELL {self.cfg.scale_out_frac:.0%} @ {price * (1 - slip):.6g} scale out ({chg:+.1%}) "
                       f"| recovered ${proceeds:.2f} of ${p.cost:.2f} | slip {slip:.2%}",
                       token=p.token, equity=round(self.equity(), 2))

    def _close(self, p, now, price, liq, reason):
        value = p.tokens * price
        slip = slip_for(value, liq) if value > 0 else 0.0
        exit_price = price * (1 - slip)
        proceeds = p.tokens * exit_price * (1 - self.cfg.fee_pct)
        pnl = p.realized + proceeds - p.cost
        self.cash += proceeds
        del self.positions[p.token]
        self.closed.append(dict(symbol=p.symbol, token=p.token, entry_ts=p.entry_ts, exit_ts=now,
                                entry_price=p.entry_price, exit_price=exit_price,
                                allocated=p.cost, pnl=pnl, reason=reason))
        eq = self.equity()
        self.equity_curve.append((now, eq))
        self.audit.log(now, "EXIT", p.symbol,
                       f"SELL @ {exit_price:.6g} pnl ${pnl:+.2f} ({pnl / p.cost:+.1%}) | {reason} "
                       f"| slip {slip:.2%} | equity ${eq:,.2f}",
                       token=p.token, entry_price=p.entry_price, exit_price=exit_price,
                       allocated=round(p.cost, 2), pnl=round(pnl, 2), slippage=round(slip, 5),
                       equity=round(eq, 2))

    # ---------- report ----------
    def snapshot(self, now):
        """실시간 화면에 넘기는 현재 상태."""
        return dict(
            now=now, cash=round(self.cash, 2), summary=self.summary(), curve=self.mtm,
            positions=[dict(symbol=p.symbol, cost=round(p.cost, 2), value=round(p.tokens * p.last_price, 2),
                            chg_pct=round((p.last_price / p.entry_price - 1) * 100, 1),
                            held_min=(now - p.entry_ts) / 60) for p in self.positions.values()],
            pending=[dict(symbol=s.symbol, age_min=(now - s.ts) / 60, rationale=s.rationale)
                     for s in self.setups.values()],
            closed=self.closed[-300:],
            log=[dict(ts=e["ts"], kind=e["kind"], symbol=e["symbol"], msg=e["msg"])
                 for e in self.audit.entries[-300:]])


    def summary(self):
        st = self.stats
        wins = sum(1 for t in self.closed if t["pnl"] > 0)
        losses = len(self.closed) - wins
        return dict(
            analyzed=st["analyzed"], filtered=st["filtered"], passed=st["passed"],
            executed=st["executed"], pending=len(self.setups),
            closed=len(self.closed), wins=wins, losses=losses, open=len(self.positions),
            execution_rate=st["executed"] / st["analyzed"] if st["analyzed"] else 0.0,
            win_rate=wins / len(self.closed) if self.closed else 0.0,
            start_equity=self.start_equity, equity=self.equity(),
            log_entries=self.audit.seq)
