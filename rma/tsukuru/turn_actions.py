"""Validate a tool invocation and isolate its effects from the active draft."""

from __future__ import annotations

import asyncio
import re
from copy import deepcopy

from .catalog import LIVE, editing, tool, validate
from .contracts import stage_checked, validate_goals
from .execution import (
    BATCH,
    agenda,
    resolve_parts,
    stage_plan,
)
from .orchestration import (
    restricted,
    select_names,
    write_todos,
)
from .safety import ToolUnavailable, authorize
from .store import check
from .taskplan import edit_guard
from .understand import QUOTES


async def dispatch(turn, name, a):
    j = turn.j
    p = turn.p
    if name not in turn.defs:
        raise ToolUnavailable("当前任务未启用 " + name)
    if (
        j.get("readOnly")
        and restricted(name)
        and j.get("understanding", {}).get("ambiguous")
    ):
        raise ValueError("多个候选或同名事件，请确认地图和事件编号。")
    authorize(
        not (j.get("readOnly") and restricted(name)), "本轮只读，请保留工程原样。"
    )
    validate(turn.defs[name]["parameters"], a)
    if name == BATCH:
        return await stage_plan(turn, a["planId"])
    if name == "resolve_task":
        check(not j["assignment"], "请按当前阶段的验收项执行。")
        rows = resolve_parts(p, j, a["parts"], turn.book.data["aliases"])
        check(all(r["tool"] in turn.defs for r in rows), "当前工程不支持该步骤。")
        j["work"] = rows
        from .progress import checkpoint

        checkpoint(j)
        turn.align_tools()
        await turn.refresh_reads()
        return dict(
            steps=agenda(p, j).steps,
            observations=[
                o
                for o in j.get("observations", [])
                if o["revision"] == p.rev and o["row"] in rows
            ],
        )
    if name == "select_tools":
        allowed = [k for k in turn.defs if not (j.get("readOnly") and restricted(k))]
        selected = select_names(a["names"], allowed)
        j["selected"] = list(dict.fromkeys(j["selected"] + selected))[-20:]
        return dict(tools=[turn.defs[k] for k in selected])
    if name == "write_todos":
        result = write_todos(j, a["todos"])
        turn.emit(dict(type="todos", todos=deepcopy(j["todos"])))
        return result
    if name == "ask_project":
        from .ask import ask

        intent = j.get("understanding", {})
        return await asyncio.to_thread(
            ask,
            p,
            a["query"],
            language=a.get("language", turn.language),
            aliases=turn.book.data["aliases"],
            selected=intent.get("subject")
            or intent.get("selected")
            or intent.get("previous"),
        )
    if name == "recall_project":
        return turn.book.lookup(p, turn.sid, a["query"])
    if name == "suggest_fact":
        j.setdefault("suggestions", []).append(a)
        return dict(pending=True)
    if name == "plan_production":
        j["proposal"] = a
        return dict(proposed=True)
    if name == "set_goals":
        return register(turn, a)
    if name in LIVE:
        from .playintent import declined

        authorize(turn.live, "当前任务未获试玩授权。")
        authorize(not declined(j), "本次指令已排除试玩。")
        check(turn.p.stamp() == turn.p.initial_stamp, "工程已变化。")
        j["effect"] = name
        turn.save()
        return await turn.e.player.invoke(p, name, a)
    if name.startswith("vault_"):
        return await turn.e.notes(name, a)
    if editing(name):
        return await edit(turn, name, a)
    return await inspect(turn, name, a)


def register(turn, a):
    j = turn.j
    check(
        not j["goals"] and len(j["log"]) == turn.base,
        "在本轮修改前登记一次目标。",
    )
    check(
        all(isinstance(g.get("kind"), str) for g in a["goals"]),
        "缺少验收条件类型。",
    )
    validate_goals(j.get("work", []), a["goals"])
    objective = j["understanding"].get("quest")
    if objective and not j["assignment"]:
        expected = objective["places"]
        if objective.get("roleNames"):
            for pt, label in zip(expected, objective["roleNames"], strict=True):
                for goal in a["goals"]:
                    if goal.get("kind") == "event" and all(
                        goal.get(k) == v for k, v in pt.items()
                    ):
                        check(
                            goal.get("name") == label,
                            f"请核对地图 {pt['mapId']} 角色，原文为{label}。",
                        )
        source = QUOTES.sub(" ", j.get("activeText", j["text"]))
        for goal in a["goals"]:
            if goal.get("kind") == "event" and isinstance(goal.get("name"), str):
                if turn.api.get("qwenLocal") and re.search(
                    r"原名|原称|原文|原样命名|给定称呼|原有称呼|名字不变|按.*称呼|exact names",
                    source,
                    re.I,
                ):
                    check(
                        goal["name"].strip()
                        and goal["name"] in j.get("activeText", j["text"]),
                        "请从用户原文逐字提取每处角色的称呼。",
                    )
                parts = goal["name"].split()
                if len(parts) > 1 and parts[0] in source and goal["name"] not in source:
                    check(
                        False,
                        "请沿用原有称呼「" + parts[0] + "」，不要额外添加人名。",
                    )
        check(
            all(
                any(
                    g.get("kind") == "event"
                    and g.get("name")
                    and all(g.get(k) == v for k, v in place.items())
                    for g in a["goals"]
                )
                for place in expected
            ),
            "请一次登记支线中每个地点的角色、地图和坐标。",
        )
    j["goals"] = a["goals"]
    return dict(goals=j["goals"])


