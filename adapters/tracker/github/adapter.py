"""github 트래커 어댑터(tracker/v1) 작업 항목과 전달물.

대응표: adapters/tracker/github/README.md. 계약: contracts/tracker/v1/README.md.
gh CLI 를 subprocess 로 부른다. 명령은 환경 변수 AW_GH(기본 gh)다. 테스트는 가짜 gh 를 가리킨다.
모든 호출은 대상 저장소를 지정한다.

- 작업 항목 ID 는 이슈 번호, 기록 ID 는 댓글 ID 다. 둘 다 숫자라 ID 모양으로 대상을 가리지 않는다.
  기록은 edit_comment 와 pull_body(target="record")로만 가리킨다. 이슈와 PR 은 원격 응답으로 구분한다.
- 갱신 표지는 원격 본문의 해시다(updatedAt 이 아니다). 이슈 updatedAt 은 댓글 · 라벨에도 바뀌어
  계획 기록을 단 직후의 push 가 거짓 충돌이 되기 때문이다.
- github 이슈 편집에는 조건부 쓰기가 없다. 쓰기 직전에 원격을 다시 받아 비교하지만, 그 뒤 쓰기까지의
  짧은 구간에 사람이 고친 본문은 덮일 수 있다(README 알려진 함정).
- 머지와 전체 목록은 지원하지 않는다.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import quote

from awf import bodyguard, fsutil, publish, state
from awf.tracker_base import D_ID_RE, STATUSES, TrackerBase, TrackerError, apply_check, apply_decision, decision_value

NUM_RE = re.compile(r"^[0-9]+$")
GH_TIMEOUT_SECONDS = 120
NOT_FOUND_RE = re.compile(r"HTTP 404|Not Found|Could not resolve to an? (Issue|PullRequest|issue)", re.I)
REPO_URL_RE = re.compile(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$")


class Project:
    """프로젝트 항목을 추가하기 전에 현재 값을 읽고, 필드 변경 결과도 확인한다."""

    def __init__(self, tracker, config):
        self.tracker = tracker
        self.config = config
        self.field = config.get("field", "Status")

    def _query(self, query, **variables):
        args = ["-f", f"query={query}"]
        for name, value in variables.items():
            if value is not None:
                args.extend(["-F" if isinstance(value, int) else "-f", f"{name}={value}"])
        result = self.tracker._api("graphql", *args)
        if not isinstance(result, dict) or result.get("errors") or not result.get("data"):
            raise TrackerError(1, "board", "보드 응답을 확인하지 못했다")
        return result["data"]

    def resolve(self):
        query = """query($login:String!, $number:Int!, $field:String!) {
          repositoryOwner(login:$login) {
            ... on ProjectV2Owner {
              projectV2(number:$number) { id field(name:$field) {
                ... on ProjectV2SingleSelectField { id options { id name } }
              } }
            }
          }
        }"""
        data = self._query(query, login=self.config["owner"], number=self.config["number"], field=self.field)
        project = data["repositoryOwner"]["projectV2"]
        field = project["field"]
        return project["id"], field["id"], {o["name"]: o["id"] for o in field["options"]}

    def current(self, project_id, n):
        query = """query($owner:String!, $name:String!, $number:Int!, $field:String!, $after:String) {
          repository(owner:$owner, name:$name) { issue(number:$number) {
            id projectItems(first:100, after:$after) {
              nodes { id project { id } fieldValueByName(name:$field) {
                ... on ProjectV2ItemFieldSingleSelectValue { optionId }
              } }
              pageInfo { hasNextPage endCursor }
            }
          } }
        }"""
        owner, name = self.tracker.repo.split("/", 1)
        cursor = None
        while True:
            data = self._query(query, owner=owner, name=name, number=int(n), field=self.field, after=cursor)
            issue = data["repository"]["issue"]
            page = issue["projectItems"]
            for node in page["nodes"]:
                if node["project"]["id"] == project_id:
                    value = node["fieldValueByName"]
                    return issue["id"], node["id"], value["optionId"] if value else None
            if not page["pageInfo"]["hasNextPage"]:
                return issue["id"], None, None
            cursor = page["pageInfo"]["endCursor"]
            if not cursor:
                raise TrackerError(1, "board", "보드 목록이 끊겼다")

    def mark(self, n, status, *, initial=False):
        target = self.config["map"].get(status)
        if not target:
            return "missing"
        project, field, options = self.resolve()
        if target not in options:
            return "missing"
        issue, item, value = self.current(project, n)
        if not item:
            added = self._query("""mutation($project:ID!, $issue:ID!) {
              addProjectV2ItemById(input:{projectId:$project, contentId:$issue}) { item { id } }
            }""", project=project, issue=issue)
            item = added["addProjectV2ItemById"]["item"]["id"]
            # 자동화 또는 다른 세션이 먼저 상태를 채웠을 수 있다.
            _, actual, value = self.current(project, n)
            if item != actual:
                raise TrackerError(1, "board", "보드 추가 결과를 확인하지 못했다")
        if value == options[target] or (initial and value):
            return "already"
        changed = self._query("""mutation($project:ID!, $item:ID!, $field:ID!, $option:String!) {
          updateProjectV2ItemFieldValue(input:{
            projectId:$project, itemId:$item, fieldId:$field, value:{singleSelectOptionId:$option}
          }) { projectV2Item { id } }
        }""", project=project, item=item, field=field, option=options[target])
        if (changed["updateProjectV2ItemFieldValue"]["projectV2Item"]["id"] != item
                or self.current(project, n)[1:] != (item, options[target])):
            raise TrackerError(1, "board", "보드 상태가 바뀌었는지 확인하지 못했다")
        return "set"


class GithubTracker(TrackerBase):
    kind = "github"

    def __init__(self, prof: dict):
        super().__init__(prof)
        self.options = prof["tracker"].get("github", {})
        self.project = Project(self, self.options["project"]) if self.options.get("project") else None
        self.gh = shlex.split(os.environ.get("AW_GH") or "gh")
        self.project_root = Path(prof.get("_repo") or prof.get("_project_root") or ".")
        self._repo = (prof.get("tracker") or {}).get("repo") or None

    # ------------------------------------------------------------ 연결

    @property
    def repo(self) -> str:
        if not self._repo:
            r = subprocess.run(["git", "-C", str(self.project_root), "remote", "get-url", "origin"],
                               capture_output=True, text=True)
            m = REPO_URL_RE.search(r.stdout.strip()) if r.returncode == 0 else None
            if not m:
                raise TrackerError(2, "profile", "tracker.repo 가 비었고 origin 주소에서 owner/repo 를 읽지 못했다")
            self._repo = m.group(1)
        return self._repo

    def _invoke(self, args: list[str], cwd: str | os.PathLike | None = None, *,
                creating: bool = False) -> subprocess.CompletedProcess:
        env = {**os.environ, "GH_PROMPT_DISABLED": "1", "NO_COLOR": "1"}
        try:
            return subprocess.run([*self.gh, *args], capture_output=True, text=True, cwd=cwd, env=env,
                                  timeout=GH_TIMEOUT_SECONDS)
        except (subprocess.TimeoutExpired, UnicodeDecodeError) as exc:
            # 명령 인자와 부분 응답에는 게시할 내용이 들어갈 수 있다.
            reason = "gh 응답 대기 시간을 넘겼다" if isinstance(exc, subprocess.TimeoutExpired) else "gh 응답을 읽지 못했다"
            if creating:
                raise TrackerError(1, "create-unknown", reason + ". 다시 쓰기 전에 원격 결과를 확인한다") from None
            raise TrackerError(1, "source", reason + ". 다시 쓰기 전에 원격 결과를 확인한다") from None
        except OSError as exc:
            raise TrackerError(1, "source", f"gh 를 실행하지 못했다: {exc}") from exc

    def _run(self, args: list[str], cwd: str | os.PathLike | None = None, partial: bool = False) -> str:
        """gh 를 부른다. partial 이면 실패해도 stdout 에 github 주소가 있을 때 그 출력을 돌려준다.

        gh 2.102.0 은 첨부 일부가 실패해도 이슈 · 댓글을 고치고, 0 이 아닌 코드로 끝나며 주소를 stdout 에 쓴다.
        그때 쓰기는 일어났으므로 호출자가 쓰기 기록을 남기고 5 attach-partial 로 알려야 한다.
        """
        r = self._invoke(args, cwd)
        if r.returncode != 0:
            if partial and "github.com/" in r.stdout:
                return r.stdout
            err = (r.stderr or r.stdout).strip()
            if NOT_FOUND_RE.search(err):
                raise TrackerError(2, "not-found", err[:300])
            raise TrackerError(1, "source", err[:300] or f"gh 종료 코드 {r.returncode}")
        return r.stdout

    def _api(self, path: str, *extra: str) -> object:
        out = self._run(["api", *extra, path])
        try:
            return json.loads(out) if out.strip() else None
        except json.JSONDecodeError as exc:
            raise TrackerError(1, "source", f"gh api 응답이 JSON 이 아니다: {path}") from exc

    # ------------------------------------------------------------ ID · 위치

    def target_of(self, rid: str) -> str:
        self._num(rid)
        return "item"

    def location(self, rid: str) -> str:
        return f"https://github.com/{self.repo}/issues/{rid}"

    @staticmethod
    def _num(rid: str) -> str:
        rid = str(rid).lstrip("#")
        if not NUM_RE.match(rid):
            raise TrackerError(2, "bad-id", f"github 이슈 번호 · 댓글 ID 는 숫자다: {rid}")
        return rid

    def _target(self, rid: str) -> dict:
        n = self._num(rid)
        data = self._api(f"repos/{self.repo}/issues/{n}")
        if not isinstance(data, dict):
            raise TrackerError(1, "source", f"이슈 #{n} 응답 꼴이 다르다")
        return data

    def _issue(self, rid: str) -> dict:
        data = self._target(rid)
        if data.get("pull_request"):
            raise TrackerError(1, "unsupported", f"#{rid} 는 작업 항목이 아니라 PR 이다")
        return data

    def _comment(self, record: str) -> dict:
        cid = self._num(record)
        data = self._api(f"repos/{self.repo}/issues/comments/{cid}")
        if not isinstance(data, dict):
            raise TrackerError(1, "source", f"댓글 {cid} 응답 꼴이 다르다")
        return data

    @staticmethod
    def _body(data: dict) -> str:
        return data.get("body") or ""

    # ------------------------------------------------------------ 쓰기 도구

    def _with_body_file(self, body: str, fn):
        """본문을 임시 파일에 써서 fn(경로)을 부르고, 끝나면 지운다(본문 사본을 남기지 않는다)."""
        fd, path = tempfile.mkstemp(prefix="aw-gh-", suffix=".md")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(body)
            return fn(path)
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

    @staticmethod
    def _attach_args(attachments: list[str] | None) -> list[str]:
        out: list[str] = []
        for spec in attachments or []:
            out += ["--attach", spec]
        return out

    @staticmethod
    def _missing(body: str, attachments: list[str] | None) -> list[str]:
        """올린 뒤 원격 본문에 남은 로컬 참조(첨부가 올라가지 않은 파일)."""
        missing = []
        for spec in attachments or []:
            rel = spec.partition("#")[0]
            bare = rel[2:] if rel.startswith("./") else rel
            if f"](./{bare})" in body or f"]({bare})" in body:
                missing.append(rel)
        return missing

    def _edit_issue_body(self, n: str, body: str, attachments=None, base_dir: str | None = None) -> str:
        """이슈 본문을 쓰고 원격 본문을 다시 받아 돌려준다."""
        self._with_body_file(body, lambda f: self._run(
            ["issue", "edit", n, "--repo", self.repo, "--body-file", f, *self._attach_args(attachments)],
            cwd=base_dir or os.getcwd(), partial=bool(attachments)))
        return self._body(self._issue(n))

    # ------------------------------------------------------------ 읽기 연산

    def get_item(self, rid: str) -> dict:
        item = self._issue_item(rid)
        if self.project and item["status"] == "open":
            try:
                project, _, options = self.project.resolve()
                progress = self.project.config["map"].get("in_progress")
                if progress in options and self.project.current(project, item["id"])[2] == options[progress]:
                    item["status"] = "in_progress"
            except (TrackerError, TypeError, KeyError, ValueError):
                item["board_warning"] = "board-unavailable"
        return item

    def _issue_item(self, rid):
        data = self._issue(rid)
        labels = [lb.get("name", "") if isinstance(lb, dict) else str(lb) for lb in data.get("labels") or []]
        tr = self.prof.get("tracker") or {}
        kind = ((data.get("type") or {}).get("name") or "").lower() or next(
            (lb.split(":", 1)[1] for lb in labels if lb.startswith("kind:")), "")
        if data.get("state") == "closed":
            status = "done" if (data.get("state_reason") or "completed") == "completed" else "closed"
        elif tr.get("in_progress_label") and tr["in_progress_label"] in labels:
            status = "in_progress"
        else:
            status = "open"
        item: dict = {"id": str(data.get("number")), "kind": kind, "title": data.get("title", ""), "status": status,
                      "labels": labels}
        parent = data.get("parent_issue_url") or ""
        if parent:
            item["parent"] = parent.rstrip("/").rsplit("/", 1)[-1]
        if (data.get("issue_dependencies_summary") or {}).get("blocked_by"):
            item["depends_on"] = self._blockers(item["id"])
        for prefix, field in (("spec:", "spec_ref"), ("step:", "step"), ("route:", "route")):
            if field in ("spec_ref", "step") and not self.options.get("spec_labels", True):
                continue
            values = {lb[len(prefix):] for lb in labels if lb.startswith(prefix) and lb != prefix}
            if field != "route" and len(values) > 1:
                raise TrackerError(3, "spec-conflict", "명세 라벨이 여럿이다")
            if values:
                item[field] = sorted(values)[0]
        if not item.get("spec_ref") or not item.get("step"):
            local = publish.local_link(self.prof, item["id"])
            if item.get("spec_ref") and local.get("spec_ref", item["spec_ref"]) != item["spec_ref"]:
                raise TrackerError(3, "spec-conflict", "명세 라벨과 로컬 연결이 다르다")
            if not item.get("spec_ref"):
                item.pop("step", None)
            item.update(local)
        body = self._body(data)
        item.update({"updated_at": bodyguard.updated_marker(body), "location": data.get("html_url", ""),
                     "body": body})
        return item

    def show(self, rid: str, target: str = "item") -> dict:
        if target == "record":
            data = self._comment(rid)
            body = self._body(data)
            return {"id": str(data.get("id")), "target": self._issue_number(data),
                    "updated_at": bodyguard.updated_marker(body), "location": data.get("html_url", ""), "body": body}
        return self.get_item(rid)

    @staticmethod
    def _issue_number(comment: dict) -> str:
        return str(comment.get("issue_url") or "").rstrip("/").rsplit("/", 1)[-1]

    def pull_body(self, *, rid: str, key: str | None = None, work_dir: str | None = None,
                  out: str | None = None, target: str = "item") -> dict:
        if target == "record":
            body = self._body(self._comment(rid))
        elif target == "item":
            data = self._target(rid)
            if data.get("pull_request"):
                target = "change"
            body = self._body(data)
        else:
            raise self.unsupported(f"pull_body({target})")
        wd = self._work_dir(key, rid, work_dir)
        md, marker = self._save_pulled(wd, self._num(rid), body, target)
        if out:
            fsutil.atomic_write(Path(out).expanduser(), body)
        return {"BODY": str(Path(out).expanduser().resolve()) if out else str(md), "UPDATED_AT": marker}

    def _own_item(self, key: str, rid: str) -> None:
        """github 이슈는 대부분 사람이 쓴 것이다. 키가 곧 이슈 번호라는 것만으로는 이 키의 항목으로 보지 않는다.

        상태(state/v1)의 item_id 나 이 키의 create_item 쓰기 기록에 있어야 한다. 그래야 --key 를 빠뜨린 호출이
        저장소의 아무 이슈에나 쓰지 못한다(tracker/v1 규칙 3).
        """
        if rid == str(self.state(key).get("item_id") or "") or self._journal_has(key, "create_item", rid):
            return
        raise TrackerError(4, "not-own-item", f"#{rid} 는 키 {key} 의 작업 항목이 아니다(상태 item_id 없음)")

    def _own_record_ids(self, key: str | None) -> set[str]:
        if not key:
            return set()
        ids = {str(i) for i in self._journal_has(key, "comment")}
        return ids | set(self._state_record_ids(key))

    def list_records(self, *, rid: str, key: str | None = None, full: bool = False) -> list[dict]:
        n = self._num(rid)
        self._target(n)
        pages = self._api(f"repos/{self.repo}/issues/{n}/comments", "--paginate", "--slurp")
        if not isinstance(pages, list):
            raise TrackerError(1, "source", "댓글 목록 응답 꼴이 다르다")
        mine = self._own_record_ids(key)
        out = []
        for page in pages:
            for c in page if isinstance(page, list) else [page]:
                body = self._body(c)
                cid = str(c.get("id"))
                rec = {"id": cid, "target": n, "own": cid in mine, "created_at": c.get("created_at", ""),
                       "updated_at": bodyguard.updated_marker(body),
                       "first_line": next((line for line in body.splitlines() if line.strip()), ""),
                       "location": c.get("html_url", "")}
                if full:
                    rec["body"] = body
                out.append(rec)
        return sorted(out, key=lambda r: (str(r["created_at"]), int(r["id"])))

    # ------------------------------------------------------------ 쓰기 연산

    def _pages(self, path: str) -> list[dict]:
        pages = self._api(f"repos/{self.repo}/{path}?per_page=100", "--paginate", "--slurp")
        if not isinstance(pages, list) or not all(isinstance(page, list) for page in pages):
            raise TrackerError(1, "source", "목록 응답 형식이 다르다")
        return [row for page in pages for row in page]

    def _blockers(self, n: str) -> list[str]:
        return [str(row["number"]) for row in self._pages(f"issues/{n}/dependencies/blocked_by")]

    def _issue_type(self, kind: str) -> str | None:
        owner, name = self.repo.split("/", 1)
        query = """query($owner:String!, $name:String!) {
          repository(owner:$owner, name:$name) { issueTypes(first:100) { nodes { name isEnabled } } }
        }"""
        try:
            data = self._api("graphql", "-f", f"query={query}", "-f", f"owner={owner}", "-f", f"name={name}")
            types = data["data"]["repository"]["issueTypes"]
            return next((t["name"] for t in (types or {}).get("nodes", [])
                         if t["isEnabled"] and t["name"].casefold() == kind), None)
        except (TrackerError, KeyError, TypeError):
            return None  # 유형을 제공하지 않는 저장소에서도 기존 kind 라벨을 쓴다.

    def preflight(self):
        result = super().preflight()
        if not self.project:
            return result
        try:
            _, _, options = self.project.resolve()
        except (TrackerError, TypeError, KeyError, ValueError) as exc:
            raise TrackerError(1, "board", "보드 조회 권한과 단일 선택 필드를 확인한다") from exc
        if set(self.project.config["map"].values()) - options.keys():
            raise TrackerError(2, "board-option", "보드 상태 이름과 설정이 다르다")
        headers = self._invoke(["api", "--include", "user"])
        scopes = re.search(r"(?im)^x-oauth-scopes:[ \t]*(.*)$", headers.stdout)
        if scopes and "project" not in [s.strip() for s in scopes[1].split(",")]:
            raise TrackerError(1, "board-scope", "보드 쓰기 권한을 확인한다")
        return {"BOARD": "readable", "WRITE_SCOPE": "present" if scopes else "unknown"}

    def _assignees(self):
        requested = self.options.get("assignees", [])
        if not requested:
            return [], 0
        names = {row["login"].casefold(): row["login"] for row in self._pages("assignees")}
        me = self._api("user")["login"] if "@me" in requested else None
        wanted = {(me if name == "@me" else name).casefold() for name in requested}
        return [names[k] for k in sorted(wanted) if k in names], len(wanted - names.keys())

    def _create_fields(self, meta: dict) -> tuple[list[str], list[str]]:
        requested = list(meta.get("labels", []))
        issue_type = self._issue_type(meta["kind"])
        if not issue_type:
            requested.append(f"kind:{meta['kind']}")
        for field, prefix in (("spec_ref", "spec"), ("step", "step"), ("route", "route")):
            if field != "route" and not self.options.get("spec_labels", True):
                continue
            if field in meta:
                requested.append(f"{prefix}:{meta[field]}")
        present = ["--type", issue_type] if issue_type else []
        if not requested:
            return present, []
        names = {row["name"].casefold(): row["name"] for row in self._pages("labels")}
        missing = []
        for label in dict.fromkeys(requested):
            name = names.get(label.casefold())
            if name and "," not in name:
                present.extend(["--label", name])
            else:
                missing.append(label)
        return present, missing

    def _publish(self, path: Path, request: dict, args: list[str], filename: str, cwd) -> dict:
        # 응답 유실이나 프로세스 중단 뒤에도 같은 요청을 다시 보내지 않는다.
        fsutil.write_json(path, request)
        try:
            result = self._invoke(["issue", "create", "--repo", self.repo, "--body-file", filename, *args],
                                  cwd, creating=True)
        except TrackerError as exc:
            if exc.error != "create-unknown":  # 시작하지 못한 요청만 다시 보낼 수 있다.
                path.unlink()
            raise
        pattern = rf"https://github\.com/{re.escape(self.repo)}/issues/([1-9][0-9]*)"
        matches = [m for line in result.stdout.splitlines() if (m := re.fullmatch(pattern, line.strip(), re.I))]
        if len(matches) != 1:
            raise TrackerError(1, "create-unknown", "생성 결과를 확인할 수 없다. 저장소에서 먼저 이슈를 확인한다")
        receipt = {**request, "item": matches[0][1], "partial": bool(result.returncode)}
        fsutil.write_json(path, receipt)
        return receipt

    def _check_public(self, key, *, item=None, ref=None, source=None, **post):
        # 기존 이슈의 라벨을 읽되 생성 미리보기에서는 원격을 호출하지 않는다.
        if self.options.get("spec_labels", True) and not ref:
            if not item and source is not None:
                item = self.state(key).get("item_id")
                source = None
            if item:
                data = source if source is not None else self._issue(item)
                labels = [v.get("name", "") if isinstance(v, dict) else str(v) for v in data.get("labels", [])]
                refs = {v[5:] for v in labels if re.fullmatch(r"spec:SPEC-[0-9]{4}", v)}
                if len(refs) > 1:
                    raise TrackerError(3, "spec-conflict", "명세 라벨이 여럿이다")
                ref = next(iter(refs), None)
        return super()._check_public(key, ref=ref, item=item, **post)

    def preview_item(self, *, key, role, kind, title, body, labels=None, attachments=None, base_dir=None, **fields):
        if not state.KEY_RE.fullmatch(key or ""):
            raise TrackerError(2, "usage", "잘못된 작업 키")
        title, labels = publish.apply_rules(publish.rules(self.prof), title, labels)
        if not self.options.get("spec_labels", True):
            labels = [v for v in labels if not v.lower().startswith(("spec:", "step:"))]
        warnings = self._check_public(key, ref=fields.get("spec_ref"), title=title, body=body,
                                      labels=labels, attachments=attachments)
        meta = self._prepare_item(key, role, kind, title, body, labels=labels, **fields)
        if fields.get("parent"):
            self._num(fields["parent"])
        for dep in fields.get("depends_on") or []:
            self._num(dep)
        return {"meta": meta, "body": body, "warnings": warnings}

    def create_item(self, *, key: str, role: str, kind: str, title: str, body: str, labels=None, parent=None,
                    spec_ref=None, step=None, depends_on=None, route=None, attachments=None,
                    base_dir: str | None = None) -> dict:
        if not state.KEY_RE.fullmatch(key or ""):
            raise TrackerError(2, "usage", "잘못된 작업 키")
        with fsutil.file_lock(self.journal_dir / f"{key}.issue"):
            preview = self.preview_item(key=key, role=role, kind=kind, title=title, body=body, labels=labels,
                                        parent=parent, spec_ref=spec_ref, step=step, depends_on=depends_on,
                                        route=route, attachments=attachments)
            meta = preview["meta"]
            title = meta["title"]
            parent = self._num(parent) if parent else None
            deps = list(dict.fromkeys(self._num(rid) for rid in depends_on or []))
            digest = hashlib.sha256(json.dumps([self.repo, meta, body, attachments], sort_keys=True).encode()).hexdigest()
            slot = "analyze" if role == "analyze" else (f"{spec_ref}-{step or 'parent'}" if spec_ref else digest)
            path = self.journal_dir / "github" / key / f"{slot}.json"
            if path.exists():
                receipt = fsutil.read_json(path)
                if not receipt.get("item"):
                    raise TrackerError(1, "create-unknown", "이전 요청 결과가 불명확하다. 저장소에서 이슈를 확인한다")
                if receipt["digest"] != digest:
                    raise TrackerError(3, "conflict", "이미 게시한 요청과 입력이 다르다", ITEM=receipt["item"])
            else:
                args, missing_labels = self._create_fields(meta)
                assigned, missing_people = self._assignees()
                for account in assigned:
                    args.extend(["--assignee", account])
                if parent:
                    self._issue(parent)
                    args.extend(["--parent", parent])
                if deps:
                    for dep in deps:
                        self._issue(dep)
                    args.extend(["--blocked-by", ",".join(deps)])
                args.extend(["--title", title, *self._attach_args(attachments)])
                request = {"digest": digest, "missing_labels": missing_labels, "missing_people": missing_people}
                if self.project:
                    request["board_pending"] = self.project.config
                receipt = self._with_body_file(body, lambda f: self._publish(path, request, args, f, base_dir))

            n = receipt["item"]
            out = {"ITEM": n, "LOCATION": self.location(n)}
            warnings = list(preview["warnings"])
            if receipt["missing_labels"]:
                warnings.append("생략한 라벨 " + ", ".join(receipt["missing_labels"]))
            if receipt.get("missing_people"):
                warnings.append(f"assignee-missing({receipt['missing_people']})")
            if not self._journal_has(key, "create_item", n):
                self._journal_add(key, role, "create_item", "item", n,
                                  **{k: meta[k] for k in ("spec_ref", "step") if k in meta})
            if receipt.get("board_pending"):
                try:
                    if not self.project or self.project.config != receipt["board_pending"]:
                        raise TrackerError(3, "board-changed")
                    current = self._issue_item(n)
                    if current["status"] == "open" and self.project.mark(n, "open", initial=True) == "missing":
                        raise TrackerError(2, "board-option")
                    del receipt["board_pending"]
                    fsutil.write_json(path, receipt)
                except (TrackerError, TypeError, KeyError, ValueError, OSError):
                    warnings.append("board-partial")
            if warnings:
                out["WARN"] = " · ".join(warnings)
            try:
                self._verify_created(key, n, parent, deps, attachments, receipt["partial"])
            except TrackerError as exc:
                exc.extra.update(out)
                raise
            return out

    def _verify_created(self, key, n, parent, deps, attachments, partial):
        data = self._issue(n)
        if parent:
            actual = (data.get("parent_issue_url") or "").rstrip("/").split("/")[-1]
            if not actual:
                linked = self._api(f"repos/{self.repo}/issues/{n}/parent")
                actual = str(linked.get("number")) if isinstance(linked, dict) else ""
            if actual != parent:
                raise TrackerError(3, "conflict", "만든 이슈의 상위 관계를 확인한다")
        if deps and not set(deps).issubset(self._blockers(n)):
            raise TrackerError(3, "conflict", "만든 이슈의 선행 관계를 확인한다")
        if attachments:
            remote = self._body(data)
            wd = self.state(key).get("work_dir")
            if wd:
                self._save_pulled(Path(wd), n, remote)
            missing = self._missing(remote, attachments)
            if missing:
                raise TrackerError(5, "attach-partial", "누락된 첨부만 댓글로 보충한다", MISSING=missing)
            if partial:
                raise TrackerError(5, "attach-partial", "빠진 파일을 특정하지 못했다. 이슈의 첨부를 확인한다",
                                   MISSING="unknown")
        if partial:
            raise TrackerError(1, "source", "이슈가 생성됐지만 명령이 실패했다. 이슈를 확인한다")

    def push_body(self, *, key: str, role: str, rid: str, body: str, base_updated: str | None = None,
                  work_dir: str | None = None, attachments=None, base_dir: str | None = None) -> dict:
        self._need(key, role)
        self._role_may("push_body", role)
        n = self._num(rid)
        data = self._target(n)
        target = "change" if data.get("pull_request") else "item"
        if target == "change":
            self._own_change(key, n)
        else:
            self._own_item(key, n)
        wd = self._work_dir(key, n, work_dir)
        current = self._body(data)
        original, base = self._pulled_original(wd, n, base_updated, current, target)
        self._guard_body(original, body, base, bodyguard.updated_marker(current))
        self._check_public(key, item=n if target == "item" else None, source=data, original=original,
                           body=body, attachments=attachments)
        if target == "change":
            self._with_body_file(body, lambda f: self._run(
                ["pr", "edit", n, "--repo", self.repo, "--body-file", f, *self._attach_args(attachments)],
                cwd=base_dir or os.getcwd(), partial=bool(attachments)))
            remote = self._body(self._target(n))
        else:
            remote = self._edit_issue_body(n, body, attachments, base_dir)
        self._journal_add(key, role, "push_body", target, n, location=data.get("html_url"))
        _, marker = self._save_pulled(wd, n, remote, target)
        out = {"UPDATED_AT": marker}
        missing = self._missing(remote, attachments)
        if missing:
            raise TrackerError(5, "attach-partial", "첨부 일부를 올리지 못했다", MISSING=missing, **out)
        return out

    def _rewrite(self, key: str, role: str, op: str, item: str, change) -> str:
        """받기 → 줄 바꾸기(change) → 규칙 검사 → 쓰기. 쓴 뒤의 원격 본문을 돌려준다."""
        self._need(key, role)
        self._role_may(op, role)
        n = self._num(item)
        self._own_item(key, n)
        data = self._issue(n)
        current = self._body(data)
        new_body = change(current)
        self._check_rules(current, new_body)
        self._check_public(key, item=n, source=data, original=current, body=new_body)
        latest = self._body(self._issue(n))
        if latest != current:
            raise TrackerError(3, "conflict", "바꾸는 사이 원격 본문이 바뀌었다. 다시 부른다")
        remote = self._edit_issue_body(n, new_body)
        self._journal_add(key, role, op, "item", n)
        return remote

    def check_ac(self, *, key: str, role: str, item: str, ids: list[str]) -> dict:
        remote = self._rewrite(key, role, "check_ac", item, lambda body: apply_check(body, ids))
        return {"CHECKED": ids, "UPDATED_AT": bodyguard.updated_marker(remote)}

    def set_decision(self, *, key: str, role: str, item: str, qid: str, answer: str, source: str) -> dict:
        if not D_ID_RE.match(qid):
            raise TrackerError(2, "usage", f"{qid} 는 D-n 이 아니다")
        value = decision_value(answer, source)
        label = self.decision_label()
        remote = self._rewrite(key, role, "set_decision", item,
                               lambda body: apply_decision(body, qid, value, label))
        return {"DECISION": value, "UPDATED_AT": bodyguard.updated_marker(remote)}

    def comment(self, *, key: str, role: str, rid: str, body: str, attachments=None,
                base_dir: str | None = None) -> dict:
        self._need(key, role)
        self._role_may("comment", role)
        n = self._num(rid)
        data = self._target(n)
        is_pr = bool(data.get("pull_request"))
        if is_pr:
            self._own_change(key, n)
        else:
            self._own_item(key, n)
        self._check_public(key, item=None if is_pr else n, source=data, body=body, attachments=attachments)
        response = self._with_body_file(body, lambda f: self._invoke(
            ["pr" if is_pr else "issue", "comment", n, "--repo", self.repo, "--body-file", f, *self._attach_args(attachments)],
            cwd=base_dir or os.getcwd(), creating=True))
        # 첨부 일부가 빠지면 종료 코드가 0이 아니어도 댓글 주소는 남는다.
        target = "(?:pull|issues)" if is_pr else "issues"
        url = re.compile(rf"https://github\.com/{re.escape(self.repo)}/{target}/{n}#issuecomment-([1-9][0-9]*)", re.I)
        receipts = [m for line in response.stdout.splitlines() if (m := url.fullmatch(line.strip()))]
        if len(receipts) != 1:
            raise TrackerError(1, "create-unknown", "댓글 번호를 확인하지 못했다. 대상의 댓글 목록을 먼저 확인한다")
        location, rec = receipts[0][0], receipts[0][1]
        self._journal_add(key, role, "comment", "record", rec, location=location)
        out = {"RECORD": rec, "LOCATION": location}
        if attachments:
            missing = self._missing(self._body(self._comment(rec)), attachments)
            if missing:
                raise TrackerError(5, "attach-partial", "첨부 일부를 올리지 못했다", MISSING=missing, **out)
        if response.returncode:
            raise TrackerError(1, "source", "댓글 주소를 받았지만 명령이 실패했다. 이 댓글을 먼저 확인한다", **out)
        return out

    def edit_comment(self, *, key: str, role: str, record: str, body: str, attachments=None,
                     base_dir: str | None = None) -> dict:
        self._need(key, role)
        self._role_may("edit_comment", role)
        cid = self._num(record)
        if cid not in self._own_record_ids(key):
            raise TrackerError(4, "not-own-record", f"{cid} 는 키 {key} 가 쓴 기록이 아니다")
        if attachments:
            # 첨부를 붙여 댓글을 고치는 gh 방법은 --edit-last 뿐이다. 확인과 고치기 사이에 같은 계정이 댓글을 달면
            # 그 댓글을 덮는다(본문 가드 없음). 그래서 1단계는 거부하고, 호출자는 새 기록을 단다.
            raise TrackerError(4, "attach-edit-unsupported", "첨부를 붙인 기록 수정은 하지 않는다. 새 기록을 단다")
        data = self._comment(cid)
        self._check_public(key, source=data, body=body, original=self._body(data))
        self._with_body_file(body, lambda f: self._run(
            ["api", "-X", "PATCH", "-F", f"body=@{f}", f"repos/{self.repo}/issues/comments/{cid}"]))
        remote = self._body(self._comment(cid))
        self._journal_add(key, role, "edit_comment", "record", cid, location=data.get("html_url", ""))
        return {"RECORD": cid, "UPDATED_AT": bodyguard.updated_marker(remote)}

    def _own_change(self, key: str, n: str) -> None:
        if n != str(self.state(key).get("change_ref")) and not self._journal_has(key, "create_change", n):
            raise TrackerError(4, "not-own-change", f"#{n} 는 이 키의 전달물이 아니다")

    def sync_board(self, *, key, role, item, status):
        if not self.project:
            raise self.unsupported("sync_board")
        self._role_may("set_status", role)
        n = self._num(item)
        key = key or n
        self._own_item(key, n)
        if self._issue_item(n)["status"] != status:
            raise TrackerError(3, "conflict", "현재 이슈 상태를 다시 확인한다")
        return self._mark_board(key, role, n, status, "already", initial=status == "open")

    def set_status(self, *, key: str | None, role: str, item: str, status: str) -> dict:
        if not role:
            raise TrackerError(2, "usage", "role 이 필요하다")
        self._role_may("set_status", role)
        if status not in STATUSES:
            raise TrackerError(2, "usage", f"status 는 {', '.join(STATUSES)} 중 하나다")
        n = self._num(item)
        key = key or n
        self._own_item(key, n)
        current = self._issue_item(n)
        result = self._set_issue_status(key, role, n, status, current)
        if not self.project:
            return {"MARK": result}
        return self._mark_board(key, role, n, status, result)

    def _mark_board(self, key, role, n, status, result, *, initial=False):
        try:
            board = self.project.mark(n, status, initial=initial)
        except (TrackerError, TypeError, KeyError, ValueError):
            return {"MARK": result, "BOARD": "unknown", "WARN": "board-partial"}
        if board == "set" and result != "set":
            self._journal_add(key, role, "set_status", "item", n)
        combined = "set" if "set" in (result, board) else board
        out = {"MARK": combined, "BOARD": board, "ISSUE": result}
        if board == "missing":
            out.update(MARK="missing", WARN="board-missing")
        elif result == "missing" and self.prof["tracker"].get("in_progress_label"):
            out["WARN"] = "label-missing"
        return out

    def _set_issue_status(self, key, role, n, status, current):
        if current["status"] == status:
            return "already"
        path = f"repos/{self.repo}/issues/{n}"
        label = self.prof["tracker"].get("in_progress_label")
        if status == "in_progress":
            if not label:
                return "missing"
            try:
                self._api(f"repos/{self.repo}/labels/{quote(label, safe='')}")
            except TrackerError as exc:
                if exc.error == "not-found":
                    return "missing"
                raise
        if status in ("done", "closed"):
            reason = "completed" if status == "done" else "not_planned"
            self._api(path, "-X", "PATCH", "-f", "state=closed", "-f", f"state_reason={reason}")
        elif current["status"] in ("done", "closed"):
            self._api(path, "-X", "PATCH", "-f", "state=open", "-f", "state_reason=reopened")
        if status == "in_progress" and label not in current["labels"]:
            self._api(f"{path}/labels", "-X", "POST", "-f", f"labels[]={label}")
        elif status != "in_progress" and label and label in current["labels"]:
            self._api(f"{path}/labels/{quote(label, safe='')}", "-X", "DELETE")
        self._journal_add(key, role, "set_status", "item", n)
        if self._issue_item(n)["status"] != status:
            raise TrackerError(3, "conflict", "원격 이슈 상태를 재확인한다")
        return "set"

    # ------------------------------------------------------------ 전달물

    @staticmethod
    def _linked_body(body: str, n: str, relation: str) -> str:
        if relation not in ("closes", "refs"):
            raise TrackerError(2, "usage", "연결은 closes 또는 refs 다")
        closing = r"(?i)\b(?:close[sd]?|fix(?:es|ed)?|resolve[sd]?)\s*:?\s+(?:[\w.-]+/[\w.-]+)?#"
        if relation == "refs" and re.search(closing + n + r"\b", body):
            raise TrackerError(4, "relation-conflict", "참조 대상 이슈를 닫는 문구가 있다")
        line = f"{relation.capitalize()} #{n}"
        if line.lower() in {s.strip().lower() for s in body.splitlines()}:
            return body
        return body.rstrip() + "\n\n" + line + "\n"

    def create_change(self, *, key: str, role: str, item: str | None, title: str, body: str, branch: str,
                      base: str | None = None, relation: str | None = None, workspace: str | None = None) -> dict:
        self._need(key, role)
        self._role_may("create_change", role)
        if item:
            n = self._num(item)
            self._own_item(key, n)
            source = self._issue(n)
            relation = relation or "closes"
            body = self._linked_body(body, n, relation)
        elif relation:
            raise TrackerError(2, "usage", "작업 항목이 없으면 relation 을 쓰지 않는다")
        try:
            state.check_key(key)
        except state.StateError as exc:
            raise TrackerError(2, "usage", "잘못된 작업 키") from exc
        self._check_public(key, item=item, source=source if item else None, title=title, body=body)
        expected = self.prof["vcs"]["base_branch"]
        with fsutil.file_lock(self.journal_dir / f"{key}.create"):
            st = self.state(key)
            if st.get("change_ref") or self._journal_has(key, "create_change"):
                raise TrackerError(4, "change-exists", "이 키의 전달물이 이미 있다")
            ws = workspace or st.get("workspace") or self.project_root
            local = subprocess.run(["git", "-C", str(ws), "status", "--porcelain=v2", "--branch",
                                    "--untracked-files=no"], text=True, capture_output=True)
            fields = {line.split()[1]: line.split()[2] for line in local.stdout.splitlines()
                      if line.startswith("# branch.") and len(line.split()) >= 3}
            if (local.returncode or fields.get("branch.head") != branch or branch != st.get("branch")
                    or (base and base != expected) or branch == expected):
                raise TrackerError(3, "branch-mismatch", "상태 · 작업 공간 · 기준 브랜치를 확인한다")
            try:
                remote = self._api(f"repos/{self.repo}/git/ref/heads/{quote(branch, safe='/')}")
            except TrackerError as exc:
                if exc.error == "not-found":
                    raise TrackerError(3, "not-pushed", "원격 브랜치가 없다") from exc
                raise
            remote_sha = (remote.get("object") or {}).get("sha") if isinstance(remote, dict) else None
            if not fields.get("branch.oid") or remote_sha != fields["branch.oid"]:
                raise TrackerError(3, "not-pushed", "로컬 HEAD 와 원격 브랜치가 다르다")
            response = self._with_body_file(body, lambda path: self._invoke(
                ["api", "-X", "POST", "-f", f"title={title}", "-F", f"body=@{path}",
                 "-f", f"base={expected}", "-f", f"head={branch}", f"repos/{self.repo}/pulls"], creating=True))
            try:
                result = json.loads(response.stdout)
            except ValueError:
                result = None
            number = result.get("number") if isinstance(result, dict) else None
            url = result.get("html_url") if isinstance(result, dict) else None
            if (type(number) is not int or number <= 0 or not isinstance(url, str)
                    or url.casefold() != f"https://github.com/{self.repo}/pull/{number}".casefold()):
                raise TrackerError(1, "create-unknown", "PR 번호와 주소를 확인하지 못했다. 원격에서 작업 브랜치의 PR을 확인한다")
            change = str(number)
            self._journal_add(key, role, "create_change", "change", change, location=url)
            if not isinstance(result.get("head"), dict) or result["head"].get("sha") != fields["branch.oid"]:
                raise TrackerError(3, "head-moved", "PR 생성 도중 머리가 바뀌었다", CHANGE=change)
            out = {"CHANGE": change, "LOCATION": url, "RELATION": relation or "none"}
            if response.returncode:
                raise TrackerError(1, "source", "PR 주소를 받았지만 명령이 실패했다. 이 PR을 먼저 확인한다", **out)
            warning = self._assign_change(change)
            if warning:
                out["WARN"] = warning
            return out

    def _assign_change(self, change: str) -> str | None:
        # PR 은 이미 만들어졌으므로 담당자 지정 실패는 경고로만 알린다.
        try:
            assigned, missing = self._assignees()
            if assigned:
                self._api(f"repos/{self.repo}/issues/{change}/assignees", "-X", "POST",
                          *[arg for name in assigned for arg in ("-f", f"assignees[]={name}")])
        except TrackerError:
            return "assignee-partial"
        return f"assignee-missing({missing})" if missing else None

    def link(self, *, key: str, role: str, change: str, item: str, relation: str = "closes") -> dict:
        self._need(key, role)
        self._role_may("link", role)
        n, issue = self._num(change), self._num(item)
        self._own_change(key, n)
        self._own_item(key, issue)
        source = self._issue(issue)
        path = f"repos/{self.repo}/pulls/{n}"
        original = self._body(self._api(path))
        updated = self._linked_body(original, issue, relation)
        if updated != original:
            self._check_public(key, item=issue, source=source, body=updated, original=original)
            if self._body(self._api(path)) != original:
                raise TrackerError(3, "conflict", "연결 중 PR 본문이 바뀌었다")
            self._with_body_file(updated, lambda f: self._api(path, "-X", "PATCH", "-F", f"body=@{f}"))
            self._journal_add(key, role, "link", "change", n, location=f"https://github.com/{self.repo}/pull/{n}")
        actual = self._body(self._api(path))
        linked = self._linked_body(actual, issue, relation) == actual
        if linked and relation == "closes":
            links = self._run(["issue", "view", issue, "--repo", self.repo,
                               "--json", "closedByPullRequestsReferences",
                               "--jq", ".closedByPullRequestsReferences[].number"])
            linked = n in links.splitlines()
        return {"LINKED": "yes" if linked else "no", "RELATION": relation}

    def change_status(self, change: str) -> dict:
        n = self._num(change)
        owner, name = self.repo.split("/", 1)
        query = """query($owner:String!, $name:String!, $number:Int!) {
          repository(owner:$owner, name:$name) {
            pullRequest(number:$number) {
              state isDraft mergeStateStatus headRefOid headRefName baseRefName mergedAt
              commits(last:1) { nodes { commit { oid statusCheckRollup { state } } } }
            }
          }
        }"""
        try:
            data = self._api("graphql", "-f", f"query={query}", "-f", f"owner={owner}", "-f", f"name={name}",
                             "-F", f"number={n}")
            pr = data["data"]["repository"]["pullRequest"]
            head = pr["headRefOid"]
            nodes = pr["commits"]["nodes"]
            commit = nodes[0]["commit"] if nodes else {}
            checks = "unknown"
            if head and commit.get("oid") == head:
                rollup = commit["statusCheckRollup"]
                checks = "none" if rollup is None else {
                    "SUCCESS": "pass", "FAILURE": "fail", "ERROR": "fail",
                    "PENDING": "pending", "EXPECTED": "pending"}.get(rollup["state"], "unknown")
            mergeable = {"CLEAN": "clean", "DIRTY": "conflict", "BEHIND": "behind", "BLOCKED": "blocked",
                         "DRAFT": "blocked", "UNSTABLE": "blocked", "HAS_HOOKS": "blocked"}.get(
                             pr["mergeStateStatus"], "unknown")
            if checks in ("pending", "unknown") and mergeable == "clean":
                mergeable = "unknown"
            return {"STATE": pr["state"].lower(), "HEAD": head, "BRANCH": pr["headRefName"],
                    "BASE": pr["baseRefName"], "MERGED_AT": pr["mergedAt"] or "", "CHECKS": checks,
                    "MERGEABLE": "blocked" if pr["isDraft"] or checks == "fail" else mergeable}
        except (TrackerError, KeyError, TypeError, AttributeError) as exc:
            raise TrackerError(1, "source", "전달물 상태를 확인하지 못했다", STATE="unknown") from exc

    def changed_files(self, change: str) -> list[str]:
        path = f"repos/{self.repo}/pulls/{self._num(change)}"
        before = self._api(path)
        pages = self._api(f"{path}/files?per_page=100", "--paginate", "--slurp")
        after = self._api(path)
        try:
            files = [row["filename"] for page in pages for row in page]
            complete = len(files) == len(set(files)) == before["changed_files"] == after["changed_files"]
            stable = all(before[side]["sha"] == after[side]["sha"] for side in ("head", "base"))
        except (TypeError, KeyError) as exc:
            raise TrackerError(1, "source", "파일 목록 응답이 올바르지 않다") from exc
        if not complete or not stable:
            raise TrackerError(1, "source", "파일 목록이 잘렸거나 조회 중 커밋이 바뀌었다")
        return files

    def merge(self, **_kw) -> dict:
        raise self.unsupported("merge")

    def list_items(self, kind: str = "item") -> list[dict]:
        raise self.unsupported("list")
