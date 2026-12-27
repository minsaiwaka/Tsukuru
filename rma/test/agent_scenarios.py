"""Replay scoped tasks against the checkout in the current working directory.

Use the same script on two revisions. All operations use an in-memory demo.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd() / "rma"))
from tsukuru import __version__
from tsukuru.ask import ask
from tsukuru.project import Project
from tsukuru.store import dump
from tsukuru.understand import understand


def replay():
    p = Project()
    for i, name in enumerate(("店员", "小夏")):
        p.stage(
            "draft_event",
            dict(
                type="npc",
                mapId=2,
                x=3 + i,
                y=3,
                name=name,
                text="欢迎。",
                repeatText="再会。",
            ),
        )
    mix = ask(p, "先查报刊亭怎么走，再看看旧路标的传送落点")
    history = [dict(mix, role="assistant")]
    pairs = understand(p, "验证 M1E1 的路线和 M2E2 的回访奖励")
    requests = ask(p, "验证 M1E1 的路线和 M2E2 的回访奖励")
    protected = ask(p, "把报刊亭对白改成「明天见。」，不要动奖励")
    changes = ask(
        p, "把报刊亭的对白改成「明天，和你再见。」，把小夏的回访台词改成「保重。」"
    )
    follow = ask(p, "第二个在哪里？", history=history)
    return dict(
        routeAndTransfer="最短 6 步" in mix["content"]
        and "地图不存在" in mix["content"],
        eventPairs=[(r["mapId"], r["eventId"]) for r in pairs["matches"]]
        == [(1, 1), (2, 2)],
        scopedChecks=requests["content"].count("最短") == 1
        and requests["content"].count("发奖") == 1,
        missingTarget="M2 E99" in ask(p, "只查M1E1和M2E99")["content"],
        followUp=follow.get("subject", {}).get("eventId") == 2,
        preserve=any(
            a.get("fields", {}).get("text") == "明天见。" for a in protected["actions"]
        ),
        edits=any(
            [a["text"] for a in v.get("edits", [])] == ["明天，和你再见。", "保重。"]
            for v in changes["actions"]
        ),
        battle=ask(p, "对比职业 1 对敌人 1 在 5 级和 10 级的胜率，各 100 场")[
            "content"
        ].count("100 场")
        == 2,
        singleRoute="最短 6 步" in ask(p, "报刊亭怎么走")["content"],
        quotedText=ask(p, "把报刊亭的对白改成「旧路标 M2 E2」")
        .get("subject", {})
        .get("eventId")
        == 1,
        readOnly=not any(
            v["op"] == "edit" for v in ask(p, "只看报刊亭台词，不要修改")["actions"]
        ),
        previewOnly=len(p.edits) == 2,
    )


if __name__ == "__main__":
    cases = replay()
    print(dump(dict(version=__version__, passed=sum(cases.values()), cases=cases)))
