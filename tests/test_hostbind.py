"""호스트 바인딩(ADR 0034) 테스트: profile 검사 · 공통 어댑터 인터페이스 · orca-bot(가짜 실행기) · cron.

실제 Orca 를 부르지 않는다. 가짜 실행기가 봇 · 자동화 목록을 메모리에 둔다.
"""

import json
import unittest
from unittest import mock

import _path  # noqa: F401
from _awcli import AwCase
from awf import adapters, hostbind, profile

BOTS = [{"id": "b-1", "name": "alpha"}, {"id": "b-2", "name": "beta"}]


class FakeOrca:
    """`orca bot list` · `orca automations list|create|edit|show|remove` 만 흉내 낸다."""

    def __init__(self):
        self.autos: dict[str, dict] = {}
        self.calls: list[list[str]] = []
        self.n = 0
        self.fail_remove = False

    def __call__(self, argv):
        self.calls.append(argv)
        args = [a for a in argv[1:] if a != "--json"]
        if "--environment" in args:
            i = args.index("--environment")
            del args[i:i + 2]
        head = args[:2]
        if head == ["bot", "list"]:
            return self.ok({"bots": BOTS})
        if head == ["automations", "list"]:
            return self.ok({"automations": list(self.autos.values())})
        if head == ["automations", "create"]:
            flags = self.flags(args[2:])
            self.n += 1
            bot = next(b for b in BOTS if b["name"] == flags["--bot"])
            auto = {"id": f"auto-{self.n}", "bot": {"botId": bot["id"], "resultsTo": "chat"}}
            self.update(auto, flags)
            self.autos[auto["id"]] = auto
            return self.ok({"automation": auto})
        if head == ["automations", "edit"]:
            self.update(self.autos[args[2]], self.flags(args[3:]))
            return self.ok({"automation": self.autos[args[2]]})
        if head == ["automations", "show"]:
            return self.ok({"automation": self.autos[args[2]]})
        if head == ["automations", "remove"]:
            if self.fail_remove:
                return 1, "", "일시 오류"
            self.autos.pop(args[2])
            return self.ok({"removed": args[2]})
        return 2, "", f"모르는 명령 {args}"

    @staticmethod
    def ok(result):
        return 0, json.dumps({"ok": True, "result": result}, ensure_ascii=False), ""

    @staticmethod
    def flags(rest):
        out, i = {}, 0
        while i < len(rest):
            if rest[i] in ("--enabled", "--disabled"):
                out["enabled"] = rest[i] == "--enabled"
                i += 1
            else:
                out[rest[i]] = rest[i + 1]
                i += 2
        return out

    @staticmethod
    def update(auto, flags):
        auto["name"] = flags.get("--name", auto.get("name"))
        auto["prompt"] = flags.get("--prompt", auto.get("prompt"))
        auto["precheck"] = {"command": flags.get("--precheck", (auto.get("precheck") or {}).get("command"))}
        auto["enabled"] = flags.get("enabled", auto.get("enabled", True))
        auto["timezone"] = flags.get("--timezone", auto.get("timezone", "UTC"))
        auto["rrule"] = f"{flags.get('--trigger')}:{flags.get('--time')}:{flags.get('--day')}"
        auto["bot"]["resultsTo"] = flags.get("--results-to", "chat")

    def by_bot(self, bot_id):
        return [a for a in self.autos.values() if a["bot"]["botId"] == bot_id]


def binding(id_="gates-weekly", host="orca-bot:alpha", **extra):
    fields = {"id": id_, "mode": "gates", "host": host, "schedule": "weekly", "time": "18:00", "day": 5, **extra}
    return "\n[[eval.bindings]]\n" + "\n".join(f"{k} = {json.dumps(v, ensure_ascii=False)}" for k, v in fields.items()) + "\n"


class BindCase(AwCase):
    def setUp(self):
        super().setUp()
        self.base = self.profile_path.read_text(encoding="utf-8")
        self.fake = FakeOrca()
        orig = hostbind.make_ctx
        self.patch = mock.patch.object(hostbind, "make_ctx", side_effect=lambda prof, run=None: orig(prof, run=self.fake))
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        super().tearDown()

    def bindings(self, *blocks):
        self.profile_path.write_text(self.base + "".join(blocks), encoding="utf-8")

    def plan_ops(self):
        out = self.ok("eval", "bind", "plan")
        return [line.split(" ")[0] for line in out.splitlines() if line.split(" ")[0] in hostbind.OPS], self.kv(out)

    def state(self):
        return hostbind.read_state(self.prof())


