"""Project-grounded steps shared by the local assistant and model turns.

The input/rejection and post-execution checks adapt the guardrail sequence
in openai-agents-python (MIT). See THIRD_PARTY_NOTICES.md.
"""

import re
from .understand import dialogue_blocks, fold
from .semantics import (
    QUOTES,
    EDIT,
    REPLACEMENT,
    PREFIX_LITERAL,
    POINT,
    CLASS,
    ENEMY,
    level_list,
    reference_ids,
)
from .store import check
from .contracts import (
    QUESTION,
    STAT,
    Unresolved,
    enemy_contract,
    transfer_contract,
    matching_edit,
)
from .review import goal_met

VERIFY = re.compile(
    r"验收|确认.*(?:无误|正常|问题|通过)|验证|\b(?:verify|validate)\b", re.I
)
REVISIT = re.compile(
    r"回访|分支|重复|奖励|选项|卡死|再聊|再对话|金币|扣款|revisit|reward|branch|gold|repeat|choice",
    re.I,
)
WRITE = re.compile(
    r"新增|创建|新建|加一个|放一个|添加|插入|删除|重做|优化|修好|修复|修正|调高|调低|提高|降低|增加|减少|增至|调整|生成|制作|设计|放置|写入|设置|改|换|编辑|替换|补上|做个|做一|安排|\b(?:add|create|modify|change|set|raise|reduce|move|repair|make|fix|write|design|edit|build|update|replace|place|remove|generate|draft|rewrite)\b",
    re.I,
)
QUERY = re.compile(
    r"^(?:请|帮我|先|给我|麻烦|能否|能不能|可否|你|帮忙|我想知道|\s)*(?:看看|看下|查|检查|核对|验证|验收|对比|比较|搜索|统计|解释|分析|告诉|列出|找出|找一下|有没有|怎么|如何|为什么|哪些|能不能|能否)|怎么走|怎么去|说什么|在哪|吗[?？。 ]*$|[?？]$|^(?:what|why|how|which|show|check|verify|compare|inspect|find|where|list|explain|analy[sz]e)\b",
    re.I,
)


def target(a):
    return a.get("mapId"), a.get("eventId")


def label(a):
    return "M{mapId} E{eventId}".format(**a)


def units(data, text):
    if data.get("steps"):
        return data["steps"]
    refs = data.get("matches") if data.get("multiple") else [data.get("subject")]
    return [
        dict(
            ref=ref,
            text=data.get("positiveText", text),
            intents=data.get("intents", []),
        )
        for ref in refs
    ]


def replacement(p, ref, text):
    # Only bind a literal to a unique, existing dialogue block.
    prefix = PREFIX_LITERAL.search(text)
    literal = prefix or REPLACEMENT.search(text)
    if not literal or not EDIT.search(QUOTES.sub(" ", text)):
        # Direct speech binds only to an explicitly named, unique subject.
        speaker = re.escape(ref.get("name", ""))
        literal = re.fullmatch(
            r"(?:请|帮我|麻烦)*让\s*"
            + speaker
            + r'\s*(?:改口)?(?:说|讲|回答|回复)\s*[:：]?\s*[「“"『]([^”」"』]+)[”」"』](?:这句话)?(?:[，, ]*只(?:动|改)对白)?[。 ]*',
            text,
            re.I,
        )
        if not speaker or not literal:
            return
    mid, eid = target(ref)
    blocks = list(dialogue_blocks(p.event(mid, eid)))
    before = text[literal.end() :] if prefix else text[: literal.start()]
    words = fold(QUOTES.sub(" ", before))
    page = re.search(
        r"第\s*([一二三四五六七八九十]|\d+)\s*页|(?:page|p)\s*#?\s*(\d+)", words
    )
    if page:
        n = page[1] or page[2]
        number = int(n) if n.isdigit() else "一二三四五六七八九十".index(n) + 1
        blocks = [b for b in blocks if b["page"] == number]
    elif re.search(r"回访|再次|第二次|再来|revisit|return visit", words):
        blocks = [b for b in blocks if b["page"] == 2]
    elif re.search(r"首次|初次|第一次|first visit", words):
        blocks = [b for b in blocks if b["page"] == 1]
    old = [v for v in QUOTES.findall(before) if fold(v) != fold(ref["name"])]
    if old:
        blocks = [b for b in blocks if old[-1] in b["text"]]
    if len(blocks) != 1:
        return
    b = blocks[0]
    return dict(
        mapId=mid,
        eventId=eid,
        page=b["page"],
        line=b["line"],
        oldText=b["text"],
        text=literal[1],
    )


