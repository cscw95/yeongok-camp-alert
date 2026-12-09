"""check.py 시험. 예약 사이트와 알림 서비스에는 접속하지 않는다(가짜 수집 결과와 가짜 전송).

실행:  python3 test_check.py
"""
import contextlib
import io
import json
import tempfile
import urllib.parse
from datetime import datetime
from pathlib import Path

import chain
import check
import setup_push
import weather
from collector import KST, SiteError

NOW = datetime(2026, 12, 2, 9, 0, tzinfo=KST)
TOKEN = "123456789:" + "tok" * 12  # 실제 토큰과 같은 꼴의 가짜 값
ENV = {"GITHUB_REPOSITORY": "Someone/camp", "NTFY_TOPIC": "topic-x", "TELEGRAM_TOKEN": TOKEN, "TELEGRAM_CHAT_ID": "42"}
count = 0


def eq(got, want, what: str) -> None:
    global count
    count += 1
    if got != want:
        raise AssertionError(f"{what}: {want!r}이어야 하는데 {got!r}")


def weekend(key: str, a=(), b=(), status="open", note_b=None) -> dict:
    fri = datetime.fromisoformat(key)
    w = {"key": key, "fri": key, "sun": key, "label": f"{fri.month}/{fri.day}(금)", "month": key[:4] + key[5:7],
         "status": status, "zones": {}}
    if status != "open":
        w["note"] = "예약 오픈 전"
        return w
    for letter, names in (("A", a), ("B", b)):
        w["zones"][letter] = {"title": f"{letter}-데크", "total": 50, "fri_free": 9, "sat_free": 9,
                              "sites": [{"id": n, "name": n, "cert": False, "price": 80000} for n in names],
                              "note": note_b if letter == "B" else None}
    return w


def snap(*weekends) -> dict:
    return {"fetched_at": NOW.isoformat(timespec="seconds"), "zones": {}, "weekends": list(weekends), "requests": 9}


class Post:
    def __init__(self, fail: str = "") -> None:
        self.calls, self.fail = [], fail

    def __call__(self, url, body, headers) -> None:
        self.calls.append((url, body, headers))
        if self.fail and self.fail in url:
            raise OSError("전송 실패")


def step(site: Path, snapshot, cfg=None, env=ENV, post=None, forecast=None, now=None):
    """한 번 확인하고 (종료 코드, data.json, 전송 기록)을 돌려준다. snapshot이 예외면 수집 실패.

    날씨는 실제로 읽지 않는다. forecast를 주지 않으면 예보가 없는 것으로 친다.
    """
    post = post or Post()

    def fake(zones, now=None):
        if isinstance(snapshot, Exception):
            raise snapshot
        return snapshot

    with contextlib.redirect_stdout(io.StringIO()):  # 실행 요약 출력은 시험에서 보지 않는다
        code = check.run(site, {**check.DEFAULT_CONFIG, **(cfg or {})}, env, fake, post, now or NOW, forecast or dict)
    return code, json.loads((site / "data.json").read_text("utf-8")), post


def test_flow() -> None:
    site = Path(tempfile.mkdtemp()) / "site"
    code, d, post = step(site, snap(weekend("2026-12-04", a=["A101"], b=[])))
    eq(code, 0, "첫 확인")
    eq(d["events"], [], "첫 확인은 변경 기록을 남기지 않는다")
    eq(post.calls, [], "첫 확인은 알리지 않는다")
    eq(d["known"], {"2026-12-04|A": ["A101"], "2026-12-04|B": []}, "확인한 자리를 적어 둔다")
    eq(d["push"], ["ntfy", "telegram"], "알림 경로")
    eq(d["repo"], "Someone/camp", "저장소 이름")

    code, d, post = step(site, snap(weekend("2026-12-04", a=["A101", "A102"], b=["B201"])))
    eq([(e["type"], e["zone"], e["sites"]) for e in d["events"]],
       [("add", "A", ["A102"]), ("add", "B", ["B201"])], "새로 나온 자리 기록")
    eq(len(post.calls), 2, "ntfy와 텔레그램으로 한 번씩")
    ntfy = json.loads(post.calls[0][1])
    eq(post.calls[0][0], "https://ntfy.sh", "ntfy 주소")
    eq(ntfy["topic"], "topic-x", "ntfy 주제")
    eq(ntfy["message"], "12/4(금) A구역 빈자리 A102\n12/4(금) B구역 빈자리 B201", "알림 본문은 한 줄에 한 건")
    eq(ntfy["click"], "https://camping.gtdc.or.kr/pub/reserv.do?tmonth=202612", "누르면 예약 페이지")
    eq(ntfy["actions"][0]["url"], "https://someone.github.io/camp/", "대시보드 단추")
    eq(f"bot{TOKEN}/sendMessage" in post.calls[1][0], True, "텔레그램 주소")
    eq(b"chat_id=42" in post.calls[1][1], True, "텔레그램 받는 사람")

    code, d, post = step(site, snap(weekend("2026-12-04", a=["A102"], b=["B201"])))
    eq([(e["type"], e["sites"]) for e in d["events"][2:]], [("gone", ["A101"])], "마감 기록")
    eq(post.calls, [], "마감은 알리지 않는다")

    # 구역 조회에 실패하면 이전 값을 그대로 두고, 다음에 성공했을 때 '오픈'으로 잘못 알리지 않는다
    code, d, post = step(site, snap(weekend("2026-12-04", a=["A102"], b=[], note_b="조회 실패")))
    eq(d["known"]["2026-12-04|B"], ["B201"], "실패한 구역은 이전 값 유지")
    eq(len(d["events"]), 3, "실패한 구역은 기록하지 않는다")
    code, d, post = step(site, snap(weekend("2026-12-04", a=["A102"], b=["B201"])))
    eq((len(d["events"]), post.calls), (3, []), "다시 성공해도 변화가 없으면 조용하다")

    code, d, post = step(site, snap(weekend("2026-12-04", a=["A102"], b=["B201"]), weekend("2026-12-11", status="wait")))
    eq(post.calls, [], "아직 안 열린 주말은 알리지 않는다")
    code, d, post = step(site, snap(weekend("2026-12-04", a=["A102"], b=["B201"]), weekend("2026-12-11", a=["A1", "A2"], b=[])))
    eq([(e["type"], e["zone"]) for e in d["events"][3:]], [("open", "A"), ("open", "B")], "새로 열린 주말 기록")
    eq(json.loads(post.calls[0][1])["message"], "12/11(금) A구역 예약 오픈, 연박 가능 2면", "자리가 있는 구역만 오픈 알림")


