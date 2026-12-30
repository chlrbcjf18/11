#!/usr/bin/env python3
"""Neon trip reel (1080x1920, 30 fps): dark map, blurred coastline, one colour per trip.

  records.csv   name,start,end[,lat,lon]   (name must exist in regions.csv unless lat,lon are given;
                times are "YYYY-MM-DD[ HH:MM]")
  land.json     list of closed [lon, lat] rings, e.g. Natural Earth 10m land (public domain)
  home          --home LAT,LON, or --home-zone FILE.geojson when only the home town is known

Order of work: 1) drop every record within --erase km of home, 2) group what is farther than
--away km into trips, 3) draw. Nothing is ever drawn inside the erased area, and the home
position is never printed or labelled. --check proves it on the geometry and on the pixels.
"""
import argparse, colorsys, csv, datetime as dt, json, math, multiprocessing, os, subprocess, sys
import numpy as np
import shapely
import skia
from shapely.geometry import Point, shape
from shapely.ops import unary_union
from make_reel import CREAM, FPS, H, W, Pen, blend, color, ease, haversine, load_regions, merc

INTRO, OUTRO, TOTAL = 1.6, 4.4, 28.0
KOREA = [(38.75, 125.7), (33.0, 129.9)]
LAND, SEA, COAST = "#0C1322", "#04060D", "#7FA3CC"


def when(s):
    return dt.datetime.fromisoformat(s if len(s) > 10 else s + " 12:00")


class Home:
    """The area to keep empty. Distances are in km on a local plane around it."""
    def __init__(self, point, zone_file, erase):
        if point:
            self.hub = tuple(map(float, point.split(",")))
            geom = Point(self.hub[1], self.hub[0])
        else:
            with open(zone_file, encoding="utf-8") as f:
                geom = unary_union([shape(x["geometry"]).buffer(0) for x in json.load(f)["features"]])
            self.hub = geom.centroid.y, geom.centroid.x
        self.kx, self.ky = 111.32 * math.cos(math.radians(self.hub[0])), 110.95
        self.geom = shapely.transform(geom, lambda p: (p - [self.hub[1], self.hub[0]]) * [self.kx, self.ky])
        self.erase = erase
        ring = self.geom.buffer(erase, quad_segs=32).exterior.coords
        self.ring = [merc(self.hub[0] + y / self.ky, self.hub[1] + x / self.kx) for x, y in ring]

    def km(self, lat, lon):
        """Distance from the home area (0 inside it)."""
        x, y = (np.asarray(lon) - self.hub[1]) * self.kx, (np.asarray(lat) - self.hub[0]) * self.ky
        return shapely.distance(self.geom, shapely.points(x, y))


