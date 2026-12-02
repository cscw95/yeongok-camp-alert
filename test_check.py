"""check.py 시험. 예약 사이트와 알림 서비스에는 접속하지 않는다(가짜 수집 결과와 가짜 전송).

실행:  python3 test_check.py
"""
import contextlib
import io
import json
import tempfile
from datetime import datetime
from pathlib import Path

import check
import setup_push
from collector import KST, SiteError

NOW = datetime(2026, 12, 2, 9, 0, tzinfo=KST)
ENV = {"GITHUB_REPOSITORY": "Someone/camp", "NTFY_TOPIC": "topic-x", "TELEGRAM_TOKEN": "tok", "TELEGRAM_CHAT_ID": "42"}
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


def step(site: Path, snapshot, cfg=None, env=ENV, post=None):
    """한 번 확인하고 (종료 코드, data.json, 전송 기록)을 돌려준다. snapshot이 예외면 수집 실패."""
    post = post or Post()

    def fake(zones, now=None):
        if isinstance(snapshot, Exception):
            raise snapshot
        return snapshot

    with contextlib.redirect_stdout(io.StringIO()):  # 실행 요약 출력은 시험에서 보지 않는다
        code = check.run(site, {**check.DEFAULT_CONFIG, **(cfg or {})}, env, fake, post, NOW)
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
    eq("bottok/sendMessage" in post.calls[1][0], True, "텔레그램 주소")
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
    eq("tok" in json.dumps(d) or "topic-x" in json.dumps(d), False, "공개되는 파일에 토큰과 주제를 쓰지 않는다")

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

    post = Post()
    check.notify("제목", [f"{n}번" for n in range(12)], "https://example.com", {"NTFY_TOPIC": "t"}, post)
    eq(json.loads(post.calls[0][1])["message"].splitlines()[-1], "외 4건", "긴 알림은 줄인다")
    eq("actions" in json.loads(post.calls[0][1]), False, "저장소를 모르면 대시보드 단추를 달지 않는다")

    with contextlib.redirect_stdout(io.StringIO()):
        eq(check.test_notify({}, Post()), 1, "알림 경로가 없으면 테스트 실패")
        eq(check.test_notify({"NTFY_TOPIC": "t"}, Post()), 0, "알림 테스트 성공")
        eq(check.test_notify({"NTFY_TOPIC": "t"}, Post(fail="ntfy")), 1, "전송에 실패하면 테스트 실패")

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
    drawn = set(re.findall(r"^    (\w+): \(\) => \[", text, re.M))
    eq(kinds <= drawn, True, "표에 나온 그림 종류가 모두 그려져 있다")
    page = (docs / "index.html").read_text(encoding="utf-8")
    eq(f"weather.js?v={check.VERSION}" in page, True, "화면이 같은 판의 날씨 파일을 읽는다")


if __name__ == "__main__":
    test_flow()
    test_config()
    test_failure()
    test_misc()
    test_setup()
    test_map()
    test_weather()
    print(f"통과: {count}건 대조")
