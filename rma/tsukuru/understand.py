"""Resolve project references from names, dialogue, aliases, IDs and recent turns."""

import re
from unicodedata import normalize

from .orchestration import READ_ONLY, intents
from .project import active, at
from .semantics import (
    CORRECTION,
    EDIT,
    ENEMY,
    POINT,
    PREFIX_LITERAL,
    QUOTES,
    REPLACE_VERB,
    REPLACEMENT,
    reference_ids,
    source_and_destination,
)

DEMO = {
    "雾镇手记": "Fogtown Journal",
    "钟楼街": "Clocktower Street",
    "诊所大厅": "Clinic Lobby",
    "报刊亭": "Newsstand",
    "旧路标": "Old Signpost",
    "学徒": "Apprentice",
    "雾林守卫": "Mistwood Guard",
    "基础攻击": "Basic attack",
}
MAP = re.compile(
    r"(?:地图(?:编号|号|ID)?|マップ|맵|\bmap|(?<![a-z])M)\s*#?\s*(\d+)|(\d+)\s*号地图",
    re.I,
)
EVENT = re.compile(
    r"(?:事件|イベント|이벤트|\bevent|(?<![a-z])e)\s*#?\s*(\d+)|(\d+)\s*号事件", re.I
)
NPC = re.compile(
    r"(?:新增|添加|创建|新建|放置|放个|加个|加一个|放一个|安排|create|add|place).{0,55}(?:npc|角色|人物|商人|店员|售票员|村民|守卫|护士|事件)",
    re.I,
)
FOLLOW = re.compile(
    r"它|他|她|上次|上一轮|上个会话|last (?:task|session|time)|这个|选中|当前事件|selected|该事件|刚才|上一个|那里|那里呢|接着|再看|那边|\b(?:it|its|that|him|her|there|this|again)\b",
    re.I,
)


def fold(s):
    return " ".join(normalize("NFKC", str(s)).casefold().split())


def numbers(rx, text):
    return list(dict.fromkeys(int(a or b) for a, b in rx.findall(text)))


def event_ref(p, mid, event):
    return dict(
        mapId=mid,
        eventId=event["id"],
        name=event["name"][:100],
        mapName=p.name(mid)[:100],
        x=event["x"],
        y=event["y"],
    )


def valid_ref(p, ref):
    if (
        not isinstance(ref, dict)
        or type(ref.get("mapId")) is not int
        or ref["mapId"] not in p.maps
    ):
        return False
    e = at(p.map(ref["mapId"])["events"], ref.get("eventId"))
    if ref.get("fingerprint"):
        from .handoff import event_hash

        if not e or event_hash(e) != ref["fingerprint"]:
            return False
    return bool(e and e["id"] == ref["eventId"] and e["name"][:100] == ref.get("name"))


def latest(p, history):
    for m in reversed(history):
        if m.get("role") != "assistant" or m.get("delivery") in ("已撤销", "已放弃"):
            continue
        ref = m.get("subject")
        return ref if valid_ref(p, ref) else None


def dialogue_blocks(event):
    for number, pg in enumerate(event["pages"], 1):
        lines = pg["list"]
        for i, c in enumerate(lines):
            if c["code"] != 101:
                continue
            end = i + 1
            while end < len(lines) and lines[end]["code"] == 401:
                end += 1
            if end > i + 1 and all(
                v.get("parameters") and isinstance(v["parameters"][0], str)
                for v in lines[i + 1 : end]
            ):
                yield dict(
                    page=number,
                    line=i + 1,
                    text="\n".join(str(v["parameters"][0]) for v in lines[i + 1 : end]),
                )


def brief(p, ref):
    e = p.event(ref["mapId"], ref["eventId"])
    pg = active(e, p.state(), ref["mapId"])
    lines = []
    for block in dialogue_blocks(e):
        lines.append(dict(block, text=block["text"][:180]))
        if len(lines) >= 3:
            break
    return dict(ref, activePage=pg, pages=len(e["pages"]), dialogue=lines)


