"""이어 달리기 관리 (GitHub Actions 안에서 실행).

빈자리 확인은 끝날 때마다 다음 확인을 스스로 걸어 두는 이어 달리기로 돈다. 걸어 둔 실행이 GitHub 쪽에서
걸려 버리거나 실행이 도중에 죽으면 이어 달리기가 끊기므로, 줄을 둘로 나눠 서로를 살피게 한다.

  확인 줄(main):  약 5분마다 빈자리를 확인하고 다음 확인을 걸어 둔다.
  지킴이 줄(guard): 약 10분마다 깨어나 확인 줄이 살아 있는지만 본다. 죽어 있으면 확인을 바로 한 번 실행시킨다.

두 줄은 서로의 다음 실행이 걸려 있는지도 살펴 없으면 대신 걸어 준다. 한 줄이 끊겨도 다른 줄이 되살리므로
둘이 동시에 끊겨야만 멈춘다. 그때는 예약 실행(하루 두세 번)이나 직접 실행이 다시 시작시킨다.

걸어 둔 실행은 정말 생겼는지 확인하고, 대기열에 걸린 채 움직이지 않으면 다시 건다.

실행:  python3 chain.py gate            확인하기 전에: 이번 실행이 할 일을 정한다
       python3 chain.py after           끝난 뒤에: 다음 실행들을 걸어 둔다
표준 라이브러리와 gh 명령만 쓴다.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone

WORKFLOW = "check.yml"
GUARD_MARK = "지킴이"      # 지킴이 줄 실행의 이름에 들어가는 말(워크플로의 run-name과 같아야 한다)
CONT_MARK = "이어 달리기"  # 확인 줄에서 스스로 걸어 둔 실행의 이름에 들어가는 말
STALE = 1200           # 이보다 오래 끝나지 않은 실행은 걸린 것으로 본다(대기 9분 + 제한 6분보다 넉넉하게)
QUEUED_GRACE = 180     # 대기열 상태가 이보다 오래 그대로면 걸린 것으로 본다(정상이면 몇 초 안에 바뀐다)
MIN_WAIT = 120         # 스스로 걸어 둔 실행이 이보다 빨리 시작했으면 대기 시간 설정이 빠진 것이다
VERIFY_TRIES = 6       # 걸어 둔 실행이 생겼는지 확인하는 횟수
VERIFY_WAIT = 5        # 그 사이 간격(초)
DISPATCH_TRIES = 3     # 걸기를 다시 시도하는 횟수
STARTED = ("waiting", "in_progress", "pending", "completed")  # 걸어 둔 실행이 자리를 잡았다고 볼 상태


def parse_time(text) -> datetime | None:
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None


def role_of(run: dict) -> str:
    return "guard" if GUARD_MARK in str(run.get("displayTitle") or "") else "main"


def is_live(run: dict, now: datetime) -> bool:
    """끝나지 않았고 걸리지도 않은 실행인지.

    대기열(queued)은 걸어 둔 직후나 러너를 기다릴 때 잠깐 거치는 상태다. 그 상태로 오래 머물러 있으면
    GitHub 쪽에서 걸린 것이다(2026-12-08에 이런 실행 하나가 33시간 동안 남아 있었고 취소도 되지 않았다).
    """
    status = run.get("status")
    if status == "completed":
        return False
    created, updated = parse_time(run.get("createdAt")), parse_time(run.get("updatedAt"))
    if created is None:
        return False
    if status == "queued":
        return (now - (updated or created)).total_seconds() <= QUEUED_GRACE
    return (now - created).total_seconds() <= STALE


def live_others(runs: list, me: int, role: str, now: datetime) -> list:
    return [r for r in runs if r.get("databaseId") != me and role_of(r) == role and is_live(r, now)]


def gate(role: str, event: str, cont: bool, me: int, runs: list, now: datetime) -> dict:
    """확인하기 전에 정한다: 계속할지(proceed), 빈자리를 확인할지(check), 걸려 있어 취소를 시도할 실행(stale)."""
    stale = [r["databaseId"] for r in runs
             if r.get("databaseId") != me and r.get("status") != "completed" and not is_live(r, now)]
    # 같은 줄에서 나보다 먼저 걸린 실행이 지금 돌고 있으면 줄이 둘로 갈라진 것이므로 뒤의 것이 물러난다
    twin = [r for r in live_others(runs, me, role, now) if r.get("status") == "in_progress" and r["databaseId"] < me]
    if twin and (cont or role == "guard"):
        return {"proceed": False, "check": False, "stale": stale, "why": f"같은 줄의 실행 {twin[0]['databaseId']}이 먼저 돌고 있어 물러납니다."}
    if role == "guard":
        return {"proceed": True, "check": False, "stale": stale, "why": "지킴이 줄: 확인 줄이 살아 있는지 봅니다."}
    if event == "schedule" and live_others(runs, me, "main", now):
        return {"proceed": True, "check": False, "stale": stale, "why": "확인 줄이 살아 있으므로 이번 예약 실행은 확인을 건너뜁니다."}
    return {"proceed": True, "check": True, "stale": stale, "why": "빈자리를 확인합니다."}


def after(role: str, event: str, cont: bool, me: int, runs: list, now: datetime) -> dict:
    """끝난 뒤에 정한다: 확인 줄에 무엇을 걸지(main: None, 'cont' 대기 뒤 확인, 'now' 바로 확인), 지킴이를 걸지(guard)."""
    notes = []
    mine = next((r for r in runs if r.get("databaseId") == me), None)
    created = parse_time(mine.get("createdAt")) if mine else None
    too_fast = bool(cont and created and (now - created).total_seconds() < MIN_WAIT)
    if too_fast:
        notes.append("대기 없이 바로 시작됐습니다. 대기 시간 설정(Environments)이 빠진 것으로 보고, 같은 줄의 다음 실행은 걸지 않습니다.")
    main_live = live_others(runs, me, "main", now)
    guard_live = live_others(runs, me, "guard", now)
    if role == "guard":
        main = None if main_live else "now"
        guard = not guard_live and not too_fast
        if main:
            notes.append("확인 줄에 살아 있는 실행이 없어 확인을 바로 실행시킵니다.")
    else:
        main = None if (main_live or too_fast) else "cont"
        guard = not guard_live
        if main_live:
            notes.append(f"확인 줄의 다음 실행({main_live[0]['databaseId']})이 이미 걸려 있습니다.")
        if guard:
            notes.append("지킴이 줄에 살아 있는 실행이 없어 걸어 둡니다.")
    return {"main": main, "guard": guard, "notes": notes}


# ---- gh 명령

def gh(args: list[str], run=subprocess.run) -> tuple[bool, str]:
    try:
        out = run(["gh", *args], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, type(exc).__name__
    return out.returncode == 0, (out.stdout if out.returncode == 0 else (out.stderr or out.stdout or "").strip()[:200])


def list_runs(run=subprocess.run) -> list | None:
    ok, text = gh(["run", "list", "--workflow", WORKFLOW, "--limit", "40",
                   "--json", "databaseId,status,createdAt,updatedAt,displayTitle,event"], run)
    if not ok:
        print(f"실행 목록을 읽지 못했습니다: {text}")
        return None
    try:
        runs = json.loads(text)
        return [r for r in runs if isinstance(r, dict) and isinstance(r.get("databaseId"), int)]
    except ValueError:
        return None


def dispatch(kind: str, me: int, ref: str, run=subprocess.run, sleep=time.sleep) -> bool:
    """실행을 걸어 두고 정말 자리를 잡았는지 확인한다. kind: 'cont'(대기 뒤 확인), 'now'(바로 확인), 'guard'(지킴이).

    대기열에 걸린 채 움직이지 않으면 다시 건다. 그 뒤에 먼저 건 것이 살아나 둘이 되더라도,
    같은 줄에서 뒤에 걸린 실행이 스스로 물러나므로(gate) 문제가 되지 않는다.
    """
    fields = {"cont": ["-f", f"cont={me}"], "now": [], "guard": ["-f", "role=guard", "-f", f"cont={me}"]}[kind]
    want_role = "guard" if kind == "guard" else "main"
    name = {"cont": "다음 확인 실행", "now": "바로 확인하는 실행", "guard": "지킴이 실행"}[kind]
    for attempt in range(1, DISPATCH_TRIES + 1):
        before = max([r["databaseId"] for r in (list_runs(run) or [])] + [me])
        ok, text = gh(["workflow", "run", WORKFLOW, "--ref", ref, *fields], run)
        if not ok:
            print(f"{name} 걸기 실패({attempt}번째): {text}")
            sleep(VERIFY_WAIT)
            continue
        state = "목록에 없음"
        for _ in range(VERIFY_TRIES):
            sleep(VERIFY_WAIT)
            new = [r for r in (list_runs(run) or []) if r["databaseId"] > before and role_of(r) == want_role
                   and ((CONT_MARK in str(r.get("displayTitle"))) == (kind == "cont") or kind == "guard")]
            if new:
                state = str(new[0].get("status"))
                if state in STARTED:
                    print(f"{name}을 걸어 두었습니다: {new[0]['databaseId']} ({state})")
                    return True
        print(f"{name}으로 건 실행이 자리를 잡지 못했습니다({attempt}번째, 상태: {state}).")
    print(f"{name}을 걸지 못했습니다. 다른 줄이나 예약 실행이 되살릴 때까지 이 줄은 멈춥니다.")
    return False


# ---- 워크플로에서 부르는 명령

def context() -> tuple[str, str, bool, int, str]:
    role = "guard" if os.environ.get("ROLE") == "guard" else "main"
    return (role, os.environ.get("GITHUB_EVENT_NAME") or "", bool(os.environ.get("CONT")),
            int(os.environ.get("GITHUB_RUN_ID") or 0), os.environ.get("GITHUB_REF_NAME") or "main")


def output(**values) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            for key, value in values.items():
                fh.write(f"{key}={'true' if value else 'false'}\n")


def cmd_gate() -> int:
    role, event, cont, me, _ = context()
    runs = list_runs()
    if runs is None:  # 목록을 못 읽으면 평소 하던 일을 그대로 한다
        output(proceed=True, check=role == "main")
        return 0
    plan = gate(role, event, cont, me, runs, datetime.now(timezone.utc))
    print(plan["why"])
    for rid in plan["stale"]:
        ok, _ = gh(["run", "cancel", str(rid)])
        print(f"오래 걸려 있는 실행 {rid}은 세지 않습니다. 취소 시도: {'됨' if ok else '안 됨(넘어감)'}")
    output(proceed=plan["proceed"], check=plan["check"])
    return 0


def cmd_after() -> int:
    role, event, cont, me, ref = context()
    runs = list_runs()
    if runs is None:  # 목록을 못 읽어도 자기 줄의 다음 실행은 걸어 둔다
        plan = {"main": "cont" if role == "main" else None, "guard": role == "guard", "notes": ["실행 목록 없이 다음 실행만 걸어 둡니다."]}
    else:
        plan = after(role, event, cont, me, runs, datetime.now(timezone.utc))
    for note in plan["notes"]:
        print(note)
    done = True
    if plan["main"]:
        done = dispatch(plan["main"], me, ref) and done
    if plan["guard"]:
        done = dispatch("guard", me, ref) and done
    if not plan["main"] and not plan["guard"]:
        print("걸어 둘 실행이 없습니다.")
    if not done:
        print("걸지 못한 실행이 있습니다. 실패 메일이 쌓이지 않도록 이 실행은 성공으로 끝냅니다.")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="이어 달리기 관리")
    ap.add_argument("command", choices=("gate", "after"))
    args = ap.parse_args(argv)
    try:
        return cmd_gate() if args.command == "gate" else cmd_after()
    except Exception as exc:  # 관리 로직이 죽어도 확인 자체는 평소대로 하게 둔다
        print(f"이어 달리기 관리 오류: {exc!r}"[:300])
        if args.command == "gate":
            output(proceed=True, check=context()[0] == "main")
        return 0


if __name__ == "__main__":
    sys.exit(main())
