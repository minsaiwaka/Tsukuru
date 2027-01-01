"""Run one scheduled call, collect its evidence and checkpoint the next decision."""

from __future__ import annotations

import asyncio
import json
import re

from .answer_checks import ground
from .catalog import LIVE, editing
from .contracts import goals_for
from .execution import (
    BATCH,
    EDITORS,
    LOOKUPS,
    agenda,
    complete_args,
    eligible,
    recovery,
)
from .orchestration import (
    observe,
    restricted,
)
from .review import receipt
from .run_context import compact
from .store import check, dump, now
from .taskplan import gaps
from .understand import QUOTES


async def invoke(turn, f, name):
    j = turn.j
    a = {}
    if len(j["trace"]) >= 256:
        raise ValueError("任务超过 256 次工具调用。")
    try:
        a = json.loads(f["arguments"])
        check(isinstance(a, dict), "工具参数必须为对象。")
        if j["steering"]:
            result = dict(error="用户已补充指令，此调用已取消。")
        else:
            check(
                not (j.get("mixedBatch") and restricted(name)),
                "整批执行与单独写操作冲突，请只选一种。",
            )
            auto_goals = []
            if getattr(turn, "request_path", "") == "native_plugin":
                from .plugin_author import bound_call

                a = bound_call(turn, name, a)
            if (
                name
                in (
                    "draft_native_plugin",
                    "draft_game_ui",
                    "revise_plugin",
                    "stage_plugin_command",
                    "draft_plugin",
                )
                and not j["goals"]
                and not j["assignment"]
                and turn.b.get("allowPlugin")
                and not j.get("readOnly")
                and (
                    not j.get("work")
                    or getattr(turn, "request_path", "") == "native_plugin"
                )
            ):
                from .plugin_author import goal
                from .catalog import validate

                validate(turn.defs[name]["parameters"], a)
                auto_goals = [goal(name, a)]
                if (
                    name == "draft_native_plugin"
                    and getattr(turn, "request_path", "") == "native_plugin"
                ):
                    from .plugin_author import binding

                    plan = binding(turn)
                    if plan:
                        auto_goals.append(
                            goal(
                                "stage_plugin_command",
                                {**plan[0], "name": a["name"], "command": a["command"]},
                            )
                        )
                await turn.dispatch("set_goals", dict(goals=auto_goals))
            if (
                name in EDITORS
                and eligible(j)
                and not j["goals"]
                and not j["failures"]
                and agenda(turn.p, j).token
                and len(j["pending"]) == 1
                and any(r["tool"] == name and a == r["args"] for r in j["work"])
            ):
                auto_goals = goals_for(j["work"])
                await turn.dispatch("set_goals", dict(goals=auto_goals))
            if name == "draft_quest":
                from .objectives import trace, identity

                trace(
                    j,
                    "proposal",
                    fingerprint=identity(a),
                    fields=sorted(
                        k
                        for k in a
                        if k
                        in (
                            "giver",
                            "target",
                            "variableId",
                            "outcomes",
                            "milestones",
                            "contact",
                            "offer",
                            "reminder",
                            "after",
                        )
                    ),
                )
            recovered = complete_args(turn.p, j, name, a)
            if name in ("live_quest", "playtest_routes") and turn.live:
                from .playintent import bind

                recovered = bind(turn, name, recovered)
            if name == "draft_quest" and turn.api.get("qwenLocal"):
                from .local_inference import bind_dialogues

                recovered = bind_dialogues(turn, recovered)
            if name == "draft_quest":
                trace(
                    j,
                    "resolved",
                    fingerprint=identity(recovered),
                    changed=identity(a) != identity(recovered),
                )
            added = sorted(recovered.keys() - a.keys())
            a = recovered
            result = await turn.read_with_retry(name, a)
            if added:
                result = dict(result, restoredFields=added)
            if auto_goals:
                result = dict(result, registeredGoals=auto_goals)
        if "error" not in result:
            j["failures"].pop(name, None)
            if name == BATCH:
                for key in (*EDITORS, "set_goals"):
                    j["failures"].pop(key, None)
            if name in EDITORS and not any(
                step["status"] != "done" and step["tool"] in EDITORS
                for step in agenda(turn.p, j).steps
            ):
                j["failures"].pop(BATCH, None)
            if not j["failures"]:
                j.pop("recovery", None)
    except (
        ValueError,
        TypeError,
        IndexError,
        KeyError,
        ArithmeticError,
        OSError,
        RuntimeError,
    ) as exc:
        result = dict(
            error="工程文件读取失败，请核对文件状态。"
            if isinstance(exc, OSError)
            else str(exc)[:280]
        )
        if name in LOOKUPS and isinstance(a, dict):
            j.setdefault("failedReads", {})[name] = a
        # Tool discovery has no side effects. In a read-only session a
        # rejected suggestion must not invalidate the actual read receipts.
        # Keep the denial in the trace and recheck every requested goal.
        if name != "select_tools" or not j.get("readOnly"):
            j["failures"][name] = name + " · " + result["error"]
        j["recovery"] = recovery(turn.p, j, name, result["error"], a, cause=exc)
        from .objectives import trace as record

        record(
            j,
            "recovery",
            kind=type(exc).__name__,
            action=j["recovery"]["action"],
            attempt=j["recovery"].get("attempt"),
        )
        if j["recovery"]["action"] == "list_capabilities":
            permitted = [k for k in turn.defs if not (j["readOnly"] and restricted(k))]
            j["recovery"]["available"] = permitted
            j.setdefault("unavailable", []).append(name)
        result["recovery"] = j["recovery"]
    return a, result