def _resolve(p, text, aliases=(), history=(), selected=None):
    q = fold(text)
    # Replacement text must never become a target or a new instruction.
    unquoted = QUOTES.sub(" ", q)
    subject = re.split(
        r"(?:\bsaying\b|" + REPLACE_VERB + r')\s*[:：]?\s*(?=[「『“"])', q, maxsplit=1
    )[0]
    groups = intents(unquoted)
    create = bool(NPC.search(unquoted))
    if create or PREFIX_LITERAL.search(text):
        subject = unquoted
    if (
        re.search(r"改成|改为|换成|替换为|对白为|台词为", unquoted)
        and "dialogue" not in groups
        and QUOTES.search(q)
    ):
        groups.append("dialogue")
    result = dict(
        intents=groups,
        focusMap=p.focus,
        focusName=p.name(p.focus)[:100],
        readOnly=bool(READ_ONLY.search(unquoted)),
        createNpc=create,
    )
    if valid_ref(p, selected):
        selected = event_ref(
            p, selected["mapId"], p.event(selected["mapId"], selected["eventId"])
        )
        result["selected"] = selected
    previous = latest(p, history)
    if not create and not (EVENT.search(unquoted) or MAP.search(unquoted)):
        match = ORDINAL.search(unquoted)
        if match:
            recent = next(
                (
                    m
                    for m in reversed(history)
                    if m.get("role") == "assistant"
                    and not m.get("failed")
                    and m.get("delivery") not in ("已撤销", "已放弃")
                ),
                {},
            )
            refs = recent.get("targets", [])
            if refs:
                key = match[0]
                index = ordinal_index(key)
                if index >= len(refs) or not valid_ref(p, refs[index]):
                    result.update(
                        missingEvent=True,
                        mapIds=[],
                        eventIds=[],
                        matches=[],
                        matchCount=0,
                    )
                    return result
                # Resolve by the list actually shown. New, replaced or reordered
                # candidates must never silently change the meaning of an ordinal.
                if len(refs) > 1 and len({r.get("name") for r in refs}) == 1:
                    fresh = [
                        event_ref(p, mid, e)
                        for mid in sorted(p.maps)
                        for e in filter(None, p.map(mid)["events"])
                        if e.get("name") == refs[0]["name"]
                    ]
                    if [(r["mapId"], r["eventId"]) for r in refs] != [
                        (r["mapId"], r["eventId"]) for r in fresh
                    ] or not all(valid_ref(p, r) for r in refs):
                        result.update(
                            ambiguous=True,
                            readOnly=True,
                            mapIds=[],
                            eventIds=[],
                            matches=fresh[:12],
                            matchCount=len(fresh),
                            clarification="候选事件已变化，请重新选择地图和事件编号。",
                        )
                        return result
                previous = refs[index]
                result["ordinal"] = True
    if previous:
        result["previous"] = previous
    alias_index = {}
    for group in aliases:
        for v in group:
            alias_index.setdefault(fold(v), set()).update(fold(w) for w in group)

    from functools import lru_cache

    @lru_cache(maxsize=2048)
    def strength(name):
        key = fold(name)
        names = {key, *alias_index.get(key, ())}
        if p.demo and name in DEMO:
            names.add(fold(DEMO[name]))
        scores = []
        for s in names:
            if not s:
                continue
            hit = s in subject
            if hit and s.isascii():
                hit = bool(
                    re.search(r"(?<!\w)" + re.escape(s) + r"(?!\w)", subject, re.ASCII)
                )
            if hit and (len(s) > 1 or q == s or s in QUOTES.findall(subject)):
                scores.append((3 if s == key else 2, len(s)))
        return max(scores, default=(0, 0))

    source, destination = source_and_destination(unquoted)
    if destination is not None:
        subject = source
        if "transfer" not in groups and POINT.search(destination) and "目标" in source:
            groups.append("transfer")
    # A destination in a question is not a filter on the source event.
    if destination is None and "transfer" in groups:
        parts = re.split(r"带我去|通向|传到|送往|送到|指向", source, maxsplit=1)
        if len(parts) > 1 and MAP.search(parts[1]):
            source = parts[0]
    maps = numbers(MAP, source)
    ids = numbers(EVENT, source)
    pairs = []
    if ids and maps:
        current = None
        tokens = [(i.start(), "map", int(i[1] or i[2])) for i in MAP.finditer(source)]
        tokens += [
            (i.start(), "event", int(i[1] or i[2])) for i in EVENT.finditer(source)
        ]
        for _, kind, number in sorted(tokens):
            if kind == "map":
                current = number
            else:
                pairs.append(
                    (
                        current
                        if current is not None
                        else maps[0]
                        if len(maps) == 1
                        else p.focus,
                        number,
                    )
                )
        pairs = list(dict.fromkeys(pairs))
    if not maps:
        named = {mid: strength(p.name(mid)) for mid in p.maps}
        top = max(named.values())
        maps = [mid for mid, v in named.items() if v == top and v[0]]
    if ids and not pairs and maps:
        pairs = [(mid, eid) for mid in maps for eid in ids]
    result["mapIds"] = maps[:12]
    result["eventIds"] = ids[:12]
    if any(mid not in p.maps for mid in maps):
        result["missingMaps"] = [mid for mid in maps if mid not in p.maps][:8]
    named = []
    quoted = [s for s in QUOTES.findall(subject) if len(s.strip()) >= 2]
    partial = []
    for mid, m in p.maps.items():
        for e in filter(None, m["events"]):
            if ids:
                if (
                    (mid, e["id"]) in pairs
                    if pairs
                    else mid in (maps or [p.focus]) and e["id"] in ids
                ):
                    named.append(((5, 1), event_ref(p, mid, e)))
                continue
            weight = strength(e["name"])
            if weight[0]:
                named.append((weight, event_ref(p, mid, e)))
            elif not create and (not maps or mid in maps):
                if quoted and any(
                    s in fold(b["text"]) for b in dialogue_blocks(e) for s in quoted
                ):
                    named.append(((1, 1), event_ref(p, mid, e)))
                elif len(q) >= 2 and q in fold(e["name"]):
                    partial.append(event_ref(p, mid, e))
    if maps and named and not ids:
        within = [pair for pair in named if pair[1]["mapId"] in maps]
        if within or destination is not None or "transfer" not in groups and not create:
            named = within
    if ids:
        expected = pairs or [(p.focus, eid) for eid in ids]
        found = {(v["mapId"], v["eventId"]) for _, v in named}
        missing = [dict(mapId=m, eventId=e) for m, e in expected if (m, e) not in found]
        if missing:
            result.update(missingEvent=True, missingTargets=missing[:12])
        order = {key: i for i, key in enumerate(expected)}
        named.sort(key=lambda pair: order[(pair[1]["mapId"], pair[1]["eventId"])])
    matches = []
    if named:
        # Keep different explicitly named events, but prefer the longer match
        # when a shorter name is wholly contained in it.
        named.sort(key=lambda item: item[0], reverse=True)
        for score, ref in named:
            key = fold(ref["name"])
            if (
                key
                and any(
                    key != fold(c["name"]) and key in fold(c["name"]) for c in matches
                )
                and not ids
            ):
                continue
            matches.append(ref)
    elif partial:
        matches = partial
        result["partial"] = True
    elif not ids and not maps and not create:
        follow = (
            result.get("ordinal")
            or (
                "route" in groups
                and bool(re.match(r"^(?:那|再|接着|然后|and |then )", unquoted))
                and not EDIT.search(unquoted)
                and not QUOTES.search(text)
            )
            or bool(FOLLOW.search(unquoted))
            or (
                destination is not None
                and bool(
                    re.fullmatch(
                        r"(?:不对[, ]*|请|把|将|改一下|这次|正确的|还是|应该|再|的|传送|落点|目标|坐标|改成|改为|is|the|destination|landing| )+",
                        source,
                    )
                )
            )
            or bool(
                re.fullmatch(
                    r"(?:那|再|然后|看下|看看|查看|检查|再查|再看看|查一下)?(?:怎么走|路线|台词|对白|奖励|分支|回访|会重复收费吗|说什么|怎么去|几步|在哪|dialogue|route|rewards?)(?:呢|吗)?[?？。! ]*",
                    unquoted,
                )
            )
        )
        target = (
            selected
            if selected
            and not result.get("ordinal")
            and re.search("选中|当前事件|这个|selected|this", unquoted)
            else previous or selected
        )
        if follow and valid_ref(p, target):
            matches = [
                event_ref(
                    p, target["mapId"], p.event(target["mapId"], target["eventId"])
                )
            ]
            result["followUp"] = True
    if len(matches) > 1 and len({r["name"] for r in matches}) == 1 and not pairs:
        matches.sort(key=lambda r: (r["mapId"], r["eventId"]))
    result["matches"] = matches[:12]
    result["matchCount"] = len(matches)
    if 1 < len(matches) <= 12:
        from .handoff import event_hash

        for item in matches:
            item["fingerprint"] = event_hash(p.event(item["mapId"], item["eventId"]))
    if (
        len(matches) == 1
        and not result.get("partial")
        and not result.get("missingEvent")
        and not result.get("missingMaps")
    ):
        result["subject"] = brief(p, matches[0])
        if not groups:
            groups.append("event")
    elif len(matches) > 1:
        if (
            ids
            and not result.get("missingEvent")
            and not result.get("missingMaps")
            and len(matches) <= 12
        ):
            result["multiple"] = True
        else:
            result["ambiguous"] = True
    if create and "event" not in groups:
        groups.append("event")
    return result