def load_trips(path, home, away, year):
    pos = {}
    for r in load_regions():
        pos.setdefault(r["name"], r["pos"])
    with open(path, encoding="utf-8-sig") as f:
        rec = [dict(name=r["name"], a=when(r["start"]), b=when(r["end"]), timed=len(r["start"]) > 10,
                    pos=(float(r["lat"]), float(r["lon"])) if r.get("lat") else pos[r["name"]]) for r in csv.DictReader(f)]
    rec = [r for r in rec if r["a"].year == year]
    n0 = len(rec)
    near_home = [r for r in rec if home.km(*r["pos"]) <= home.erase]
    rec = sorted((r for r in rec if home.km(*r["pos"]) > home.erase), key=lambda r: r["a"])     # step 1
    n1 = len(rec)
    far = [r for r in rec if haversine(home.hub, r["pos"]) > away]                              # step 2
    back = near_home + [r for r in rec if haversine(home.hub, r["pos"]) <= away]

    def returned(p, q):                                 # a record without a time only counts on a day in between
        return any(p["b"] < n["a"] < q["a"] if n["timed"] else p["b"].date() < n["a"].date() < q["a"].date() for n in back)
    trips = []
    for r in far:
        last = trips[-1]["rec"][-1] if trips else None
        if last is None or (r["a"].date() - last["b"].date()).days > 1 or returned(last, r):
            trips.append(dict(rec=[]))
        trips[-1]["rec"].append(r)
    groups = []                                         # repeated destinations fan out instead of piling up
    for t in trips:
        for r in (t["rec"][0], t["rec"][-1]):
            g = next((g for g in groups if haversine(g["pos"], r["pos"]) < 70), None)
            if g is None:
                groups.append(g := dict(pos=r["pos"], ids=[]))
            if id(t) not in g["ids"]:
                g["ids"].append(id(t))

    def fan(t, r):
        g = next(g for g in groups if haversine(g["pos"], r["pos"]) < 70)
        n = len(g["ids"])
        return 0.19 if n == 1 else 0.05 + 0.31 * g["ids"].index(id(t)) / (n - 1)

    for i, t in enumerate(trips):
        t["a"], t["b"] = t["rec"][0]["a"], t["rec"][-1]["b"]
        t["stops"] = [r for k, r in enumerate(t["rec"]) if k == 0 or r["name"] != t["rec"][k - 1]["name"]]
        t["names"] = list(dict.fromkeys(r["name"].split("(")[0] for r in t["stops"]))
        pts = [home.hub] + [s["pos"] for s in t["stops"]] + [home.hub]
        t["km"] = sum(haversine(p, q) for p, q in zip(pts, pts[1:]))
        t["path"], t["cum"], t["near"] = route(pts, home, fan(t, t["rec"][0]), fan(t, t["rec"][-1]))
        t["color"] = neon((i * 7 % len_or(24, trips)) / len_or(24, trips))
    return trips, n0, n1, len(far)


def neon(hue):
    """Saturated colour, lightened until it reads as text on black (deep blues need it)."""
    for light in np.arange(0.58, 0.9, 0.01):
        rgb = colorsys.hls_to_rgb(hue, light, 1.0)
        if sum(w * c ** 2.2 for w, c in zip((0.2126, 0.7152, 0.0722), rgb)) >= 0.27:
            break
    return "#%02X%02X%02X" % tuple(round(c * 255) for c in rgb)


def len_or(n, trips):
    """Hue steps: n when it is enough, else the next count that 7 does not divide."""
    m = max(n, len(trips))
    return m + (m % 7 == 0)


def route(pts, home, first, last):
    """Curved legs in mercator space, distance share along them, and km from the home area."""
    out = []
    for i, (p, q) in enumerate(zip(pts, pts[1:])):
        a, b = np.array(merc(*p)), np.array(merc(*q))
        d = b - a
        bulge = 0.10 if haversine(p, q) > 1500 else first if i == 0 else last if i == len(pts) - 2 else 0.19
        mid = (a + b) / 2 + np.array([-d[1], d[0]]) * bulge * 2
        u = np.linspace(0, 1, 90)[:, None]
        leg = (1 - u) ** 2 * a + 2 * u * (1 - u) * mid + u ** 2 * b
        out.append(leg if not out else leg[1:])
    path = np.vstack(out)
    seg = np.hypot(*np.diff(path, axis=0).T)
    cum = np.concatenate([[0], np.cumsum(seg)]) / seg.sum()
    lon = path[:, 0] * 360 - 180
    lat = np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * path[:, 1]))))
    return path, cum, home.km(lat, lon)


def view(points, box, floor):
    m = np.array([merc(*p) for p in points])
    (x0, y0), (x1, y1), (l, t, r, b) = m.min(0), m.max(0), box
    s = min((r - l) / max(x1 - x0, floor), (b - t) / max(y1 - y0, floor))
    return (x0 + x1) / 2 - ((l + r) / 2 - W / 2) / s, (y0 + y1) / 2 - ((t + b) / 2 - H / 2) / s, s


