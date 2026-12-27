"""Offline HTTP model fixture, rejected edit, draft and re-open in temporary MV and MZ projects."""

import asyncio, sys, os, tempfile
from pathlib import Path
from aiohttp import web

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tsukuru.engine import Engine
from tsukuru.project import Project
from tsukuru.workspace import Workspace
from tsukuru.store import dump
from tsukuru.understand import dialogue_blocks


def call(num, name, a):
    return dict(
        id=f"r{num}", type="function", function=dict(name=name, arguments=dump(a))
    )


async def check(kind):
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["LOCALAPPDATA"] = tmp
        root = Path(tmp) / "test"
        (root / "data").mkdir(parents=True)
        (root / ("Game.rpgproject" if kind == "MV" else "Game.rmmzproject")).write_text(
            "RPG" + kind + " 1.0.0"
        )
        demo = Project()
        demo.stage(
            "draft_event",
            dict(
                mapId=2,
                x=3,
                y=3,
                name="小夏",
                text="欢迎。",
                repeatText="再会。",
                type="npc",
            ),
        )
        for k, data in dict(
            Map001=demo.map(1),
            Map002=demo.map(2),
            System=demo.system,
            MapInfos=[None, {"name": "钟楼街"}, {"name": "诊所"}],
            Tilesets=demo.tiles,
        ).items():
            (root / "data" / (k + ".json")).write_text(dump(data), "utf8")
        a = dict(
            mapId=1,
            eventId=1,
            page=1,
            line=1,
            oldText="晚报已经卖完了。",
            text="明天再来。",
        )
        b = dict(mapId=2, eventId=1, page=2, line=1, oldText="再会。", text="多保重！")
        goals = [
            dict(kind="dialogue", **{k: v for k, v in d.items() if k != "oldText"})
            for d in (a, b)
        ]
        calls = [
            [call(1, "set_goals", dict(goals=goals))],
            [call(2, "revise_dialogue", dict(a, text="写错了。"))],
            [call(3, "revise_dialogue", a), call(4, "revise_dialogue", b)],
        ]
        requests = []

        async def respond(req):
            requests.append(await req.json())
            msg = dict(role="assistant", content="已核对两处草稿。")
            if len(requests) <= len(calls):
                msg.update(content=None, tool_calls=calls[len(requests) - 1])
            return web.json_response(
                dict(
                    choices=[
                        dict(
                            message=msg,
                            finish_reason="tool_calls"
                            if msg.get("tool_calls")
                            else "stop",
                        )
                    ]
                )
            )

        app = web.Application()
        app.router.add_post("/", respond)
        server = web.AppRunner(app)
        await server.setup()
        await web.TCPSite(server, "127.0.0.1", 0).start()
        try:
            async with Engine() as e:
                await e.call(
                    "auth",
                    route="/auth/create",
                    body=dict(id="test", password="Temporary test account"),
                )
                w = Workspace(e, asyncio.Lock())
                await w.init(str(root), False)
                agent = await w.start(
                    dict(
                        task="flow",
                        text="把报刊亭的对白改成「明天再来。」，把小夏的回访对白改成「多保重！」",
                        focus=w.project["focus"],
                        rev=w.rev,
                        provider="local",
                        model="fixture",
                        endpoint=f"http://127.0.0.1:{server.addresses[0][1]}/",
                    )
                )
                await asyncio.wait_for(agent.runner, timeout=30)
                m = w.messages[-1]
                assert (
                    m["state"] == "已完成" and m["changes"] == 2 and len(requests) == 4
                ), (m.get("state"), m["content"], len(w.log), len(requests))
                assert m["evidence"][1].get("error"), m["evidence"]

                def values():
                    p = Project(str(root))
                    return [
                        x["text"]
                        for mid in [1, 2]
                        for x in dialogue_blocks(p.event(mid, 1))
                    ]

                assert values() == ["晚报已经卖完了。", "欢迎。", "再会。"]
                await w.handle(
                    "apply",
                    dict(
                        sid=w.sid, root=w.root, rev=w.rev, intent="save-reviewed-draft"
                    ),
                )
                assert values() == ["明天再来。", "欢迎。", "多保重！"]
                print(
                    kind,
                    "OK 4 HTTP calls / 1 rejected / 2 drafts / 3 blocks re-opened",
                    flush=True,
                )
        finally:
            await server.cleanup()


if __name__ == "__main__":
    for k in ("MV", "MZ"):
        asyncio.run(check(k))
