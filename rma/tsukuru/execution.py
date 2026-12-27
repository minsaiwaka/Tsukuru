"""Revision-bound execution plans for a model turn.

Adapted from the OpenAI Agents SDK run_loop NextStep dispatch and LangGraph
pregel/_retry.py's per-attempt write isolation (MIT, see THIRD_PARTY_NOTICES).
The plan only references server-derived rows. No model-provided executable
arguments, external actions or file writes are admitted into a batch.
"""

from copy import deepcopy
from dataclasses import dataclass
from enum import Enum
import re

from .contracts import goals_for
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
}
CONDITIONAL = re.compile(
    r"如果|假如|除非|满足.*才|若.{1,32}则|\b(if|unless|provided that)\b", re.I
)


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
    if CONDITIONAL.search(QUOTES.sub(" ", j.get("activeText", j["text"]))):
        return False
    edits = [r for r in j["work"] if r["tool"] in EDITORS]
    return (
        0 < len(edits) <= 12
        and len(j["work"]) <= 12
        and all(r["tool"] in LOOKUPS | EDITORS for r in j["work"])
        and all(r.get("goal") or r["tool"] == "revise_dialogue" for r in edits)
        and len({target_key(r) for r in edits}) == len(edits)
    )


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
        token = None
        # A failed validation may be a pre-existing defect this task repairs.
        if eligible(j) and not j["goals"] and len(edits) == len(goals_for(steps)):
            token = sha(dump([j["id"], p.rev, j["work"]]))[:16]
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
        del j["log"][turn.base :]
        raise


def recovery(p, j, name, error):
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
    return dict(action=action, failedTool=name, reason=error[:220], **state.view())
