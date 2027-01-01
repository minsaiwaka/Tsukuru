"""Local project questions. Only read tools run here. Actions open editable previews."""

import re
from itertools import groupby
from unicodedata import normalize

from .events import explore
from .review import references
from .routes import inspect
from .store import check
from .semantics import EDIT, REPLACEMENT, reference_ids
from .taskplan import (
    battle_args,
    replacement,
    stage_dialogues,
    units,
)
from .transfers import review_transfers
from .understand import DEMO, QUOTES, brief, event_ref, fold, understand, valid_ref


def fields(text):
    """Preserve user wording. Only normalize punctuation in the coordinate match."""
    quotes = QUOTES.findall(text)
    values = {}
    xy = re.search(
        r"(?<![\d-])(\d{1,5})\s*[,、]\s*(\d{1,5})(?!\d)",
        normalize("NFKC", QUOTES.sub("", text)),
    )
    if xy:
        values.update(x=int(xy[1]), y=int(xy[2]))
    name = re.search(
        r'(?:名叫|名字叫|名为|叫做|叫|named\s+|called\s+)\s*[「“"]?([^，。、「」“”\n",()（）]{1,40}?)(?=的(?:角色|店员|护士|商人|村民|守卫|npc|事件)|说|[,，。、“”」"\n(（]|$)',
        text,
        re.I,
    )
    if name:
        values["name"] = name[1].strip()
    said = re.search(
        r'(?:说|台词[是为]?|对话[是为]?|改成|改为|换成|替换为|saying|says?|\bto)\s*[:：]?\s*[「“"『]([^”」"』]+)',
        text,
        re.I,
    )
    repeat = re.search(
        r'(?:回访|再次|再来|第二次|下次|再问|revisit|next time|return visit)[^「“"『]{0,15}[「“"『]([^”」"』]+)',
        text,
        re.I,
    )
    if repeat:
        values["repeatText"] = repeat[1]
    if said and (not repeat or said.start() < repeat.start()):
        values["text"] = said[1]
    elif quotes and quotes[-1] not in (values.get("name"), values.get("repeatText")):
        values["text"] = quotes[-1]
    else:
        tail = re.search(r"(?:改成|改为|换成|替换为|说[：:]|台词[：:])\s*(.+)", text)
        if tail:
            values["text"] = tail[1].strip()
    return values


