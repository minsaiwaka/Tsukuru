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
    branch = re.search(
        r"(失败|胜利|逃跑|取消|loss|win|escape|cancel)(?:的)?(?:分支|路线|时|branch)",
        words,
    )
    if branch:
        tag = {
            "失败": 603,
            "胜利": 601,
            "逃跑": 602,
            "取消": 403,
            "loss": 603,
            "win": 601,
            "escape": 602,
            "cancel": 403,
        }[branch[1]]

        def inside(b):
            cmds = p.event(mid, eid)["pages"][b["page"] - 1]["list"]
            depth = cmds[b["line"] - 1].get("indent", 0)
            for command in reversed(cmds[: b["line"] - 1]):
                if command.get("indent", 0) < depth:
                    if command["code"] == tag:
                        return True
                    depth = command.get("indent", 0)
            return False

        blocks = [b for b in blocks if inside(b)]
    ordinal = re.search(r"第\s*([一二三四五六七八九十]|\d+)\s*(?:句|段|条对白)", words)
    if ordinal:
        n = ordinal[1]
        index = int(n) if n.isdigit() else "一二三四五六七八九十".index(n) + 1
        if not page and len({b["page"] for b in blocks}) > 1:
            return
        if len(blocks) == 1 and "句" in ordinal[0] and "\n" in blocks[0]["text"]:
            b = blocks[0]
            lines = b["text"].split("\n")
            if not 1 <= index <= len(lines):
                return
            lines[index - 1] = literal[1]
            return dict(
                mapId=mid,
                eventId=eid,
                page=b["page"],
                line=b["line"],
                oldText=b["text"],
                text="\n".join(lines),
            )
        blocks = blocks[index - 1 : index] if index > 0 else []
    if len(blocks) != 1:
        return
    b = blocks[0]
    return dict(
        mapId=mid,
        eventId=eid,
        page=b["page"],
        line=b["line"],
        oldText=b["text"],
        text=b["text"].replace(old[-1], literal[1], 1)
        if old and old[-1] and b["text"].count(old[-1]) == 1
        else literal[1],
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
    original_text = text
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
    # Bare fact questions need the same permission boundary as imperative
    # lookups, also when a name or polite prefix occurs before the question.
    if (
        not WRITE.search(words)
        and not data.get("createNpc")
        and not data.get("quest")
        and re.search(
            r"有没有|有无|是否|是不是|多少|最少|最短|哪[个里张]|几步|步数|[?？]", words
        )
        and not re.search(
            r"能否|能不能|可不可以|帮我做|草稿|(?:改|设|加|减|调|修|增|删|移|换|放|编|写|补|画|建|做)(?:成|为|到|至|个|一|点|下)",
            words,
        )
    ):
        readonly = True
    if data.get("unresolvedStep"):
        return [], True
    if data.get("prohibitChanges"):
        readonly = True
    if (
        data.get("ambiguous")
        and re.search(r"列出|列一下|分别在哪|各自在哪|list\b", words)
        and not REPLACEMENT.search(text)
        and len(data.get("matches", [])) == data.get("matchCount")
        and data.get("matchCount", 0) <= 12
    ):
        refs = data["matches"]
        if len({v["name"] for v in refs}) == 1 and not re.search(
            r"(?:改成|改为|新增|删除|修改|替换|编辑|移到|调到|换成)", words
        ):
            data.update(readOnly=True, candidateList=True)
            return [
                dict(
                    tool="inspect_map",
                    args=dict(mapId=v["mapId"], eventId=v["eventId"]),
                    verify=False,
                )
                for v in refs
            ], True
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
    ):
        from .questflow import brief

        objective = brief(text)
        if objective and "preserveLanding" in data.get("preserveFields", []):
            objective["keepLinks"] = True
        if objective and data.get("ambiguous"):
            # A route name may be a substring of an instruction, not an actor.
            # Never apply this exception to a request to modify existing events.
            refs = data.get("matches", [])
            positions = {(c["mapId"], c["x"], c["y"]) for c in objective["places"]}
            only_links = (
                objective["keepLinks"]
                and refs
                and data.get("matchCount") == len(refs)
                and not data.get("eventIds")
                and not re.search(
                    r"删除|修改|替换|重设|挪动|覆盖|改为|改成|replace|move |delete|update ",
                    words,
                )
                and all(
                    (r["mapId"], r["x"], r["y"]) not in positions
                    and any(
                        cmd["code"] == 201
                        for pg in p.event(r["mapId"], r["eventId"])["pages"]
                        for cmd in pg["list"]
                    )
                    for r in refs
                )
            )
            if not only_links:
                return [], True
            data["retainedTransfers"] = refs
            data.update(matches=[], matchCount=0)
            data.pop("ambiguous", None)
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
    if (
        not enemies
        and STAT.search(words)
        and not data.get("matches")
        and not WRITE.search(words)
    ):
        records = [
            i
            for i, row in enumerate(p.db.get("Enemies", []))
            if row
            and len(fold(row.get("name", ""))) >= 2
            and fold(row["name"]) in words
        ]
        if len(records) == 1:
            enemies = records
    # A quoted, explicitly rejected command can identify the subject of a
    # subsequent read. Never take a value, requested field or edit from it.
    if (
        not enemies
        and readonly
        and data.get("prohibitChanges")
        and not data.get("matches")
        and STAT.search(words)
        and not WRITE.search(words)
        and re.search("当前|现在|原本|现有|目前|current", words)
        and not re.search("角色|职业|主角|队友|玩家|其他|另一个|actor|class", words)
    ):
        quoted = list(QUOTES.finditer(original_text))
        if len(quoted) == 1 and re.search(
            r"(?:不(?:要|用|允许)|禁止|别|勿|不要实际|先不)(?:执行|应用|运行)\s*[:：]?\s*$|(?:do not|don't) (?:execute|apply)\s*$",
            original_text[: quoted[0].start()],
            re.I,
        ):
            ids = {
                int(x or y)
                for x, y in ENEMY.findall(fold(quoted[0][0]))
                if len(x or y) <= 8
            }
            if len(ids) == 1:
                key = next(iter(ids))
                table = p.db.get("Enemies", [])
                if 0 < key < len(table) and table[key]:
                    data["quotedReadTarget"] = key
                    enemies = [key]
    if enemies and STAT.search(words) and not battle_args(words):
        # A complete if/else instruction with matching threshold and value
        # has the same postcondition as a floor or ceiling.
        cond = re.fullmatch(
            r"(?:请)?(?:先)?(?:看|查|核实)?\s*(敌人\s*\d+)\s*的?\s*([a-z一-龥]{1,5})\s*,?\s*(?:若|如果)(不足|低于|超过|高于)\s*(\d+)\s*就(?:调到|改成|改为|设为)\s*\4\s*,(?:足够|否则|其他情况)(?:则|就)?(?:别动|不改|保持不变|不要改)[。.]?",
            words,
        )
        if (
            cond
            and not data.get("prohibitChanges")
            and text == data.get("withoutIntro", original_text)
            and STAT.fullmatch(cond[2])
            and not re.search("只读|不要执行|仅查询|假设", words)
        ):
            words = (
                cond[1]
                + "的"
                + cond[2]
                + ("至少为" if cond[3] in ("不足", "低于") else "至多为")
                + cond[4]
            )
            data["readOnly"] = readonly = False
        elif re.search(
            r"(?:若|假如|如果|否则|才(?:调|改|设)|\bif\b)", words
        ) and WRITE.search(words):
            # An unresolved predicate cannot authorize an unconditional patch.
            readonly = True
        try:
            contract = None if readonly else enemy_contract(p, words)
        except Unresolved as exc:
            data["unresolvedStep"] = str(exc)
            if re.search("点数|百分比|增减|具体数值", str(exc)):
                field = STAT.search(words)[1]
                amount = re.search(
                    r"(?<![\d.])\d{1,8}(?![\d.])", words[STAT.search(words).end() :]
                )
                if amount and re.search("点数说明", str(exc)):
                    data["clarification"] = (
                        f"敌人 {enemies[0]} 的 {field} 要调整 {amount[0]} 点，还是 {amount[0]}%？"
                    )
                else:
                    data["clarification"] = (
                        f"敌人 {enemies[0]} 的 {field} 要改到多少，或增减多少点、百分之几？"
                    )
            return [], True
        if contract:
            if "enemies" in data.get("preserveFields", []) or any(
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
                # A diagnostic question is answered by an invalid landing too.
                # Explicit acceptance gates and requested edits still require success.
                diagnostic = (
                    readonly
                    and not dest
                    and re.search(
                        r"能否|是否|有无|能不能|有没有|吗[?？。 ]*$|[?？]$", q
                    )
                    and not re.search(
                        r"验收|验证|必须|务必|确保|不得|才算|verify|validate", words
                    )
                )
                add(
                    "inspect_map",
                    args,
                    verify=bool(dest) or (verify and not diagnostic),
                    transfer=True,
                )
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
        if "preserveLanding" in data["preserveFields"] and any(
            r["tool"] == "revise_event" for r in controlled
        ):
            data["unresolvedStep"] = "传送目标既要保留又要修改，请确认。"
            return [], True
        if not controlled:
            return [
                r
                for r in rows
                if r["tool"]
                not in ("revise_event", "draft_foe", "revise_dialogue", "draft_event")
            ], True
    if (
        rows
        and all(r["tool"] == "battle_trials" for r in rows)
        and not WRITE.search(words)
    ):
        readonly = True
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
    preserving_quest = (
        name == "draft_quest"
        and (data.get("quest") or {}).get("keepLinks")
        and data.get("preserveFields") == ["preserveLanding"]
    )
    if data.get("preserveFields") and not preserving_quest:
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
