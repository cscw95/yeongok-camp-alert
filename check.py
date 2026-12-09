"""연곡솔향기 캠핑장 금~일 연박 빈자리 확인 한 번 (GitHub Actions에서 실행).

실행:  python3 check.py --site site
  1. site/data.json(이전 확인 결과)을 읽는다.
  2. 예약 현황을 한 번 수집해 이전 결과와 비교한다.
  3. 새 결과를 site/data.json에 쓰고, 새 자리가 있으면 휴대폰으로 알린다.
계속 떠 있는 프로그램이 아니므로 다음 실행이 알아야 할 것은 모두 data.json에 담는다.
표준 라이브러리만 쓴다.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

import weather
from collector import KST, SiteError, collect

VERSION = "cloud-1.7.0"
ZONES = ("A", "B")
HERE = Path(__file__).resolve().parent
DEFAULT_CONFIG = {"notify": True, "mode": "any", "muted": []}
MAX_EVENTS = 200
MAX_LINES = 8  # 알림 한 건에 담는 줄 수(날씨 줄 포함)
FAIL_ALERT = 6  # 이만큼 연속으로 실패하면 한 번 알린다
GAP_ALERT = timedelta(minutes=60)  # 확인이 이보다 오래 끊겼다가 다시 돌면 한 번 알린다
TITLE = "연곡솔향기 캠핑장 빈자리"
RESERV_URL = "https://camping.gtdc.or.kr/pub/reserv.do"
TOKEN_RE = re.compile(r"^\d{5,}:[A-Za-z0-9_-]{30,}$")  # 텔레그램 봇 토큰의 꼴. 이 꼴이 아니면 주소에 넣지 않는다.


def load_config(path: Path) -> dict:
    """config.json을 읽는다. 없거나 잘못된 값은 기본값으로 둔다."""
    cfg = dict(DEFAULT_CONFIG)
    try:
        saved = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return cfg
    if not isinstance(saved, dict):
        return cfg
    if isinstance(saved.get("notify"), bool):
        cfg["notify"] = saved["notify"]
    if saved.get("mode") in ("zero", "any"):
        cfg["mode"] = saved["mode"]
    if isinstance(saved.get("muted"), list):
        cfg["muted"] = [str(k)[:10] for k in saved["muted"]][:20]
    return cfg


def load_prev(site: Path) -> dict:
    try:
        prev = json.loads((site / "data.json").read_text("utf-8"))
        return prev if isinstance(prev, dict) else {}
    except (OSError, ValueError):
        return {}


def clean_known(known) -> dict:
    """저장돼 있던 '주말|구역' -> 자리 이름 목록에서 꼴이 맞는 항목만 남긴다.

    잘못된 값이 한 번 저장되면 그 뒤의 비교가 매번 죽으므로, 읽을 때 버려서 스스로 회복하게 한다.
    """
    if not isinstance(known, dict):
        return {}
    return {k: v for k, v in known.items()
            if isinstance(k, str) and "|" in k and isinstance(v, list) and all(isinstance(n, str) for n in v)}


def save_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), "utf-8")
    tmp.replace(path)


def diff(snapshot: dict, known: dict, config: dict, first: bool, today: date):
    """이전에 확인한 자리(known)와 비교해 변경 기록, 알림, 새 known을 만든다.

    known은 '주말|구역' -> 사이트 이름 목록. 조회에 실패한 구역은 이전 값을 그대로 둔다.
    알림은 (주말, 예약 달, 문구) 묶음이다.
    """
    events, alerts = [], []
    nxt = {}
    for kid, names in known.items():  # 지난 주말은 버린다
        try:
            if date.fromisoformat(kid.split("|")[0]) + timedelta(days=2) >= today:
                nxt[kid] = list(names)
        except ValueError:
            pass
    ts = snapshot["fetched_at"]
    for w in snapshot["weekends"]:
        if w["status"] != "open":
            continue
        for letter, z in w["zones"].items():
            if z.get("note"):
                continue
            kid = f"{w['key']}|{letter}"
            names = [s["name"] for s in z["sites"]]
            if not all(isinstance(n, str) for n in names):  # 수집기가 걸러 주지만, 저장되면 뒤의 실행이 계속 죽으므로 한 번 더 본다
                raise TypeError("자리 이름이 글자가 아님")
            old = nxt.get(kid)
            nxt[kid] = names
            base = {"ts": ts, "weekend": w["key"], "label": w["label"], "zone": letter}
            if old is None:
                if not first:
                    events.append({**base, "type": "open", "sites": names})
                    if names:
                        alerts.append((w["key"], w["month"], f"{w['label']} {letter}구역 예약 오픈, 연박 가능 {len(names)}면"))
                continue
            added = [n for n in names if n not in old]
            removed = sorted(set(old) - set(names))
            if added:
                events.append({**base, "type": "add", "sites": added})
                if config["mode"] == "any" or not old:
                    shown = ", ".join(added[:6]) + (" 외" if len(added) > 6 else "")
                    alerts.append((w["key"], w["month"], f"{w['label']} {letter}구역 빈자리 {shown}"))
            if removed:
                events.append({**base, "type": "gone", "sites": removed})
    muted = set(config["muted"])
    return events, [a for a in alerts if a[0] not in muted], nxt


def http_post(url: str, body: bytes, headers: dict) -> None:
    req = urllib.request.Request(url, data=body, headers={"User-Agent": "camp-alert", **headers})
    with urllib.request.urlopen(req, timeout=20) as res:
        res.read()


def secret(env, name: str) -> str:
    """Secret 값을 읽는다. 손으로 넣다가 붙은 앞뒤 공백과 줄바꿈은 뗀다."""
    return (env.get(name) or "").strip()


def channels(env) -> list[str]:
    """휴대폰 알림을 보낼 수 있게 설정된 경로."""
    out = []
    if secret(env, "NTFY_TOPIC"):
        out.append("ntfy")
    if secret(env, "TELEGRAM_TOKEN") and secret(env, "TELEGRAM_CHAT_ID"):
        out.append("telegram")
    return out


def dashboard_url(env) -> str | None:
    owner, _, name = (env.get("GITHUB_REPOSITORY") or "").partition("/")
    return f"https://{owner.lower()}.github.io/{name}/" if owner and name else None


def gap_notice(prev_at, now: datetime) -> str | None:
    """확인이 오래 끊겼다가 다시 돌기 시작했으면 그 사실을 알리는 한 줄. 끊긴 적이 없으면 None.

    GitHub의 실행이 걸려 이어 달리기가 멈추면 그동안은 알림도 오지 않는다. 다시 돌기 시작한 첫 실행이
    언제부터 얼마나 비었는지 알려, 그 사이에 놓친 자리가 있을 수 있음을 알게 한다.
    """
    try:
        last = datetime.fromisoformat(prev_at)
        gap = now - last
    except (TypeError, ValueError):
        return None
    if gap < GAP_ALERT:
        return None
    hours = gap.total_seconds() / 3600
    span = f"약 {round(hours)}시간" if hours >= 2 else f"약 {round(hours * 60)}분"
    return f"빈자리 확인이 {last.month}/{last.day} {last:%H:%M}부터 {span} 멈췄다가 다시 시작했습니다."


def compose(alerts: list, days: dict) -> list[str]:
    """알림 문구를 줄 단위로 만든다. 주말마다 그 주말의 날씨 한 줄을 붙이고, 길면 줄인다.

    alerts는 diff가 돌려준 (주말, 예약 달, 문구) 묶음이고 주말 순서로 모여 있다. days는 날짜별 예보(없으면 빈 값).
    """
    lines, used = [], 0
    for i, (key, _, text) in enumerate(alerts):
        if len(lines) >= MAX_LINES:
            break
        lines.append(text)
        used = i + 1
        last_of_weekend = i + 1 == len(alerts) or alerts[i + 1][0] != key
        if last_of_weekend and days and len(lines) < MAX_LINES:
            try:
                line = weather.weekend_line(days, date.fromisoformat(key))
            except ValueError:
                line = None
            if line:
                lines.append(line)
    if used < len(alerts):
        lines.append(f"외 {len(alerts) - used}건")
    return lines


def notify(title: str, lines: list[str], click: str, env, post=http_post) -> list[str]:
    """설정된 경로로 알림을 보낸다. 실패한 경로의 이름과 이유를 돌려준다(주소와 토큰은 담지 않는다).

    전송 중에 어떤 예외가 나도 여기서 잡는다. 예외 문구에는 토큰이 든 주소가 실릴 수 있어 종류 이름만 남기고,
    한쪽 경로가 죽어도 다른 경로와 그 뒤의 저장이 이어지게 한다.
    """
    text = "\n".join(lines)
    board = dashboard_url(env)
    failed = []
    topic, token, chat = secret(env, "NTFY_TOPIC"), secret(env, "TELEGRAM_TOKEN"), secret(env, "TELEGRAM_CHAT_ID")
    if topic:
        msg = {"topic": topic, "title": title, "message": text, "click": click, "tags": ["tent"]}
        if board:
            msg["icon"] = board + "icon.png"
            msg["actions"] = [{"action": "view", "label": "대시보드", "url": board}]
        try:
            post((secret(env, "NTFY_SERVER") or "https://ntfy.sh").rstrip("/"),
                 json.dumps(msg).encode(), {"Content-Type": "application/json"})
        except Exception as exc:
            failed.append(f"ntfy: {type(exc).__name__}")
    if token and chat:
        body = f"{title}\n{text}\n예약: {click}" + (f"\n대시보드: {board}" if board else "")
        form = {"chat_id": chat, "text": body, "disable_web_page_preview": "true"}
        if not TOKEN_RE.match(token):
            failed.append("telegram: 토큰 꼴이 아님")
        else:
            try:
                post(f"https://api.telegram.org/bot{token}/sendMessage",
                     urllib.parse.urlencode(form).encode(), {"Content-Type": "application/x-www-form-urlencoded"})
            except Exception as exc:
                failed.append(f"telegram: {type(exc).__name__}")
    return failed


def run(site: Path, config: dict, env=os.environ, collect_fn=collect, post=http_post, now: datetime | None = None,
        forecast=weather.fetch) -> int:
    """한 번 확인한다. 수집에 성공하면 0, 실패하면 1을 돌려준다(어느 쪽이든 data.json은 쓴다).

    날씨(forecast)는 보낼 알림이 있을 때만 읽는다. 읽지 못하면 알림은 날씨 없이 나간다.
    """
    now = now or datetime.now(KST)
    prev = load_prev(site)
    snapshot = prev.get("snapshot") if isinstance(prev.get("snapshot"), dict) else None
    known = clean_known(prev.get("known"))
    events = prev.get("events") if isinstance(prev.get("events"), list) else []
    streak = prev.get("fail_streak") if isinstance(prev.get("fail_streak"), int) else 0
    ways = channels(env)
    out = {
        "version": VERSION, "checked_at": now.isoformat(timespec="seconds"), "snapshot": snapshot,
        "known": known, "events": events, "config": config, "last_error": None, "fail_streak": 0,
        "push": ways, "push_error": None, "repo": env.get("GITHUB_REPOSITORY") or None,
    }
    try:
        fresh = collect_fn(ZONES, now=now)
        # 비교와 문구 만들기도 여기서 한다. 응답 형식이 달라 이 단계가 죽어도 실패로 기록하고 다음 실행으로 넘어간다.
        new_events, alerts, new_known = diff(fresh, known, config, first=snapshot is None, today=now.date())
        lines = compose(alerts, forecast()) if alerts and config["notify"] and ways else []
        notice = gap_notice(prev.get("checked_at"), now)
        if notice:
            print(notice)
            if config["notify"] and ways:
                lines.insert(0, notice)
        parts = [w["label"] + " " + " ".join(f"{k} {len(z['sites'])}면" for k, z in w["zones"].items())
                 for w in fresh["weekends"] if w["status"] == "open"]
    except Exception as exc:  # 사이트 무응답, 응답 구조 변화 등. 이전 결과는 그대로 둔다.
        # 공개되는 파일에는 오류의 종류만 적는다. 자세한 내용은 실행 기록에 남긴다.
        message = str(exc) if isinstance(exc, SiteError) else f"처리 오류: {type(exc).__name__}"
        if not isinstance(exc, SiteError):
            print(f"처리 오류 내용: {exc!r}"[:300])
        out["last_error"] = {"ts": out["checked_at"], "message": message}
        out["fail_streak"] = streak + 1
        if out["fail_streak"] == FAIL_ALERT and config["notify"] and ways:
            failed = notify("연곡솔향기 캠핑장 확인 실패",
                            [f"예약 현황 조회가 {FAIL_ALERT}번 연속 실패했습니다.", message[:120]],
                            dashboard_url(env) or RESERV_URL, env, post)
            out["push_error"] = ", ".join(failed) or None
        save_json(site / "data.json", out)
        print(f"확인 실패({out['fail_streak']}번째): {message}")
        return 1

    out.update(snapshot=fresh, known=new_known, events=(events + new_events)[-MAX_EVENTS:])
    # 알림을 보내기 전에 먼저 저장한다. 전송 도중 실행이 끊겨도 다음 실행이 같은 자리를 다시 알리지 않는다.
    save_json(site / "data.json", out)
    sent = 0
    if lines:
        click = f"{RESERV_URL}?tmonth={alerts[0][1]}" if alerts else (dashboard_url(env) or RESERV_URL)
        failed = notify(TITLE, lines, click, env, post)
        print(f"알림 문구 {len(lines)}줄, 그중 날씨 {sum(1 for x in lines if x.startswith('날씨: '))}줄"
              + (f" (날씨를 읽지 못함: {weather.last_error})" if weather.last_error else ""))
        sent = len(alerts)
        if failed:
            out["push_error"] = ", ".join(failed)
            save_json(site / "data.json", out)

    print("확인 완료: " + (" / ".join(parts) or "열린 주말 없음"))
    print(f"변경 {len(new_events)}건, 알림 대상 {len(alerts)}건, 보낸 알림 {sent}건, 알림 경로 {', '.join(ways) or '없음'}")
    if out["push_error"]:
        print(f"알림 전송 실패: {out['push_error']}")
    return 0


def test_notify(env=os.environ, post=http_post, forecast=weather.fetch, today: date | None = None) -> int:
    ways = channels(env)
    if not ways:
        print("알림 경로가 없습니다. 저장소의 Secrets에 NTFY_TOPIC 또는 TELEGRAM_TOKEN과 TELEGRAM_CHAT_ID를 넣어 주세요.")
        return 1
    lines = ["알림 테스트입니다. 이렇게 표시됩니다."]
    today = today or datetime.now(KST).date()
    fri = today + timedelta(days=(4 - today.weekday()) % 7)  # 다가오는 금요일(오늘이 금요일이면 오늘)
    sample = weather.weekend_line(forecast(), fri)
    if sample:
        lines.append(f"{fri.month}/{fri.day}(금) 주말 {sample}")
    failed = notify(TITLE, lines, dashboard_url(env) or RESERV_URL, env, post)
    if failed:
        print(f"알림 전송 실패: {', '.join(failed)}")
        return 1
    print(f"알림을 보냈습니다: {', '.join(ways)} (날씨 줄 {'포함' if sample else '없음: ' + str(weather.last_error)})")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="연곡솔향기 캠핑장 빈자리 확인 한 번")
    ap.add_argument("--site", default="site", help="data.json을 읽고 쓸 폴더")
    ap.add_argument("--config", default=str(HERE / "config.json"))
    ap.add_argument("--strict", action="store_true", help="수집에 실패하면 실패로 끝낸다")
    ap.add_argument("--test-notify", action="store_true", help="휴대폰 알림 테스트만 보낸다")
    args = ap.parse_args(argv)
    if args.test_notify:
        return test_notify()
    code = run(Path(args.site), load_config(Path(args.config)))
    return code if args.strict else 0


if __name__ == "__main__":
    sys.exit(main())
