// 모닝 브리핑: 날짜, 현재 위치 날씨, 오늘 일정 3개, 중요한 메일 3개.
// 일정과 메일은 매일 아침 예약 작업이 data.json 에 쓰고, 날씨는 load() 가 30분마다 직접 가져온다.
const M = Modifier, { Normal, SemiBold, Bold } = FontWeight, HOUR = 3600000, mid = Alignment.CenterVertically;
const K = { ground: ColorProvider("#A5DDFE", "#012A3E"), ink: ColorProvider("#012333", "#E5F4FE"), soft: ColorProvider("#204E66", "#A5C0CF"), box: ColorProvider("#7DCFFE", "#003A54"), accent: ColorProvider("#024E6E", "#85D2FE"), onAccent: ColorProvider("#FFFFFF", "#012A3E"), paper: ColorProvider("#FFFFFF", "#EDEDED"), sun: ColorProvider("#DFBB03", "#F3D350") };
const LINKS = ["https://www.google.com/calendar/", "https://calendar.google.com/", "https://mail.google.com/"];

const edge = (W, H) => (W < 150 || H < 130 ? 16 : 20);
const write = (text, size, weight, color, m = M, more) => Text(String(text), m, { fontSize: size, fontWeight: weight, color, letterSpacing: 0, maxLines: 1, overflow: TextOverflow.Ellipsis, ...(more?.maxLines > 1 && size < 20 ? { lineHeight: size * 1.3 } : {}), ...more });
const DAY = 86400000;
const dayAt = (year, month, day) => Date.UTC(year, month - 1, day) / DAY;
const FORMATS = new Map(), formatOf = (locale, options) => { const key = locale + JSON.stringify(options); if (!FORMATS.has(key)) FORMATS.set(key, new Intl.DateTimeFormat(locale, options)); return FORMATS.get(key); };
const dayOf = (when, zone) => {
  const p = {};
  for (const { type, value } of formatOf("en-US", { timeZone: zone, year: "numeric", month: "numeric", day: "numeric" }).formatToParts(new Date(when))) p[type] = +value;
  return dayAt(p.year, p.month, p.day);
};
const partsOf = day => { const d = new Date(day * DAY); return { month: d.getUTCMonth() + 1, n: d.getUTCDate(), weekday: d.getUTCDay() }; };
const midnights = (now, n = 3) => Array.from({ length: n }, (_, i) => { const d = new Date(now); return { at: new Date(d.getFullYear(), d.getMonth(), d.getDate() + i + 1).getTime() + 1000, state: {} }; });
const clock = (ms, zone) => formatOf("en-GB", { timeZone: zone, hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(new Date(ms));

// 하늘 상태
const WET = c => c >= 51 && !(c >= 71 && c <= 77) && c !== 85 && c !== 86;
const skyWord = c => (c === 0 ? "맑음" : c === 1 ? "대체로 맑음" : c === 2 ? "구름 조금" : c === 3 ? "흐림" : c <= 48 ? "안개" : [56, 57, 66, 67].includes(c) ? "어는 비" : c <= 57 ? "이슬비" : c <= 67 ? "비" : c <= 77 ? "눈" : c <= 82 ? "소나기" : c <= 86 ? "소낙눈" : "뇌우");
const oval = (x, y, w, h, color) => d => d.drawOval({ color, topLeft: Offset(x, y), size: Size(w, h) });
const cloud = (x, y, w, color) => { const r = (left, top, wide, high = wide) => Rect(x + w * left, y + w * top, x + w * (left + wide), y + w * (top + high)); return d => d.drawPath({ color, path: Path().addRect(r(0.15, 0.2, 0.7, 0.3)).addOval(r(0, 0.2, 0.3)).addOval(r(0.7, 0.2, 0.3)).addOval(r(0.16, 0, 0.42)).addOval(r(0.48, 0.08, 0.32)) }); };
const skyPic = (R, code, day) => Canvas(M.size(R, R).semantics({ contentDescription: skyWord(code) }), d => (code >= 51
  ? [cloud(0, R * 0.08, R, K.paper), ...[0.25, 0.5, 0.75].map((x, i) => WET(code) ? oval(R * x - 2, R * (0.64 + (i % 2) * 0.1), 4, R * 0.2, K.accent) : oval(R * x - 3, R * (0.66 + (i % 2) * 0.12), 6, 6, K.accent))]
  : code >= 3 ? [cloud(0, R * 0.2, R, K.paper)]
    : [oval(code === 2 ? R * 0.3 : R * 0.1, R * 0.1, R * 0.8 * (code === 2 ? 0.85 : 1), R * 0.8 * (code === 2 ? 0.85 : 1), day ? K.sun : K.paper), code === 2 ? cloud(0, R * 0.42, R * 0.8, day ? K.paper : K.box) : null]).forEach(part => part && part(d)));

// 자료 읽기
const text = v => (typeof v === "string" ? v.trim() : "");
const list = v => (Array.isArray(v) ? v : []).filter(x => x && typeof x === "object").slice(0, 3);
const linkOf = v => { const u = text(v); return LINKS.some(start => u.startsWith(start)) ? u : null; };
const get = async url => { const r = await fetch(url); if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); };
// 위젯은 GPS 를 읽을 수 없어서 인터넷 접속 주소로 도시를 추정한다.
const whereAmI = async () => {
  try {
    const p = await get("https://ipwho.is/");
    if (p.success === false || typeof p.latitude !== "number" || !text(p.city)) throw new Error("no place");
    return { lat: p.latitude, lon: p.longitude, city: text(p.city), land: text(p.country_code) };
  } catch (e) {
    const p = await get("https://get.geojs.io/v1/ip/geo.json");
    if (!text(p.city) || isNaN(+p.latitude)) throw new Error("no place");
    return { lat: +p.latitude, lon: +p.longitude, city: text(p.city), land: text(p.country_code) };
  }
};
const koreanName = async p => {
  try {
    const found = (await get("https://geocoding-api.open-meteo.com/v1/search?name=" + encodeURIComponent(p.city) + "&count=5&language=ko")).results ?? [];
    const far = r => Math.abs(r.latitude - p.lat) + Math.abs(r.longitude - p.lon);
    const best = found.filter(r => r.country_code === p.land && far(r) < 1).sort((a, b) => far(a) - far(b))[0];
    return best ? best.name.replace(/(특별자치시|특별시|광역시)$/, "") : p.city;
  } catch (e) { return p.city; }
};
// 직접 입력한 지역 찾기(OpenStreetMap). 역이나 건물은 버리고 행정구역만 받는다.
const CITIES = ["서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "제주"], MAIN = ["city", "county", "borough", "town"], AREAS = [...MAIN, "village", "municipality", "suburb", "quarter", "legal", "state", "province"];
const shortArea = v => v.replace(/(특별자치시|특별자치도|특별시|광역시)$/, "").replace(/^(경상|전라|충청)([남북])도$/, (all, a, b) => a[0] + b).replace(/^(경기|강원)도$/, "$1");
// 무료 검색 서버라서 요청 사이를 1초 넘게 띄우고, 거절되면 한 번만 다시 묻는다.
const ask = async url => { try { return await get(url); } catch (e) { await sleep(1500); return get(url); } };
const findPlace = async words => {
  const last = words.split(" ").pop();
  // "안동", "구리", "양구" 처럼 두 글자 이름은 시·군·구를 붙인 이름부터 찾는다.
  const ends = CITIES.includes(words) || (last.length > 2 && /[시군구읍면동리도]$/.test(last)) ? [""] : ["시", "군", "구", ""];
  for (const end of ends) {
    if (end !== ends[0]) await sleep(1100);
    const found = list(await ask("https://nominatim.openstreetmap.org/search?format=jsonv2&limit=3&countrycodes=kr&accept-language=ko&q=" + encodeURIComponent(words + end)));
    const r = found.find(x => (end ? MAIN : AREAS).includes(x.addresstype) && (end ? text(x.name) === last + end : text(x.name).startsWith(last)) && !isNaN(+x.lat) && !isNaN(+x.lon));
    if (r) {
      const name = shortArea(text(r.name)), above = text(r.display_name).split(", ").slice(1).filter(x => x !== "대한민국" && !/^\d+$/.test(x)), next = above.find(x => /[시군구]$/.test(x)) ?? above[above.length - 1];
      return { lat: +r.lat, lon: +r.lon, city: name, land: "KR", name: CITIES.includes(name) || !next ? name : shortArea(next) + " " + name };
    }
  }
  throw new Error("지역을 찾지 못했습니다");
};
const weather = async ctx => {
  const s = ctx.state;
  let p = s.spot;
  if (!s.picked) try { const q = await whereAmI(); p = p && p.city === q.city ? { ...q, name: p.name } : { ...q, name: await koreanName(q) }; } catch (e) { if (!p) throw e; }
  s.spot = p;
  const d = await get("https://api.open-meteo.com/v1/forecast?latitude=" + p.lat.toFixed(2) + "&longitude=" + p.lon.toFixed(2) + "&current=temperature_2m,weather_code,is_day&hourly=temperature_2m&daily=temperature_2m_max&forecast_days=2&timezone=auto&timeformat=unixtime");
  if (typeof d?.current?.temperature_2m !== "number" || !Array.isArray(d.daily?.time)) throw new Error("weather form");
  s.w = { at: ctx.now, temp: d.current.temperature_2m, code: d.current.weather_code ?? 3, day: d.current.is_day === 1, highs: d.daily.time.map((t, i) => [t * 1000, d.daily.temperature_2m_max[i]]), hours: (d.hourly?.time ?? []).map((t, i) => [t * 1000, d.hourly.temperature_2m[i]]).filter(h => typeof h[1] === "number") };
};

const WAIT = DAY, OLD = 2 * WAIT + HOUR;

widget = {
  initialState: { at: 0, events: [], total: 0, mails: [], spot: null, w: null, picked: false },
  refreshMinutes: 30,
  async load(ctx) {
    const s = ctx.state, d = storage.get("data", null), at = d && typeof d.at === "string" ? Date.parse(d.at) : NaN;
    s.at = isNaN(at) ? 0 : at;
    s.events = list(d?.events).filter(e => text(e.title)).map(e => ({ time: text(e.time), title: text(e.title), url: linkOf(e.url) }));
    s.total = typeof d?.eventCount === "number" ? d.eventCount : s.events.length;
    s.mails = list(d?.mails).filter(m => text(m.from)).map(m => ({ from: text(m.from), summary: text(m.summary), url: linkOf(m.url) }));
    // 날씨를 못 가져와도 일정과 메일은 저장되어야 하므로 오류를 여기서 멈춘다. 오래된 날씨는 화면에 경과 시간이 나온다.
    try { await weather(ctx); } catch (e) { console.log("weather: " + e.message); }
  },
  actions: {
    // 지역을 누르면 앱의 입력 창이 열린다. "자동"이라고 쓰면 인터넷 주소 추정으로 돌아간다.
    async place(ctx, a) {
      const words = text(a.text).replace(/\s+/g, " ").slice(0, 40);
      ctx.state.picked = words !== "자동";
      ctx.state.spot = ctx.state.picked ? await findPlace(words) : null;
      await weather(ctx);
    },
  },
  timeline(ctx) {
    const s = ctx.state, at = midnights(ctx.now, 2).map(x => x.at), today = at[0] - 1000 - DAY;
    for (const e of s.events) if (/^\d\d:\d\d$/.test(e.time)) at.push(today + (+e.time.slice(0, 2) * 60 + +e.time.slice(3) + 1) * 60000);
    if (s.at) at.push(s.at + OLD, s.at + OLD + DAY);
    if (s.w) at.push(s.w.at + 3 * HOUR, s.w.at + 6 * HOUR);
    return [...new Set(at)].filter(t => t > ctx.now && t < ctx.now + 2 * DAY).sort((a, b) => a - b).map(t => ({ at: t, state: {} }));
  },
  render(ctx) {
    const f = ctx.size, [baseW, baseH] = { small: [179, 204], wide: [374, 204], tall: [179, 419], large: [374, 419] }[f];
    // 칸이 보통 휴대폰보다 크면 글자, 그림, 간격을 같은 비율 k 로 키운다. 아래의 치수는 모두 키우기 전 값이다.
    const k = Math.max(1, Math.min(2.2, ctx.width / baseW, ctx.height / baseH)), W = ctx.width / k, H = ctx.height / k;
    const say = (words, size, ...rest) => write(words, size * k, ...rest), inset = p => (typeof p === "number" ? p * k : Object.fromEntries(Object.entries(p).map(([side, v]) => [side, v * k])));
    const s = ctx.state, w = s.w, E = edge(W, H), fs = ctx.fontScale, now = ctx.now, zone = ctx.timeZone;
    const small = f === "small", wide = f === "wide", tall = f === "tall", large = f === "large", flat = wide && H < 160;
    const wOf = t => [...String(t)].reduce((sum, c) => sum + (c > "\u2E7F" ? 0.94 : /[0-9A-Z@%&]/.test(c) ? 0.62 : /[ .,:·'|()°-]/.test(c) ? 0.4 : 0.56), 0);
    const lines = (t, z, room, most) => (whole(t, z, room) ? 1 : Math.max(2, Math.min(most, Math.ceil(wOf(t) * z * fs * 1.15 / room))));
    const whole = (t, z, room) => wOf(t) * z * fs * 1.06 <= room;
    const lh = z => z * 1.32 * fs, one = z => z * 1.2 * fs;
    const deg = t => Math.round(t) + "°";

    // 날짜와 요일
    const today = dayOf(now, zone), p = partsOf(today), week = "일월화수목금토"[p.weekday], dateLong = p.month + "월 " + p.n + "일 " + week + "요일", dateShort = p.month + "월 " + p.n + "일 (" + week + ")";
    // 날씨
    const waited = w ? now - w.at : 0, lateWeather = w && waited >= 3 * HOUR ? (waited < DAY ? Math.floor(waited / HOUR) + "시간 전" : Math.floor(waited / DAY) + "일 전") : "";
    const high = w ? (w.highs.filter(h => h[0] <= now).pop() ?? w.highs[0])?.[1] : null;
    const highWord = typeof high === "number" ? "최고 " + deg(high) + "C" : "", spot = s.spot ? s.spot.name + (s.picked ? "" : " 부근") : "지역 입력";
    const tap = m => m.clickable(action("place")), pin = (node, m = M) => Row(m, { verticalAlignment: mid, horizontalArrangement: Arrangement.spacedBy(4 * k) }, Icon("mapPin", M.size(14 * k), { tint: K.accent, contentDescription: "지역 바꾸기" }), node);
    const temp = (z, m) => say(w ? deg(w.temp) + "C" : "날씨 준비 중", w ? z : 15, Bold, K.ink, m, w ? {} : { maxLines: 2 });
    const tempSize = (room, R, most) => [34, 28, 20].find(z => z <= most && whole(w ? deg(w.temp) + "C" : "", z, room - R - 8)) ?? 17;
    const sky = R => (w ? skyPic(R * k, w.code, w.day) : null);
    const skyLine = w ? skyWord(w.code) + (highWord ? " · " + highWord : "") : "";
    const placeLine = [lateWeather, spot].filter(x => x).join(" · ");

    // 일정과 메일을 한 목록으로
    const age = s.at ? now - s.at : 0, old = s.at && age >= OLD ? Math.floor(age / DAY) + "일 전" : "";
    const fresh = s.at && dayOf(s.at, zone) === today, clockNow = clock(now, zone);
    const nextUp = s.events.findIndex(e => /^\d\d:\d\d$/.test(e.time) && e.time >= clockNow);
    const rowsAt = (z, room) => {
      const rows = [], stack = !flat && room < 170 * fs, zh = large ? 15 : 13, most = stack ? 5 : 3;
      const head = words => !flat && rows.push({ head: true, h: one(zh) + 5, node: m => Box(m, { contentAlignment: Alignment.BottomStart }, say(words, zh, SemiBold, K.accent, M.padding(inset({ bottom: 2 })))) });
      const plain = (icon, words) => rows.push({ h: Math.max(36, lh(z) * lines(words, z, room - 32, 2) + 16), node: m => Row(m, { verticalAlignment: mid, horizontalArrangement: Arrangement.spacedBy(8 * k) }, Icon(icon, M.size(20 * k), { tint: K.accent }), say(whole(words, z, room - 32) ? words : words.replace(/(일정|메일) /, "$1\n"), z, SemiBold, K.ink, M.weight(1), { maxLines: 2 })) });
      if (!fresh) plain("calendar", stack ? "일정 업데이트 전" : "오늘 일정 업데이트 전");
      else if (!s.events.length) plain("calendar", "오늘 일정 없음");
      else {
        const part = s.total > s.events.length ? " " + s.total + "건 중 " + s.events.length : "";
        head(whole("오늘 일정" + part, zh, room) ? "오늘 일정" + part : "일정" + part);
        s.events.forEach((e, i) => {
          const tw = z * 3.1 * fs, tone = i === nextUp ? K.accent : K.ink, time = m => say(e.time, z, Bold, tone, m, { fontFeatureSettings: "tnum" }), title = m => say(e.title, z, i === nextUp ? SemiBold : Normal, K.ink, m, { maxLines: most });
          rows.push(stack
            ? { url: e.url, h: lh(z) * (1 + lines(e.title, z, room, most)) + 8, node: m => Column(m, { verticalArrangement: Arrangement.Center }, time(M), title(M)) }
            : { url: e.url, h: Math.max(34, lh(z) * lines(e.title, z, room - tw - 8, most) + 12), node: m => Row(m, { verticalAlignment: mid, horizontalArrangement: Arrangement.spacedBy(8 * k) }, time(M.width(tw * k)), title(M.weight(1))) });
        });
      }
      if (!s.at) plain("email", "메일 업데이트 전");
      else if (!s.mails.length) plain("email", old ? "메일 " + old + " 기준" : stack ? "중요 메일 없음" : "중요한 메일 없음");
      else {
        head("중요한 메일" + (old ? " · " + old : ""));
        s.mails.forEach(x => {
          rows.push({ url: x.url, h: Math.max(34, one(z) + lh(z) * (x.summary ? lines(x.summary, z, room, most) : 0) + 6), node: m => Column(m, { verticalArrangement: Arrangement.Center }, say(x.from, z, SemiBold, K.ink), x.summary ? say(x.summary, z, Normal, K.soft, M, { maxLines: most }) : null) });
        });
      }
      return rows;
    };
    // 화면에 온전히 들어가는 k개 행이 목록 높이를 나눠 갖는다. 나머지는 스크롤.
    const listOf = (all, high, m) => {
      // 제목과 첫 행이 함께 들어가지 않으면 제목을 빼고 첫 행을 온전히 보여 준다.
      const rows = all[0].head && all[0].h + all[1].h > high && all[1].h <= high ? all.slice(1) : all;
      let k = 0, sum = 0; while (k < rows.length && (k === 0 || sum + rows[k].h <= high)) sum += rows[k++].h;
      if (k > 1 && k < rows.length && rows[k - 1].head) sum -= rows[--k].h;
      sum = Math.max(sum, ...rows.map(r => Math.min(r.h, high)));
      return LazyColumn(m, itemsIndexed(rows, { key: i => "r" + i }, (i, r) => { const box = M.fillMaxWidth().fillParentMaxHeight(r.h / sum); return r.node(r.url ? box.clickable(openUrl(r.url)) : box); }));
    };

    // 남는 자리에는 앞으로 12시간 기온
    const ahead = w ? w.hours.filter(h => h[0] > now - HOUR).slice(0, 13) : [];
    const chartBox = (room, tallness) => {
      const zc = room < 130 ? 13 : 15, picks = room < 200 ? [0, ahead.length - 1] : [0, 4, 8, ahead.length - 1], hour = ms => +clock(ms, zone).slice(0, 2) + "시";
      return Column(M.height(tallness * k).fillMaxWidth().background(K.box, RoundedCornerShape(16 * k)).padding(inset({ horizontal: room < 130 ? 10 : 14, vertical: 12 })), say(room < 130 ? "기온 변화" : room < 200 ? "12시간 기온" : "앞으로 12시간 기온", zc, SemiBold, K.ink),
        Spacer(M.height(8 * k)), Chart(M.weight(1).fillMaxWidth(), { type: "line", data: ahead.map(h => h[1]), color: K.accent, smooth: true, xAxis: false, yAxis: false, lineWidth: 3 * k, mark: { at: 0, dot: 8 * k } }), Spacer(M.height(8 * k)),
        Row(M.fillMaxWidth(), { horizontalArrangement: Arrangement.SpaceBetween }, picks.map(i => Column({ horizontalAlignment: i === 0 ? Alignment.Start : i === ahead.length - 1 ? Alignment.End : Alignment.CenterHorizontally, verticalArrangement: Arrangement.spacedBy(4 * k) }, say(hour(ahead[i][0]), zc, Normal, K.soft), say(deg(ahead[i][1]), zc, SemiBold, K.ink)))));
    };

    const root = child => MaterialTheme({ colorScheme: { primary: K.accent, onPrimary: K.onAccent } }, Surface({ color: K.ground, contentColor: K.ink }, child));

    if (wide) {
      const lw = Math.round(W * (W < 330 ? 0.48 : 0.45)), left = lw - E - 4, right = W - lw - E - 8, R = flat ? 0 : W < 330 || H < 190 ? 28 : 56, roomy = H >= 190;
      const zd = roomy && whole("12월 25일", 20, left) ? 20 : 15, day = flat ? (whole(dateShort, 15, left) ? dateShort : p.n + "일 " + week + "요일") : whole(dateLong, zd, left) ? dateLong : dateLong.replace("일 ", "일\n");
      const short = w ? skyWord(w.code) + " " + deg(high ?? w.temp) : "", words = flat ? (whole(highWord, 13, left - 18) ? highWord : short) : skyLine;
      const lead = Column(M.width(lw * k).fillMaxHeight().padding(inset({ start: E, end: 4, top: flat ? 12 : E, bottom: flat ? 12 : E })),
        say(day, zd, Bold, K.ink, M, { maxLines: flat ? 1 : 2 }), Spacer(M.weight(1)),
        Column(tap(M.fillMaxWidth()),
          Row({ verticalAlignment: mid, horizontalArrangement: Arrangement.spacedBy(8 * k) }, flat ? null : sky(R), temp(flat ? 20 : tempSize(left, R, 28), M.weight(1))),
          w ? (roomy ? say(words, 15, SemiBold, K.ink, M.padding(inset({ top: 2 })), { maxLines: 2 }) : pin(say(words, 13, SemiBold, K.ink, M.weight(1), { maxLines: flat ? 1 : 2 }), M.padding(inset({ top: 2 })))) : null,
          roomy || !w ? pin(say(placeLine, 13, Normal, K.soft, M.weight(1), { maxLines: 2 }), M.padding(inset({ top: 4 }))) : null));
      const pad = flat ? 10 : E - 6;
      return root(Row(M.fillMaxSize(), lead, listOf(rowsAt(right < 140 || flat ? 13 : 15, right), H - 2 * pad, M.weight(1).fillMaxHeight().padding(inset({ start: 8, end: E, top: pad, bottom: pad })))));
    }

    const I = W - 2 * E, zd = large ? (whole(dateLong, 28, I) ? 28 : 20) : 17, zm = large ? 15 : 13;
    const dateWords = whole(dateLong, zd, I) ? dateLong : dateShort, zd2 = [zd, 17, 15, 13].find(q => whole(dateWords, q, I)) ?? 13;
    const beside = large && I >= 300 * fs, R = large ? 56 : I < 128 ? 28 : 36, topZ = large ? 34 : I < 110 ? 20 : 28, zt = beside ? 34 : tempSize(I, R + (large ? 4 : 0), topZ);
    // 가장 작은 칸에서는 하늘 그림이 상태를 보여 주므로 최고 기온만 쓴다.
    const smallSky = highWord && !whole(skyLine, zm, I - 18) ? highWord : skyLine;
    const metaH = beside ? 0 : !w ? lh(zm) : lh(zm) * (lines(small ? smallSky : skyLine, zm, small ? I - 18 : I, 2) + (small ? 0 : lines(placeLine, zm, I - 18, 2))) + 4;
    const rowH = Math.max(R, lh(topZ)), row = Row(M.fillMaxWidth().height(rowH * k), { verticalAlignment: mid, horizontalArrangement: Arrangement.spacedBy(k * (large ? 12 : 8)) },
      large ? sky(R) : null, temp(zt, beside ? M : M.weight(1)),
      beside && w ? Column(M.weight(1), { horizontalAlignment: Alignment.End, verticalArrangement: Arrangement.spacedBy(4 * k) }, say(skyLine, 17, SemiBold, K.ink), pin(say(placeLine, 15, Normal, K.soft))) : null,
      large ? null : sky(R));
    const meta = beside ? null : !w ? pin(say(spot, zm, Normal, K.soft, M.weight(1))) : small ? pin(say(smallSky, zm, SemiBold, K.ink, M.weight(1), { maxLines: 2 }))
      : [say(skyLine, zm, SemiBold, K.ink, M, { maxLines: 2 }), pin(say(placeLine, zm, Normal, K.soft, M.weight(1), { maxLines: 2 }), M.padding(inset({ top: 4 })))];
    const headH = one(zd2) + 6 + rowH + metaH + 10, room = H - headH - E - 10, sumOf = r => r.reduce((sum, x) => sum + x.h, 0);
    // 큰 칸에서는 6개가 모두 들어가면 17, 아니면 15 크기로 쓴다.
    const rows = large ? [17, 15].map(z => rowsAt(z, I)).find((r, i) => i || sumOf(r) <= room) : rowsAt(I < 128 ? 13 : 15, I), need = sumOf(rows);
    const chart = !small && ahead.length > 9 && room - need >= 140 * Math.max(1, fs * 0.9);
    // 일정과 메일이 적은 날: 남는 자리는 그래프가 아니라 날짜, 날씨, 일정 글자를 키우는 데 쓴다.
    const chartH = Math.max(130 * Math.max(1, fs), H * 0.3);
    if (chart && beside) {
      const RB = 64, zb = 42, side = I - RB - 20 - wOf("-14°C") * zb * fs * 1.06, end = { maxLines: 2, textAlign: TextAlign.End };
      // 들어가는 것 중 가장 큰 글자를 고른다. q: 하늘과 최고 기온, p: 지역, z: 일정과 메일
      for (const [q, p, z] of [[20, 17, 24], [20, 17, 20], [17, 15, 20], [15, 13, 20]]) {
        // 지역 이름이 길어져도 누르는 자리가 움직이지 않도록 날씨 줄의 높이를 고정한다.
        const bigRows = rowsAt(z, I), bigNeed = sumOf(bigRows), skyH = Math.max(RB, lh(zb), 2 * lh(q) + (side >= p * 6.6 * fs ? 1 : 2) * lh(p) + 8);
        if (side < q * 5.3 * fs || !whole(dateLong, 30, I) || one(30) + 24 + skyH + bigNeed + chartH + 2 * E > H) continue;
        return root(Column(M.fillMaxSize().padding(inset(E)), say(dateLong, 30, Bold, K.ink), Spacer(M.height(6 * k)),
          Row(tap(M.fillMaxWidth().height(skyH * k)), { verticalAlignment: mid, horizontalArrangement: Arrangement.spacedBy(10 * k) }, sky(RB), temp(zb, M),
            Column(M.weight(1), { horizontalAlignment: Alignment.End, verticalArrangement: Arrangement.spacedBy(4 * k) }, say(skyWord(w.code), q, SemiBold, K.ink, M, end), highWord ? say(highWord, q, SemiBold, K.ink, M, end) : null, pin(say(placeLine, p, Normal, K.soft, M, end)))),
          Spacer(M.height(10 * k)), listOf(bigRows, bigNeed, M.weight(1).fillMaxWidth()), Spacer(M.height(8 * k)), chartBox(I, chartH)));
      }
    }
    return root(Column(M.fillMaxSize().padding(inset({ horizontal: E, top: E, bottom: chart ? E : 10 })),
      say(dateWords, zd2, Bold, K.ink), Spacer(M.height(6 * k)), Column(tap(M.fillMaxWidth()), row, meta), Spacer(M.height(10 * k)),
      chart ? [listOf(rows, need, M.weight(1).fillMaxWidth()), Spacer(M.height(8 * k)), chartBox(I, Math.min(room - need - 18, chartH))] : listOf(rows, room, M.weight(1).fillMaxWidth())));
  },
};
