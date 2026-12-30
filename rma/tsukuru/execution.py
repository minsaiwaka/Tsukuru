"""Revision-bound execution plans for a model turn.

Adapted from the OpenAI Agents SDK run_loop NextStep dispatch and LangGraph
pregel/_retry.py's per-attempt write isolation (MIT, see THIRD_PARTY_NOTICES).
The plan only references server-derived rows. No model-provided executable
arguments, external actions or file writes are admitted into a batch.
"""

import re
from copy import deepcopy
from dataclasses import dataclass
from enum import Enum

from .contracts import contains, goals_for
from .orchestration import restricted
from .semantics import QUOTES
from .store import check, dump, sha
from .taskplan import check_row

BATCH = "stage_plan"
EDITORS = {"revise_dialogue", "draft_foe", "revise_event"}
LOOKUPS = {
    "inspect_map",
    "route_trials",
    "references",
    "explore_event",
    "battle_trials",
    "database",
    "sprites",
    "inspect_cell",
    "review_layers",
    "review_events",
    "review_transfers",
    "audit",
}
CONDITIONAL = re.compile(
    r"如果|假如|除非|满足.*才|若.{1,32}则|\b(if|unless|provided that)\b", re.I
)


EVIDENCE = {
    "route": "route_trials",
    "dialogue": "inspect_map",
    "inspect": "inspect_map",
    "transfer": "inspect_map",
    "revisit": "explore_event",
}


def prior_target(understanding, rows, instruction):
    """A correction can refer to the sole matching slot in a mixed task."""
    from .orchestration import intents

    requested = set(intents(QUOTES.sub(" ", instruction)))
    names = {EVIDENCE[k] for k in requested if k in EVIDENCE}
    if "transfer" in requested:
        names.add("revise_event")
    if "dialogue" in requested:
        names.add("revise_dialogue")
    matches = {
        (r["args"].get("mapId"), r["args"].get("eventId"))
        for r in rows
        if r["tool"] in names
        and (
            r["tool"] != "inspect_map"
            or bool(r.get("transfer")) == ("transfer" in requested)
        )
    }
    if len(matches) == 1:
        return next(
            (
                v
                for v in understanding.get("matches", [])
                if (v["mapId"], v["eventId"]) in matches
            ),
            None,
        )


def resolve_schema():
    from .tools import definition

    part = definition(
        "",
        "",
        {
            "source": dict(type="string", minLength=1, maxLength=600),
            "intent": dict(
                type="string",
                enum=[
                    *EVIDENCE,
                    "switch",
                    "variable",
                    "enemy",
                    "battle",
                    "audit",
                    "tile",
                ],
            ),
        },
        ["source", "intent"],
    )
    return definition(
        "resolve_task",
        "按问题拆分只读步骤，一问一项。同一对象问多个问题时也逐项列出。source 逐字摘取只含该目标的用户原文。intent 按所需证据选择：route 行走距离或可达性，dialogue 说的话，transfer 场所移动的去向，revisit 再次交互或能否重复获得，inspect 用于一般属性，switch/variable 查引用，enemy 查数值，tile 查格子，battle 查模拟，audit 检查工程。自动核对工程并执行。",
        dict(
            parts=dict(type="array", items=part["parameters"], minItems=1, maxItems=12)
        ),
        ["parts"],
    )


def resolve_parts(p, j, parts, aliases):
    from .understand import understand

    current = j.get("activeText", j["text"])
    mask = QUOTES.sub(lambda m: " " * len(m[0]), current)
    work = list(j.get("work", []))
    from .semantics import bound_reference

    for item in parts:
        source = item["source"].strip()
        check(
            source and source in mask, "步骤必须逐字引用当前指令，不能取自对白或历史。"
        )
        intent = item["intent"]
        parsed = understand(p, source, aliases)
        if intent not in EVIDENCE:
            from .taskplan import plan

            allowed = {
                "switch": "references",
                "variable": "references",
                "enemy": "database",
                "battle": "battle_trials",
                "audit": "audit",
                "tile": "inspect_cell",
            }
            rows, _ = plan(p, parsed, source)
            rows = [
                r
                for r in rows
                if r["tool"] == allowed[intent]
                and not restricted(r["tool"])
                and (
                    intent not in ("switch", "variable")
                    or r["args"].get("kind") == intent
                )
            ]
            check(rows, "该步骤的原文缺少可核对的对象或参数。")
            for r in rows:
                if r not in work:
                    work.append(r)
            continue
        ref = bound_reference(parsed, j.get("understanding", {}), mask, source)
        check(
            ref,
            "需要唯一的工程事件。",
        )
        args = dict(mapId=ref["mapId"], eventId=ref["eventId"])
        name = EVIDENCE[intent]
        if intent == "inspect":
            from .understand import event_capabilities

            # A landing cannot be established from a summary alone.
            if "transfer" in event_capabilities(p, ref):
                intent = "transfer"
        row = dict(tool=name, args=args, verify=False)
        if intent == "transfer":
            row["transfer"] = True
        if not any(
            r["tool"] == name
            and r["args"] == args
            and (not row.get("transfer") or r.get("transfer"))
            for r in work
        ):
            work.append(row)
    check(len(work) <= 12, "请减少本轮步骤。")
    return work


