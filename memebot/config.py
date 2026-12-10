import json
from dataclasses import dataclass, fields


@dataclass
class Config:
    chain: str = "solana"
    poll_sec: int = 5                  # 시세 확인 주기(초)
    discover_sec: int = 20             # 신규 토큰 목록 조회 주기(초)

    # Scanner: 신규 페어 / 거래량 급증 감지 (매수는 하지 않음)
    new_pair_max_age_min: float = 60.0
    min_pair_age_min: float = 5.0      # 생성 직후 이 시간 동안은 후보로 잡지 않음
    surge_mult: float = 3.0            # 5분 거래량 >= 직전 1시간 5분평균 x 배수
    min_vol_m5_usd: float = 3000.0
    max_watch: int = 90
    watch_ttl_min: float = 180.0

    # Signal: 1시간 고가 돌파
    breakout_buffer: float = 0.003     # 고가 대비 +0.3% 이상
    min_history_min: float = 60.0      # 자체 관측 이력이 이만큼 쌓여야 자체 고가 사용
    setup_ttl_min: float = 30.0        # 이 시간 내 돌파 없으면 PASS
    cooldown_min: float = 60.0

    # Rug check / 유동성 락
    min_liquidity_usd: float = 15000.0
    min_lp_locked_pct: float = 80.0
    max_rug_score: float = 30.0        # rugcheck score_normalised 상한
    max_top_holder_pct: float = 10.0   # 최대 보유 지갑 1개 비중 상한 (풀·락커 제외)
    max_top10_pct: float = 35.0        # 상위 10개 지갑 합계 상한 (풀·락커 제외)
    max_insider_pct: float = 10.0      # 내부자로 표시된 지갑 합계 상한

    # Position sizing: 계좌 자산 비례
    risk_frac: float = 0.12            # 자산 대비 1회 최대 배분
    max_pool_frac: float = 0.02        # 풀 유동성 대비 상한
    max_positions: int = 5
    min_order_usd: float = 5.0

    # Execution
    max_slippage: float = 0.019        # 1.9% 상한
    fee_pct: float = 0.003             # DEX 수수료 가정 (편도)

    # Exit
    take_profit_pct: float = 0.0       # 전량 고정 익절. 0이면 사용 안 함
    scale_out_pct: float = 0.12        # 이익이 이만큼 나면 일부를 먼저 판다 (분할 익절). 0이면 사용 안 함
    scale_out_frac: float = 0.5        # 분할 익절 때 파는 비율
    trail_arm_pct: float = 0.15        # (분할 익절을 안 쓸 때) 이익이 이만큼 나면 추적 손절 가동
    trail_pct: float = 0.20            # 최고가 대비 이만큼 내리면 청산. 분할 익절 뒤 남은 물량에 적용
    stop_loss_pct: float = 0.15
    volume_drop_exit: float = 0.75     # 진입 후 최대 5분 거래량 대비 75% 감소 시 청산
    volume_exit_losing_only: bool = True  # 거래량 감소 청산은 손실 중일 때만 (이익 중이면 계속 보유)
    min_hold_min: float = 8.0
    max_hold_min: float = 180.0
    liq_drop_exit: float = 0.50        # 유동성 50% 이탈 시 긴급 청산
    max_missing_ticks: int = 5         # 시세 연속 누락 시 전손 처리

    @classmethod
    def load(cls, path=None):
        cfg = cls()
        if path:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            known = {f.name for f in fields(cls)}
            for k, v in data.items():
                if k not in known:
                    raise ValueError(f"unknown config key: {k}")
                setattr(cfg, k, v)
        return cfg