def separate_reads(p, data, text):
    """Resolve distinct named clauses even with unbound conversational asides."""
    from .understand import clauses, _resolve

    refs = data.get("matches", [])
    if (
        len(refs) < 2
        or data["matchCount"] != len(refs)
        or len({fold(v["name"]) for v in refs}) != len(refs)
    ):
        return
    found = {}
    for part in clauses(text):
        q = fold(QUOTES.sub(" ", part))
        named = [r for r in refs if fold(r["name"]) in q]
        if not named:
            continue
        if len(named) != 1:
            return
        ref = named[0]
        key = target(ref)
        sub = _resolve(p, part)
        if target(sub.get("subject") or {}) != key or key in found:
            return
        kinds = sub["intents"]
        event = p.event(*key)
        if any(
            c["code"] == 201 for pg in event["pages"] for c in pg["list"]
        ) and re.search(r"通往|通向|连接到|leading to|leads to", q):
            kinds = ["transfer"]
        if not {"transfer", "route", "dialogue", "event"}.intersection(kinds):
            return
        found[key] = dict(ref=ref, text=part, intents=kinds)
    if len(found) == len(refs):
        data.pop("ambiguous", None)
        data.update(multiple=True, steps=list(found.values()))


def plan(p, data, text):
    """Infer only unambiguous work. No tool call is derived from quoted text."""
    rows = []
    text = data.get("positiveText", text)
    words = fold(QUOTES.sub(" ", text))
    verify = bool(VERIFY.search(words))
    readonly = (
        data.get("readOnly")
        or bool(QUESTION.match(words))
        or bool(
            QUERY.search(words)
            and not WRITE.search(words)
            and not data.get("createNpc")
        )
    )
    if data.get("unresolvedStep"):
        return [], True
    if (
        readonly
        and data.get("ambiguous")
        and not WRITE.search(words)
        and not data.get("missingEvent")
    ):
        separate_reads(p, data, text)
    if (
        not p.legacy
        and "quest" in data["intents"]
        and not readonly
        and not data.get("missingMaps")
        and not data.get("missingEvent")
        and not data.get("ambiguous")
    ):
        from .questflow import brief

        objective = brief(text)
        if objective:
            steps = []
            for cell in objective["places"]:
                m = p.maps.get(cell["mapId"])
                if not (
                    m and 0 <= cell["x"] < m["width"] and 0 <= cell["y"] < m["height"]
                ):
                    data["unresolvedStep"] = "支线地点超出地图范围。"
                    return [], True
                steps.append(dict(tool="inspect_cell", args=cell, verify=False))
            if objective.get("variableId"):
                steps.append(
                    dict(
                        tool="references",
                        args=dict(kind="variable", id=objective["variableId"]),
                        verify=False,
                    )
                )
            data["quest"] = objective
            return steps, False
    if (
        data.get("createNpc")
        and not readonly
        and not data.get("missingMaps")
        and len(data["mapIds"]) <= 1
        and "forge" not in data["intents"]
        and "transfer" not in data["intents"]
    ):
        from .ask import fields

        params = fields(text)
        if (
            params.get("name")
            and "x" in params
            and ("text" in params or "repeatText" in params)
            and QUOTES.search(text)
        ):
            mid = (data["mapIds"] or [p.focus])[0]
            return [
                dict(tool="draft_event", args=dict(type="npc", mapId=mid, **params))
            ], False
    if (
        data.get("missingEvent")
        or data.get("missingMaps")
        or data.get("partial")
        or data.get("ambiguous")
        or data.get("createNpc")
        or "forge" in data["intents"]
    ):
        return [], readonly or bool(
            data.get("ambiguous")
            or data.get("missingEvent")
            or data.get("missingMaps")
            or data.get("partial")
        )

    def add(tool, args, **opts):
        row = dict(tool=tool, args=args, **opts)
        if row not in rows:
            rows.append(row)

    # Stats belong to a database record, independently of any event clause.
    enemies = list(
        dict.fromkeys(int(x or y) for x, y in ENEMY.findall(words) if len(x or y) <= 8)
    )
    if enemies and STAT.search(words) and not battle_args(words):
        try:
            contract = None if readonly else enemy_contract(p, words)
        except Unresolved as exc:
            data["unresolvedStep"] = str(exc)
            return [], True
        if contract:
            if any(
                "stat:" + str(i) in data.get("preserveFields", []) and old != new
                for i, (old, new) in enumerate(
                    zip(contract["prior"], contract["args"]["params"])
                )
            ):
                data["unresolvedStep"] = "同一属性既要修改又要保留，请确认。"
                return [], True
            rows.append(contract)
        else:
            for key in enemies[:12]:
                if key:
                    add("database", dict(table="Enemies", id=key), verify=False)
            if not REPLACEMENT.search(text) and not re.search(
                r"传送|落点|transfer|landing", words
            ):
                readonly = True

    for step in units(data, text):
        ref = step.get("ref")
        kinds = step["intents"]
        raw = step["text"]
        q = fold(QUOTES.sub(" ", step.get("shared", raw)))
        dest = None
        if "transfer" in kinds:
            try:
                # A safety condition may prohibit execution. Still validate
                # a concrete proposed landing, without creating an edit.
                proposal = re.split(
                    r"[，,。?？;；](?=\s*(?:若|如果|假如|if\b))", q, maxsplit=1
                )[0]
                if not readonly or proposal != q or POINT.search(q):
                    dest = transfer_contract(p, proposal, ref)
                    if dest and not readonly and proposal == q:
                        rows.append(dest)
                    elif proposal != q or readonly:
                        dest = None
                        readonly = True
            except Unresolved as exc:
                data["unresolvedStep"] = str(exc)
                return [], True
        if ref:
            args = dict(mapId=ref["mapId"], eventId=ref["eventId"])
            edit = None if readonly else replacement(p, ref, raw)
            if edit:
                add("revise_dialogue", edit)
            elif (
                not readonly
                and "dialogue" in kinds
                and REPLACEMENT.search(raw)
                and EDIT.search(QUOTES.sub(" ", raw))
            ):
                data["unresolvedStep"] = raw[:200]
                return [], True
            elif (
                data.get("multiple")
                and kinds == ["event"]
                and not REVISIT.search(q)
                and not verify
            ):
                add("inspect_map", args, verify=False)
            if "route" in kinds:
                add("route_trials", args, verify=verify)
            if REVISIT.search(q) and ("event" in kinds) and not (edit and not verify):
                add("explore_event", args, verify=verify)
            if "transfer" in kinds:
                add("inspect_map", args, verify=verify or bool(dest), transfer=True)
            elif "dialogue" in kinds and not edit:
                add("inspect_map", args, verify=verify)
            if (
                verify
                and "event" in kinds
                and "route" not in kinds
                and not edit
                and not {"transfer", "dialogue"}.intersection(kinds)
            ):
                add("explore_event", args, verify=True)
        else:
            if "transfer" in kinds and (
                re.search(
                    r"全工程|所有地图|全地图|project.wide|all maps|all transfers", q
                )
                or data.get("steps")
                and not data.get("mapIds")
            ):
                add("review_transfers", {}, verify=verify)
            for kind, n in reference_ids(q):
                add("references", dict(kind=kind, id=n), verify=verify)
            if (
                re.search(r"检查工程|检查项目|工程检查|audit|check (the )?project", q)
                and "transfer" not in kinds
            ):
                add("audit", {}, verify=verify)
        if "battle" in kinds:
            for battle in battle_args(q):
                add("battle_trials", battle, verify=verify)
    # A reference question can share a sentence with a named event. Keep
    # its independent obligation even if the parser bound the whole sentence.
    if readonly and re.search(r"引用|哪里用|referenc|where.*used", words):
        for kind, number in reference_ids(words):
            add("references", dict(kind=kind, id=number), verify=verify)
    if not rows and not WRITE.search(words):
        for mid in data.get("mapIds", []):
            if re.search(r"图层|通行|地形|layers?|terrain", words):
                add("review_layers", dict(mapId=mid), verify=verify)
            if "event" in data["intents"] and not data.get("matches"):
                add("review_events", dict(mapId=mid), verify=verify)
    from .art_direction import inspections

    if "forge" not in data["intents"] and not data.get("matches"):
        visual = inspections(p, data, text)
        for r in visual:
            if not any((t["tool"], t["args"]) == (r["tool"], r["args"]) for t in rows):
                rows.append(r)
        if visual and not WRITE.search(words) and not any(r.get("goal") for r in rows):
            readonly = True
    if data.get("preserveFields"):
        controlled = [
            r
            for r in rows
            if r["tool"] in ("revise_event", "draft_foe", "revise_dialogue")
        ]
        if not controlled or (
            "transfer" in data["preserveFields"]
            and not any(r["tool"] == "revise_event" for r in controlled)
        ):
            return [
                r
                for r in rows
                if r["tool"]
                not in ("revise_event", "draft_foe", "revise_dialogue", "draft_event")
            ], True
    if readonly:
        rows = [
            r
            for r in rows
            if not r.get("goal") and r["tool"] not in ("revise_dialogue", "draft_event")
        ]
    if data.get("statOnly") and not any(r["tool"] == "draft_foe" for r in rows):
        readonly = True
    return rows, readonly