def test_config() -> None:
    first = snap(weekend("2026-12-04", a=["A101"], b=[]))
    more = snap(weekend("2026-12-04", a=["A101", "A102"], b=["B201"]))

    site = Path(tempfile.mkdtemp())
    step(site, first, {"mode": "zero"})
    _, d, post = step(site, more, {"mode": "zero"})
    eq(json.loads(post.calls[0][1])["message"], "12/4(금) B구역 빈자리 B201", "zero 기준은 마감이던 구역만 알린다")
    eq(len(d["events"]), 2, "기록은 기준과 상관없이 남긴다")

    site = Path(tempfile.mkdtemp())
    step(site, first, {"muted": ["2026-12-04"]})
    _, d, post = step(site, more, {"muted": ["2026-12-04"]})
    eq((post.calls, len(d["events"])), ([], 2), "꺼 둔 주말은 기록만 한다")

    site = Path(tempfile.mkdtemp())
    step(site, first, {"notify": False})
    _, d, post = step(site, more, {"notify": False})
    eq(post.calls, [], "알림을 끄면 보내지 않는다")

    site = Path(tempfile.mkdtemp())
    step(site, first, env={})
    _, d, post = step(site, more, env={})
    eq((post.calls, d["push"], d["repo"]), ([], [], None), "알림 경로가 없으면 보내지 않는다")

    site = Path(tempfile.mkdtemp())
    step(site, first)
    _, d, post = step(site, more, post=Post(fail="ntfy.sh"))
    eq(d["push_error"], "ntfy: OSError", "전송 실패는 경로 이름과 이유만 남긴다")
    eq(len(post.calls), 2, "한 경로가 실패해도 다른 경로로 보낸다")
    eq("toktok" in json.dumps(d) or "topic-x" in json.dumps(d), False, "공개되는 파일에 토큰과 주제를 쓰지 않는다")

    cfg = Path(tempfile.mkdtemp()) / "config.json"
    eq(check.load_config(cfg), check.DEFAULT_CONFIG, "설정 파일이 없으면 기본값")
    cfg.write_text('{"notify": "yes", "mode": "weird", "muted": ["2026-12-04", 5]}', "utf-8")
    eq(check.load_config(cfg), {"notify": True, "mode": "any", "muted": ["2026-12-04", "5"]}, "잘못된 값은 기본값")
    cfg.write_text("[1, 2", "utf-8")
    eq(check.load_config(cfg), check.DEFAULT_CONFIG, "깨진 설정 파일은 기본값")


def test_failure() -> None:
    site = Path(tempfile.mkdtemp())
    good = snap(weekend("2026-12-04", a=["A101"], b=[]))
    step(site, good)
    for n in range(1, check.FAIL_ALERT + 2):
        code, d, post = step(site, SiteError("달력 정보를 받지 못했습니다."))
        eq(code, 1, f"{n}번째 실패의 종료 코드")
        eq(d["fail_streak"], n, "연속 실패 횟수")
        eq(len(post.calls), 2 if n == check.FAIL_ALERT else 0, f"{n}번째 실패의 알림")
    eq(d["snapshot"]["weekends"][0]["key"], "2026-12-04", "실패해도 이전 결과는 남긴다")
    eq(d["last_error"]["message"], "달력 정보를 받지 못했습니다.", "실패 이유")
    code, d, post = step(site, ValueError("x"))
    eq(d["last_error"]["message"].startswith("처리 오류"), True, "예상하지 못한 오류도 기록한다")
    code, d, post = step(site, snap(weekend("2026-12-04", a=["A101", "A103"], b=[])))
    eq((code, d["fail_streak"], d["last_error"]), (0, 0, None), "복구되면 실패 표시를 지운다")
    eq(json.loads(post.calls[0][1])["message"], "12/4(금) A구역 빈자리 A103", "실패하는 동안 나온 자리도 복구 뒤에 알린다")

    site = Path(tempfile.mkdtemp())
    code, d, post = step(site, SiteError("처음부터 실패"))
    eq((code, d["snapshot"], d["events"]), (1, None, []), "한 번도 성공하지 못한 경우")
    (site / "data.json").write_text("{깨진 파일", "utf-8")
    code, d, post = step(site, good)
    eq((code, d["events"], post.calls), (0, [], []), "이전 결과가 깨져 있으면 처음으로 본다")


