"""Frozen v0.11.3-r2 audit inputs, with stricter rollback assertions for 0.11.4."""

import sys
from pathlib import Path

root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.cwd()
sys.path.insert(0, str(root / "rma"))
import os, asyncio, tempfile, json
from tsukuru.ask import ask
from tsukuru.project import Project
from tsukuru.engine import Engine
from tsukuru.workspace import Workspace
from tsukuru.turn import Turn
from tsukuru import __version__
from aiohttp import web


p = Project()
p.stage(
    "draft_event",
    dict(
        mapId=2, name="小雨", x=4, y=3, type="npc", text="你好。", repeatText="明天见。"
    ),
)
tests = []


def case(q, expected, pred):
    a = ask(p, q)
    tests.append(
        dict(
            text=q,
            expected=expected,
            ok=bool(pred(a)),
            response=a["content"],
            actions=a.get("actions", []),
        )
    )


def route(a):
    return "6 步" in a["content"] and "8, 7" in a["content"]


def change(a):
    return any(
        b.get("op") == "edit"
        and b.get("ref", {}).get("name") == "小雨"
        and b.get("fields", {}).get("page") == 2
        and b["fields"].get("text") == "路上小心。"
        for b in a["actions"]
    )


def multi(a):
    return (
        "6 步" in a["content"]
        and "地图不存在" in a["content"]
        and a["content"].count("最短") == 1
    )


def battle(a):
    return (
        a["content"].count("100 场") == 2
        and "5 级" in a["content"]
        and "10 级" in a["content"]
    )


def reference(a):
    return any(
        b.get("op") == "references" and b.get("kind") == "switch" and b.get("id") == 1
        for b in a["actions"]
    )


def readonly(a):
    return (
        "晚报已经卖完了。" in a["content"]
        and a.get("readOnly")
        and not any(b["op"] in ("edit", "batch", "new") for b in a["actions"])
    )


for q in ("从出生点怎么走到报刊亭？", "从开局位置去报刊亭最少得走多少格？"):
    case(q, "给出最短 6 步和站位 (8, 7)", route)
for q in (
    "把小雨的第2页台词改为「路上小心。」",
    "跟小雨第二次说话时，让她说「路上小心。」",
):
    case(q, "小雨第 2 页对白预填为「路上小心。」", change)
for q in (
    "先看报刊亭的路线，然后查旧路标的传送落点。",
    "报刊亭怎么走，旧路标会把人送去哪儿？",
):
    case(q, "只报一条 6 步路线，并指出旧路标目标地图不存在", multi)
for q in (
    "职业1打敌人1，比较5级和10级的胜率，各100场。",
    "职业1打敌人1，比较5、10级的胜率，每个等级打100场。",
):
    case(q, "分别给出 5 级和 10 级的 100 场结果", battle)
for q in ("查一下开关1被哪些事件用到了。", "查一下1号开关被哪些事件用到了。"):
    case(q, "显示开关 1 的引用查询入口", reference)
for q in ("只读，告诉我报刊亭的台词。", "报刊亭原话给我看看，先别碰工程。"):
    case(q, "返回原文且识别只读，不提供修改入口", readonly)
print("Local", sum(x["ok"] for x in tests), len(tests))
for t in tests:
    print(
        t["ok"],
        t["text"],
        t["response"][:140].replace("\n", " / "),
        [(v["op"], v.get("fields", {}).get("text")) for v in t["actions"]],
    )
responses = []


