"""Scope steering, preserve confirmed context and check serialized draft outputs."""

import json
import re
from pathlib import Path

from .contracts import goals_for
from .execution import EDITORS
from .review import goal_met
from .semantics import QUOTES
from .understand import valid_ref


def anchors(history, confirmed=False, query="", *, withdrawn=None):
    """Refer back to prior user decisions, never promote model prose to active instructions."""
    from unicodedata import normalize

    from .memory import select_decisions

    kept = {}
    turn_number = 0
    for i, m in enumerate(history):
        if m.get("role") != "user":
            continue
        turn_number += 1
        if confirmed:
            reply = history[i + 1] if i + 1 < len(history) else {}
            if (
                reply.get("role") != "assistant"
                or reply.get("failed")
                or reply.get("delivery") in ("已放弃", "已撤销")
                or reply.get("state") in ("失败", "未完成")
            ):
                continue
        text = m.get("content", "")
        for part in re.split(r"[\n。；]", text):
            pair = re.fullmatch(
                r"\s*(?:请)?(?:记住|长期设定|约定|请记下|remember|(?:确定|确认|定稿)(?=\s*[:：]))\s*[:：,，]?\s*([^:：=]{1,48}?)(?:是|设为|改为|叫|[:：=]| is )\s*(.{1,200})",
                part,
                re.I,
            )
            if pair and not re.search(r"[?？]$|是不是|是否", part.strip()):
                key = normalize("NFKC", pair[1].strip()).casefold()
                kept.pop(key, None)
                if withdrawn is not None:
                    withdrawn.pop(key, None)
                kept[key] = dict(
                    key=pair[1].strip(), value=pair[2], userTurn=turn_number
                )
            forget = re.fullmatch(
                r"\s*(?:取消|忘掉|忘记|删除|forget)\s*(?:长期设定|设定|约定)?[:： ]*(.{1,48})",
                part,
                re.I,
            )
            if forget:
                key = normalize("NFKC", forget[1].strip()).casefold()
                removed = kept.pop(key, None)
                if removed and withdrawn is not None:
                    withdrawn[key] = dict(key=removed["key"], userTurn=turn_number)
    return select_decisions(kept.values(), query)


def revise(turn, instruction):
    """Replace only the addressed step of a multi-edit plan. No free-form replays."""
    j = turn.j
    rows = j.get("work", [])
    if j.get("assignment") or j.get("explicitReadOnly") or len(goals_for(rows)) < 2:
        return False
    q = QUOTES.sub(" ", instruction)
    remove = bool(
        re.search(r"取消|撤回|不用|不要再|先别|放弃|cancel|skip|undo", q, re.I)
    )
    if not remove and not re.search(r"改为|改成|改到|更正|换成|instead|纠正", q, re.I):
        return False
    tags = {
        "revise_event": r"落点|传送|出口|transfer",
        "revise_dialogue": r"对白|台词|对话|line|dialog",
        "draft_foe": r"敌人|属性|血量|hp|enemy",
    }
    matches = [
        r for r in rows if r["tool"] in tags and re.search(tags[r["tool"]], q, re.I)
    ]
    if len(matches) != 1 or any(
        r["tool"] not in EDITORS and r.get("goal") for r in rows
    ):
        return False
    if re.search(r"同时|另外|以及|也把|全部|整个|所有|both|all\b", q, re.I):
        return False
    target = matches[0]
    args = target["args"]
    remaining = [r for r in rows if r is not target]
    from .taskplan import plan
    from .understand import understand

    if not remove:
        if not re.search(r"(?:[Mm]\d+\s*[Ee]\d+|事件\s*\d+|敌人\s*\d+|enemy\s*\d+)", q):
            who = (
                f"M{args['mapId']} E{args['eventId']}"
                if "eventId" in args
                else f"敌人{args['enemyId']}"
            )
            instruction = who + " " + instruction
        u = understand(turn.e.project, instruction, turn.book.data["aliases"])
        new, readonly = plan(turn.e.project, u, instruction)
        candidates = [r for r in new if r["tool"] == target["tool"]]
        if readonly or len(candidates) != 1 or len(goals_for(new)) != 1:
            return False
        remaining.append(candidates[0])
    # Rebuild from the pre-turn base. Replay only independent, previously completed
    # changes, so they stay in the draft but are never sent for execution twice.
    fork = turn.e.project.fork()
    kept = []
    for entry in j["log"][turn.base :]:
        name = "draft_foe" if entry["name"] == "patch_enemy_params" else entry["name"]
        if name not in EDITORS:
            return False
        if any(
            r is not target
            and r["tool"] == name
            and all(entry["args"].get(k) == v for k, v in r["args"].items())
            for r in rows
        ):
            fork.stage(entry["name"], entry["args"])
            kept.append(entry)
    from .execution import retain_independent_reads

    retain_independent_reads(j, turn.p, fork, {target["tool"]})
    from .objectives import matches, requirements

    intact = [item for item in j.get("requirements", []) if not matches(item, target)]
    if not remove:
        intact.extend(requirements(turn.e.project, instruction, u))
    j["scopedRequirements"] = intact
    turn.p = fork
    j.update(
        work=remaining,
        goals=goals_for(remaining) if kept else [],
        log=j["log"][: turn.base] + kept,
        observations=[
            o
            for o in j.get("observations", [])
            if o["revision"] == fork.rev and o["row"] in remaining
        ],
        evidence=[
            r
            for r in j["evidence"]
            if r["revision"] == fork.rev and r["tool"] not in EDITORS
        ],
        repairs=[],
        failures={},
        todos=[],
        steered=True,
        recentCalls=[],
        loopWarnings=0,
        activeText=j.get("activeText", j["text"]) + "\n" + instruction,
    )
    for key in ("correction", "recovery", "failedReads"):
        j.pop(key, None)
    j["understanding"]["steps"] = []
    j["understanding"]["subject"] = None
    j["understanding"]["intents"] = []
    turn.emit(dict(type="status", label="已保留独立步骤，重新核对变更。"))
    return True