async def collect(turn, name, a, result, bound=None):
    """Use one path for planned observations and model-requested reads."""
    j = turn.j
    r = (
        receipt(name, a if isinstance(a, dict) else {}, result, turn.p)
        if not result.get("error")
        else dict(
            tool=name,
            args=a if isinstance(a, dict) else {},
            revision=turn.p.rev,
            passed=False,
            error=True,
            reason=result["error"],
        )
    )
    if (
        name == "inspect_map"
        and not r.get("error")
        and any(
            row.get("transfer") and all(a.get(k) == v for k, v in row["args"].items())
            for row in j.get("work", [])
        )
    ):
        from .taskplan import transfer_result

        detail = await asyncio.to_thread(transfer_result, turn.p, a)
        r["landingOK"] = detail["complete"]
        result = dict(landing=detail, **result)
    if name == "verify" and result.get("newErrors") == [] and not r.get("error"):
        r["unchangedErrors"] = True
    from .progress import failed, resolved, key
    from .objectives import trace

    if r.get("error"):
        failed(j, name, a, r["reason"])
    else:
        resolved(j, name, a)
    trace(
        j, "observation", target=key(name, a), passed=r["passed"], revision=turn.p.rev
    )
    ground(r, result)
    j["evidence"].append(r)
    if name in LOOKUPS:
        failed = bool(r.get("error"))
        if not failed and j.get("failedReads", {}).get(name) == a:
            j["failedReads"].pop(name)
            j["failures"].pop(name, None)
        rows = (
            [bound]
            if bound
            else [
                row
                for row in j.get("work", [])
                if not failed and row["tool"] == name and row["args"] == a
            ]
        )
        if rows:
            obs = [
                o
                for o in j.get("observations", [])
                if o["revision"] == turn.p.rev and (failed or o["row"] not in rows)
            ]
            data = compact(result, 1600)
            obs.extend(
                dict(row=row, revision=turn.p.rev, result=data, failed=failed)
                for row in rows
            )
            j["observations"] = obs[-12:]
    return r, result


async def record(turn, call, name, a, result):
    j = turn.j
    j["effect"] = ""
    j["pending"].pop(0)
    r, result = await collect(turn, name, a, result)
    if name in LIVE:
        j.setdefault("plays", []).append(
            dict(
                tool=name,
                target=dump(a)[:200],
                observed=[
                    v[-1].get("steps", [])[:2] for v in result.get("runs", [])[:2]
                ],
                verified=result.get("verified"),
                passed=result.get("verified") is True and r["passed"],
                stop=r["reason"] or result.get("stop") or result.get("error"),
                at=now(),
            )
        )
    data = dump(result)
    row = dict(
        type="step",
        tool=name,
        error=bool(result.get("error") or (name in LIVE and not r["passed"])),
        summary=result.get("summary") or r["reason"] or name,
        detail=data[:1800],
    )
    j["trace"].append(row)
    turn.emit(row)
    j["messages"].append(
        dict(
            role="tool",
            tool_call_id=call["id"],
            content=data if len(data) <= 14000 else dump(compact(result, 13800)),
        )
    )


