"""연곡해변(솔향기)캠핑장 예약 현황 수집기.

예약 페이지가 쓰는 조회 요청 두 가지만 호출한다(표준 라이브러리만 사용).
  - reserv-01-calendar : 예약이 열린 날짜, 구역 목록, 날짜별 마감 면수
  - reserv-02-zone     : 특정 구역의 체크인 날짜 + 숙박 일수 기준 마감 사이트 목록
로그인, 캡차, 예약 단계는 건드리지 않는다.
"""
from __future__ import annotations

import http.cookiejar
import json
import random
import re
import ssl
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

# 한국은 서머타임이 없으므로 고정 오프셋을 쓴다(Windows에는 시간대 데이터가 기본으로 없다).
KST = timezone(timedelta(hours=9), "KST")
BASE = "https://camping.gtdc.or.kr"
RESERV_PAGE = BASE + "/pub/reserv.do"
PROC = BASE + "/dzSmart/plugins/Reserv/procedure/"
UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"
)
MIN_GAP = 1.2  # 요청 사이 최소 간격(초)
NIGHTS = 2  # 금요일 체크인, 일요일 체크아웃
CHECKIN_WEEKDAY = 4  # 월=0 … 금=4
MAX_WAIT_WEEKENDS = 2  # 아직 열리지 않은 주말은 가까운 2개만 보여 준다
WEEKDAYS = "월화수목금토일"


class SiteError(Exception):
    """사이트가 응답하지 않거나 예상과 다른 응답을 준 경우."""


def _ssl_context() -> ssl.SSLContext:
    """실행 파일로 묶였을 때도 인증서 검증이 되도록 certifi 묶음을 우선 쓴다."""
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


class Client:
    def __init__(self) -> None:
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar),
            urllib.request.HTTPSHandler(context=_ssl_context()),
        )
        self._last = 0.0
        self._ready = False
        self.requests = 0

    def _open(self, req: urllib.request.Request) -> str:
        gap = MIN_GAP + random.uniform(0, 0.4) - (time.monotonic() - self._last)
        if gap > 0:
            time.sleep(gap)
        self._last = time.monotonic()
        self.requests += 1
        with self.opener.open(req, timeout=20) as res:
            return res.read().decode("utf-8", "replace")

    def _warm(self) -> None:
        """예약 페이지를 한 번 열어 세션 쿠키를 받는다."""
        self._open(urllib.request.Request(RESERV_PAGE, headers={"User-Agent": UA}))
        self._ready = True

    def push(self, proc: str, params: dict) -> dict:
        body = urllib.parse.urlencode(params).encode()
        last: Exception | None = None
        for attempt in range(3):
            try:
                if not self._ready:
                    self._warm()
                req = urllib.request.Request(
                    PROC + proc + ".json",
                    data=body,
                    headers={
                        "User-Agent": UA,
                        "X-Requested-With": "XMLHttpRequest",
                        # 사이트 스크립트가 붙이는 현재 시각 헤더. 없으면 503이 돌아온다.
                        "Author": datetime.now(KST).strftime("%Y%m%d%H%M%S"),
                        "Origin": BASE,
                        "Referer": RESERV_PAGE,
                        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                    },
                )
                data = json.loads(self._open(req))
                if not isinstance(data, dict):
                    raise ValueError("JSON 객체가 아닌 응답")
                return data
            except (OSError, ValueError) as exc:  # URLError, 시간 초과, JSON 오류
                last = exc
                self._ready = False
                time.sleep(2 * (attempt + 1))
        raise SiteError(f"{proc} 요청 실패: {last}")


def _strip(html) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(html))).strip()


def site_name(value) -> str:
    """예약 사이트가 준 자리 이름을 확인한다. 이 이름은 화면, 변경 기록, 알림 문구에 그대로 쓰인다.

    글자가 아니거나 비어 있으면 응답 형식이 바뀐 것으로 보고 수집 실패로 올린다(조용히 건너뛰면 빈자리를 놓친다).
    글자이면 제어 문자를 빼고 길이를 줄인다.
    """
    if not isinstance(value, str):
        raise SiteError("예약 사이트 응답의 자리 이름이 글자가 아닙니다.")
    name = " ".join("".join(ch if ch.isprintable() else " " for ch in value).split())[:20]
    if not name:
        raise SiteError("예약 사이트 응답에 이름이 빈 자리가 있습니다.")
    return name


def _label(d: date) -> str:
    return f"{d.month}/{d.day}({WEEKDAYS[d.weekday()]})"


def _price(room: dict, dates: dict) -> int | None:
    """숙박 기간 요금 합계. 요금표에 값이 없는 날이 하나라도 있으면 None."""
    total = 0
    for info in dates.values():
        try:
            total += int(room["charge"][info["seas"]][info["type"]])
        except (KeyError, TypeError, ValueError):
            return None
    return total or None


