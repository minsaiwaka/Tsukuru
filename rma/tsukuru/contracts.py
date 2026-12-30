"""Derive expected state from user instructions, before seeing model output."""

import re

from .project import at
from .review import goal_met
from .semantics import CORRECTION, ENEMY, POINT, TRANSFER_WRITE, source_and_destination
from .store import check, dump
from .understand import MAP, fold, numbers

PARAMS = {
    "魔法攻击力": 4,
    "魔法攻击": 4,
    "魔法防御力": 5,
    "魔法防御": 5,
    "物理攻击力": 2,
    "物理防御力": 3,
    "物理攻击": 2,
    "物理防御": 3,
    "最大魔法值": 1,
    "最大mp": 1,
    "速度": 6,
    "运气": 7,
    "生命值": 0,
    "生命": 0,
    "血量": 0,
    "最大生命值": 0,
    "最大hp": 0,
    "hp": 0,
    "mhp": 0,
    "魔法值": 1,
    "魔力值": 1,
    "mp": 1,
    "mmp": 1,
    "攻击力": 2,
    "物攻": 2,
    "atk": 2,
    "防御力": 3,
    "防御": 3,
    "攻击": 2,
    "物防": 3,
    "def": 3,
    "魔攻": 4,
    "mat": 4,
    "魔防": 5,
    "mdf": 5,
    "敏捷": 6,
    "agi": 6,
    "幸运": 7,
    "luk": 7,
}
STAT = re.compile(
    r"(?<![a-z])("
    + "|".join(sorted(map(re.escape, PARAMS), key=len, reverse=True))
    + r")(?![a-z])",
    re.I,
)
VALUE = re.compile(
    r"(?:至少为|最多为|至多为|不低于|不高于|增至|升到|调为|调成|调至|定为|变为|变成|改作|改到|加到|降到|降至|减至|设置成|调整成|增加到|提升至|降低至|调整为|设置为|设定为|提高到|减少到|改为|改成|设为|换成|调到|调高到|调低到|调整到|提高至|降低到|提升到|设成|改至|设到|改|=|\bto\b)\s*(\d{1,8})(?!\d|\.\d|\s*%)",
    re.I,
)
CHANGE = re.compile(
    r"至少为|最多为|至多为|不低于|不高于|改|变为|变成|定为|调为|上调|下调|上浮|下浮|调成|调到|调至|增至|升到|加到|降到|降至|减至|加上?|减去?|[+-]\s*\d|调整|调高|降低|调低|提高|增加|减少|提升|设置|设为|设成|设到|设定|换成|=|\b(?:add|subtract|set|change|raise|reduce|increase|decrease|update)\b",
    re.I,
)
QUESTION = re.compile(
    r"如何|怎样|怎么改|能否修改|是否|怎么办|建议|只给方案|只讲|不执行|假设|假如|如果|会怎样|会怎么样|会不会|\bwhat if\b|\bhow would\b|\bhow (?:to|can|do)|\bexplain\b",
    re.I,
)


class Unresolved(ValueError):
    """A requested edit cannot be bound to a unique postcondition."""


def require(ok, msg):
    if not ok:
        raise Unresolved(msg)


STAT_KEYS = ("HP", "MP", "ATK", "DEF", "MAT", "MDF", "AGI", "LUK")
RELATIVE = re.compile(
    r"(增加|加上|提高|提升|调高|减少|减去|降低|调低|加|减|[+-]|\bby\b)\s*(\d{1,8})(?!\d|\.\d|\s*%)(\s*点)?",
    re.I,
)


