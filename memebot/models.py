from dataclasses import dataclass, field


@dataclass
class Snapshot:
    token: str
    symbol: str
    pair: str
    price: float
    liq_usd: float
    vol_m5: float
    vol_h1: float
    age_min: float | None
    ts: float


@dataclass
class RugReport:
    ok: bool
    reasons: list = field(default_factory=list)
    lp_locked_pct: float | None = None
    score: float | None = None


@dataclass
class Setup:
    token: str
    symbol: str
    ts: float
    rationale: list


@dataclass
class Position:
    token: str
    symbol: str
    pair: str
    entry_ts: float
    entry_price: float     # 슬리피지 반영 체결가
    cost: float            # 투입 자금 (수수료 포함)
    tokens: float
    entry_liq: float
    peak_vol_m5: float
    last_price: float
    last_liq: float
    missing: int = 0
    peak_price: float = 0.0   # 진입 후 최고가 (추적 손절용)
    realized: float = 0.0     # 분할 익절로 이미 회수한 금액
    scaled: bool = False      # 분할 익절을 했는지
