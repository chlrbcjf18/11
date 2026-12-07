import json
import time


class Audit:
    """모든 의사결정을 JSONL + 콘솔에 남긴다."""

    def __init__(self, path=None, echo=True):
        self.path = path
        self.echo = echo
        self.seq = 0
        self.entries = []
        self._fh = open(path, "a", encoding="utf-8") if path else None

    def log(self, ts, kind, symbol="", msg="", **data):
        self.seq += 1
        rec = {"seq": self.seq, "ts": round(ts, 1),
               "time": time.strftime("%H:%M:%S", time.gmtime(ts)),
               "kind": kind, "symbol": symbol, "msg": msg, **data}
        self.entries.append(rec)
        if self._fh:
            self._fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            self._fh.flush()
        if self.echo:
            print(f"[{rec['time']}] #{self.seq:<4} {kind:<7} {symbol:<10} {msg}")
        return rec

    def close(self):
        if self._fh:
            self._fh.close()