def stat_value(part, current, direction):
    part = (
        part.replace("减掉", "减去")
        .replace("扣除", "减去")
        .replace("加上去", "加上")
        .replace("上调", "调高")
        .replace("下调", "调低")
        .replace("上浮", "调高")
        .replace("下浮", "调低")
    )
    require(
        not re.search(
            r"\d\s*(?:倍|成|级|档|格|个百分点|[x×]|times?\b)|(?:点|%)\s*(?:还是|或)\s*(?:百分比|%|点)",
            part,
        ),
        "请确认这项属性要改到的具体数值，或增减多少点、百分之几。",
    )
    old = re.search(r"(?:从|由|\bfrom\b)\s*(\d+)", part)
    if old:
        require(int(old[1]) == current, "指定的原值与工程不一致，请核对。")
    rejected = re.fullmatch(
        r"\s*(?:不是|并非)(?:要)?(?:改成|设为|改为|调到)\d{1,8}\s*[,;]\s*(?:而是|最终|最后|实际|请)(.+)[。.]?",
        part,
    )
    if rejected:
        part = rejected[1]
    # A correction may repeat the value, omitting the field and its verb.
    revision = re.fullmatch(
        r"\s*(?:调|改|设)(?:为|到|成)\s*\d{1,8}[,。;]\s*"
        r"(?:不对[,\s]*|等等[,\s]*|不[,\s]+|最后还是|最终还是)"
        r"(?:我要的)?(?:最终值是|最后用|最终用|改为|调为|设为|改成)\s*(\d{1,8})[点。.,; ]*",
        part,
    )
    if revision:
        part = "=" + revision[1]
    part = re.sub(r"^\s*降(?=\s*\d{1,8}\s*点)", "降低", part)
    from .intent import corrected

    part = corrected(part)
    if CORRECTION.search(part):
        latest = CORRECTION.split(part)[-1].strip(" ,:。")
        if re.fullmatch(r"\d{1,8}点?", latest):
            latest = "=" + latest
        part = latest
    # Percentages describe a relative change. A % after an absolute
    # assignment is ambiguous, and cannot silently become a point value.
    pct = re.search(
        r"(增加|加|提高|提升|调高|减少|减|降低|调低|[+-]|\bby\b)\s*(\d{1,3})(?:\.(\d{1,2}))?\s*%",
        part,
    )
    if pct:
        require(
            len(re.findall(r"\d+(?:\.\d+)?\s*%", part)) == 1
            and not VALUE.search(part)
            and not RELATIVE.search(part),
            "请确认百分比和目标值。",
        )
        op, digits, tenths = pct.groups()
        sign = (
            direction
            if op == "by"
            else -1
            if op in ("减少", "减", "降低", "调低", "-")
            else 1
        )
        require(sign, "请明确百分比方向。")
        points = int(digits) * 100 + int((tenths or "").ljust(2, "0"))
        return (current * (10000 + sign * points) + 5000) // 10000
    if re.fullmatch(r"\s*(加|减)\s*\d{1,8}\s*[。,.，、]?\s*", part):
        part = part.strip("。,.，、 ") + "点"
    exact = VALUE.findall(part)
    deltas = list(RELATIVE.finditer(part))
    require(len(exact) + len(deltas) == 1, "请指定每项属性的目标值或增减点数。")
    if exact:
        value = int(exact[0])
        if re.search("至少为|不低于", part):
            return max(current, value)
        if re.search("最多为|至多为|不高于", part):
            return min(current, value)
        return value
    op, digits, unit = deltas[0].groups()
    if op == "by":
        require(direction, "请明确增减方向。")
        sign = direction
    else:
        require(
            unit
            or op in ("+", "-")
            or re.search("现有|当前|原有|基础|原值|额外|再", part),
            "请用点数说明增减幅度。",
        )
        sign = -1 if op in ("减少", "减去", "降低", "调低", "减", "-") else 1
    return current + sign * int(digits)


