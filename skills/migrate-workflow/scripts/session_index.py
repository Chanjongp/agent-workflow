"""선택한 JSONL 세션에서 대화와 위임을 확인할 줄만 찾는다. 원문과 식별자는 출력하지 않는다."""

from __future__ import annotations

import json
import sys
from pathlib import Path

# 도구 이름도 원문을 내보내지 않는다. 호출은 실행 결과나 승인 근거가 아니다.
CALLS = {
    "spawn_agent": "delegate", "Agent": "delegate", "Task": "delegate",
    "send_message": "message", "SendMessage": "message", "followup_task": "message",
    "resume_agent": "resume", "wait_agent": "wait", "close_agent": "close",
    "request_user_input": "ask", "request_user_input_async": "ask", "AskUserQuestion": "ask",
}


def call(name, key, pending, number):
    event = CALLS.get(str(name).split(".")[-1])
    if event:
        if isinstance(key, str) and key:
            pending[key] = number
        yield event


def result(key, pending):
    if not isinstance(key, str) or not key:
        yield "unlinked-result"
    elif key in pending:
        yield f"result-of={pending.pop(key)}"


def events(record, pending, number):
    kind = record.get("type")
    if kind == "response_item":
        data = record.get("payload")
        if not isinstance(data, dict):
            return
        if data.get("type") == "message":
            if data.get("role") == "user":
                yield "user"
            elif data.get("role") == "assistant":
                phase = str(data.get("phase"))
                yield {"commentary": "progress", "final_answer": "final"}.get(phase, "assistant")
        elif data.get("type") in ("function_call", "custom_tool_call"):
            yield from call(data.get("name"), data.get("call_id"), pending, number)
        elif data.get("type") in ("function_call_output", "custom_tool_call_output"):
            yield from result(data.get("call_id"), pending)
    elif kind in ("user", "assistant") and not record.get("isMeta"):
        msg = record.get("message")
        if not isinstance(msg, dict):
            return
        content = msg.get("content")
        if isinstance(content, str):
            yield kind
        elif isinstance(content, list):
            for block in content:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "text":
                    yield kind
                elif kind == "assistant" and block.get("type") == "tool_use":
                    yield from call(block.get("name"), block.get("id"), pending, number)
                elif kind == "user" and block.get("type") == "tool_result":
                    yield from result(block.get("tool_use_id"), pending)


def index(stream):
    pending = {}
    for number, line in enumerate(stream, 1):
        try:
            record = json.loads(line)
        except (ValueError, RecursionError):
            yield number, "invalid"
            continue
        if isinstance(record, dict):
            for event in dict.fromkeys(events(record, pending, number)):
                yield number, event


def main(paths):
    if not paths:
        print("사용법: session_index.py <세션.jsonl> ...", file=sys.stderr)
        return 2
    status = 0
    for seq, path in enumerate(map(Path, paths), 1):
        prefix = f"S{seq}"
        if not path.is_file():
            print(prefix, "unreadable")
            status = 1
            continue
        try:
            found = False
            with path.open("rb") as stream:
                for number, event in index(stream):
                    print(f"{prefix}:{number}", event)
                    if event == "invalid":
                        status = 1
                    else:
                        found = True
            if not found:
                print(prefix, "empty")
                status = 1
        except OSError:
            print(prefix, "unreadable")
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
