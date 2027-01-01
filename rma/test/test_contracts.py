"""Behavioral tests for user-derived checks, replanning and session history."""

import asyncio
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tsukuru.ask import ask
from tsukuru.contracts import goals_for
from tsukuru.engine import Engine
from tsukuru.journal import proof
from tsukuru.project import Project
from tsukuru.run_context import live_history
from tsukuru.store import dump
from tsukuru.taskplan import plan
from tsukuru.turn import Turn
from tsukuru.understand import understand
from tsukuru.workspace import Workspace

READ = "从开局位置去报刊亭最少得走多少格？再检查旧路标会把人送到哪里，那个落点有效吗？先别碰工程。"
MIXED = "先查报刊亭怎么走，再把旧路标的传送落点改到地图2的(8,8)。生成草稿，简短报告步数、交互站位和改后落点。"
HP = "把敌人1的生命值调高到500。保留其他数据，核对后简短回复。"
DEST = "把旧路标的传送落点改到地图2的(8,8)。"


def answer(text):
    return dict(role="assistant", content=text)


class Planning(unittest.TestCase):
    def setUp(self):
        self.p = Project()

    def steps(self, q):
        return plan(self.p, understand(self.p, q), q)

    def test_route_and_transfer_answers(self):
        for q in ("从出生点怎么走到报刊亭？", "从开局位置去报刊亭最少得走多少格？"):
            with self.subTest(q=q):
                text = ask(self.p, q)["content"]
                self.assertIn("6 步", text)
                self.assertIn("8, 7", text)
        for q in (
            "先看报刊亭的路线，然后查旧路标的传送落点。",
            "报刊亭怎么走，旧路标会把人送去哪儿？",
        ):
            with self.subTest(q=q):
                text = ask(self.p, q)["content"]
                self.assertIn("6 步", text)
                self.assertEqual(text.count("最短"), 1)
                self.assertIn("地图不存在", text)

    def test_dialogue_page_and_read_only_actions(self):
        self.p.stage(
            "draft_event",
            dict(
                mapId=2,
                name="小雨",
                x=4,
                y=3,
                type="npc",
                text="你好。",
                repeatText="明天见。",
            ),
        )
        for q in (
            "把小雨的第2页台词改为「路上小心。」",
            "跟小雨第二次说话时，让她说「路上小心。」",
        ):
            with self.subTest(q=q):
                actions = ask(self.p, q)["actions"]
                self.assertIn(
                    ("小雨", 2, "路上小心。"),
                    [
                        (a["ref"]["name"], a["fields"]["page"], a["fields"]["text"])
                        for a in actions
                        if a["op"] == "edit"
                    ],
                )
        for q in ("只读，告诉我报刊亭的台词。", "报刊亭原话给我看看，先别碰工程。"):
            with self.subTest(q=q):
                reply = ask(self.p, q)
                self.assertIn("晚报已经卖完了。", reply["content"])
                self.assertTrue(reply["readOnly"])
                self.assertFalse(
                    {"edit", "batch", "new"} & {a["op"] for a in reply["actions"]}
                )

    def test_battle_and_switch_phrasing(self):
        for q in (
            "职业1打敌人1，比较5级和10级的胜率，各100场。",
            "职业1打敌人1，比较5、10级的胜率，每个等级打100场。",
        ):
            with self.subTest(q=q):
                text = ask(self.p, q)["content"]
                self.assertEqual(text.count("100 场"), 2)
                self.assertIn("5 级", text)
                self.assertIn("10 级", text)
        for q in ("查一下开关1被哪些事件用到了。", "查一下1号开关被哪些事件用到了。"):
            with self.subTest(q=q):
                self.assertTrue(
                    any(
                        a["op"] == "references"
                        and a["kind"] == "switch"
                        and a["id"] == 1
                        for a in ask(self.p, q)["actions"]
                    )
                )

    def test_compound_disjoint_queries(self):
        rows, ro = self.steps(READ)
        self.assertTrue(ro)
        self.assertEqual(
            [(r["tool"], r["args"]["eventId"]) for r in rows],
            [("route_trials", 1), ("inspect_map", 2)],
        )
        result = ask(self.p, READ)
        self.assertIn("6 步", result["content"])
        self.assertIn("地图不存在", result["content"])
        self.assertTrue(result["readOnly"])
        rows, _ = self.steps(
            "查下报刊亭怎么走，然后对比职业1和敌人1在5、10级的胜率，各100场"
        )
        self.assertEqual([r["args"].get("level") for r in rows], [None, 5, 10])
        self.assertEqual([r["args"]["trials"] for r in rows[1:]], [100, 100])
        rows, _ = self.steps("只查报刊亭怎么走，同时查1号开关哪里用到了")
        self.assertEqual(rows[1]["args"], dict(kind="switch", id=1))

    def test_source_and_named_destination(self):
        for q in (
            DEST,
            "旧路标落点改到诊所大厅(８，８)",
            "将M1E2的传送落点设为地图2的(8,8)",
        ):
            rows, ro = self.steps(q)
            self.assertFalse(ro, q)
            self.assertEqual(
                goals_for(rows),
                [
                    dict(
                        kind="transfer",
                        mapId=1,
                        eventId=2,
                        page=1,
                        line=1,
                        toMap=2,
                        toX=8,
                        toY=8,
                    )
                ],
            )
        for q in (
            "旧路标传送改到地图2(16,0)",
            "旧路标传送改到地图99(3,5)",
            "敌人1的HP增加20",
            "如何把敌人1的HP调高到500？",
        ):
            rows, ro = self.steps(q)
            self.assertTrue(ro, q)
            self.assertFalse(goals_for(rows), q)

    def test_decimal_and_sentence_boundary(self):
        self.assertEqual(
            goals_for(self.steps("Set enemy 1 HP to 500.")[0])[0]["params"][0], 500
        )
        for value in ("500.5", "500%", "500 %"):
            self.assertTrue(self.steps("Set enemy 1 HP to " + value)[1])

    def test_dialogue_payload_cannot_trigger_writes(self):
        rows, _ = self.steps(
            "把报刊亭的台词改为「旧路标传送改到地图2(8,8)，敌人1的HP改到900。」"
        )
        self.assertEqual([row["tool"] for row in rows], ["revise_dialogue"])
        self.assertIn("HP改到900", rows[0]["args"]["text"])

    def test_reopen_scoped_enemy_patch(self):
        from tsukuru.contracts import stage_checked

        for engine in ("MV", "MZ"):
            with tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                (root / "data").mkdir()
                (
                    root / ("Game.rpgproject" if engine == "MV" else "Game.rmmzproject")
                ).write_text("RPG" + engine + " 1.0.0")
                p = self.p
                db = deepcopy(p.db["Enemies"])
                db[1].update(note="Keep plugin tags", extra=[1, 2, 3])
                for k, v in dict(
                    Map001=p.map(1),
                    Map002=p.map(2),
                    MapInfos=[None, dict(name="街"), dict(name="诊所")],
                    System=p.system,
                    Tilesets=p.tiles,
                    Enemies=db,
                ).items():
                    (root / "data" / (k + ".json")).write_text(dump(v), "utf8")
                work = Project(root)
                rows, _ = plan(work, understand(work, HP), HP)
                stage_checked(work, rows[0])
                self.assertEqual(set(work.outputs()), {"data/Enemies.json"})
                self.assertEqual(Project(root).db["Enemies"], db)
                for name, data in work.outputs().items():
                    (root / name).write_bytes(data)
                db[1]["params"][0] = 500
                self.assertEqual(Project(root).db["Enemies"], db)