def collect(
    zones: tuple[str, ...] = ("A", "B"),
    client: Client | None = None,
    now: datetime | None = None,  # 시험에서 날짜를 바꿔 볼 때만 넘긴다
) -> dict:
    """금요일 체크인 2박(금~일)이 가능한 사이트를 구역별로 모아 스냅샷으로 돌려준다."""
    client = client or Client()
    now = now or datetime.now(KST)
    today = now.date()

    days: dict[date, object] = {}  # True = 예약 가능, 문자열 = 오픈 예정 등 안내
    zone_meta: dict[str, dict] = {}
    months: list[str] = []
    month = today.strftime("%Y%m")
    for _ in range(3):
        res = client.push(
            "reserv-01-calendar",
            {"actMode": "init", "month": month, "base": "", "isSets": ""},
        )
        if res.get("Err") or not res.get("calendar"):
            raise SiteError(_strip(res.get("Msg") or "달력 정보를 받지 못했습니다."))
        months.append(month)
        for zid, z in (res.get("zones") or {}).items():
            letter = str(z.get("tit", "")).split("-")[0].strip().upper()
            if letter in zones:
                zone_meta[letter] = {
                    "id": str(zid),
                    "title": z["tit"],
                    "total": int(z["tot"]),
                }
        grid: list[date] = []
        for ts, info in res["calendar"].items():
            d = datetime.fromtimestamp(int(ts), KST).date()
            enabled = info.get("isEnabled")
            if enabled is True:
                days[d] = True
            else:
                days[d] = _strip(enabled) if isinstance(enabled, str) else "예약 불가"
            grid.append(d)
        nxt = res.get("nextMonth")
        # 이 달력의 마지막 날이 아직 열리지 않았으면 다음 달은 볼 필요가 없다.
        if not nxt or days[max(grid)] is not True:
            break
        month = str(nxt)

    missing = [z for z in zones if z not in zone_meta]
    if missing:
        raise SiteError(f"구역 정보를 찾지 못했습니다: {', '.join(missing)}")

    blocked: dict[str, dict] = {}  # 'YY-MM-DD' -> {구역 id: 마감 면수}
    for m in months:
        res = client.push(
            "reserv-01-calendar", {"actMode": "month_state", "month": m, "base": ""}
        )
        if isinstance(res.get("block"), dict):
            blocked.update(res["block"])

    def free(d: date, meta: dict) -> int | None:
        row = blocked.get(d.strftime("%y-%m-%d"))
        if row is None:
            return None
        return max(0, meta["total"] - int(row.get(meta["id"], 0)))

    weekends: list[dict] = []
    waits = 0
    for fri in sorted(d for d in days if d.weekday() == CHECKIN_WEEKDAY and d >= today):
        sat, sun = fri + timedelta(days=1), fri + timedelta(days=NIGHTS)
        w: dict = {
            "key": fri.isoformat(),
            "fri": fri.isoformat(),
            "sun": sun.isoformat(),
            "label": f"{_label(fri)} ~ {_label(sun)}",
            "month": fri.strftime("%Y%m"),
            "zones": {},
        }
        nights_open = [days.get(fri), days.get(sat)]
        if all(n is True for n in nights_open):
            w["status"] = "open"
            for letter in zones:
                meta = zone_meta[letter]
                z = {
                    "title": meta["title"],
                    "total": meta["total"],
                    "fri_free": free(fri, meta),
                    "sat_free": free(sat, meta),
                    "sites": [],
                    "note": None,
                }
                w["zones"][letter] = z
                if z["fri_free"] == 0 or z["sat_free"] == 0:
                    continue  # 하루라도 전부 마감이면 연박 가능한 자리는 없다
                res = client.push(
                    "reserv-02-zone",
                    {
                        "actMode": "zone_state",
                        "areadate": f"{meta['id']}-{fri:%y-%m-%d}-{NIGHTS}",
                        "base": "",
                    },
                )
                if res.get("Err") or res.get("complete") is not True:
                    z["note"] = _strip(res.get("Msg") or "조회 실패")
                    continue
                gone = {str(b) for b in res.get("block") or []}
                rooms = res.get("rooms") or {}
                order = sorted(
                    rooms.items(), key=lambda kv: int(kv[1].get("sort") or 0)
                )
                for rid, room in order:
                    if str(rid) in gone:
                        continue
                    z["sites"].append(
                        {
                            "id": str(rid),
                            "name": site_name(room.get("tit", rid)),
                            "cert": bool(room.get("cert")),
                            "price": _price(room, res.get("dates") or {}),
                        }
                    )
        else:
            # 2박은 토요일 밤까지 열려야 예약할 수 있으므로 늦게 열리는 쪽 안내를 쓴다.
            w["status"] = "wait"
            notes = [n for n in reversed(nights_open) if n is not True and n]
            w["note"] = notes[0] if notes else "예약 오픈 전"
            waits += 1
            if waits > MAX_WAIT_WEEKENDS:
                break
        weekends.append(w)

    return {
        "fetched_at": now.isoformat(timespec="seconds"),
        "zones": {k: zone_meta[k] for k in zones},
        "weekends": weekends,
        "requests": client.requests,
    }


if __name__ == "__main__":
    snap = collect()
    for w in snap["weekends"]:
        if w["status"] != "open":
            print(f"{w['label']}  {w['note']}")
            continue
        parts = []
        for letter, z in w["zones"].items():
            names = ", ".join(s["name"] for s in z["sites"]) or (z["note"] or "없음")
            parts.append(f"{letter} {len(z['sites'])}면 [{names}]")
        print(f"{w['label']}  " + "  |  ".join(parts))
    print(f"요청 {snap['requests']}회, {snap['fetched_at']}")
