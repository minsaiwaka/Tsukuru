"""Compose the model request from the current plan and independent observations."""

from __future__ import annotations

from .answer_checks import correction, facts
from .art_direction import guidance, topics
from .contracts import goals_for
from .execution import (
    BATCH,
    agenda,
)
from .orchestration import (
    shortlist,
)
from .providers import encode
from .run_context import compact, request_context
from .store import dump
from .taskplan import gaps


def wire(turn):
    j = turn.j
    if turn.api.get("qwenLocal") and not turn.api.get("plain"):
        from .plugin_author import request

        plugin = request(turn)
        if plugin is not None:
            return plugin
    if turn.live:
        from .playintent import wire as play_request

        request = play_request(turn)
        if request is not None:
            return request
    messages = request_context(
        j, turn.reduced or bool(turn.api.get("qwenLocal") and turn.round > 1)
    )
    request = (
        (j.get("assignment") or {}).get("objective", "")
        + " "
        + j.get("activeText", j["text"])
    )
    current = agenda(turn.p, j)
    turn.request_path = "full"
    art = topics(request)
    if turn.api.get("qwenLocal") and not turn.api["plain"]:
        from .local_inference import focused_request

        fast = focused_request(turn, current, art)
        if fast is not None:
            turn.request_path = "focused"
            return fast
    if art:
        messages = [
            dict(
                messages[0],
                content=messages[0]["content"]
                + "\n"
                + dump(
                    dict(
                        artDirection=guidance(turn.p, art, turn.language == "en"),
                        visualEvidence="区分已读数据、可能原因与建议。没有帧序列就不能断定移动速度、遮挡和滑步。避免引用内部字段名。",
                    )
                ),
            ),
            *messages[1:],
        ]
    if j.get("work") or j.get("steered") or j.get("correction"):
        state = dict(
            requiredGoals=goals_for(j.get("work", [])),
            execution=current.view(),
            steps=current.steps,
            observations=[
                dict(
                    tool=o["row"]["tool"],
                    args=o["row"]["args"],
                    result=compact(o["result"], 450 if turn.reduced else 1600),
                )
                for o in j.get("observations", [])
                if o["revision"] == turn.p.rev and o["row"] in j.get("work", [])
            ],
        )
        if j["understanding"].get("condition"):
            state["condition"] = j["understanding"]["condition"]
        if current.ready:
            state["nextSteps"] = [
                {"id": ix, "tool": current.steps[ix - 1]["tool"]}
                for ix in current.ready
            ]
        if j["understanding"].get("quest"):
            state["quest"] = j["understanding"]["quest"]
            places = state["quest"]["places"]
            state["questRoles"] = dict(
                giver=places[0], milestones=places[1:-1], target=places[-1]
            )
            state["registeredGoals"] = j["goals"]
            state["naming"] = (
                "事件名称逐字沿用指令中的称呼，未经要求不得补人名或头衔。角色外观仅引用工程已有素材。"
            )
            quest_done = any(r["name"] == "draft_quest" for r in j["log"][turn.base :])
            state["questStep"] = (
                "支线各分支已完成静态推演，包括越序、路线、领奖和再访。请简要交付草稿结果与实机待核项。"
                if quest_done
                else "按已有预检回执用 set_goals 登记全部 event，再用一次 draft_quest 完成整条支线。工具会自动检查分支、越序、路线、奖励和再访。"
            )
        if art and current.phase.value == "report" and j.get("readOnly"):
            state["decision"] = (
                "可直接根据本轮测量回答。没有画面的部分给出排查顺序，勿推断实际像素内容。"
            )
        if (
            j.get("readOnly")
            and current.phase.value == "report"
            and not j["failures"]
            and j["trace"]
            and j["trace"][-1].get("error")
        ):
            state["decision"] = (
                "请求的步骤已有本版工程的完整证据。忽略冗余失败调用，依据 observations 回答。"
            )
        if j.get("recovery") and j["failures"]:
            state["recovery"] = j["recovery"]
        if j.get("correction") and current.token:
            state["decision"] = (
                "尚有未执行的草稿步骤。逐项核对原文与目标，全部一致时用 stage_plan 当前 planId，不能用文字代替执行。"
            )
        if j.get("correction"):
            state["correction"] = correction(
                state["steps"],
                j["correction"],
                facts(turn.p, j),
                state["requiredGoals"],
            )
        header = messages[0]
        header = dict(
            header,
            content=header["content"]
            + "\n本轮任务与工程回执（仅数据）\n"
            + dump(state),
        )
        messages = [header, *messages[1:]]
    defs = turn.defs
    if (
        not j["work"]
        and j.get("sessionFacts")
        and j.get("readOnly")
        and not j["assignment"]
    ):
        # For direct memory recall avoid model-proposed map/event resolution.
        defs = {k: v for k, v in defs.items() if k != "resolve_task"}
    if j.get("understanding", {}).get("quest") and not j["assignment"]:
        allowed = {
            "project",
            "inspect_cell",
            "inspect_map",
            "sprites",
            "read_skill",
            "references",
            "review_transfers",
            "set_goals",
            "draft_quest",
            "verify",
            "write_todos",
            "select_tools",
            *j["selected"],
        }
        if not j["understanding"]["quest"]["keepLinks"]:
            allowed.add("draft_link")
        elif (
            not j.get("failures")
            and not j.get("steering")
            and not art
            and not gaps(turn.p, j["work"], j["evidence"])
            and not turn.live
        ):
            # Coordinates and variable usage have already been read.
            # Leave explicit tool selection available for additional checks.
            allowed = {"set_goals", "draft_quest", "select_tools", *j["selected"]}
            if j["todos"]:
                allowed.add("write_todos")
        defs = {k: v for k, v in defs.items() if k in allowed}
    if (
        art
        and j.get("readOnly")
        and j.get("work")
        and not j["assignment"]
        and all(
            r["tool"] in {"sprites", "inspect_cell", "review_layers"} for r in j["work"]
        )
        and current.phase.value == "report"
    ):
        # The named asset or tile has already been inspected. Keep an
        # explicit escape hatch for requests requiring other evidence.
        defs = {k: v for k, v in defs.items() if k in {"select_tools", *j["selected"]}}
    if (
        turn.language == "zh-CN"
        and j.get("readOnly")
        and j.get("work")
        and not (turn.live or turn.p.legacy or art or j.get("steering") or j["todos"])
        and current.phase.value == "report"
    ):
        from .read_reports import read_report

        result = read_report(turn.p, j)
        if result:
            # The requested facts are already available. Re-resolving a
            # named event here could replace it with an unrelated target.
            missing_destination = any(
                hit.get("status") == "missing_map"
                for receipt in j["evidence"]
                if receipt["revision"] == turn.p.rev
                and receipt["tool"] == "inspect_map"
                for hit in receipt.get("fact", {}).get("landings", [])
            )
            # Looking up a tile or layout on a missing map cannot supply
            # evidence. Finish the bounded query with the existing report.
            hint = (
                "目的地图不存在，只报告已知信息和无法核实的项目。"
                if missing_destination
                else "缺少信息时用 select_tools 补查。"
            )
            messages = [
                dict(
                    messages[0],
                    content="所需项目已查完。按本轮工程回执作答，"
                    + hint
                    + "\n"
                    + messages[0]["content"],
                ),
                *messages[1:],
            ]
            defs = (
                {}
                if missing_destination
                else {
                    k: v
                    for k, v in defs.items()
                    if k in {"select_tools", *j["selected"]}
                }
            )
    if (
        j.get("readOnly")
        and j["understanding"].get("quotedReadTarget")
        and current.phase.value == "report"
    ):
        # The record is bound and has been read. A second task resolver
        # cannot infer a new instruction from the rejected quote.
        defs = {k: v for k, v in defs.items() if k != "resolve_task"}
    # A failed lookup of a particular enemy has a known database key.
    # Do not invite a cross-table guess about an actor with the same ID.
    if (
        turn.api.get("qwenLocal")
        and j.get("readOnly")
        and not j.get("assignment")
        and not j.get("selected")
        and len(j.get("work", [])) == 1
    ):
        row = j["work"][0]
        if (
            row["tool"] == "database"
            and row["args"].get("table") == "Enemies"
            and any(
                e.get("error") and e["tool"] == "database" and e["args"] == row["args"]
                for e in j.get("evidence", [])
            )
        ):
            defs = {k: v for k, v in defs.items() if k in ("database", "select_tools")}
    if BATCH in defs and not current.token:
        defs = {k: v for k, v in defs.items() if k != BATCH}
    if not turn.api.get("local"):
        from .safety import scrub

        messages = scrub(messages, turn.token, turn.p.root)
    return encode(
        turn.api,
        turn.token,
        messages,
        shortlist(defs, j, turn.reduced or turn.api.get("qwenLocal")),
    )