def mismatch(p, goal):
    from .understand import dialogue_blocks

    mid = goal.get("mapId")
    if goal["kind"] == "enemy":
        return f"敌人 {goal['enemyId']} 的属性与目标不符。"
    if not mid or "eventId" not in goal:
        return "请检查 " + str(goal.get("name", goal["kind"]))[:90]
    page = goal.get("page", 1)
    line = goal.get("line", 1)
    eid = goal["eventId"]
    tag = f"M{mid} E{eid} P{page} L{line}"
    if goal["kind"] == "dialogue":
        try:
            event = p.event(mid, eid)
        except (ValueError, IndexError, KeyError):
            return f"{tag} 未找到目标事件。"
        block = next(
            (
                r
                for r in dialogue_blocks(event)
                if (r["page"], r["line"]) == (page, line)
            ),
            {},
        )
        actual = block.get("text", "—")[:80]
        return f"{tag} 应为「{goal['text'][:80]}」，回读为「{actual}」。"
    if goal["kind"] == "transfer":
        return tag + " 应传送至 M{toMap} ({toX}, {toY})。".format(**goal)
    return tag


def independently_check(turn):
    """Read the serialized JSON back into a new view and test the original goals."""
    p = turn.p
    if p.legacy:
        p.outputs()
        return
    # A missing output file must not be hidden by the staged in-memory copy.
    candidate = turn.e.project.fork()
    outputs = p.outputs()
    for rel, source in p.assets.items():
        if rel.endswith(".js"):
            if outputs.get(rel) != source:
                raise ValueError("插件导出文件与草稿不一致。")
            candidate.assets[rel] = outputs[rel]
    from .plugins import validate_changes

    validate_changes(candidate, turn.j["log"][turn.base :])
    for rel, raw in outputs.items():
        if not rel.startswith("data/") or not rel.endswith(".json"):
            continue
        value = json.loads(raw)
        stem = Path(rel).stem
        if re.fullmatch(r"Map\d+", stem):
            candidate.maps[int(stem[3:])] = value
        else:
            candidate.db[stem] = value
            if stem == "System":
                candidate.system = value
            if stem == "CommonEvents":
                candidate.common = value
    if candidate.maps.keys() != p.maps.keys() or candidate.db.keys() != p.db.keys():
        raise ValueError("导出内容与用户指定目标不一致。地图或数据库文件列表已改变。")
    from .objectives import verify_delta

    verify_delta(turn, candidate)
    for g in goals_for(turn.j.get("work", [])):
        if not goal_met(candidate, g):
            raise ValueError("导出内容与用户指定目标不一致。" + mismatch(candidate, g))
    # Compare every serialized page, including fields outside the requested
    # page, with the reviewed draft. Same-name events are distinct identities.
    for mid, m in p.maps.items():
        other = candidate.maps.get(mid)
        if m == other:
            continue
        events = (other or {}).get("events", [])
        for eid, expected in enumerate(m.get("events", [])):
            actual = events[eid] if eid < len(events) else None
            if expected == actual:
                continue
            pages = (actual or {}).get("pages", [])
            for page, v in enumerate((expected or {}).get("pages", [])):
                if page >= len(pages) or pages[page] != v:
                    raise ValueError(
                        f"导出内容与用户指定目标不一致。M{mid} E{eid} P{page + 1} 与草稿不符。"
                    )
            raise ValueError(
                f"导出内容与用户指定目标不一致。M{mid} E{eid} 与草稿不符。"
            )
        raise ValueError(
            f"导出内容与用户指定目标不一致。M{mid} 的事件数量或地图字段已改变。"
        )
    for table, values in p.db.items():
        if values != candidate.db.get(table):
            raise ValueError(f"导出内容与用户指定目标不一致。请检查 {table} 数据库。")
    for entry in turn.j["log"][turn.base :]:
        if entry["name"] == "draft_quest":
            from .questflow import verify_quest

            verify_quest(candidate, entry["args"])