# Only an explicit, single-record predicate may yield a conditional edit.
# Unknown branches, including mixed fields, remain read-only.
COMPARISONS = {
    "低于": int.__lt__,
    "不足": int.__lt__,
    "小于": int.__lt__,
    "高于": int.__gt__,
    "超过": int.__gt__,
    "大于": int.__gt__,
    "不低于": int.__ge__,
    "不高于": int.__le__,
    "等于": int.__eq__,
}
PREDICATE = re.compile(
    r"(?:请)?(?:先)?(?:查|检查|看|核实|核对|确认)?(?:一下)?\s*敌人\s*(\d{1,8})\s*的?\s*"
    r"(?:只在|仅在)?(?:现有|当前)?(?P<subject>[a-z一-龥]{1,6}?)\s*,?\s*"
    r"(?:(?:若|如果|只有|当)\s*(?P<test>[a-z一-龥]{0,6}?)\s*)?(?P<op>"
    + "|".join(COMPARISONS)
    + r")\s*(\d{1,8})\s*"
    r"(?:就|则|才|时)\s*(?:把|将)?(?P<target>[a-z一-龥]{0,6}?)\s*"
    r"(?:调到|改到|改成|改为|设为|调整为|设成|补到|降低到|提高到)\s*(\d{1,8})\s*[,;]\s*"
    r"(?:足够|否则|其他情况|达到或超过)(?:则|就)?(?:别动|不要动|不动|不改|保留|保持不变|保持|一项都不能改|只告诉我实际[a-z一-龥]{1,6})"
    r"(?:,?并报原值)?[。.]?"
)


def branch(p, q):
    q = re.sub(r"^只有(?=敌人\s*\d+)", "", q)
    if re.search(r"(?:高于|大于|超过)\s*\d+\s*才", q):
        q = re.sub(r"(?:没|未)超过就不动(?:,\s*报当前值)?[。.]?$", "否则不动", q)
    # Allow a heading only when it names exactly the same record.
    prefix, sep, tail = q.partition(",")
    if sep and re.fullmatch(
        r"(?:给|把)?敌人\s*\d+的?(?:数值|属性|参数)?(?:做个|做|设个|设)?(?:保底|上限|下限|封顶)",
        prefix,
    ):
        if ENEMY.findall(prefix) == ENEMY.findall(tail):
            q = tail.strip()
    m = PREDICATE.fullmatch(q)
    if not m or p.legacy:
        return
    index = PARAMS.get(m["subject"])
    if index is None or any(
        PARAMS.get(m[k]) != index for k in ("test", "target") if m[k]
    ):
        return
    eid, _, _, op, limit, _, value = m.groups()
    row = at(p.db.get("Enemies", []), int(eid))
    if not row or row.get("id") != int(eid) or len(row.get("params", [])) != 8:
        return
    current = row["params"][index]
    if type(current) is not int:
        return
    if "达到或超过" in q and op not in {"低于", "小于", "不足"}:
        return
    matched = COMPARISONS[op](current, int(limit))
    applies = matched and current != int(value)
    return dict(
        id=int(eid),
        field=STAT_KEYS[index],
        current=current,
        operator=op,
        threshold=int(limit),
        target=int(value),
        apply=applies,
        matched=matched,
    )


def attribute_pairs(q, stats):
    """A parallel list needs an explicit order, a 1:1 match and distinct slots."""
    if len(stats) < 2 or not re.search("分别|依次|都|均|统一|按.*顺序", q):
        return
    if not re.search(
        r"(?:^|[。;,](?:之后|然后|再|另|再把|另把)?)(?:请|帮我|把|将|让|修改|调整|设置|仅|只|\s)*敌人\s*\d+\s*[,的]?\s*$",
        q[: stats[0].start()],
    ):
        return
    if not all(
        re.fullmatch(r"\s*(?:和|、|,|与|及|以及)\s*", q[a.end() : b.start()])
        for a, b in zip(stats, stats[1:])
    ):
        return
    # Restrict parallel values to the current subject. Leave an independently
    # requested dialogue clause to the event planner.
    tail = q[stats[-1].end() :]
    other = re.search(
        r"[,;。]\s*(?:再|还|并|同时|另外)?(?:改|把|将|另把|修改).{1,40}(?:对白|台词|第一句|首句)",
        tail,
    )
    if other and not re.search(r"\d|敌人|属性|参数", tail[other.start() :]):
        q = q[: stats[-1].end() + other.start()]
    tail = q[stats[-1].end() :].lstrip(" ,")
    shared = re.fullmatch(
        r"\s*(?:都|均|统一)(?:改到|改为|调到|调成|改成|设为|设置为|调为|调整为|设成|变成)\s*(\d{1,8})[。.]?",
        tail,
    )
    if shared:
        require(len({PARAMS[m[1]] for m in stats}) == len(stats), "属性名称重复。")
        return q[: stats[0].start()] + ",".join(m[1] + "=" + shared[1] for m in stats)
    values = re.fullmatch(
        r"\s*(?:分别|依次|按(?:这个|上述|以上)?顺序)(?:改为|调到|调成|改成|设为|设置为|调为|调整为|设成|变成)\s*(\d{1,8}(?:\s*(?:和|、|,|与|及|以及)\s*\d{1,8})+)(?:,\s*(?:别换顺序|不要调换顺序|别弄反))?[。.]?",
        tail,
    )
    if not values:
        return
    nums = re.findall(r"\d+", values[1])
    require(
        len(nums) == len(stats) and len({PARAMS[m[1]] for m in stats}) == len(stats),
        "属性与数值需要一一对应。",
    )
    return q[: stats[0].start()] + ",".join(m[1] + "=" + v for m, v in zip(stats, nums))


