"""Evaluate work separately from wording and choose a bounded next step."""

from __future__ import annotations

import json
import re

from .answer_checks import brief_result, validate_answer
from .contracts import goals_for
from .execution import (
    EDITORS,
    agenda,
)
from .review import assess
from .taskplan import VERIFY, gaps
from .understand import QUOTES


def obligations(turn, message, request_text, rows):
    j = turn.j
    stage = j["assignment"]
    issues = []
    from . import playintent

    if getattr(turn, "request_path", "") == "native_plugin" and not any(
        row["name"] == "draft_native_plugin" for row in j["log"][turn.base :]
    ):
        issues.append("尚未生成原生插件草稿。")
    if getattr(turn, "request_path", "") == "native_plugin" and turn.live:
        from .plugin_author import binding, next_call

        plan = binding(turn)
        if plan and next_call(turn, plan)[0]:
            issues.append("插件事件命令或实机验收尚未完成。")

    if turn.live or any(r["tool"] in playintent.ROUTES for r in j["evidence"]):
        failure = playintent.assess(turn)
        if failure:
            issues.append(failure)
    if (
        not stage
        and not rows
        and VERIFY.search(request_text)
        and getattr(turn, "request_path", "") != "native_plugin"
        and not playintent.request(turn)
    ):
        targets = [
            int(i)
            for i in re.findall(
                r"(?:地图|マップ|맵|\bmap|\bM)\s*#?\s*0*(\d+)", request_text, re.I
            )
        ]
        required = (
            "review_transfers"
            if re.search(r"传送|transfer", request_text, re.I)
            and re.search(
                r"全工程|所有地图|全地图|project.wide|all maps|all transfers",
                request_text,
                re.I,
            )
            else "review_events"
            if re.search(r"事件|传送|event|transfer", request_text, re.I)
            else "review_layers"
            if re.search("图层|地形|通行", request_text)
            else "audit"
        )
        request = j.get("understanding", {})
        ref = request.get("subject")
        kinds = request.get("intents", [])
        required_checks = []
        if ref and not request.get("createNpc"):
            if "route" in kinds:
                required_checks.append("route_trials")
            if "event" in kinds and (
                "route" not in kinds
                or re.search(
                    "奖励|回访|分支|重复|revisit|reward|branch", request_text, re.I
                )
            ):
                required_checks.append("explore_event")
        if required_checks:
            stage = dict(
                title="M{mapId} E{eventId}".format(**ref),
                requires=required_checks,
                mapIds=[ref["mapId"]],
            )
        else:
            stage = dict(
                requires=[required],
                mapIds=targets or request.get("mapIds") or [turn.p.focus],
            )
    if stage or j["goals"]:
        stage_issues, passed = assess(
            turn.p, stage or {}, j["evidence"], j["goals"], turn.base
        )
        issues.extend(stage_issues)
    if j.get("understanding", {}).get("missingTargets") and not j["assignment"]:
        issues.extend(
            "找不到事件 · M{mapId} E{eventId}".format(**v)
            for v in j["understanding"]["missingTargets"]
        )
    if not stage and j.get("understanding", {}).get("ambiguous") and not rows:
        issues.append("找到多个候选事件，请确认地图和事件编号。")
    if j.get("understanding", {}).get("unresolvedStep"):
        issues.append("请确认目标。" + j["understanding"]["unresolvedStep"][:200])
    if j["understanding"].get("quest") and not any(
        r["name"] == "draft_quest" for r in j["log"][turn.base :]
    ):
        issues.append("支线草稿尚未完成。")
    from .objectives import coverage

    issues.extend(coverage(j, turn.p))
    if rows:
        issues.extend(gaps(turn.p, rows, j["evidence"]))
    if len(j["log"]) > turn.base and not j["goals"] and not (stage or {}).get("checks"):
        issues.append("本轮修改缺少预先登记的验收条件。")
    if not stage:
        final = {
            (r["tool"], r["args"].get("mapId"), r["args"].get("eventId")): r
            for r in j["evidence"]
            if r["revision"] == turn.p.rev and not r.get("error")
        }
        for r in final.values():
            if any(
                row.get("verify") is False
                and row["tool"] == r["tool"]
                and row["args"] == r["args"]
                for row in rows
            ):
                continue
            if r["tool"] == "verify" and r.get("unchangedErrors"):
                continue
            if not r["passed"] and r["tool"] in (
                "rgss_playtest",
                "verify",
                "explore_event",
                "route_trials",
            ):
                issues.append(r["tool"] + " · " + r["reason"])
    if not j["assignment"] and len(j["log"]) == turn.base:
        requested = re.search(
            r"(?:修复|修好|修正|重设|修改|改到|改至).{0,60}(?:传送|落点)|(?:传送|落点).{0,30}(?:改到|改至|修好|修正)|(?:新建|添加|创建|写入|改成|新增|修改).{0,90}(草稿|NPC|事件|地图|图块|对白|角色)|(?:create|add|edit|change).{0,90}(?:event|map|npc|draft|tile)",
            request_text,
            re.I,
        )
        claimed = re.search(
            r"已(?:经)?(?:成功)?(?:新建|创建|写入|新增|修改|添加)|草稿(?:已|准备)|(?:created|edited|wrote|added) (?:a |the )?(?:map|event|npc|draft)",
            message.get("content") or "",
            re.I,
        )
        if claimed or (
            not j.get("readOnly")
            and (
                requested
                and not re.search(
                    r"如何|怎样|怎么|建议|方案|不要|how to|explain",
                    request_text,
                    re.I,
                )
            )
        ):
            issues.append("未检测到与任务对应的工程修改。")
    if j.get("todos") and any(t["status"] != "completed" for t in j["todos"]):
        issues.append("清单还有未完成的步骤，请核对实际结果并更新清单。")
    for entry in j["log"][turn.base :]:
        if entry["name"] == "draft_quest":
            from .questflow import verify_quest

            try:
                verify_quest(turn.p, entry["args"])
            except (ValueError, IndexError, KeyError, TypeError) as exc:
                issues.append("支线复验失败 · " + str(exc))
    issues += list(j["failures"].values())
    issues.extend(j.get("blockedTargets", {}).values())
    return stage, issues