def event_hash(e):
    from .store import dump, sha

    return sha(dump(e))


def attach(turn, msg):
    actions = []
    for step in turn.j.get("work", []):
        a = step["args"]
        if step["tool"] not in EDITORS:
            continue
        if step["tool"] == "revise_dialogue":
            value = f"{a.get('oldText', '')} → {a['text']}"
        elif step["tool"] == "revise_event":
            before = step.get("prior", [])
            value = (
                f"M{before[1]} ({before[2]}, {before[3]}) → "
                if len(before) >= 4
                else ""
            ) + f"M{a['toMap']} ({a['toX']}, {a['toY']})"
        else:
            value = " · ".join(
                f"{v['field']} {v['before']} → {v['after']}"
                for v in step.get("changes", [])
                if v["before"] != v["after"]
            )
        if "mapId" in a and "eventId" in a:
            e = turn.p.event(a["mapId"], a["eventId"])
            ref = dict(
                mapId=a["mapId"],
                eventId=e["id"],
                x=e["x"],
                y=e["y"],
                name=e["name"],
                fingerprint=event_hash(e),
            )
            title = f"M{a['mapId']} E{e['id']} P{a.get('page', 1)}"
            if valid_ref(turn.p, ref):
                actions.append(dict(op="locate", label=title, ref=ref))
        else:
            title = f"Enemy {a.get('enemyId', '')}"
        msg.setdefault("diffRows", []).append(f"{title}   {value[:320]}")
    for entry in turn.j.get("log", [])[turn.base :]:
        if entry["name"] != "draft_quest":
            continue
        from .questflow import nodes

        for actor in nodes(entry["args"]):
            mid = actor["mapId"]
            hits = [
                e
                for e in turn.p.map(mid)["events"]
                if e and all(e[k] == actor[k] for k in ("x", "y", "name"))
            ]
            if len(hits) != 1:
                continue
            e = hits[0]
            title = f"M{mid} E{e['id']} · {e['name']}"
            ref = dict(
                mapId=mid,
                eventId=e["id"],
                x=e["x"],
                y=e["y"],
                name=e["name"],
                fingerprint=event_hash(e),
            )
            actions.append(dict(op="locate", label=title, ref=ref))
            msg.setdefault("diffRows", []).append(f"{title}   — → ({e['x']}, {e['y']})")
    if actions:
        msg.setdefault("actions", []).extend(actions)