def enemy_contract(p, q):
    # Isolate explicit assignment syntax from introductory field lists.
    from .intent import bind_values

    q = bind_values(q.replace("调整至", "调至"))
    heading = re.fullmatch(
        r"(?:只|仅)?(?:修改|调整|设置)(敌人\s*\d+)的?([^。;:]+)[。;:](.+)", q
    )
    if heading:
        listed = re.split(r"\s*(?:、|和|与|,)\s*", heading[2])
        slots = [PARAMS.get(k) for k in listed]
        actual = [PARAMS[v[1]] for v in STAT.finditer(heading[3])]
        if None not in slots and len(slots) >= 2:
            require(
                len(set(slots)) == len(slots) and sorted(slots) == sorted(actual),
                "列出的属性与指定值不匹配。",
            )
            q = heading[1] + " " + heading[3]
    # Discard only a fully delimited, explicitly withdrawn past proposal.
    q = re.sub(
        r"[。;]\s*(?:之前|先前|原来)(?:那个|的)?[a-z一-龥]{1,6}(?:改成|设为|改为)\d{1,8}的方案(?:作废|取消)[。.]?$",
        "",
        q,
    )
    enemies = [int(a or b) for a, b in ENEMY.findall(q) if len(a or b) <= 8]
    stats = list(STAT.finditer(q))
    if (
        not enemies
        or not stats
        or not CHANGE.search(q)
        or QUESTION.search(q)
        or re.search("怎么(?:把|将)", q)
    ):
        return
    if paired := attribute_pairs(q, stats):
        q = paired
        stats = list(STAT.finditer(q))
    if not CHANGE.search(q[stats[0].start() :]) and re.search(
        r"是多少|多少|当前|查询|查看|现在|查一下|核对|what|check", q
    ):
        return
    require(not p.legacy and len(set(enemies)) == 1, "请指定一个可编辑的敌人编号。")
    key = enemies[0]
    enemy = at(p.db.get("Enemies", []), key)
    require(
        key > 0
        and enemy
        and enemy.get("id") == key
        and len(enemy.get("params", [])) == 8,
        "请核对敌人编号和数值。",
    )
    before = enemy["params"][:]
    after = before[:]
    fields = []
    for i, m in enumerate(stats):
        index = PARAMS[m[1].lower()]
        part = q[m.end() : stats[i + 1].start() if i + 1 < len(stats) else None]
        if re.search(r"(?:调整|设置|修改)\s*敌人", q) and re.match(r"\s*至\s*\d", part):
            part = re.sub(r"^\s*至", "调至", part)
        part = re.sub(
            r"^(\s*(?:改|调|设)(?:为|成|到)\s*\d+),\s*不,\s*(?=改为|调为|设为)",
            r"\1,不对,",
            part,
        )
        if index in fields:
            require(
                (
                    CORRECTION.search(q[stats[i - 1].end() : m.start()])
                    or re.search(r"算了|最后|最终", q[stats[i - 1].end() : m.start()])
                    and VALUE.search(part)
                )
                and PARAMS[stats[i - 1][1]] == index,
                "同一属性出现多次，请确认目标值。",
            )
            fields.remove(index)
        if re.match(
            r"\s*(?:(?:仍|继续)?(?:保留|保持原样|不变|不动|维持原值|保持不变|不跟着调))",
            part,
        ):
            fields.append(index)
            continue
        prefix = q[stats[i - 1].end() if i else 0 : m.start()]
        direction = (
            -1
            if re.search(r"\b(?:reduce|decrease)\b|减少|降低|调低", prefix)
            else 1
            if re.search(r"\b(?:increase|raise)\b|增加|提高|调高", prefix)
            else 0
        )
        if direction and re.match(r"^\s*\d+\s*点", part):
            part = ("+" if direction == 1 else "-") + part
        delta = re.search(
            r"\b(add|subtract)\s+(\d{1,8})\s+points?\s+(to|from)\b", prefix
        )
        if delta and (delta[1], delta[3]) in (("add", "to"), ("subtract", "from")):
            part = ("+" if delta[1] == "add" else "-") + delta[2] + " " + part
        # A leading change verb can govern several values written as field=number
        # or field 为 number. A question about the existing record never qualifies.
        if re.search(r"(?:修改|调整|设置|设定|更改)\s*(?:敌人|怪物)", q) and re.match(
            r"\s*为\s*\d", part
        ):
            part = re.sub(r"^\s*为", "=", part)
        value = stat_value(part, before[index], direction)
        require(
            int(index == 0) <= value <= 99999999, "属性值超出范围，生命值必须大于零。"
        )
        after[index] = value
        fields.append(index)
    args = dict(enemyId=key, name=enemy["name"], params=after)
    goal = dict(kind="enemy", **args)
    keys = STAT_KEYS
    changes = [dict(field=keys[i], before=before[i], after=after[i]) for i in fields]
    return dict(tool="draft_foe", args=args, goal=goal, prior=before, changes=changes)