def blocked(turn, name, result):
    j = turn.j
    recovery_state = result.get("recovery", {})
    stop = recovery_state.get("action") == "stop_unauthorized"
    stalled = (
        recovery_state.get("action") == "inspect_alternative_or_stop"
        and recovery_state.get("attempt", 0) >= 2
    )
    if (stop or stalled) and not j["steering"]:
        current = agenda(turn.p, j)

        def task_label(step):
            args = step["args"]
            title = {
                "inspect_map": "事件检查",
                "route_trials": "交互路线",
                "database": "数据库",
                "references": "引用检查",
                "revise_event": "事件调整",
                "revise_dialogue": "对白修改",
                "draft_foe": "敌人属性",
            }.get(step["tool"], step["tool"])
            if "mapId" in args:
                title += f" M{args['mapId']}"
            if "eventId" in args:
                title += f" E{args['eventId']}"
            return title

        done = [task_label(s) for s in current.steps if s["status"] == "done"]
        left = [task_label(s) for s in current.steps if s["status"] != "done"]
        j["pending"].clear()
        j["issues"] = [result["error"]]
        decision = (
            "当前权限不允许此操作。是否只保留检查结果？"
            if stop
            else "这一步没有取得新结果。目标对象的名称或编号是什么？"
        )
        if name not in turn.defs and not restricted(name):
            decision = "当前没有这项工具。你要核对哪个工程对象？"
        j["answer"] = "\n".join(
            [
                "已核对 · " + ("、".join(dict.fromkeys(done)) or "—"),
                "待处理 · " + ("、".join(dict.fromkeys(left)) or name),
                result["error"],
                decision,
            ]
        )
        turn.save()
        return True


def reconcile(turn, name, result):
    """A redundant failed read cannot invalidate complete, current receipts.

    Keep the original error on the timeline. Never discard a failure for
    an extra requested target, a permission, an edit or an acceptance gate.
    """
    j = turn.j
    rows = j.get("work", [])
    if (
        not j.get("readOnly")
        or not rows
        or j.get("assignment")
        or j.get("steering")
        or turn.live
        or any(r["tool"] not in LOOKUPS for r in rows)
        or gaps(turn.p, rows, j["evidence"])
        or agenda(turn.p, j).phase.value == "clarify"
    ):
        return
    recovery_state = result.get("recovery", {})
    if recovery_state.get("action") in {
        "stop_unauthorized",
        "ask_user",
        "inspect_alternative_or_stop",
    }:
        return
    failures = j["failures"]
    if not result.get("error") and name in LOOKUPS:
        failures.pop("resolve_task", None)
    for missing in j.get("unavailable", []):
        if missing not in turn.defs and not restricted(missing):
            failures.pop(missing, None)
    if name in LOOKUPS and name in failures:
        args = j.get("failedReads", {}).get(name)
        # Only malformed calls qualify. Valid requests for another record
        # might be additional work not yet represented by the current plan.
        if args is not None and any(r["tool"] == name for r in rows):
            from .catalog import validate

            try:
                validate(turn.defs[name]["parameters"], args)
            except ValueError:
                failures.pop(name, None)
                j["failedReads"].pop(name, None)
    if not failures:
        if result.get("error"):
            result["recovery"] = dict(
                recovery_state,
                action="report_from_receipts",
                **agenda(turn.p, j).view(),
            )
            j["messages"][-1]["content"] = dump(result)


async def advance(turn):
    turn.state()
    j = turn.j
    call = j["pending"][0]
    f = call["function"]
    name = f["name"]
    from .progress import recheck_condition

    if recheck_condition(turn):
        a, result = {}, dict(error="工程读数已变化，旧计划已失效。")
    else:
        a, result = await invoke(turn, f, name)
    await record(turn, call, name, a, result)
    if blocked(turn, name, result):
        return turn.state()
    reconcile(turn, name, result)
    if observe(j, name, a, result):
        turn.emit(dict(type="status", label="检测到重复调用，正在核对任务进度。"))
    turn.save()
    if (
        not j["pending"]
        and not j["steering"]
        and (editing(name) or name == BATCH)
        and "error" not in result
    ):
        await turn.refresh_reads()
        if name == BATCH and turn.api.get("qwenLocal"):
            from .local_inference import checked_delivery

            content = checked_delivery(turn)
            if content:
                return turn.accept(dict(role="assistant", content=content))
    # Once a bounded quest has its own verified results, hand them through
    # the normal final checks. Additional tasks remain with the planner.
    if (
        name == "draft_quest"
        and result.get("quest", {}).get("complete")
        and not j["pending"]
        and not j["steering"]
        and not j["assignment"]
        and turn.language in ("zh-CN", "en")
        and not turn.live
        and j["understanding"].get("quest")
        and not j["failures"]
        and all(t["status"] == "completed" for t in j["todos"])
        and all(row["tool"] in ("inspect_cell", "references") for row in j["work"])
        and agenda(turn.p, j).phase.value == "report"
        and not re.search(
            r"另[外有]|顺便|并且|还要|详[述细]|列出|分析|解释|实机|试玩|脚本|表格|格式|also|explain|playtest|json",
            QUOTES.sub(" ", j.get("activeText", j["text"])),
            re.I,
        )
    ):
        from .questflow import delivery

        return turn.accept(
            dict(role="assistant", content=delivery(a, turn.language == "en"))
        )
    return turn.state()