def embedded_call(text):
    """A model emitting tool protocol in prose has not made a tool call."""
    if re.search(r"<(?:[|｜]+DSML[|｜]+|tool_call\b|function_call\b)", text, re.I):
        return True
    block = re.fullmatch(
        r"\s*(?:\x60{3}(?:json)?\s*)?(\{.*\}|\[.*\])(?:\s*\x60{3})?\s*", text, re.S
    )
    if not block:
        return False
    try:
        data = json.loads(block[1])
    except (ValueError, RecursionError):
        return False
    return any(
        isinstance(item, dict)
        and ("tool_calls" in item or {"name", "arguments"} <= item.keys())
        for item in (data if isinstance(data, list) else [data])
    )


def wording(turn, message, stage, issues, request_text, rows):
    j = turn.j
    answer = message.get("content") or ""
    if (
        not issues
        and getattr(turn, "request_path", "") == "native_plugin"
        and turn.language == "zh-CN"
    ):
        from .plugin_author import summary

        answer = summary(turn)
        j["messages"][-1] = dict(message, content=answer)
    if turn.live and not issues and turn.language == "zh-CN":
        from .playintent import report

        summary = report(turn)
        if summary:
            answer = summary
            j["messages"][-1] = dict(message, content=answer)
    if embedded_call(answer):
        # Never execute tool instructions embedded in text. A completed
        # read can still be reported solely from the current receipts.
        answer = ""
        if (
            not issues
            and j.get("readOnly")
            and not stage
            and not turn.live
            and turn.language == "zh-CN"
            and not turn.p.legacy
            and rows
            and agenda(turn.p, j).phase.value == "report"
        ):
            from .read_reports import read_report

            answer = read_report(turn.p, j) or ""
        if not issues and not stage and not turn.live and len(j["log"]) > turn.base:
            from .local_inference import checked_delivery

            answer = checked_delivery(turn) or ""
        j["messages"][-1] = dict(message, content=answer)
        if not answer:
            issues.append("请使用正式工具调用或直接交付结果。")
    if (
        not issues
        and j.get("readOnly")
        and not stage
        and not turn.live
        and turn.language in ("zh-CN", "en")
        and not re.search(
            r"建议|原因|为何|解释|推荐|策略|why|explain|suggest|strategy",
            j.get("activeText", j["text"]),
            re.I,
        )
    ):
        from .answer_checks import attribute_summary, battle_summary

        report = battle_summary(turn.p, j, turn.language == "en") or attribute_summary(
            turn.p, j, turn.language == "en"
        )
        if turn.language == "zh-CN" and not turn.p.legacy and not report:
            from .read_reports import METHOD, read_report, recall_report, shadow_report

            report = recall_report(j) or shadow_report(turn.p, j)

            # Validate factual claims before normalizing them. A how-to can
            # include illustrative coordinates unrelated to the real landing.
            from .answer_checks import TRIGGER_MISMATCH

            discrepancies = validate_answer(turn.p, j, answer, goals_for(rows))
            if METHOD.search(request_text) or not (
                set(discrepancies) - {TRIGGER_MISMATCH}
            ):
                report = report or read_report(turn.p, j)
        if j["understanding"].get("candidateList") and all(
            r["tool"] == "inspect_map" for r in rows
        ):
            report = "\n".join(
                f"M{r['mapId']:03} · {r['mapName']} · E{r['eventId']:03} · {r['name']} ({r['x']}, {r['y']})"
                for r in j["understanding"]["matches"]
            )
        if j["understanding"].get("condition") and turn.language == "zh-CN":
            from .read_reports import condition_report

            observed = condition_report(turn.p, j)
            if observed:
                report = observed
            else:
                issues.append("缺少与当前条件一致的属性读数。")
        if report:
            answer = report
            j["messages"][-1] = dict(message, content=report)
    if (
        (j.get("sessionFacts") or j.get("retiredFacts"))
        and j.get("readOnly")
        and not rows
        and not stage
        and not j.get("steered")
    ):
        retired = j.get("retiredFacts", [])
        facts = sorted(
            j.get("sessionFacts", [])
            + [dict(v, value="已撤销，暂无新设定") for v in retired],
            key=lambda x: x.get("questionOffset", 0),
        )
        if re.search(
            r"确认|约定|设定|定稿|定下|拍板|决定|回忆", request_text
        ) and not re.search("为何|为什么|来源|哪轮|解释|比较|冲突|历史", request_text):
            if (
                not all(str(f["value"]) in answer for f in facts)
                or retired
                or (
                    "会话确认" in answer
                    or "questionOffset" in answer
                    or "userTurn" in answer
                    or re.search(r'"(?:key|value)"\s*:', answer)
                )
                and not re.search(r"json|结构化", request_text, re.I)
            ):
                answer = "\n".join(f"{f['key']} · {f['value']}" for f in facts)
                j["messages"][-1] = dict(message, content=answer)
    if not issues and j.get("readOnly") and not stage and turn.language == "zh-CN":
        from .art_direction import TOPICS, topics

        if (
            "scroll" in topics(request_text)
            and re.search("建议|怎么|如何", request_text)
            and not re.search(
                "实测|工程中|检查|素材|截图|阴影|图块|遮挡|测量", request_text
            )
            and all(r["tool"] == "review_layers" for r in rows)
        ):
            answer = TOPICS["scroll"][1]
            j["messages"][-1] = dict(message, content=answer)
    reporting = validate_answer(turn.p, j, answer, goals_for(rows))
    # Repair only the final wording, never a failed action or an
    # unmet obligation. Recheck the replacement before accepting it.
    if reporting and not issues and j["repairs"] and not stage and not turn.live:
        fixed = None
        if j["readOnly"] and not goals_for(rows):
            from .answer_checks import recover_reads

            fixed = recover_reads(turn.p, j, turn.language)
        elif (
            reporting in j["repairs"]
            and len(j["log"]) > turn.base
            and goals_for(rows)
            and all(
                row["tool"] in EDITORS
                or row["tool"] == "inspect_map"
                and row.get("transfer")
                for row in rows
            )
        ):
            fixed = brief_result(turn.p, j, turn.language, repair=True)
        if fixed and not validate_answer(turn.p, j, fixed, goals_for(rows)):
            turn.emit(dict(type="decision", action="repair", issues=reporting))
            answer = fixed
            j["messages"][-1] = dict(message, content=fixed)
            reporting = []
    issues.extend(reporting)
    issues = list(dict.fromkeys(issues))
    if not answer.strip():
        issues.append("模型未返回结果。")
    if answer.startswith("[NEED_INPUT]"):
        issues.append("需要补充信息。")
    return answer, issues