ORDINAL = re.compile(
    r"前者|后者|第\s*(?:[一二三四五六七八九十两]|\d{1,3})\s*(?:个|项|位|家)|\b(?:first|second|third|fourth|former|latter|last) (?:one|event|npc)\b",
    re.I,
)
SEPARATOR = re.compile(
    r"[，,；;。！？!?\n]+|然后|接着|随后|并且|并(?=把|将)|再(?=查|看|把|检查|验证|确认|将|改)|以及|和|与|、|\b(?:and then|then|and)\b",
    re.I,
)
PRESERVE = re.compile(
    r"^(?:其余|其他|其它|别的|数值|属性|字段|参数|数据|内容|但|并|请|也|都|先|只)*\s*(?:不要|别|不许|禁止|不能|不|无需|不用).{0,4}(?:动|改|编辑|碰)|^(?:don't|do not|never)\s+(?:touch|edit|change|modify)\b",
    re.I,
)


def ordinal_index(key):
    if key in ("后者", "latter one") or key.startswith(("last ", "latter ")):
        return -1
    for i, word in enumerate(("first", "second", "third", "fourth")):
        if key.startswith(word):
            return i
    num = re.search(r"\d+", key)
    if num:
        return int(num[0]) - 1 if int(num[0]) else 999
    return next(
        (
            i
            for i, c in enumerate("一二三四五六七八九十")
            if c in key.replace("两", "二")
        ),
        0,
    )


def clauses(text):
    # Keep punctuation and connectors inside dialogue or coordinates literal.
    masked = QUOTES.sub(lambda m: " " * len(m[0]), text)
    masked = re.sub(r"\d+\s*[,，、]\s*\d+", lambda m: " " * len(m[0]), masked)
    start = 0
    # A complete quoted sentence can be followed directly by another named
    # edit. A quote alone, including punctuation inside it, is never a verb.
    boundaries = [sep.span() for sep in SEPARATOR.finditer(masked)]
    for m in QUOTES.finditer(text):
        if re.match(
            r"[^,，。；;「」“”]{1,32}?(?:的?传送(?:改|设|换|到|去)|的(?:对白|台词)(?:改|设|换))",
            text[m.end() : m.end() + 42],
        ):
            boundaries.append((m.end(), m.end()))
    for a, b in sorted(boundaries):
        if text[start:a].strip():
            yield text[start:a].strip()
        start = b
    if text[start:].strip():
        yield text[start:].strip()


# Separate presentation preferences and protected fields from the targets.
# Only complete clauses may be lifted. Names, dialogue and coordinates remain
# intact, and a protection can never open up general-purpose editing tools.
BOUNDARY = re.compile(r"[，,；;。！？!?\n]+")
OTHER = r"(?:其余|其他|其它|别的|剩下的)(?:一切|所有|任何|的|字段|数据|数值|属性|参数|部分|内容|东西|设置|设定|地方|项目|信息|项|值){0,5}"
LANDING_FIELDS = r"(?:传送的?)?(?:朝向|方向|面向|淡入淡出|淡出淡入|淡入|淡出|过渡)(?:效果|设置|方式)?(?:和|跟|与|及|、)?"
LIMITED = re.compile(
    r"(?:在|但|你|并|也|请|务必|同时|除了这些|只要){0,5}(?:(?:不要|别|不许|不|无需|不用)(?:改动|修改|更改|碰|动|改变|变动|改)\s*(?P<after>"
    + OTHER
    + "|(?:"
    + LANDING_FIELDS
    + r"){1,3})|"
    r"(?:保留|保持)?(?P<before>"
    + OTHER
    + "|(?:"
    + LANDING_FIELDS
    + r"){1,3})(?:的|都|全部|一律|请|仍|照旧|不要|不|别|无需|不用|保持|维持|保留|原样|不变|修改|更改|改动|改|碰|动|变|改变|原状){1,8})(?:的前提下|就行|即可|吧)?"
)
DELIVERY = re.compile(
    r"(?:(?:请|麻烦|劳烦|希望|帮我|并|将|这|把|能|可否|能否|两项|两处|两个|两条|都|同时|一起|一并|合并|更改|修改|改动|仅|只|先|做成|生成|创建|写成|制作|保存为|作为|做|做个|留|出|变|一份|一个|个|份|\s){0,13}(?:草稿|draft)(?:生成|即可|就行了?|可以吗|吗|吧|\s){0,4})"
    r"|(?:在|请|并|用|要求|最后|简单|简短|简明|简要|直接|一句话|回复|回答|答复|报告|点|说明|即可|的前提下){1,10}"
    r"|引号(?:里|内|中)(?:的|只是|是|仅是|仅为|就是|只有){1,4}(?:原文|内容|台词|对白|文本)",
    re.I,
)
GLOBAL_GUARD = re.compile(
    r"(?:请|先|暂时|就|只需|但|都|全程|本次|本轮|务必|仅|也|仍然|保证|要求){0,5}(?:只读|只查看|仅查询|不执行|不修改|(?:工程|项目|游戏|文件)(?:别改|不改|不动|别动|保持原样|保持不变|不用改)|保持(?:工程|项目|游戏|文件)(?:不变|原样)|(?:不要|别|不许|先别|不|禁止|无需)(?:碰|改动|修改|动|改|编辑|更改|写入)(?:任何|整个|游戏|当前|本地|原有|的|工程|项目|文件|数据|内容|东西|草稿){0,6})"
)


