"""호스트 어댑터 orca-bot: eval 바인딩을 Orca 봇 자동화로 맞춘다(ADR 0034).

바인딩 `host = "orca-bot:<봇 이름>[@<연결 서버>]"`.
- 같은 봇 안의 변경(일정 · 프롬프트 · precheck · 켜고 끄기 · 결과 위치)은 `automations edit` 로 바꾼다. ID 와 실행 이력이 남는다.
- 봇이 바뀌면 REPLACE 한다: 새 봇에 만들기 → `show` 로 확인 → 옛 자동화 지우기. `edit` 에는 봇을 바꾸는 플래그가 없다.
- 주 키는 host-state 에 저장한 자동화 ID 다. 이름 표지(`aw-eval:<project>:<binding id>`)는 짝 잃은 자동화(ORPHAN)를 찾을 때만 쓴다.
- 적용 직후 `show` 로 읽은 값(봇 ID · 일정 RRULE · 시간대 · 프롬프트 해시 · precheck · 켜짐 · 결과 위치)을 저장하고,
  다음 plan 에서 지금 값과 비교해 사람이 Orca 화면에서 바꾼 것을 찾는다.
"""

from __future__ import annotations

import hashlib
import json

DELIVER = {"chat", "item", "none"}
ITEM_SUFFIX = "\n끝나면 보고서 경로와 요약을 이 봇의 item 에 남긴다(`orca bot item add` 또는 `orca bot item comment`).\n"


class HostError(RuntimeError):
    pass


def _orca(ctx: dict, env: str, *args: str) -> dict:
    argv = ["orca", *args, "--json"] + (["--environment", env] if env else [])
    code, out, err = ctx["run"](argv)
    if code != 0:
        raise HostError(f"{' '.join(argv[:3])} 실패(종료 {code}): {(err or out).strip()[:300]}")
    try:
        data = json.loads(out or "{}")
    except json.JSONDecodeError as exc:
        raise HostError(f"{' '.join(argv[:3])} 의 JSON 을 읽지 못했다: {exc}") from exc
    if isinstance(data, dict) and data.get("ok") is False:
        raise HostError(f"{' '.join(argv[:3])} 실패: {data.get('error')}")
    return data.get("result", data) if isinstance(data, dict) else {"items": data}


def _target(binding: dict) -> tuple[str, str]:
    target = binding["host"].partition(":")[2]
    bot, _, env = target.partition("@")
    if not bot:
        raise HostError(f"바인딩 {binding['id']}: host 는 orca-bot:<봇 이름>[@<연결 서버>] 꼴이다")
    return bot, env


def _list(result, key: str) -> list[dict]:
    if isinstance(result, dict):
        rows = result.get(key)
        if rows is None:
            rows = result.get("items", [])
        return rows if isinstance(rows, list) else []
    return result if isinstance(result, list) else []


def _one(result: dict, key: str) -> dict:
    inner = result.get(key)
    return inner if isinstance(inner, dict) else result


def _bot_id(ctx: dict, env: str, bot: str, cache: dict) -> str:
    if env not in cache:
        cache[env] = _list(_orca(ctx, env, "bot", "list"), "bots")
    for b in cache[env]:
        if bot in (b.get("name"), b.get("id"), f"bot:{b.get('name')}"):
            return b["id"]
    raise HostError(f"봇 {bot} 을 찾지 못했다(연결 서버 {env or 'local'})")


def _automations(ctx: dict, env: str, cache: dict) -> list[dict]:
    key = f"auto:{env}"
    if key not in cache:
        cache[key] = _list(_orca(ctx, env, "automations", "list"), "automations")
    return cache[key]


def _sha(text: str) -> str:
    return hashlib.sha256(str(text).encode()).hexdigest()[:16]


def snapshot(automation: dict) -> dict:
    bot = automation.get("bot") or {}
    precheck = automation.get("precheck") or {}
    return {"bot_id": bot.get("botId"), "rrule": automation.get("rrule"), "timezone": automation.get("timezone"),
            "prompt_sha": _sha(automation.get("prompt", "")), "precheck": precheck.get("command"),
            "enabled": automation.get("enabled"), "results_to": bot.get("resultsTo"), "name": automation.get("name")}


def _prompt(ctx: dict, binding: dict) -> str:
    return ctx["prompt"](binding) + (ITEM_SUFFIX if binding["deliver"] == "item" else "")


def _flags(ctx: dict, binding: dict) -> list[str]:
    flags = ["--name", ctx["marker"](binding["id"]), "--trigger", binding["schedule"],
             "--prompt", _prompt(ctx, binding), "--precheck", ctx["precheck"](binding),
             "--results-to", "none" if binding["deliver"] == "none" else "chat",
             "--enabled" if binding["enabled"] else "--disabled"]
    if binding["schedule"] != "hourly":
        flags += ["--time", binding["time"]]
    if binding["schedule"] == "weekly":
        flags += ["--day", str(binding["day"])]
    if binding.get("timezone"):
        flags += ["--timezone", binding["timezone"]]
    return flags


def _spec(ctx: dict, binding: dict) -> str:
    return ctx["spec_hash"](binding, _prompt(ctx, binding), ctx["precheck"](binding))


