"""테스트용 가짜 `gh` CLI. github 트래커 어댑터가 부르는 명령만 JSON 파일 상태로 흉내 낸다.

- 상태 파일: 환경 변수 FAKE_GH_STATE. 꼴: {"login", "seq", "issues": {번호: 이슈}, "comments": {ID: 댓글}, "calls": []}.
  이슈 키는 REST `repos/<r>/issues/<n>` 응답과 같다(number · title · body · labels · state · state_reason ·
  html_url · type · parent_issue_url · pull_request). 댓글은 id · issue · body · user · created_at · html_url.
- 흉내 내는 명령(gh 2.102.0 도움말 기준):
  - `api [-X PATCH] [--paginate] [--slurp] [-F body=@<파일>] <경로>`: issues/<n> · issues/comments/<id> ·
    issues/<n>/comments · user
  - `issue edit <n> --repo <r> --body-file <f> [--attach <경로#대체 글>]…`
  - `issue comment <n> --repo <r> --body-file <f> [--attach …]… [--edit-last]`: 댓글 주소 한 줄을 출력한다
- 첨부: 실행 폴더 기준 파일이 있으면 본문의 `](./<경로>)` 참조를 올린 주소로 바꾸고, 참조가 없으면 끝에 붙인다.
  파일이 없으면 참조를 그대로 두고, 이슈 · 댓글은 고친 뒤 주소를 stdout 에 쓰고 종료 1 로 끝난다
  (gh 2.102.0 `issue edit --help`: 첨부 일부가 실패해도 이슈는 고쳐지고 0 이 아닌 코드로 끝난다).
- 없는 이슈 · 댓글은 stderr `HTTP 404: Not Found` 와 종료 1. 호출마다 argv 를 calls 에 남긴다.
"""

from __future__ import annotations

import datetime
import json
import os
import sys
from pathlib import Path

REPO_PREFIX = "repos/"


