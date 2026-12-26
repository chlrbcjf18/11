#!/usr/bin/env python3
"""매매 판단 대시보드 서버 (표준 라이브러리만 사용).

  python3 server.py            http://localhost:8000 에서 실시간 모드로 실행
  python3 server.py snapshot   data/*.json 에 현재 시세를 저장 (정적 배포용)

기본은 이 컴퓨터에서만 접속된다. 같은 와이파이의 휴대폰에서 보려면 HOST=0.0.0.0 을 준다.
"""
import json, os, re, sys, threading, time, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))
YAHOO = "https://query1.finance.yahoo.com"
SYMBOL = re.compile(r"^[A-Za-z0-9.^=\-]{1,20}$")
RANGES = {"1d": ("10y", 12), "5m": ("5d", 12)}  # 봉: (조회 기간, 캐시 초)
_cache, _lock = {}, threading.Lock()


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def chart(symbol, interval):
    """야후 응답을 {meta, bars:[[초, 시, 고, 저, 종, 거래량], ...]} 로 줄인다."""
    key, now = (symbol, interval), time.time()
    rng, ttl = RANGES[interval]
    with _lock:
        hit = _cache.get(key)
    if hit and now - hit[0] < ttl:
        return hit[1]
    q = urllib.parse.urlencode({"range": rng, "interval": interval})
    res = get_json(f"{YAHOO}/v8/finance/chart/{urllib.parse.quote(symbol)}?{q}")["chart"]["result"][0]
    m, quote, bars = res["meta"], res["indicators"]["quote"][0], []
    for i, t in enumerate(res.get("timestamp") or []):
        row = [quote[k][i] for k in ("open", "high", "low", "close")]
        if None in row:  # 휴장·결측 봉
            continue
        bars.append([t, *(float(f"{x:.7g}") for x in row), quote["volume"][i] or 0])
    regular = (m.get("currentTradingPeriod") or {}).get("regular") or {}
    out = {
        "symbol": symbol, "name": m.get("shortName") or m.get("longName") or symbol,
        "currency": m.get("currency"), "exchange": m.get("fullExchangeName"),
        "type": m.get("instrumentType"), "gmtoffset": m.get("gmtoffset", 0),
        "open": regular.get("start"), "close": regular.get("end"),
        "fetched": int(now), "bars": bars,
    }
    with _lock:
        _cache[key] = (now, out)
    return out


def search(text):
    q = urllib.parse.urlencode({"q": text, "quotesCount": 6, "newsCount": 0})
    return [{"symbol": x["symbol"], "name": x.get("shortname") or x["symbol"], "exchange": x.get("exchDisp", "")}
            for x in get_json(f"{YAHOO}/v1/finance/search?{q}").get("quotes", []) if x.get("symbol")]


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=ROOT, **k)

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        if not url.path.startswith("/api/"):
            return super().do_GET()
        q = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        try:
            if url.path == "/api/ping":
                return self.reply(200, {"live": True})
            if url.path == "/api/search":
                return self.reply(200, search(q.get("q", "")[:40]))
            if url.path == "/api/chart":
                s, i = q.get("symbol", ""), q.get("interval", "1d")
                if not SYMBOL.match(s) or i not in RANGES:
                    return self.reply(400, {"error": "잘못된 종목 코드 또는 봉 간격"})
                return self.reply(200, chart(s, i))
            self.reply(404, {"error": "없는 주소"})
        except (urllib.error.URLError, OSError, KeyError, TypeError, IndexError, ValueError) as e:
            self.reply(502, {"error": f"시세 조회 실패: {type(e).__name__}"})

    def reply(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def file_name(symbol, interval):
    return re.sub(r"[^A-Za-z0-9]", "_", symbol) + ("" if interval == "1d" else "_5m") + ".json"


def snapshot():
    cfg = json.load(open(os.path.join(ROOT, "symbols.json"), encoding="utf-8"))
    jobs = [(w["symbol"], i) for w in cfg["watch"] for i in RANGES] + [(s, "1d") for s in cfg["market"]]
    os.makedirs(os.path.join(ROOT, "data"), exist_ok=True)

    def one(job):
        try:
            d = chart(*job)
            with open(os.path.join(ROOT, "data", file_name(*job)), "w", encoding="utf-8") as f:
                head = {k: v for k, v in d.items() if k != "bars"}
                rows = ",\n".join(json.dumps(b, separators=(",", ":")) for b in d["bars"])
                f.write(json.dumps(head, ensure_ascii=False)[:-1] + ',"bars":[\n' + rows + "\n]}")
            return f"{job[0]:10} {job[1]}  {len(d['bars'])}봉", True
        except Exception as e:
            return f"{job[0]:10} {job[1]}  실패 {e!r}", False

    with ThreadPoolExecutor(6) as ex:
        results = list(ex.map(one, dict.fromkeys(jobs)))
    print("\n".join(r[0] for r in results))
    return all(r[1] for r in results)


if __name__ == "__main__":
    if sys.argv[1:] == ["snapshot"]:
        sys.exit(0 if snapshot() else 1)
    host, port = os.environ.get("HOST", "127.0.0.1"), int(os.environ.get("PORT", 8000))
    print(f"http://localhost:{port}  (종료: Ctrl+C)")
    ThreadingHTTPServer((host, port), Handler).serve_forever()