def transfer_contract(p, q, ref):
    if not TRANSFER_WRITE.search(q) or QUESTION.search(q):
        return
    head, tail = source_and_destination(q)
    if tail is None:
        if not POINT.search(q):
            return
        # Do not turn an unrecognised destination into a source-map edit.
        raise Unresolved("请指定传送的目标地图和落点。")
    if len(POINT.findall(tail)) > 1:
        revised = CORRECTION.split(tail)[-1]
        if revised == tail:
            # A self-interruption can replace the destination. Do not guess
            # between ordinary coordinate lists or a second named event.
            pause = re.split(
                r"(?:等一下|等等|且慢|\bwait\b)[\s,。!]*", tail, flags=re.I
            )
            if len(pause) == 2 and re.match(
                r"(?:我要|还是用|改用|换成|i mean\b|use\b)\s*(?:地图|map|m\d|\()",
                pause[1],
            ):
                revised = pause[1]
        if revised != tail and len(POINT.findall(revised)) == 1:
            if not numbers(MAP, revised):
                original = numbers(MAP, tail[: -len(revised)])
                require(len(original) == 1, "请明确更正后的目标地图。")
                revised = "地图" + str(original[0]) + " " + revised
            tail = revised
    points = POINT.findall(tail)
    require(ref and len(points) == 1, "请指定一个传送事件和一组目标坐标。")
    mid, eid = ref["mapId"], ref["eventId"]
    src = p.event(mid, eid)
    page = re.search(r"(?:第\s*(\d+)\s*页|(?:page|p)\s*#?\s*(\d+))", head)
    line = re.search(r"(?:第\s*(\d+)\s*行|(?:line|l)\s*#?\s*(\d+))", head)
    rows = [
        (pi, li, c["parameters"])
        for pi, pg in enumerate(src["pages"], 1)
        for li, c in enumerate(pg["list"], 1)
        if c["code"] == 201
        and (not page or int(page[1] or page[2]) == pi)
        and (not line or int(line[1] or line[2]) == li)
    ]
    require(len(rows) == 1, "请确认传送所在的事件页和指令行。")
    pi, li, old = rows[0]
    require(len(old) >= 4 and old[0] == 0, "请核对变量传送的目标。")
    maps = numbers(MAP, tail)
    if not maps:
        maps = [k for k in p.maps if fold(p.name(k)) and fold(p.name(k)) in tail]
    if not maps and re.fullmatch(
        r"\s*(?:坐标|落点)?\s*\(?\s*\d+\s*[,、]\s*\d+\s*\)?[.!?。 ]*", tail
    ):
        maps = [old[1]]
    require(len(maps) == 1 and maps[0] in p.maps, "请核对传送目标地图。")
    to = maps[0]
    x, y = map(int, points[0])
    dest = p.map(to)
    require(
        0 <= x < dest["width"] and 0 <= y < dest["height"], "传送落点超出目标地图。"
    )
    fields = dict(mapId=mid, eventId=eid, page=pi, line=li, toMap=to, toX=x, toY=y)
    return dict(
        tool="revise_event",
        args=dict(type="transfer", **fields),
        goal=dict(kind="transfer", **fields),
        prior=old[:4],
    )


