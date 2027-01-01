"""Project-grounded local requests, model routing and acceptance."""

import asyncio
import os
import subprocess
import json
from aiohttp import web
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tsukuru.ask import ask
from tsukuru.catalog import registry, tool
from tsukuru.engine import Engine
from tsukuru.orchestration import loop_kind, observe, shortlist, select_names
from tsukuru.project import Project
from tsukuru.review import goal_met
from tsukuru.store import dump
from tsukuru.understand import dialogue_blocks, event_ref, understand, valid_ref
from tsukuru.workspace import Workspace


class Understanding(unittest.TestCase):
    def setUp(self):
        self.p = Project()

    def test_followup_and_explicit_override(self):
        p = self.p
        a = ask(p, "报刊亭怎么走？顺便查下台词")
        self.assertIn("最短 6 步", a["content"])
        self.assertIn("晚报已经卖完了。", a["content"])
        history = [dict(role="assistant", **a)]
        b = ask(p, "那它回访会重复发奖励吗", history=history)
        self.assertIn("第 3 次", b["content"])
        c = ask(p, "旧路标呢？", history=history)
        self.assertEqual(c["subject"]["eventId"], 2)
        self.assertIn("地图不存在", c["content"])
        d = ask(p, "当前选中的事件怎么走", history=history, selected=c["subject"])
        self.assertEqual(d["subject"], c["subject"])
        self.assertEqual(p.edits, [])

    def test_resolution(self):
        for q in (
            "M００１Ｅ００１",
            "地图1 事件#1",
            "找「晚报已经」",
            "谁说「晚报」",
            "How to reach the Newsstand?",
            "报摊在哪",
        ):
            with self.subTest(q=q):
                report = ask(self.p, q, aliases=[["报摊", "报刊亭"]])
                self.assertEqual(report["subject"]["eventId"], 1)
        self.assertIn(
            "6 steps",
            tool(
                self.p, "ask_project", dict(query="get to the newsstand", language="en")
            )["content"],
        )

    def test_bad_refs_do_not_guess(self):
        p = self.p
        ref = event_ref(p, 1, p.event(1, 1))
        for text in ("M999E1", "事件 999", "地图 2 事件1", "报刊"):
            self.assertNotIn("subject", ask(p, text, selected=ref))
        for bad in (
            None,
            [],
            dict(mapId=[]),
            dict(mapId=True, eventId=1, name="报刊亭"),
            dict(ref, name="旧路标"),
        ):
            self.assertFalse(valid_ref(p, bad))
        with self.assertRaises(ValueError):
            ask(p, "他在哪", choice=dict(ref, name="旧名字"))

    def test_ambiguous_and_multiple(self):
        p = self.p
        a = ask(p, "报刊亭和旧路标怎么走")
        self.assertIn("M001 E001", a["content"])
        self.assertIn("M001 E002", a["content"])
        p.stage(
            "draft_event",
            dict(mapId=2, name="报刊亭", text="这是分店。", x=3, y=3, type="npc"),
        )
        b = ask(p, "把报刊亭的台词改为「欢迎。」")
        self.assertEqual([v["op"] for v in b["actions"]], ["choose", "choose"])
        c = ask(p, "报刊亭", choice=b["actions"][-1]["ref"])
        self.assertIn("这是分店", c["content"])
        self.assertEqual(ask(p, "诊所大厅的报刊亭")["subject"]["mapId"], 2)

    def test_replacement_is_data(self):
        a = ask(self.p, "把报刊亭台词改成「只读：旧路标 M2 E5」")
        self.assertEqual(a["subject"]["eventId"], 1)
        self.assertFalse(a["readOnly"])
        self.assertEqual(a["actions"][0]["fields"]["text"], "只读：旧路标 M2 E5")
        b = ask(self.p, "只检查报刊亭台词，不要改成「旧路标」")
        self.assertFalse({"edit", "new"} & {m["op"] for m in b["actions"]})
        for q in (
            "Don't modify the newsstand",
            "只看一下",
            "禁止写入",
            "read-only",
            "no edits",
        ):
            self.assertTrue(understand(self.p, q)["readOnly"], q)

    def test_new_npc(self):
        a = ask(
            self.p,
            "在诊所大厅（8，8）放一个叫小夏的护士，说「早上好。」，回访说「好些了吗？」",
        )
        new = a["actions"][0]
        self.assertEqual(new["mapId"], 2)
        self.assertEqual(
            new["fields"],
            dict(x=8, y=8, name="小夏", text="早上好。", repeatText="好些了吗？"),
        )
        self.assertFalse(self.p.edits)
        self.assertNotIn(
            "new", [v["op"] for v in ask(self.p, "只检查是否需要添加角色")["actions"]]
        )

    def test_dialogue_replacement(self):
        p = self.p
        old = p.event(1, 1)["pages"][0]["list"][0].copy()
        a = dict(
            mapId=1,
            eventId=1,
            page=1,
            line=1,
            oldText="晚报已经卖完了。",
            text="第一行。\n第二行。",
        )
        p.stage("revise_dialogue", a)
        self.assertEqual(old, p.event(1, 1)["pages"][0]["list"][0])
        self.assertTrue(goal_met(p, dict(a, kind="dialogue")))
        self.assertEqual(next(dialogue_blocks(p.event(1, 1)))["text"], a["text"])
        with self.assertRaises(ValueError):
            p.stage("revise_dialogue", a)
        with self.assertRaises(ValueError):
            p.stage("revise_dialogue", dict(a, oldText=a["text"], text="1\n2\n3\n4\n5"))
        p.stage("revise_dialogue", dict(a, line=2, oldText="第一行。", text="改。"))
        self.assertTrue(goal_met(p, dict(a, kind="dialogue", line=2, text="改。")))

    def test_controls(self):
        p = self.p
        old = r"\C[1]金币：\V[2]"
        p.stage(
            "draft_event", dict(mapId=2, name="店员", text=old, x=3, y=3, type="npc")
        )
        a = dict(mapId=2, eventId=1, page=1, line=1, oldText=old, text="金币为零")
        with self.assertRaisesRegex(ValueError, "控制符"):
            p.stage("revise_dialogue", a)
        p.stage("revise_dialogue", dict(a, text=old + " 枚"))

    def test_mcp_query(self):
        server = Path(__file__).resolve().parents[1] / "server.py"
        messages = [
            dict(jsonrpc="2.0", id=1, method="tools/list"),
            dict(
                jsonrpc="2.0",
                id=2,
                method="tools/call",
                params=dict(name="ask_project", arguments=dict(query="报刊亭怎么走")),
            ),
        ]
        out = subprocess.run(
            [sys.executable, "-X", "utf8", str(server), "--demo", "--mcp"],
            input="".join(dump(m) + "\n" for m in messages),
            capture_output=True,
            check=True,
            encoding="utf8",
            timeout=30,
        )
        tools, answer = [json.loads(v)["result"] for v in out.stdout.splitlines()]
        names = [t["name"] for t in tools["tools"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertIn("ask_project", names)
        self.assertIn("最短 6 步", answer["content"][0]["text"])

    def test_more_queries(self):
        p = self.p
        self.assertEqual(ask(p, "开关 1 在哪用？")["actions"][0]["kind"], "switch")
        self.assertIn("地图 9", ask(p, "检查工程")["content"])
        self.assertIn("旧路标", ask(p, "检查传送")["content"])
        self.assertEqual(ask(p, "模拟胜率")["actions"][0]["op"], "battle")
        self.assertEqual(ask(p, "计划")["actions"][0]["op"], "plan")

    def test_shortlist(self):
        defs = registry(self.p, True)
        j = dict(
            assignment={"requires": ["music_audit"]},
            selected=["database"],
            understanding=understand(self.p, "只检查报刊亭的路线"),
        )
        j["readOnly"] = True
        names = {v["name"] for v in shortlist(defs, j, True)}
        self.assertTrue(
            {"music_audit", "database", "route_trials", "select_tools"} <= names
        )
        self.assertNotIn("draft_event", names)
        self.assertEqual(
            select_names(["project", "project", "audit"], defs, 1), ["project"]
        )
        with self.assertRaises(ValueError):
            select_names(["bad_name"], defs)

    def test_repetition(self):
        calls = [dict(reply=i, action=i % 2, result=(i % 2) * 4) for i in range(6)]
        self.assertEqual(loop_kind(calls), "alternating")
        calls[-1]["result"] = 12
        self.assertIsNone(loop_kind(calls))
        self.assertIsNone(loop_kind([calls[0]] * 3))
        j = {"messages": []}
        for i in range(9):
            j["reply"] = i
            self.assertIsNone(observe(j, "test", {}, dict(progress=i)))
        for i in range(3):
            j["reply"] = i + 10
            observe(j, "test", {"b": 1, "a": 2} if i == 1 else {"a": 2, "b": 1}, {})
        self.assertEqual(j["loopWarnings"], 1)
        self.assertNotIn("answer", j)


class AgentTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        ctx = patch.dict(os.environ, LOCALAPPDATA=temp.name)
        ctx.start()
        self.addCleanup(ctx.stop)
        self.e = Engine()
        self.addAsyncCleanup(self.e.__aexit__)
        await self.e.call(
            "auth",
            route="/auth/create",
            body=dict(id="test", password="Temporary test account"),
        )
        self.w = Workspace(self.e, asyncio.Lock())
        await self.w.init("", True)

    async def start(self, text, *, sid=None):
        await self.e.call(
            "start",
            body=dict(text=text, task="test", provider="local", model="fixture"),
            history=[],
            log=[],
            sid=sid or self.w.sid,
            memory="",
            language="zh-CN",
        )
        return self.e.turn

    async def step(self, t, name, /, **args):
        t.prepare()
        call = dict(
            id=f"t{t.round}",
            type="function",
            function=dict(name=name, arguments=dump(args)),
        )
        t.accept(dict(role="assistant", content=None, tool_calls=[call]))
        return await t.next()

    async def test_request_tool_limit(self):
        questions = (
            "报刊亭怎么走？",
            "验证报刊亭的路线和回访奖励",
            "查一下全工程传送",
            "对比职业 1 和敌人 1 的胜率",
            "把报刊亭的台词改成「晚些再来。」",
        )
        for i, question in enumerate(questions):
            with self.subTest(question=question):
                t = await self.start(question, sid=f"{self.w.sid}-{i}")
                try:
                    self.assertLess(len(t.prepare()["payload"]["tools"]), 40)
                finally:
                    await self.e.call("end")

    async def test_read_only_rejects_draft(self):
        t = await self.start("只检查门厅，别改工程。")
        await self.step(
            t, "set_goals", goals=[dict(kind="event", mapId=2, name="售票员", x=8, y=8)]
        )
        await self.step(
            t, "draft_event", type="npc", mapId=2, name="售票员", text="欢迎", x=8, y=8
        )
        self.assertEqual(t.p.edits, [])

    async def test_repeated_project_reads_stop(self):
        t = await self.start("查看工程信息")
        for _ in range(6):
            if (await self.step(t, "project"))["done"]:
                break
        self.assertTrue(t.state()["done"])

    async def test_route_requires_requested_event(self):
        for eid in (2, 1):
            with self.subTest(eventId=eid):
                t = await self.start("验证报刊亭的路线", sid=f"{self.w.sid}-{eid}")
                try:
                    await self.step(t, "route_trials", mapId=1, eventId=eid)
                    for _ in range(3):
                        t.prepare()
                        if t.accept(dict(role="assistant", content="路线通过"))["done"]:
                            break
                    self.assertEqual(not t.j["issues"], eid == 1)
                finally:
                    await self.e.call("end")

    async def test_clarify(self):
        self.e.project.stage(
            "draft_event",
            dict(mapId=2, name="报刊亭", text="分店", x=3, y=3, type="npc"),
        )
        t = await self.start("改报刊亭的对白")
        with self.assertRaisesRegex(ValueError, "同名"):
            await t.dispatch(
                "revise_dialogue",
                dict(
                    mapId=1,
                    eventId=1,
                    page=1,
                    line=1,
                    oldText="晚报已经卖完了。",
                    text="已售罄",
                ),
            )
        t.accept(dict(role="assistant", content="[NEED_INPUT]选哪一家？"))
        m = t.pair()[-1]
        self.assertEqual(m["content"], "选哪一家？")
        self.assertEqual(len(m["actions"]), 2)

    async def test_wrong_target(self):
        t = await self.start("改报刊亭的对白")
        with self.assertRaisesRegex(ValueError, "指定事件"):
            await t.dispatch(
                "revise_dialogue",
                dict(mapId=1, eventId=2, page=1, line=1, oldText="原文", text="已售罄"),
            )

    async def test_tool_selection(self):
        t = await self.start("报刊亭怎么走？")
        a = await t.dispatch("ask_project", dict(query="它说什么"))
        self.assertIn("晚报", a["content"])
        await t.dispatch("select_tools", dict(names=["battle_trials", "battle_trials"]))
        self.assertEqual(t.j["selected"], ["battle_trials"])
        self.assertIn(
            "battle_trials",
            [v["function"]["name"] for v in t.prepare()["payload"]["tools"]],
        )
        t.j["steering"] = ["只查询，先不要修改。"]
        t.prepare()
        with self.assertRaises(ValueError):
            await t.dispatch("select_tools", dict(names=["draft_event"]))

    async def test_tasks(self):
        t = await self.start("对比两张地图")
        a = dict(content="检查钟楼街", status="in_progress")
        b = dict(content="检查诊所", status="pending")
        with self.assertRaises(ValueError):
            await t.dispatch("write_todos", dict(todos=[a, a]))
        with self.assertRaises(ValueError):
            await t.dispatch(
                "write_todos", dict(todos=[a, dict(b, status="in_progress")])
            )
        await t.dispatch("write_todos", dict(todos=[a, b]))
        self.assertFalse(t.accept(dict(role="assistant", content="好了"))["done"])
        await t.dispatch(
            "write_todos", dict(todos=[dict(x, status="completed") for x in (a, b)])
        )
        self.assertTrue(t.accept(dict(role="assistant", content="好了"))["done"])
        self.assertEqual(len(t.pair()[-1]["todos"]), 2)
        self.assertFalse(t.j["issues"])

    async def test_conflicting_todos(self):
        t = await self.start("按地图核对")
        args = dump(dict(todos=[dict(content="检查", status="pending")]))
        t.accept(
            dict(
                role="assistant",
                content=None,
                tool_calls=[
                    dict(
                        id=str(i),
                        type="function",
                        function=dict(name="write_todos", arguments=args),
                    )
                    for i in range(2)
                ],
            )
        )
        await t.next()
        await t.next()
        self.assertFalse(t.j["todos"])
        self.assertIn("write_todos", t.j["failures"])

    async def test_local_history_and_revision(self):
        w = self.w
        base = dict(rev=w.rev, sid=w.sid, root=w.root, locale="zh-CN")
        await w.handle("ask", dict(base, text="报刊亭在哪"))
        await w.load(sid=w.sid, root=w.root)
        base["rev"] = w.rev
        a = await w.handle("ask", dict(base, text="那它的台词呢"))
        self.assertIn("晚报", a["content"])
        method = "draft_event"
        npc = dict(
            mapId=2, name="售票员", x=8, y=8, text="欢迎", repeatText="再见", type="npc"
        )
        for args in (
            dict(npc, mapId=1, x=7, y=7),
            dict(npc, x=999),
            dict(npc, text=""),
        ):
            with self.assertRaises(ValueError):
                await w.handle("manual", dict(base, method=method, args=args))
        await w.handle("manual", dict(base, method=method, args=npc))
        self.assertEqual(len(self.e.project.event(2, 1)["pages"]), 2)
        with self.assertRaises(ValueError):
            await w.handle("manual", dict(base, method=method, args=dict(npc, x=5)))
        await w.handle("undo", dict(base, rev=w.rev))
        self.assertEqual(self.e.project.map(2)["events"], [None])

    async def test_dynamic_tool_roundtrip(self):
        requests = []

        async def respond(request):
            req = await request.json()
            requests.append(req)
            replies = [
                (
                    "write_todos",
                    dict(todos=[dict(content="核对报刊亭", status="in_progress")]),
                ),
                ("select_tools", dict(names=["review_story"])),
                ("review_story", {}),
                ("route_trials", dict(mapId=1, eventId=1)),
                (
                    "write_todos",
                    dict(todos=[dict(content="核对报刊亭", status="completed")]),
                ),
            ]
            if len(requests) <= len(replies):
                name, args = replies[len(requests) - 1]
                message = dict(
                    role="assistant",
                    content=None,
                    tool_calls=[
                        dict(
                            id=f"t{len(requests)}",
                            type="function",
                            function=dict(name=name, arguments=dump(args)),
                        )
                    ],
                )
            else:
                message = dict(role="assistant", content="报刊亭最短 6 步。")
            return web.json_response(
                dict(
                    choices=[
                        dict(
                            message=message,
                            finish_reason="tool_calls"
                            if message.get("tool_calls")
                            else "stop",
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
                task="regression",
                text="验证报刊亭的路线",
                focus=1,
                rev=w.rev,
                provider="local",
                model="fixture",
                endpoint=f"http://127.0.0.1:{server.addresses[0][1]}/",
            )
        )
        await asyncio.wait_for(agent.runner, timeout=25)
        self.assertEqual(len(requests), 6)
        tools = lambda i: {t["function"]["name"] for t in requests[i]["tools"]}
        self.assertNotIn("review_story", tools(0))
        self.assertIn("review_story", tools(2))
        last = w.messages[-1]
        self.assertEqual(last["state"], "已完成", last["content"])
        self.assertEqual(last["todos"][0]["status"], "completed")
        self.assertEqual([e["type"] for e in agent.events].count("todos"), 2)