def plan(ctx: dict, bindings: list[dict], state: dict) -> list[dict]:
    cache: dict = {}
    actions = []
    known_ids = {(e.get("env") or "", e.get("host_id")) for e in state.values()}
    envs = {""} | {e.get("env") or "" for e in state.values()}
    for b in bindings:
        if b["deliver"] not in DELIVER:
            raise HostError(f"바인딩 {b['id']}: deliver 는 {sorted(DELIVER)} 중 하나다")
        bot, env = _target(b)
        envs.add(env)
        bot_id = _bot_id(ctx, env, bot, cache)
        spec = _spec(ctx, b)
        base = {"binding": b["id"], "bot": bot, "bot_id": bot_id, "env": env, "spec": spec, "binding_data": b,
                "target": f"{bot}@{env}" if env else bot}
        e = state.get(b["id"])
        if e is None:
            actions.append({**base, "op": "CREATE", "detail": f"봇 {bot} 에 만든다"})
            continue
        if (e.get("bot_id"), e.get("env") or "") != (bot_id, env):
            actions.append({**base, "op": "REPLACE", "old": e,
                            "detail": f"봇 {e.get('bot')} → {bot}: 새로 만들고 확인한 뒤 옛 자동화를 지운다(옛 실행 이력도 지워진다)"})
            continue
        live = next((a for a in _automations(ctx, env, cache) if a.get("id") == e.get("host_id")), None)
        if live is None:
            actions.append({**base, "op": "CREATE", "detail": "호스트에서 사라져 다시 만든다"})
        elif snapshot(live) != e.get("applied"):
            actions.append({**base, "op": "UPDATE", "host_id": e["host_id"], "detail": "Orca 쪽에서 바뀌어 바인딩대로 되돌린다"})
        elif e.get("spec") != spec:
            actions.append({**base, "op": "UPDATE", "host_id": e["host_id"], "detail": "바인딩이 바뀌었다"})
        else:
            actions.append({**base, "op": "KEEP", "host_id": e["host_id"], "detail": ""})
    wanted = {b["id"] for b in bindings}
    for bid, e in state.items():
        if bid not in wanted:
            actions.append({"op": "REMOVE", "binding": bid, "old": e, "target": e.get("target"),
                            "detail": f"봇 {e.get('bot')} 의 자동화를 지운다(실행 이력도 지워진다)"})
    prefix = ctx["marker"]("")
    for env in sorted(envs):
        for a in _automations(ctx, env, cache):
            if str(a.get("name", "")).startswith(prefix) and (env, a.get("id")) not in known_ids:
                actions.append({"op": "ORPHAN", "binding": None, "old": {"host_id": a.get("id"), "env": env},
                                "detail": f"짝 잃은 자동화 {a.get('name')} 를 지운다"})
    return actions


def _create(ctx: dict, action: dict) -> dict:
    b = action["binding_data"]
    res = _orca(ctx, action["env"], "automations", "create", "--bot", action["bot"], *_flags(ctx, b))
    auto = _one(res, "automation")
    host_id = auto.get("id")
    if not host_id:
        raise HostError("automations create 가 ID 를 돌려주지 않았다")
    return _entry(ctx, action, host_id)


def _entry(ctx: dict, action: dict, host_id: str) -> dict:
    shown = _orca(ctx, action["env"], "automations", "show", host_id)
    auto = _one(shown, "automation")
    if (auto.get("bot") or {}).get("botId") != action["bot_id"]:
        raise HostError(f"만든 자동화 {host_id} 가 봇 {action['bot']} 에 없다")
    return {"target": f"{action['bot']}@{action['env']}" if action["env"] else action["bot"], "bot": action["bot"],
            "bot_id": action["bot_id"], "env": action["env"], "host_id": host_id, "spec": action["spec"],
            "applied": snapshot(auto)}


def _remove(ctx: dict, old: dict) -> bool:
    """자동화를 지운다. 이미 없으면(사람이 화면에서 지움) 지운 것으로 본다. 지웠거나 없었으면 True."""
    env = old.get("env") or ""
    live = _list(_orca(ctx, env, "automations", "list"), "automations")
    if not any(a.get("id") == old["host_id"] for a in live):
        return False
    _orca(ctx, env, "automations", "remove", old["host_id"])
    return True


def apply(ctx: dict, action: dict) -> dict:
    op = action["op"]
    if op == "CREATE":
        return {"ok": True, "entry": _create(ctx, action)}
    if op == "UPDATE":
        _orca(ctx, action["env"], "automations", "edit", action["host_id"], *_flags(ctx, action["binding_data"]))
        return {"ok": True, "entry": _entry(ctx, action, action["host_id"])}
    if op == "REPLACE":
        entry = _create(ctx, action)
        try:
            _remove(ctx, action["old"])
        except HostError as exc:
            # 새 자동화는 이미 있다. 새 항목을 저장하고, 남은 옛 자동화는 다음 plan 의 ORPHAN 으로 지운다
            return {"ok": True, "entry": entry,
                    "manual": [f"옛 자동화 {action['old'].get('host_id')} 를 지우지 못했다({exc}). 다음 plan 에서 ORPHAN 으로 보인다"]}
        return {"ok": True, "entry": entry}
    if op in ("REMOVE", "ORPHAN"):
        removed = _remove(ctx, action["old"])
        return {"ok": True, "entry": None,
                "manual": [] if removed else [f"자동화 {action['old'].get('host_id')} 는 이미 없었다"]}
    return {"ok": True, "entry": None}
