"""Resolve project references from names, dialogue, aliases, IDs and recent turns."""

import re
from unicodedata import normalize

from .orchestration import READ_ONLY, intents
from .project import active, at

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
    r"(?:地图|マップ|맵|\bmap|(?<![a-z])M)\s*#?\s*(\d+)|(\d+)\s*号地图", re.I
)
EVENT = re.compile(
    r"(?:事件|イベント|이벤트|\bevent|(?<![a-z])e)\s*#?\s*(\d+)|(\d+)\s*号事件", re.I
)
QUOTES = re.compile(r'["“「『《](.*?)["”」』》]', re.S)
NPC = re.compile(
    r"(?:新增|添加|创建|新建|放置|放个|加个|加一个|放一个|安排|create|add|place).{0,55}(?:npc|角色|人物|商人|店员|售票员|村民|守卫|护士|事件)",
    re.I,
)
FOLLOW = re.compile(
    r"它|他|她|这个|选中|当前事件|selected|该事件|刚才|上一个|那里|那里呢|接着|再看|那边|\b(?:it|its|that|him|her|there|this|again)\b",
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


def understand(p, text, aliases=(), history=(), selected=None):
    q = fold(text)
    # Replacement text must never become a target or a new instruction.
    subject = re.split(
        r"(?:改成|改为|换成|修改为|替换为|台词为)\s*(?=[「『“\"])|\b(?:saying|to)\s+(?=\")",
        q,
        maxsplit=1,
    )[0]
    unquoted = QUOTES.sub(" ", q)
    groups = intents(unquoted)
    create = bool(NPC.search(unquoted))
    if create:
        subject = unquoted
    if (
        re.search(r"改成|改为|换成|替换为", unquoted)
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

    maps = numbers(MAP, unquoted)
    ids = numbers(EVENT, unquoted)
    if not maps:
        named = {mid: strength(p.name(mid)) for mid in p.maps}
        top = max(named.values())
        maps = [mid for mid, v in named.items() if v == top and v[0]]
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
                if mid in (maps or [p.focus]) and e["id"] in ids:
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
    if maps and named:
        within = [pair for pair in named if pair[1]["mapId"] in maps]
        if within or "transfer" not in groups and not create:
            named = within
    if ids and not named:
        result["missingEvent"] = True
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
        follow = bool(FOLLOW.search(unquoted)) or bool(
            re.fullmatch(
                r"(?:那|再|然后|看下|看看|查看|检查|再查|再看看|查一下)?(?:怎么走|路线|台词|对白|奖励|分支|回访|会重复收费吗|说什么|怎么去|几步|在哪|dialogue|route|rewards?)(?:呢|吗)?[?？。! ]*",
                unquoted,
            )
        )
        target = (
            selected
            if selected and re.search("选中|当前事件|这个|selected|this", q)
            else previous or selected
        )
        if follow and valid_ref(p, target):
            matches = [
                event_ref(
                    p, target["mapId"], p.event(target["mapId"], target["eventId"])
                )
            ]
            result["followUp"] = True
    result["matches"] = matches[:12]
    result["matchCount"] = len(matches)
    if len(matches) == 1 and not result.get("partial"):
        result["subject"] = brief(p, matches[0])
        if not groups:
            groups.append("event")
    elif len(matches) > 1:
        result["ambiguous"] = True
    if create and "event" not in groups:
        groups.append("event")
    return result