class ProfileCheckTest(unittest.TestCase):
    def raw(self, *bindings):
        return {"version": 1, "eval": {"bindings": list(bindings)}}

    def test_binding_rules(self):
        ok = {"id": "gates-weekly", "mode": "gates", "host": "cron", "schedule": "weekly", "day": 5}
        self.assertEqual(profile.check(self.raw(ok)), [])
        self.assertTrue(any("두 번" in e for e in profile.check(self.raw(ok, ok))))
        self.assertTrue(any("호스트 어댑터 nowhere" in e for e in profile.check(self.raw({**ok, "host": "nowhere:x"}))))
        no_day = {k: v for k, v in ok.items() if k != "day"}
        self.assertTrue(any("요일" in e for e in profile.check(self.raw(no_day))))
        self.assertTrue(profile.check(self.raw({**ok, "time": "25:00"})))
        implicit_weekly = {"id": "x", "mode": "gates", "host": "cron"}
        self.assertTrue(any("요일" in e for e in profile.check(self.raw(implicit_weekly))))
        self.assertTrue(profile.check(self.raw({**ok, "id": ["a"]})))
        self.assertTrue(any("runtime.targets" in e for e in profile.check(self.raw({**ok, "runtime": "codex"}))))


class CommonAdapterTest(unittest.TestCase):
    """모든 호스트 어댑터가 지킬 인터페이스. 새 호스트 어댑터도 이 테스트를 통과해야 한다."""

    def test_every_host_adapter_has_interface(self):
        names = adapters.names("host")
        self.assertIn("orca-bot", names)
        self.assertIn("cron", names)
        for name in names:
            mod = adapters.load("host", name)
            with self.subTest(adapter=name):
                self.assertTrue(callable(getattr(mod, "plan", None)))
                self.assertTrue(callable(getattr(mod, "apply", None)))
                self.assertTrue(isinstance(getattr(mod, "DELIVER", None), (set, frozenset)))
                self.assertEqual(mod.plan({"marker": lambda b: f"aw-eval:t:{b}", "run": FakeOrca()}, [], {}), [])


class OrcaBotTest(BindCase):
    def test_create_keep_update_replace_remove(self):
        self.bindings(binding())
        ops, kv = self.plan_ops()
        self.assertEqual((ops, kv["DRIFT"]), (["CREATE"], "1"))
        out = self.ok("eval", "bind", "apply")
        self.assertIn("APPLY=dry-run", out)
        self.assertEqual(self.fake.autos, {})
        self.ok("eval", "bind", "apply", "--yes")
        self.assertEqual(len(self.fake.by_bot("b-1")), 1)
        auto = self.fake.by_bot("b-1")[0]
        self.assertEqual(auto["name"], f"aw-eval:sample:{hostbind.owner_hash(self.prof())}:gates-weekly")
        self.assertIn("eval gates --count-new --binding gates-weekly", auto["precheck"]["command"])
        self.assertEqual(self.state()["gates-weekly"]["host_id"], auto["id"])
        self.assertEqual(self.plan_ops(), (["KEEP"], {"DRIFT": "0", "BINDINGS": "1"}))

        self.bindings(binding(time="09:30"))
        self.assertEqual(self.plan_ops()[0], ["UPDATE"])
        self.ok("eval", "bind", "apply", "--yes")
        self.assertEqual(list(self.fake.autos), [auto["id"]])
        self.assertIn("09:30", self.fake.autos[auto["id"]]["rrule"])

        self.bindings(binding(host="orca-bot:beta", time="09:30"))
        self.assertEqual(self.plan_ops()[0], ["REPLACE"])
        self.ok("eval", "bind", "apply", "--yes")
        self.assertEqual((len(self.fake.by_bot("b-1")), len(self.fake.by_bot("b-2"))), (0, 1))
        self.assertEqual(self.state()["gates-weekly"]["bot_id"], "b-2")
        self.assertEqual(self.plan_ops()[0], ["KEEP"])

        self.bindings()
        self.assertEqual(self.plan_ops()[0], ["REMOVE"])
        self.ok("eval", "bind", "apply", "--yes")
        self.assertEqual((self.fake.autos, self.state()), ({}, {}))

    def test_finds_manual_change_and_orphan(self):
        self.bindings(binding())
        self.ok("eval", "bind", "apply", "--yes")
        host_id = self.state()["gates-weekly"]["host_id"]
        self.fake.autos[host_id]["rrule"] = "changed-by-hand"
        owner = hostbind.owner_hash(self.prof())
        self.fake.autos["auto-99"] = {"id": "auto-99", "name": f"aw-eval:sample:{owner}:lost", "bot": {"botId": "b-1"}}
        # 같은 프로젝트 이름이어도 다른 사용자(다른 state_dir)의 자동화는 건드리지 않는다
        self.fake.autos["auto-98"] = {"id": "auto-98", "name": "aw-eval:sample:ffffff:theirs", "bot": {"botId": "b-1"}}
        out = self.ok("eval", "bind", "plan")
        self.assertIn("UPDATE gates-weekly", out)
        self.assertIn("Orca 쪽에서 바뀌어", out)
        self.assertIn("ORPHAN -", out)
        self.ok("eval", "bind", "apply", "--yes")
        self.assertEqual(sorted(self.fake.autos), sorted([host_id, "auto-98"]))
        self.assertEqual(self.plan_ops()[0], ["KEEP"])

    def test_extra_prompt_and_item_delivery(self):
        extra = self.write("extra.md", "보고서를 읽고 지난 회고와 합친다.")
        self.bindings(binding(deliver="item", extra_prompt=str(extra)))
        self.ok("eval", "bind", "apply", "--yes")
        prompt = next(iter(self.fake.autos.values()))["prompt"]
        self.assertIn(f"[aw-eval:sample:{hostbind.owner_hash(self.prof())}:gates-weekly]", prompt)
        self.assertIn("지난 회고와 합친다", prompt)
        self.assertIn("orca bot item", prompt)

    def test_replace_keeps_new_entry_when_old_removal_fails(self):
        self.bindings(binding())
        self.ok("eval", "bind", "apply", "--yes")
        old_id = self.state()["gates-weekly"]["host_id"]
        self.bindings(binding(host="orca-bot:beta"))
        self.fake.fail_remove = True
        out = self.ok("eval", "bind", "apply", "--yes")
        self.assertIn("ORPHAN 으로 보인다", out)
        self.assertEqual(self.state()["gates-weekly"]["bot_id"], "b-2")
        self.fake.fail_remove = False
        ops, _ = self.plan_ops()
        self.assertEqual(sorted(ops), ["KEEP", "ORPHAN"])
        self.ok("eval", "bind", "apply", "--yes")
        self.assertNotIn(old_id, self.fake.autos)
        self.assertEqual(len(self.fake.autos), 1)

    def test_remove_of_already_deleted_automation_succeeds(self):
        self.bindings(binding())
        self.ok("eval", "bind", "apply", "--yes")
        self.fake.autos.clear()
        self.bindings()
        out = self.ok("eval", "bind", "apply", "--yes")
        self.assertIn("이미 없었다", out)
        self.assertEqual(self.state(), {})

    def test_failed_create_on_new_host_keeps_old_setting(self):
        self.bindings(binding(id_="gates-weekly"))
        self.ok("eval", "bind", "apply", "--yes")
        host_id = self.state()["gates-weekly"]["host_id"]
        self.bindings(binding(host="cron", deliver="none"))
        from awf import adapters as adapters_mod
        cron = adapters_mod.load("host", "cron")
        with mock.patch.object(cron, "apply", side_effect=RuntimeError("만들기 실패")):
            code, out, _ = self.aw("eval", "bind", "apply", "--yes")
        self.assertEqual(code, 1)
        self.assertIn("만들기가 실패해 옛 설정을 지우지 않았다", out)
        self.assertIn(host_id, self.fake.autos)
        self.assertEqual(self.state()["gates-weekly"]["adapter"], "orca-bot")

    def test_unknown_bot_is_an_error(self):
        self.bindings(binding(host="orca-bot:nobody"))
        code, _, err = self.aw("eval", "bind", "plan")
        self.assertEqual(code, 2)
        self.assertIn("nobody", err)