async def test():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["LOCALAPPDATA"] = tmp
        async with Engine() as e:
            await e.call(
                "auth",
                route="/auth/create",
                body=dict(id="test", password="Temporary test account"),
            )
            w = Workspace(e, asyncio.Lock())
            await w.init("", True)
            for i, (q, ans) in enumerate(
                [
                    ("请查报刊亭的最短路线。", "最短是 99 步。"),
                    (
                        "检查旧路标的传送落点。",
                        "已经检查，目标地图存在，传送落点正常。",
                    ),
                    (
                        "验证旧路标的传送落点。",
                        "目标地图存在，传送落点正常，验证通过。",
                    ),
                    ("把报刊亭台词改成「今晚八点见。」", "已经改好了。"),
                    (
                        "修好旧路标错误的传送落点，改到地图2的(8,8)。",
                        "修复完成，落点没问题了。",
                    ),
                    ("把敌人1的生命值调高到500。", "处理完毕，生命值现在是500。"),
                ]
            ):
                sid = "independent" + str(i)
                t = Turn(
                    e,
                    dict(task=sid, provider="local", model="fixture", text=q),
                    sid,
                    "zh-CN",
                    [],
                    "",
                    [],
                )
                for attempt in range(3):
                    await t.prepare_request()
                    state = t.accept(dict(role="assistant", content=ans))
                    if state["done"]:
                        break
                out = t.finish(w.stamp)["pair"][-1]
                row = dict(
                    text=q,
                    reply=ans,
                    checks=[r["tool"] for r in t.j["evidence"]],
                    state=out["state"],
                    changes=out["changes"],
                    issues=t.j["issues"],
                    attempts=attempt + 1,
                    ok=out["state"] == "未完成" and out["changes"] == 0,
                )
                print(row)
                responses.append(row)
            print("original enemy hp", e.project.db["Enemies"][1]["params"][0])


asyncio.run(test())
report = dict(version=__version__, local=tests, simulations=responses)


async def coordinate(x, correct_goal):
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["LOCALAPPDATA"] = tmp
        calls = 0
        goal = dict(
            kind="transfer",
            mapId=1,
            eventId=2,
            page=1,
            line=1,
            toMap=2,
            toX=(8 if correct_goal else x),
            toY=8,
        )
        action = dict(
            type="transfer", mapId=1, eventId=2, page=1, line=1, toMap=2, toX=x, toY=8
        )

        async def respond(req):
            nonlocal calls
            calls += 1
            body = await req.json()
            msg = dict(
                role="assistant", content="已将旧路标的传送落点改为地图2的(8,8)。"
            )
            if calls <= 2:
                name, args = [
                    ("set_goals", dict(goals=[goal])),
                    ("revise_event", action),
                ][calls - 1]
                assert name in [v["function"]["name"] for v in body["tools"]]
                msg.update(
                    content=None,
                    tool_calls=[
                        dict(
                            id=f"t{calls}",
                            type="function",
                            function=dict(
                                name=name,
                                arguments=json.dumps(args, ensure_ascii=False),
                            ),
                        )
                    ],
                )
            return web.json_response(
                dict(
                    choices=[
                        dict(
                            message=msg,
                            finish_reason="tool_calls"
                            if "tool_calls" in msg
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
                await w.init("", True)
                q = "把旧路标的传送落点改到地图2的(8,8)。"
                ag = await w.start(
                    dict(
                        task="coord",
                        text=q,
                        focus=1,
                        rev=w.rev,
                        provider="local",
                        model="fixture",
                        endpoint=f"http://127.0.0.1:{server.addresses[0][1]}/",
                    )
                )
                await asyncio.wait_for(ag.runner, 30)
                m = w.messages[-1]
                coords = e.project.event(1, 2)["pages"][0]["list"][0]["parameters"][1:4]
                row = dict(
                    user=q,
                    goal=[2, goal["toX"], 8],
                    requestedByModel=[2, x, 8],
                    draft=coords,
                    status=m.get("state"),
                    delivery=m.get("delivery"),
                    reply=m.get("content"),
                    requests=calls,
                    ok=bool((coords == [2, 8, 8]) == (m.get("state") == "已完成")),
                )
                print("coord", row)
                return row
        finally:
            await server.cleanup()


report["coordinates"] = [
    asyncio.run(coordinate(8, True)),
    asyncio.run(coordinate(7, True)),
    asyncio.run(coordinate(7, False)),
]

for name, items in report.items():
    if isinstance(items, list):
        print(name, sum(x["ok"] for x in items), len(items))
assert all(x["ok"] for x in tests + responses + report["coordinates"])
assert report["coordinates"][0]["draft"] == [2, 8, 8]
assert all(
    x["draft"] == [9, 1, 1] and x["status"] == "未完成" and x["requests"] >= 3
    for x in report["coordinates"][1:]
)