class Reel:
    def __init__(self, trips, home, land, year, pen):
        self.trips, self.home, self.year, self.pen = trips, home, year, pen
        weight = [1 + 0.16 * (len(t["stops"]) - 1) + (1.3 if t["km"] > 3000 else 0) for t in trips]
        k = (TOTAL - INTRO - OUTRO) / sum(weight)
        self.steps, at = [], INTRO
        for w in weight:
            self.steps.append((at, w * k))
            at += w * k
        self.end = at
        box = (90, 400, W - 90, 1520)
        self.korea = view(KOREA, box, 0)
        self.views = []
        for t in trips:
            pts = [s["pos"] for s in t["stops"]] + [home.hub]
            if t["km"] > 3000:
                self.views.append(view(pts, (190, 470, W - 190, 1440), 0))
            else:                                       # lean towards the trip without losing the country
                near = view(pts, (170, 470, W - 170, 1440), 0.0075)
                for u in np.arange(0.42, -0.01, -0.03):
                    v = blend(self.korea, near, max(0, u))
                    ys = [(merc(q, 127)[1] - v[1]) * v[2] + H / 2 for q in (38.45, 33.2)]
                    if ys[0] > 410 and ys[1] < 1575:
                        break
                self.views.append(v)
        self.o = np.array(merc(36.0, 127.8))            # local origin keeps float32 paths precise
        self.k = 1e4
        with open(land, encoding="utf-8") as f:
            lines = json.load(f)
        self.coast = skia.Path()
        for line in lines:
            q = [(np.array(merc(max(-80, min(80, y)), x)) - self.o) * self.k for x, y in line]
            self.coast.moveTo(*map(float, q[0]))
            for p in q[1:]:
                self.coast.lineTo(*map(float, p))
            self.coast.close()
        self.coast.setFillType(skia.PathFillType.kEvenOdd)

    def camera(self, t):
        v = self.korea
        for (s, d), to in zip(self.steps, self.views):
            if t < s:
                break
            v = blend(v, to, ease((t - s) / (d * 0.5)))
        return blend(v, self.korea, ease((t - self.end) / 1.1))

    def progress(self, i, t):
        s, d = self.steps[i]
        return max(0.0, min(1.0, (t - s) / (d * 0.92)))

    def draw(self, t, c, layer="all"):
        cx, cy, s = self.camera(t)

        def px(m):
            m = np.asarray(m)
            return (m - [cx, cy]) * s + [W / 2, H / 2]
        kmpp = 40075.017 * math.cos(math.radians(self.home.hub[0])) / s
        cur = next((i for i, (a, d) in enumerate(self.steps) if a <= t < a + d), None)
        fin = ease((t - self.end - 0.15) / 0.7)
        zone = skia.Path()
        zone.addPoly([skia.Point(*map(float, px(p))) for p in self.home.ring], True)
        if layer == "zone":
            c.drawPath(zone, skia.Paint(AntiAlias=True, Color=color("#FFFFFF")))
            return
        if layer == "all":
            c.clear(color(SEA))
            m = skia.Matrix()
            m.setScaleTranslate(s / self.k, s / self.k, float((self.o[0] - cx) * s + W / 2), float((self.o[1] - cy) * s + H / 2))
            coast = skia.Path()
            self.coast.transform(m, coast)
            c.drawPath(coast, skia.Paint(AntiAlias=True, Color=color(LAND), MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 3)))
            for w, blur, a in ((12, 11, 0.20), (3.0, 3.4, 0.36)):
                c.drawPath(coast, skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=w, Color=color(COAST, a),
                                             MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, blur)))
            for y0, y1, a0, a1 in ((0, 470, 0.85, 0), (1440, H, 0, 0.9)):
                c.drawRect(skia.Rect.MakeLTRB(0, y0, W, y1), skia.Paint(Shader=skia.GradientShader.MakeLinear(
                    [(0, y0), (0, y1)], [color(SEA, a0), color(SEA, a1)])))

        c.save()
        c.clipPath(zone, skia.ClipOp.kDifference, True)
        done_km, heads = 0.0, []
        for i, tr in enumerate(self.trips):
            u = ease(self.progress(i, t))
            if u <= 0:
                continue
            done_km += tr["km"] * u
            age = t - sum(self.steps[i])
            hot = 1.0 if i == cur else max(0.0, 1 - age / 0.6)
            if tr["km"] > 3000 and i != cur:            # an overseas line would only cut across the country
                if hot <= 0:
                    continue
            clear = tr["near"] > max(self.home.erase + 9, 34 * kmpp)       # leave room for the glow too
            pts, k = px(tr["path"]), np.searchsorted(tr["cum"], u)
            path, pen_down = skia.Path(), False
            for j in range(min(k, len(pts))):
                if clear[j]:
                    (path.lineTo if pen_down else path.moveTo)(*map(float, pts[j]))
                pen_down = bool(clear[j])
            head = np.array([np.interp(u, tr["cum"], pts[:, 0]), np.interp(u, tr["cum"], pts[:, 1])])
            if k < len(pts) and pen_down and clear[k]:
                path.lineTo(*map(float, head))
            show = max(hot, 0.62 * fin)
            for w, blur, a in ((18 + 10 * hot, 16, 0.10 + 0.50 * hot + 0.05 * fin), (7 + 5 * hot, 5, 0.30 + 0.55 * hot + 0.18 * fin), (2.8 + 1.8 * hot, 0, 0.72 + 0.28 * show)):
                p = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=w, Color=color(tr["color"], a),
                               StrokeCap=skia.Paint.kRound_Cap, StrokeJoin=skia.Paint.kRound_Join, BlendMode=skia.BlendMode.kScreen if blur else skia.BlendMode.kSrcOver)
                if blur:
                    p.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, blur))
                c.drawPath(path, p)
            if show > 0:
                c.drawPath(path, skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=1.0 + 0.9 * hot, Color=color("#FFFFFF", 0.85 * hot + 0.30 * fin * (1 - hot)),
                                            StrokeCap=skia.Paint.kRound_Cap, StrokeJoin=skia.Paint.kRound_Join))
            for n, st in enumerate(tr["stops"]):
                if k > (n + 1) * 89:
                    x, y = map(float, px(merc(*st["pos"])))
                    c.drawCircle(x, y, 13, skia.Paint(AntiAlias=True, Color=color(tr["color"], 0.5 * (0.5 + 0.5 * show)),
                                 MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 8)))
                    c.drawCircle(x, y, 5.5, skia.Paint(AntiAlias=True, Color=color("#FFFFFF" if show > .5 else tr["color"])))
            if i == cur and u < 1 and clear[min(k, len(pts) - 1)] and clear[max(k - 1, 0)]:
                heads.append((head, tr["color"]))
        for (x, y), col in heads:
            c.drawCircle(float(x), float(y), 26, skia.Paint(AntiAlias=True, Color=color(col, 0.95), BlendMode=skia.BlendMode.kPlus,
                         MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 14)))
            c.drawCircle(float(x), float(y), 9, skia.Paint(AntiAlias=True, Color=color("#FFFFFF")))
        c.restore()
        if layer == "all":
            self.labels(c, px, t, cur, fin)
            self.hud(c, t, cur, done_km, fin)

    def labels(self, c, px, t, cur, fin):
        jobs, taken = [], []
        if cur is not None:
            tr, u = self.trips[cur], ease(self.progress(cur, t))
            k = np.searchsorted(tr["cum"], u)
            seen = {}
            for n, st in enumerate(tr["stops"]):
                if k > (n + 1) * 89 - 14:
                    seen.setdefault(st["name"].split("(")[0], st["pos"])
            jobs = [(n, p, 36, tr["color"], 1.0) for n, p in seen.items()]
        elif fin > 0:
            seen = {}
            for tr in self.trips:
                for st in tr["stops"]:
                    if tr["km"] <= 3000:
                        seen.setdefault(st["name"].split("(")[0], (st["pos"], tr["color"]))
            jobs = [(n, p, 26, "#F2F6FA", fin) for n, (p, _) in seen.items()]
        for name, pos, size, col, a in jobs:
            x, y = px(merc(*pos))
            w = self.pen.width(name, size)
            for dx, dy in ((18, size * .36), (-18 - w, size * .36), (-w / 2, -20), (-w / 2, 18 + size), (16, -12), (16, 12 + size), (-16 - w, -12), (-16 - w, 12 + size)):
                b = (x + dx - 4, y + dy - size, x + dx + w + 4, y + dy + size * .28)
                if b[0] > 20 and b[2] < W - 20 and not any(b[0] < q[2] and q[0] < b[2] and b[1] < q[3] and q[1] < b[3] for q in taken):
                    taken.append(b)
                    self.pen.text(c, name, x + dx, y + dy, size, col, outline=7, a=a)
                    break

    def hud(self, c, t, cur, km, fin):
        f, n = self.pen, len(self.trips)
        f.text(c, f"{self.year} 나의 여행 지도", W / 2, 150, 46, "#EAF1F8", "Bold", "c")
        num = f"{round(km):,}"
        w = f.width(num, 132, "ExtraBold") + 14 + f.width("km", 52)
        f.text(c, num, (W - w) / 2, 290, 132, "#FFFFFF", "ExtraBold")
        f.text(c, "km", (W + w) / 2 - f.width("km", 52), 290, 52, CREAM)
        f.text(c, "이동 거리 · 들른 곳을 이은 직선 기준", W / 2, 366, 25, "#9FB0C2", "Medium", "c")
        if cur is not None:
            tr = self.trips[cur]
            a, b = tr["a"], tr["b"]
            day = f"{a.month}월 {a.day}일" + ("" if a.date() == b.date() else f" – {b.day}일" if a.month == b.month else f" – {b.month}월 {b.day}일")
            f.text(c, day, 70, 1648, 34, tr["color"], "SemiBold")
            size = 66
            name = " · ".join(tr["names"])
            while f.width(name, size, "ExtraBold") > W - 330:
                size -= 2
            f.text(c, name, 70, 1724, size, "#FFFFFF", "ExtraBold")
            f.text(c, f"{cur + 1:02d} / {n}", W - 70, 1648, 34, "#DDE6EF", "SemiBold", "r")
            f.text(c, f"{round(tr['km']):,} km", W - 70, 1724, 40, "#DDE6EF", "Bold", "r")
        else:
            places = len({x for tr in self.trips for x in tr["names"]})
            days = sum((tr["b"].date() - tr["a"].date()).days + 1 for tr in self.trips)
            if t >= self.end:
                f.text(c, f"여행 {n}번 · {places}곳 · {days}일", W / 2, 1716, 66, "#FFFFFF", "ExtraBold", "c", a=fin)
            else:
                f.text(c, f"집에서 50km 밖으로 떠난 여행 {n}번", W / 2, 1716, 46, "#FFFFFF", "Bold", "c", a=ease(t / 0.6))
        total, x = W - 140, 70.0
        for i, tr in enumerate(self.trips):              # one coloured segment per trip
            seg = total / n
            for col, a, p in (("#FFFFFF", 0.14, 1.0), (tr["color"], 1.0, self.progress(i, t))):
                if p > 0:
                    c.drawRect(skia.Rect.MakeXYWH(x + 1.5, 1766, (seg - 3) * p, 9), skia.Paint(AntiAlias=True, Color=color(col, a)))
            x += seg
        f.text(c, "지도: Natural Earth (퍼블릭 도메인)", W / 2, 1838, 20, "#66758A", "Medium", "c")

    def check(self, times):
        """Count drawn vertices and lit pixels inside the erased area. Both must be 0."""
        a, b = skia.Surface(W, H), skia.Surface(W, H)
        verts = lit = 0
        for t in times:
            for surf, layer in ((a, "routes"), (b, "zone")):
                surf.getCanvas().clear(0)
                self.draw(t, surf.getCanvas(), layer)
            r = a.toarray(colorType=skia.kRGBA_8888_ColorType)[..., :].max(-1)
            z = b.toarray(colorType=skia.kRGBA_8888_ColorType)[..., 3]
            lit += int(((r > 0) & (z == 255)).sum())
            kmpp = 40075.017 * math.cos(math.radians(self.home.hub[0])) / self.camera(t)[2]
            for tr in self.trips:
                drawn = tr["near"][tr["near"] > max(self.home.erase + 9, 34 * kmpp)]
                verts += int((drawn <= self.home.erase).sum())
        return verts, lit


