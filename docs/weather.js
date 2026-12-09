/* 연곡해변 날씨 예보.
   Open-Meteo(https://open-meteo.com, CC BY 4.0)의 일별 예보를 화면을 연 브라우저가 직접 읽는다.
   가입이나 키가 필요 없고, 오늘부터 16일 치만 준다. 읽지 못하면 날씨 칸만 비워 둔다. */
(function () {
  'use strict';

  const PLACE = { lat: 37.858, lon: 128.853 };   // 연곡해변 캠핑장
  const DAYS = 16;                                // 예보가 나오는 날 수(오늘 포함)
  const SURE_DAYS = 7;                            // 이보다 먼 날의 예보는 바뀔 가능성이 크다고 표시한다
  const CACHE_KEY = 'camp-weather-2', CACHE_MS = 30 * 60 * 1000;
  const URL = 'https://api.open-meteo.com/v1/forecast'
    + `?latitude=${PLACE.lat}&longitude=${PLACE.lon}`
    + '&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum,snowfall_sum,wind_speed_10m_max,wind_gusts_10m_max'
    + '&hourly=weather_code,temperature_2m,precipitation_probability,precipitation,wind_speed_10m,wind_gusts_10m'
    + `&wind_speed_unit=ms&timezone=Asia%2FSeoul&forecast_days=${DAYS}`;
  const HOUR_STEP = 3;                            // 시간대별 날씨는 이 시간 단위로 묶어 보여 준다

  // WMO 날씨 코드: [그림 종류, 설명]
  const CODES = {
    0: ['clear', '맑음'], 1: ['clear', '대체로 맑음'], 2: ['partly', '구름 조금'], 3: ['cloudy', '흐림'],
    45: ['fog', '안개'], 48: ['fog', '안개'],
    51: ['drizzle', '약한 이슬비'], 53: ['drizzle', '이슬비'], 55: ['drizzle', '강한 이슬비'],
    56: ['drizzle', '어는 이슬비'], 57: ['drizzle', '어는 이슬비'],
    61: ['rain', '약한 비'], 63: ['rain', '비'], 65: ['rain', '강한 비'], 66: ['rain', '어는 비'], 67: ['rain', '어는 비'],
    71: ['snow', '약한 눈'], 73: ['snow', '눈'], 75: ['snow', '강한 눈'], 77: ['snow', '싸락눈'],
    80: ['rain', '약한 소나기'], 81: ['rain', '소나기'], 82: ['rain', '강한 소나기'],
    85: ['snow', '눈 소나기'], 86: ['snow', '강한 눈 소나기'],
    95: ['thunder', '뇌우'], 96: ['thunder', '우박을 동반한 뇌우'], 99: ['thunder', '우박을 동반한 뇌우'],
  };
  const describe = (code) => CODES[code] || ['cloudy', '예보 없음'];

  const NS = 'http://www.w3.org/2000/svg';
  const sv = (tag, attrs, ...kids) => {
    const node = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) node.setAttribute(k, v);
    node.append(...kids);
    return node;
  };
  const CLOUD = 'M7 18.5h9.5a4 4 0 0 0 .6-7.95A5.5 5.5 0 0 0 6.6 11 3.8 3.8 0 0 0 7 18.5Z';
  const MOON = 'M14.6 4.2a8 8 0 1 0 5.6 12.9A6.6 6.6 0 0 1 14.6 4.2Z';
  const SMALL_CLOUD = 'M9 19h8.5a3.5 3.5 0 0 0 .5-6.96A4.8 4.8 0 0 0 8.7 12.4 3.3 3.3 0 0 0 9 19Z';
  const rays = (cx, cy, r1, r2) => sv('g', { class: 'wx-sun-ray' }, ...[0, 45, 90, 135, 180, 225, 270, 315].map((a) => {
    const c = Math.cos(a * Math.PI / 180), s = Math.sin(a * Math.PI / 180);
    return sv('path', { d: `M${(cx + c * r1).toFixed(1)} ${(cy + s * r1).toFixed(1)}L${(cx + c * r2).toFixed(1)} ${(cy + s * r2).toFixed(1)}` });
  }));
  const drops = (xs, cls, long) => xs.map((x) => sv('path', { class: cls, d: `M${x} 20.2l-${long ? 1.6 : 1} ${long ? 3.2 : 1.8}` }));
  const PARTS = {
    // 밤에는 해 대신 달을 그린다
    clear: (night) => (night ? [sv('path', { class: 'wx-moon', d: MOON })]
      : [sv('circle', { class: 'wx-sun', cx: 12, cy: 12, r: 4.6 }), rays(12, 12, 7.2, 9.6)]),
    partly: (night) => [...(night ? [sv('path', { class: 'wx-moon', d: MOON, transform: 'translate(-3.2 -2.6) scale(.72)' })]
      : [sv('circle', { class: 'wx-sun', cx: 8.2, cy: 8.4, r: 3.6 }), rays(8.2, 8.4, 5.6, 7.4)]), sv('path', { class: 'wx-cloud', d: SMALL_CLOUD })],
    cloudy: () => [sv('path', { class: 'wx-cloud', d: CLOUD, transform: 'translate(0 -1)' })],
    fog: () => [sv('path', { class: 'wx-cloud', d: CLOUD, transform: 'translate(0 -4)' }),
      sv('path', { class: 'wx-line', d: 'M5 18.5h14' }), sv('path', { class: 'wx-line', d: 'M7.5 21.8h9' })],
    drizzle: () => [sv('path', { class: 'wx-cloud', d: CLOUD, transform: 'translate(0 -4)' }), ...drops([9.5, 14.5], 'wx-drop', false)],
    rain: () => [sv('path', { class: 'wx-cloud dark', d: CLOUD, transform: 'translate(0 -4)' }), ...drops([8.5, 12.5, 16.5], 'wx-drop', true)],
    snow: () => [sv('path', { class: 'wx-cloud', d: CLOUD, transform: 'translate(0 -4)' }),
      ...[8.5, 12.5, 16.5].map((x, i) => sv('circle', { class: 'wx-flake', cx: x, cy: i === 1 ? 22.4 : 20.6, r: 1.25 }))],
    thunder: () => [sv('path', { class: 'wx-cloud dark', d: CLOUD, transform: 'translate(0 -4)' }),
      sv('path', { class: 'wx-bolt', d: 'M13.2 16.2l-3.4 4.3h2.6l-1 3.3 3.6-4.6h-2.6l.8-3z' })],
  };
  // 그 시각이 밤인지(해가 짧은 10월부터 3월까지는 18시부터, 나머지는 21시부터 밤으로 본다)
  function isNight(date, hour) {
    const month = +String(date).slice(5, 7);
    return hour < 6 || hour >= (month >= 10 || month <= 3 ? 18 : 21);
  }

  function icon(code, size = 22, night = false) {
    const [kind, text] = describe(code);
    return sv('svg', { class: 'wx-icon', viewBox: '0 0 24 25', width: size, height: size, role: 'img', 'aria-label': text },
      sv('title', {}, text), ...PARTS[kind](night));
  }

  // 응답을 날짜별로 정리한다. { '2026-12-04': { code, tmax, tmin, pop, rain, snow, wind, gust, far } }
  // 시간별 값. { '2026-12-04': { code: [24개], t, pop, rain, wind, gust } } (없는 시각은 null)
  function byHour(hourly) {
    const out = {};
    const num = (v) => (typeof v === 'number' && isFinite(v) ? v : null);
    const cols = { code: 'weather_code', t: 'temperature_2m', pop: 'precipitation_probability', rain: 'precipitation',
      wind: 'wind_speed_10m', gust: 'wind_gusts_10m' };
    (hourly && Array.isArray(hourly.time) ? hourly.time : []).forEach((stamp, i) => {
      const m = /^(\d{4}-\d{2}-\d{2})T(\d{2}):00/.exec(String(stamp));
      if (!m) return;
      const day = out[m[1]] || (out[m[1]] = Object.fromEntries(Object.keys(cols).map((k) => [k, Array(24).fill(null)])));
      for (const [k, name] of Object.entries(cols)) day[k][+m[2]] = num((hourly[name] || [])[i]);
    });
    return out;
  }

  // 하루치 시간별 값을 몇 시간 단위로 묶는다. 기온은 평균, 강수량은 합, 강수확률과 바람은 그 시간대의 최댓값,
  // 날씨는 그 시간대에서 가장 궂은 것. 값이 하나도 없는 시간대는 null.
  function blocks(hours, step = HOUR_STEP) {
    if (!hours) return [];
    const out = [];
    for (let h = 0; h < 24; h += step) {
      const pick = (k) => (hours[k] || []).slice(h, h + step).filter((v) => v != null);
      const t = pick('t'), code = pick('code'), pop = pick('pop'), rain = pick('rain'), wind = pick('wind'), gust = pick('gust');
      if (!t.length && !wind.length && !gust.length) { out.push(null); continue; }
      const max = (a) => (a.length ? Math.max(...a) : null);
      const b = { h, t: t.length ? t.reduce((x, y) => x + y, 0) / t.length : null, code: max(code), pop: max(pop),
        rain: rain.length ? rain.reduce((x, y) => x + y, 0) : null, wind: max(wind), gust: max(gust) };
      b.level = windLevel(b);
      out.push(b);
    }
    return out;
  }

  function byDate(daily, today, hourly) {
    const out = {}, t0 = new Date(today + 'T00:00:00Z'), hours = byHour(hourly);
    const num = (v) => (typeof v === 'number' && isFinite(v) ? v : null);
    (daily.time || []).forEach((date, i) => {
      const code = num(daily.weather_code[i]), tmax = num(daily.temperature_2m_max[i]), tmin = num(daily.temperature_2m_min[i]);
      if (code == null || tmax == null || tmin == null) return;
      out[date] = {
        code, tmax, tmin,
        pop: num(daily.precipitation_probability_max[i]), rain: num(daily.precipitation_sum[i]), snow: num(daily.snowfall_sum[i]),
        wind: num(daily.wind_speed_10m_max[i]), gust: num(daily.wind_gusts_10m_max[i]),
        far: Math.round((new Date(date + 'T00:00:00Z') - t0) / 864e5) > SURE_DAYS,
        hours: hours[date] || null,
      };
    });
    return out;
  }

  async function load(today) {
    try {
      const saved = JSON.parse(localStorage.getItem(CACHE_KEY) || 'null');
      if (saved && saved.today === today && Date.now() - saved.ts < CACHE_MS) return saved.days;
    } catch (e) { /* 저장소를 못 쓰면 매번 새로 읽는다 */ }
    const res = await fetch(URL);
    if (!res.ok) throw new Error('weather');
    const body = await res.json();
    const days = byDate(body.daily || {}, today, body.hourly);
    try { localStorage.setItem(CACHE_KEY, JSON.stringify({ ts: Date.now(), today, days })); } catch (e) { /* 무시 */ }
    return days;
  }

  // 야영에 영향이 큰 조건을 짧은 말로 뽑는다
  // 텐트를 쳐 둔 채로 버티기에 신경 써야 하는 바람(m/s). [하루 최대 풍속, 순간 최대 풍속] 가운데 하나라도 넘으면 해당한다.
  // 알림 문구(weather.py)와 같은 기준이어야 한다.
  const WIND_CAUTION = [8, 12];   // 바람 주의: 타프와 큰 텐트는 스트링과 팩 보강
  const WIND_STRONG = [11, 16];   // 강풍: 텐트를 유지하기 어려울 수 있음
  const WIND_NAMES = ['', '바람 주의', '강풍'];
  function windLevel(d) {
    const over = ([wind, gust]) => (d.wind != null && d.wind >= wind) || (d.gust != null && d.gust >= gust);
    return over(WIND_STRONG) ? 2 : over(WIND_CAUTION) ? 1 : 0;
  }
  // 그날 가장 센 바람(순간 최대와 최대 풍속 가운데 큰 값)
  const windPeak = (d) => Math.max(d.wind == null ? 0 : d.wind, d.gust == null ? 0 : d.gust);
  function windMark(size = 13) {
    return sv('svg', { class: 'wx-mark', viewBox: '0 0 14 14', width: size, height: size, 'aria-hidden': 'true' },
      sv('path', { class: 'tri', d: 'M7 1.2 13.4 12.6H0.6Z' }),
      sv('path', { class: 'bang', d: 'M7 5.2V8.7' }), sv('circle', { class: 'dot', cx: 7, cy: 10.7, r: 0.85 }));
  }

  function cautions(d) {
    const out = [];
    if (windLevel(d)) out.push(WIND_NAMES[windLevel(d)]);
    if (d.rain != null && d.rain >= 20 && (d.snow || 0) < 1) out.push('많은 비');
    if (d.snow != null && d.snow >= 1) out.push('눈');
    if (d.tmin <= 0) out.push('영하');
    return out;
  }

  window.CampWeather = { PLACE, DAYS, SURE_DAYS, CODES, WIND_CAUTION, WIND_STRONG, WIND_NAMES,
    HOUR_STEP, describe, icon, isNight, load, byDate, byHour, blocks, cautions, windLevel, windPeak, windMark };
})();