def dialogue_rows(rows):
    return [v["args"] for v in rows if v["tool"] == "revise_dialogue"]


def edit_guard(data, rows, name, a):
    check(
        not data.get("missingEvent")
        and not data.get("missingMaps")
        and not data.get("partial"),
        "目标不完整，请先核对地图和事件编号。",
    )
    if data.get("preserveFields"):
        check(
            any(r["tool"] == name and r["args"] == a for r in rows),
            "保留项受保护，只能执行已经确认的修改。",
        )
    if data.get("statOnly"):
        check(
            name == "draft_foe" and any(r.get("goal") for r in rows),
            "只允许修改指定敌人的目标属性。",
        )
    contract = matching_edit(rows, name, a)
    if name == "draft_event":
        for step in rows:
            if step["tool"] == "draft_event":
                check(
                    all(a.get(k) == v for k, v in step["args"].items()),
                    "请按指定地图、坐标、角色名和两次对白创建角色。",
                )
    changes = dialogue_rows(rows)
    if data.get("dialogueOnly") or (
        changes
        and all(
            r["tool"]
            in ("revise_dialogue", "inspect_map", "explore_event", "route_trials")
            for r in rows
        )
        and not set(data["intents"]).intersection(
            ("battle", "assets", "quest", "transfer")
        )
    ):
        check(name == "revise_dialogue", "本轮只允许修改指定对白。")
    if "eventId" in a and not data.get("createNpc") and data.get("matches"):
        check(
            target(a) in {target(v) for v in data["matches"]},
            "修改目标与指定事件不一致，请核对地图和事件编号。",
        )
    if (
        changes
        and "eventId" in a
        and (name == "revise_dialogue" or (name == "revise_event" and not contract))
    ):
        check(
            name == "revise_dialogue" and a in changes,
            "请用 revise_dialogue 按指定事件、页码、原文及新对白修改。",
        )
    return contract