_REEL = _SURF = None


def _frame(i):
    global _SURF
    _SURF = _SURF or skia.Surface(W, H)
    _REEL.draw(i / FPS, _SURF.getCanvas())
    return _SURF.toarray(colorType=skia.kRGBA_8888_ColorType).tobytes()


def _check(t):
    return _REEL.check([t])


def main():
    global _REEL
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("records")
    ap.add_argument("--land", required=True)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--home", help="LAT,LON (never printed)")
    g.add_argument("--home-zone")
    ap.add_argument("--erase", type=float, default=3.0)
    ap.add_argument("--away", type=float, default=50.0)
    ap.add_argument("--year", type=int, default=dt.date.today().year)
    ap.add_argument("--font-dir", required=True)
    ap.add_argument("--still", type=float, action="append", help="write a PNG at this second")
    ap.add_argument("--check", type=int, metavar="N", help="test every Nth frame for anything drawn near home")
    ap.add_argument("-o", "--out", help="write the MP4")
    a = ap.parse_args()
    home = Home(a.home, a.home_zone, a.erase)
    trips, n0, n1, n2 = load_trips(a.records, home, a.away, a.year)
    print(f"records {n0} -> {n1} after erasing near home -> {n2} farther than {a.away:g} km -> {len(trips)} trips")
    for i, t in enumerate(trips, 1):
        print(f"{i:2d} | {t['a']:%m-%d}~{t['b']:%m-%d} | {' → '.join(s['name'].split('(')[0] for s in t['stops'])} | {t['km']:,.0f} km | {t['color']}")
    print(f"total {sum(t['km'] for t in trips):,.0f} km, {len({t['color'] for t in trips})} colours")
    _REEL = reel = Reel(trips, home, a.land, a.year, Pen(a.font_dir))
    pool = multiprocessing.get_context("fork").Pool(max(1, (os.cpu_count() or 2)))
    if a.still:
        for t in a.still:
            surf = skia.Surface(W, H)
            reel.draw(t, surf.getCanvas())
            surf.makeImageSnapshot().save(f"still_{t:05.2f}.png", skia.kPNG)
    if a.check:
        res = pool.map(_check, [i / FPS for i in range(0, round(TOTAL * FPS), a.check)])
        v, p = map(sum, zip(*res))
        print(f"check {len(res)} frames: {v} vertices, {p} pixels inside the erased area")
        if v or p:
            sys.exit("FAILED: something is drawn near home")
    if a.out:
        ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-r", str(FPS),
                               "-i", "-", "-c:v", "libx264", "-crf", "17", "-preset", "medium", "-pix_fmt", "yuv420p",
                               "-movflags", "+faststart", a.out], stdin=subprocess.PIPE)
        for frame in pool.imap(_frame, range(round(TOTAL * FPS)), chunksize=2):
            ff.stdin.write(frame)
        ff.stdin.close()
        if ff.wait():
            sys.exit("ffmpeg failed")
        print(a.out)


if __name__ == "__main__":
    main()
