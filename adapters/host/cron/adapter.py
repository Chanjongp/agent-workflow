"""호스트 어댑터 cron: eval 바인딩을 crontab 줄로 바꿔 사람에게 준다(ADR 0034).

바인딩 `host = "cron"`. crontab 은 자동으로 고치지 않는다. apply 는 넣거나 뺄 줄을 MANUAL 로 돌려준다.
- gates 모드는 LLM 없이 `aw eval gates --report` 만 돈다.
- verifiers 모드는 사람 화면이 없으므로 run_mode 와 상관없이 headless 로 돈다. 프롬프트 파일은 apply 때 쓴다.
- 새 게이트가 없으면 건너뛰도록 precheck 명령을 `&&` 앞에 둔다. precheck 는 바인딩마다 표지를 따로 둔다.
- verifiers 프롬프트 파일은 실행 모드를 inline 으로 쓴다. headless 세션 안에서 또 headless 를 띄우지 않는다.
"""

from __future__ import annotations

DELIVER = {"none", "chat"}
DOW = {"hourly": None, "daily": "*", "weekdays": "1-5"}


def cron_expr(binding: dict) -> str:
    hour, minute = (int(x) for x in binding["time"].split(":"))
    schedule = binding["schedule"]
    if schedule == "hourly":
        return f"{minute} * * * *"
    dow = str(binding["day"]) if schedule == "weekly" else DOW[schedule]
    return f"{minute} {hour} * * {dow}"


def line(ctx: dict, binding: dict) -> str:
    return f"{cron_expr(binding)} {ctx['precheck'](binding)} && {ctx['command'](binding)}"


def plan(ctx: dict, bindings: list[dict], state: dict) -> list[dict]:
    actions = []
    for b in bindings:
        if b["deliver"] not in DELIVER:
            raise ValueError(f"바인딩 {b['id']}: cron 호스트는 결과를 보낼 곳이 없다(deliver = none)")
        want = line(ctx, b)
        spec = ctx["spec_hash"](b, want)
        e = state.get(b["id"])
        base = {"binding": b["id"], "spec": spec, "line": want, "binding_data": b, "target": ""}
        if not b["enabled"]:
            if e is not None:
                actions.append({**base, "op": "REMOVE", "old": e, "detail": "꺼진 바인딩의 줄을 뺀다"})
            continue
        if e is None:
            actions.append({**base, "op": "CREATE", "detail": "crontab 에 줄을 넣는다"})
        elif e.get("spec") != spec:
            actions.append({**base, "op": "UPDATE", "old": e, "detail": "crontab 의 줄을 바꾼다"})
        else:
            actions.append({**base, "op": "KEEP", "detail": ""})
    wanted = {b["id"] for b in bindings}
    for bid, e in state.items():
        if bid not in wanted:
            actions.append({"op": "REMOVE", "binding": bid, "old": e, "detail": "바인딩이 없어져 줄을 뺀다"})
    return actions


def apply(ctx: dict, action: dict) -> dict:
    op = action["op"]
    manual = []
    if op in ("UPDATE", "REMOVE") and action.get("old", {}).get("line"):
        manual.append(f"crontab 에서 뺀다: {action['old']['line']}")
    if op in ("CREATE", "UPDATE"):
        b = action["binding_data"]
        if b["mode"] == "verifiers":
            ctx["write_prompt"](b)
        manual.append(f"crontab 에 넣는다: {action['line']}")
        if b.get("timezone"):
            manual.append(f"시각은 {b['timezone']} 기준이다. cron 의 시간대가 다르면 시각을 바꾼다")
        return {"ok": True, "manual": manual,
                "entry": {"target": "", "line": action["line"], "spec": action["spec"], "applied": {"line": action["line"]}}}
    return {"ok": True, "manual": manual, "entry": None}
