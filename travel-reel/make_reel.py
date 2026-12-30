#!/usr/bin/env python3
"""Render a "places I went this year" satellite-map reel (1080x1920 MP4).

Input is either
  --timeline Timeline.json   Google Maps Timeline export (Android, iOS or Takeout)
  --places places.csv        date,name[,visits]  (name must exist in regions.csv,
                             or add lat,lon columns)

Everything runs locally; only public NASA GIBS map tiles are downloaded.
Requires: skia-python, numpy, ffmpeg, and a Korean font (--font-dir).
"""
import argparse, collections, csv, datetime as dt, json, math, multiprocessing, os, re, subprocess, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import skia

HERE = os.path.dirname(os.path.abspath(__file__))
W, H, FPS = 1080, 1920, 30
PALETTE = ["#F4DC5C", "#5ED3DF", "#97E28C", "#F2879A", "#A99BF5", "#F6A95B",
           "#D98FF2", "#7FE0C0", "#7FA6F7", "#F7C46C"]
CYAN, CREAM = "#5CC8DC", "#F4E7AE"
GIBS = ("https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/BlueMarble_ShadedRelief_Bathymetry/"
        "default/GoogleMapsCompatible_Level8/{z}/{y}/{x}.jpg")


# ---------- geography ----------
def merc(lat, lon):
    """Web Mercator in [0,1] x [0,1]."""
    s = math.sin(math.radians(lat))
    return (lon + 180) / 360, 0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)


def haversine(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371.0088 * math.asin(math.sqrt(h))


def load_regions():
    with open(os.path.join(HERE, "regions.csv"), encoding="utf-8") as f:
        return [dict(name=r["name"], pos=(float(r["lat"]), float(r["lon"])), kind=r["kind"])
                for r in csv.DictReader(f)]


def classify(pos, regions):
    """Nearest region centre: 40 km limit in Korea, 80 km abroad. None if nothing is close."""
    best = min(regions, key=lambda r: haversine(pos, r["pos"]))
    return best if haversine(pos, best["pos"]) <= (40 if best["kind"] == "kr" else 80) else None


# ---------- input ----------
def _latlng(v):
    if isinstance(v, dict):
        if "latitudeE7" in v:
            return v["latitudeE7"] / 1e7, v["longitudeE7"] / 1e7
        v = v.get("latLng", "")
    m = re.findall(r"-?\d+(?:\.\d+)?", str(v))
    return (float(m[0]), float(m[1])) if len(m) >= 2 else None


def _when(s):
    """Parse an ISO time; UTC stamps (old Takeout) are shifted to Korean time."""
    t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    return t.astimezone(dt.timezone(dt.timedelta(hours=9))) if s.endswith("Z") else t


def timeline_visits(path):
    """Yield (local date, minutes stayed, (lat, lon)) for each recorded stay."""
    def stay(a, b, p):
        a, b = _when(a), _when(b)
        return a.date().isoformat(), (b - a).total_seconds() / 60, p
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict) and "timelineObjects" in data:          # old Takeout
        for o in data["timelineObjects"]:
            v = o.get("placeVisit")
            if v and (p := _latlng(v.get("location", {}))):
                yield stay(v["duration"]["startTimestamp"], v["duration"]["endTimestamp"], p)
        return
    for s in data if isinstance(data, list) else data.get("semanticSegments", []):  # iOS / Android
        v = s.get("visit")
        if v and (p := _latlng(v.get("topCandidate", {}).get("placeLocation"))):
            yield stay(s["startTime"], s["endTime"], p)


def places_from_timeline(path, year, home, regions, min_stay):
    days, unknown = collections.defaultdict(set), 0
    for day, minutes, pos in timeline_visits(path):
        if not day.startswith(str(year)) or minutes < min_stay:
            continue
        r = classify(pos, regions)
        if r is None:
            unknown += 1
        elif r["name"] != home:
            days[r["name"]].add(day)
    if unknown:
        print(f"warning: {unknown} stays matched no region and were left out", file=sys.stderr)
    return [dict(name=n, date=min(d), visits=len(d)) for n, d in days.items()]


