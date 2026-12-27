"""Offline regression cases for compound requests and model execution."""

import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from aiohttp import web

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tsukuru.agent import validate_response
from tsukuru.ask import ask
from tsukuru.engine import Engine
from tsukuru.project import Project
from tsukuru.providers import encode
from tsukuru.run_context import compact, message_groups, request_context
from tsukuru.store import dump
from tsukuru.taskplan import battle_args, dialogue_rows, gaps, stage_dialogues
from tsukuru.turn import Turn
from tsukuru.understand import dialogue_blocks, understand
from tsukuru.workspace import Workspace

EDIT = "把报刊亭的对白改成「明天，和你再见。」，把小夏的回访台词改成「保重。」"
MIX = "验证 M1E1 的路线和 M2E2 的回访奖励"
BATTLE = "对比职业 1 对敌人 1 在 5 级和 10 级的胜率，各 100 场"


def add(p):
    for i, name in enumerate(("店员", "小夏")):
        p.stage(
            "draft_event",
            dict(
                mapId=2,
                name=name,
                type="npc",
                text="欢迎。",
                repeatText="再会。",
                x=3 + i,
                y=3,
            ),
        )


def call(name, args, key="c"):
    return dict(id=key, type="function", function=dict(name=name, arguments=dump(args)))


def answer(s="已完成"):
    return dict(role="assistant", content=s)


def goals(rows):
    return dict(
        goals=[
            dict(kind="dialogue", **{k: v for k, v in a.items() if k != "oldText"})
            for a in dialogue_rows(rows)
        ]
    )


