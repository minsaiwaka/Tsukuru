"""Dependency tracking and target-specific retry accounting for a turn."""

from __future__ import annotations

from .objectives import identity, trace
from .orchestration import restricted

BOUND_FIELDS = (
    "mapId",
    "eventId",
    "page",
    "line",
    "enemyId",
    "table",
    "id",
    "kind",
    "x",
    "y",
    "variableId",
    "level",
    "classId",
)


def target(name, args):
    args = args if isinstance(args, dict) else {}
    return [name, {k: args[k] for k in BOUND_FIELDS if k in args}]


def key(name, args):
    return identity(target(name, args))


def operation(job, name, args):
    # Request generation distinguishes a new user edit from redelivery.
    return identity([job["id"], job.get("generation", 0), name, args])


def graph(job):
    """Bind targets to observations by address rather than mutable row index."""
    work = job.get("work", [])
    reads = [
        (key(r["tool"], r["args"]), r["args"])
        for r in work
        if not restricted(r["tool"])
    ]
    graph = {}
    for row in work:
        name, args = row["tool"], row["args"]
        sid = key(name, args)
        deps = []
        if restricted(name):
            for read, lookup in reads:
                if (
                    args.get("mapId")
                    and args["mapId"] == lookup.get("mapId")
                    and lookup.get("eventId") in (None, args.get("eventId"))
                ) or (
                    args.get("enemyId")
                    and lookup.get("table") == "Enemies"
                    and args["enemyId"] == lookup.get("id")
                ):
                    deps.append(read)
        graph[sid] = list(dict.fromkeys(deps))
    return graph


def checkpoint(job):
    before = job.get("dependencies", {})
    next_graph = graph(job)
    job["dependencies"] = next_graph
    trace(
        job,
        "dependencies",
        retired=sorted(set(before) - next_graph.keys()),
        active=list(next_graph),
    )


def failed(job, name, args, reason):
    bound = any(r["tool"] == name and r["args"] == args for r in job.get("work", []))
    if not bound:
        return
    job.setdefault("blockedTargets", {})[key(name, args)] = reason[:180]


def resolved(job, name, args):
    job.get("blockedTargets", {}).pop(key(name, args), None)


def failure_key(job, name, args, reason, exc):
    # Unrelated new prose or a new tool call ID cannot reset a failed
    # relationship. Use the current user's generation, not the entire map.
    code = type(exc).__name__
    if name == "draft_quest":
        if "中间站" in reason or "角色顺序" in reason:
            code = "invalid_route"
        elif "奖励" in reason or "选项" in reason:
            code = "invalid_outcome"
        else:
            code = reason.split("。")[0][:110]
    elif isinstance(exc, OSError):
        code = "read_error"
    else:
        code = reason.split("。")[0][:110]
    return identity([job.get("generation", 0), target(name, args), code])


def status(job, steps):
    done = [key(r["tool"], r["args"]) for r in steps if r["status"] == "done"]
    return sorted(done)


def recheck_condition(turn):
    """Re-evaluate a changed predicate before dispatch, never after an edit."""
    j = turn.j
    u = j["understanding"]
    binding = u.get("condition")
    if (
        not binding
        or len(j["log"]) != turn.base
        or j.get("assignment")
        or turn.read_only
        or j.get("steering")
    ):
        return False
    from .contracts import STAT_KEYS
    from .store import check

    table = turn.p.db["Enemies"]
    i = binding["id"]
    check(i < len(table) and table[i] and table[i].get("id") == i, "条件目标已变化。")
    current = table[i]["params"][STAT_KEYS.index(binding["field"])]
    if current == binding["current"]:
        return False
    from .understand import understand
    from .taskplan import plan
    from .objectives import start

    text = j.get("activeText", j["text"])
    new = understand(turn.p, text, turn.book.data["aliases"])
    rows, ro = plan(turn.p, new, text)
    gate = new.get("condition")
    check(
        gate
        and all(
            gate[k] == binding[k]
            for k in ("id", "field", "operator", "threshold", "target")
        ),
        "条件已变化，请重新核对。",
    )
    j.update(
        understanding=new,
        work=rows,
        readOnly=ro,
        goals=[],
        observations=[],
        evidence=[],
        failures={},
        repairs=[],
        failedAttempts={},
        recentCalls=[],
    )
    new["readOnly"] = ro
    start(turn, revise=True)
    turn.align_tools()
    trace(j, "condition_changed", field=gate["field"], apply=gate["apply"])
    return True