def places_from_csv(path):
    with open(path, encoding="utf-8-sig") as f:
        out = []
        for r in csv.DictReader(f):
            p = dict(name=r["name"].strip(), date=r["date"].strip(), visits=int(r.get("visits") or 1))
            if r.get("lat") and r.get("lon"):
                p["pos"] = float(r["lat"]), float(r["lon"])
            out.append(p)
        return out


# ---------- map imagery ----------
def mosaic(z, lat0, lat1, lon0, lon1, cache):
    """Fetch tiles covering the box; return (image, x0, y0, size) in mercator units."""
    n = 2 ** z
    (xa, ya), (xb, yb) = merc(lat1, lon0), merc(lat0, lon1)
    x0, x1, y0, y1 = int(xa * n), int(xb * n), int(ya * n), int(yb * n)
    surf = skia.Surface((x1 - x0 + 1) * 256, (y1 - y0 + 1) * 256)
    os.makedirs(cache, exist_ok=True)

    def get(xy):
        fn = os.path.join(cache, f"{z}_{xy[0]}_{xy[1]}.jpg")
        if not os.path.exists(fn):
            with urllib.request.urlopen(GIBS.format(z=z, x=xy[0], y=xy[1]), timeout=60) as r:
                body = r.read()
            with open(fn, "wb") as f:
                f.write(body)
        return xy, fn
    with ThreadPoolExecutor(8) as pool:
        for (x, y), fn in pool.map(get, [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]):
            surf.getCanvas().drawImage(skia.Image.open(fn), (x - x0) * 256, (y - y0) * 256)
    return surf.makeImageSnapshot().withDefaultMipmaps(), x0 / n, y0 / n, 1 / (n * 256)


# ---------- camera: (cx, cy, scale) with scale = pixels per mercator unit ----------
SAFE = (110, 440, W - 150, 1490)            # keep the action clear of title and footer


def fit(points, min_span_km=120):
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * cy))))
    floor = min_span_km / (40075.017 * math.cos(math.radians(lat)))
    l, t, r, b = SAFE
    s = min((r - l) / max(max(xs) - min(xs), floor), (b - t) / max(max(ys) - min(ys), floor))
    return cx - ((l + r) / 2 - W / 2) / s, cy - ((t + b) / 2 - H / 2) / s, s


def blend(a, b, u):
    s = math.exp(math.log(a[2]) + (math.log(b[2]) - math.log(a[2])) * u)
    k = u if abs(a[2] - b[2]) < 1e-6 * a[2] else (1 / s - 1 / a[2]) / (1 / b[2] - 1 / a[2])
    return a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, s


def ease(u):
    u = max(0.0, min(1.0, u))
    return u * u * u * (u * (6 * u - 15) + 10)


# ---------- drawing ----------
def color(hexa, a=1.0):
    return skia.Color(int(hexa[1:3], 16), int(hexa[3:5], 16), int(hexa[5:7], 16), int(255 * max(0, min(1, a))))


class Pen:
    def __init__(self, font_dir):
        self.faces = {w: skia.Typeface.MakeFromFile(os.path.join(font_dir, f"Pretendard-{w}.otf"))
                      for w in ("Medium", "SemiBold", "Bold", "ExtraBold")}
        if not all(self.faces.values()):
            sys.exit(f"Pretendard fonts not found in {font_dir}")

    def font(self, size, weight="Bold"):
        f = skia.Font(self.faces[weight], size)
        f.setEdging(skia.Font.Edging.kAntiAlias)
        f.setSubpixel(True)
        return f

    def width(self, s, size, weight="Bold"):
        return self.font(size, weight).measureText(s)

    def text(self, c, s, x, y, size, col="#FFFFFF", weight="Bold", align="l", a=1.0, outline=0, spacing=0.0):
        f = self.font(size, weight)
        w = f.measureText(s) + spacing * max(0, len(s) - 1)
        x -= {"l": 0, "c": w / 2, "r": w}[align]
        runs = [(s, x)]
        if spacing:
            runs, px = [], x
            for ch in s:
                runs.append((ch, px))
                px += f.measureText(ch) + spacing
        for t, px in runs:
            if outline:
                c.drawString(t, px, y, f, skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=outline,
                             StrokeJoin=skia.Paint.kRound_Join, Color=color("#05070A", 0.85 * a)))
            else:
                c.drawString(t, px, y + 2, f, skia.Paint(AntiAlias=True, Color=color("#000000", 0.6 * a),
                             MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 5)))
            c.drawString(t, px, y, f, skia.Paint(AntiAlias=True, Color=color(col, a)))
        return w