def schedule(calls, j):
    # A missing goal registration is the only dependency that may move
    # before a draft. Preserve the relative order of all edits and reads.
    names = [call["function"]["name"] for call in calls]
    if (
        not j["goals"]
        and names.count("set_goals") == 1
        and set(names) <= (EDITORS | {"set_goals", "draft_quest", "draft_event"})
    ):
        calls.insert(0, calls.pop(names.index("set_goals")))
    return calls


def complete_args(p, j, name, args):
    """Restore omitted fields only from one open, non-conflicting bound row."""
    if (
        (not args and name not in LOOKUPS)
        or j.get("assignment")
        or name not in LOOKUPS | EDITORS
    ):
        return args
    if name in EDITORS and (not eligible(j) or not j["goals"]):
        return args
    options = [
        row["args"]
        for row in j.get("work", [])
        if row["tool"] == name
        and len(args) < len(row["args"])
        and contains(row["args"], args)
        and check_row(p, row, j["evidence"]) == "missing"
    ]
    return deepcopy(options[0]) if len(options) == 1 else args


class Phase(str, Enum):
    CLARIFY = "clarify"
    INSPECT = "inspect"
    EDIT = "edit"
    VALIDATE = "validate"
    RECOVER = "recover"
    REPORT = "report"


@dataclass(frozen=True)
class Agenda:
    phase: Phase
    steps: list
    ready: list
    token: str | None

    def view(self):
        data = dict(phase=self.phase.value, ready=self.ready)
        if self.token:
            data["planId"] = self.token
        return data


def target_key(r):
    a = r["args"]
    if r["tool"] == "draft_foe":
        return ("enemy", a["enemyId"])
    return ("command", a["mapId"], a["eventId"], a["page"], a["line"])


def eligible(j):
    from .objectives import coverage

    if coverage(j):
        return False
    if not j.get("work") or j.get("assignment") or j.get("readOnly") or j.get("effect"):
        return False
    request = j.get("understanding", {})
    if any(
        request.get(k)
        for k in (
            "missingMaps",
            "missingEvent",
            "unresolvedStep",
            "ambiguous",
            "partial",
            "createNpc",
        )
    ):
        return False
    edits = [r for r in j["work"] if r["tool"] in EDITORS]
    if CONDITIONAL.search(QUOTES.sub(" ", j.get("activeText", j["text"]))):
        # Only the exact single-field patch bound by the predicate parser.
        rule = request.get("condition") or {}
        if not (
            rule.get("apply")
            and not j.get("steered")
            and len(j["work"]) == len(edits) == 1
            and edits[0]["tool"] == "draft_foe"
            and edits[0]["args"].get("enemyId") == rule["id"]
            and edits[0].get("changes")
            == [dict(field=rule["field"], before=rule["current"], after=rule["target"])]
        ):
            return False
    return (
        0 < len(edits) <= 12
        and len(j["work"]) <= 12
        and all(r["tool"] in LOOKUPS | EDITORS for r in j["work"])
        and all(r.get("goal") or r["tool"] == "revise_dialogue" for r in edits)
        and len({target_key(r) for r in edits}) == len(edits)
    )


def retain_independent_reads(j, before, after, edits):
    """Carry only data known to be unchanged. Movement invalidates the entire
    route graph and reward traces, including downstream maps."""
    if before.rev == after.rev or not edits or not set(edits) <= EDITORS:
        return

    def valid(name, args):
        if name == "database":
            table = args.get("table")
            return table in before.db and before.db[table] == after.db.get(table)
        if name in {"route_trials", "inspect_cell"}:
            return edits == {"draft_foe"}
        if name == "inspect_map" and edits == {"draft_foe"}:
            return True
        return False

    for record in j["evidence"]:
        if (
            record["revision"] == before.rev
            and record.get("passed")
            and not record.get("error")
            and valid(record["tool"], record["args"])
        ):
            record["revision"] = after.rev
    for obs in j.get("observations", []):
        row = obs["row"]
        if obs["revision"] == before.rev and valid(row["tool"], row["args"]):
            obs["revision"] = after.rev