def check_row(p, row, receipts):
    args = row["args"]
    name = row["tool"]
    if row.get("goal"):
        return "done" if goal_met(p, row["goal"]) else "missing"
    if name == "draft_event":
        return (
            "done"
            if npc_present(p, args)
            and any(
                r["tool"] == name
                and r["passed"]
                and all(r["args"].get(k) == v for k, v in args.items())
                for r in receipts
            )
            else "missing"
        )
    if name == "revise_dialogue":
        if goal_met(p, dict(args, kind="dialogue")):
            return "done"
        return "missing"
    for r in reversed(receipts):
        if (
            r["revision"] == p.rev
            and r["tool"] == name
            and not r.get("error")
            and all(r["args"].get(k) == v for k, v in args.items())
        ):
            if (
                row.get("transfer")
                and row.get("verify")
                and r.get("landingOK") is not True
            ):
                return "failed"
            return "done" if r["passed"] or not row.get("verify") else "failed"
    return "missing"


def gaps(p, rows, receipts):
    issues = []
    for row in rows:
        status = check_row(p, row, receipts)
        if status == "done":
            continue
        a = row["args"]
        where = (
            label(a)
            if "eventId" in a
            else f"{a.get('kind', a.get('table', ''))} {a['id']}"
            if "id" in a
            else f"M{a['mapId']}"
            if "mapId" in a
            else f"Lv.{a['level']}"
            if "level" in a
            else ""
        )
        if "page" in a:
            where += f" P{a['page']} L{a['line']}"
        if row.get("goal"):
            if row["goal"]["kind"] == "transfer":
                issues.append(
                    f"请核对 {where} 的传送落点，目标为 M{a['toMap']} ({a['toX']}, {a['toY']})。"
                )
            else:
                issues.append(f"敌人 {a['enemyId']} 的参数与要求不一致。")
            continue
        issues.append(
            ("缺少本版本检查" if status == "missing" else "验证未通过")
            + " · "
            + row["tool"]
            + " "
            + where
        )
    return issues