async def edit(turn, name, a):
    j, p = turn.j, turn.p
    from .safety import assert_scope

    assert_scope(j, name, a)
    from .progress import operation
    from .objectives import coverage

    check(operation(j, name, a) not in j.get("operations", {}), "本轮已执行相同操作。")
    missing = coverage(j)
    check(not missing, "；".join(missing))
    intent = j.get("understanding", {})
    if name.startswith("revise_") and "eventId" in a and not j["assignment"]:
        if intent.get("ambiguous"):
            names = [v["name"] for v in intent["matches"]]
            check(
                len(names) == len(set(names)) and intent["matchCount"] == len(names),
                "找到多个同名事件，请先确认地图和事件编号。",
            )
        from .objectives import matches

        kind = {"revise_dialogue": "dialogue", "revise_event": "transfer"}.get(name)
        targets = [
            v
            for v in j.get("requirements", [])
            if v.get("kind") == kind and v.get("object")
        ]
        if targets and (name == "revise_dialogue" or a.get("type") == "transfer"):
            check(
                any(matches(v, dict(tool=name, args=a)) for v in targets),
                "对象或内容与原要求不一致。",
            )
        ref = intent.get("subject")
        if (
            name == "revise_dialogue"
            and ref
            and not intent.get("createNpc")
            and len(intent.get("matches", [])) <= 1
        ):
            check(
                (a["mapId"], a["eventId"]) == (ref["mapId"], ref["eventId"]),
                "对白目标与指定事件不一致，请核对地图和事件编号。",
            )
    objective = intent.get("quest")
    if objective and not j["assignment"]:
        check(
            name == "draft_quest"
            or (name == "draft_link" and not objective["keepLinks"]),
            "请按已登记的支线步骤创建角色和分支。",
        )
    contract = None
    if not j["assignment"]:
        contract = edit_guard(intent, j.get("work", []), name, a)
    check(
        j["goals"] or (j["assignment"] or {}).get("checks"),
        "先调用 set_goals 登记可检查的目标，再修改工程。",
    )
    check(
        not any(x["name"] == name and x["args"] == a for x in j["log"][turn.base :]),
        "本轮已执行相同操作。",
    )
    from .plugin_author import TOOLS

    if name in TOOLS or name == "draft_plugin":
        authorize(turn.b.get("allowPlugin"), "插件需要单独授权。")
    if name == "draft_quest":
        from .questflow import check_scope

        check_scope(
            p,
            a,
            [*j["goals"], *(j["assignment"] or {}).get("checks", [])],
            objective,
        )
    candidate = p.fork()
    if contract and contract.get("goal"):
        method, params, result = stage_checked(candidate, contract)
    else:
        method, params = name, a
        result = tool(candidate, name, a)
    if name == "revise_dialogue":
        from .review import check_dialogue_delta, goal_met

        check_dialogue_delta(p, candidate, a)

        check(
            goal_met(candidate, dict(a, kind="dialogue")),
            "回读对白不匹配，已撤回此次操作。",
        )
    if name == "draft_event" and any(r["tool"] == name for r in j.get("work", [])):
        from .taskplan import npc_present

        check(npc_present(candidate, a), "角色页与指定对白不符，已撤回此次操作。")
    if name == "draft_quest" and objective and objective.get("keepLinks"):
        from .questflow import check_existing_events

        check_existing_events(p, candidate)
    # A later edit can invalidate a previously checked path or reward.
    for quest in [
        entry["args"]
        for entry in j["log"][turn.base :]
        if entry["name"] == "draft_quest"
    ] + ([a] if name == "draft_quest" else []):
        from .questflow import verify_quest

        result["quest"] = await asyncio.to_thread(verify_quest, candidate, quest)
        turn.state()
        check(not j["steering"], "指令已更新，已放弃此次修改。")
    from .execution import retain_independent_reads

    retain_independent_reads(j, turn.p, candidate, {name})
    turn.p = candidate
    entry = dict(taskId=j["id"], name=method, args=params)
    if name == "draft_forge_character":
        entry.update(args=dict(a, width=result["frame"][0], height=result["frame"][1]))
    from .progress import operation

    op = operation(j, name, a)
    j.setdefault("operations", {})[op] = dict(revision=turn.p.rev, index=len(j["log"]))
    j["log"].append(entry)
    return dict(result, delivery="draft", writtenToDisk=False)


async def inspect(turn, name, a):
    j, p = turn.j, turn.p
    result = await asyncio.to_thread(tool, p, name, a)
    if name == "database" and a.get("table") == "Enemies" and a.get("id"):
        from .contracts import STAT_KEYS

        result = dict(
            attributes=[
                dict(
                    id=r["id"],
                    name=r["name"],
                    values=dict(zip(STAT_KEYS, r["params"])),
                )
                for r in result["rows"]
                if r.get("params")
            ],
            **result,
        )
    if name == "verify":
        result.update(
            delivery="draft" if len(j["log"]) > turn.base else "unchanged",
            writtenToDisk=False,
        )
    if name == "verify" and result["scan"]["errors"] and not j["assignment"]:
        from collections import Counter

        # An unrelated, pre-existing map defect cannot be fixed by a
        # parameter-only patch. Retain the global result independently.
        work = j.get("work", [])
        scope = {r["tool"] for r in work if restricted(r["tool"])}
        if (
            scope
            and scope <= {"draft_foe", "revise_dialogue"}
            and len(j["log"]) > turn.base
            and not re.search(
                r"全工程|整个工程|验证工程|项目验收|全项目|project.wide|verify (?:the )?project",
                j.get("activeText", j["text"]),
                re.I,
            )
        ):
            before = await asyncio.to_thread(turn.e.project.audit)
            new = Counter(result["scan"]["issues"]) - Counter(before["issues"])
            result["newErrors"] = list(new.elements())
            result["existingErrors"] = before["errors"]
    return result