def test_misc() -> None:
    known = {"2026-11-27|A": ["A1"], "2026-11-30|A": ["A2"], "이상한값": ["x"]}
    _, _, nxt = check.diff(snap(), known, check.DEFAULT_CONFIG, False, NOW.date())
    eq(nxt, {"2026-11-30|A": ["A2"]}, "지난 주말과 잘못된 항목은 버린다")

    many = [("2026-12-04", "202612", f"{n}번") for n in range(12)]
    eq(check.compose(many, {})[-1], "외 4건", "긴 알림은 줄인다")
    post = Post()
    check.notify("제목", ["한 줄"], "https://example.com", {"NTFY_TOPIC": "t"}, post)
    eq("actions" in json.loads(post.calls[0][1]), False, "저장소를 모르면 대시보드 단추를 달지 않는다")

    with contextlib.redirect_stdout(io.StringIO()):
        eq(check.test_notify({}, Post(), dict), 1, "알림 경로가 없으면 테스트 실패")
        eq(check.test_notify({"NTFY_TOPIC": "t"}, Post(), dict), 0, "알림 테스트 성공")
        eq(check.test_notify({"NTFY_TOPIC": "t"}, Post(fail="ntfy"), dict), 1, "전송에 실패하면 테스트 실패")

    site = Path(tempfile.mkdtemp())
    step(site, snap(weekend("2026-12-04", a=[], b=[])))
    for n in range(check.MAX_EVENTS + 20):
        _, d, _ = step(site, snap(weekend("2026-12-04", a=[f"A{n}"], b=[])), env={})
    eq(len(d["events"]), check.MAX_EVENTS, "변경 기록은 최근 것만 남긴다")

    original = Path(__file__).resolve().parent.parent / "_workspace" / "src" / "collector.py"
    if original.exists():  # 저장소에 올린 뒤에는 원본이 없으므로 건너뛴다
        eq(Path(check.__file__).with_name("collector.py").read_bytes(), original.read_bytes(), "수집 코드는 Mac 앱과 같은 파일")


def test_setup() -> None:
    """알림 연결 도우미. 실제 전송과 gh 실행은 가짜로 바꾼다."""
    topic = setup_push.make_topic()
    eq(bool(__import__("re").fullmatch(r"yeongok(-[a-hjkmnp-z2-9]{4}){3}", topic)), True, "주제 이름 꼴")
    eq(setup_push.make_topic() != topic, True, "주제 이름은 매번 다르다")

    group = {"message": {"chat": {"id": -5, "type": "group", "title": "모임"}}}
    old = {"message": {"chat": {"id": 11, "type": "private", "first_name": "가"}}}
    new = {"my_chat_member": {"chat": {"id": 22, "type": "private", "first_name": "나", "last_name": "다"}}}
    eq(setup_push.pick_chat([old, new, group]), (22, "나 다"), "가장 최근의 1대1 대화를 고른다")
    eq(setup_push.pick_chat([group, "이상한값", {}]), None, "1대1 대화가 없으면 없음")
    eq(bool(setup_push.TOKEN_RE.match("123456789:" + "A" * 35)), True, "토큰 꼴")
    eq(bool(setup_push.TOKEN_RE.match("yeongok-abcd")), False, "토큰이 아닌 값")

    check_notify, set_secret = check.notify, setup_push.set_secret
    sent, saved = [], []
    try:
        setup_push.check.notify = lambda title, lines, click, env, post=None: sent.append(env["NTFY_TOPIC"]) or []
        setup_push.set_secret = lambda repo, name, value: saved.append((repo, name, value))
        answers = iter(["", "n", "y", "y"])  # 구독 완료, 안 옴, 다시 보내기, 옴
        setup_push.input = lambda prompt="": next(answers)
        with contextlib.redirect_stdout(io.StringIO()):
            code = setup_push.setup_ntfy("Someone/camp")
        eq((code, len(sent)), (0, 2), "안 왔다고 하면 다시 보낸다")
        eq(saved, [("Someone/camp", "NTFY_TOPIC", sent[0])], "알림이 온 것을 확인한 뒤에만 저장한다")

        sent.clear(); saved.clear()
        answers = iter(["", "n", "n"])
        with contextlib.redirect_stdout(io.StringIO()):
            code = setup_push.setup_ntfy("Someone/camp")
        eq((code, saved), (1, []), "끝내 안 오면 저장하지 않는다")
    finally:
        del setup_push.input
        setup_push.check.notify = check_notify
        setup_push.set_secret = set_secret


def test_map() -> None:
    """배치도(docs/map.js)가 예약 사이트의 자리 이름을 빠짐없이 담고 있는지 대조한다."""
    import re
    docs = Path(__file__).parent / "docs"
    text = (docs / "map.js").read_text(encoding="utf-8")
    sites = {m[1]: (int(m[2]), int(m[3])) for m in re.finditer(r"\b([AB]\d{3}): \[(\d+), (\d+)\]", text)}
    eq(sorted(n for n in sites if n[0] == "A"), [f"A{n}" for n in range(101, 154)], "A구역 53면이 모두 배치도에 있다")
    eq(sorted(n for n in sites if n[0] == "B"), [f"B{n}" for n in range(201, 247)], "B구역 46면이 모두 배치도에 있다")
    w, h = (int(re.search(rf"{k} = (\d+)", text)[1]) for k in ("SITE_W", "SITE_H"))
    names = sorted(sites)
    clash = [(a, b) for i, a in enumerate(names) for b in names[i + 1:]
             if abs(sites[a][0] - sites[b][0]) < w and abs(sites[a][1] - sites[b][1]) < h]
    eq(clash, [], "배치도에서 자리끼리 겹치지 않는다")
    x0, y0, vw, vh = (int(v) for v in re.search(r"all: \[(\d+), (\d+), (\d+), (\d+)\]", text).groups())
    out = [n for n, (x, y) in sites.items() if not (x0 + w < x < x0 + vw - w and y0 + h < y < y0 + vh - h)]
    eq(out, [], "모든 자리가 전체 보기 안에 들어온다")
    page = (docs / "index.html").read_text(encoding="utf-8")
    eq(f"map.js?v={check.VERSION}" in page, True, "화면이 같은 판의 배치도 파일을 읽는다")