def qualifiers(text):
    # Mask without changing character offsets.
    masked = QUOTES.sub(lambda m: " " * len(m[0]), text)
    masked = re.sub(r"\d+\s*[,，、]\s*\d+", lambda m: " " * len(m[0]), masked)
    start = 0
    kept = []
    protected = set()
    guard = False
    removed = False
    for stop in [*BOUNDARY.finditer(masked), None]:
        end = stop.start() if stop else len(text)
        part = text[start:end].strip()
        start = stop.end() if stop else end
        if not part:
            continue
        metadata = re.search(
            r"(?:不用|不要|别|无需)(?:更改|改|动)(?:事件)?(?:名|名字|名称)$", part
        )
        if metadata and metadata.start() and part[metadata.start() - 1] in '」』”"':
            kept.append(part[: metadata.start()])
            protected.add("metadata")
            continue
        # A protection following closing quotation marks is outside the literal.
        tail = re.search(
            r"(?:(?:别动|不要动|别改|不改)(?:另[一外]|其[他余])(?:张|个)?地图(?:上)?的?同名(?:事件|角色|人物|NPC)|(?:另[一外]|其[他余])(?:张|个)?地图(?:上)?的?同名(?:事件|角色|人物|NPC)(?:别动|不改|保持不变|不要动))$",
            part,
            re.I,
        )
        if not tail:
            # A trailing restriction can name the excluded map. Only remove
            # it when there is exactly one different, explicit target map.
            named = re.search(
                r"(?:(?:别改|不要动|不要改|别动)地图\s*(\d{1,5})的?同名(?:事件|角色|人物|NPC)|地图\s*(\d{1,5})(?:的?同名(?:的|角色|事件)|的(?:那个)?|那个)(?:别碰|不动|不要动|不要碰|不改|不要改|保持原样|照旧))$",
                part,
                re.I,
            )
            if named:
                ids = {
                    int(v)
                    for v in re.findall(
                        r"地图\s*(\d{1,5})",
                        masked[: end - len(named[0])] + masked[end:],
                    )
                }
                if len(ids) == 1 and int(named[1] or named[2]) not in ids:
                    tail = named
        if tail and tail.start() and part[tail.start() - 1] in '」』”"':
            kept.append(part[: tail.start()])
            protected.add("otherMaps")
            continue
        scope = re.sub(r"^(?:请|务必|也)?(?:把|将)\s*", "", part)
        limitation = LIMITED.fullmatch(scope)
        # Resolve negative field constraints separately from global prohibitions.
        from .contracts import PARAMS, STAT

        negative = re.fullmatch(
            r"(?:请|先)?(?:别|不要|不|不用|无需|禁止|勿)(?:连带|同时|一起)?(?:动|改动|修改|改|碰|更改)\s*(.+)",
            scope,
        )
        suffix = re.fullmatch(
            r"(.{1,26}?)(?:请|也|先|留着)?(?:(?:别|不要|不|无需|禁止|勿)(?:动|改动|修改|改|碰|更改)|保持原样|保持不变)",
            scope,
        )
        fixed_stat = re.fullmatch(
            r"(.{1,12}?)(?:保持原值|照旧|保持原样|保持不变|不变)", fold(scope)
        )
        if fixed_stat and STAT.fullmatch(fixed_stat[1]):
            protected.add("stat:" + str(PARAMS[fixed_stat[1]]))
            continue
        if negative or suffix:
            target = fold((negative or suffix)[1])
            if target.startswith("它的") and STAT.fullmatch(target[2:]):
                target = target[2:]
            if re.fullmatch(
                r"(?:另[一外]|其[他余])(?:张|个)?地图(?:上)?的?同名(?:事件|角色|人物|npc)",
                target,
            ):
                protected.add("otherMaps")
                continue
            other = re.fullmatch(
                r"地图\s*(\d{1,5})\s*(?:上)?的?同名(?:事件|角色|人物|npc|的)", target
            )
            if other:
                mids = {int(v) for v in re.findall(r"地图\s*(\d{1,5})", masked)}
                if (
                    len(mids) == 2
                    and masked.count(scope) == 1
                    and not re.search(
                        r"地图\s*0*" + str(int(other[1])) + r"(?!\d)",
                        masked.replace(scope, ""),
                    )
                ):
                    protected.add("otherMaps")
                    continue
            # Parse a complete list of protected domains together. Leave
            # mixed or unknown lists untouched, preserving the global guard.
            groups = {
                "台词": "dialogue",
                "对白": "dialogue",
                "地图事件": "maps",
                "地图": "maps",
                "角色": "actors",
                "角色数值": "actors",
                "角色属性": "actors",
                "人物": "actors",
                "敌人": "enemies",
                "敌人属性": "enemies",
            }
            domains = re.split(r"(?:[、和与及]|以及)", target)
            if domains and all(s in groups for s in domains):
                protected.update(groups[s] for s in domains)
                continue
            if target in ("攻击相关参数", "攻击属性", "攻击相关属性"):
                protected.update({"stat:2", "stat:4"})
                continue
            if STAT.fullmatch(target):
                protected.add("stat:" + str(PARAMS[target]))
                continue
            if target in (
                "技能列表",
                "技能",
                "名字",
                "名称",
                "事件名",
                "事件名称",
                "掉落物",
                "掉落",
                "掉落列表",
                "掉落道具",
                "战利品",
            ):
                protected.add("metadata")
                continue
            if target in {"装备", "装备栏", "武器", "防具"}:
                protected.add("equipment")
                continue
            if target in {"地图", "地图数据", "图块", "地图事件"}:
                protected.add("maps")
                continue
            if target in {"人物", "角色", "角色数据"}:
                protected.add("actors")
                continue
            if target in ("敌人", "敌人属性", "敌人数据"):
                protected.add("enemies")
                continue
        if re.fullmatch(
            r"(?:(?:保持|保留)?(?:原|现有)?(?:事件)?(?:名字|名称|名)(?:别改|不变|不改|保持不变)|(?:保持|保留)(?:原|现有)?(?:事件)?(?:名字|名称|名))",
            scope,
        ):
            protected.add("metadata")
            continue
        if re.fullmatch(
            r"(?:仍|继续|请)?(?:(?:保持|保留)(?:现在的|当前的|原有的|已有的?|现有的?)?传送(?:不变|原样)?|(?:现有|原有|当前|已有)?传送(?:点|连接|路线|落点)?(?:保持|维持|照旧|保留|不改|不动|别动|不能动|不能改|不变)(?:原样|原状|不变)?)",
            scope,
        ):
            protected.add("preserveLanding")
            continue
        if re.fullmatch(
            r"(?:另[一外]|其[他余])(?:张|个)?地图(?:上)?的?同名(?:事件|角色|人物|NPC)(?:别动|不改|保持不变|不要动)",
            scope,
            re.I,
        ):
            protected.add("otherMaps")
            continue
        # A list of stat names can qualify the same preservation clause.
        # Carry the slot IDs to planning, so an explicit conflict fails closed.
        if not limitation and ENEMY.search(masked):
            items = re.split(r"\s*(?:和|及|与|、|以及)\s*", scope)
            if (
                len(items) > 1
                and LIMITED.fullmatch(items[-1])
                and re.search("不|别|保持|保留|不变|无需", items[-1])
                and all(STAT.fullmatch(fold(s)) for s in items[:-1])
            ):
                protected.update("stat:" + str(PARAMS[fold(s)]) for s in items[:-1])
                protected.add("other")
                continue
        if GLOBAL_GUARD.fullmatch(part):
            guard = True
        elif limitation and re.search("不|别|无需|保持|保留|原样|照旧|维持", part):
            protected.add("transfer" if re.search("向|淡|过渡", part) else "other")
        elif DELIVERY.fullmatch(part):
            removed = True
        else:
            kept.append(part)
    return (
        ("，".join(kept) if protected or guard or removed else text),
        protected,
        guard,
    )


