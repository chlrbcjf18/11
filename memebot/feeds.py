"""시세/러그체크 데이터 소스. LiveFeed = 실제 공개 API, SimFeed = 오프라인 기능 검증용 가상 시장."""
import json
import math
import random
import time
import urllib.error
import urllib.request

from .models import RugReport, Snapshot

UA = {"User-Agent": "memebot/0.1", "Accept": "application/json"}


def _get(url, timeout=15):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


class LiveFeed:
    """DexScreener(시세) + rugcheck.xyz(러그체크) + GeckoTerminal(1시간 OHLCV, 선택적)."""

    DEX = "https://api.dexscreener.com"

    def __init__(self, cfg):
        self.cfg = cfg
        self._rug_cache = {}
        self._high_cache = {}
        self.last_error = None      # 직전 시세 조회의 오류 (정상이면 None)

    def discover(self, now):
        out = []
        for path in ("/token-profiles/latest/v1", "/token-boosts/latest/v1"):
            try:
                for item in _get(self.DEX + path):
                    if item.get("chainId") == self.cfg.chain and item.get("tokenAddress"):
                        out.append(item["tokenAddress"])
            except Exception:
                continue
        return list(dict.fromkeys(out))

    def snapshots(self, addrs, now):
        snaps = {}
        self.last_error = None
        for i in range(0, len(addrs), 30):
            chunk = addrs[i:i + 30]
            try:
                pairs = _get(f"{self.DEX}/tokens/v1/{self.cfg.chain}/{','.join(chunk)}")
            except Exception as e:
                code = getattr(e, "code", None)
                self.last_error = f"HTTP {code}" if code else f"{type(e).__name__}: {e}"[:80]
                continue
            for p in pairs or []:
                try:
                    tok = p["baseToken"]["address"]
                    liq = float((p.get("liquidity") or {}).get("usd") or 0)
                    price = float(p.get("priceUsd") or 0)
                    if tok not in chunk or price <= 0:
                        continue
                    if tok in snaps and snaps[tok].liq_usd >= liq:
                        continue
                    vol = p.get("volume") or {}
                    created = p.get("pairCreatedAt")
                    snaps[tok] = Snapshot(
                        token=tok, symbol=p["baseToken"].get("symbol", "?")[:10],
                        pair=p.get("pairAddress", ""), price=price, liq_usd=liq,
                        vol_m5=float(vol.get("m5") or 0), vol_h1=float(vol.get("h1") or 0),
                        age_min=(now - created / 1000) / 60 if created else None, ts=now)
                except (KeyError, TypeError, ValueError):
                    continue
        return snaps

    def rug_check(self, token, now):
        hit = self._rug_cache.get(token)
        if hit and now - hit[0] < 600:
            return hit[1]
        try:
            d = _get(f"https://api.rugcheck.xyz/v1/tokens/{token}/report/summary")
            reasons = [f"danger: {r.get('name')}" for r in d.get("risks") or []
                       if r.get("level") == "danger"]
            score = d.get("score_normalised")
            lp = d.get("lpLockedPct")
            if score is not None and score > self.cfg.max_rug_score:
                reasons.append(f"rug score {score} > {self.cfg.max_rug_score}")
            if lp is None or lp < self.cfg.min_lp_locked_pct:
                reasons.append(f"LP lock {lp if lp is None else round(lp, 1)}% < {self.cfg.min_lp_locked_pct}%")
            if not reasons:  # 보유자 집중도 (상세 보고서, 풀·락커 계정 제외)
                reasons += self._holder_reasons(_get(f"https://api.rugcheck.xyz/v1/tokens/{token}/report"))
            rep = RugReport(ok=not reasons, reasons=reasons, lp_locked_pct=lp, score=score)
        except Exception as e:  # 확인 불가 시 진입 거부 (fail-closed)
            rep = RugReport(ok=False, reasons=[f"rug check unavailable ({type(e).__name__})"])
        self._rug_cache[token] = (now, rep)
        return rep

    def _holder_reasons(self, d):
        cfg = self.cfg
        known = d.get("knownAccounts") or {}
        infra = {a for a, v in known.items() if (v or {}).get("type") in ("AMM", "LOCKER")}
        holders = [h for h in d.get("topHolders") or []
                   if h.get("owner") not in infra and h.get("address") not in infra]
        if not holders:
            return ["holder data unavailable"]
        pcts = sorted((float(h.get("pct") or 0) for h in holders), reverse=True)
        insider = sum(float(h.get("pct") or 0) for h in holders if h.get("insider"))
        out = []
        if pcts[0] > cfg.max_top_holder_pct:
            out.append(f"top holder {pcts[0]:.1f}% > {cfg.max_top_holder_pct:.0f}%")
        if sum(pcts[:10]) > cfg.max_top10_pct:
            out.append(f"top10 holders {sum(pcts[:10]):.1f}% > {cfg.max_top10_pct:.0f}%")
        if insider > cfg.max_insider_pct:
            out.append(f"insider holders {insider:.1f}% > {cfg.max_insider_pct:.0f}%")
        return out

    def hour_high(self, snap, now):
        """직전 1시간 고가(현재 1분봉 제외). GeckoTerminal 무료 한도 초과 시 None."""
        hit = self._high_cache.get(snap.pair)
        if hit and now - hit[0] < 60:
            return hit[1]
        high = None
        try:
            d = _get("https://api.geckoterminal.com/api/v2/networks/"
                     f"{self.cfg.chain}/pools/{snap.pair}/ohlcv/minute?aggregate=1&limit=61")
            candles = d["data"]["attributes"]["ohlcv_list"][1:]
            if len(candles) >= 10:
                high = max(float(c[2]) for c in candles)
        except Exception:
            high = None
        self._high_cache[snap.pair] = (now, high)
        return high