def retry_allowed(turn, answer, issues):
    """Permit a new attempt after progress without looping on the same failure."""
    j = turn.j
    if issues and turn.live and getattr(turn, "request_path", "") == "playtest":
        from .playintent import ROUTES

        if any(
            r["tool"] in ROUTES
            and r["revision"] == turn.p.rev
            and not r.get("error")
            and not r["passed"]
            for r in j["evidence"]
        ):
            return False
    if (
        not issues
        or answer.startswith("[NEED_INPUT]")
        or turn.round >= turn.limit
        or j.get("effect")
        or j.get("steering")
        or len(j["repairs"]) >= 4
    ):
        return False
    plan = agenda(turn.p, j)
    if (
        plan.phase.value == "clarify"
        or j.get("recovery", {}).get("action") == "stop_unauthorized"
    ):
        return False
    # A change in model prose or in tool-call IDs is not progress.
    from .progress import status

    milestone = status(j, plan.steps)
    history = j.setdefault("repairProgress", [])
    prior = [item for item in history if item["done"] == milestone]
    key = sorted(issues)
    if len(prior) >= 2 or any(item["issues"] == key for item in prior):
        return False
    history.append(dict(done=milestone, issues=key))
    return True


def decide(turn, message):
    j = turn.j
    request_text = QUOTES.sub(" ", j.get("activeText", j["text"]))
    rows = j.get("work", [])
    stage, issues = obligations(turn, message, request_text, rows)
    answer, issues = wording(turn, message, stage, issues, request_text, rows)
    if stage or issues:
        retry = retry_allowed(turn, answer, issues)
        turn.emit(
            dict(
                type="decision",
                action="repair" if retry else "hold" if issues else "accept",
                issues=issues,
            )
        )
        if retry:
            j["repairs"].append(issues)
            # Reject the provisional reply. Attach feedback to the next
            # request's validation context, never to the user's words.
            j["messages"].pop()
            j["correction"] = issues
            turn.save()
            return turn.state()
    if not issues and len(j["log"]) > turn.base:
        direct = not re.search(
            "原因|为什么|详细|方案|同时查|再查|并查|还要|另外|对比|建议|说明|验证|列出|解释|show|compare|explain|detail",
            request_text,
            re.I,
        )
        answer = brief_result(turn.p, j, turn.language, repair=direct) or answer
    elif not issues and j.get("readOnly"):
        from .answer_checks import route_summary

        if j["understanding"].get("followUp"):
            answer = route_summary(turn.p, j, turn.language) or answer
    from .objectives import trace

    trace(j, "delivery", remaining=len(issues), changes=len(j["log"]) - turn.base)
    j["issues"] = issues
    if answer.startswith("[NEED_INPUT]"):
        j["answer"] = answer.removeprefix("[NEED_INPUT]").strip() or "请补充任务信息。"
    else:
        j["answer"] = answer if not issues else "阶段未通过\n" + "\n".join(issues)
    turn.save()
    return turn.state()