# Remove only complete, content-free introductory clauses. Keep any
# qualifier that mentions an operation, scope, condition or prohibition.
# Split at full boundaries, then consume only neutral grammatical tokens.
# Never discard a partial clause, a quoted statement, a negation or a number.
INTRO = re.compile(
    r"(?:一共|总计|总共|共)[两三四五六七八九十\d](?:处|项)|"
    r"(?:(?:给我|请|帮我)?(?:同时|一并)?改[两三四五六七八九十\d](?:处|项)|麻烦|拜托|劳烦|请|帮我|你|您|按照|按|照|以下|下面|这些|如下|"
    r"要求|指示|内容|来|帮忙|处理|这一项|这件事|一下|任务|吧|需求|问题|"
    r"(?:我)?有(?:一)?(?:件事|个(?:需求|请求|问题|任务))|"
    r"(?:本|这)(?:轮|次|回合|回|一轮|一次)|在(?:当前|这个|本|该)(?:工程|项目)(?:里|中|内))"
)


def without_preface(text):
    for _ in range(3):
        sep = re.search(r"[。；：:,，]", text[:72])
        if not sep:
            break
        phrase = text[: sep.start()].strip()
        tail = text[sep.end() :].lstrip()
        if not tail or not phrase:
            break
        while phrase:
            token = INTRO.match(phrase)
            if not token:
                return text
            phrase = phrase[token.end() :].lstrip()
        text = tail
    return text


NO_ACTION = re.compile(
    r"(?:怎么(?:样|才能|才可以|才可|去|来)?|如何|怎样)\s*(?:在[^，。？\n]{1,24}?[中里])?\s*(?:把|将|增|删|移|改|替|换|编|建|创|写|做|调|设|生成|修|加|放|导入|撤销|恢复)"
    r"|\bhow\s+(?:do i|can i|should i|to|would i)\s+"
    r"|只读|(?:请|暂时|现在|这次|本轮|先)?(?:不要|禁止|不许|不能|不可|无需|不用|暂不|别|不要再|不要实际|不)(?:真的?|实际|直接|继续|自动|马上|擅自|再|任何|进行|做|做出|产生){0,4}(?:执行|操作|创建草稿|生成草稿|落地|变更工程|应用更改|任何修改)"
    r"|(?:do not|don't|never|without)\s+(?:actually\s+)?(?:execut(?:e|ing)|perform|apply|act on|carry out|run)\b",
    re.I,
)