def ask(
    p, text, *, language="zh-CN", aliases=(), history=(), selected=None, choice=None
):
    check(isinstance(text, str) and 0 < len(text.strip()) <= 14000, "请填写任务。")
    en = language == "en"

    def tr(cn, eng):
        if language == "ko":
            from .locale_ui import korean

            return korean(cn, eng)
        return eng if en else cn

    def display(s):
        if language == "ko" and p.demo:
            from .locale_ui import korean

            return korean(s)
        return DEMO.get(s, s) if en and p.demo else s

    data = understand(p, text, aliases, history, selected)
    text = data.get("positiveText", text)
    q = fold(QUOTES.sub(" ", text))
    kinds = data["intents"]
    readonly = data["readOnly"]
    result = dict(actions=[], intents=kinds, readOnly=readonly)
    actions = result["actions"]
    lines = []

    def add(op, cn, eng, **kwargs):
        actions.append(dict(op=op, label=tr(cn, eng), **kwargs))

    def finish():
        result["content"] = "\n".join(lines)
        return result

    def event_title(ref):
        return f"{display(ref['name'])}   ·   {display(ref['mapName'])}   M{ref['mapId']:03} E{ref['eventId']:03}"

    def choices(items):
        for ref in items[:8]:
            label = event_title(ref)
            add("choose", label, label, ref=ref)

    mids = data["mapIds"]
    mid = mids[0] if mids else p.focus
    if data.get("clarification"):
        lines.append(data["clarification"])
        choices(data.get("matches", []))
        return finish()
    if data.get("unresolvedStep"):
        lines.append(tr("请确认这一步的目标事件。", "Specify the event for this step."))
        lines.append(data["unresolvedStep"])
        return finish()
    if data.get("missingMaps"):
        missing = data["missingMaps"]
        lines.append(tr(f"找不到地图 {missing[0]}。", f"Map {missing[0]} is missing."))
        add("review_transfers", "检查传送", "Check transfers")
        return finish()
    if data.get("missingEvent"):
        if data.get("missingTargets"):
            lines.append(
                " · ".join(
                    "M{mapId} E{eventId}".format(**r) for r in data["missingTargets"]
                )
            )
        lines.append(tr("没有找到指定编号的事件。", "No such event on this map."))
        choices([event_ref(p, mid, e) for e in filter(None, p.map(mid)["events"])])
        return finish()
    if "forge" in kinds and not readonly:
        if p.legacy:
            lines.append(
                tr(
                    "行走图工坊支持 MV 和 MZ 工程。",
                    "Sprite Forge supports MV and MZ projects.",
                )
            )
        else:
            from .sprite_art import parse_options

            opts = fields(text)
            opts["forge"] = parse_options(q)
            if data["createNpc"] and ("text" in opts or "x" in opts):
                lines.append(
                    tr(
                        f"在{display(p.name(mid))}创建角色。",
                        f"Create an NPC in {display(p.name(mid))}.",
                    )
                )
                add(
                    "new",
                    "选择位置与行走图",
                    "Location & sprite",
                    mapId=mid,
                    fields=opts,
                )
            else:
                lines.append(
                    tr(
                        "四方向行走图 · 每个方向 3 帧",
                        "Four directions · 3 frames each",
                    )
                )
                add("forge", "预览行走图", "Preview walk cycle", fields=opts)
        return finish()
    if data["createNpc"] and not readonly and "transfer" not in kinds:
        if len(mids) > 1:
            lines.append(tr("选择放置角色的地图。", "Choose a map for the character."))
            for m in mids:
                title = f"M{m:03}   {display(p.name(m))}"
                add("new", title, title, mapId=m, fields=fields(text))
            return finish()
        opts = fields(text)
        target = display(p.name(mid))
        name = opts.get("name") or "NPC"
        lines.append(tr(f"在{target}放置「{name}」。", f"Place {name} in {target}."))
        if opts.get("text"):
            lines.append("“" + opts["text"][:280] + "”")
        if opts.get("repeatText"):
            lines.append(
                tr("回访", "Return visit") + "   “" + opts["repeatText"][:280] + "”"
            )
        add("new", "选择位置与对白", "Location & dialogue", mapId=mid, fields=opts)
        return finish()

    ref = data.get("subject")
    if choice is not None:
        check(valid_ref(p, choice), "事件已变化，请重新查询。")
        ref = brief(p, choice)
    elif data.get("multiple"):
        steps = units(data, text)
        result["targets"] = data["matches"]
        edits = []
        incomplete = False
        for step in steps:
            target = step.get("ref")
            raw = step["text"]
            if target and not readonly and EDIT.search(QUOTES.sub(" ", raw)):
                a = replacement(p, target, raw)
                if a and a["text"] != a["oldText"]:
                    edits.append(a)
                    lines.append(event_title(target) + f"   P{a['page']} L{a['line']}")
                    lines.append(f"“{a['oldText']}” → “{a['text']}”")
                elif a:
                    lines.append(
                        event_title(target) + tr("   内容相同", "   Unchanged")
                    )
                else:
                    lines.append(
                        event_title(target)
                        + tr(
                            "   请指定页码或原对白。",
                            "   Specify the page or original dialogue.",
                        )
                    )
                    incomplete = True
                continue
            part = ask(
                p,
                step.get("shared", raw),
                language=language,
                aliases=aliases,
                choice=target,
            )
            lines.append(part["content"])
            if target:
                add(
                    "locate",
                    target["name"] + " · 定位",
                    display(target["name"]) + " · Locate",
                    ref=target,
                )
            else:
                actions.extend(
                    a
                    for a in part["actions"]
                    if a["op"] not in ("new", "edit", "forge", "batch")
                )
        if edits and not incomplete:
            if len(edits) > 1:
                try:
                    stage_dialogues(p, edits)
                except ValueError as exc:
                    lines.append(str(exc))
                else:
                    add(
                        "batch",
                        f"将 {len(edits)} 处修改加入草稿",
                        f"Stage {len(edits)} dialogue edits",
                        edits=edits,
                    )
            else:
                a = edits[0]
                item = event_ref(p, a["mapId"], p.event(a["mapId"], a["eventId"]))
                add(
                    "edit",
                    "预览对白修改",
                    "Preview dialogue edit",
                    ref=item,
                    fields=dict(text=a["text"], page=a["page"], line=a["line"]),
                )
        return finish()
    elif (
        data.get("ambiguous")
        and 2 <= data["matchCount"] <= 4
        and len({r["name"] for r in data["matches"]}) == data["matchCount"]
        and re.search(r"和|与|、|以及|还有|\band\b", q)
        and not re.search(r"改|换|编辑|修复|edit|change|rewrite|replace", q)
    ):
        result["targets"] = data["matches"]
        for target in data["matches"]:
            part = ask(p, text, language=language, aliases=aliases, choice=target)
            lines.append(part["content"])
            add(
                "locate",
                target["name"] + " · 定位",
                display(target["name"]) + " · Locate",
                ref=target,
            )
        return finish()
    elif data.get("ambiguous") or data.get("partial"):
        lines.append(
            tr(
                f"找到 {data['matchCount']} 个匹配的事件，请选择。",
                f"{data['matchCount']} matching events. Choose one.",
            )
        )
        result["targets"] = data["matches"]
        choices(data["matches"])
        return finish()
    if ref:
        mid = ref["mapId"]
        eid = ref["eventId"]
        e = p.event(mid, eid)
        ref = event_ref(p, mid, e)
        result["subject"] = ref
        args = dict(mapId=mid, eventId=eid)
        detail = brief(p, ref)
        lines.append(event_title(ref) + f"   ({e['x']}, {e['y']})")
        if not detail["activePage"]:
            lines.append(tr("新游戏开始时没有生效页。", "No active page at the start."))
        if "route" in kinds and detail["activePage"]:
            trials = inspect(p, "route_trials", args)
            paths = trials["routes"]
            if trials.get("conditionalEvents"):
                lines.append(
                    tr(
                        "静态路线取决于当前事件页，条件变化后需重新核对。",
                        "Static path for the current pages. Recheck if conditions change.",
                    )
                )
            if paths:
                first = paths[0]
                moves = []
                for leg in first["legs"]:
                    for d, seq in groupby(leg["moves"]):
                        moves.append(
                            {2: "↓", 4: "←", 6: "→", 8: "↑"}[d] + str(len(list(seq)))
                        )
                    if leg.get("transfer"):
                        moves.append("M" + str(leg["transfer"][0]))
                x, y = first["at"]["x"], first["at"]["y"]
                n = first["distance"]
                lines.append(
                    tr(
                        f"从出生点出发，最短 {n} 步，交互位置 ({x}, {y})。",
                        f"Shortest route from spawn: {n} steps to ({x}, {y}).",
                    )
                )
                if facing := {
                    2: ("下", "down"),
                    4: ("左", "left"),
                    6: ("右", "right"),
                    8: ("上", "up"),
                }.get(first["at"].get("d")):
                    lines.append(
                        tr("面朝" + facing[0] + "。", "Face " + facing[1] + ".")
                    )
                if moves:
                    lines.append("   ".join(moves[:32]))
            else:
                lines.append(
                    tr(
                        f"M{mid} ({e['x']}, {e['y']}) · 从出生点没有找到可达站位。",
                        f"M{mid} ({e['x']}, {e['y']}) · No path from spawn to an interaction tile.",
                    )
                )
        if detail["dialogue"] and (
            "dialogue" in kinds
            or (
                "route" not in kinds
                and not re.search(r"回访|重复|奖励|revisit|reward|repeat", q)
            )
        ):
            for b in detail["dialogue"]:
                lines.append(f"P{b['page']}   “{b['text']}”")
        if re.search(
            r"回访|分支|重复|奖励|选项|卡死|再聊|再对话|金币|扣款|revisit|reward|branch|gold|repeat|choice",
            q,
        ):
            r = explore(p, args)
            repeats = [v for v in r["issues"] if v["code"] == "repeated_reward"]
            if repeats:
                hit = repeats[0]
                lines.append(
                    tr(
                        f"第 {hit['visit']} 次访问时，第 {hit['page']} 页再次发放奖励。",
                        f"Page {hit['page']} repeats a reward on visit {hit['visit']}.",
                    )
                )
            elif r["complete"]:
                n = max(v["visit"] for v in r["traces"])
                lines.append(
                    tr(
                        f"推演至第 {n} 次访问，未发现重复发奖。",
                        f"No repeated reward in {n} simulated visits.",
                    )
                )
            else:
                lines.append(
                    tr(
                        "分支推演未完成，请核对事件页和指令。",
                        "Branch simulation incomplete. Check pages and commands.",
                    )
                )
        links = [
            (i, j, c)
            for i, pg in enumerate(e["pages"], 1)
            for j, c in enumerate(pg["list"], 1)
            if c["code"] == 201
        ]
        if links or "transfer" in kinds:
            for page, number, c in links[:4]:
                dest = c.get("parameters") or []
                tag = f"P{page} L{number}   "
                if len(dest) < 4 or dest[0]:
                    lines.append(
                        tag
                        + tr(
                            "请核对传送参数与变量。",
                            "Check variables and transfer parameters.",
                        )
                    )
                else:
                    k, x, y = dest[1:4]
                    label = (
                        display(p.name(k))
                        if type(k) is int and k in p.maps
                        else tr("地图不存在", "Missing map")
                    )
                    lines.append(tag + f"→ M{k} ({x}, {y})   {label}")
            from .read_reports import METHOD, transfer_howto

            if readonly and METHOD.search(q):
                lines.append(transfer_howto(en))
            add("review_transfers", "查看传送", "Transfers", ref=ref)
        if "dialogue" in kinds and not detail["dialogue"]:
            lines.append(tr("这个事件没有普通对白。", "No message text on this event."))
        if detail["dialogue"] and not readonly and EDIT.search(q):
            values = fields(text)
            literal = REPLACEMENT.search(text)
            if not re.search(r"改成|改为|换成|替换为|\bto\b|\bwith\b", q):
                values.pop("text", None)
            quotes = QUOTES.findall(text)
            if quotes and (len(quotes) > 1 or "text" not in values):
                values["find"] = quotes[0]
            if literal:
                proposed = replacement(p, ref, text)
                if proposed:
                    values.update(
                        text=proposed["text"],
                        page=proposed["page"],
                        line=proposed["line"],
                    )
                else:
                    values.pop("text", None)
                    lines.append(
                        tr("请核对要修改的对白。", "Check the dialogue to edit.")
                    )
            add("edit", "预览对白修改", "Preview dialogue edit", ref=ref, fields=values)
        if re.search("引用|哪里用|referenc", q, re.I):
            for kind, key in reference_ids(q):
                count = references(p, dict(kind=kind, id=key))["count"]
                label = {"switch": "开关", "variable": "变量"}.get(kind, kind)
                lines.append(
                    tr(
                        f"{label} {key} · 静态引用 {count} 处。",
                        f"{kind} {key} · Static references: {count}",
                    )
                )
                add("references", "查看引用", "References", kind=kind, id=key)
        add("locate", "地图定位", "Show on map", ref=ref)
        if detail["activePage"]:
            add("route_trials", "交互路线", "Paths", ref=ref)
            add("explore_event", "回访与奖励", "Revisit & rewards", ref=ref)
        if (
            detail["dialogue"]
            and not readonly
            and not any(v["op"] == "edit" for v in actions)
        ):
            add("edit", "修改对白", "Edit dialogue", ref=ref)
        return finish()

    ids = reference_ids(q)
    for kind, key in ids:
        r = references(p, dict(kind=kind, id=key))
        count = r["count"]
        lines.append(tr(f"找到 {count} 处引用。", f"References: {count}"))
        for hit in r["rows"][:8]:
            name = (
                f"CE{hit['commonId']}"
                if "commonId" in hit
                else f"M{hit['mapId']} E{hit['eventId']} P{hit['page']}"
            )
            lines.append(
                name
                + "   "
                + tr("写入" if hit["mode"] == "write" else "读取", hit["mode"])
            )
        add("references", "查看引用", "References", kind=kind, id=key)
    if ids:
        return finish()
    from .art_direction import local_review

    if not p.legacy and not {"battle", "quest", "transfer", "forge"}.intersection(
        kinds
    ):
        visual = local_review(p, data, text, en)
        if visual:
            return visual
    if "transfer" in kinds or re.search(
        r"检查工程|检查项目|工程检查|有什么问题|全工程检查|audit|check (the )?project",
        q,
    ):
        r = review_transfers(p)
        lines.append(
            tr(
                f"{r['maps']} 张地图，{r['transfers']} 条传送。{r['errors']} 处错误，{r['warnings']} 项待核查。",
                f"Maps: {r['maps']}   Transfers: {r['transfers']}   Errors: {r['errors']}   Review: {r['warnings']}",
            )
        )
        for item in r["rows"][:5]:
            if item["level"] == "ok":
                continue
            name = display(item.get("name", ""))
            status = item["status"]
            if status == "missing_map":
                lines.append(
                    name
                    + tr(
                        f"指向不存在的地图 {item['target'][0]}。",
                        f" leads to missing map {item['target'][0]}.",
                    )
                )
            elif status in ("no_path", "no_return"):
                lines.append(
                    name
                    + "   "
                    + (
                        tr("没有固定回程", "No fixed return")
                        if status == "no_return"
                        else tr(
                            "从出生地图没有固定路径到达", "No fixed path from spawn"
                        )
                    )
                )
        add("review_transfers", "传送检查", "Transfers")
        if "transfer" not in kinds:
            audit = p.audit()
            lines.append(
                tr(
                    f"全工程检查发现 {audit['errors']} 处错误，{audit['warnings']} 项提醒。",
                    f"Project audit: {audit['errors']} errors and {audit['warnings']} warnings.",
                )
            )
            add("audit", "工程报告", "Project report")
        return finish()
    if (
        mids
        and not data["matches"]
        and re.search(r"检查|核对|验证|验收|check|review|verify", q)
    ):
        from .taskplan import plan
        from .catalog import tool

        checks, _ = plan(p, data, text)
        for row in checks:
            if row["tool"] not in ("review_events", "review_layers"):
                continue
            key = row["args"]["mapId"]
            report = tool(p, row["tool"], row["args"])
            title = f"M{key:03}   {display(p.name(key))}"
            kind = (
                tr("事件", "Events")
                if row["tool"] == "review_events"
                else tr("图层", "Layers")
            )
            n = report["count"]
            lines.append(
                f"{title}   ·   {kind}   " + tr(f"{n} 项待核查", f"{n} to review")
            )
            add(row["tool"], title + " · " + kind, title + " · " + kind, mapId=key)
        if lines:
            return finish()
    if "battle" in kinds:
        trials = battle_args(q)
        if trials:
            from .catalog import tool

            for args in trials:
                try:
                    r = tool(p, "battle_trials", args)
                except (ValueError, IndexError, KeyError, TypeError):
                    lines.append(
                        tr("请核对职业、敌人和等级。", "Check class, enemy and level.")
                    )
                    break
                lines.append(
                    tr(
                        f"职业 {args['classId']} · {args['level']} 级 · 敌人 {args['enemyId']} · {r['trials']} 场",
                        f"Class {args['classId']} · Lv. {args['level']} · Enemy {args['enemyId']} · {r['trials']} trials",
                    )
                )
                lines.append(
                    tr(
                        f"胜率 {r['winRate']:.1%} · 回合中位数 {r['medianTurns']} · 超时 {r['timeouts']}",
                        f"Win rate {r['winRate']:.1%} · Median turns {r['medianTurns']} · Timeouts {r['timeouts']}",
                    )
                )
            add("battle", "战斗与经济", "Battle & economy")
            return finish()
        lines.append(
            tr(
                "选择职业、敌人和等级，模拟胜率、回合数和收益。",
                "Choose a class, enemy and level to simulate wins, turns and income.",
            )
        )
        add("battle", "战斗与经济", "Battle & economy")
    elif "plan" in kinds:
        lines.append(
            tr("查看制作阶段和验收条件。", "Review production stages and checks.")
        )
        add("plan", "制作计划", "Project plan")
    elif (
        kinds
        or mids
        or re.search(r"哪里|在哪|这里|当前|帮助|怎么用|能做什么|help|where", q)
    ):
        m = p.map(mid)
        events = [event_ref(p, mid, e) for e in filter(None, m["events"])]
        lines.append(
            f"{display(p.name(mid))}   M{mid:03}   {m['width']} × {m['height']}   "
            + tr(f"{len(events)} 个事件", f"{len(events)} events")
        )
        choices(events)
        add("review_events", "事件检查", "Events", mapId=mid)
        if not readonly:
            add("new", "创建角色", "Create NPC", mapId=mid)
    else:
        lines.append(
            tr(
                "可以按事件名查路线、对白和回访奖励，也可以检查传送或创建角色。",
                "Look up paths, dialogue or rewards by event name, check transfers or create an NPC.",
            )
        )
        add("audit", "检查工程", "Check project")
        add("search", "搜索工程", "Search")
        if not readonly:
            add("new", "创建角色", "Create NPC", mapId=mid)
        add("settings", "接入模型", "Connect model")
    return finish()