def test_weather() -> None:
    """날씨 파일(docs/weather.js)의 위치와 날씨 코드표를 대조한다."""
    import re
    docs = Path(__file__).parent / "docs"
    text = (docs / "weather.js").read_text(encoding="utf-8")
    lat, lon = (float(v) for v in re.search(r"lat: ([\d.]+), lon: ([\d.]+)", text).groups())
    eq(37.84 < lat < 37.88 and 128.83 < lon < 128.88, True, "날씨 위치가 연곡해변이다")
    table = text[text.index("const CODES = {"):text.index("const describe")]
    codes = {int(m[1]) for m in re.finditer(r"\b(\d+): \['(\w+)', '[^']+'\]", table)}
    want = {0, 1, 2, 3, 45, 48, 51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 71, 73, 75, 77, 80, 81, 82, 85, 86, 95, 96, 99}
    eq(codes, want, "WMO 날씨 코드가 모두 표에 있다")
    kinds = {m[2] for m in re.finditer(r"\b(\d+): \['(\w+)', '[^']+'\]", table)}
    drawn = set(re.findall(r"^    (\w+): \((?:night)?\) =>", text, re.M))
    eq(kinds <= drawn, True, "표에 나온 그림 종류가 모두 그려져 있다")
    page = (docs / "index.html").read_text(encoding="utf-8")
    eq(f"weather.js?v={check.VERSION}" in page, True, "화면이 같은 판의 날씨 파일을 읽는다")
    for name in ("weather_code", "temperature_2m", "precipitation_probability", "precipitation", "wind_speed_10m", "wind_gusts_10m"):
        eq(bool(re.search(rf"&hourly=[\w,]*\b{name}\b", text)), True, f"시간대별 날씨에 쓰는 값을 함께 읽는다: {name}")


DAYS = {  # 시험용 예보
    "2026-12-04": {"code": 3, "tmax": 14.4, "tmin": 7.1, "pop": 69, "wind": 4.5, "gust": 6.7},
    "2026-12-05": {"code": 81, "tmax": 12.7, "tmin": 3.4, "pop": 100, "wind": 6.0, "gust": 14.2},
    "2026-12-06": {"code": 0, "tmax": 2.5, "tmin": -0.6, "pop": 10, "wind": 11.4, "gust": None},
    "2026-12-11": {"code": 71, "tmax": 1.4, "tmin": -3.5, "pop": None, "wind": None, "gust": 5.0},
}


def test_alert_weather() -> None:
    """알림 문구에 주말 날씨가 붙는지, 날씨가 없어도 알림이 나가는지 대조한다."""
    import re
    from datetime import date
    line = weather.weekend_line(DAYS, date(2026, 12, 4))
    eq(line, "날씨: 금 흐림 14°/7° 강수 69%, 토 소나기 13°/3° 강수 100% 바람 주의 14m/s, 일 맑음 3°/-1° 강풍 11m/s 영하", "주말 날씨 한 줄")
    eq(weather.weekend_line(DAYS, date(2026, 12, 11)), "날씨: 금 약한 눈 1°/-3° 영하", "예보가 나온 날만 넣는다")
    eq(weather.weekend_line(DAYS, date(2026, 12, 18)), None, "예보가 없는 주말은 날씨 줄이 없다")

    alerts = [("2026-12-04", "202612", "A 문구"), ("2026-12-04", "202612", "B 문구"), ("2026-12-18", "202612", "먼 주말")]
    eq(check.compose(alerts, DAYS), ["A 문구", "B 문구", line, "먼 주말"], "주말마다 마지막 문구 뒤에 날씨를 붙인다")
    eq(check.compose(alerts, {}), ["A 문구", "B 문구", "먼 주말"], "예보를 읽지 못하면 날씨 없이 보낸다")
    many = [("2026-12-04", "202612", f"{n}번") for n in range(7)] + [("2026-12-11", "202612", f"{n}번") for n in range(7, 12)]
    lines = check.compose(many, DAYS)
    eq((len(lines), lines[7], lines[-1]), (9, line, "외 5건"), "날씨 줄까지 넣어 길이를 지키고 남은 건수를 적는다")

    payload = {"daily": {"time": ["2026-12-04", "2026-12-05", "나쁜날"], "weather_code": [3, None, 1],
                         "temperature_2m_max": [14.4, 9, "x"], "temperature_2m_min": [7.1, 2, 0],
                         "precipitation_probability_max": [69], "wind_speed_10m_max": [4.5], "wind_gusts_10m_max": [6.7, float("nan")]}}
    eq(weather.parse(payload), {"2026-12-04": DAYS["2026-12-04"]}, "빠지거나 잘못된 값이 있는 날은 버린다")
    eq(weather.parse({"daily": "x"}), {}, "응답 꼴이 다르면 빈 값")
    eq(weather.fetch(lambda url: b"<html>", wait=0), {}, "날씨를 읽지 못하면 빈 값")

    tried = []

    def down(url):
        tried.append(url)
        raise OSError("연결 실패")
    eq((weather.fetch(down, wait=0), len(tried), weather.last_error), ({}, 2, "OSError"), "연결하지 못하면 한 번 더 읽어 보고 빈 값")

    def flaky(url):
        tried.append(url)
        if len(tried) == 3:
            raise OSError("잠깐 거절")
        return json.dumps(payload).encode()
    eq((weather.fetch(flaky, wait=0), weather.last_error), ({"2026-12-04": DAYS["2026-12-04"]}, None), "두 번째에 읽히면 그 값을 쓴다")

    site = Path(tempfile.mkdtemp())
    step(site, snap(weekend("2026-12-04", a=["A101"], b=[])))
    calls = []
    more = snap(weekend("2026-12-04", a=["A101", "A102"], b=[]))
    _, d, post = step(site, more, forecast=lambda: calls.append(1) or DAYS)
    text = json.loads(post.calls[0][1])["message"]
    eq((len(calls), text.splitlines()[-1], d["push_error"]), (1, line, None), "새 자리 알림에 그 주말 날씨가 붙는다")
    eq(line in dict(urllib.parse.parse_qsl(post.calls[1][1].decode()))["text"], True, "텔레그램 알림에도 날씨가 붙는다")
    _, _, post = step(site, more, forecast=lambda: calls.append(1) or DAYS)
    eq((len(calls), len(post.calls)), (1, 0), "보낼 알림이 없으면 날씨를 읽지 않는다")

    with contextlib.redirect_stdout(io.StringIO()):
        post = Post()
        check.test_notify({"NTFY_TOPIC": "t"}, post, lambda: DAYS, date(2026, 12, 2))
    eq(json.loads(post.calls[0][1])["message"].splitlines()[-1], "12/4(금) 주말 " + line, "알림 테스트에 다가오는 주말 날씨를 넣는다")

    # 화면(docs/weather.js)과 같은 위치, 같은 코드표, 같은 기준을 쓴다
    js = (Path(__file__).parent / "docs" / "weather.js").read_text(encoding="utf-8")
    lat, lon = (float(v) for v in re.search(r"lat: ([\d.]+), lon: ([\d.]+)", js).groups())
    eq((lat, lon), weather.PLACE, "알림과 화면의 날씨 위치가 같다")
    table = js[js.index("const CODES = {"):js.index("const describe")]
    eq({int(m[1]): m[2] for m in re.finditer(r"\b(\d+): \['\w+', '([^']+)'\]", table)}, weather.CODES, "알림과 화면의 날씨 코드표가 같다")
    eq(("forecast_days=${DAYS}" in js, int(re.search(r"const DAYS = (\d+)", js)[1])), (True, weather.DAYS), "예보 일수가 같다")
    limits = {k: tuple(int(v) for v in re.search(rf"const {k} = \[(\d+), (\d+)\]", js).groups()) for k in ("WIND_CAUTION", "WIND_STRONG")}
    eq((limits["WIND_CAUTION"], limits["WIND_STRONG"]), (weather.WIND_CAUTION, weather.WIND_STRONG), "알림과 화면의 바람 기준이 같다")
    eq(tuple(re.search(r"const WIND_NAMES = \['', '([^']+)', '([^']+)'\]", js).groups()), weather.WIND_NAMES[1:], "바람 표시 이름이 같다")

    # 바람 단계: 하루 최대 풍속과 순간 최대 풍속 가운데 하나라도 기준을 넘으면 해당한다
    for wind, gust, want in ((7.9, 11.9, 0), (8.0, 5.0, 1), (3.0, 12.0, 1), (None, 15.9, 1), (11.0, None, 2), (2.0, 16.0, 2),
                             (None, None, 0), (10.9, 15.9, 1)):
        eq(weather.wind_level({"wind": wind, "gust": gust}), want, f"바람 단계: 최대 {wind}, 순간 {gust}")
    eq((weather.wind_peak({"wind": 9.7, "gust": 10.4}), weather.wind_peak({"wind": None, "gust": None})), (10.4, 0), "가장 센 바람 값")