def _bind_named_clauses(p, text):
    """Normalize complete clauses only for a unique named event in the project."""
    if not re.search(
        "新落点|送往|传送去|传送到|传送目标|代替原话|代替原句|改口说", text
    ):
        return text
    start = 0
    parts = []
    # In a multi-object instruction, separate a literal from the next
    # named edit before binding either object. A period inside stays literal.
    text = QUOTES.sub(
        lambda match: (
            match[0]
            + (
                "，"
                if re.match(
                    r"[^,，。；;「」“”]{1,32}?的?传送(?:改|设|换|到|去)",
                    text[match.end() : match.end() + 42],
                )
                else ""
            )
        ),
        text,
    )
    masked = QUOTES.sub(lambda m: " " * len(m[0]), text)
    masked = re.sub(r"\d+\s*[,，]\s*\d+", lambda m: " " * len(m[0]), masked)
    for sep in [*re.finditer(r"[。；;，,\n]", masked), None]:
        stop = sep.start() if sep else len(text)
        raw = text[start:stop]
        start = stop + 1
        label = None
        reverse = re.fullmatch(
            r"\s*(地图\s*\d+\s*[（(]\s*\d+\s*[,，]\s*\d+\s*[）)])是([^，。；;「」“”]{1,40}?)的?传送的新落点\s*",
            raw,
        )
        direct = re.fullmatch(
            r"\s*(?:把|将|修复)?([^，。；;「」“”]{1,40}?)(?:的?传送[去到]|的?传送目标改到|送往)(地图\s*\d+\s*[（(]\s*\d+\s*[,，]\s*\d+\s*[）)])\s*",
            raw,
        )
        speech = re.fullmatch(
            r"(?:请)?(?:分别处理.{1,4}[，,])?([^，。；;「」“”]{1,40}?)说(「[^「」]+」|“[^“”]+”)这句代替原[话句]",
            raw,
        )
        if not speech:
            speech = re.fullmatch(
                r"\s*(?:请)?(?:让)?([^，。；;「」“”]{1,40}?)改口说(「[^「」]+」|“[^“”]+”)\s*",
                raw,
            )
        if not speech:
            speech = re.fullmatch(
                r"\s*(?:请|再|先|然后|帮我|只)*(?:修改|改|调整)([^，。；;「」“”]{1,40}?)的?(?:第一句(?:话)?|开场白|首句)为\s*(「[^「」]+」|“[^“”]+”)\s*",
                raw,
            )
        if reverse:
            dest, label = reverse.groups()
        elif direct:
            label, dest = direct.groups()
        elif speech:
            label, literal = speech.groups()
            # Preserve the map qualifier in a direct quotation. The two
            # objects of a keep/edit request must be resolved separately.
            if MAP.search(fold(label)):
                raw = label + "的对白改成" + literal
        if (
            label
            and sum(
                bool(e and e.get("name") == label)
                for m in p.maps.values()
                for e in m["events"]
            )
            == 1
        ):
            raw = label + ("的对白改成" + literal if speech else "的传送改到" + dest)
        parts.append(raw + (sep[0] if sep else ""))
    return "".join(parts)


def understand(p, text, aliases=(), history=(), selected=None):
    unquoted = QUOTES.sub(" ", text)
    prohibited = bool(NO_ACTION.search(unquoted))
    # A matched prefix must end at a clause boundary.
    cleaned = without_preface(text) if len(text) <= 6000 else text
    if (
        len(cleaned) <= 6000
        and not prohibited
        and (not READ_ONLY.search(unquoted) or re.search(r"改口说", unquoted))
    ):
        cleaned = _bind_named_clauses(p, cleaned)
    result = _scoped_request(p, cleaned, aliases, history, selected)
    # Binding can use the full request, but a rejected quotation must not
    # introduce a second entity when the user limits the answer to a field.
    if prohibited and QUOTES.search(cleaned):
        from .contracts import STAT

        focus = list(clauses(cleaned))
        if (
            len(focus) > 1
            and re.match(r"^(?:请)?(?:只|仅)(?:报|查|给|列出|告诉)", focus[-1])
            and ENEMY.search(focus[-1])
            and STAT.search(focus[-1])
            and not QUOTES.search(focus[-1])
        ):
            result = _resolve(p, focus[-1], aliases)
            result["positiveText"] = focus[-1]
    if cleaned != text:
        result["withoutIntro"] = cleaned
        result.setdefault("positiveText", cleaned)
    if prohibited:
        result.update(readOnly=True, prohibitChanges=True)
    return result


def _scoped_request(p, text, aliases=(), history=(), selected=None):
    if len(text) <= 6000 and BOUNDARY.search(text):
        from .intent import stat_scope

        scoped = stat_scope(text)
        if scoped:
            core, protected = scoped
            request = _resolve(p, core, aliases, history, selected)
            request.update(positiveText=core, lockedStats=sorted(protected))
            return request
        # The protected event must resolve to a different identity. Never drop
        # a ban that is global, ambiguous or refers to the same object.
        if REPLACEMENT.search(text) or POINT.search(fold(QUOTES.sub(" ", text))):
            fragments = list(clauses(text))
            # A subject followed immediately by an explicit dialogue field
            # can be scoped before resolving a protected namesake.
            attached = []
            for frag in fragments:
                if (
                    attached
                    and REPLACEMENT.search(frag)
                    and re.match(
                        r"^(?:第一句(?:话)?|首句|台词|对白|开场白)(?:换|改|替换|设|更新)",
                        frag,
                    )
                    and re.fullmatch(
                        r"(?:我|请|只|想|要|帮我|先|再|只想)*(?:改|修改|调整|编辑|换)(?:一下)?地图\s*\d+\s*(?:里|上|的|那个)*[^，。；;？]{1,36}",
                        attached[-1],
                    )
                    and not READ_ONLY.search(attached[-1])
                    and not re.search(
                        r"不要|不想|暂不|禁止|不改|别改|无需|照旧|不动|保留|保持|分析|假如|如果",
                        attached[-1],
                    )
                ):
                    attached[-1] += "的" + frag
                else:
                    attached.append(frag)
            fragments = attached
            negatives = [
                f
                for f in fragments
                if re.fullmatch(
                    r".{1,40}(?:不用改了?|不要改|保持不变|保持原样|保留原样|照旧|别碰|别动|不改|不动)|(?:别|不要|无需)(?:动|碰|改|更改|修改|改动).{1,40}",
                    f,
                )
            ]
            positives = [
                f
                for f in fragments
                if REPLACEMENT.search(f)
                or (
                    POINT.search(fold(f))
                    and source_and_destination(fold(QUOTES.sub(" ", f)))[1] is not None
                )
            ]
            if len(negatives) == len(positives) == 1 and all(
                f in negatives + positives
                or re.fullmatch(
                    r"保持(?:现在的|原有的)?传送|(?:请|给我|帮我)?(?:改好|改一下|做成草稿)",
                    f,
                )
                for f in fragments
            ):
                bound = _resolve(p, positives[0], aliases, history, selected)
                keep = _resolve(p, negatives[0], aliases)
                if not keep.get("subject"):
                    label = re.sub("别碰$|别动$", "", negatives[0])
                    refs = [
                        event_ref(p, m, e)
                        for m, d in p.maps.items()
                        for e in d["events"]
                        if e and len(label) >= 2 and label in e["name"]
                    ]
                    if len(refs) == 1:
                        keep["subject"] = refs[0]
                if (
                    bound.get("subject")
                    and keep.get("subject")
                    and not re.search("工程|全部|项目|文件|所有", negatives[0])
                    and (bound["subject"]["mapId"], bound["subject"]["eventId"])
                    != (keep["subject"]["mapId"], keep["subject"]["eventId"])
                ):
                    bound.update(
                        dialogueOnly=bool(REPLACEMENT.search(positives[0])),
                        positiveText=positives[0],
                        preserveFields=["other"],
                    )
                    return bound
        core, protected, guard = qualifiers(text)
        if core and core != text:
            request = _understand(p, core, aliases, history, selected)
            # Do not drop an actual prohibition or a requested global check.
            if guard or (not protected and READ_ONLY.search(QUOTES.sub(" ", text))):
                request["readOnly"] = True
            if protected:
                request["preserveFields"] = sorted(protected)
            request.setdefault("positiveText", core)
            return request
    return _understand(p, text, aliases, history, selected)


