"""Optional integration test using a local MV installation and silent blank maps."""

import asyncio
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tsukuru.editing import cmd, page
from tsukuru.player import Player, copy_tree, install, runtime
from tsukuru.project import Project
from tsukuru.transfers import review_transfers


def prepare(dest):
    home = install("MV") / "NewData"
    for f in ("js", "data", "fonts", "icon", "img", "index.html", "package.json"):
        copy_tree(home / f, dest / f)
    (dest / "Game.rpgproject").write_text("RPGMV 1.6.1", "ascii")
    html = dest / "index.html"
    html.write_text(
        html.read_text("utf8").replace(
            "</body>",
            "<script>AudioManager.loadStaticSe=AudioManager.playStaticSe=AudioManager.playBgm=AudioManager.playBgs=AudioManager.playMe=AudioManager.playSe=function(){};</script></body>",
        ),
        "utf8",
    )
    path = dest / "data/Map001.json"
    m = json.loads(path.read_bytes())
    n = m["width"] * m["height"]
    m.update(data=[2816] * n + [0] * (n * 5), events=[None])
    path.with_name("Map002.json").write_text(json.dumps(m), "utf8")
    for i in range(1, 151):
        m["events"].append(dict(id=i, x=0, y=0, name="Inactive", note="", pages=[]))
    p = Project(dest)
    mid, x, y = p.start
    assert mid == 1 and x >= 2
    gate = page({}, [cmd(201, 0, 9, 1, 1, 2, 0)], trigger=1)
    m["events"].append(dict(id=151, x=x - 2, y=y, name="Door", note="", pages=[gate]))
    path.write_text(json.dumps(m), "utf8")
    p = Project(dest)
    assert review_transfers(p)["counts"] == {"missing_map": 1, "no_path": 1}
    p.stage(
        "revise_event",
        dict(
            mapId=1, eventId=151, page=1, line=1, type="transfer", toMap=2, toX=4, toY=5
        ),
    )
    assert review_transfers(p)["counts"] == {"clear": 1, "no_return": 1}
    p.stage(
        "draft_event",
        dict(mapId=2, x=6, y=5, name="Return", type="transfer", toMap=1, toX=x, toY=y),
    )
    assert review_transfers(p)["counts"] == {"clear": 2}
    return p


async def main():
    assert runtime().is_file(), "Set RMA_MV_HOME or RMA_MV_RUNTIME"
    with tempfile.TemporaryDirectory() as tmp:
        p = prepare(Path(tmp))
        out = dict(mapId=1, eventId=151, page=1, expectedPosition=[2, 4, 5])
        back = dict(mapId=2, eventId=1, page=1, expectedPosition=p.start)
        player = Player()
        try:
            for steps, expected in [
                ([out, back], True),
                ([dict(out, expectedPosition=[2, 4, 6])], False),
                ([dict(out, expectedPosition=[1, 4, 5])], False),
            ]:
                result = await player.invoke(
                    p, "playtest_routes", dict(routes=[dict(steps=steps)])
                )
                attempt = result["runs"][0][-1]
                if expected:
                    print([s["position"] for s in attempt.get("steps", [])])
                else:
                    print(attempt.get("stop"))
                assert result["verified"] == expected, str(attempt)[:1500]
                assert expected or "位置回执不匹配" in attempt["stop"]
        finally:
            await player.close()


if __name__ == "__main__":
    asyncio.run(main())
