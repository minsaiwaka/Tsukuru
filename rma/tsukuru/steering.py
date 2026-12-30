"""Rebind corrections to the active task, withdrawing stale drafts and authorizations."""

from __future__ import annotations

import json
import re

from .art_direction import topics
from .contracts import goals_for
from .orchestration import (
    FORGE,
    FORGE_TOOLS,
    restricted,
)
from .store import dump
from .taskplan import plan
from .understand import QUOTES, understand, valid_ref


def replan(turn):
    j = turn.j
    instruction = "\n".join(j["steering"])
    from .handoff import revise

    scoped = revise(turn, instruction)
    old = j.get("understanding", {})
    antecedent = old.get("subject")
    if not antecedent and not j["assignment"]:
        from .execution import prior_target

        antecedent = prior_target(old, j.get("work", []), instruction)
    refinement = understand(
        turn.p,
        instruction,
        turn.book.data["aliases"],
        [
            dict(
                role="assistant",
                subject=antecedent,
                targets=old.get("matches", []),
            )
        ],
        old.get("selected"),
    )
    for stale in (
        "failedReads",
        "failedAttempts",
        "recovery",
        "unavailable",
        "repairProgress",
    ):
        j.pop(stale, None)
    j["operations"] = {}
    j["steered"] = True
    j["repairs"] = []
    j.pop("correction", None)
    j.pop("recovery", None)

    if FORGE.search(QUOTES.sub(" ", "\n".join(j["steering"]))):
        enabled = "forge" in refinement["intents"]
        turn.set_forge(enabled)
        j["forgeEnabled"] = enabled
        if not enabled:
            j["selected"] = [k for k in j["selected"] if k not in FORGE_TOOLS]
    stop_edits = bool(
        re.fullmatch(
            r"\s*(?:请|先|暂时|这次|本轮)*(?:取消|停下|撤销|停止|算了|别做了|不要了|cancel|stop|undo)(?:本轮|这次|所有|全部|的|操作|修改|改动|任务|草稿|编辑|吧|了|[。！!.\s])*",
            QUOTES.sub(" ", instruction),
            re.I,
        )
    )
    j["explicitReadOnly"] = (
        stop_edits
        or j.get("explicitReadOnly", j.get("readOnly", False))
        or refinement["readOnly"]
    )
    j["readOnly"] = j["explicitReadOnly"] or j.get("readOnly", False)
    redirected = bool(
        re.search(
            r"改成|改为|改到|改至|调到|调整为|设为|换成|改用|不对|说错|更正|弄错了|改一下|换一个|改查|先别|取消|instead|rather than|wrong target",
            QUOTES.sub(" ", instruction),
            re.I,
        )
    )
    additive = bool(
        re.search(
            r"另外|还要|顺便|追加|也把|also|as well|in addition",
            QUOTES.sub(" ", instruction),
            re.I,
        )
    )
    if (
        not scoped
        and (
            j["readOnly"]
            or redirected
            and (
                topics(instruction)
                or "quest" in refinement["intents"]
                or valid_ref(turn.e.project, refinement.get("subject"))
                or "battle" in refinement["intents"]
                or any(
                    refinement.get(k)
                    for k in (
                        "missingMaps",
                        "ambiguous",
                        "missingEvent",
                        "partial",
                        "multiple",
                    )
                )
            )
            and not j["assignment"]
            or not j["assignment"]
            and goals_for(j.get("work", []))
            and additive
        )
        and len(j["log"]) > turn.base
    ):
        turn.p = turn.e.project.fork()
        j["log"] = j["log"][: turn.base]
        j["goals"] = []
        j["todos"] = []
        j["failures"] = {}
        j["evidence"] = []
        j["observations"] = []
        turn.emit(dict(type="status", label="已撤回本轮修改，按新指令继续。"))
    j["recentCalls"] = []
    j["loopWarnings"] = 0
    if scoped:
        j["readOnly"] = False
    elif stop_edits:
        j.update(
            work=[],
            goals=[],
            todos=[],
            failures={},
            activeText=instruction,
            understanding=refinement,
        )
    elif (
        topics(instruction)
        or "quest" in refinement["intents"]
        or "battle" in refinement["intents"]
        or any(
            refinement.get(k)
            for k in (
                "subject",
                "ambiguous",
                "multiple",
                "missingMaps",
                "missingEvent",
                "partial",
            )
        )
    ):
        j["understanding"] = refinement
        j["previousText"] = j.get("activeText", j["text"])
        j["activeText"] = instruction
        if not j["assignment"] and not turn.api["plain"]:
            rows, readonly = plan(turn.p, refinement, instruction)
            if goals_for(rows) and not j["explicitReadOnly"]:
                j["readOnly"] = False
            elif readonly:
                j["readOnly"] = True
            if additive and not any(
                refinement.get(k)
                for k in (
                    "unresolvedStep",
                    "missingMaps",
                    "ambiguous",
                    "missingEvent",
                    "partial",
                )
            ):
                if not j["explicitReadOnly"] and goals_for(j.get("work", [])):
                    j["readOnly"] = False
                j["goals"] = []
                j["failures"] = {}
                j["activeText"] = j.get("previousText", j["text"]) + "\n" + instruction
                rows = [
                    *j.get("work", []),
                    *[r for r in rows if r not in j.get("work", [])],
                ]
                refinement["requestedEffects"] = [
                    *old.get("requestedEffects", []),
                    *refinement.get("requestedEffects", []),
                ]
                for v in old.get("matches", []):
                    if v not in refinement["matches"]:
                        refinement["matches"].append(v)
            elif len(j["log"]) == turn.base:
                j["goals"] = []
                j["failures"] = {}
                j["todos"] = []
            j["work"] = rows
    elif refinement["intents"]:
        intent = j.setdefault("understanding", {})
        intent["intents"] = list(
            dict.fromkeys(intent.get("intents", []) + refinement["intents"])
        )
    j["readOnly"] = turn.read_only or j["readOnly"]
    if j["readOnly"]:
        j["work"] = [r for r in j.get("work", []) if not restricted(r["tool"])]
    j["understanding"]["readOnly"] = j["readOnly"]
    from .objectives import start

    start(turn, revise=True)
    turn.align_tools()
    # Replace stale target and tool names in the system payload on steering.
    system = j["messages"][0]["content"]
    prefix, _, raw = system.rpartition("\n")
    info = json.loads(raw)
    info.update(
        understanding=j["understanding"],
        availableTools=[
            k
            for k in turn.defs
            if not turn.api["plain"] and not (j["readOnly"] and restricted(k))
        ],
    )
    j["messages"][0]["content"] = prefix + "\n" + dump(info)
    j["messages"].append(dict(role="user", content=instruction))
    j["steering"] = []