def goals_for(rows):
    goals = []
    for row in rows:
        a = row["args"]
        if "goal" in row:
            goals.append(row["goal"])
        elif row["tool"] == "revise_dialogue":
            goals.append(
                dict(kind="dialogue", **{k: v for k, v in a.items() if k != "oldText"})
            )
        elif row["tool"] == "draft_event":
            goals.append(
                dict(kind="event", **{k: a[k] for k in ("mapId", "x", "y", "name")})
            )
    return goals


def contains(g, expected):
    # bool and int compare equal in Python, but are different JSON values.
    return all(k in g and dump(g[k]) == dump(v) for k, v in expected.items())


def validate_goals(rows, goals):
    required = goals_for(rows)
    for expected in required:
        check(
            any(contains(g, expected) for g in goals),
            "验收条件与用户指定的目标不一致。请登记 " + dump(expected),
        )
    if any("goal" in row for row in rows):
        check(len(goals) == len(required), "验收条件包含额外目标，请核对本轮任务。")


def matching_edit(rows, name, args):
    if not any("goal" in r for r in rows):
        return
    allowed = [
        r
        for r in rows
        if r["tool"] == name
        and name in ("revise_event", "draft_foe", "revise_dialogue", "draft_event")
    ]
    for row in allowed:
        if contains(args, row["args"]):
            return row
    check(False, "修改超出用户指定范围。请核对工具、事件、页、行、坐标或完整参数。")


def check_before(p, row):
    a = row["args"]
    if row["tool"] == "revise_event":
        c = p.event(a["mapId"], a["eventId"])["pages"][a["page"] - 1]["list"][
            a["line"] - 1
        ]
        check(
            c["code"] == 201 and c["parameters"][:4] == row["prior"],
            "传送已变化，请重新核对。",
        )
    elif row["tool"] == "draft_foe":
        check(
            p.db["Enemies"][a["enemyId"]]["params"] == row["prior"],
            "敌人数值已变化，请重新核对。",
        )


def stage_checked(p, row):
    """Replay scoped enemy edits as a parameter patch, never a record replacement."""
    a = row["args"]
    check_before(p, row)
    name = row["tool"]
    if name == "revise_event":
        from .routes import Grid
        from .transfers import landing

        status = landing(Grid(p, a["toMap"], sparse=True), a["toX"], a["toY"])
        check(status == "clear", "传送落点未通过静态检查，请确认目标位置。" + status)
    if name == "draft_foe":
        name = "patch_enemy_params"
        a = dict(a, before=row["prior"])
    result = p.stage(name, a)
    check(goal_met(p, row["goal"]), "草稿回读与用户要求不符，已撤回此次操作。")
    return name, a, result