def test_hardening() -> None:
    """보안 점검(2026-12-03)에서 나온 세 가지: 형식이 다른 응답, 알림 전송 예외, 토큰 꼴."""
    import collector
    import http.client

    # 자리 이름은 화면, 변경 기록, 알림 문구에 그대로 쓰이므로 수집 단계에서 확인한다
    eq(collector.site_name("A103"), "A103", "보통 이름은 그대로")
    eq(collector.site_name("  A1\x0003\n지금 예약 " + "가" * 50), ("A1 03 지금 예약 " + "가" * 50)[:20], "제어 문자를 빼고 길이를 줄인다")
    for bad in ({"x": 1}, 103, None, ["A103"], "", " \n"):
        try:
            collector.site_name(bad)
            eq("통과", "SiteError", f"글자가 아니거나 빈 이름은 수집 실패로 본다: {bad!r}")
        except SiteError:
            eq(True, True, "수집 실패")

    # 수집기를 거치지 않고 이상한 값이 들어와도 조용히 죽지 않고 실패로 기록한다
    site = Path(tempfile.mkdtemp())
    step(site, snap(weekend("2026-12-04", a=["A101"], b=[])))
    odd = snap(weekend("2026-12-04", a=["A101"], b=[]), weekend("2026-12-11", a=[{"x": 1}], b=[]))
    code, d, post = step(site, odd)
    eq((code, d["fail_streak"], d["last_error"]["message"]), (1, 1, "처리 오류: TypeError"), "비교 단계가 죽으면 실패로 기록한다")
    eq((d["known"], len(post.calls)), ({"2026-12-04|A": ["A101"], "2026-12-04|B": []}, 0), "실패한 회차의 값은 저장하지 않는다")
    code, d, _ = step(site, snap(weekend("2026-12-04", a=["A101"], b=[])))
    eq((code, d["fail_streak"], d["last_error"]), (0, 0, None), "다음 정상 응답에서 회복한다")

    # 이미 저장된 잘못된 값에서도 회복한다
    d["known"]["2026-12-11|A"] = [{"x": 1}]
    d["known"]["2026-12-11|B"] = "글자"
    d["known"][""] = ["A1"]
    (site / "data.json").write_text(json.dumps(d), "utf-8")
    code, d, post = step(site, snap(weekend("2026-12-04", a=["A101"], b=[]), weekend("2026-12-11", a=["A105"], b=[])))
    eq((code, d["known"]["2026-12-11|A"], d["last_error"]), (0, ["A105"], None), "저장된 값이 잘못돼 있으면 버리고 다시 시작한다")

    # 알림 전송: 어떤 예외가 나도 실행이 죽지 않고, 주소와 토큰이 문구에 남지 않는다
    class Raise:
        def __init__(self, exc):
            self.exc, self.calls = exc, []

        def __call__(self, url, body, headers):
            self.calls.append(url)
            if "telegram" in url:
                raise self.exc

    for exc in (http.client.InvalidURL(f"URL can't contain control characters. '/bot{TOKEN} /sendMessage'"),
                http.client.IncompleteRead(b""), RuntimeError(f"bot{TOKEN}")):
        failed = check.notify("제목", ["한 줄"], "https://example.com", ENV, Raise(exc))
        eq(failed, [f"telegram: {type(exc).__name__}"], f"{type(exc).__name__}도 잡아서 종류 이름만 남긴다")

    site = Path(tempfile.mkdtemp())
    step(site, snap(weekend("2026-12-04", a=["A101"], b=[])))
    more = snap(weekend("2026-12-04", a=["A101", "A102"], b=[]))
    code, d, post = step(site, more, post=Raise(http.client.IncompleteRead(b"")))
    eq((code, d["known"]["2026-12-04|A"], d["push_error"]), (0, ["A101", "A102"], "telegram: IncompleteRead"),
       "한쪽 전송이 죽어도 확인 결과는 저장한다")
    code, d, post = step(site, more, post=Raise(http.client.IncompleteRead(b"")))
    eq((len(post.calls), d["push_error"]), (0, None), "그래서 같은 알림을 되풀이하지 않는다")

    # 토큰에 공백이나 줄바꿈이 섞여 들어온 경우
    post = Post()
    failed = check.notify("제목", ["한 줄"], "https://example.com", {**ENV, "TELEGRAM_TOKEN": f" {TOKEN}\n"}, post)
    eq((failed, f"bot{TOKEN}/sendMessage" in post.calls[1][0]), ([], True), "앞뒤 공백과 줄바꿈은 떼고 보낸다")
    for bad in (TOKEN[:12] + " " + TOKEN[12:], TOKEN[:12] + "\t" + TOKEN[12:], "tok", TOKEN + "/../x"):
        post = Post()
        failed = check.notify("제목", ["한 줄"], "https://example.com", {**ENV, "TELEGRAM_TOKEN": bad}, post)
        eq((failed, [u for u, _, _ in post.calls if "telegram" in u]), (["telegram: 토큰 꼴이 아님"], []),
           "토큰 꼴이 아니면 주소를 만들지 않고 보내지도 않는다")
    eq(check.channels({"TELEGRAM_TOKEN": " ", "TELEGRAM_CHAT_ID": "42", "NTFY_TOPIC": "\n"}), [], "공백뿐인 값은 연결되지 않은 것으로 본다")
    eq(setup_push.TOKEN_RE is check.TOKEN_RE, True, "연결 도우미와 같은 토큰 꼴 기준을 쓴다")

    def broken(token, method, params=None, timeout=40):
        raise http.client.IncompleteRead(b"")
    real = setup_push.urllib.request.urlopen
    setup_push.urllib.request.urlopen = lambda *a, **k: (_ for _ in ()).throw(http.client.IncompleteRead(b""))
    try:
        try:
            setup_push.tg(TOKEN, "getMe")
            eq("통과", "RuntimeError", "도우미도 예외를 이유만 담아 올린다")
        except RuntimeError as exc:
            eq(TOKEN in str(exc), False, "도우미의 오류 문구에 토큰이 없다")
    finally:
        setup_push.urllib.request.urlopen = real