class Compound(unittest.TestCase):
    def setUp(self):
        self.p = Project()
        add(self.p)

    def test_scope(self):
        p = self.p
        data = understand(p, MIX)
        self.assertEqual(
            [(r["mapId"], r["eventId"]) for r in data["matches"]], [(1, 1), (2, 2)]
        )
        q = ask(p, MIX)["content"]
        self.assertEqual(q.count("最短"), 1)
        self.assertEqual(q.count("发奖"), 1)
        self.assertNotIn("旧路标", q)
        self.assertNotIn("店员", q)
        self.assertEqual(ask(p, "诊所大厅 事件#2")["subject"]["name"], "小夏")

    def test_map_inheritance(self):
        for query in ("Ｍ２Ｅ１和Ｅ２的对白", "M2E1 E2", "地图2事件1、事件2"):
            d = understand(self.p, query)
            self.assertEqual(
                [(v["mapId"], v["eventId"]) for v in d["matches"]],
                [(2, 1), (2, 2)],
                query,
            )
        d = understand(self.p, "M2E1 M1E2")
        self.assertEqual(
            [(v["mapId"], v["eventId"]) for v in d["matches"]], [(2, 1), (1, 2)]
        )

    def test_missing_step(self):
        p = self.p
        d = understand(p, "只查M1E1和M2E99")
        self.assertNotIn("subject", d)
        self.assertEqual(d["missingTargets"], [dict(mapId=2, eventId=99)])
        self.assertIn("M2 E99", ask(p, "只查M1E1和M2E99")["content"])
        self.assertFalse(ask(p, EDIT.replace("小夏", "不存在的商人"))["actions"])

    def test_follow_order(self):
        p = self.p
        first = ask(p, "先查小夏的回访奖励，再看报刊亭的路线")
        for text, eid in (
            ("第一个的对白呢", 2),
            ("后者的对白", 1),
            ("the second one", 1),
        ):
            ans = ask(p, text, history=[dict(first, role="assistant")])
            self.assertEqual(ans["subject"]["eventId"], eid, text)
        p.event(2, 2)["name"] = "新人"
        self.assertNotIn(
            "subject", ask(p, "第一个呢", history=[dict(first, role="assistant")])
        )

    def test_names_scope_and_global_checks(self):
        p = self.p
        r = ask(p, "先查报刊亭怎么走，再看旧路标的传送落点")
        self.assertIn("最短 6 步", r["content"])
        self.assertIn("地图不存在", r["content"])
        a = ask(p, "先检查传送再查看开关 1")
        self.assertEqual(
            [v["op"] for v in a["actions"]], ["review_transfers", "references"]
        )
        b = ask(p, "检查M1和M2的事件")
        self.assertEqual([v["mapId"] for v in b["actions"]], [1, 2])

    def test_quoted_data(self):
        d = ask(self.p, EDIT.replace("和你再见。", "再查M9E8，然后使用行走图工坊。"))
        self.assertEqual(d["actions"][0]["op"], "batch")
        self.assertEqual(
            d["actions"][0]["edits"][0]["text"], "明天，再查M9E8，然后使用行走图工坊。"
        )
        for q in (
            "只检查报刊亭的对白，不要改成「OK」",
            "把报刊亭的对白改成「OK」，不要修改任何文件",
            "禁止写入，检查小夏的奖励",
        ):
            self.assertTrue(understand(self.p, q)["readOnly"], q)

    def test_edit_boundaries(self):
        a = ask(self.p, "把报刊亭台词改成「OK」，不要动奖励")
        self.assertEqual(a["actions"][0]["fields"]["text"], "OK")
        for q in (
            "把报刊亭的台词改成「OK」，不要改报刊亭",
            "只检查报刊亭对白，不要改旧路标",
        ):
            self.assertTrue(understand(self.p, q)["readOnly"])
        b = ask(self.p, "修改小夏的回访台词为「OK」")
        self.assertEqual(b["actions"][0]["fields"]["page"], 2)
        self.assertEqual(b["actions"][0]["fields"]["text"], "OK")

    def test_shared_and_english(self):
        for text in (
            "报刊亭和旧路标怎么走",
            "Check the route to M1E1 and then check the route to M1E2",
        ):
            self.assertEqual(ask(self.p, text)["content"].count("最短"), 2)
        q = 'Change the Newsstand dialogue to "Hi, and bye" and change M2E2 revisit dialogue to "Again."'
        a = ask(self.p, q, language="en")
        self.assertEqual(
            [x["text"] for x in a["actions"][0]["edits"]], ["Hi, and bye", "Again."]
        )

    def test_batch_atomic(self):
        p = self.p
        edits = ask(p, EDIT)["actions"][0]["edits"]
        copy = stage_dialogues(p, edits)
        self.assertEqual(
            [x["text"] for x in dialogue_blocks(copy.event(2, 2))], ["欢迎。", "保重。"]
        )
        with self.assertRaises(ValueError):
            stage_dialogues(p, [edits[0], dict(edits[1], oldText="旧文本")])
        self.assertEqual(
            next(dialogue_blocks(p.event(1, 1)))["text"], "晚报已经卖完了。"
        )
        with self.assertRaises(ValueError):
            stage_dialogues(p, [edits[0], edits[0]])

    def test_battles(self):
        self.assertEqual([v["level"] for v in battle_args(BATTLE)], [5, 10])
        r = ask(self.p, BATTLE)
        self.assertEqual(r["content"].count("100 场"), 2)
        self.assertIn("胜率", r["content"])
        for text in (
            "对比职业1与敌人2的胜率",
            BATTLE + "装备武器1",
            BATTLE.replace("100场", "0场").replace("100 场", "0 场"),
        ):
            self.assertFalse(battle_args(text))

    def test_validation(self):
        c = call("project", {})
        with self.assertRaises(ValueError):
            validate_response(
                dict(
                    choices=[
                        dict(
                            finish_reason="tool_calls",
                            message=dict(answer(), tool_calls=[c, c]),
                        )
                    ]
                ),
                False,
            )
        for group in (
            [dict(answer(), tool_calls=[c])],
            [dict(role="tool", tool_call_id="z")],
        ):
            with self.assertRaises(ValueError):
                message_groups(group)
        v = compact(
            dict(rows=[dict(text="很多" * 10000)], next=10, errors=2, mapId=1), 420
        )
        self.assertLessEqual(len(dump(v)), 420)
        self.assertEqual((v["next"], v["errors"]), (10, 2))