def load(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    data.setdefault("login", "me")
    data.setdefault("seq", 9000)
    data.setdefault("issues", {})
    data.setdefault("comments", {})
    data.setdefault("calls", [])
    data.setdefault("asset_seq", 0)
    return data


def fail(msg: str, code: int = 1) -> int:
    print(msg, file=sys.stderr)
    return code


def opt(argv: list[str], name: str) -> str | None:
    return argv[argv.index(name) + 1] if name in argv else None


def opts(argv: list[str], name: str) -> list[str]:
    return [argv[i + 1] for i, a in enumerate(argv) if a == name and i + 1 < len(argv)]


FAILED: list[str] = []


def attach(st: dict, body: str, specs: list[str]) -> str:
    for spec in specs:
        rel, _, alt = spec.partition("#")
        if not Path(rel).exists():
            FAILED.append(rel)
            continue
        st["asset_seq"] += 1
        url = f"https://github.com/user-attachments/assets/fake-{st['asset_seq']}"
        bare = rel[2:] if rel.startswith("./") else rel
        refs = [f"](./{bare})", f"]({bare})"]
        if any(r in body for r in refs):
            for r in refs:
                body = body.replace(r, f"]({url})")
        else:
            body = body.rstrip("\n") + f"\n\n![{alt or Path(rel).name}]({url})\n"
    return body


def issue_url(n: str) -> str:
    return f"https://github.com/o/r/issues/{n}"


def api(st: dict, argv: list[str]) -> int:
    path = argv[-1].split("?")[0]
    method = opt(argv, "-X") or "GET"
    fields = dict(item.split("=", 1) for item in opts(argv, "-f") + opts(argv, "-F"))
    if path == "graphql":
        query = fields["query"]
        if "repositoryOwner" in query:
            if st.get("board_denied"):
                return fail("board denied")
            options = [{"name": name, "id": "opt-" + name} for name in ("Todo", "Doing", "Done", "Cancelled")]
            project = {"id": "board", "field": {"id": "status", "options": options}}
            print(json.dumps({"data": {"repositoryOwner": {"projectV2": project}}}))
            return 0
        if "projectItems" in query:
            n = fields["number"]
            board = st.setdefault("board", {})
            nodes = []
            if n in board:
                value = {"optionId": board[n]} if board[n] else None
                nodes.append({"id": "item-" + n, "project": {"id": "board"}, "fieldValueByName": value})
            issue = {"id": "issue-" + n, "projectItems": {"nodes": nodes, "pageInfo": {"hasNextPage": False}}}
            print(json.dumps({"data": {"repository": {"issue": issue}}}))
            return 0
        if "addProjectV2ItemById" in query:
            n = fields["issue"].removeprefix("issue-")
            if st.get("fail_add"):
                return fail("board add denied")
            st.setdefault("board", {}).setdefault(n, None)
            print(json.dumps({"data": {"addProjectV2ItemById": {"item": {"id": "item-" + n}}}}))
            return 0
        if "updateProjectV2ItemFieldValue" in query:
            if st.get("fail_status"):
                return fail("board update denied")
            st["board"][fields["item"].removeprefix("item-")] = fields["option"]
            result = {"projectV2Item": {"id": fields["item"]}}
            print(json.dumps({"data": {"updateProjectV2ItemFieldValue": result}}))
            return 0
        if "issueTypes" in fields["query"]:
            types = [{"name": name, "isEnabled": True} for name in st.get("types", [])]
            print(json.dumps({"data": {"repository": {"issueTypes": {"nodes": types}}}}))
            return 0
        if fields["number"] != "43":
            return fail("not available")
        pr = {"state": "OPEN", "isDraft": False, "mergeStateStatus": "CLEAN", "headRefOid": "a",
              "headRefName": "topic", "baseRefName": "main", "mergedAt": None,
              "commits": {"nodes": [{"commit": {"oid": "a", "statusCheckRollup": {"state": "SUCCESS"}}}]}}
        print(json.dumps({"data": {"repository": {"pullRequest": pr}}}))
        return 0
    if path == "user":
        if "--include" in argv:
            print("X-OAuth-Scopes: " + st.get("scope", "project"))
        print(json.dumps({"login": st["login"]}))
        return 0
    parts = path[len(REPO_PREFIX):].split("/") if path.startswith(REPO_PREFIX) else []
    # parts: owner, repo, "issues", ...
    rest = parts[2:]
    if rest == ["assignees"]:
        print(json.dumps([[{"login": st["login"]}]]))
        return 0
    if rest == ["labels"]:
        rows = [{"name": name} for name in st.get("labels", [])]
        print(json.dumps([rows[:2], rows[2:]] if "--slurp" in argv else rows))
        return 0
    if rest[:1] == ["labels"]:
        print("{}")
        return 0
    if rest[:3] == ["git", "ref", "heads"]:
        print(json.dumps({"object": {"sha": st.get("sha")}}))
        return 0
    if rest == ["pulls"] and method == "POST":
        pr = st["issues"]["43"]
        pr.update(body=Path(fields["body"][1:]).read_text(), head={"sha": st["sha"]})
        print(json.dumps(pr))
        return 0
    if rest[:2] == ["pulls", "43"]:
        pr = st["issues"]["43"]
        if method == "PATCH":
            pr["body"] = Path(fields["body"][1:]).read_text()
        print(json.dumps(pr))
        return 0
    if rest[:2] == ["issues", "comments"] and len(rest) == 3:
        c = st["comments"].get(rest[2])
        if c is None:
            return fail("gh: Not Found (HTTP 404)")
        if method == "PATCH":
            field = opt(argv, "-F") or ""
            if not field.startswith("body=@"):
                return fail("fake gh: -F body=@<파일> 만 흉내 낸다")
            c["body"] = Path(field[len("body=@"):]).read_text(encoding="utf-8")
        print(json.dumps(comment_out(c)))
        return 0
    if rest and rest[0] == "issues" and len(rest) >= 2:
        i = st["issues"].get(rest[1])
        if i is None:
            return fail("gh: Not Found (HTTP 404)")
        if rest[2:] == ["dependencies", "blocked_by"]:
            print(json.dumps([[st["issues"][dep] for dep in i["deps"]]]))
            return 0
        if rest[2:] == ["assignees"] and method == "POST":
            if st.get("fail_assign"):
                return fail("assign denied")
            i["assignees"] = [v.split("=", 1)[1] for v in opts(argv, "-f") if v.startswith("assignees[]=")]
            print(json.dumps(i))
            return 0
        if rest[2:3] == ["labels"]:
            if method == "POST":
                i["labels"].append({"name": fields["labels[]"]})
            else:
                i["labels"] = [label for label in i["labels"] if label["name"] != rest[3]]
            print(json.dumps(i["labels"]))
            return 0
        if len(rest) == 2:
            if method == "PATCH":
                i.update(fields)
            print(json.dumps(i))
            return 0
        if rest[2:] == ["comments"]:
            rows = [comment_out(c) for c in st["comments"].values() if c["issue"] == rest[1]]
            rows.sort(key=lambda c: (c["created_at"], int(c["id"])))
            if "--slurp" in argv:
                pages = [rows[k:k + 2] for k in range(0, len(rows), 2)] or [[]]  # 2개씩 쪽을 나눈다
                print(json.dumps(pages))
            else:
                print(json.dumps(rows))
            return 0
    return fail(f"fake gh: 모르는 api 경로 {path}")


def comment_out(c: dict) -> dict:
    return {"id": int(c["id"]), "body": c["body"], "user": {"login": c["user"]}, "created_at": c["created_at"],
            "html_url": c["html_url"], "issue_url": f"https://api.github.com/repos/o/r/issues/{c['issue']}"}


def issue_cmd(st: dict, argv: list[str]) -> int:
    sub, n = argv[1], argv[2]
    body_file = opt(argv, "--body-file")
    body = Path(body_file).read_text(encoding="utf-8") if body_file else ""
    specs = opts(argv, "--attach")
    if sub == "create":
        labels = opts(argv, "--label")
        if opt(argv, "--repo") != "o/r" or set(labels) - set(st.get("labels", [])):
            return fail("잘못된 저장소 또는 라벨")
        n = str(max(map(int, st["issues"])) + 1)
        parent = opt(argv, "--parent")
        deps = opt(argv, "--blocked-by")
        st["issues"][n] = {
            "number": int(n), "title": opt(argv, "--title"), "state": "open", "html_url": issue_url(n),
            "assignees": opts(argv, "--assignee"), "type": {"name": opt(argv, "--type")},
            "labels": [{"name": name} for name in labels], "body": attach(st, body, specs),
            "parent_issue_url": issue_url(parent) if parent else None, "deps": deps.split(",") if deps else [],
            "issue_dependencies_summary": {"blocked_by": len(deps.split(",")) if deps else 0},
        }
        if st.get("lost_response"):
            return fail("connection closed")
        print(st.get("create_url", issue_url(n)))
        return partial_code()
    i = st["issues"].get(n)
    if i is None:
        return fail(f"GraphQL: Could not resolve to an issue or pull request with the number of {n}.")
    if sub == "edit":
        i["body"] = attach(st, body, specs)
        print(issue_url(n))
        return partial_code()
    if sub == "comment":
        if "--edit-last" in argv:
            mine = [c for c in st["comments"].values() if c["issue"] == n and c["user"] == st["login"]]
            if not mine:
                return fail("no comments found for current user")
            last = sorted(mine, key=lambda c: (c["created_at"], int(c["id"])))[-1]
            last["body"] = attach(st, body, specs)
            print(last["html_url"])
            return 0
        st["seq"] += 1
        cid = str(st["seq"])
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        st["comments"][cid] = {"id": cid, "issue": n, "body": attach(st, body, specs), "user": st["login"],
                               "created_at": now, "html_url": f"{issue_url(n)}#issuecomment-{cid}"}
        print(st["comments"][cid]["html_url"])
        return partial_code()
    return fail(f"fake gh: 모르는 issue 명령 {sub}")


def partial_code() -> int:
    if FAILED:
        print(f"failed to upload attachments: {', '.join(FAILED)}", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str]) -> int:
    path = Path(os.environ["FAKE_GH_STATE"])
    st = load(path)
    st["calls"].append(argv)
    if argv[:1] == ["api"]:
        code = api(st, argv)
    elif argv[0] in ("issue", "pr") and len(argv) >= 3:
        code = issue_cmd(st, argv)
    else:
        code = fail(f"fake gh: 모르는 명령 {argv[:2]}")
    path.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