def _understand(p, text, aliases=(), history=(), selected=None):
    """Bind each independently actionable clause to its own project references."""
    base = _resolve(p, text, aliases, history, selected)
    # A revision of a quoted literal can inherit the same subject. Do not
    # treat a second named object as a correction of the first.
    literals = list(REPLACEMENT.finditer(text))
    if len(literals) == 2 and base.get("subject") and not base["readOnly"]:
        middle = text[literals[0].end() : literals[1].start()]
        if CORRECTION.search(middle) and re.fullmatch(
            r"(?:等等|等一下|我|应该|还是|请|再|最后|实际|直接|把它|改成|改为|用|是|[\s，。,;；!！:：])*",
            CORRECTION.sub("", middle),
        ):
            base["positiveText"] = (
                text[: literals[0].start()] + text[literals[1].start() :]
            )
            return base
    if base["createNpc"] or "forge" in base["intents"] or len(text) > 6000:
        return base
    parts = list(clauses(text))
    # When several literal edits are followed by delivery instructions,
    # keep the edits intact. Never remove an unknown instruction or a guard.
    if len(literals) > 1:
        while len(parts) > 1 and not QUOTES.search(parts[-1]):
            tail = fold(parts[-1])
            if not re.fullmatch(
                r"(?:请|把|将|存|另存|并|为|生成|包含|这|两|个|项|条|处|修改|改动|一起|一并|合并|完成|的|一份|草稿|即可|就好| )+",
                tail,
            ) or not re.search("草稿|合并完成", tail):
                break
            parts.pop()
    if not 2 <= len(parts) <= 12:
        return base
    # A protection on another object must never become a new edit target.
    protected = [s for s in parts if PRESERVE.search(fold(QUOTES.sub(" ", s)))]
    if (
        protected
        and base["readOnly"]
        and not any(
            EDIT.search(QUOTES.sub(" ", s)) for s in parts if s not in protected
        )
    ):
        # A global read-only qualifier is not another task.
        parts = [
            s
            for s in parts
            if s not in protected or _resolve(p, s, aliases).get("matches")
        ]
        if len(parts) < 2 or any(s in protected for s in parts):
            return base
        protected = []
    if protected and all(
        re.fullmatch(
            r"(?:请|但|其他|其余|别的|其它|属性|数值|字段|参数|数据|内容|部分|的|都|一律|全部|不要|不许|别|不|动|改|碰|修改|变|保持不变)+",
            s,
        )
        and re.search("其他|其余|别的|其它", s)
        for s in protected
    ):
        positive = [s for s in parts if s not in protected]
        if len(positive) == 1 and ENEMY.search(positive[0]) and not base["matches"]:
            scoped = _resolve(p, positive[0], aliases, history, selected)
            if not scoped["readOnly"]:
                scoped["statOnly"] = True
                return scoped
    if protected:
        positive = [s for s in parts if s not in protected]
        if len(positive) != 1 or not EDIT.search(QUOTES.sub(" ", positive[0])):
            return base
        request = _resolve(p, positive[0], aliases, history, selected)
        if (
            not request.get("subject")
            or request["readOnly"]
            or "dialogue" not in request["intents"]
        ):
            return base
        for s in protected:
            exclusion = _resolve(p, s, aliases)
            if (
                (
                    not exclusion["matches"]
                    and not re.search(
                        r"奖励|金币|开关|坐标|位置|行走图|其[他余]|rewards?|gold|position|sprite",
                        s,
                        re.I,
                    )
                )
                or any(
                    (v["mapId"], v["eventId"])
                    == (request["subject"]["mapId"], request["subject"]["eventId"])
                    for v in exclusion["matches"]
                )
                or re.search(
                    r"工程|项目|任何|所有|全部|草稿|文件|一切|project|anything|files?",
                    s,
                    re.I,
                )
            ):
                return base
        request.update(dialogueOnly=True, positiveText=positive[0])
        return request
    if (
        len(base["matches"]) < 2
        and len(list(REPLACEMENT.finditer(text))) < 2
        and not (REPLACEMENT.search(text) and POINT.search(QUOTES.sub(" ", fold(text))))
        and not base.get("missingTargets")
        and not (base["matches"] and ENEMY.search(QUOTES.sub(" ", text)))
        and not re.search(
            r"开关|变量|全工程|all maps|variable|switch|胜率|win rate",
            QUOTES.sub(" ", text),
            re.I,
        )
    ):
        return base
    records = []
    prev = None
    for part in parts:
        words = fold(QUOTES.sub(" ", part))
        if records and re.fullmatch(
            r"(?:然后|并|请|再|简短|简要|最后|直接|简单|只|一句话|\s)*(?:回复|报告|告知|答复)(?:我|哦|吧|即可|就好)*",
            words,
        ):
            continue
        if records and re.fullmatch(
            r"(?:仅|先|只|请|做成|保存为|生成|创建|做|加入|保留为|产出|提交)*(?:一份)?草稿"
            r"|(?:简单|简短|简要|直接|最后|请|用一句话)*(?:答复|报告|回复|回答|说明|汇报)(?:步数|新旧|改后|原有|交互站位|目的地|落点|坐标|修改结果|结果|和|及|与|、)*"
            r"|(?:交互站位|改后落点|新落点|最短步数|步数|改后坐标)"
            r"|(?:请|并|再|只|直接|最后|简明|简单|简短|回答|答复|告诉我|返回|列出|给我|汇报|说明|报告|说一下|说清楚|给出|用一句话|附上|提供|标出|最短|路程|路|步数|站位|落点|结果|坐标|新|原|目标|地图编号|交互|的|和|多少步|位置|新版|即可){1,16}"
            r"|(?:核对|检查|确认)(?:坐标|数值|结果)?后(?:简短|简单|直接|简要)?(?:回复|回答|答复)",
            words,
        ):
            continue
        if words in (
            "不分先后",
            "先后不限",
            "顺序不限",
            "按任意顺序",
            "in any order",
            "先",
            "请",
            "帮我",
            "只读",
            "只检查",
            "只看",
            "先查",
            "请先",
            "first",
            "read only",
            "read-only",
        ):
            continue
        context = (
            history
            if prev is None
            else [*history, dict(role="assistant", subject=prev)]
        )
        sub = _resolve(p, part, aliases, context, selected)
        if not sub.get("matches") and (
            READ_ONLY.fullmatch(words.strip(" ."))
            or GLOBAL_GUARD.fullmatch(words)
            or re.fullmatch(r"(?:保持|保留)(?:工程|项目)原样(?:不要|别)改", words)
        ):
            continue
        if sub.get("missingMaps") or sub.get("missingEvent"):
            # A bare E number may inherit the preceding map.
            if not sub["mapIds"] and sub["eventIds"] and prev:
                sub = _resolve(p, "M" + str(prev["mapId"]) + " " + part, aliases)
            if sub.get("missingMaps") or sub.get("missingEvent"):
                base.pop("subject", None)
                base.update(
                    {
                        k: sub[k]
                        for k in ("missingEvent", "missingTargets", "missingMaps")
                        if k in sub
                    }
                )
                return base
        if prev and sub["eventIds"] and not sub["mapIds"]:
            sub = _resolve(p, "M" + str(prev["mapId"]) + " " + part, aliases)
        ref = sub.get("subject")
        if (
            not ref
            and not sub["matches"]
            and prev
            and REPLACEMENT.search(part)
            and re.match(
                r"^(?:再|并|把|将|其|它的|他的|她的|的)*(?:回访|再次|首句|首次|第.{1,3}页|对白|台词|改成|改为)",
                words,
            )
        ):
            ref = prev
        if (
            not ref
            and prev
            and not sub["matches"]
            and re.match(
                r"^(?:那个|该|它的|这个|其|这个事件的|the same |that )(?:传送|落点|奖励|路线|对白|路径|目标|route|landing|reward)",
                words,
                re.I,
            )
        ):
            ref = prev
        if (
            not ref
            and records
            and "battle" in records[-1]["intents"]
            and re.fullmatch(r"各?\s*\d+\s*(?:场|次|trials|runs)", words)
        ):
            records[-1]["text"] += "，" + part
            continue
        if not ref and not (
            not sub["matches"]
            and (
                reference_ids(words)
                or "battle" in sub["intents"]
                or re.search(
                    r"(?:项目|工程|全地图|all maps|project).*(?:检查|传送|transfer|audit)|检查(?:工程|项目|传送)|查传送|check transfers",
                    words,
                )
            )
        ):
            if len(REPLACEMENT.findall(text)) >= 2:
                base["unresolvedStep"] = part[:200]
                base.pop("subject", None)
            return base
        rec = dict(text=part, intents=sub["intents"])
        if ref:
            prev = ref
            rec["ref"] = {
                k: ref[k] for k in ("mapId", "eventId", "name", "mapName", "x", "y")
            }
        records.append(rec)
    if len(records) < 2:
        return base
    merged = []
    for rec in records:
        if (
            merged
            and rec["intents"] == ["battle"]
            and merged[-1]["intents"] == ["battle"]
            and not rec.get("ref")
            and not merged[-1].get("ref")
        ):
            merged[-1]["text"] += "，" + rec["text"]
        elif (
            merged
            and rec.get("ref")
            and rec["ref"] == merged[-1].get("ref")
            and not any(
                EDIT.search(QUOTES.sub(" ", v["text"])) for v in (rec, merged[-1])
            )
        ):
            merged[-1]["text"] += "，" + rec["text"]
            merged[-1]["intents"] = list(
                dict.fromkeys(merged[-1]["intents"] + rec["intents"])
            )
        else:
            merged.append(rec)
    records = merged
    if len(records) < 2:
        return base
    # A shared predicate applies to the preceding list of bare names.
    for i in range(len(records) - 2, -1, -1):
        r, n = records[i : i + 2]
        if not r.get("ref") or not n.get("ref"):
            continue
        if (
            r["intents"] == ["event"]
            and not re.search(
                r"奖励|回访|金币|重复|开关|分支|reward|revisit|gold", r["text"], re.I
            )
            and not EDIT.search(r["text"])
        ):
            if REPLACEMENT.search(n["text"]):
                if not base.get("ambiguous") and not base.get("multiple"):
                    base["unresolvedStep"] = r["text"][:200]
                return base
            r["intents"] = n["intents"]
            r["shared"] = n.get("shared", n["text"])
    refs = {
        (r["ref"]["mapId"], r["ref"]["eventId"]): r["ref"]
        for r in records
        if r.get("ref")
    }
    if (
        len(refs) == 1
        and len(records) == 2
        and all(x.get("ref") for x in records)
        and len(REPLACEMENT.findall(text)) < 2
    ):
        return base
    if base.get("missingMaps"):
        return base
    for key in ("ambiguous", "partial", "missingTargets", "missingEvent", "subject"):
        base.pop(key, None)
    base.update(
        steps=records, matches=list(refs.values()), matchCount=len(refs), multiple=True
    )
    base["intents"] = list(
        dict.fromkeys(k for step in records for k in step["intents"])
    )
    if len(refs) == 1:
        base["subject"] = brief(p, next(iter(refs.values())))
    return base


def event_capabilities(p, ref):
    """Infer evidence available at the selected record without authorizing edits."""
    e = p.event(ref["mapId"], ref["eventId"])
    operations = {
        cmd.get("code") for page in e.get("pages", []) for cmd in page.get("list", [])
    }
    return {
        name
        for name, codes in (
            ("dialogue", {101, 401}),
            ("transfer", {201}),
            ("choice", {102}),
        )
        if codes & operations
    }