def test_gap() -> None:
    """확인이 오래 끊겼다가 다시 돌면 한 번 알리는지 본다(2026-12-08에 33시간 멈춘 일)."""
    from datetime import timedelta
    eq(check.gap_notice("2026-12-08T04:11:47+09:00", datetime(2026, 12, 9, 13, 41, tzinfo=KST)),
       "빈자리 확인이 12/8 04:11부터 약 33시간 멈췄다가 다시 시작했습니다.", "오래 끊긴 경우의 문구")
    eq(check.gap_notice("2026-12-09T12:11:00+09:00", datetime(2026, 12, 9, 13, 41, tzinfo=KST)),
       "빈자리 확인이 12/9 12:11부터 약 90분 멈췄다가 다시 시작했습니다.", "두 시간이 안 되면 분으로 적는다")
    eq(check.gap_notice("2026-12-09T13:36:00+09:00", datetime(2026, 12, 9, 13, 41, tzinfo=KST)), None, "평소 간격이면 알리지 않는다")
    for bad in (None, "", "어제", 5):
        eq(check.gap_notice(bad, NOW), None, f"이전 시각이 없거나 잘못됐으면 알리지 않는다: {bad!r}")

    site = Path(tempfile.mkdtemp())
    same = snap(weekend("2026-12-04", a=["A101"], b=[]))
    step(site, same)
    later = NOW + timedelta(hours=33, minutes=30)
    code, d, post = step(site, same, now=later)
    text = json.loads(post.calls[0][1])
    eq((code, len(post.calls), text["message"]), (0, 2, "빈자리 확인이 12/2 09:00부터 약 34시간 멈췄다가 다시 시작했습니다."),
       "바뀐 자리가 없어도 다시 시작했다고 알린다")
    eq(text["click"], "https://someone.github.io/camp/", "누르면 대시보드가 열린다")
    code, d, post = step(site, same, now=later + timedelta(minutes=5))
    eq(len(post.calls), 0, "다음 실행부터는 다시 알리지 않는다")

    more = snap(weekend("2026-12-04", a=["A101", "A102"], b=[]))
    code, d, post = step(site, more, now=later + timedelta(hours=3))
    lines = json.loads(post.calls[0][1])["message"].splitlines()
    eq((lines[0].startswith("빈자리 확인이 12/3 18:35부터 약 3시간"), lines[1]), (True, "12/4(금) A구역 빈자리 A102"),
       "새 자리가 있으면 멈췄다는 줄 뒤에 이어서 알린다")
    code, d, post = step(site, same, cfg={"notify": False}, now=later + timedelta(hours=9))
    eq(len(post.calls), 0, "알림을 꺼 두었으면 보내지 않는다")