class SimFeed:
    """가상 시장. 로직 검증 전용이며 여기서 나온 손익은 실제 수익성과 무관하다."""

    def __init__(self, cfg, seed=1):
        self.cfg = cfg
        self.rng = random.Random(seed)
        self.tokens = {}
        self.n = 0
        self.last = None

    def _spawn(self, now):
        r = self.rng
        self.n += 1
        addr = f"SIM{self.n:04d}"
        rug = r.random() < 0.2
        self.tokens[addr] = dict(
            symbol=f"T{self.n}", born=now - r.uniform(0, 90) * 60,
            price=10 ** r.uniform(-6, -2), liq=10 ** r.uniform(3.7, 5.3),
            rate=10 ** r.uniform(2.5, 4.0), avg=None, phase="quiet",
            pump_at=now + r.uniform(5, 150) * 60, pump_len=r.uniform(5, 40) * 60,
            drift=r.uniform(-0.008, 0.008),
            rug=rug, rug_flagged=rug and r.random() < 0.7,
            lp=r.choice([0, 40, 95, 100, 100, 100]), top1=r.choice([3, 4, 6, 8, 14, 30]), hist=[])
        return addr

    def discover(self, now):
        return [self._spawn(now) for _ in range(self.rng.choice([0, 0, 1, 1, 2]))]

    def snapshots(self, addrs, now):
        dt = 0 if self.last is None else now - self.last
        self.last = now
        steps = dt / 20.0
        out = {}
        for a, t in list(self.tokens.items()):
            r = self.rng
            if t["phase"] == "quiet" and now >= t["pump_at"]:
                t["phase"], t["rate"] = "pump", t["rate"] * r.uniform(3, 10)
            elif t["phase"] == "pump" and now >= t["pump_at"] + t["pump_len"]:
                t["phase"], t["rate"] = "fade", t["rate"] * r.uniform(0.1, 0.4)
                if t["rug"] and not t["rug_flagged"]:
                    t["price"] *= 0.1
                    t["liq"] *= 0.05
            mu = {"quiet": 0.0, "pump": t["drift"], "fade": -0.004}[t["phase"]]
            if steps:
                t["price"] *= math.exp(mu * steps + r.gauss(0, 0.012) * math.sqrt(steps))
                t["rate"] *= math.exp(r.gauss(0, 0.05) * math.sqrt(steps))
            t["avg"] = t["rate"] if t["avg"] is None else t["avg"] + (t["rate"] - t["avg"]) * min(1, dt / 1800)
            t["hist"].append((now, t["price"]))
            if a in addrs:
                out[a] = Snapshot(a, t["symbol"], a, t["price"], t["liq"], t["rate"],
                                  t["avg"] * 12, (now - t["born"]) / 60, now)
        return out

    def rug_check(self, token, now):
        t = self.tokens[token]
        reasons = []
        if t["rug_flagged"]:
            reasons.append("danger: mint authority enabled")
        if t["lp"] < self.cfg.min_lp_locked_pct:
            reasons.append(f"LP lock {t['lp']}% < {self.cfg.min_lp_locked_pct}%")
        if t["top1"] > self.cfg.max_top_holder_pct:
            reasons.append(f"top holder {t['top1']:.1f}% > {self.cfg.max_top_holder_pct:.0f}%")
        return RugReport(ok=not reasons, reasons=reasons, lp_locked_pct=t["lp"])

    def hour_high(self, snap, now):
        return None