def petal(a, b, bulge=0.27, n=72):
    """Out and back curves between two mercator points, forming a leaf shape."""
    (ax, ay), (bx, by) = a, b
    dx, dy = bx - ax, by - ay

    def curve(sign):
        mx, my = (ax + bx) / 2 - dy * bulge * 2 * sign, (ay + by) / 2 + dx * bulge * 2 * sign
        t = np.linspace(0, 1, n)[:, None]
        return (1 - t) ** 2 * np.array([ax, ay]) + 2 * t * (1 - t) * np.array([mx, my]) + t ** 2 * np.array([bx, by])
    return np.vstack([curve(+1), curve(-1)[::-1][1:]])


def overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


class Reel:
    def __init__(self, home, places, title, subtitle, year, pen, cache):
        self.home, self.places, self.title, self.subtitle, self.year, self.pen = home, places, title, subtitle, year, pen
        self.hm = merc(*home["pos"])
        for i, p in enumerate(places):
            p["m"], p["color"] = merc(*p["pos"]), PALETTE[i % len(PALETTE)]
            p["path"], p["km"] = petal(self.hm, p["m"], 0.10 if p["kind"] == "world" else 0.27), haversine(home["pos"], p["pos"])
        n = len(places)
        per = max(0.6, min(2.2, 21.0 / n))
        self.intro, self.outro, self.steps, t = 1.3, 4.2, [], 1.3
        for p in places:
            d = per * (1.5 if p["kind"] == "world" else 1.0)
            self.steps.append((t, d))
            t += d
        self.end, self.total = t, t + self.outro
        self.domestic = any(p["kind"] == "kr" for p in places)
        # Overseas trips are framed only while they are being flown, so Korea stays readable.
        self.views, seen = [fit([self.hm])], [self.hm]
        for p in places:
            pts = [tuple(q) for q in p["path"]]
            self.views.append(fit(seen + pts))
            if p["kind"] != "world":
                seen += pts
        self.final = fit(seen) if len(seen) > 1 else self.views[-1]
        world = any(p["kind"] == "world" for p in places)
        self.layers = []
        if world:
            lats, lons = [p["pos"][0] for p in places + [home]], [p["pos"][1] for p in places + [home]]
            self.layers.append(mosaic(6, max(-60, min(lats) - 24), min(75, max(lats) + 18), min(lons) - 24, max(lons) + 24, cache))
        self.layers.append(mosaic(8, 29.5, 42.5, 119.5, 135.5, cache))

    def progress(self, i, t):
        s, d = self.steps[i]
        return max(0.0, min(1.0, (t - s) / d))

    def camera(self, t):
        v = self.views[0]
        for i, (s, d) in enumerate(self.steps):
            if t < s:
                return v
            v = blend(self.views[i], self.views[i + 1], ease((t - s) / (d * 0.45)))
            if i + 1 < len(self.steps) and t < s + d or i + 1 == len(self.steps) and t < s + d * 0.6:
                return v
        s, d = self.steps[-1]
        return blend(self.views[-1], self.final, ease((t - s - d * 0.6) / (d * 0.4 + 1.0)))

    def draw(self, t, c):
        cx, cy, s = self.camera(t)

        def px(m):
            return (m[0] - cx) * s + W / 2, (m[1] - cy) * s + H / 2
        c.clear(color("#04122E"))
        smooth = skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear)
        tone = skia.ColorFilters.Matrix([0.86, 0, 0, 0, -0.02, 0, 0.88, 0, 0, -0.02, 0, 0, 0.92, 0, -0.01, 0, 0, 0, 1, 0])
        for img, x0, y0, u in self.layers:
            l, tp = px((x0, y0))
            c.drawImageRect(img, skia.Rect.MakeXYWH(l, tp, img.width() * u * s, img.height() * u * s), smooth,
                            skia.Paint(ColorFilter=tone))
        for y0, y1, a0, a1 in ((0, 520, 0.72, 0), (1380, H, 0, 0.82)):
            c.drawRect(skia.Rect.MakeLTRB(0, y0, W, y1), skia.Paint(Shader=skia.GradientShader.MakeLinear(
                [(0, y0), (0, y1)], [color("#000A1C", a0), color("#000A1C", a1)])))

        cur = next((i for i in range(len(self.places)) if self.steps[i][0] <= t < sum(self.steps[i])), None)
        km = 0.0
        for i, p in enumerate(self.places):
            u = self.progress(i, t)
            if u <= 0:
                continue
            u = u if u >= 1 else 0.5 * ease(u * 2) if u < 0.5 else 0.5 + 0.5 * ease(u * 2 - 1)
            km += 2 * p["km"] * u
            pts = [px(q) for q in p["path"]]
            k = u * (len(pts) - 1)
            j = int(k)
            head = pts[-1] if j >= len(pts) - 1 else tuple(pts[j][a] + (pts[j + 1][a] - pts[j][a]) * (k - j) for a in (0, 1))
            path = skia.Path()
            path.moveTo(*pts[0])
            for q in pts[1:j + 1]:
                path.lineTo(*q)
            path.lineTo(*head)
            heat = 1.0 if i == cur else max(0.0, 1 - (t - sum(self.steps[i])) / 0.5)

            def stroke(w, col, a, blur=0):
                paint = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=w, Color=color(col, a),
                                   StrokeCap=skia.Paint.kRound_Cap, StrokeJoin=skia.Paint.kRound_Join)
                if blur:
                    paint.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, blur))
                c.drawPath(path, paint)
            keep = 1 if p["kind"] == "kr" or not self.domestic else heat   # overseas lines would cross Korea and the captions
            stroke(9 + 9 * heat, p["color"], (0.28 + 0.42 * heat) * keep, 7 + 6 * heat)
            stroke(3.4 + 3.4 * heat, p["color"], 0.92 * keep)
            if heat > 0:
                stroke(2.6, "#FFFFFF", 0.75 * heat)
            if u >= 0.5:
                c.drawCircle(*px(p["m"]), 5, skia.Paint(AntiAlias=True, Color=color(p["color"])))
            if i == cur:
                c.drawCircle(*head, 24, skia.Paint(AntiAlias=True, Color=color(p["color"], 0.85),
                             MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 12)))
                c.drawCircle(*head, 9.5, skia.Paint(AntiAlias=True, Color=color("#FFFFFF")))
        hx, hy = px(self.hm)
        pulse = 0.5 + 0.5 * math.sin(t * 4.2)
        c.drawCircle(hx, hy, 26 + 8 * pulse, skia.Paint(AntiAlias=True, Color=color("#6FE4FF", 0.75),
                     MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 14)))
        c.drawCircle(hx, hy, 11, skia.Paint(AntiAlias=True, Color=color("#FFFFFF")))
        self.labels(c, px, t, cur)
        self.hud(c, t, cur, km)

    def labels(self, c, px, t, cur):
        taken = []
        jobs = [(self.home["label"], self.hm, True)]
        if cur is not None and self.progress(cur, t) > 0.35:
            jobs.append((self.places[cur]["label"], self.places[cur]["m"], True))
        jobs += [(p["label"], p["m"], False) for i, p in reversed(list(enumerate(self.places)))
                 if i != cur and self.progress(i, t) >= 1]
        for name, m, boxed in jobs:
            size = 32 if boxed else 25
            weight, f = ("Bold" if boxed else "SemiBold"), self.pen
            w, h, (x, y) = f.width(name, size, weight), size * 1.2, px(m)
            pad = 11 if boxed else 3
            if not (-20 < x < W + 20 and 0 < y < H):
                continue
            g = 20 if boxed else 13
            bw, bh = w + 2 * pad, h + (12 if boxed else 0)
            spots = [(x + g, y - bh / 2), (x - g - bw, y - bh / 2), (x - bw / 2, y - g - bh), (x - bw / 2, y + g),
                     (x + g * .8, y + g * .5), (x + g * .8, y - g * .5 - bh), (x - g * .8 - bw, y + g * .5), (x - g * .8 - bw, y - g * .5 - bh)]
            for l, tp in spots:
                box = (l, tp, l + bw, tp + bh)
                if l > 16 and l + bw < W - 16 and 365 < tp and tp + bh < 1572 and not any(overlap(box, b) for b in taken):
                    break
            else:
                if not boxed:
                    continue                       # no room at this zoom level: hide, never overlap
                l, tp = spots[0]
                box = (l, tp, l + bw, tp + bh)
            taken.append(box)
            base = tp + bh / 2 + size * 0.355
            if boxed:
                r = skia.RRect.MakeRectXY(skia.Rect.MakeLTRB(*box), 8, 8)
                c.drawRRect(r, skia.Paint(AntiAlias=True, Color=color("#05080F", 0.88)))
                c.drawRRect(r, skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=2.2, Color=color("#DDE8F2", 0.9)))
                c.drawString(name, l + pad, base, f.font(size, weight), skia.Paint(AntiAlias=True, Color=color("#FFFFFF")))
            else:
                f.text(c, name, l + pad, base, size, "#F2F5F8", weight, outline=6)

    def hud(self, c, t, cur, km):
        f, n = self.pen, len(self.places)
        done = sum(self.progress(i, t) > 0 for i in range(n))
        fin = ease((t - self.end - 0.2) / 0.6)
        f.text(c, "추정 누적 거리", 60, 98, 28, "#C6D2DE", "SemiBold")
        w = f.text(c, f"{round(km):,}", 58, 176, 78, "#FFFFFF", "ExtraBold")
        f.text(c, "km", 58 + w + 10, 176, 40, CYAN)
        f.text(c, self.title, W / 2, 290, 58, align="c")
        f.text(c, self.subtitle, W / 2, 338, 32, CREAM, "SemiBold", "c")
        f.text(c, f"{self.year} TRAVEL LOG", 60, 1604, 25, CYAN, spacing=0.8)
        idle = f"{n}개 지역"
        if t < self.steps[0][0]:
            route, tag = f"{self.home['label']}에서 출발", idle
        elif cur is not None:
            p = self.places[cur]
            route, tag = f"{self.home['label']} ↔ {p['label']}", f"{int(p['date'][5:7]):02d}월 첫 기록"
        else:
            route, tag = "전국을 누빈 1년", idle
        f.text(c, route, 60, 1676, 56)
        f.text(c, tag, W - 60, 1634, 25, "#C6D2DE", "SemiBold", "r")
        f.text(c, f"{done:02d} / {n:02d}", W - 60, 1688, 34, align="r")
        frac = sum(self.progress(i, t) for i in range(n)) / n
        for right, col, a in ((W - 60, "#C9D6E2", 0.45), (60 + (W - 120) * frac, CYAN, 1)):
            if right > 66:
                c.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeLTRB(60, 1712, right, 1721), 4.5, 4.5),
                            skia.Paint(AntiAlias=True, Color=color(col, a)))
        if fin > 0:
            far = max(self.places, key=lambda p: p["km"])
            ranks = sorted({p["visits"] for p in self.places if p["visits"] > 1}, reverse=True)[:3]
            ties = [(v, [p["label"] for p in self.places if p["visits"] == v]) for v in ranks]
            tail = " / ".join(f"{'·'.join(names)} {v}일" for v, names in ties if len(names) <= 2)
            if not tail:
                abroad = sum(p["kind"] == "world" for p in self.places)
                tail = f"국내 {n - abroad}곳" + (f" / 해외 {abroad}곳" if abroad else "")
            f.text(c, f"최장거리 {far['label']} 왕복 {round(2 * far['km']):,} km  ·  {tail}", 60, 1776, 30, "#EDF3F8", "SemiBold", a=fin)
            f.text(c, "지역별 1회 왕복 직선거리 합산 · 실제 주행거리 아님", 60, 1816, 23, "#AEBBC8", "Medium", a=fin)
        f.text(c, "Satellite imagery: NASA GIBS / Blue Marble", W - 60, 1868, 19, "#93A1AF", "Medium", "r")


