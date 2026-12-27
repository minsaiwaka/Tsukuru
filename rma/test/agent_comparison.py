"""Repeatable comparison of the agent runner across checkouts. No model calls.

Run from either checkout: python -X utf8 <path-to-this-script>
The same model replies are replayed against a fresh, disposable demo.
"""

import asyncio
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path.cwd() / "rma"))
from tsukuru import __version__
from tsukuru.engine import Engine
from tsukuru.store import dump
from tsukuru.turn import Turn
from tsukuru.workspace import Workspace


async def replay(engine, ws):
    serial = 0

    def turn(text):
        nonlocal serial
        serial += 1
        body = dict(task=f"test{serial}", provider="local", model="fixture", text=text)
        return Turn(engine, body, ws.sid + str(serial), "zh-CN", [], "", [])

    async def step(t, name, /, **args):
        t.prepare()
        call = dict(
            id=f"t{t.round}",
            type="function",
            function=dict(name=name, arguments=dump(args)),
        )
        t.accept(dict(role="assistant", content=None, tool_calls=[call]))
        return await t.next()

    rows = []
    for question in (
        "报刊亭怎么走？",
        "验证报刊亭的路线和回访奖励",
        "查一下全工程传送",
        "对比职业 1 和敌人 1 的胜率",
        "把报刊亭的台词改成「晚些再来。」",
    ):
        t = turn(question)
        request = t.prepare()["payload"]
        names = [x["function"]["name"] for x in request["tools"]]
        rows.append(
            dict(
                task=question,
                tools=len(names),
                bodyBytes=len(dump(request).encode("utf8")),
            )
        )
    t = turn("只检查门厅，别改工程。")
    await step(
        t, "set_goals", goals=[dict(kind="event", mapId=2, name="售票员", x=8, y=8)]
    )
    await step(
        t, "draft_event", type="npc", mapId=2, name="售票员", text="欢迎", x=8, y=8
    )
    readonly = len(t.p.edits)
    t = turn("查看工程信息")
    for _ in range(6):
        if (await step(t, "project"))["done"]:
            break
    loop = t.state()["done"]
    passed = []
    for eid in (2, 1):
        t = turn("验证报刊亭的路线")
        await step(t, "route_trials", mapId=1, eventId=eid)
        for _ in range(3):
            t.prepare()
            if t.accept(dict(role="assistant", content="路线通过"))["done"]:
                break
        passed.append(not t.j["issues"])
    return dict(
        version=__version__,
        requests=rows,
        readOnlyDrafts=readonly,
        stoppedAfterSix=loop,
        wrongEventAccepted=passed[0],
        rightEventAccepted=passed[1],
    )


async def main():
    with (
        tempfile.TemporaryDirectory() as path,
        patch.dict(os.environ, LOCALAPPDATA=path),
    ):
        async with Engine() as e:
            await e.call(
                "auth",
                route="/auth/create",
                body=dict(id="test", password="Temporary test account"),
            )
            ws = Workspace(e, asyncio.Lock())
            await ws.init("", True)
            print(dump(await replay(e, ws)))


if __name__ == "__main__":
    asyncio.run(main())
