"""Offline round trips, selection boundaries and rollback for the optional workshop."""

import asyncio
import io
import json
import os
import sys
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tsukuru.ask import ask
from tsukuru.catalog import registry, tool, validate
from tsukuru.engine import Engine
from tsukuru.orchestration import FORGE_TOOLS, intents
from tsukuru.project import Project
from tsukuru.sprite_art import PRESETS, render
from tsukuru.sprite_forge import (
    export_pack,
    frame_size,
    grid_boxes,
    normalize,
    png,
    report,
    snapshot,
    source,
    split,
    stance,
)
from tsukuru.store import dump, sha
from tsukuru.turn import Turn
from tsukuru.workspace import Workspace


class SheetTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.sheet = render(PRESETS["courier"], 48, 48)

    def test_presets_and_non_square_frames(self):
        seen = set()
        for key in PRESETS:
            im = render(dict(preset=key), 48, 64)
            stats = report(im)
            self.assertEqual(stats["warnings"], [])
            self.assertEqual(stats["size"], [144, 256])
            self.assertEqual(stats["ground"], [64] * 12)
            self.assertFalse(any(im.getchannel("A").histogram()[1:-1]))
            seen.add(stats["sha256"])
        self.assertEqual(len(seen), 4)

    def test_optional_parameters(self):
        base = self.sheet.tobytes()
        for key, value in dict(
            style="bob",
            accessory="satchel",
            outfit="cloak",
            coat="#884422",
            skin="#ae793a",
            hair="#c43c5e",
            boots="#3c8dff",
            accent="#ffa733",
        ).items():
            self.assertNotEqual(render({key: value}, 48, 48).tobytes(), base, key)
        with self.assertRaises(ValueError):
            render(dict(hair="invalid"), 48, 48)

    def test_grid(self):
        cells = grid_boxes(1254, 23, 4, 4)
        self.assertEqual([r - l for l, t, r, b in cells[:4]], [314, 313, 314, 313])
        self.assertEqual(sum((r - l) * (b - t) for l, t, r, b in cells), 1254 * 23)
        with self.assertRaises(ValueError):
            grid_boxes(4, 3, 4, 3)

    def test_support_and_chroma(self):
        frames = []
        for i in range(12):
            f = Image.new("RGBA", (32, 32), "#ff00ff")
            f.paste((120, 71, 23, 255), (8 + i, 3 + i, 13 + i, 13 + i))
            frames.append(f)
        out = normalize(frames, 48, 48, True, "#ff00ff")
        self.assertEqual({stance(im) for im in split(out)}, {(24.0, 48)})
        self.assertIn("duplicate", report(out)["warnings"])
        self.assertEqual(out.getpixel((0, 0)), (0, 0, 0, 0))
        with self.assertRaises(ValueError):
            normalize([Image.new("RGBA", (24, 24))] * 12, 48, 48)

    def test_png_and_pack(self):
        p = self.root / "sheet.png"
        self.sheet.save(p)
        self.assertEqual(
            normalize(source(p), 48, 48, False).tobytes(), self.sheet.tobytes()
        )
        with ZipFile(io.BytesIO(export_pack(self.sheet, 125))) as pack:
            self.assertEqual(len(pack.namelist()), 13)
            pack.extractall(self.root)
        data = json.loads((self.root / "clips.json").read_bytes())
        self.assertEqual(data["clips"]["walk_up"]["frames"], [10, 11, 10, 9])
        self.assertEqual(data["clips"]["walk_down"]["duration_ms"], 125)
        self.assertEqual(
            normalize(source(self.root / "clips.json"), 48, 48, False).tobytes(),
            self.sheet.tobytes(),
        )

    def manifest(self):
        with ZipFile(io.BytesIO(export_pack(self.sheet))) as pack:
            pack.extractall(self.root)
        m = json.loads((self.root / "clips.json").read_bytes())
        m["schema"] = "generate2dsprite.animation_clips.v2"
        m["frame_size"] = [48, 48]
        m["frames"] = [
            dict(index=i, file=name, rgba_pixel_sha256=sha(im.tobytes()))
            for i, (name, im) in enumerate(zip(m["frames"], split(self.sheet)))
        ]
        for clip in m["clips"].values():
            clip["duration_ms"] = [150] * 4
        return m

    def read(self, m):
        path = self.root / "animation-clips.json"
        path.write_text(dump(m), "utf-8-sig")
        return source(path)

    def test_clips(self):
        spec = self.manifest()
        out = normalize(self.read(spec), 48, 48, False)
        self.assertEqual(out.tobytes(), self.sheet.tobytes())
        spec["frames"][0]["rgba_pixel_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "校验值"):
            self.read(spec)

    def test_invalid_clips(self):
        for change in (
            dict(file="../outside.png"),
            dict(file="C:/other.png"),
            dict(file="http://a.png"),
            dict(index=2),
        ):
            m = self.manifest()
            m["frames"][0].update(change)
            with self.assertRaises(ValueError):
                self.read(m)
        for bad in (
            dict(frame_size=[48, 22]),
            dict(anchor_px=[0, 999]),
            dict(clips={}),
        ):
            with self.assertRaises(ValueError):
                self.read(dict(self.manifest(), **bad))
        m = self.manifest()
        del m["clips"]["walk_up"]
        with self.assertRaisesRegex(ValueError, "walk_up"):
            self.read(m)

    def test_packed_atlas(self):
        self.sheet.save(self.root / "atlas.png")
        entries = []
        tags = []
        for row, name in enumerate(("down", "left", "right", "up")):
            for col in [1, 2, 1, 0]:
                entries.append(
                    dict(frame=dict(x=col * 48, y=row * 48, w=48, h=48), duration=125)
                )
            tags.append({"name": "walk_" + name, "from": 4 * row, "to": 4 * row + 3})
        data = dict(frames=entries, meta=dict(image="atlas.png", frameTags=tags))
        self.assertEqual(
            normalize(self.read(data), 48, 48, False).tobytes(), self.sheet.tobytes()
        )
        entries[0]["rotated"] = True
        with self.assertRaises(ValueError):
            self.read(data)
        entries[0]["rotated"] = False
        entries[0]["frame"]["x"] = 999
        with self.assertRaises(ValueError):
            self.read(data)

    def test_default_generator_and_draft_index(self):
        p = Project()
        a = dict(name="Original", hair="#334477", accent="#dd2244", coat="#468864")
        validate(registry(p)["draft_character"]["parameters"], a)
        p.stage("draft_character", a)
        self.assertEqual(p.sheets, ["$Original"])
        self.assertNotEqual(p.assets["img/characters/$Original.png"], png(self.sheet))
        result = tool(p, "draft_forge_character", dict(name="Courier"))
        self.assertEqual(result["sha256"], sha(png(self.sheet)))
        self.assertEqual(result["character"], "$Courier")
        self.assertEqual(
            tool(p, "sprite_report", dict(character="$Courier"))["frames"], 12
        )
        self.assertEqual(tool(p, "sprites", {})["count"], 2)
        self.assertEqual(p.fork().sheets, p.sheets)
        p.legacy = True
        self.assertNotIn("draft_forge_character", registry(p))
        self.assertNotIn("sprite_report", registry(p))

    def test_conflict_or_tampering(self):
        p = Project()
        for name in ("../bad", "a/b", "!", "", "x:temp", "$"):
            with self.assertRaises(ValueError):
                p.stage("draft_forge_character", dict(name=name))
        payload = snapshot("Courier", self.sheet)
        with self.assertRaises(ValueError):
            p.stage("import_sprite", dict(payload, digest="broken"))
        self.assertEqual(p.sheets, [])
        child = p.fork()
        child.stage("import_sprite", payload)
        self.assertEqual(p.sheets, [])
        with self.assertRaises(ValueError):
            child.stage("draft_forge_character", dict(name="courier"))

    def test_mcp_requires_explicit_enable(self):
        path = Path(__file__).resolve().parents[1] / "server.py"
        requests = [dict(jsonrpc="2.0", id=1, method="tools/list")]
        for i, (name, args) in enumerate(
            [
                ("draft_forge_character", dict(name="Scout", preset="ranger")),
                ("sprite_report", dict(character="$Scout")),
            ],
            2,
        ):
            requests.append(
                dict(
                    jsonrpc="2.0",
                    id=i,
                    method="tools/call",
                    params=dict(name=name, arguments=args),
                )
            )
        for opts in ([], ["--sprite-forge"]):
            data = subprocess.run(
                [sys.executable, "-X", "utf8", str(path), "--demo", "--mcp", *opts],
                input="".join(dump(m) + "\n" for m in requests),
                encoding="utf-8",
                capture_output=True,
                check=True,
                timeout=30,
            )
            tools, draft, info = [
                json.loads(row)["result"] for row in data.stdout.splitlines()
            ]
            names = {v["name"] for v in tools["tools"]}
            self.assertIn("draft_character", names)
            if opts:
                self.assertTrue(set(FORGE_TOOLS) <= names)
                self.assertEqual(
                    json.loads(draft["content"][0]["text"])["character"], "$Scout"
                )
                self.assertEqual(json.loads(info["content"][0]["text"])["frames"], 12)
            else:
                self.assertTrue(set(FORGE_TOOLS).isdisjoint(names))
                self.assertTrue(draft["isError"] and info["isError"])

    def test_opt_in(self):
        p = Project()
        for q in (
            "创建角色",
            "生成行走图",
            "不用行走图工坊，做个角色",
            "不要使用 Sprite Forge",
            "without sprite forge",
            "不需要精灵工坊",
            "只检查行走图工坊",
            "对白改成「Sprite Forge」",
        ):
            self.assertFalse(any(v["op"] == "forge" for v in ask(p, q)["actions"]), q)
        a = ask(p, "用行走图工坊制作蓝发黄围巾的信使，32×48")
        self.assertEqual(a["actions"][0]["op"], "forge")
        opts = a["actions"][0]["fields"]["forge"]
        self.assertEqual(
            opts,
            dict(
                preset="courier",
                hair="#375a86",
                accent="#f4b444",
                accessory="scarf",
                width=32,
                height=48,
            ),
        )
        self.assertIn("forge", intents("agent-sprite-forge"))
        self.assertFalse(p.edits)


class WorkflowTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ctx = patch.dict(os.environ, LOCALAPPDATA=tmp.name)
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
        self.root = Path(tmp.name) / "project"
        (self.root / "data").mkdir(parents=True)
        (self.root / "Game.rpgproject").write_text("RPGMV 1.6.1")
        demo = Project()
        for key, data in dict(
            Map002=demo.map(2),
            System=dict(demo.system, startMapId=2, startX=1, startY=1),
            MapInfos=[None, None, {"name": "诊所"}],
            Tilesets=demo.tiles,
        ).items():
            (self.root / f"data/{key}.json").write_text(dump(data), "utf8")
        await self.w.init(str(self.root), False)
        self.art = snapshot("Rin", render(PRESETS["mage"], 48, 48))
        self.npc = dict(
            mapId=2,
            type="npc",
            name="Rin",
            character="$Rin",
            characterIndex=0,
            x=8,
            y=8,
            text="你好",
            repeatText="再见",
        )

    async def manual(self, **options):
        w = self.w
        await w.handle(
            "manual",
            dict(
                sid=w.sid,
                rev=w.rev,
                method="draft_event",
                sprite=self.art,
                args=dict(self.npc, **options),
            ),
        )

    async def test_npc_transaction(self):
        w = self.w
        with self.assertRaises(ValueError):
            await self.manual(character="$Other")
        with self.assertRaises(ValueError):
            await self.manual(x=999)
        self.assertEqual(self.e.project.sheets, [])
        with patch.object(self.e.store, "save", side_effect=OSError("full")):
            with self.assertRaises(ValueError):
                await self.manual()
        self.assertFalse(w.log)
        self.assertFalse(self.e.project.assets)
        await self.manual()
        self.assertEqual(len(w.log), 2)
        self.assertEqual(w.log[0]["taskId"], w.log[1]["taskId"])
        await w.load(sid=w.sid)
        self.assertIn("$Rin", self.e.project.sheets)
        self.assertNotIn("$Rin", str(self.e.project.audit()["notes"]))
        await w.handle("undo", dict(sid=w.sid, rev=w.rev))
        self.assertFalse(w.log)
        self.assertFalse(self.e.project.sheets)
        self.assertEqual(self.e.project.map(2)["events"], [None])

    async def apply_and_check(self):
        w = self.w
        await self.manual()
        target = self.root / "img/characters/$Rin.png"
        self.assertFalse(target.exists())
        await w.handle(
            "apply", dict(sid=w.sid, rev=w.rev, intent="save-reviewed-draft")
        )
        p = Project(self.root)
        self.assertEqual(sha(target.read_bytes()), self.art["digest"])
        self.assertTrue(
            all(
                page["image"]["characterName"] == "$Rin"
                for page in p.event(2, 1)["pages"]
            )
        )
        self.assertEqual(frame_size(p), (48, 48))
        with self.assertRaises(ValueError):
            p.stage("import_sprite", self.art)

    async def test_mv(self):
        await self.apply_and_check()

    async def test_mz(self):
        (self.root / "Game.rpgproject").unlink()
        (self.root / "Game.rmmzproject").write_text("RPGMZ 1.0.0")
        await self.w.load(root=str(self.root))
        self.assertEqual(self.e.project.version, "MZ")
        await self.apply_and_check()

    def turn(self, sid, text):
        return Turn(
            self.e,
            dict(task=sid, provider="local", model="fixture", text=text),
            sid,
            "zh-CN",
            [],
            "",
            [],
        )

    async def test_tools_excluded_by_default(self):
        for i, text in enumerate(
            (
                "做一张行走图",
                "不用行走图工坊，创建角色",
                "不要使用 Sprite Forge",
                "查台词",
            )
        ):
            t = self.turn(f"t{i}", text)
            req = t.prepare()["payload"]
            self.assertNotIn("draft_forge_character", dump(req))
            self.assertTrue(set(FORGE_TOOLS).isdisjoint(t.defs))
            with self.assertRaises(ValueError):
                await t.dispatch("select_tools", {"names": ["draft_forge_character"]})
        t = self.turn("use", "用行走图工坊制作角色")
        names = {v["function"]["name"] for v in t.prepare()["payload"]["tools"]}
        self.assertTrue(set(FORGE_TOOLS) <= names)
        await t.dispatch(
            "set_goals", dict(goals=[dict(kind="file", file="img/characters/$Rin.png")])
        )
        response = await t.dispatch(
            "draft_forge_character", dict(name="Rin", preset="ranger")
        )
        self.assertEqual(response["character"], "$Rin")
        t.j["steering"] = ["不用行走图工坊了"]
        t.prepare()
        self.assertTrue(set(FORGE_TOOLS).isdisjoint(t.defs))
        t.j["steering"] = ["改用 Sprite Forge"]
        t.prepare()
        self.assertIn("draft_forge_character", t.defs)