def cover(reel, text, path):
    """Thumbnail: the finished map with an Instagram-style sticker."""
    surf = skia.Surface(W, H)
    c = surf.getCanvas()
    reel.draw(reel.total, c)
    size, white = 58, skia.Paint(AntiAlias=True, Color=color("#FFFFFF", 0.96))
    w = reel.pen.width(text, size) + 60
    c.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeLTRB((W - w) / 2, 1190, (W + w) / 2, 1294), 20, 20), white)
    c.drawString(text, (W - w) / 2 + 30, 1263, reel.pen.font(size), skia.Paint(AntiAlias=True, Color=color("#0B0D10")))
    surf.makeImageSnapshot().save(path, skia.kPNG)


_REEL = _SURF = None


def _frame(i):
    global _SURF
    _SURF = _SURF or skia.Surface(W, H)
    _REEL.draw(i / FPS, _SURF.getCanvas())
    return _SURF.toarray(colorType=skia.kRGBA_8888_ColorType).tobytes()


def main():
    global _REEL
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--timeline")
    src.add_argument("--places")
    ap.add_argument("--year", type=int, default=dt.date.today().year)
    ap.add_argument("--home", default="서울", help="starting region, as named in regions.csv")
    ap.add_argument("--exclude", default="", help="comma-separated region names to leave out")
    ap.add_argument("--min-stay", type=float, default=60, help="ignore timeline stays shorter than this many minutes")
    ap.add_argument("--subtitle")
    ap.add_argument("--cover", metavar="PNG", help="also write a thumbnail with a caption sticker")
    ap.add_argument("--font-dir", required=True)
    ap.add_argument("--cache", default=os.path.join(HERE, ".tiles"))
    ap.add_argument("--list", action="store_true", help="print the detected places and stop")
    ap.add_argument("--still", type=float, action="append", help="write one PNG at this second instead of a video")
    ap.add_argument("-o", "--out", default="reel.mp4")
    a = ap.parse_args()

    regions = load_regions()
    by_name = {}
    for r in regions:
        by_name.setdefault(r["name"], r)
    if a.home not in by_name:
        sys.exit(f"unknown home region: {a.home}")
    places = places_from_timeline(a.timeline, a.year, a.home, regions, a.min_stay) if a.timeline else places_from_csv(a.places)
    skip = {s.strip() for s in a.exclude.split(",")}
    places = sorted((p for p in places if p["name"] not in skip), key=lambda p: p["date"])
    for p in places:
        r = by_name.get(p["name"])
        if "pos" not in p:
            if r is None:
                sys.exit(f"unknown region '{p['name']}': add it to regions.csv or give lat,lon")
            p["pos"] = r["pos"]
        p["kind"] = r["kind"] if r else ("kr" if 32.5 < p["pos"][0] < 39 and 124 < p["pos"][1] < 132 else "world")
        p["label"] = p["name"]
    short = collections.Counter(p["name"].split("(")[0] for p in places)
    for p in places:
        base = p["name"].split("(")[0]
        if short[base] == 1:
            p["label"] = base                      # 고성(강원) only needs the suffix next to 고성(경남)
    if not places:
        sys.exit("no places found")
    home = dict(by_name[a.home], label=a.home)
    for p in places:
        print(f"{p['date']}  {p['name']}  {p['visits']}일  편도 {haversine(home['pos'], p['pos']):.0f} km")
    print(f"{len(places)} places, {sum(2 * haversine(home['pos'], p['pos']) for p in places):,.0f} km")
    if a.list:
        return
    reel = Reel(home, places, f"{a.year} 나의 여행 기록", a.subtitle or f"{a.home}에서 전국으로", a.year, Pen(a.font_dir), a.cache)
    if a.cover:
        cover(reel, f"{a.year % 100}년 한해 돌아다닌 지역 모아보기", a.cover)
    if a.still:
        surf = skia.Surface(W, H)
        for t in a.still:
            reel.draw(min(t, reel.total) if t >= 0 else reel.total + t, surf.getCanvas())
            surf.makeImageSnapshot().save(f"{os.path.splitext(a.out)[0]}_{t:g}.png", skia.kPNG)
        return
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-r", str(FPS),
                           "-i", "-", "-c:v", "libx264", "-crf", "17", "-preset", "medium", "-pix_fmt", "yuv420p",
                           "-movflags", "+faststart", a.out], stdin=subprocess.PIPE)
    _REEL = reel
    with multiprocessing.get_context("fork").Pool(max(1, (os.cpu_count() or 2) - 1)) as pool:
        for frame in pool.imap(_frame, range(round(reel.total * FPS)), chunksize=2):
            ff.stdin.write(frame)
    ff.stdin.close()
    if ff.wait():
        sys.exit("ffmpeg failed")
    print(f"{a.out}: {reel.total:.1f} s")


if __name__ == "__main__":
    main()