def agenda(p, j):
    """Recompute dependencies from the actual draft, including after resume."""
    steps = []
    reads = []
    edits = []
    failed = []
    for i, r in enumerate(j.get("work", []), 1):
        status = check_row(p, r, j["evidence"])
        steps.append(dict(r, id=i, status=status))
        if status == "done":
            continue
        if restricted(r["tool"]):
            edits.append(i)
        elif status == "failed":
            failed.append(i)
        else:
            reads.append(i)
    u = j["understanding"]
    if any(
        u.get(k)
        for k in (
            "unresolvedStep",
            "missingMaps",
            "missingEvent",
            "ambiguous",
            "partial",
        )
    ):
        return Agenda(Phase.CLARIFY, steps, [], None)
    if reads:
        return Agenda(
            Phase.VALIDATE if j.get("goals") else Phase.INSPECT, steps, reads, None
        )
    if edits:
        from .progress import key

        unresolved = set(j.get("blockedTargets", {}))
        for step in steps:
            if step["status"] == "done":
                unresolved.discard(key(step["tool"], step["args"]))
        deps = j.get("dependencies", {})
        blocked = [
            i
            for i in edits
            if unresolved.intersection(
                deps.get(key(steps[i - 1]["tool"], steps[i - 1]["args"]), ())
            )
        ]
        if blocked:
            return Agenda(Phase.RECOVER, steps, blocked, None)
        token = None
        # A failed validation may be a pre-existing defect this task repairs.
        if eligible(j) and not j["goals"] and len(edits) == len(goals_for(steps)):
            token = sha(dump([j["id"], j.get("generation", 0), p.rev, j["work"]]))[:16]
        return Agenda(Phase.EDIT, steps, edits, token)
    if failed or j.get("failures"):
        return Agenda(Phase.RECOVER, steps, failed, None)
    return Agenda(Phase.REPORT, steps, [], None)


def batch_schema():
    return dict(
        name=BATCH,
        description="按当前 planId 执行全部已核对的草稿步骤，自动登记目标。不可与 set_goals 或其他写操作混用。",
        parameters=dict(
            type="object",
            properties=dict(planId=dict(type="string", minLength=16, maxLength=16)),
            required=["planId"],
            additionalProperties=False,
        ),
    )


async def stage_plan(turn, token):
    """Publish one in-memory checkpoint on success. Restore it even on cancellation."""
    j = turn.j
    plan = agenda(turn.p, j)
    check(plan.token and token == plan.token, "计划已失效。请读取最新步骤。")
    check(not j["steering"] and len(j["log"]) == turn.base, "本轮已变化，请重新核对。")
    prior = turn.p
    old_goals = j["goals"]
    prior_ops = deepcopy(j.get("operations", {}))
    prior_reads = {key: deepcopy(j.get(key)) for key in ("observations", "evidence")}
    try:
        await turn.dispatch("set_goals", dict(goals=deepcopy(goals_for(j["work"]))))
        applied = []
        for ix in plan.ready:
            turn.state()
            check(not j["steering"], "用户已更正指令。")
            step = plan.steps[ix - 1]
            name = step["tool"]
            check(name in EDITORS, "计划含不支持的操作。")
            result = await turn.dispatch(name, deepcopy(step["args"]))
            check(not result.get("error"), "步骤执行失败。")
            applied.append(dict(id=ix, tool=name, summary=result.get("summary", "")))
        turn.state()
        check(not j["steering"], "用户已更正指令。")
        check(
            all(
                check_row(turn.p, s, []) == "done"
                for s in plan.steps
                if s["tool"] in EDITORS
            ),
            "整批回读不符。",
        )
        if turn.p.legacy:
            turn.p.outputs()
        return dict(
            delivery="draft", writtenToDisk=False, applied=applied, changes=len(applied)
        )
    except BaseException:
        turn.p = prior
        j["goals"] = old_goals
        j["operations"] = prior_ops
        for key, items in prior_reads.items():
            if items is not None:
                j[key] = items
        del j["log"][turn.base :]
        raise


def recovery(p, j, name, error, args=None, *, cause=None):
    """Give typed, bounded routes back to the outstanding work."""
    state = agenda(p, j)
    if state.phase == Phase.CLARIFY:
        action = "ask_user"
    elif j.get("readOnly") and restricted(name):
        action = "inspect_only"
    elif name == BATCH:
        action = "inspect_target"
    elif state.token:
        action = "use_current_plan"
    elif state.phase == Phase.EDIT and j.get("goals"):
        action = "resume_missing_only"
    else:
        action = "check_arguments"
    from .progress import failure_key

    signature = failure_key(j, name, args, error, cause)
    attempts = j.setdefault("failedAttempts", {})
    attempts[signature] = attempts.get(signature, 0) + 1
    from .safety import ScopeDenied, ToolUnavailable

    if isinstance(cause, (ScopeDenied, PermissionError)) or (
        j.get("readOnly") and restricted(name)
    ):
        action = "stop_unauthorized"
    elif isinstance(cause, ToolUnavailable):
        action = (
            "list_capabilities"
            if attempts[signature] == 1
            else "inspect_alternative_or_stop"
        )
    elif attempts[signature] > 1:
        action = "inspect_alternative_or_stop"
    return dict(
        action=action,
        failedTool=name,
        attempt=attempts[signature],
        reason=error[:220],
        **state.view(),
    )
