"""연곡해변 날씨 예보(알림 문구용).

Open-Meteo(https://open-meteo.com, CC BY 4.0)의 일별 예보를 읽는다. 가입이나 키가 필요 없고 오늘부터 16일 치만 준다.
대시보드는 같은 자료를 docs/weather.js로 직접 읽는다. 위치, 날씨 코드표, 주의 기준은 두 파일이 같아야 한다
(test_check.py가 대조한다). 표준 라이브러리만 쓴다.
"""
from __future__ import annotations

import json
import math
import sys
import time
import urllib.error
import urllib.request
from datetime import date, timedelta

PLACE = (37.858, 128.853)  # 연곡해변 캠핑장 (위도, 경도)
DAYS = 16
POP_SHOWN = 30   # 강수확률이 이 값 이상이면 문구에 넣는다
# 텐트를 쳐 둔 채로 버티기에 신경 써야 하는 바람(m/s). (하루 최대 풍속, 순간 최대 풍속) 가운데 하나라도 넘으면 해당한다.
WIND_CAUTION = (8, 12)  # 바람 주의: 타프와 큰 텐트는 스트링과 팩 보강
WIND_STRONG = (11, 16)  # 강풍: 텐트를 유지하기 어려울 수 있음
WIND_NAMES = ("", "바람 주의", "강풍")
URL = (
    "https://api.open-meteo.com/v1/forecast"
    f"?latitude={PLACE[0]}&longitude={PLACE[1]}"
    "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,wind_speed_10m_max,wind_gusts_10m_max"
    f"&wind_speed_unit=ms&timezone=Asia%2FSeoul&forecast_days={DAYS}"
)

# WMO 날씨 코드 -> 설명
CODES = {
    0: "맑음", 1: "대체로 맑음", 2: "구름 조금", 3: "흐림",
    45: "안개", 48: "안개",
    51: "약한 이슬비", 53: "이슬비", 55: "강한 이슬비", 56: "어는 이슬비", 57: "어는 이슬비",
    61: "약한 비", 63: "비", 65: "강한 비", 66: "어는 비", 67: "어는 비",
    71: "약한 눈", 73: "눈", 75: "강한 눈", 77: "싸락눈",
    80: "약한 소나기", 81: "소나기", 82: "강한 소나기",
    85: "눈 소나기", 86: "강한 눈 소나기",
    95: "뇌우", 96: "우박을 동반한 뇌우", 99: "우박을 동반한 뇌우",
}


def http_get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "camp-alert"})
    with urllib.request.urlopen(req, timeout=10) as res:
        return res.read()


def parse(payload: dict) -> dict:
    """응답을 날짜별로 정리한다. {'2026-12-04': {'code', 'tmax', 'tmin', 'pop', 'wind', 'gust'}}"""
    daily = payload.get("daily") if isinstance(payload, dict) else None
    if not isinstance(daily, dict):
        return {}

    def column(name):
        values = daily.get(name)
        return values if isinstance(values, list) else []

    def num(values, i):
        v = values[i] if i < len(values) else None
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None

    code, tmax, tmin = column("weather_code"), column("temperature_2m_max"), column("temperature_2m_min")
    pop, gust = column("precipitation_probability_max"), column("wind_gusts_10m_max")
    wind = column("wind_speed_10m_max")
    out = {}
    for i, day in enumerate(column("time")):
        c, hi, lo = num(code, i), num(tmax, i), num(tmin, i)
        if not isinstance(day, str) or c is None or hi is None or lo is None:
            continue
        out[day] = {"code": int(c), "tmax": hi, "tmin": lo, "pop": num(pop, i), "wind": num(wind, i), "gust": num(gust, i)}
    return out


last_error = None  # 마지막 fetch가 실패한 이유(성공하면 None). 실행 기록에 남기는 데 쓴다.


def fetch(get=http_get, tries: int = 2, wait: float = 3.0) -> dict:
    """예보를 읽어 날짜별로 돌려준다. 읽지 못하면 빈 값(알림은 날씨 없이 나간다).

    여러 곳이 함께 쓰는 서버에서는 날씨 서버가 가끔 요청을 거절하므로 잠깐 쉬었다가 한 번 더 읽는다.
    """
    global last_error
    for n in range(tries):
        if n:
            time.sleep(wait)
        last_error = None
        try:
            days = parse(json.loads(get(URL)))
            if days:
                return days
            last_error = "응답에 예보가 없음"
        except urllib.error.HTTPError as exc:
            last_error = f"HTTP {exc.code}"
        except Exception as exc:  # 날씨는 덤이므로 어떤 이유로든 실패하면 넘어간다
            last_error = type(exc).__name__
    return {}


def wind_level(d: dict) -> int:
    """그날 바람이 텐트에 주는 부담. 0 보통, 1 바람 주의, 2 강풍."""
    def over(limit) -> bool:
        wind, gust = d.get("wind"), d.get("gust")
        return (wind is not None and wind >= limit[0]) or (gust is not None and gust >= limit[1])
    return 2 if over(WIND_STRONG) else 1 if over(WIND_CAUTION) else 0


def wind_peak(d: dict) -> float:
    """그날 가장 센 바람(순간 최대와 최대 풍속 가운데 큰 값)."""
    return max(d.get("wind") or 0, d.get("gust") or 0)


def _deg(v: float) -> str:
    return f"{math.floor(v + 0.5)}°"  # 화면(Math.round)과 같은 반올림


def weekend_line(days: dict, fri: date) -> str | None:
    """금, 토, 일 날씨를 한 줄로. 예보가 하루도 없으면 None.

    예: 날씨: 금 흐림 14°/7° 강수 69%, 토 소나기 13°/3° 강수 100% 바람 주의 14m/s, 일 맑음 9°/-1° 영하
    """
    parts = []
    for i, dow in enumerate("금토일"):
        d = days.get((fri + timedelta(days=i)).isoformat())
        if not d:
            continue
        text = f"{dow} {CODES.get(d['code'], '예보 없음')} {_deg(d['tmax'])}/{_deg(d['tmin'])}"
        if d.get("pop") is not None and d["pop"] >= POP_SHOWN:
            text += f" 강수 {round(d['pop'])}%"
        if wind_level(d):
            text += f" {WIND_NAMES[wind_level(d)]} {math.floor(wind_peak(d) + 0.5)}m/s"
        if d["tmin"] <= 0:
            text += " 영하"
        parts.append(text)
    return "날씨: " + ", ".join(parts) if parts else None


if __name__ == "__main__":  # 날씨가 읽히는지만 확인한다: python3 weather.py
    from datetime import datetime, timezone
    found = fetch()
    if not found:
        print(f"날씨를 읽지 못했습니다: {last_error}")
        sys.exit(1)
    today = datetime.now(timezone(timedelta(hours=9))).date()
    friday = today + timedelta(days=(4 - today.weekday()) % 7)
    print(f"날씨 {len(found)}일 치를 읽었습니다. {friday.month}/{friday.day}(금) 주말 {weekend_line(found, friday)}")