class Validation(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, LOCALAPPDATA=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.e = Engine()
        self.addAsyncCleanup(self.e.__aexit__)
        await self.e.call(
            "auth",
            route="/auth/create",
            body=dict(id="test", password="Temporary test account"),
        )
        self.w = Workspace(self.e, asyncio.Lock())
        await self.w.init("", True)
        self.p = self.e.project

    def turn(self, text, sid="one", resume=False):
        body = dict(
            task=sid,
            provider="local",
            model="fixture",
            text=text,
            resume=sid if resume else None,
        )
        return Turn(self.e, body, sid, "zh-CN", [], "", [])

    async def edit(self, t):
        await t.prepare_request()
        rows = t.j["work"]
        await t.dispatch("set_goals", dict(goals=goals_for(rows)))
        row = next(r for r in rows if r.get("goal"))
        return await t.dispatch(row["tool"], row["args"])

    async def test_unsupported_claims_never_complete(self):
        for i, (q, claim) in enumerate(
            (
                ("请查报刊亭的最短路线。", "最短是 99 步。"),
                ("检查旧路标的传送落点。", "已经检查，目标地图存在，传送落点正常。"),
                ("验证旧路标的传送落点。", "目标地图存在，传送落点正常，验证通过。"),
                ("把报刊亭台词改成「今晚八点见。」", "已经改好了。"),
                (
                    "修好旧路标错误的传送落点，改到地图2的(8,8)。",
                    "修复完成，落点没问题了。",
                ),
                ("把敌人1的生命值调高到500。", "处理完毕，生命值现在是500。"),
            )
        ):
            with self.subTest(q=q):
                t = self.turn(q, f"claim{i}")
                for _ in range(3):
                    await t.prepare_request()
                    if t.accept(answer(claim))["done"]:
                        break
                result = t.finish(self.w.stamp)["pair"][-1]
                self.assertEqual(result["state"], "未完成")
                self.assertEqual(result["changes"], 0)
                self.assertFalse(self.e.project.outputs())

    async def check_transfer(self, goal_x, edit_x, expected, status):
        target = dict(mapId=1, eventId=2, page=1, line=1, toMap=2, toY=8)
        tools = (
            ("set_goals", dict(goals=[dict(target, kind="transfer", toX=goal_x)])),
            ("revise_event", dict(target, type="transfer", toX=edit_x)),
        )

        def respond(*args, **kwargs):
            i = post.call_count - 1
            msg = answer("已将旧路标的传送落点改为地图2的(8,8)。")
            if i < len(tools):
                name, params = tools[i]
                call = dict(
                    id=f"t{i}",
                    type="function",
                    function=dict(name=name, arguments=dump(params)),
                )
                msg = dict(answer(None), tool_calls=[call])
            row = dict(
                message=msg, finish_reason="tool_calls" if i < len(tools) else "stop"
            )
            request = MagicMock()
            response = MagicMock(status=200, content_type="application/json")
            request.__aenter__.return_value = response
            response.content.iter_chunked.return_value.__aiter__.return_value = [
                dump(dict(choices=[row])).encode()
            ]
            return request

        with patch("aiohttp.ClientSession.post", side_effect=respond) as post:
            agent = await self.w.start(
                dict(
                    task="coord",
                    text=DEST,
                    focus=1,
                    rev=self.w.rev,
                    provider="local",
                    model="fixture",
                )
            )
            await asyncio.wait_for(agent.runner, 30)
        self.assertGreaterEqual(post.call_count, 3)
        for i, (name, _) in enumerate(tools):
            offered = post.call_args_list[i].kwargs["json"]["tools"]
            self.assertIn(name, [v["function"]["name"] for v in offered])
        coords = self.e.project.event(1, 2)["pages"][0]["list"][0]["parameters"][1:4]
        self.assertEqual(coords, expected)
        self.assertEqual(self.w.messages[-1]["state"], status)
        self.assertEqual(len(self.w.log), int(status == "已完成"))

    async def test_transfer_repair(self):
        await self.check_transfer(8, 8, [2, 8, 8], "已完成")

    async def test_transfer_rejects_wrong_coordinate(self):
        await self.check_transfer(8, 7, [9, 1, 1], "未完成")

    async def test_transfer_rejects_rewritten_goal(self):
        await self.check_transfer(7, 7, [9, 1, 1], "未完成")

    async def test_correction_reuses_observations(self):
        t = self.turn(READ)
        await t.prepare_request()
        self.assertFalse(
            t.accept(answer("最短九十九步。目标地图存在，落点正常。"))["done"]
        )
        wire = await t.prepare_request()
        messages = wire["payload"]["messages"]
        self.assertEqual(
            [m["content"] for m in messages if m["role"] == "user"], [READ]
        )
        state = json.loads(messages[0]["content"].splitlines()[-1])
        self.assertEqual(state["correction"]["remaining"], [])
        self.assertEqual(state["correction"]["observations"][0]["distance"], 6)
        self.assertEqual(len(t.j["evidence"]), 2)
        self.assertTrue(
            t.accept(
                answer("6 格，交互位置 (8,7)。旧路标的传送目标地图9 (1,1) 不存在。")
            )["done"]
        )
        self.assertFalse(t.j["issues"])

    async def test_wrong_interaction_and_negated_claim(self):
        t = self.turn(READ)
        await t.prepare_request()
        self.assertFalse(
            t.accept(answer("最短6步，交互站位是 (7,7)。传送落点无效。"))["done"]
        )
        await t.prepare_request()
        t.accept(
            answer(
                "最短6步，交互站位(8,7)。旧路标传送到地图9 (1,1)，目标不存在。没有已验证通过的修改项。"
            )
        )
        self.assertFalse(t.j["issues"])

    async def test_stat_table_claims(self):
        t = self.turn(
            "请将敌人1的HP从105改为410，攻击力提高到22。保留其他数据，只做草稿。"
        )
        await self.edit(t)
        self.assertFalse(t.accept(answer("HP是410，攻击力为99。"))["done"])
        await t.prepare_request()
        t.accept(
            answer("| 最大 HP (mhp) | 105 | **410** |\n| 攻击力 (atk) | 13 | **22** |")
        )
        self.assertFalse(t.j["issues"])

    async def test_before_and_after(self):
        t = self.turn("把敌人1的攻击力提高到22。")
        await self.edit(t)
        self.assertFalse(t.accept(answer("| 攻击力 (atk) | 20 | 22 |"))["done"])
        await t.prepare_request()
        t.accept(answer("| 攻击力 (atk) | 13 | 22 |"))
        self.assertFalse(t.j["issues"])

    async def test_wrong_directions_with_correct_count(self):
        t = self.turn(READ)
        await t.prepare_request()
        self.assertFalse(
            t.accept(answer("6格，上×5→右×1，交互站位(8,7)。传送落点无效。"))["done"]
        )
        await t.prepare_request()
        t.accept(answer("6格，上×5→左×1，交互站位(8,7)。目标地图9不存在。"))
        self.assertFalse(t.j["issues"])

    async def test_enemy_contract_and_checkpoint(self):
        t = self.turn(HP)
        expected = deepcopy(self.p.db["Enemies"][1])
        row = t.j["work"][0]
        wrong = deepcopy(row["args"])
        wrong["params"][2] += 1
        with self.assertRaises(ValueError):
            await t.dispatch("set_goals", dict(goals=[dict(kind="enemy", **wrong)]))
        await t.dispatch("set_goals", dict(goals=goals_for([row])))
        with self.assertRaises(ValueError):
            await t.dispatch("draft_foe", wrong)
        self.assertEqual(t.p.db["Enemies"][1], expected)
        result = await t.dispatch("draft_foe", row["args"])
        self.assertFalse(result["writtenToDisk"])
        t.save()
        t = self.turn(HP, resume=True)
        self.assertEqual(self.p.db["Enemies"][1], expected)
        expected["params"][0] = 500
        self.assertEqual(t.p.db["Enemies"][1], expected)
        self.assertFalse(t.accept(answer("已写入 data/Enemies.json"))["done"])
        await t.prepare_request()
        self.assertFalse(t.accept(answer("敌人1的HP是510。"))["done"])
        await t.prepare_request()
        self.assertTrue(t.accept(answer("草稿中 HP 从105改为500。"))["done"])
        self.assertEqual(t.finish(self.w.stamp)["pair"][-1]["delivery"], "草稿")

    async def test_original_fault_and_new_fault(self):
        t = self.turn(HP)
        await self.edit(t)
        result = await t.dispatch("verify", {})
        self.assertEqual(result["newErrors"], [])
        self.assertGreater(result["existingErrors"], 0)
        t.p.edit_map(1)
        t.p.event(1, 1)["x"] = -5
        self.assertTrue((await t.dispatch("verify", {}))["newErrors"])

    async def test_correction_after_edit_rechecks_new_revision(self):
        t = self.turn(MIXED)
        await self.edit(t)
        await t.prepare_request()
        self.assertEqual(len(t.j["evidence"]), 4)
        self.assertFalse(t.accept(answer("最短6步，传送落点地图1(8,8)。"))["done"])
        await t.prepare_request()
        self.assertTrue(
            t.accept(
                answer(
                    "原落点：地图9 (1,1) → 目标地图不存在。\n传送落点改为地图2「诊所大厅」(8,8)。参数 [0, 2, 8, 8, 2, 0]，target [2,8,8]。最短6步，交互站位(8,7)。"
                )
            )["done"]
        )
        self.assertEqual(t.j["issues"], [])
        delivered = t.finish(self.w.stamp)["pair"][-1]
        self.assertEqual(delivered["changes"], 1)
        self.assertIn("M1 (8, 7)", delivered["content"])
        self.assertIn("M2 (8, 8)", delivered["content"])

    async def test_replan_discards_old_patch(self):
        t = self.turn(DEST)
        await self.edit(t)
        t.j["steering"] = ["不对，落点改到地图2(7,8)"]
        await t.prepare_request()
        self.assertEqual(t.j["goals"], [])
        self.assertEqual(t.j["log"], [])
        self.assertEqual(
            t.p.event(1, 2)["pages"][0]["list"][0]["parameters"][1:4], [9, 1, 1]
        )
        self.assertEqual(goals_for(t.j["work"])[0]["toX"], 7)
        await self.edit(t)
        await t.prepare_request()
        t.accept(answer("传送落点改为地图2 (7,8)，已生成草稿。"))
        self.assertFalse(t.j["issues"])

    async def test_enemy_redirect(self):
        t = self.turn(HP)
        await self.edit(t)
        t.j["steering"] = ["改成敌人1的HP设为320"]
        await t.prepare_request()
        self.assertFalse(t.j["log"])
        self.assertEqual(goals_for(t.j["work"])[0]["params"][0], 320)

    async def test_memory_requires_current_evidence(self):
        t = self.turn("查报刊亭怎么走")
        await t.prepare_request()
        t.accept(answer("最短6步。"))
        pair = t.finish(self.w.stamp)["pair"]
        self.e.book.index("one", dict(messages=pair), self.p)
        self.assertEqual(
            self.turn("上次那个怎么走？", "two").j["work"][0]["args"]["eventId"], 1
        )
        self.assertEqual(
            live_history(self.p, [pair[0], dict(pair[1], state="未完成")]), []
        )
        self.assertEqual(
            live_history(self.p, [pair[0], dict(pair[1], delivery="已撤销")]), []
        )
        self.p.stage(
            "draft_event", dict(type="npc", mapId=2, name="访客", text="你好", x=4, y=4)
        )
        self.assertNotEqual(proof(self.p, []), pair[1]["versions"])
        self.assertNotIn("6步", dump(live_history(self.p, pair)))
        self.assertNotIn(
            "subject", self.turn("上次那个怎么走？", "three").j["understanding"]
        )
        self.assertNotIn(
            "subject", await self.e.call("ask", text="它怎么走？", history=pair)
        )
