"""Resolve independent clauses against the original request and project.

Offsets refer to the unmodified user string. Quoted payloads never become
commands. An incomplete binding cannot grant additional write authority.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from .contracts import (
    COMPARISONS,
    PARAMS,
    STAT,
    STAT_KEYS,
    Unresolved,
    transfer_contract,
)
from .semantics import QUOTES, ENEMY, POINT, REPLACEMENT, CORRECTION
from .understand import MAP, event_ref, fold, numbers

KEEP = re.compile(r"保持|保留|照旧|不变|原样|别动|不动|不改|不用动|不要动|别改|维持")
PRED = re.compile(
    r"不低于|不高于|低于|小于|高于|超过|大于|不足|等于|没到|未满|达到|不到"
)
SET = re.compile(
    r"(?:设|改|调|调整|补|设置|变|提高|降低|加|减|升|降)(?:为|成|到|至)\s*(\d{1,8})(?![\d.%])"
)
DESTINATION = re.compile(
    r"(?:应当|应该|需要|要|改为|改成)?(?:通往|送往|传送到|传到|指向|改至|改到|改为|改去|移至|改成|设为|调整到|调整为)(?=\s*(?:地图|m\d|map\b|\d+号地图))",
    re.I,
)
SPEAK = re.compile(r"(?:改口|改为|改成|改说)(?:说|讲|道)?\s*[：:]?\s*$")


@dataclass(frozen=True)
class Clause:
    start: int
    end: int
    raw: str
    command: str


def clauses(text):
    masked = QUOTES.sub(lambda m: " " * len(m[0]), text)
    original = masked
    masked = re.sub(r"(?<=\d)[,，](?=\s*\d)", " ", masked)
    start = 0
    breaks = list(re.finditer(r"[，,。；;\n]", masked))
    offsets = {m.start(): m.end() for m in breaks}
    for lit in QUOTES.finditer(text):
        i = lit.end()
        if re.match(r"[^，,。；;\n]{1,26}?(?:传送|落点)", masked[i:]):
            offsets.setdefault(i, i)
    for end in [*sorted(offsets), len(text)]:
        if text[start:end].strip():
            yield Clause(start, end, text[start:end], original[start:end].strip())
        start = offsets.get(end, end)


def predicate(p, text):
    """Read two complementary alternatives, independently of their order."""
    from .orchestration import READ_ONLY

    q = fold(QUOTES.sub(" ", text))
    # Only a hold attached to a numeric comparison is local to that branch.
    for part in clauses(q):
        if READ_ONLY.search(part.command) and not (
            KEEP.search(part.command)
            and re.search(r"\d|否则|其余|其他情况", part.command)
            and not re.search(
                "工程|全局|禁止|只查|只看|只读|只想|先别|不执行|方案|不要改|不修改",
                part.command,
            )
        ):
            return
    ids = numbers(ENEMY, q)
    fields = {PARAMS[x[1]] for x in STAT.finditer(q)}
    if (
        p.legacy
        or len(ids) != 1
        or len(fields) != 1
        or not KEEP.search(q)
        or re.search(
            r"假设|假如|分析|是否|怎么|方案|如果.*会|[%?]|不要改|禁止|除非|或者改|否则改",
            q,
        )
    ):
        return
    pairs = list(SET.finditer(q))
    if len(pairs) != 1 or len(re.findall(r"\d+", ENEMY.sub("", q))) not in (2, 3):
        return
    parts = [c.command for c in clauses(q)]
    change = next((x for x in parts if SET.search(x)), "")
    if KEEP.search(change) or re.search(r"不(?:要|用)|别|禁止", change):
        return
    comparisons = []
    for part in parts:
        m = re.search(r"(" + PRED.pattern + r")\s*(\d{1,8})(?![\d.])", part)
        if m:
            op = {"未满": "低于", "没到": "低于", "不到": "低于", "达到": "不低于"}.get(
                m[1], m[1]
            )
            comparisons.append((op, int(m[2]), bool(KEEP.search(part))))
        elif match := re.search(
            r"(\d{1,8})\s*(?:或(?:者)?更高|及以上|或以上|以上)", part
        ):
            comparisons.append(("不低于", int(match[1]), bool(KEEP.search(part))))
    if len(comparisons) == 1 and not re.search(
        r"否则|其他情况|其余|不然|未超过|没超过|达到或超过|足够|才", q
    ):
        return
    if not comparisons or len(comparisons) > 2:
        return
    opposite = {
        "低于": "不低于",
        "小于": "不低于",
        "不足": "不低于",
        "高于": "不高于",
        "大于": "不高于",
        "超过": "不高于",
        "不高于": "高于",
        "不低于": "低于",
    }
    tests = [(opposite.get(op) if keep else op, v) for op, v, keep in comparisons]
    op, limit = tests[-1]
    if not op or any(
        v != limit or COMPARISONS.get(a) != COMPARISONS[op] for a, v in tests
    ):
        return
    if all(keep for _, _, keep in comparisons) and not re.search(
        "否则|其余|不然|其他情况", change
    ):
        return
    idx = fields.pop()
    rows = p.db.get("Enemies", [])
    if (
        not 0 < ids[0] < len(rows)
        or not rows[ids[0]]
        or len(rows[ids[0]].get("params", [])) != 8
    ):
        return
    value = rows[ids[0]]["params"][idx]
    target = int(pairs[0][1])
    if type(value) is not int or not int(idx == 0) <= target <= 99999999:
        return
    matched = COMPARISONS[op](value, limit)
    return dict(
        id=ids[0],
        field=STAT_KEYS[idx],
        current=value,
        operator=op,
        threshold=limit,
        target=target,
        matched=matched,
        apply=matched and target != value,
    )


def stat_scope(text):
    """Resolve a local exclusion only if retained and changed slots are disjoint."""
    from .contracts import CHANGE, VALUE, RELATIVE
    from .orchestration import READ_ONLY

    q = fold(text)
    if (
        not ENEMY.search(q)
        or not STAT.search(q)
        or QUOTES.search(q)
        or re.search(
            r"如果|若|否则|[?？]|如何|怎么|假设|方案|查询|是否|只查|只看|先别|不要执行|建议|地图|事件|工程|项目|对白|变量|开关|全局",
            q,
        )
    ):
        return
    ids = numbers(ENEMY, q)
    if len(ids) != 1:
        return
    parts = [v.command for v in clauses(q) if v.command]
    protected = set()
    positives = []
    only = None
    subject = None
    for part in parts:
        clean = ENEMY.sub("", part).strip()
        tokens = {PARAMS[m[1]] for m in STAT.finditer(clean)}
        tail = STAT.sub("", clean).strip()
        if len(tokens) == 1 and re.fullmatch(r"(?:除了|除去|除开)", tail):
            if only is not None:
                return
            only = next(iter(tokens))
            continue
        if only is not None and re.fullmatch(
            r"(?:的)?(?:其他|其它|其余)?(?:参数|属性|数值)(?:全|都)?(?:无需改|不要调整|别动|不动|别改|不改|不用动|保持原样)",
            clean,
        ):
            if not ENEMY.search(part):
                return
            subject = ENEMY.search(part)[0]
            protected.update(set(range(8)) - {only})
            continue
        if tokens and re.fullmatch(
            r"(?:的)?(?:[和与及、\s]|以及)*(?:全|都)?(?:不要调整|无需调整|不要动|不要改|不用改|别动|不动|不变|照旧|别改|不改|保持原样|保持不变)",
            tail,
        ):
            protected.update(tokens)
            if ENEMY.search(part):
                subject = ENEMY.search(part)[0]
            continue
        if (
            READ_ONLY.search(part)
            or not tokens
            or not CHANGE.search(part)
            or not (VALUE.search(part) or RELATIVE.search(part))
        ):
            return
        positives.append(part)
    if not protected or not positives:
        return
    core = "，".join(positives)
    slots = {PARAMS[m[1]] for m in STAT.finditer(core)}
    if slots & protected or (only is not None and slots != {only}):
        return
    if not ENEMY.search(core):
        if not subject:
            return
        core = subject + "的" + core
    return core, protected


def bind_values(q):
    """Associate prefix amounts and corrections without crossing field boundaries."""
    tokens = list(STAT.finditer(q))
    if not tokens or len(set(ENEMY.findall(q))) != 1:
        return q
    if re.search("除了|除开|除去", q) and len(tokens) > 1:
        first = tokens[0]
        if (
            PARAMS[first[1]] == PARAMS[tokens[1][1]]
            and re.search(r"(?:除了|除开|除去)\s*$", q[: first.start()])
            and KEEP.search(q[first.end() : tokens[1].start()])
            and "敌人" in q[first.end() :]
        ):
            q = q[: first.start()] + q[first.end() :]
    # A bound delta to the left belongs to the following field, not the
    # preceding assignment. Keep percentage and old-value checks downstream.
    q = re.sub(
        r"(增加|减少|加|减|提高|降低)\s*(\d{1,8}\s*点)\s*(" + STAT.pattern + r")",
        r"\3\1\2",
        q,
    )
    q = re.sub(
        r"((?:当前|现在|原来)?(?:是|为))\s*(\d{1,8})\s*,?\s*(?:我|请)?(?:想|要|希望)?(?=(?:调|改|设|调整)(?:为|到|成|至))",
        r"从\2",
        q,
    )
    return q


def corrected(part):
    if not CORRECTION.search(part):
        return part
    tail = CORRECTION.split(part)[-1].strip(" ,:。")
    value = re.fullmatch(
        r"(?:最后|最终|实际)?(?:要的|想要的|目标|数值|值)?(?:是|用|为|定为|按)?\s*(\d{1,8})点?[。.]?",
        tail,
    )
    return "=" + value[1] if value else part


def candidates(p, head):
    mids = numbers(MAP, fold(head))
    if len(mids) > 1:
        return []
    found = []
    for mid, m in p.maps.items():
        if mids and mid not in mids:
            continue
        for e in m.get("events", []):
            if e and len(e.get("name", "").strip()) >= 2 and e["name"] in head:
                found.append(event_ref(p, mid, e))
    return found


def evidence(text):
    """Extract requested effects before planning. No tool arguments as input."""
    needs = []
    for c in clauses(text):
        cmd = fold(c.command)
        if not cmd or re.search(r"不要|禁止|先别|假设|只分析|只讨论|举例", cmd):
            continue
        lit = REPLACEMENT.search(c.raw)
        quoted = QUOTES.search(c.raw)
        if quoted and (
            lit
            or SPEAK.search(c.raw[: quoted.start()])
            or re.search(
                r"(?:修改|改|替换|调整)[^，。；？]{1,36}(?:首句|第一句(?:话)?|开场白)为\s*$",
                c.raw[: quoted.start()],
            )
        ):
            needs.append(
                dict(kind="dialogue", span=[c.start, c.end], literal=(lit or quoted)[1])
            )
        dest = DESTINATION.search(cmd)
        pt = POINT.search(cmd)
        if dest and pt and pt.start() > dest.start():
            maps = numbers(MAP, cmd[dest.end() : pt.start()])
            if len(maps) == 1 and not re.search("新建|创建|生成|新增|双向", cmd):
                needs.append(
                    dict(
                        kind="transfer",
                        span=[c.start, c.end],
                        destination=[maps[0], int(pt[1]), int(pt[2])],
                    )
                )
    return needs


def mixed_attributes(p, text, data, needs):
    """Keep consecutive scalar clauses together when event edits surround them."""
    from .contracts import enemy_contract, CHANGE
    from .orchestration import READ_ONLY

    if (
        not needs
        or p.legacy
        or any(
            data.get(k)
            for k in (
                "quest",
                "prohibitChanges",
                "readOnly",
                "preserveFields",
                "createNpc",
                "missingMaps",
                "missingEvent",
                "followUp",
                "condition",
                "lockedStats",
                "clarification",
            )
        )
    ):
        return
    q = fold(QUOTES.sub(" ", text))
    if (
        len(numbers(ENEMY, q)) != 1
        or READ_ONLY.search(q)
        or KEEP.search(q)
        or re.search(
            r"建议|如果|假如|怎么|如何|只有|假设|要是|先别|不许|不想|别|不改|不要|否则|若|禁止|调整前|原计划|之前|问问|解释|仅看|取消|撤销|创建|新增|[?？]",
            q,
        )
    ):
        return
    spans = {tuple(x["span"]) for x in needs}
    stats = []
    for part in clauses(text):
        val = fold(part.command)
        if (part.start, part.end) in spans:
            if ENEMY.search(val) or STAT.search(val):
                return
            continue
        if (
            not val
            or not STAT.search(val)
            or not CHANGE.search(val)
            or QUOTES.search(part.raw)
        ):
            return
        if not stats and not ENEMY.search(val):
            return
        if re.search(
            r"角色|职业|玩家|主角|装备|武器|道具|技能|物品|事件|特性|开关|变量|地图|经验|奖励|掉落|金币|战斗|胜率|等级|攻击方式|说明",
            val,
        ):
            return
        stats.append(val)
    if len(stats) < 2:
        return
    try:
        return enemy_contract(p, ",".join(stats))
    except Unresolved:
        return


def bind_events(p, text, data, needs, rows, readonly):
    """Resolve disjoint, named changes locally. Never guess between duplicates."""
    from .taskplan import replacement

    if not needs or data.get("quest") or data.get("createNpc") or p.legacy:
        return rows, readonly
    q = QUOTES.sub(" ", text)
    if (
        data.get("prohibitChanges")
        or data.get("unresolvedStep")
        or data.get("missingMaps")
        or re.search(
            r"假设|分析|建议|是否|如何|如果|若|方案|先别|禁止|只读|不要|别改|别动|不改|[?？]|新建|创建|新增|示例|举例|取消|撤回|不执行",
            q,
        )
    ):
        return rows, readonly
    if (
        data.get("readOnly")
        or readonly
        and not data.get("ambiguous")
        and not data.get("partial")
    ):
        return rows, readonly
    bindings = []
    for need in needs:
        a, b = need["span"]
        raw = text[a:b]
        cmd = QUOTES.sub("", raw)
        dest = DESTINATION.search(cmd)
        head = cmd[: dest.start()] if dest and need["kind"] == "transfer" else cmd
        refs = candidates(p, head)
        if len(refs) != 1 or re.search(r"事件\s*\d|[Ee]\d|别的|另一个|不是|除外", head):
            return rows, readonly
        ref = refs[0]
        if any(
            KEEP.search(part.command)
            and (
                ref["mapId"] in numbers(MAP, fold(part.command))
                or ref["name"] in part.command
                and not MAP.search(part.command)
            )
            for part in clauses(text)
        ):
            return rows, readonly
        need["object"] = [ref["mapId"], ref["eventId"]]
        if need["kind"] == "dialogue":
            if not REPLACEMENT.search(raw):
                raw = (
                    raw[: QUOTES.search(raw).start()]
                    + "的对白改为"
                    + QUOTES.search(raw)[0]
                )
            args = replacement(p, ref, raw)
            if not args:
                return rows, readonly
            row = dict(tool="revise_dialogue", args=args)
        else:
            if not dest:
                return rows, readonly
            try:
                row = transfer_contract(
                    p, fold(head + "传送改到" + cmd[dest.end() :]), ref
                )
            except Unresolved:
                return rows, readonly
            if not row:
                return rows, readonly
        bindings.append((ref, row))
    if not bindings:
        return rows, readonly
    # Only disambiguate clauses with a local identity. Never broaden a
    # protected or read-only assignment on the strength of a model guess.
    if data.get("ambiguous") or data.get("partial"):
        if (
            data.get("readOnly")
            or data.get("preserveFields")
            or data.get("missingEvent")
        ):
            return rows, readonly
        if not all(
            not KEEP.search(c.command)
            or MAP.search(c.command)
            or re.fullmatch(
                r"(?:其他|现有|已有)?(?:物品|道具|装备|数据库|属性|变量|开关)(?:都)?(?:保留|保持不变|不动|不改|不变)",
                c.command,
            )
            for c in clauses(text)
        ):
            return rows, readonly
        if len(bindings) == 1 and not MAP.search(q):
            return rows, readonly
        data.update(
            ambiguous=False,
            partial=False,
            matches=[v for v, _ in bindings],
            matchCount=len(bindings),
            multiple=len(bindings) > 1,
            mapIds=list(dict.fromkeys(v["mapId"] for v, _ in bindings)),
        )
        data.pop("subject", None)
        if len(bindings) == 1:
            data["subject"] = bindings[0][0]
        readonly = False
    if not readonly and bindings and not data.get("preserveFields"):
        subjects = {(ref["mapId"], ref["eventId"]): ref for ref, _ in bindings}
        if len(subjects) > 1:
            # A single global subject cannot stand in for multiple objects.
            # Keep the identities attached to their own effects.
            data.pop("subject", None)
            data.update(
                matches=list(subjects.values()), matchCount=len(subjects), multiple=True
            )
        data["mapIds"] = list(
            dict.fromkeys(
                [*data.get("mapIds", []), *(ref["mapId"] for ref, _ in bindings)]
            )
        )
    for ref, row in bindings:
        if not any(r["tool"] == row["tool"] and r["args"] == row["args"] for r in rows):
            rows.append(row)
        if row["tool"] == "revise_event" and not any(
            r["tool"] == "inspect_map"
            and r["args"].get("eventId") == ref["eventId"]
            and r["args"].get("mapId") == ref["mapId"]
            for r in rows
        ):
            rows.append(
                dict(
                    tool="inspect_map",
                    args=dict(mapId=ref["mapId"], eventId=ref["eventId"]),
                    transfer=True,
                    verify=True,
                )
            )
    return rows, readonly