def test_chain() -> None:
    """이어 달리기 관리(chain.py): 걸린 실행, 갈라진 줄, 죽은 줄을 가려 다음 실행을 정하는지 본다."""
    from datetime import timedelta, timezone
    now = datetime(2026, 12, 9, 5, 0, 0, tzinfo=timezone.utc)

    def run(rid, status, age, title="빈자리 확인 (이어 달리기)", idle=None, event="workflow_dispatch"):
        created = now - timedelta(seconds=age)
        updated = now - timedelta(seconds=age if idle is None else idle)
        return {"databaseId": rid, "status": status, "event": event, "displayTitle": title,
                "createdAt": created.strftime("%Y-%m-%dT%H:%M:%SZ"), "updatedAt": updated.strftime("%Y-%m-%dT%H:%M:%SZ")}
    G = "빈자리 확인 (지킴이)"

    eq((chain.role_of(run(1, "waiting", 5)), chain.role_of(run(1, "waiting", 5, G)), chain.role_of(run(1, "waiting", 5, "빈자리 확인"))),
       ("main", "guard", "main"), "이름으로 줄을 가린다")
    for status, age, idle, want, what in (
            ("waiting", 200, None, True, "기다리는 실행은 살아 있다"),
            ("in_progress", 30, None, True, "돌고 있는 실행은 살아 있다"),
            ("waiting", 1201, None, False, "20분 넘게 끝나지 않으면 걸린 것이다"),
            ("queued", 10, None, True, "방금 건 실행은 대기열에 있어도 살아 있다"),
            ("queued", 120588, None, False, "대기열에 33시간 머문 실행은 걸린 것이다"),
            ("queued", 181, None, False, "대기열에 3분 넘게 그대로면 걸린 것이다"),
            ("queued", 300, 20, True, "대기를 마치고 러너를 기다리는 실행은 살아 있다"),
            ("completed", 5, None, False, "끝난 실행은 세지 않는다")):
        eq(chain.is_live(run(1, status, age, idle=idle), now), want, what)
    eq(chain.is_live({"databaseId": 1, "status": "waiting", "createdAt": "이상한 값"}, now), False, "시각을 읽지 못하면 세지 않는다")

    # 평소: 확인 줄 실행 10이 돌고 있고 지킴이 줄의 20이 기다리는 중
    me = run(10, "in_progress", 280)
    usual = [me, run(20, "waiting", 100, G), run(9, "completed", 560)]
    eq(chain.gate("main", "workflow_dispatch", True, 10, usual, now), {"proceed": True, "check": True, "stale": [], "why": "빈자리를 확인합니다."}, "평소의 확인")
    plan = chain.after("main", "workflow_dispatch", True, 10, usual, now)
    eq((plan["main"], plan["guard"]), ("cont", False), "평소에는 다음 확인만 건다")

    # 지킴이 줄이 죽은 경우
    plan = chain.after("main", "workflow_dispatch", True, 10, [me, run(20, "queued", 5000, G)], now)
    eq((plan["main"], plan["guard"]), ("cont", True), "지킴이 줄에 살아 있는 실행이 없으면 대신 걸어 준다")
    eq(chain.gate("main", "workflow_dispatch", True, 10, [me, run(20, "queued", 5000, G)], now)["stale"], [20], "걸린 실행은 취소를 시도할 목록에 넣는다")

    # 다음 확인이 이미 걸려 있는 경우(줄이 둘로 갈라졌다가 합쳐지는 길)
    plan = chain.after("main", "workflow_dispatch", True, 10, [me, run(11, "waiting", 30), run(20, "waiting", 100, G)], now)
    eq((plan["main"], plan["guard"]), (None, False), "다음 확인이 이미 걸려 있으면 또 걸지 않는다")
    twin = [run(10, "in_progress", 300), run(12, "in_progress", 280), run(20, "waiting", 100, G)]
    eq(chain.gate("main", "workflow_dispatch", True, 12, twin, now)["proceed"], False, "같은 줄에서 뒤에 걸린 실행은 물러난다")
    eq(chain.gate("main", "workflow_dispatch", True, 10, twin, now)["proceed"], True, "먼저 걸린 실행은 계속한다")

    # 지킴이의 눈으로
    guard = run(20, "in_progress", 560, G)
    eq(chain.gate("guard", "workflow_dispatch", True, 20, [guard, run(11, "waiting", 100)], now),
       {"proceed": True, "check": False, "stale": [], "why": "지킴이 줄: 확인 줄이 살아 있는지 봅니다."}, "지킴이는 빈자리를 확인하지 않는다")
    plan = chain.after("guard", "workflow_dispatch", True, 20, [guard, run(11, "waiting", 100)], now)
    eq((plan["main"], plan["guard"]), (None, True), "확인 줄이 살아 있으면 자기 다음 실행만 건다")
    plan = chain.after("guard", "workflow_dispatch", True, 20, [guard, run(11, "queued", 120588)], now)
    eq((plan["main"], plan["guard"]), ("now", True), "확인 줄이 걸려 있으면 확인을 바로 실행시킨다(2026-12-08의 경우)")
    plan = chain.after("guard", "workflow_dispatch", True, 20, [guard, run(9, "completed", 900)], now)
    eq(plan["main"], "now", "확인 줄에 실행이 아예 없어도 바로 실행시킨다")
    eq(chain.gate("guard", "workflow_dispatch", True, 22, [run(20, "in_progress", 30, G), run(22, "in_progress", 20, G)], now)["proceed"], False,
       "지킴이가 둘이면 뒤의 것이 물러난다")

    # 예약 실행과 직접 실행
    sched = run(30, "in_progress", 10, "빈자리 확인", event="schedule")
    eq(chain.gate("main", "schedule", False, 30, [sched, run(11, "waiting", 100)], now)["check"], False, "확인 줄이 살아 있으면 예약 실행은 확인을 건너뛴다")
    eq(chain.gate("main", "schedule", False, 30, [sched, run(11, "queued", 120588)], now)["check"], True, "걸린 실행뿐이면 예약 실행이 확인한다")
    plan = chain.after("main", "schedule", False, 30, [sched, run(11, "queued", 120588)], now)
    eq((plan["main"], plan["guard"]), ("cont", True), "예약 실행이 두 줄을 모두 다시 시작시킨다")
    plan = chain.after("main", "schedule", False, 30, [sched, run(11, "waiting", 100), run(20, "waiting", 100, G)], now)
    eq((plan["main"], plan["guard"]), (None, False), "두 줄이 살아 있으면 예약 실행은 아무것도 걸지 않는다")
    manual = run(40, "in_progress", 10, "빈자리 확인")
    eq(chain.gate("main", "workflow_dispatch", False, 40, [manual, run(11, "waiting", 100)], now)["check"], True, "직접 실행은 언제나 확인한다")
    eq(chain.after("main", "workflow_dispatch", False, 40, [manual, run(11, "waiting", 100)], now)["main"], None, "직접 실행은 이어 달리기가 살아 있으면 줄을 늘리지 않는다")
    eq(chain.after("main", "workflow_dispatch", False, 40, [manual], now)["main"], "cont", "이어 달리기가 없으면 직접 실행이 시작시킨다")

    # 대기 시간 설정이 빠져 바로 시작된 경우: 쉬지 않고 도는 일이 없어야 한다
    fast = run(50, "in_progress", 15)
    plan = chain.after("main", "workflow_dispatch", True, 50, [fast, run(20, "waiting", 100, G)], now)
    eq((plan["main"], len(plan["notes"])), (None, 1), "대기 없이 시작된 확인은 다음 확인을 걸지 않는다")
    fast_guard = run(60, "in_progress", 15, G)
    plan = chain.after("guard", "workflow_dispatch", True, 60, [fast_guard, run(11, "waiting", 100)], now)
    eq(plan["guard"], False, "대기 없이 시작된 지킴이는 다음 지킴이를 걸지 않는다")

    # 걸어 두기: 자리를 잡았는지 확인하고, 대기열에 걸리면 다시 건다
    class Gh:
        def __init__(self, statuses, fail_first=False):
            self.statuses, self.fail_first = list(statuses), fail_first   # 걸 때마다 생기는 실행이 거칠 상태들
            self.runs, self.calls, self.next_id = [run(10, "in_progress", 280)], [], 100

        def __call__(self, cmd, **kwargs):
            self.calls.append(cmd[1:3])
            if cmd[1:3] == ["workflow", "run"]:
                if self.fail_first:
                    self.fail_first = False
                    return type("R", (), {"returncode": 1, "stdout": "", "stderr": "HTTP 500"})()
                title = G if "role=guard" in cmd else ("빈자리 확인 (이어 달리기)" if any(c.startswith("cont=") for c in cmd) else "빈자리 확인")
                self.runs.insert(0, dict(run(self.next_id, "queued", 1, title), states=list(self.statuses.pop(0))))
                self.next_id += 1
                return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()
            for r in self.runs:  # 목록을 읽을 때마다 새 실행의 상태가 한 단계씩 나아간다
                if r.get("states"):
                    r["status"] = r["states"].pop(0)
            return type("R", (), {"returncode": 0, "stdout": json.dumps([{k: v for k, v in r.items() if k != "states"} for r in self.runs]), "stderr": ""})()

    quiet = contextlib.redirect_stdout(io.StringIO())
    with quiet:
        gh = Gh([["queued", "waiting"]])
        eq((chain.dispatch("cont", 10, "main", gh, sleep=lambda s: None), sum(c == ["workflow", "run"] for c in gh.calls)), (True, 1), "자리를 잡으면 한 번으로 끝난다")
        gh = Gh([["queued"] * 20, ["waiting"]])
        eq((chain.dispatch("cont", 10, "main", gh, sleep=lambda s: None), sum(c == ["workflow", "run"] for c in gh.calls)), (True, 2), "대기열에 걸리면 다시 건다")
        gh = Gh([["waiting"]], fail_first=True)
        eq((chain.dispatch("guard", 10, "main", gh, sleep=lambda s: None), sum(c == ["workflow", "run"] for c in gh.calls)), (True, 2), "걸기가 실패하면 다시 시도한다")
        gh = Gh([["queued"] * 20] * 3)
        eq((chain.dispatch("now", 10, "main", gh, sleep=lambda s: None), sum(c == ["workflow", "run"] for c in gh.calls)), (False, chain.DISPATCH_TRIES), "끝내 안 되면 포기하고 알린다")
        gh = Gh([["in_progress"]])
        chain.dispatch("now", 10, "main", gh, sleep=lambda s: None)
    eq(gh.runs[0]["displayTitle"], "빈자리 확인", "바로 확인은 대기 없이 도는 실행으로 건다")

    # 워크플로의 이름 규칙과 맞는지
    yml = (Path(__file__).parent / ".github" / "workflows" / "check.yml").read_text(encoding="utf-8")
    eq((f"({chain.GUARD_MARK})" in yml, f"({chain.CONT_MARK})" in yml, "python3 chain.py gate" in yml, "python3 chain.py after" in yml),
       (True, True, True, True), "워크플로가 같은 이름 규칙과 명령을 쓴다")


if __name__ == "__main__":
    test_flow()
    test_config()
    test_failure()
    test_misc()
    test_setup()
    test_map()
    test_weather()
    test_alert_weather()
    test_hardening()
    test_gap()
    test_chain()
    print(f"통과: {count}건 대조")
