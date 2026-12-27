"""Task lifecycle in a real temporary local account."""

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tsukuru.engine import Engine
from tsukuru.project import Project
from tsukuru.store import dump
from tsukuru.workspace import Workspace


class SessionTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        context = patch.dict(os.environ, LOCALAPPDATA=temp.name)
        context.start()
        self.addCleanup(context.stop)
        self.e = Engine()
        self.addAsyncCleanup(self.e.__aexit__)
        self.password = "test local password"
        await self.e.call(
            "auth", route="/auth/create", body=dict(id="local", password=self.password)
        )
        self.ws = Workspace(self.e, asyncio.Lock())
        self.root = Path(temp.name) / "game"
        (self.root / "data").mkdir(parents=True)
        (self.root / "Game.rpgproject").write_text("RPGMV 1.6.1")
        p = Project()
        for name, data in dict(
            Map002=p.map(2),
            System=dict(p.system, startMapId=2, startX=1, startY=1),
            MapInfos=[None, None, {"name": "门厅"}],
            Tilesets=p.tiles,
        ).items():
            (self.root / "data" / (name + ".json")).write_text(dump(data), "utf8")
        await self.ws.init(str(self.root), False)
        self.target = dict(kind="event", mapId=2, x=4, y=4, name="售票员")

    async def start(self, **args):
        plan = (await self.ws.snapshot())["production"]
        body = dict(
            task="test",
            text="添加售票员",
            provider="local",
            model="test",
            continueStage=bool(plan["goal"]),
            planRevision=plan["revision"],
            **args,
        )
        await self.e.call(
            "start",
            body=body,
            history=[],
            log=self.ws.log,
            sid=self.ws.sid,
            memory="",
            language="zh-CN",
        )

    async def steps(self, *calls):
        msg = dict(
            role="assistant",
            content=None,
            tool_calls=[
                dict(
                    id=str(i),
                    type="function",
                    function=dict(name=name, arguments=dump(args)),
                )
                for i, (name, args) in enumerate(calls)
            ],
        )
        await self.e.call("accept", message=msg)
        for _ in calls:
            await self.e.call("next")

    async def test_plan_draft_apply_reopen_and_external_change(self):
        w = self.ws
        await w.handle(
            "production",
            dict(
                sid=w.sid,
                rev=w.rev,
                root=w.root,
                operation="create",
                revision="",
                objective="车站",
                stages=[
                    dict(
                        title="地图 2 售票员",
                        requires=["draft_event", "review_events"],
                        checks=[self.target],
                    )
                ],
            ),
        )
        await self.start()
        await self.steps(
            (
                "draft_event",
                dict(type="npc", mapId=2, name="售票员", text="欢迎", x=4, y=4),
            ),
            ("review_events", {"mapId": 2}),
        )
        await self.e.call("accept", message=dict(role="assistant", content="已完成"))
        outcome = await self.e.call("finish", stamp=w.stamp)
        self.assertEqual(
            outcome["pair"][-1]["state"], "已完成", outcome["pair"][-1]["content"]
        )
        await w.complete(outcome, False)
        await self.e.call("end")
        self.assertEqual(
            (await w.snapshot())["production"]["stages"][0]["state"], "draft"
        )
        self.assertEqual(Project(w.root).map(2)["events"], [None])
        await w.handle(
            "apply", dict(sid=w.sid, rev=w.rev, intent="save-reviewed-draft")
        )
        await w.load(root=w.root)
        self.assertEqual((await w.snapshot())["production"]["done"], 1)
        m = Project(w.root).map(2)
        m["events"][1]["name"] = "已拆除"
        (self.root / "data/Map002.json").write_text(dump(m), "utf8")
        await w.load(root=w.root)
        s = (await w.snapshot())["production"]["stages"][0]
        self.assertEqual(s["state"], "changed")
        self.assertIn("data/Map002.json", s["changed"])

    async def test_undeclared_edit(self):
        await self.start()
        await self.steps(
            (
                "draft_event",
                dict(type="npc", mapId=2, name="售票员", text="欢迎", x=4, y=4),
            )
        )
        self.assertFalse(self.e.turn.p.edits)
        self.assertIn("draft_event", self.e.turn.j["failures"])

    async def test_resume_with_goals(self):
        await self.start()
        await self.steps(
            ("set_goals", dict(goals=[self.target])),
            (
                "draft_event",
                dict(type="npc", mapId=2, name="售票员", text="欢迎", x=4, y=4),
            ),
        )
        await self.e.call("end")
        await self.start(resume="test")
        self.assertEqual(len(self.e.turn.p.edits), 1)
        state = await self.e.call(
            "accept", message=dict(role="assistant", content="草稿待确认")
        )
        self.assertTrue(state["done"])
        self.assertEqual(self.e.turn.j["issues"], [])

    async def test_forged_answer_without_stage(self):
        await self.start()
        self.e.turn.j["text"] = "验收地图 2 的事件"
        for _ in range(3):
            state = await self.e.call(
                "accept", message=dict(role="assistant", content="全部通过")
            )
            if state["done"]:
                break
        self.assertTrue(self.e.turn.j["issues"])
        self.assertEqual(self.e.turn.pair()[1]["state"], "未完成")

    async def door(self):
        path = self.root / "data/Map001.json"
        path.write_text(dump(Project().map(1)), "utf8")
        await self.ws.load(root=str(self.root))
        return dict(
            sid=self.ws.sid,
            rev=self.ws.rev,
            mapId=1,
            eventId=2,
            page=1,
            line=1,
            toMap=2,
            toX=8,
            toY=8,
        )

    async def test_manual_transfer_restore_undo_and_apply(self):
        w = self.ws
        request = await self.door()
        path = self.root / "data/Map001.json"
        original = path.read_bytes()
        await w.handle("retarget", request)
        self.assertEqual(path.read_bytes(), original)
        self.assertIn("M2 (8, 8)", w.info["pending"][0]["summary"])
        self.assertNotEqual(w.rev, request["rev"])
        with self.assertRaises(ValueError):
            await w.handle("retarget", request)
        await w.load(sid=request["sid"])
        self.assertEqual(len(w.log), 1)
        await w.handle("retarget", dict(request, rev=w.rev, toX=7))
        await w.handle("undo", dict(sid=w.sid, rev=w.rev))
        self.assertEqual(len(w.log), 1)
        self.assertEqual(path.read_bytes(), original)
        self.assertIn("Map001", await w.handle("diff", dict(sid=w.sid, rev=w.rev)))
        with self.assertRaises(ValueError):
            await w.handle("apply", dict(sid=w.sid, rev=w.rev))
        await w.handle(
            "apply", dict(sid=w.sid, rev=w.rev, intent="save-reviewed-draft")
        )
        self.assertFalse(w.log)
        saved = Project(self.root).event(1, 2)["pages"][0]["list"][0]
        self.assertEqual(saved["parameters"], [0, 2, 8, 8, 2, 0])
        folder = w.messages[-1]["folder"]
        self.assertEqual(
            self.e.store.read(folder + "/before/data/Map001.json"), original
        )

    async def test_manual_transfer_conflict_keeps_original_session(self):
        w = self.ws
        request = await self.door()
        await w.handle("retarget", request)
        path = self.root / "data/Map002.json"
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaises(ValueError):
            await w.handle("retarget", dict(request, rev=w.rev, toX=7))
        await w.load(sid=request["sid"])
        self.assertNotEqual(w.sid, request["sid"])
        self.assertFalse(w.log)
        self.assertIn("Map001.json", w.messages[-1]["content"])
        self.assertEqual(len(self.e.store.get(request["sid"])["log"]), 1)

    async def test_invalid_or_unrecorded_draft_is_discarded(self):
        w = self.ws
        request = await self.door()
        for change in (dict(toX=-1), dict(toMap=9), dict(eventId=1), dict(toX=True)):
            with self.assertRaises(ValueError):
                await w.handle("retarget", dict(request, **change))
        with patch.object(self.e.store, "save", side_effect=OSError("full")):
            with self.assertRaises(ValueError):
                await w.handle("retarget", request)
        self.assertFalse(self.e.project.edits)
        self.assertFalse(w.log)
        self.assertEqual(self.e.project.rev, request["rev"])
        w.paused[w.sid] = {}
        with self.assertRaises(ValueError):
            await w.handle("retarget", request)

    async def test_project_transfer_verification_requires_project_report(self):
        await self.start()
        self.e.turn.j["text"] = "验收全工程传送"
        await self.steps(("review_events", {"mapId": 2}))
        await self.e.call("accept", message=dict(role="assistant", content="已检查"))
        self.assertIn("review_transfers", self.e.turn.j["repairs"][0][0])
        await self.steps(("review_transfers", {}))
        await self.e.call("accept", message=dict(role="assistant", content="已检查"))
        self.assertEqual(self.e.turn.j["issues"], [])
        self.assertEqual(self.e.turn.j["answer"], "已检查")

    async def test_npc_dialogue_apply_and_restore(self):
        w = self.ws
        path = self.root / "data/Map002.json"
        original = path.read_bytes()
        args = dict(
            mapId=2,
            name="小夏",
            x=8,
            y=8,
            text="早。",
            repeatText="今天好吗？",
            type="npc",
        )
        await w.handle(
            "manual", dict(sid=w.sid, rev=w.rev, method="draft_event", args=args)
        )
        change = dict(
            mapId=2, eventId=1, page=1, line=1, oldText="早。", text="你好。\n早上好。"
        )
        await w.handle(
            "manual", dict(sid=w.sid, rev=w.rev, method="revise_dialogue", args=change)
        )
        self.assertEqual(original, path.read_bytes())
        await w.load(sid=w.sid)
        self.assertEqual(len(w.log), 2)
        report = await w.handle("ask", dict(sid=w.sid, rev=w.rev, text="小夏的台词"))
        self.assertIn("你好。\n早上好。", report["content"])
        self.assertIn("今天好吗？", report["content"])
        await w.handle(
            "apply", dict(sid=w.sid, rev=w.rev, intent="save-reviewed-draft")
        )
        saved = Project(self.root).event(2, 1)["pages"]
        self.assertEqual(saved[0]["list"][2]["parameters"], ["早上好。"])
        self.assertTrue(saved[1]["conditions"]["selfSwitchValid"])
        self.assertEqual(
            self.e.store.read(w.messages[-1]["folder"] + "/before/data/Map002.json"),
            original,
        )
