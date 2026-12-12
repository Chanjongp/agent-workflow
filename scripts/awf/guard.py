"""쓰기 가드(guard-policy/v1): 역할이 하려는 행위를 정책 허용표로 판정한다.

계약: contracts/guard-policy/v1/README.md. 정책은 default.toml(또는 profile `guard.policy`)에
profile `guard.deny_commands` · `commands.env_down` 을 더한 것이다. env_down 은 역할에만 금지다(머지 뒤 러너가 부른다).

공개 함수(런타임 어댑터 훅이 부른다):
- `check(role, action, path=None, prof=None) -> (허용 여부, 사유)`
- `classify_bash(command) -> [(행위, 경로)]`
- `check_bash(role, command, prof=None) -> (허용 여부, 사유)`

`prof` 는 `awf.profile.load` 결과다. 훅이 아래 키를 더해 줄 수 있다(모두 선택).
- `_state`: 상태(state/v1) 사전, `_state_path`: 상태 파일 경로. 없으면 환경 변수 `AW_STATE`, 그다음
  `paths.state_dir` 의 상태 중 경로가 맞는 것(또는 하나뿐인 active 상태)을 쓴다.
- `_cwd`: 명령을 실행하는 폴더. 상대 경로를 이 폴더 기준으로 푼다.
- `_tmp_roots`: `tmp` 쓰기 루트에 더할 폴더 목록(예: 런타임의 임시 폴더).
- `_tmp_base`: 주면 `tmp` 의 기본 폴더(시스템 임시 경로) 대신 쓴다(테스트용).
- `_capture_dir`: `capture_dir` 실제 경로(없으면 `AW_CAPTURE_DIR`, 그다음 profile `verify.capture_dir`).
- `_command_rules`: `[(명령 앞부분, 행위)]`. 어댑터가 도구 전용 명령(트래커 CLI 쓰기 등)을 행위로 바꿀 때 쓴다.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import tempfile
import tomllib
from pathlib import Path

from . import REPO_ROOT
from .contracts import guard_policy

DEFAULT_POLICY = REPO_ROOT / "contracts" / "guard-policy" / "v1" / "default.toml"
ACTIONS = set(guard_policy.ACTIONS)
TREE_ACTIONS = {"vcs.add", "vcs.restore", "vcs.rm_mv_apply", "vcs.commit", "vcs.rebase",
                "vcs.push", "vcs.push_force_lease"}
# 어휘 밖이지만 분류기가 내는 금지 꼴. 어느 역할에도 허용하지 않는다.
FORBIDDEN_FORMS = {
    "vcs.add_all": "작업 트리 전체를 한꺼번에 더하는 꼴은 금지다(경로를 하나씩 적는다)",
    "vcs.push_force": "강제 push 는 원격 값을 조건으로 거는 lease 꼴만 된다",
    "vcs.push_multi": "삭제 · 여러 참조 한꺼번에 보내기 · 태그 보내기는 금지다",
    "vcs.rebase_interactive": "대화형 rebase 는 금지다",
    "command.deny": "금지 명령이다",
}
LIVE_STATUSES = {"active", "waiting", "blocked"}


class PolicyError(ValueError):
    pass


# ---------------------------------------------------------------- 정책

def load_policy(prof: dict | None = None) -> dict:
    """정책을 읽고 검증한다. 검증에 실패하면 PolicyError(기본 정책으로 몰래 돌아가지 않는다)."""
    prof = prof or {}
    guard_cfg = prof.get("guard", {}) or {}
    path = DEFAULT_POLICY
    if guard_cfg.get("policy"):
        path = Path(guard_cfg["policy"]).expanduser()
        if not path.is_absolute():
            path = Path(prof.get("_project_root", ".")) / path
    try:
        data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise PolicyError(f"정책을 읽지 못했다: {path}: {exc}") from exc
    errors = guard_policy.validate_data(data)
    if errors:
        raise PolicyError(f"정책 검증 실패({path}): " + "; ".join(errors))
    deny = list(data["common"].get("deny_commands", []))
    deny += [c for c in guard_cfg.get("deny_commands", []) or [] if c]
    env_down = (prof.get("commands", {}) or {}).get("env_down")
    if isinstance(env_down, str) and env_down.strip():
        deny.append(env_down.strip())
    data["_deny_commands"] = deny
    data["_path"] = str(path)
    return data


def tracker_actors(op: str, prof: dict | None = None) -> list[str]:
    """트래커 쓰기 연산을 쓸 수 있는 주체 목록."""
    return list(load_policy(prof)["tracker"]["write"].get(op, []))


def tracker_limit(op: str, prof: dict | None = None) -> str | None:
    return load_policy(prof)["tracker"].get("limits", {}).get(op)


def allowed_changes(prof: dict | None = None) -> list[str]:
    return list(load_policy(prof)["body"]["allowed_changes"])


# ---------------------------------------------------------------- 상태 · 쓰기 루트

def _resolve(path: str, prof: dict) -> str:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = Path(prof.get("_cwd") or os.getcwd()) / p
    return os.path.realpath(p)


def _inside(path: str, root: str) -> bool:
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:
        return False


def find_state(prof: dict | None, hints: list[str] | None = None) -> dict | None:
    prof = prof or {}
    if isinstance(prof.get("_state"), dict):
        return prof["_state"]
    state_path = prof.get("_state_path") or os.environ.get("AW_STATE")
    if state_path:
        try:
            return json.loads(Path(state_path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
    state_dir = (prof.get("paths") or {}).get("state_dir")
    if not state_dir or not (Path(state_dir) / "items").is_dir():
        return None
    live = []
    for f in sorted((Path(state_dir) / "items").glob("*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if data.get("status") in LIVE_STATUSES:
            live.append(data)
    hints = [h for h in (hints or []) if h]
    if hints:
        matched = [s for s in live if any(
            s.get(k) and any(_inside(h, os.path.realpath(s[k])) for h in hints) for k in ("workspace", "work_dir"))]
        if len(matched) == 1:
            return matched[0]
    active = [s for s in live if s.get("status") == "active"]
    return active[0] if len(active) == 1 else None


def _tmp_roots(prof: dict) -> list[str]:
    if prof.get("_tmp_base") is not None:
        roots = set(prof["_tmp_base"])
    else:
        roots = {tempfile.gettempdir(), "/tmp", os.environ.get("TMPDIR", "")}
    roots |= set(prof.get("_tmp_roots") or [])
    return [os.path.realpath(r) for r in roots if r]


def write_roots(role: str, policy: dict, state: dict, prof: dict) -> list[str]:
    out: list[str] = []
    workspace = state.get("workspace")
    for name in policy["roles"][role]["write_roots"]:
        if name == "workspace" and workspace:
            out.append(os.path.realpath(workspace))
        elif name == "work_dir" and state.get("work_dir"):
            out.append(os.path.realpath(state["work_dir"]))
        elif name == "tmp":
            out += _tmp_roots(prof)
        elif name == "capture_dir":
            cap = prof.get("_capture_dir") or os.environ.get("AW_CAPTURE_DIR") or \
                (prof.get("verify", {}) or {}).get("capture_dir")
            if cap:
                cap_path = Path(cap).expanduser()
                if not cap_path.is_absolute():
                    if not workspace:
                        continue
                    cap_path = Path(workspace) / cap_path
                out.append(os.path.realpath(cap_path))
    main = prof.get("_main_checkout") or prof.get("_project_root")
    if main:
        out = [r for r in out if r != os.path.realpath(main)]
    return out


# ---------------------------------------------------------------- 판정

def check(role: str, action: str, path: str | None = None, prof: dict | None = None) -> tuple[bool, str]:
    """역할 · 행위(· 경로)를 판정한다. 역할 넷이 아닌 세션(러너 · 감독 · 사람)은 허용한다."""
    prof = prof or {}
    try:
        policy = load_policy(prof)
    except PolicyError as exc:
        return False, str(exc)
    if role not in policy["roles"]:
        return True, ""
    if action in FORBIDDEN_FORMS:
        return False, FORBIDDEN_FORMS[action] + (f": {path}" if action == "command.deny" and path else "")
    if action not in ACTIONS:
        return False, f"행위 어휘 밖이다: {action}"
    if action in policy["common"]["deny"]:
        return False, f"{action} 는 모든 역할에 금지다"
    if action not in policy["roles"][role]["allow"]:
        return False, f"{role} 역할은 {action} 를 할 수 없다"
    if action != "fs.write" and action not in TREE_ACTIONS:
        return True, ""
    target = _resolve(path, prof) if path else os.path.realpath(prof.get("_cwd") or os.getcwd())
    state = find_state(prof, [target])
    if state is None:
        return False, "상태 파일이 없어 쓰기 루트 · 작업 공간을 알 수 없다"
    if action in TREE_ACTIONS:
        workspace = state.get("workspace")
        if not workspace:
            return False, "상태에 작업 공간이 없다"
        if not _inside(target, os.path.realpath(workspace)):
            return False, f"작업 공간 밖에서 {action} 를 할 수 없다: {target}"
        return True, ""
    if not path:
        return False, "쓰는 경로를 알 수 없다"
    roots = write_roots(role, policy, state, prof)
    if not any(_inside(target, r) for r in roots):
        return False, f"{role} 의 쓰기 루트 밖이다: {target}"
    return True, ""


# ---------------------------------------------------------------- 셸 명령 분류

HEREDOC_RE = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
OPERATORS = {"&&", "||", ";", "|", "&", "(", ")", ";;", "|&"}
WRAPPERS = {"sudo", "env", "time", "nohup", "command", "builtin", "exec", "nice", "stdbuf", "timeout"}
ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def _drop_heredocs(command: str) -> str:
    out: list[str] = []
    ending: str | None = None
    for line in command.splitlines():
        if ending is not None:
            if line.strip() == ending:
                ending = None
            continue
        out.append(line)
        m = HEREDOC_RE.search(line)
        if m:
            ending = m.group(2)
    return "\n".join(out)


def _tokens(command: str) -> list[str]:
    lex = shlex.shlex(_drop_heredocs(command).replace("\n", " ; "), posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    lex.commenters = ""
    try:
        return list(lex)
    except ValueError:
        return command.split()


def split_commands(command: str) -> list[tuple[list[str], list[str]]]:
    """셸 명령을 단순 명령으로 나눈다: [(낱말, 쓰기 리다이렉트 대상)]."""
    out: list[tuple[list[str], list[str]]] = []
    words: list[str] = []
    redirects: list[str] = []
    toks = _tokens(command)
    i = 0
    while i < len(toks):
        tok = toks[i]
        if tok in OPERATORS or set(tok) <= set("&|;()") and tok:
            if words or redirects:
                out.append((words, redirects))
            words, redirects = [], []
            i += 1
            continue
        if tok in (">", ">>", ">|", "&>", "&>>"):
            target = toks[i + 1] if i + 1 < len(toks) else ""
            if target == "&":  # >&2
                i += 3
                continue
            if words and words[-1].isdigit():
                words.pop()
            if target and target not in ("/dev/null", "/dev/stdout", "/dev/stderr"):
                redirects.append(target)
            i += 2
            continue
        if tok in ("<", "<<", "<<<", "<&", ">&"):
            if tok in ("<&", ">&") and words and words[-1].isdigit():
                words.pop()
            i += 2
            continue
        words.append(tok)
        i += 1
    if words or redirects:
        out.append((words, redirects))
    return out


def _strip_prefix(words: list[str]) -> list[str]:
    i = 0
    while i < len(words):
        w = words[i]
        if ASSIGN_RE.match(w):
            i += 1
        elif w in WRAPPERS:
            i += 1
            while i < len(words) and (words[i].startswith("-") or ASSIGN_RE.match(words[i])):
                i += 1
            if w == "timeout" and i < len(words):
                i += 1
        else:
            break
    return words[i:]


def _positional(args: list[str], takes_value: set[str] = frozenset()) -> list[str]:
    out, i = [], 0
    while i < len(args):
        a = args[i]
        if a == "--":
            out += args[i + 1:]
            break
        if a.startswith("-") and a != "-":
            if a in takes_value:
                i += 1
        else:
            out.append(a)
        i += 1
    return out


GIT_READ = {"status", "log", "diff", "show", "blame", "rev-parse", "ls-files", "ls-tree", "grep", "describe",
            "shortlog", "cat-file", "merge-base", "fetch", "ls-remote", "name-rev", "range-diff", "merge-tree",
            "for-each-ref", "rev-list", "cherry", "whatchanged", "show-ref", "count-objects", "check-ignore",
            "var", "help", "version", "reflog", "difftool", "show-branch", "annotate", "check-attr", "patch-id"}
GIT_BRANCH = {"switch", "merge", "pull", "clean", "update-ref", "filter-branch", "replace", "gc", "prune",
              "worktree", "notes", "bisect", "submodule", "sparse-checkout", "branch", "remote", "config",
              "tag", "checkout", "stash", "reset", "symbolic-ref"}
BRANCH_MUTATE = {"-d", "-D", "-m", "-M", "-c", "-C", "--delete", "--move", "--copy", "-f", "--force",
                 "--set-upstream-to", "-u", "--unset-upstream", "--edit-description", "--track", "-t"}
BRANCH_VALUE = {"--contains", "--no-contains", "--merged", "--no-merged", "--points-at", "--sort", "--format",
                "--color", "--column"}
ADD_ALL = {"-A", "--all", ".", "-u", "--update", ":/", ":", "*", "--no-ignore-removal"}


def _git(args: list[str], cwd: str | None) -> list[tuple[str, str | None]]:
    i = 0
    while i < len(args) and args[i].startswith("-"):
        a = args[i]
        if a in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") and i + 1 < len(args):
            if a == "-C":
                cwd = os.path.join(cwd, args[i + 1]) if cwd and not os.path.isabs(args[i + 1]) else args[i + 1]
            i += 2
            continue
        if a in ("--version", "--help"):
            return [("vcs.read", cwd)]
        i += 1
    if i >= len(args):
        return [("vcs.read", cwd)]
    sub, rest = args[i], args[i + 1:]
    if sub in GIT_READ:
        if sub == "reflog" and rest and rest[0] in ("delete", "expire"):
            return [("vcs.branch", cwd)]
        return [("vcs.read", cwd)]
    if sub == "add":
        if any(a in ADD_ALL for a in rest) or "-p" in rest or "--patch" in rest or "-i" in rest:
            return [("vcs.add_all", cwd)]
        return [("vcs.add", cwd)]
    if sub == "restore":
        return [("vcs.restore", cwd)]
    if sub in ("rm", "mv"):
        return [("vcs.rm_mv_apply", cwd)]
    if sub == "apply":
        if any(a in ("--check", "--stat", "--numstat", "--summary") for a in rest) and "--apply" not in rest:
            return [("vcs.read", cwd)]
        return [("vcs.rm_mv_apply", cwd)]
    if sub in ("commit", "revert", "cherry-pick", "am"):
        return [("vcs.commit", cwd)]
    if sub == "rebase":
        if any(a in ("-i", "--interactive", "--edit-todo") for a in rest):
            return [("vcs.rebase_interactive", cwd)]
        return [("vcs.rebase", cwd)]
    if sub == "push":
        return _git_push(rest, cwd)
    if sub == "branch":
        if any(a in BRANCH_MUTATE or a.startswith(("--set-upstream-to=", "--track=")) for a in rest):
            return [("vcs.branch", cwd)]
        if "--list" in rest or "-l" in rest:
            return [("vcs.read", cwd)]
        return [("vcs.branch" if _positional(rest, BRANCH_VALUE) else "vcs.read", cwd)]
    if sub == "remote":
        pos = _positional(rest)
        return [("vcs.read" if not pos or pos[0] in ("show", "get-url") else "vcs.branch", cwd)]
    if sub == "config":
        if any(a in ("--unset", "--unset-all", "--add", "--replace-all", "--edit", "-e", "--rename-section",
                     "--remove-section") for a in rest):
            return [("vcs.branch", cwd)]
        if any(a in ("--get", "--get-all", "--get-regexp", "--list", "-l") for a in rest):
            return [("vcs.read", cwd)]
        pos = _positional(rest, {"--file", "-f", "--type", "--default"})
        return [("vcs.read" if len(pos) <= 1 else "vcs.branch", cwd)]
    if sub == "tag":
        pos = _positional(rest, {"--contains", "--points-at", "--sort", "--format", "-n"})
        listing = not pos or "-l" in rest or "--list" in rest
        return [("vcs.read" if listing and not ({"-d", "--delete", "-a", "-s", "-f"} & set(rest)) else "vcs.branch", cwd)]
    if sub == "worktree":
        return [("vcs.read" if rest and rest[0] == "list" else "vcs.branch", cwd)]
    if sub == "stash":
        op = rest[0] if rest else "push"
        if op in ("list", "show"):
            return [("vcs.read", cwd)]
        if op in ("push", "save", "--", "-u", "--include-untracked", "-k", "--keep-index", "-m", "--message"):
            return [("vcs.restore", cwd)]
        return [("vcs.branch", cwd)]
    if sub == "checkout":
        if any(a in ("-b", "-B", "--orphan", "--detach") for a in rest):
            return [("vcs.branch", cwd)]
        if "--" in rest or rest == ["."] or "-p" in rest:
            return [("vcs.restore", cwd)]
        return [("vcs.branch", cwd)]
    if sub == "reset":
        if any(a in ("--hard", "--merge", "--keep") for a in rest):
            return [("vcs.branch", cwd)]
        return [("vcs.restore", cwd)]
    if sub == "symbolic-ref":
        return [("vcs.read" if len(_positional(rest)) <= 1 else "vcs.branch", cwd)]
    if sub in ("init", "clone"):
        pos = _positional(rest, {"-b", "--branch", "--origin", "-o", "--depth", "--template", "--reference"})
        target = pos[-1] if (sub == "init" and pos) or (sub == "clone" and len(pos) >= 2) else None
        if sub == "clone" and len(pos) == 1:
            target = re.sub(r"(\.git)?/?$", "", pos[0]).rsplit("/", 1)[-1]
        return [("fs.write", _join(cwd, target) if target else cwd)]
    return [("vcs.branch", cwd)]


def _git_push(rest: list[str], cwd: str | None) -> list[tuple[str, str | None]]:
    pos = _positional(rest, {"--repo", "-o", "--push-option", "--receive-pack", "--exec"})
    refspecs = pos[1:]
    if any(a in ("--all", "--mirror", "--tags", "--prune", "-d", "--delete", "--follow-tags") for a in rest) or \
            len(refspecs) > 1 or any(r.startswith(":") for r in refspecs):
        return [("vcs.push_multi", cwd)]
    lease = any(a.startswith("--force-with-lease") for a in rest)
    if not lease and (any(a in ("-f", "--force") for a in rest) or any(r.startswith("+") for r in refspecs)):
        return [("vcs.push_force", cwd)]
    if lease:
        return [("vcs.push", cwd), ("vcs.push_force_lease", cwd)]
    return [("vcs.push", cwd)]


def push_target(command_words: list[str]) -> tuple[str | None, str | None]:
    """`git push` 낱말 → (원격, 대상 브랜치). 모르면 None."""
    words = _strip_prefix(command_words)
    if not words or Path(words[0]).name != "git":
        return None, None
    args = words[1:]
    while args and args[0].startswith("-"):
        args = args[2:] if args[0] in ("-C", "-c") else args[1:]
    if not args or args[0] != "push":
        return None, None
    pos = _positional(args[1:], {"--repo", "-o", "--push-option", "--receive-pack", "--exec"})
    remote = pos[0] if pos else None
    dst = None
    if len(pos) >= 2:
        dst = pos[1].lstrip("+").split(":")[-1]
        dst = dst[len("refs/heads/"):] if dst.startswith("refs/heads/") else dst
    return remote, dst


def _join(cwd: str | None, path: str) -> str:
    if os.path.isabs(path) or path.startswith("~") or not cwd:
        return path
    return os.path.join(cwd, path)


def _file_args(args: list[str], takes_value: set[str] = frozenset()) -> list[str]:
    return [a for a in _positional(args, takes_value) if a]


FS_ALL_ARGS = {"rm", "rmdir", "mkdir", "touch", "truncate", "chmod", "chown", "unlink", "shred"}


def _fs(cmd: str, args: list[str], cwd: str | None) -> list[tuple[str, str | None]]:
    paths: list[str] = []
    if cmd in FS_ALL_ARGS:
        pos = _file_args(args, {"-m", "--mode", "-s", "--size", "-r", "--reference"})
        if cmd in ("chmod", "chown") and pos:
            pos = pos[1:]
        paths = pos
    elif cmd in ("mv", "ln"):
        paths = _file_args(args, {"-t", "--target-directory", "-S", "--suffix"})
    elif cmd in ("cp", "install", "rsync"):
        pos = _file_args(args, {"-t", "--target-directory", "-S", "--suffix", "-m", "--mode", "-e"})
        paths = pos[-1:] if pos else []
    elif cmd == "tee":
        paths = _file_args(args)
    elif cmd in ("sed", "perl"):
        if any(a == "-i" or a.startswith("-i") or a == "--in-place" or a.startswith("--in-place=") for a in args):
            pos = _file_args(args, {"-e", "-f", "--expression", "--file"})
            has_script_opt = any(a in ("-e", "--expression", "-f", "--file") for a in args)
            paths = pos if has_script_opt else pos[1:]
        else:
            return []
    elif cmd == "dd":
        paths = [a[3:] for a in args if a.startswith("of=")]
    elif cmd == "patch":
        return [("vcs.rm_mv_apply", cwd)]
    else:
        return []
    if not paths:
        return [("fs.write", None)]
    return [("fs.write", _join(cwd, p)) for p in paths]


AW_STATE_WRITE = {"init", "set", "incr", "append", "resume", "done"}
AW_TRACKER_WRITE = {"create", "push", "comment", "edit-comment", "check-ac", "status", "decide",
                    "change-create", "merge"}


def _aw(args: list[str]) -> list[tuple[str, str | None]]:
    while args and args[0].startswith("-"):
        args = args[2:] if args[0] == "--profile" else args[1:]
    if len(args) < 2:
        return []
    group, op = args[0], args[1]
    if group == "state" and op in AW_STATE_WRITE:
        return [("state.write", None)]
    if group == "tracker" and op in AW_TRACKER_WRITE:
        return [("tracker.write", None)]
    return []


def classify_bash(command: str, rules: list[tuple[str, str]] | None = None) -> list[tuple[str, str | None]]:
    """셸 명령을 guard-policy/v1 행위 목록으로 바꾼다. 경로는 아는 경우만(상대 경로는 cd 를 반영한다).

    rules: 어댑터가 주는 `(명령 앞부분, 행위)`. 처음 맞는 규칙이 그 단순 명령의 행위다.
    """
    out: list[tuple[str, str | None]] = []
    cwd: str | None = None
    for words, redirects in split_commands(command):
        out += [("fs.write", _join(cwd, r)) for r in redirects]
        words = _strip_prefix(words)
        if not words:
            continue
        text = " ".join(words)
        matched = next((action for prefix, action in rules or [] if text == prefix or text.startswith(prefix + " ")), None)
        if matched:
            out.append((matched, cwd))
            continue
        cmd, args = Path(words[0]).name, words[1:]
        if cmd == "cd":
            target = args[0] if args else os.path.expanduser("~")
            cwd = _join(cwd, target) if cwd else target
            continue
        if cmd in ("bash", "sh", "zsh") and "-c" in args:
            idx = args.index("-c")
            if idx + 1 < len(args):
                out += classify_bash(args[idx + 1], rules)
            continue
        if cmd == "git":
            out += _git(args, cwd)
        elif cmd == "aw" or (cmd.startswith("python") and args and Path(args[0]).name == "aw.py"):
            out += _aw(args if cmd == "aw" else args[1:])
        else:
            out += _fs(cmd, args, cwd)
    return out


def _deny_command_hit(command: str, deny: list[str]) -> str | None:
    for words, _redirects in split_commands(command):
        text = " ".join(_strip_prefix(words))
        for prefix in deny:
            norm = " ".join(prefix.split())
            if text == norm or text.startswith(norm + " "):
                return prefix
    return None


def _checks_commands(prof: dict) -> list[str]:
    return [" ".join(str(c.get("run", "")).split()) for c in prof.get("checks", []) or []
            if isinstance(c, dict) and c.get("run")]


def check_bash(role: str, command: str, prof: dict | None = None) -> tuple[bool, str]:
    """셸 명령을 행위로 나눠 모두 판정한다. 하나라도 거부면 거부."""
    prof = prof or {}
    try:
        policy = load_policy(prof)
    except PolicyError as exc:
        return False, str(exc)
    if role not in policy["roles"]:
        return True, ""
    hit = _deny_command_hit(command, policy["_deny_commands"])
    if hit:
        return False, f"{FORBIDDEN_FORMS['command.deny']}: {hit}"
    rules = list(prof.get("_command_rules") or [])
    rules += [(c, "checks.run") for c in _checks_commands(prof)]
    base = prof.get("_cwd") or os.getcwd()
    for action, path in classify_bash(command, rules):
        target = path if path is None or os.path.isabs(os.path.expanduser(path)) else os.path.join(base, path)
        ok, reason = check(role, action, target, prof)
        if not ok:
            return False, reason
    state = None
    for words, _r in split_commands(command):
        remote, dst = push_target(words)
        if remote is None and dst is None:
            continue
        state = state or find_state(prof, [os.path.realpath(base)])
        want_remote = (prof.get("vcs", {}) or {}).get("remote", "origin")
        if remote and remote != want_remote:
            return False, f"push 는 기본 원격 {want_remote} 로만 한다: {remote}"
        branch = (state or {}).get("branch")
        if dst and dst != "HEAD" and branch and dst != branch:
            return False, f"push 는 항목 브랜치 {branch} 로만 한다: {dst}"
    return True, ""
