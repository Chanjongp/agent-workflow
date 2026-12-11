"""local 트래커 어댑터(tracker/v1): 작업 항목 · 전달물 · 기록을 마크다운 파일로 둔다.

설계: adapters/tracker/local/README.md. 계약: contracts/tracker/v1/README.md.
쓰기 연산은 범위 검사 → (본문 가드 → 갱신 표지 비교) → 쓰기 → 쓰기 기록 순서다.
전달물의 머지 상태 · 바뀐 파일 · 머지는 프로젝트 루트의 로컬 git 으로 계산한다.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

from . import bodyguard, fsutil, frontmatter, guard
from .contracts import work_item
from .tracker_base import (D_ID_RE, METHODS, RELATIONS, STATUSES, TrackerBase, TrackerError, apply_check,  # noqa: F401
                           apply_decision, decision_value)

ITEM_RE = re.compile(r"^W-[0-9]{4,}$")
CHANGE_RE = re.compile(r"^C-[0-9]{4,}$")
RECORD_RE = re.compile(r"^REC-[0-9]{4,}$")
PREFIX = {"item": "W", "change": "C", "record": "REC"}
FOLDER = {"item": "items", "change": "changes", "record": "records"}



def target_of(rid: str) -> str:
    if ITEM_RE.match(rid):
        return "item"
    if CHANGE_RE.match(rid):
        return "change"
    if RECORD_RE.match(rid):
        return "record"
    raise TrackerError(2, "bad-id", f"W-NNNN · C-NNNN · REC-NNNN 꼴이 아니다: {rid}")




class LocalTracker(TrackerBase):
    kind = "local"

    def __init__(self, prof: dict):
        super().__init__(prof)
        self.root = self.state_dir / "tracker"
        items_dir = (prof.get("tracker") or {}).get("items_dir")
        self.dirs = {
            "item": Path(items_dir).expanduser() if items_dir else self.root / "items",
            "change": self.root / "changes",
            "record": self.root / "records",
        }
        self.files_dir = self.root / "files"
        self.repo = Path(prof.get("_repo") or prof.get("_project_root") or ".")

    # ------------------------------------------------------------ 파일 도구

    def target_of(self, rid: str) -> str:
        return target_of(rid)

    def location(self, rid: str) -> str:
        return str(self.path(rid))

    def path(self, rid: str) -> Path:
        return self.dirs[target_of(rid)] / f"{rid}.md"

    def _read(self, rid: str) -> tuple[dict, str]:
        p = self.path(rid)
        if not p.exists():
            raise TrackerError(2, "not-found", f"{rid} 가 없다")
        try:
            return frontmatter.split(p.read_text(encoding="utf-8"))
        except (OSError, frontmatter.FrontmatterError) as exc:
            raise TrackerError(1, "source", f"{rid} 를 읽지 못했다: {exc}") from exc

    def _write(self, rid: str, meta: dict, body: str) -> None:
        fsutil.atomic_write(self.path(rid), frontmatter.dump(meta, body))

    def _new_id(self, kind: str) -> str:
        prefix = PREFIX[kind]
        folder = self.dirs[kind]

        def scan() -> int:
            nums = [int(m.group(1)) for f in folder.glob(f"{prefix}-*.md")
                    if (m := re.match(rf"{prefix}-([0-9]+)\.md$", f.name))]
            return max(nums, default=0)

        return f"{prefix}-{fsutil.next_number(self.root / '.seq', kind, scan):04d}"

    def _create(self, kind: str, meta_first: dict, body: str) -> str:
        for _ in range(5):
            rid = self._new_id(kind)
            meta = {"id": rid, **meta_first}
            try:
                fsutil.create_exclusive(self.dirs[kind] / f"{rid}.md", frontmatter.dump(meta, body))
                return rid
            except FileExistsError:
                continue
        raise TrackerError(1, "source", f"{kind} ID 를 받지 못했다")

    # ------------------------------------------------------------ 범위 검사

    def _own_change(self, key: str, rid: str) -> dict:
        meta, _ = self._read(rid)
        if meta.get("key") != key:
            raise TrackerError(4, "not-own-change", f"{rid} 는 키 {key} 의 전달물이 아니다")
        if self.state(key).get("change_ref") != rid and not self._journal_has(key, "create_change", rid):
            raise TrackerError(4, "no-change-ref", "상태 change_ref 가 비었고 쓰기 기록에도 이 전달물이 없다")
        return meta

    def _own_record(self, key: str, rid: str) -> dict:
        meta, _ = self._read(rid)
        st_ids = self._state_record_ids(key)
        mine = rid in st_ids or rid.split("-", 1)[1] in st_ids or self._journal_has(key, "comment", rid)
        if meta.get("key") != key or not mine:
            raise TrackerError(4, "not-own-record", f"{rid} 는 키 {key} 가 쓴 기록이 아니다")
        return meta

    # ------------------------------------------------------------ 첨부

    def _attach(self, rid: str, body: str, attachments: list[str] | None, base_dir: Path) -> tuple[str, list[str]]:
        missing: list[str] = []
        for spec in attachments or []:
            rel, _, alt = spec.partition("#")
            src = (base_dir / rel).expanduser()
            dest_dir = self.files_dir / rid
            name = Path(rel).name
            dest = dest_dir / name
            n = 2
            while dest.exists():
                dest = dest_dir / f"{Path(name).stem}-{n}{Path(name).suffix}"
                n += 1
            try:
                dest_dir.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dest)
            except OSError:
                missing.append(rel)
                continue
            link = os.path.relpath(dest, self.path(rid).parent)
            refs = [f"]({rel})", f"](./{rel.lstrip('./')})"]
            if any(r in body for r in refs):
                for r in refs:
                    body = body.replace(r, f"]({link})")
            else:
                body = body.rstrip("\n") + f"\n\n![{alt or name}]({link})\n"
        return body, missing

    # ------------------------------------------------------------ 쓰기 연산

    def create_item(self, *, key: str, role: str, kind: str, title: str, body: str, labels=None, parent=None,
                    spec_ref=None, step=None, depends_on=None, route=None, attachments=None,
                    base_dir: str | None = None) -> dict:
        self._need(key, role)
        self._role_may("create_item", role)
        if role == "analyze" and guard.tracker_limit("create_item", self.prof) == "once":
            if self.state(key).get("item_id") or self._journal_has(key, "create_item"):
                raise TrackerError(4, "item-exists", f"키 {key} 에 이미 작업 항목이 있다")
        meta: dict = {"kind": kind, "title": title, "status": "open"}
        for k, v in (("parent", parent), ("spec_ref", spec_ref), ("step", step), ("labels", labels),
                     ("depends_on", depends_on), ("route", route)):
            if v not in (None, "", []):
                meta[k] = v
        errors = work_item.validate(frontmatter.dump({"id": "W-0000", **meta}, body))
        if errors:
            raise TrackerError(2, "invalid-item", "work-item/v1 위반", errors=errors)
        rid = self._create("item", meta, body)
        missing = []
        if attachments:
            new_body, missing = self._attach(rid, body, attachments, Path(base_dir or os.getcwd()))
            with fsutil.file_lock(self.path(rid)):
                m, _ = self._read(rid)
                self._write(rid, m, new_body)
        self._journal_add(key, role, "create_item", "item", rid)
        out = {"ITEM": rid, "LOCATION": str(self.path(rid))}
        if missing:
            raise TrackerError(5, "attach-partial", "첨부 일부를 올리지 못했다", MISSING=missing, **out)
        return out

    def pull_body(self, *, rid: str, key: str | None = None, work_dir: str | None = None,
                  out: str | None = None, target: str | None = None) -> dict:
        """target 은 github 어댑터와 호출 꼴을 맞추려고 받는다. local 은 ID 모양으로 대상을 안다."""
        _meta, body = self._read(rid)
        wd = self._work_dir(key, rid, work_dir)
        md, marker = self._save_pulled(wd, rid, body)
        if out:
            fsutil.atomic_write(Path(out).expanduser(), body)
        return {"BODY": str(Path(out).expanduser().resolve()) if out else str(md), "UPDATED_AT": marker}

    def push_body(self, *, key: str, role: str, rid: str, body: str, base_updated: str | None = None,
                  work_dir: str | None = None, attachments=None, base_dir: str | None = None) -> dict:
        self._need(key, role)
        target = target_of(rid)
        if target == "record":
            raise TrackerError(2, "usage", "기록은 edit_comment 로 고친다")
        self._role_may("push_body", role)
        if target == "item":
            self._own_item(key, rid)
        else:
            self._own_change(key, rid)
        wd = self._work_dir(key, rid, work_dir)
        with fsutil.file_lock(self.path(rid)):
            meta, current = self._read(rid)
            now = bodyguard.updated_marker(current)
            original, base = self._pulled_original(wd, rid, base_updated, current)
            self._guard_body(original, body, base, now)
            missing: list[str] = []
            if attachments:
                body, missing = self._attach(rid, body, attachments, Path(base_dir or os.getcwd()))
            self._write(rid, meta, body)
        self._journal_add(key, role, "push_body", target, rid)
        _, marker = self._save_pulled(wd, rid, body)
        out = {"UPDATED_AT": marker}
        if missing:
            raise TrackerError(5, "attach-partial", "첨부 일부를 올리지 못했다", MISSING=missing, **out)
        return out

    def comment(self, *, key: str, role: str, rid: str, body: str, attachments=None,
                base_dir: str | None = None) -> dict:
        self._need(key, role)
        target = target_of(rid)
        if target == "record":
            raise TrackerError(2, "usage", "기록에는 기록을 달지 않는다")
        self._role_may("comment", role)
        self._read(rid)
        meta = {"target": rid, "key": key, "role": role, "created_at": fsutil.now_iso()}
        rec = self._create("record", meta, body)
        missing: list[str] = []
        if attachments:
            new_body, missing = self._attach(rec, body, attachments, Path(base_dir or os.getcwd()))
            with fsutil.file_lock(self.path(rec)):
                m, _ = self._read(rec)
                self._write(rec, m, new_body)
        self._journal_add(key, role, "comment", "record", rec)
        out = {"RECORD": rec, "LOCATION": str(self.path(rec))}
        if missing:
            raise TrackerError(5, "attach-partial", "첨부 일부를 올리지 못했다", MISSING=missing, **out)
        return out

    def edit_comment(self, *, key: str, role: str, record: str, body: str, attachments=None,
                     base_dir: str | None = None) -> dict:
        self._need(key, role)
        if target_of(record) != "record":
            raise TrackerError(2, "usage", f"{record} 는 기록 ID 가 아니다")
        self._role_may("edit_comment", role)
        with fsutil.file_lock(self.path(record)):
            meta = self._own_record(key, record)
            missing: list[str] = []
            if attachments:
                body, missing = self._attach(record, body, attachments, Path(base_dir or os.getcwd()))
            self._write(record, meta, body)
        self._journal_add(key, role, "edit_comment", "record", record)
        out = {"RECORD": record, "UPDATED_AT": bodyguard.updated_marker(body)}
        if missing:
            raise TrackerError(5, "attach-partial", "첨부 일부를 올리지 못했다", MISSING=missing, **out)
        return out

    def check_ac(self, *, key: str, role: str, item: str, ids: list[str]) -> dict:
        self._need(key, role)
        self._role_may("check_ac", role)
        self._own_item(key, item)
        with fsutil.file_lock(self.path(item)):
            meta, body = self._read(item)
            new_body = apply_check(body, ids)
            self._check_rules(body, new_body)
            self._write(item, meta, new_body)
        self._journal_add(key, role, "check_ac", "item", item)
        return {"CHECKED": ids, "UPDATED_AT": bodyguard.updated_marker(new_body)}

    def set_decision(self, *, key: str, role: str, item: str, qid: str, answer: str, source: str) -> dict:
        self._need(key, role)
        if not D_ID_RE.match(qid):
            raise TrackerError(2, "usage", f"{qid} 는 D-n 이 아니다")
        self._role_may("set_decision", role)
        self._own_item(key, item)
        value = decision_value(answer, source)
        with fsutil.file_lock(self.path(item)):
            meta, body = self._read(item)
            new_body = apply_decision(body, qid, value, self.decision_label())
            self._check_rules(body, new_body)
            self._write(item, meta, new_body)
        self._journal_add(key, role, "set_decision", "item", item)
        return {"DECISION": value, "UPDATED_AT": bodyguard.updated_marker(new_body)}

    def set_status(self, *, key: str | None, role: str, item: str, status: str) -> dict:
        if not role:
            raise TrackerError(2, "usage", "role 이 필요하다")
        if status not in STATUSES:
            raise TrackerError(2, "usage", f"status 는 {', '.join(STATUSES)} 중 하나다")
        self._role_may("set_status", role)
        with fsutil.file_lock(self.path(item)):
            meta, body = self._read(item)
            if meta.get("status") == status:
                return {"MARK": "already"}
            meta["status"] = status
            self._write(item, meta, body)
        self._journal_add(key or item, role, "set_status", "item", item)
        return {"MARK": "set"}

    def create_change(self, *, key: str, role: str, item: str | None, title: str, body: str, branch: str,
                      base: str | None = None, relation: str | None = None, workspace: str | None = None) -> dict:
        """전달물 하나. 작업 항목이 없으면(direct 경로, ADR 0009) 연결 없이 상태 키로만 만든다."""
        self._need(key, role)
        if item:
            relation = relation or "closes"
            if relation not in RELATIONS:
                raise TrackerError(2, "usage", f"relation 은 {', '.join(RELATIONS)} 중 하나다")
        elif relation:
            raise TrackerError(2, "usage", "relation 은 작업 항목이 있을 때만 쓴다(나중에 link 로 잇는다)")
        self._role_may("create_change", role)
        if item:
            self._read(item)
        if guard.tracker_limit("create_change", self.prof) == "once":
            if self.state(key).get("change_ref") or self._journal_has(key, "create_change") or \
                    any(m.get("key") == key for m, _ in self._all("change")):
                raise TrackerError(4, "change-exists", f"키 {key} 에 이미 전달물이 있다")
        ws = workspace or self.state(key).get("workspace") or str(self.repo)
        head = self._git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=ws)
        if head.returncode != 0 or head.stdout.strip() != branch:
            raise TrackerError(3, "branch-mismatch", f"작업 공간 브랜치가 {branch} 가 아니다({head.stdout.strip()})")
        base = base or (self.prof.get("vcs") or {}).get("base_branch", "main")
        meta = {"item": item, "key": key, "title": title, "branch": branch, "base": base, "relation": relation,
                "status": "open", "created_at": fsutil.now_iso(), "merged_at": None, "merge_sha": None,
                "head": None, "merge_base": None}
        rid = self._create("change", meta, body)
        self._journal_add(key, role, "create_change", "change", rid)
        return {"CHANGE": rid, "LOCATION": str(self.path(rid)), "RELATION": relation or "none"}

    def link(self, *, key: str, role: str, change: str, item: str, relation: str = "closes") -> dict:
        self._need(key, role)
        if relation not in RELATIONS:
            raise TrackerError(2, "usage", f"relation 은 {', '.join(RELATIONS)} 중 하나다")
        self._role_may("link", role)
        self._read(item)
        with fsutil.file_lock(self.path(change)):
            meta = self._own_change(key, change)
            _, body = self._read(change)
            meta["item"], meta["relation"] = item, relation
            self._write(change, meta, body)
        self._journal_add(key, role, "link", "change", change)
        return {"LINKED": "yes", "RELATION": relation}

    # ------------------------------------------------------------ 읽기 연산

    def _all(self, kind: str) -> list[tuple[dict, str]]:
        out = []
        for f in sorted(self.dirs[kind].glob(f"{PREFIX[kind]}-*.md")):
            try:
                out.append(frontmatter.split(f.read_text(encoding="utf-8")))
            except (OSError, frontmatter.FrontmatterError):
                continue
        return out

    def show(self, rid: str, target: str | None = None) -> dict:
        if target_of(rid) == "item":
            return self.get_item(rid)
        meta, body = self._read(rid)
        return {**meta, "location": str(self.path(rid)), "body": body}

    def get_item(self, rid: str) -> dict:
        meta, body = self._read(rid)
        return {**meta, "updated_at": bodyguard.updated_marker(body), "location": str(self.path(rid)), "body": body}

    def list_items(self, kind: str = "item") -> list[dict]:
        out = []
        for meta, body in self._all(kind):
            out.append({**meta, "updated_at": bodyguard.updated_marker(body),
                        "location": str(self.dirs[kind] / f"{meta.get('id')}.md")})
        return out

    def list_records(self, *, rid: str, key: str | None = None, full: bool = False) -> list[dict]:
        out = []
        for meta, body in self._all("record"):
            if meta.get("target") != rid:
                continue
            first = next((line for line in body.splitlines() if line.strip()), "")
            rec = {"id": meta.get("id"), "target": rid, "own": bool(key) and meta.get("key") == key,
                   "created_at": meta.get("created_at"), "updated_at": bodyguard.updated_marker(body),
                   "first_line": first, "location": str(self.dirs["record"] / f"{meta.get('id')}.md")}
            if full:
                rec["body"] = body
            out.append(rec)
        return sorted(out, key=lambda r: (str(r["created_at"]), str(r["id"])))

    def _git(self, args: list[str], cwd: str | os.PathLike | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "-C", str(cwd or self.repo), *args], capture_output=True, text=True)

    def _sha(self, ref: str) -> str | None:
        r = self._git(["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"])
        return r.stdout.strip() if r.returncode == 0 else None

    def change_status(self, change: str) -> dict:
        meta, _ = self._read(change)
        out = {"STATE": meta.get("status", "unknown"), "MERGEABLE": "unknown", "HEAD": "",
               "BRANCH": meta.get("branch", ""), "BASE": meta.get("base", ""), "MERGED_AT": meta.get("merged_at") or "",
               "CHECKS": "none"}
        if out["STATE"] in ("merged", "closed"):
            out["HEAD"] = meta.get("head") or ""
            return out
        branch, base = meta.get("branch"), meta.get("base")
        head = self._sha(f"refs/heads/{branch}")
        if not head or not self._sha(f"refs/heads/{base}"):
            return out
        out["HEAD"] = head
        r = self._git(["merge-tree", "--write-tree", "--name-only", base, branch])
        if r.returncode == 1:
            out["MERGEABLE"] = "conflict"
            return out
        if r.returncode != 0:
            return out
        method = (self.prof.get("merge") or {}).get("method", "rebase")
        ancestor = self._git(["merge-base", "--is-ancestor", base, branch]).returncode == 0
        out["MERGEABLE"] = "behind" if not ancestor and method == "rebase" else "clean"
        return out

    def changed_files(self, change: str) -> list[str]:
        meta, _ = self._read(change)
        if meta.get("status") == "merged" and meta.get("merge_base") and meta.get("head"):
            r = self._git(["diff", "--name-only", meta["merge_base"], meta["head"]])
        else:
            r = self._git(["diff", "--name-only", f"{meta.get('base')}...{meta.get('branch')}"])
        if r.returncode != 0:
            raise TrackerError(1, "source", f"바뀐 파일을 계산하지 못했다: {r.stderr.strip()[:200]}")
        return [line for line in r.stdout.splitlines() if line.strip()]

    # ------------------------------------------------------------ 머지

    def _base_worktree(self, base: str) -> Path | None:
        r = self._git(["worktree", "list", "--porcelain"])
        current: str | None = None
        for line in r.stdout.splitlines():
            if line.startswith("worktree "):
                current = line[len("worktree "):]
            elif line == f"branch refs/heads/{base}" and current:
                return Path(current)
        return None

    def merge(self, *, key: str | None, role: str, change: str, expected_head: str | None = None,
              method: str | None = None) -> dict:
        if not role:
            raise TrackerError(2, "usage", "role 이 필요하다")
        self._role_may("merge", role)
        method = method or (self.prof.get("merge") or {}).get("method", "rebase")
        if method not in METHODS:
            raise TrackerError(2, "usage", f"method 는 {', '.join(METHODS)} 중 하나다")
        with fsutil.file_lock(self.path(change)):
            meta, body = self._read(change)
            item = meta.get("item")
            with fsutil.file_lock(self.path(item)) if item else _null():
                st = self.change_status(change)
                if st["STATE"] != "open":
                    raise TrackerError(3, "not-open", f"전달물 상태가 {st['STATE']} 다")
                if expected_head and st["HEAD"] != expected_head:
                    raise TrackerError(3, "head-moved", f"머리가 {st['HEAD']} 다(기대 {expected_head})")
                if st["MERGEABLE"] != "clean":
                    raise TrackerError(3, "not-mergeable", f"MERGEABLE={st['MERGEABLE']}")
                base, branch, head = meta["base"], meta["branch"], st["HEAD"]
                base_sha = self._sha(f"refs/heads/{base}")
                merge_base = self._git(["merge-base", base, branch]).stdout.strip()
                message = f"{meta.get('title', change)} ({change})"
                merge_sha = self._do_merge(method, base, branch, head, base_sha, message)
                meta.update({"status": "merged", "merged_at": fsutil.now_iso(), "merge_sha": merge_sha,
                             "head": head, "merge_base": merge_base})
                self._write(change, meta, body)
                if item and meta.get("relation") == "closes":
                    imeta, ibody = self._read(item)
                    imeta["status"] = "done"
                    self._write(item, imeta, ibody)
        self._journal_add(key or meta.get("key") or change, role, "merge", "change", change)
        return {"MERGED": "yes", "MERGE_SHA": merge_sha}

    def _do_merge(self, method: str, base: str, branch: str, head: str, base_sha: str, message: str) -> str:
        wt = self._base_worktree(base)
        if wt is not None:
            if self._git(["status", "--porcelain", "--untracked-files=no"], cwd=wt).stdout.strip():
                raise TrackerError(3, "dirty-base", f"기준 브랜치 작업 공간에 커밋하지 않은 변경이 있다: {wt}")
            if method == "rebase":
                steps = [["merge", "--ff-only", branch]]
            elif method == "squash":
                steps = [["merge", "--squash", branch], ["commit", "-m", message]]
            else:
                steps = [["merge", "--no-ff", "-m", message, branch]]
            for step in steps:
                r = self._git(step, cwd=wt)
                if r.returncode != 0:
                    self._git(["merge", "--abort"], cwd=wt)
                    self._git(["reset", "--merge"], cwd=wt)
                    raise TrackerError(3, "conflict", f"git {step[0]} 실패: {r.stderr.strip()[:200]}")
            return self._sha(f"refs/heads/{base}") or ""
        if method == "rebase":
            new = head
        else:
            tree = self._git(["merge-tree", "--write-tree", base, branch])
            if tree.returncode != 0:
                raise TrackerError(3, "conflict", "트리를 만들지 못했다")
            tree_sha = tree.stdout.split()[0]
            parents = ["-p", base_sha] + (["-p", head] if method == "merge" else [])
            c = self._git(["commit-tree", tree_sha, *parents, "-m", message])
            if c.returncode != 0:
                raise TrackerError(1, "source", f"커밋을 만들지 못했다: {c.stderr.strip()[:200]}")
            new = c.stdout.strip()
        r = self._git(["update-ref", f"refs/heads/{base}", new, base_sha])
        if r.returncode != 0:
            raise TrackerError(3, "conflict", "그 사이 기준 브랜치가 움직였다")
        return new


class _null:
    def __enter__(self):
        return None

    def __exit__(self, *exc):
        return False