class CronTest(BindCase):
    def test_move_from_bot_to_cron_gives_manual_lines(self):
        self.bindings(binding())
        self.ok("eval", "bind", "apply", "--yes")
        self.bindings(binding(host="cron", deliver="none"))
        out = self.ok("eval", "bind", "plan")
        self.assertIn("CREATE gates-weekly cron", out)
        self.assertIn("REMOVE gates-weekly orca-bot", out)
        out = self.ok("eval", "bind", "apply", "--yes")
        self.assertEqual(self.fake.autos, {})
        self.assertIn("MANUAL=crontab 에 넣는다: 0 18 * * 5 ", out)
        self.assertIn("eval gates --report", out)
        self.assertNotIn("\n#", out)
        self.assertEqual(self.state()["gates-weekly"]["adapter"], "cron")
        self.assertEqual(self.plan_ops()[0], ["KEEP"])

    def test_verifiers_on_cron_run_headless_with_prompt_file(self):
        self.bindings(binding(id_="verifiers-monthly", host="cron", deliver="none").replace(
            'mode = "gates"', 'mode = "verifiers"'))
        out = self.ok("eval", "bind", "apply", "--yes")
        self.assertIn("runtime headless_run --runtime claude-code --layer L5", out)
        prompt = (hostbind.eval_dir(self.prof()) / "prompts" / "verifiers-monthly.md").read_text(encoding="utf-8")
        self.assertIn("`verifiers` 모드를 실행 모드 `inline`", prompt)

    def test_paths_with_spaces_are_quoted(self):
        ctx = hostbind.make_ctx({**self.prof(), "_path": "/tmp/a b/.agent-workflow/profile.toml"})
        self.assertIn("'/tmp/a b/.agent-workflow/profile.toml'", ctx["precheck"]({"id": "x"}))


if __name__ == "__main__":
    unittest.main()
