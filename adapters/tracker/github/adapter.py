"""github 트래커 어댑터(tracker/v1) 1단계: analyze 연산과 verify 의 AC 체크.

대응표: adapters/tracker/github/README.md. 계약: contracts/tracker/v1/README.md.
gh CLI 를 subprocess 로 부른다. 명령은 환경 변수 AW_GH(기본 gh)다. 테스트는 가짜 gh 를 가리킨다.
모든 호출에 --repo 를 붙인다.

- 작업 항목 ID 는 이슈 번호, 기록 ID 는 댓글 ID 다. 둘 다 숫자라 ID 모양으로 대상을 가리지 않는다.
  기록은 edit_comment 와 pull_body(target="record")로만 가리킨다. PR 번호는 unsupported 로 거부한다.
- 갱신 표지는 원격 본문의 해시다(updatedAt 이 아니다). 이슈 updatedAt 은 댓글 · 라벨에도 바뀌어
  계획 기록을 단 직후의 push 가 거짓 충돌이 되기 때문이다.
- github 이슈 편집에는 조건부 쓰기가 없다. 쓰기 직전에 원격을 다시 받아 비교하지만, 그 뒤 쓰기까지의
  짧은 구간에 사람이 고친 본문은 덮일 수 있다(README 알려진 함정).
- ship 연산(create_change · link · change_status · changed_files · merge)과 create_item · 목록은 2단계다.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import tempfile
from pathlib import Path

from awf import bodyguard, fsutil
from awf.tracker_base import D_ID_RE, STATUSES, TrackerBase, TrackerError, apply_check, apply_decision, decision_value

NUM_RE = re.compile(r"^[0-9]+$")
COMMENT_URL_RE = re.compile(r"#issuecomment-([0-9]+)")
NOT_FOUND_RE = re.compile(r"HTTP 404|Not Found|Could not resolve to an? (Issue|PullRequest|issue)", re.I)
REPO_URL_RE = re.compile(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$")


class GithubTracker(TrackerBase):
    kind = "github"

    def __init__(self, prof: dict):
        super().__init__(prof)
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

    def _run(self, args: list[str], cwd: str | os.PathLike | None = None, partial: bool = False) -> str:
        """gh 를 부른다. partial 이면 실패해도 stdout 에 github 주소가 있을 때 그 출력을 돌려준다.

        gh 2.102.0 은 첨부 일부가 실패해도 이슈 · 댓글을 고치고, 0 이 아닌 코드로 끝나며 주소를 stdout 에 쓴다.
        그때 쓰기는 일어났으므로 호출자가 쓰기 기록을 남기고 5 attach-partial 로 알려야 한다.
        """
        env = {**os.environ, "GH_PROMPT_DISABLED": "1", "NO_COLOR": "1"}
        try:
            r = subprocess.run([*self.gh, *args], capture_output=True, text=True, cwd=cwd, env=env)
        except OSError as exc:
            raise TrackerError(1, "source", f"gh 를 실행하지 못했다: {exc}") from exc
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

    def _issue(self, rid: str) -> dict:
        n = self._num(rid)
        data = self._api(f"repos/{self.repo}/issues/{n}")
        if not isinstance(data, dict):
            raise TrackerError(1, "source", f"이슈 #{n} 응답 꼴이 다르다")
        if data.get("pull_request"):
            raise TrackerError(1, "unsupported", f"#{n} 는 PR 이다. 전달물 연산은 github 어댑터 2단계에서 구현한다")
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
        for prefix, field in (("spec:", "spec_ref"), ("step:", "step"), ("route:", "route")):
            val = next((lb[len(prefix):] for lb in labels if lb.startswith(prefix)), None)
            if val:
                item[field] = val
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
            body = self._body(self._issue(rid))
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
        self._issue(n)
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

    def push_body(self, *, key: str, role: str, rid: str, body: str, base_updated: str | None = None,
                  work_dir: str | None = None, attachments=None, base_dir: str | None = None) -> dict:
        self._need(key, role)
        self._role_may("push_body", role)
        n = self._num(rid)
        self._own_item(key, n)
        wd = self._work_dir(key, n, work_dir)
        current = self._body(self._issue(n))
        original, base = self._pulled_original(wd, n, base_updated, current)
        self._guard_body(original, body, base, bodyguard.updated_marker(current))
        remote = self._edit_issue_body(n, body, attachments, base_dir)
        self._journal_add(key, role, "push_body", "item", n)
        _, marker = self._save_pulled(wd, n, remote)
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
        current = self._body(self._issue(n))
        new_body = change(current)
        self._check_rules(current, new_body)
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
        self._issue(n)
        out_text = self._with_body_file(body, lambda f: self._run(
            ["issue", "comment", n, "--repo", self.repo, "--body-file", f, *self._attach_args(attachments)],
            cwd=base_dir or os.getcwd(), partial=bool(attachments)))
        m = COMMENT_URL_RE.search(out_text)
        if not m:
            raise TrackerError(1, "source", f"댓글은 달렸을 수 있으나 기록 ID 를 읽지 못했다: {out_text.strip()[:200]}")
        rec = m.group(1)
        location = out_text.strip().splitlines()[-1].strip()
        self._journal_add(key, role, "comment", "record", rec, location=location)
        out = {"RECORD": rec, "LOCATION": location}
        if attachments:
            missing = self._missing(self._body(self._comment(rec)), attachments)
            if missing:
                raise TrackerError(5, "attach-partial", "첨부 일부를 올리지 못했다", MISSING=missing, **out)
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
        self._with_body_file(body, lambda f: self._run(
            ["api", "-X", "PATCH", "-F", f"body=@{f}", f"repos/{self.repo}/issues/comments/{cid}"]))
        remote = self._body(self._comment(cid))
        self._journal_add(key, role, "edit_comment", "record", cid, location=data.get("html_url", ""))
        return {"RECORD": cid, "UPDATED_AT": bodyguard.updated_marker(remote)}

    def set_status(self, *, key: str | None, role: str, item: str, status: str) -> dict:
        if not role:
            raise TrackerError(2, "usage", "role 이 필요하다")
        self._role_may("set_status", role)
        if status not in STATUSES:
            raise TrackerError(2, "usage", f"status 는 {', '.join(STATUSES)} 중 하나다")
        return {"MARK": "unsupported"}

    # ------------------------------------------------------------ 2단계(미구현)

    def create_item(self, **_kw) -> dict:
        raise self.unsupported("create_item")

    def create_change(self, **_kw) -> dict:
        raise self.unsupported("create_change")

    def link(self, **_kw) -> dict:
        raise self.unsupported("link")

    def change_status(self, change: str) -> dict:
        raise self.unsupported("change_status")

    def changed_files(self, change: str) -> list[str]:
        raise self.unsupported("changed_files")

    def merge(self, **_kw) -> dict:
        raise self.unsupported("merge")

    def list_items(self, kind: str = "item") -> list[dict]:
        raise self.unsupported("list")
