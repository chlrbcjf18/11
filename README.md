# memebot

X 게시물(@Bober_smart, 2026-12-06)에 설명된 자동매매 봇 구조를 그대로 구현한 것.
**기본은 모의매매(paper)이며 실자금 체결 기능은 없다.**

## 구조 (게시물의 6개 모듈)

| 모듈 | 구현 | 파일 |
|---|---|---|
| Scanner | DexScreener 신규 토큰 + 5분 거래량 급증(1시간 평균 대비 3배) 감지. 매수는 하지 않음 | `engine.py` `_scan` |
| Signal context | 직전 1시간 고가 돌파(+0.3%) 시에만 진입, 진입 근거를 로그에 기록 | `engine.py` `_evaluate` |
| Rug check | rugcheck.xyz 위험 항목(danger)·점수·LP 락 비율·보유자 집중도(최대 지갑 10%, 상위 10개 35%, 내부자 10% 상한) 확인. 조회 실패 시에도 진입 거부 | `feeds.py` `rug_check` |
| Position sizing | 계좌 자산 × 12% × 신호강도, 풀 유동성 2% 상한 | `engine.py` `_evaluate` |
| Execution | 슬리피지 1.9% 상한(상수곱 풀 모델), 진입가·청산가·배분금액 기록 | `engine.py` |
| Logs / audit | 모든 결정(SETUP/FILTER/PASS/ENTRY/EXIT)을 `audit.jsonl`에 기록 | `audit.py` |

청산: 추적 손절(이익 +15% 도달 후 최고가 대비 -12%) / 손절 -15% / 거래량 정점 대비 60% 감소 / 유동성 50% 이탈 / 최대 보유 45분.
시세는 5초마다 확인하고, 생성 5분 미만 페어는 후보로 잡지 않는다.

## 실행

```bash
python3 -m memebot --mode paper --equity 126.90 --hours 7   # 실시간 시세 모의매매
python3 -m memebot --mode sim --seed 1                      # 가상 시장으로 로직 검증
python3 -m unittest                                         # 테스트
```

### 내 PC에서 실시간 화면으로 보기

1. [python.org](https://www.python.org/downloads/)에서 Python 3.10 이상 설치 (설치 창에서 "Add python.exe to PATH" 체크)
2. 이 저장소를 내려받아 압축 해제
3. Windows: `run_windows.bat` 더블클릭. 그 외: `python3 -m memebot --mode paper --serve 8080`
4. 브라우저에서 http://localhost:8080 (2초마다 자동 갱신)

화면은 기본적으로 본인 PC에서만 열린다. `--state 파일` 을 주면 껐다 켜도 이어서 실행한다.
PC가 절전에 들어가면 봇도 멈춘다.

설정 변경은 JSON 파일로: `--config my.json` (항목은 `memebot/config.py` 참고).

## 한계 (반드시 읽을 것)

- 게시물의 수익($126.90 → $9,358.10)은 검증 자료가 없고 숫자도 서로 맞지 않는다
  (57건 체결인데 41승 + 19패 = 60건). 이 봇이 그 수익을 낸다는 근거는 없다.
- `sim` 모드는 난수로 만든 가상 시장이다. 거기서 나온 손익은 로직 검증용일 뿐 수익성 지표가 아니다.
- `paper` 모드 체결가는 DexScreener 시세(5초 주기) + 풀 모델 추정치다. 실제 체결은 MEV, 지연,
  세금 토큰, 매도 불가(허니팟) 등으로 더 불리하다.
- 1시간 고가는 GeckoTerminal OHLCV를 먼저 시도하고, 무료 한도에 걸리면 봇이 직접 관측한
  가격 이력(기본 60분 누적 필요)을 쓴다. 즉 시작 후 약 1시간은 진입이 거의 없다.
- 러그체크 통과가 안전을 보장하지 않는다.