def stage_dialogues(p, edits):
    """Stage a complete batch on a disposable copy, then verify every block."""
    from .catalog import registry, validate
    from .review import goal_met

    check(2 <= len(edits) <= 12, "请选择 2 至 12 条对白。")
    candidate = p.fork()
    schema = registry(candidate)["revise_dialogue"]["parameters"]
    seen = set()
    for a in edits:
        validate(schema, a)
        key = (*target(a), a["page"], a["line"])
        check(key not in seen, "同一处对白指定了多个修改，请确认新内容。")
        seen.add(key)
        candidate.stage("revise_dialogue", a)
    check(
        all(goal_met(candidate, dict(a, kind="dialogue")) for a in edits),
        "对白位置已变化，请重新查询。",
    )
    if p.legacy:
        candidate.outputs()
    return candidate


def battle_args(text):
    """Extract a fully specified basic battle comparison. Don't guess loadouts."""
    if not re.search(r"胜率|战斗模拟|模拟战斗|win rate|simulate combat", text, re.I):
        return []
    if re.search(
        r"装备|技能|武器|命中|暴击|防具|种子|gear|skill|seed|weapon|armor|critical",
        text,
        re.I,
    ):
        return []
    classes = CLASS.findall(text)
    enemies = [a or b for a, b in ENEMY.findall(text)]
    levels = level_list(text)
    counts = re.findall(r"(\d+)\s*(?:次|场|trials|runs)", text, re.I)
    if (
        len(classes) != 1
        or len(enemies) != 1
        or not 1 <= len(levels) <= 5
        or len(counts) > 1
    ):
        return []
    if any(len(n) > 6 or not int(n) for n in classes + enemies + counts + levels):
        return []
    if counts and not 10 <= int(counts[0]) <= 3000:
        return []
    numbers = list(dict.fromkeys(int(n) for n in levels))
    if max(numbers) > 99:
        return []
    return [
        dict(
            classId=int(classes[0]),
            enemyId=int(enemies[0]),
            level=n,
            trials=int(counts[0]) if counts else 400,
        )
        for n in numbers
    ]


def npc_present(p, args):
    events = [
        e
        for e in p.map(args["mapId"])["events"]
        if e and all(e[k] == args[k] for k in ("x", "y", "name"))
    ]
    if len(events) != 1:
        return False
    blocks = list(dialogue_blocks(events[0]))
    return all(
        key not in args
        or "\n".join(b["text"] for b in blocks if b["page"] == i).split("\n")[
            : len(args[key].split("\n"))
        ]
        == args[key].split("\n")
        for i, key in enumerate(("text", "repeatText"), 1)
    )


def transfer_result(p, args):
    from .transfers import review_transfers

    rows = [
        r for r in review_transfers(p, full=True)["rows"] if target(r) == target(args)
    ]
    return dict(
        complete=bool(rows) and all(r["level"] == "ok" for r in rows),
        rows=rows[:8],
        count=len(rows),
    )