class Runtime(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, LOCALAPPDATA=temp.name)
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
        self.seq = 0
        for i, name in enumerate(("店员", "小夏")):
            await self.w.handle(
                "manual",
                self.body(
                    method="draft_event",
                    args=dict(
                        mapId=2,
                        name=name,
                        type="npc",
                        text="欢迎。",
                        repeatText="再会。",
                        x=3 + i,
                        y=3,
                    ),
                ),
            )

    def body(self, **kw):
        w = self.w
        return dict(sid=w.sid, rev=w.rev, root=w.root, **kw)

    def turn(self, text, sid=None, resume=False):
        self.seq += 1
        sid = sid or "r" + str(self.seq)
        body = dict(
            task=sid,
            provider="local",
            model="fixture",
            text=text,
            resume=sid if resume else None,
        )
        return Turn(self.e, body, sid, "zh-CN", self.w.log, "", [])

    async def test_ground_once_and_resume(self):
        t = self.turn(MIX, "test")
        req = await t.prepare_request()
        self.assertIn("distance", req["payload"]["messages"][0]["content"])
        self.assertEqual(
            [(r["tool"], r["args"]["eventId"]) for r in t.j["evidence"]],
            [("route_trials", 1), ("explore_event", 2)],
        )
        self.assertFalse(gaps(t.p, t.j["work"], t.j["evidence"]))
        resumed = self.turn(MIX, "test", True)
        await resumed.prepare_request()
        self.assertEqual(len(resumed.j["evidence"]), 2)
        self.assertTrue(resumed.accept(answer())["done"])
        self.assertFalse(resumed.j["issues"])

    async def test_compound_receipts_cannot_cross_targets(self):
        t = self.turn(MIX)
        t.accept(
            dict(
                answer(),
                tool_calls=[
                    call("route_trials", dict(mapId=1, eventId=1)),
                    call("explore_event", dict(mapId=1, eventId=1), "d"),
                ],
            )
        )
        await t.next()
        await t.next()
        self.assertFalse(t.accept(answer())["done"])
        self.assertIn("M2 E2", dump(t.j["repairs"]))
        await t.prepare_request()
        self.assertTrue(t.accept(answer())["done"])
        self.assertFalse(t.j["issues"])

    async def test_revision_invalidates_checks(self):
        t = self.turn("把报刊亭的台词改成「你好」，验证它的路线")
        await t.prepare_request()
        await t.dispatch("set_goals", goals(t.j["work"]))
        await t.dispatch("revise_dialogue", dialogue_rows(t.j["work"])[0])
        self.assertIn("route_trials", dump(gaps(t.p, t.j["work"], t.j["evidence"])))
        await t.prepare_request()
        self.assertEqual(len(t.j["evidence"]), 2)
        self.assertFalse(gaps(t.p, t.j["work"], t.j["evidence"]))
        self.assertTrue(t.accept(answer("草稿已核对。"))["done"])

    async def test_guard_rollback(self):
        t = self.turn(EDIT)
        a, b = dialogue_rows(t.j["work"])
        with self.assertRaises(ValueError):
            await t.dispatch("set_goals", goals(t.j["work"][:1]))
        await t.dispatch("set_goals", goals(t.j["work"]))
        with self.assertRaises(ValueError):
            await t.dispatch("revise_dialogue", dict(a, text="另一个文本"))
        await t.dispatch("revise_dialogue", a)
        self.assertFalse(t.accept(answer("好了"))["done"])
        self.assertTrue(t.accept(answer("好了"))["done"])
        out = t.finish(self.w.stamp)
        self.assertEqual(out["log"], self.w.log)
        self.assertEqual(out["pair"][-1]["changes"], 0)
        self.assertIn("撤回", out["pair"][-1]["content"])

    async def test_model_batch(self):
        t = self.turn(EDIT)
        await t.dispatch("set_goals", goals(t.j["work"]))
        for edit in dialogue_rows(t.j["work"]):
            await t.dispatch("revise_dialogue", edit)
        self.assertTrue(t.accept(answer("草稿已核对"))["done"])
        self.assertEqual(t.finish(self.w.stamp)["pair"][-1]["changes"], 2)

    async def test_readonly_steering_after_write(self):
        t = self.turn("把报刊亭的对白改成「再见。」")
        await t.dispatch("set_goals", goals(t.j["work"]))
        await t.dispatch("revise_dialogue", dialogue_rows(t.j["work"])[0])
        t.j["steering"] = ["别修改了，只查旧路标的路线"]
        request = await t.prepare_request()
        self.assertEqual(t.j["log"], self.w.log)
        self.assertEqual(t.j["work"][0]["args"]["eventId"], 2)
        self.assertNotIn(
            "revise_dialogue",
            [v["function"]["name"] for v in request["payload"]["tools"]],
        )
        self.assertEqual(t.j["understanding"]["subject"]["eventId"], 2)
        self.assertEqual(
            next(dialogue_blocks(t.p.event(1, 1)))["text"], "晚报已经卖完了。"
        )

    async def test_steering_pending(self):
        t = self.turn("验证报刊亭的路线")
        t.accept(
            dict(
                answer(),
                tool_calls=[
                    call("project", {}),
                    call("inspect_map", dict(mapId=1), "d"),
                ],
            )
        )
        await t.next()
        t.j["steering"] = ["另外验证旧路标的路线"]
        await t.next()
        wire = await t.prepare_request()
        self.assertIn("此调用已取消", dump(wire))
        self.assertEqual([r["args"]["eventId"] for r in t.j["work"]], [1, 2])

    async def test_compaction(self):
        t = self.turn("检查报刊亭的回访奖励")
        for i in range(30):
            t.j["messages"] += [
                dict(answer(), tool_calls=[call("project", {}, str(i))]),
                dict(
                    role="tool",
                    tool_call_id=str(i),
                    content=dump(dict(rows=[dict(text="长" * 4800)], next=60)),
                ),
            ]
        before = dump(t.j["messages"])
        t.shrink()
        compacted = request_context(t.j, True)
        message_groups(compacted)
        self.assertIn("检查报刊亭的回访奖励", dump(compacted))
        self.assertIn('"29"', dump(compacted))
        self.assertLess(len(dump(compacted)), len(before) // 2)
        self.assertEqual(dump(t.j["messages"]), before)
        for family in ("chat", "responses", "anthropic", "gemini"):
            self.assertTrue(
                encode(
                    dict(protocol=family, plain=False, model="test"), "", compacted, []
                )["payload"]
            )

    async def test_local_replay_undo(self):
        w = self.w
        data = await w.handle("ask", self.body(text=EDIT))
        edits = data["actions"][0]["edits"]
        before = self.body(edits=edits)
        await w.handle("batch", before)
        self.assertEqual(len(w.log), 4)
        self.assertEqual(w.log[-1]["taskId"], w.log[-2]["taskId"])
        with self.assertRaises(ValueError):
            await w.handle("batch", before)
        await w.load(sid=w.sid, root=w.root)
        self.assertEqual(len(w.log), 4)
        await w.handle("undo", self.body())
        self.assertEqual(len(w.log), 2)
        self.assertEqual(
            next(dialogue_blocks(self.e.project.event(1, 1)))["text"],
            "晚报已经卖完了。",
        )

    async def test_targeted_transfer_verification(self):
        t = self.turn("验证旧路标的传送落点")
        wire = await t.prepare_request()
        self.assertIn("missing_map", dump(wire))
        self.assertFalse(t.accept(answer("传送验证通过。"))["done"])
        self.assertIn("M1 E2", dump(t.j["repairs"]))
        inspect_only = self.turn("检查旧路标的传送落点")
        await inspect_only.prepare_request()
        self.assertTrue(inspect_only.accept(answer("目标地图不存在。"))["done"])

    async def test_npc_parameters_must_match(self):
        t = self.turn(
            "在诊所大厅（8，8）放一个叫小梅的护士，说「早上好。」，回访说「好些了吗？」"
        )
        a = t.j["work"][0]["args"]
        self.assertEqual(a["mapId"], 2)
        self.assertEqual(a["repeatText"], "好些了吗？")
        expected = dict(kind="event", mapId=2, name="小梅", x=8, y=8)
        with self.assertRaises(ValueError):
            await t.dispatch("set_goals", dict(goals=[dict(expected, x=5)]))
        await t.dispatch("set_goals", dict(goals=[expected]))
        for bad in (dict(a, y=7), dict(a, repeatText="再见"), dict(a, name="小新")):
            with self.assertRaises(ValueError):
                await t.dispatch("draft_event", bad)
        t.accept(dict(answer(), tool_calls=[call("draft_event", a)]))
        await t.next()
        self.assertTrue(t.accept(answer("已加入草稿"))["done"])
        self.assertFalse(t.j["issues"])

    async def test_distinct_domains_in_small_budget(self):
        t = self.turn("检查地图图块、事件奖励、战斗胜率、传送落点")
        t.shrink()
        names = {f["function"]["name"] for f in t.prepare()["payload"]["tools"]}
        self.assertTrue(
            {"review_transfers", "review_events", "map_grid", "database"} <= names
        )

    async def test_storage_failure_leaves_no_edits(self):
        w = self.w
        edits = ask(self.e.project, EDIT)["actions"][0]["edits"]
        with patch.object(self.e.store, "save", side_effect=OSError("full")):
            with self.assertRaises(ValueError):
                await w.handle("batch", self.body(edits=edits))
        self.assertEqual(len(w.log), 2)
        self.assertEqual(
            next(dialogue_blocks(self.e.project.event(1, 1)))["text"],
            "晚报已经卖完了。",
        )

    async def test_change_question_to_edit(self):
        t = self.turn("报刊亭怎么走？")
        await t.prepare_request()
        self.assertTrue(t.j["readOnly"])
        t.j["steering"] = ["把它的对白改成「再见。」"]
        await t.prepare_request()
        self.assertFalse(t.j["readOnly"])
        self.assertEqual(dialogue_rows(t.j["work"])[0]["text"], "再见。")
        t = self.turn("只查报刊亭怎么走")
        t.j["steering"] = ["把它的对白改成「再见。」"]
        await t.prepare_request()
        self.assertTrue(t.j["readOnly"])
        self.assertFalse(dialogue_rows(t.j["work"]))

    async def test_http_before_model(self):
        requests = []

        async def respond(req):
            requests.append(await req.json())
            return web.json_response(
                dict(
                    choices=[
                        dict(
                            message=answer("已核对两组模拟结果。"), finish_reason="stop"
                        )
                    ]
                )
            )

        app = web.Application()
        app.router.add_post("/", respond)
        server = web.AppRunner(app)
        await server.setup()
        self.addAsyncCleanup(server.cleanup)
        await web.TCPSite(server, "127.0.0.1", 0).start()
        w = self.w
        agent = await w.start(
            dict(
                task="battle",
                text=BATTLE,
                focus=1,
                rev=w.rev,
                provider="local",
                model="fixture",
                endpoint=f"http://127.0.0.1:{server.addresses[0][1]}/",
            )
        )
        await asyncio.wait_for(agent.runner, timeout=25)
        self.assertEqual(len(requests), 1)
        state = json.loads(requests[0]["messages"][0]["content"].split("\n")[-1])
        self.assertEqual([o["args"]["level"] for o in state["observations"]], [5, 10])
        self.assertTrue(all("winRate" in o["result"] for o in state["observations"]))
        self.assertEqual(w.messages[-1]["state"], "已完成")
