"""Validate answers against current-revision observations.

Based on the final-answer check lifecycle in Hugging Face smolagents
(agents.py, Apache-2.0, Copyright 2024 The HuggingFace Inc. team) and
Pydantic AI's output validator/retry flow (_output.py, MIT).
Tsukuru changes: typed project observations, per-target checks, ordered
feedback for corrections, and a hard stop on unresolved discrepancies.
"""

import re

from .contracts import PARAMS, STAT
from .semantics import POINT, words
from .understand import MAP

COUNT = re.compile(
    r"(?<![\d.])(\d{1,8}|[零〇一二两三四五六七八九十百千]+)\s*(?:步|格|steps?\b|tiles?\b)",
    re.I,
)
NUMERALS = "零一二三四五六七八九"
BAD_MAP = re.compile(
    r"不存在|未找到|无效|缺失|丢失|错误|未定义|找不到|未配置|无法|异常|missing|not found|invalid|doesn.t exist|does not exist",
    re.I,
)
GOOD_MAP = re.compile(
    r"(?:目标|目的|地图|传送|落点|状态|检查|验证|结果|map|transfer|landing|target).{0,24}?(?:存在|正常|可用|有效|无误|没问题|没有问题|无异常|无问题|可达|通过|成功|安全|exists?|valid|works?|ok|correct|fine|safe|passed)|(?:一切|全部|完全)正常|^正常[。! ]*$",
    re.I,
)


def integer(value):
    if value.isdigit():
        return int(value)
    total = unit = 0
    for c in value.replace("两", "二").replace("〇", "零"):
        if c in NUMERALS:
            unit = NUMERALS.index(c)
        else:
            total += (unit or 1) * {"十": 10, "百": 100, "千": 1000}[c]
            unit = 0
    return total + unit


def ground(receipt, result):
    """Keep a small exact fact even if the provider view later gets compacted."""
    if receipt.get("error"):
        return
    if receipt["tool"] == "route_trials":
        routes = result.get("routes", [])
        receipt["fact"] = dict(
            distance=routes[0]["distance"] if routes else None,
            singleMap=bool(routes and len(routes[0].get("legs", [])) == 1),
            conditionalEvents=result.get("conditionalEvents", []),
            stop=result.get("stop", ""),
            moves=[
                r["legs"][0].get("moves", [])
                for r in routes
                if len(r.get("legs", [])) == 1
                and r["distance"] == routes[0]["distance"]
                and r["distance"] <= 60
            ],
            positions=[
                r["at"]
                for r in routes
                if r.get("at") and r["distance"] == routes[0]["distance"]
            ],
        )
    elif receipt["tool"] == "inspect_cell" and "shadowQuadrants" in result:
        receipt["fact"] = dict(
            shadow=result["shadow"],
            quarters=result["shadowQuadrants"],
            stars=result["starLayers"],
            filled=result.get("nonEmptyLayers", []),
        )
    elif receipt["tool"] == "sprites" and result.get("motion"):
        receipt["fact"] = dict(
            drift=[
                {d["direction"]: d["drift"] for d in a["directions"]}
                for a in result["motion"]
            ]
        )
    elif receipt["tool"] == "inspect_map" and isinstance(result.get("landing"), dict):
        receipt["fact"] = dict(
            landings=[
                {
                    k: v
                    for k, v in r.items()
                    if k in ("page", "line", "target", "status")
                }
                for r in result["landing"]["rows"]
            ]
        )
    elif receipt["tool"] == "database" and result.get("attributes"):
        receipt["fact"] = dict(attributes=result["attributes"])
    elif receipt["tool"] == "battle_trials":
        receipt["fact"] = dict(
            winRate=result.get("winRate"),
            trials=result.get("trials"),
            medianTurns=result.get("medianTurns"),
            timeouts=result.get("timeouts"),
            wins=result.get("wins"),
            losses=result.get("losses"),
            netGold=result.get("netGoldPerAttempt"),
        )
    elif receipt["tool"] == "references":
        receipt["fact"] = dict(count=result.get("count"))


def facts(p, job):
    current = []
    for step in job.get("work", []):
        a = step["args"]
        for r in reversed(job["evidence"]):
            if (
                r["revision"] == p.rev
                and r["tool"] == step["tool"]
                and r.get("fact")
                and all(r["args"].get(k) == v for k, v in a.items())
            ):
                current.append(dict(step=step["tool"], args=a, **r["fact"]))
                break
    return current


def related(p, rows, text):
    """Match evidence to named clauses, falling back to request order for lists."""
    markers = []
    for i, row in enumerate(rows):
        a = row["args"]
        if "eventId" not in a:
            continue
        name = p.event(a["mapId"], a["eventId"])["name"].strip()
        pattern = rf"m0*{a['mapId']}\s*e0*{a['eventId']}(?!\d)"
        if name:
            pattern += "|" + re.escape(name.casefold())
        for m in re.finditer(pattern, text):
            markers.append((m.start(), i))
    markers.sort()
    if len(set(i for _, i in markers)) != len(rows):
        return []
    return [
        (
            rows[idx],
            text[pos : markers[k + 1][0] if k + 1 < len(markers) else len(text)],
        )
        for k, (pos, idx) in enumerate(markers)
    ]


DIRECTION = r"[上下左右](?:\s*[x×*]\s*\d{1,4})?"
PATH = re.compile(DIRECTION + r"(?:\s*(?:→|->|再)\s*" + DIRECTION + r"){1,127}")


def wrong_path(p, text, route, positions):
    """Replay complete, explicitly ordered direction lists on the initial grid."""
    from .routes import Grid

    if not positions or not route.get("singleMap") or not route.get("distance"):
        return False
    mid, x, y = p.start
    if route["args"]["mapId"] != mid:
        return False
    # A prose direction must agree with the next explicit coordinate pair.
    # Use the actual grid so that looping edges remain valid.
    grid = None
    for move in re.finditer(
        r"(?:先|向|往|再)([上下左右])(?:移|走|行)?(?:一|1)步[^。；\n()]{0,16}"
        r"\((\d{1,5}),\s*(\d{1,5})\)\s*(?:→|->)\s*\((\d{1,5}),\s*(\d{1,5})\)",
        text,
    ):
        d = {"上": 8, "下": 2, "左": 4, "右": 6}[move[1]]
        if grid is None:
            grid = Grid(p, mid, sparse=True)
        if dict(grid.exits((int(move[2]), int(move[3])))).get(d) != (
            int(move[4]),
            int(move[5]),
        ):
            return True
    text = re.sub(r"[上下左右]{3,128}", lambda m: "→".join(m[0]), text)
    for seq in PATH.finditer(text):
        tokens = re.findall(r"([上下左右])(?:\s*[x×*]\s*(\d{1,4}))?", seq[0])
        if sum(int(n or 1) for _, n in tokens) != route["distance"]:
            if not re.search(
                r"片段|局部|部分|前几步|开头|最后几步",
                text[max(0, seq.start() - 25) : seq.start()],
            ):
                return True
            continue
        if grid is None:
            grid = Grid(p, mid, sparse=True)
        here = (x, y)
        for direction, count in tokens:
            d = {"上": 8, "下": 2, "左": 4, "右": 6}[direction]
            for _ in range(int(count or 1)):
                here = dict(grid.exits(here)).get(d)
                if here is None:
                    return True
        if here not in positions:
            return True
    return False


def route_checks(p, text, rows, goals):
    routes = [r for r in rows if "distance" in r]
    if not routes:
        return
    grouped = related(p, routes, text) if len(routes) > 1 else []
    if grouped:
        for r, part in grouped:
            yield from route_checks(p, part, [r], goals)
        return
    from .read_reports import FACING

    # Explicit direction legends are independent of path validity.
    if any(
        FACING[int(code)] != label
        for code, label in re.findall(
            r"(?<!\d)([2468])\s*(?:=|代表|表示)\s*(?:向|朝)?([上下左右])", text
        )
    ):
        yield "方向编号与工程不符，请核对移动方向。"
    claims = [integer(x) for x in COUNT.findall(text)]
    distances = [r["distance"] for r in routes]
    if len(routes) > 1:
        if claims and (
            any(c not in distances for c in claims)
            or (len(claims) == len(routes) and claims != distances)
        ):
            yield "各事件的最短步数与路线回执不符，请逐一核对。"
        return
    distance = distances[0]
    positions = {(a["x"], a["y"]) for a in routes[0].get("positions", [])}
    if wrong_path(p, text, routes[0], positions):
        yield "按所述方向无法到达交互站位，请按路线回执核对方向，或仅报告步数和终点。"
    for point in POINT.finditer(text):
        prefix = text[max(0, point.start() - 22) : point.start()]
        if positions and re.search(
            r"(?:交互(?:站位|位置|点|格)|互动站位|interaction (?:tile|position))[\s:为在是于(]*$",
            prefix,
        ):
            if tuple(map(int, point.groups())) not in positions:
                yield "最短路线的交互站位与路线回执不符，请核对终点。"
    if distance is None:
        if claims or re.search(r"路线正常|可以到达|路径可达|能走到", text):
            yield "当前工程未找到可达站位。"
    elif (claims and claims[0] != distance) or re.search(
        r"无法到达|不可达|没有可达站位|unreachable|no path", text
    ):
        yield f"本次路线回执为最短 {distance} 步。"


TRIGGER_MISMATCH = "触发方式与事件页不符，请区分接触触发和朝向。"


def landing_checks(p, text, rows, goals):
    # Three-number destinations and raw six-field MV transfer commands
    # are not x,y pairs. Convert them first, ignoring other numeric arrays.
    text = re.sub(
        r"\[\s*0\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*\d+\s*,\s*\d+\s*\]",
        r"M\1 (\2,\3)",
        text,
    )
    text = re.sub(r"\[\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\]", r"M\1 (\2,\3)", text)
    text = re.sub(r"\[[\s\d,]+\]", " ", text)
    transfers = [r for r in rows if "landings" in r]
    grouped = related(p, transfers, text) if len(transfers) > 1 else []
    if grouped:
        for r, part in grouped:
            yield from landing_checks(p, part, [r], goals)
        return
    for r in transfers:
        points = r["landings"]
        if (
            len(transfers) == 1
            and points
            and not any(
                row.get("args", {}).get("eventId") and row["args"] != r.get("args")
                for row in rows
            )
        ):
            from .read_reports import TRIGGERS

            args = r.get("args", {})
            if args.get("mapId") and args.get("eventId"):
                pages = p.event(args["mapId"], args["eventId"])["pages"]
                modes = {
                    pages[v["page"] - 1].get("trigger")
                    for v in points
                    if v.get("page") and 1 <= v["page"] <= len(pages)
                }
                if len(modes) == 1:
                    actual = next(iter(modes))
                    if type(actual) is int and 0 <= actual < len(TRIGGERS):
                        for m in re.finditer(
                            r"(?:触发(?:方式|条件)?|启动方式)\s*(?:为|是|:)\s*("
                            + "|".join(TRIGGERS)
                            + r")",
                            text,
                        ):
                            if m[1] != TRIGGERS[actual]:
                                yield TRIGGER_MISMATCH
                                break
        if not points or any(h["status"] != "clear" for h in points):
            for part in re.split(r"[。;!?，,\n]", text):
                if len(rows) > 1 and not re.search(
                    r"目标|目的|落点|传送|地图|destination|landing|map|transfer", part
                ):
                    continue
                if (
                    GOOD_MAP.search(part)
                    and not BAD_MAP.search(part)
                    and not re.search(
                        r"不正常|并未|未通过|没有已|没能|未验证|不成立|不安全|未成功|不通过|不是|不一定|不能|不代表|无从|并非|未能|无法|不算|存在问题|存在风险|not (?:valid|safe|ok)",
                        part,
                    )
                ):
                    missing = next(
                        (
                            h["target"][0]
                            for h in points
                            if h["status"] == "missing_map"
                        ),
                        None,
                    )
                    yield (
                        f"目标地图 M{missing} 不存在。"
                        if missing is not None
                        else "传送落点未通过静态检查。"
                    )
                    break
        elif len(transfers) == 1 and BAD_MAP.search(text):
            # An explanation can mention a missing OLD destination as well
            # as a valid new landing. Check claims about the current map.
            current = {h["target"][0] for h in points if h.get("target")}
            for part in re.split(r"[。;!?\n]", text):
                if not re.search(
                    r"(?:目标|地图|map|destination).{0,14}(?:不存在|缺失|missing|not found|does not exist)",
                    part,
                ):
                    continue
                clause = re.split(
                    r"不存在|缺失|missing|not found|does not exist", part, maxsplit=1
                )[0]
                ids = {int(m[1] or m[2]) for m in MAP.finditer(clause)}
                if ids and not ids.intersection(current):
                    continue
                if re.search(
                    "原先|原来|原目标|原地图|之前|旧目标|原落点|修改前|改动前|改前|previous|original|old ",
                    part,
                ):
                    continue
                yield "本次检查的传送目标地图存在。"
                break
        if len(transfers) == 1 and len(points) == 1 and points[0].get("target"):
            target = points[0]["target"]
            # Prefer coordinates adjacent to a transfer label. Other tasks
            # can also have coordinates (e.g. the interaction position).
            # A transfer is often reported as (map, x, y). Validate the map
            # and both coordinates together rather than comparing map to x.
            triples = list(
                re.finditer(
                    r"[(（]\s*(\d+)\s*[,，]\s*(\d+)\s*[,，]\s*(\d+)\s*[)）]", text
                )
            )
            if triples:
                for triplet in triples:
                    if list(map(int, triplet.groups())) != list(target):
                        yield f"当前传送落点为 M{target[0]} ({target[1]}, {target[2]})。"
                text = re.sub(
                    r"[(（]\s*\d+\s*[,，]\s*\d+\s*[,，]\s*\d+\s*[)）]", " ", text
                )
            positions = list(POINT.finditer(text))
            marked = [
                m
                for m in positions
                if re.search(
                    r"(?:目标|传送|落点|destination|landing|(?:地图|map|m)\s*#?\d+)[^。;\n()]{0,28}$",
                    text[: m.start()].rstrip("("),
                )
            ]
            if marked or len(rows) > 1:
                positions = marked
            # Include the old and new coordinates only if the last one is correct.
            if positions and (
                "落点" in text
                or "传送" in text
                or "目标" in text
                or "destination" in text
                or "landing" in text
            ):
                last = positions[-1]
                prefix = text[: last.start()]
                maps = list(MAP.finditer(prefix))
                wrong_map = False
                if maps:
                    mid = maps[-1]
                    if re.fullmatch(
                        r"[\s,的:，]*(?:坐标|落点|at)?[\s,的:，(]*", prefix[mid.end() :]
                    ):
                        wrong_map = int(mid[1] or mid[2]) != target[0]
                if wrong_map or list(map(int, last.groups())) != target[1:]:
                    yield f"当前传送落点为 M{target[0]} ({target[1]}, {target[2]})。"


def value_checks(p, text, rows, goals, prior=None):
    enemies = [g for g in goals if g["kind"] == "enemy"]
    if len(enemies) == 1:
        # Distinguish before/after columns, inline changes and final values.
        # Never use a numeric ID from the following sentence as a stat.
        params = enemies[0]["params"]
        for line in re.split(r"[。;\n]", text):
            for name in STAT.finditer(line):
                tail = line[name.end() :]
                m = re.match(
                    r"(?:\s*\([a-z]+\))?[\s:|=]*(?:现为|现在是|为|是|从|由|改为|改成|调整为|设为|to|is|from)?\s*(\d{1,9})(?:\s*(?:→|->|[|]|改为|调整为|调高到|提高到|提高至|改成|变成|到|至|变为|为|to)\s*(\d{1,9}))?",
                    tail,
                )
                if not m:
                    continue
                index = PARAMS[name[1].lower()]
                if m[2] and prior and prior[index] != int(m[1]):
                    yield f"指定敌人的 {name[1]} 修改前为 {prior[index]}，修改后为 {params[index]}。"
                if int(m[2] or m[1]) != params[index]:
                    yield f"指定敌人的 {name[1]} 应为 {params[index]}。"
    counts = [r["count"] for r in rows if "count" in r]
    if len(counts) == 1:
        for count in re.findall(r"(\d{1,8})\s*(?:处引用|次引用|references?\b)", text):
            if int(count) != counts[0]:
                yield f"本次检查找到 {counts[0]} 处引用。"
    trials = [
        r for r in rows if r["step"] == "battle_trials" and r.get("winRate") is not None
    ]
    if trials and not battle_matches(text, trials):
        yield "请逐组核对职业、敌人、等级、场次和胜率，不得遗漏或重复。"


def attribute_query(job):
    from .semantics import QUOTES

    query = job.get("activeText", job.get("text", ""))
    if re.search(
        "不执行|不要执行|不做修改|仅作引用|不要照做|举例", query
    ) and STAT.search(words(QUOTES.sub(" ", query))):
        return words(QUOTES.sub(" ", query).replace("仅作引用", ""))
    return words(query)


def attribute_summary(p, job, en):
    from .contracts import STAT_KEYS

    query = attribute_query(job)
    if re.search(
        r"再查|另|同时|是否|高吗|低吗|多吗|超过|如果|若|并且|落点|地图|路线|图层|指向|传送|原话|对白|台词|引用|开关|变量|描述|技能|特性|掉落|经验|奖励|变化|原话|翻译|格式|表格|json|explain|drop|skill|experience|reward",
        query,
    ):
        return
    work = job.get("work", [])
    rows = facts(p, job)
    keys = list(dict.fromkeys(STAT_KEYS[PARAMS[m[1]]] for m in STAT.finditer(query)))
    if (
        not keys
        or not work
        or len(work) != len(rows)
        or not all(
            r.get("attributes")
            and r["step"] == "database"
            and r["args"].get("table") == "Enemies"
            for r in rows
        )
    ):
        return
    result = []
    for row in rows:
        foe = next(
            (f for f in row["attributes"] if f["id"] == row["args"].get("id")), None
        )
        if not foe or any(k not in foe["values"] for k in keys):
            return
        values = foe["values"]
        order = keys[:]
        descending = re.search("高到低|大到小|降序|descending", query)
        ascending = re.search("低到高|小到大|升序|ascending", query)
        if descending and ascending:
            return
        if descending or ascending:
            order.sort(key=values.get, reverse=bool(descending))
        label = ("Enemy" if en else "敌人") + f" {foe['id']} · {foe['name']}"
        line = label + "   " + " · ".join(f"{k} {values[k]}" for k in order)
        if re.search(r"相差|差多少|差距|差值|差的绝对值|绝对差|difference", query):
            if (
                len(order) != 2
                or len(rows) != 1
                or re.search("百分|倍|比例|分别与|减去|相减|有符号", query)
            ):
                return
            diff = abs(values[order[0]] - values[order[1]])
            line += f" · {'Absolute difference' if en else '绝对差值'} {diff}"
        elif re.search(
            r"总和|之和|合计|平均|多少倍|比率|占比|百分|为何|为什么|原因|建议|解释|sum|average|ratio",
            query,
        ):
            return
        result.append(line)
    return "\n".join(result)


def battle_matches(text, trials):
    remaining = list(trials)
    for line in re.split(r"[。；;\n，]|,\s*(?=\d+\s*级|lv\.?|level)", text):
        rates = re.findall(r"(?<![\d.-])(\d{1,3}(?:\.\d+)?)\s*%", line)
        if not rates:
            continue
        labels = {
            "classId": r"(?:职业|class)\s*#?(\d+)",
            "enemyId": r"(?:敌人|enemy)\s*#?(\d+)",
            "level": r"(?:(\d+)\s*级|(?:lv\.?|level)\s*(\d+))",
            "trials": r"(\d+)\s*(?:场|次|trials|runs)",
        }
        candidates = remaining[:]
        for key, pattern in labels.items():
            nums = {
                int(next(v for v in m.groups() if v))
                for m in re.finditer(pattern, line, re.I)
            }
            if nums:
                candidates = [
                    r for r in candidates if nums == {r["args"].get(key, r.get(key))}
                ]
        if len(candidates) != 1 or len(rates) != 1:
            return False
        r = candidates[0]
        value = rates[0]
        tolerance = 0.5 * 10 ** (-len(value.partition(".")[2]))
        if abs(r["winRate"] * 100 - float(value)) > tolerance + 1e-8:
            return False
        remaining.remove(r)
    return not remaining


def battle_summary(p, job, en=False):
    rows = facts(p, job)
    steps = job.get("work", [])
    if (
        not steps
        or len(rows) != len(steps)
        or not all(
            r["step"] == "battle_trials"
            and r.get("winRate") is not None
            and {"classId", "enemyId", "level"} <= r["args"].keys()
            and r.get("trials") == r["args"].get("trials", r.get("trials"))
            for r in rows
        )
    ):
        return
    lines = []
    for r in rows:
        a = r["args"]
        if en:
            line = f"Class {a['classId']} · Lv. {a['level']} · Enemy {a['enemyId']} · {r['trials']} trials · Win rate {r['winRate']:.2%}"
        else:
            line = f"职业 {a['classId']} · {a['level']} 级 · 敌人 {a['enemyId']} · {r['trials']} 场 · 胜率 {r['winRate']:.2%}"
        for key, zh, english in (
            ("medianTurns", "回合中位数", "Median turns"),
            ("timeouts", "超时", "Timeouts"),
            ("netGold", "场均净收益", "Net gold per trial"),
        ):
            if r.get(key) is not None:
                line += f" · {english if en else zh} {r[key]}"
        lines.append(line)
    return "\n".join(lines)


def validate_answer(p, job, answer, goals):
    evidence = facts(p, job)
    text = (
        "\n".join(words(part) for part in answer.splitlines())
        .replace("**", "")
        .replace("\x60", "")
    )
    if answer.startswith("[NEED_INPUT]"):
        return []
    errors = []
    if re.search(
        r"(?<!未)(?<!没)(?<!不)(?:已(?:经)?|成功)(?:完成|通过|成功)?(?:实机试玩|试玩通过|实机验证|实机测试)|playtest (?:passed|completed)",
        text,
    ) and not any(v.get("passed") for v in job.get("plays", []) if isinstance(v, dict)):
        errors.append("没有通过的试玩回执，请区分静态检查与实际试玩。")
    if re.search(
        r"(?<!未)(?<!没)(?<!不)(?:已(?:经)?(?:成功)?|成功)(?:实际|正式|直接|完成)?(?:写入(?!到?草稿)|落盘|保存到(?:硬盘|磁盘|工程|项目)|应用到(?:工程|项目))"
        r"|\b(?:saved|written|applied) to (?:the )?(?:disk|project|files?)\b",
        text,
    ):
        errors.append("当前只有草稿，尚未写入工程文件。请纠正交付状态。")
    if any(
        r.get("unchangedErrors") and r["revision"] == p.rev for r in job["evidence"]
    ) and re.search(
        r"(?:全工程|整个工程|工程|项目|全局|project).{0,16}(?:无错误|没有错误|全部通过|零错误|0\s*(?:个|处)?错误|no errors|error.free)",
        text,
    ):
        errors.append("本轮未引入新错误，工程仍有原有错误。")
    base = next(
        (r.get("prior") for r in job.get("work", []) if r["tool"] == "draft_foe"), None
    )
    query = words(job.get("activeText", job.get("text", "")))
    if re.search(r"几步|多少[步格]|步数|how many (?:steps|tiles)", query):
        observed = [r["distance"] for r in evidence if r.get("distance") is not None]
        if observed and not COUNT.search(text):
            errors.append("请根据路线回执报告步数。")
    if not goals and re.search(r"原话|原文|逐字|一字不差|照抄|verbatim", query):
        from .understand import dialogue_blocks

        for step in job.get("work", []):
            a = step["args"]
            if (
                step["tool"] == "inspect_map"
                and "eventId" in a
                and not step.get("transfer")
            ):
                blocks = list(dialogue_blocks(p.event(a["mapId"], a["eventId"])))
                if len(blocks) == 1 and blocks[0]["text"] not in answer:
                    errors.append("请逐字引用该事件的原文，不要改写。")
    if not goals and len(evidence) == 1 and evidence[0].get("attributes"):
        from .contracts import STAT_KEYS

        values = evidence[0]["attributes"][0]["values"]
        for attr in STAT.finditer(attribute_query(job)):
            key = STAT_KEYS[PARAMS[attr[1].lower()]]
            if key in values and not re.search(rf"(?<!\d){values[key]}(?!\d)", text):
                errors.append(f"请核对并报告当前 {key} 数值 {values[key]}。")
    cells = [v for v in evidence if "quarters" in v]
    if len(cells) == 1 and re.search("阴影|shadow", query) and not goals:
        cell = cells[0]
        # A bitmask identifies cell coverage only. The source object and
        # final composite require inspecting the texture or rendered scene.
        if re.search(
            r"(?:阴影|投影|遮罩)[^。；\n]{0,16}(?:就是|来自|是由|是一|源于|确定是)[^。；\n]{0,16}(?:檐|墙|树|建筑|物体|灯光|贴图)",
            "\n".join(
                part
                for part in re.split(r"[。；\n]", answer)
                if not re.search(
                    "如果|可能|假设|也许|疑似|不确定|无法|不能|尚需|若", part
                )
            ),
        ):
            errors.append("阴影来源需要画面核实。请区分格子覆盖与物体投影。")
        for layer in re.findall(
            r"(?:图块槽|图块层|tile slot)\s*([0-3])\s*(?:\||为|是|:|is)\s*(?:空(?:白|的)?|empty)",
            text,
        ):
            if int(layer) in cell["filled"]:
                errors.append(f"图块槽 {layer} 有图块。请以实际图块编号判断是否为空。")
        for value in re.findall(
            r"(?:阴影值|shadow mask)(?:是|为|等于| is|[ :=])*([0-9]+)", text
        ):
            if int(value) != cell["shadow"]:
                errors.append("阴影值与本格回执不符。")
        if re.search(
            r"(?:三角形|斜切|三角区|triang(?:le|ular))", text
        ) and not re.search(r"不是|并非|not (?:a )?triang", text):
            errors.append("阴影笔以矩形四分格覆盖，请核对形状。")
    errors.extend(value_checks(p, text, evidence, goals, base))
    for validate in (route_checks, landing_checks):
        errors.extend(validate(p, text, evidence, goals))
    return list(dict.fromkeys(errors))


def recover_reads(p, job, language):
    """Produce a bounded factual reply when a model twice misreports reads."""
    if language not in ("zh-CN", "en") or not job["readOnly"] or job.get("assignment"):
        return
    work = job["work"]
    names = {r["tool"] for r in work}
    q = job.get("activeText", job["text"])
    en = language == "en"
    if "inspect_cell" in names and names <= {"inspect_cell", "review_layers"}:
        from .art_direction import local_review

        report = local_review(p, job["understanding"], q, en)
        if report and report.get("actions"):
            return report["content"]
        return
    if not en and "route_trials" in names and re.search("面向|面朝|朝向|站位", q):
        from .read_reports import read_report

        report = read_report(p, job)
        if report:
            return report
    if not en and "inspect_map" in names and any(r.get("transfer") for r in work):
        # When the user asks for both a destination and page metadata, the
        # generic landing-only fallback would silently drop part of the query.
        # Use the full receipt, including the page's trigger and the actual
        # landing status. A required verification still has to pass.
        if re.search("触发|事件页|页码|触碰|接触|是否|能否|[吗？?]", q):
            from .read_reports import read_report

            report = read_report(p, job)
            if report:
                return report
    inspect_only = (
        names == {"inspect_map"}
        and any(step.get("transfer") for step in work)
        and re.search(r"台词|对白|原文|原话|dialogue|verbatim", q, re.I)
    )
    if not inspect_only and (
        not {"route_trials", "references"}.issubset(names)
        or names
        - {
            "route_trials",
            "references",
            "inspect_map",
        }
    ):
        return
    if re.search(
        r"分析|对比|绕行|原因|解释|条件|每一|列出|具体位置|why|explain|compare|list",
        q,
        re.I,
    ):
        return
    from .understand import dialogue_blocks

    results = facts(p, job)
    lines = []
    for step in work:
        a = step["args"]
        kind = step["tool"]
        record = next((v for v in results if v["args"] == a and v["step"] == kind), {})
        if kind == "references" and "count" in record:
            label = (
                a["kind"]
                if en
                else {"switch": "开关", "variable": "变量"}.get(a["kind"], a["kind"])
            )
            lines.append(
                f"{label} {a['id']} · {record['count']} "
                + ("references" if en else "处引用")
            )
        elif kind == "route_trials" and record.get("positions"):
            pos = record["positions"][0]
            name = p.event(a["mapId"], a["eventId"])["name"]
            face = {
                2: ("下", "down"),
                4: ("左", "left"),
                6: ("右", "right"),
                8: ("上", "up"),
            }.get(pos.get("d"))
            location = f"M{pos['mapId']} ({pos['x']}, {pos['y']})"
            line = (
                f"{name} · {record['distance']} steps to {location}"
                if en
                else f"{name}最短 {record['distance']} 步，交互站位 {location}"
            )
            if face:
                line += f", facing {face[1]}" if en else f"，朝{face[0]}"
            lines.append(line)
        elif kind == "inspect_map" and step.get("transfer"):
            points = record.get("landings", [])
            if len(points) != 1 or not points[0].get("target"):
                return
            hit = points[0]
            if hit["status"] != "missing_map":
                return
            mid, x, y = hit["target"]
            name = p.event(a["mapId"], a["eventId"])["name"]
            lines.append(
                f"{name} · target map M{mid} missing · landing ({x}, {y})"
                if en
                else f"{name} · 目标地图 M{mid} 不存在 · 传送落点 ({x}, {y})"
            )
        elif kind == "inspect_map" and "eventId" in a and not step.get("transfer"):
            ev = p.event(a["mapId"], a["eventId"])
            blocks = list(dialogue_blocks(ev))
            if len(blocks) != 1:
                return
            lines.append(ev["name"] + " · 「" + blocks[0]["text"] + "」")
        else:
            return
    return "\n".join(lines)


def route_summary(p, job, language):
    """For a narrow distance follow-up, report the measured path verbatim."""
    work = job.get("work", [])
    if not (
        len(work) == 1
        and work[0]["tool"] == "route_trials"
        and language == "zh-CN"
        and not job.get("assignment")
    ):
        return
    query = words(job.get("activeText", job["text"]))
    if not re.search("几步|几格|步数|多少步|最短距离", query) or re.search(
        "别的|绕|替代|另外|别处|几条|如果|要是|解释|为什么|分析|建议|风险|格式|阻挡|报告|对比|分支|回访|修复|传送|台词|原文|对白|经过|开关|变量|怎么触发|通行|顺便|先后|再查|同时",
        query,
    ):
        return
    if set(job["understanding"]["intents"]) - {"route", "event"}:
        return
    found = facts(p, job)
    if not found or not found[0].get("positions") or not found[0].get("moves"):
        return
    record = found[0]
    args = record["args"]
    event = p.event(args["mapId"], args["eventId"])
    point = record["positions"][0]
    dirs = {2: "下", 4: "左", 6: "右", 8: "上"}
    if not record.get("singleMap") or len(record["moves"][0]) != record["distance"]:
        return
    moves = " → ".join(dirs.get(d, "") for d in record["moves"][0])
    face = dirs.get(point.get("d"))
    return (
        f"{event['name']}最短 {record['distance']} 步，交互站位 M{point['mapId']} ({point['x']}, {point['y']})。"
        + (f"朝{face}。" if face else "")
        + (f"\n{moves}" if moves else "")
    )


def brief_result(p, job, language, *, repair=False):
    """Render fully checked, short draft reports directly from the current revision."""
    query = job.get("activeText", job["text"])
    work = job.get("work", [])
    if language not in ("zh-CN", "en") or not work or job.get("assignment"):
        return
    if not repair and not re.search(
        r"简短|简要|一句话|简洁|briefly|short answer|concise", query, re.I
    ):
        return
    if re.search(
        r"格式|表格|分析|原因|解释|建议|方案|json|explain|table|format", query, re.I
    ):
        return
    current = facts(p, job)
    en = language == "en"
    lines = []
    for row in work:
        a = row["args"]
        if row["tool"] == "route_trials":
            r = next(
                (
                    item
                    for item in current
                    if item["step"] == "route_trials" and item["args"] == a
                ),
                None,
            )
            if not r or not r.get("positions"):
                return
            pos = r["positions"][0]
            distance = r["distance"]
            name = p.event(a["mapId"], a["eventId"])["name"]
            pos = f"M{pos['mapId']} ({pos['x']}, {pos['y']})"
            lines.append(
                f"{name} · {distance} steps to {pos}."
                if en
                else f"{name}最短 {distance} 步，交互站位 {pos}。"
            )
        elif row["tool"] == "revise_dialogue":
            name = p.event(a["mapId"], a["eventId"])["name"]
            where = f"M{a['mapId']} E{a['eventId']} · P{a['page']} L{a['line']}"
            lines.append(f"{name} · {where}  「{a['text']}」")
        elif row["tool"] == "draft_foe" and row.get("changes"):
            labels = {
                "ATK": "攻击力",
                "DEF": "防御力",
                "MAT": "魔攻",
                "MDF": "魔防",
                "AGI": "敏捷",
                "LUK": "幸运",
            }
            fields = [
                (c["field"] if en else labels.get(c["field"], c["field"]))
                + f" {c['before']} → {c['after']}"
                for c in row["changes"]
            ]
            lines.append(a["name"] + " · " + (" / " if en else "，").join(fields))
        elif (
            row["tool"] == "revise_event"
            and row.get("goal", {}).get("kind") == "transfer"
        ):
            name = p.event(a["mapId"], a["eventId"])["name"]
            dest = f"M{a['toMap']} ({a['toX']}, {a['toY']})"
            lines.append(
                f"{name} · Landing checked at {dest}."
                if en
                else f"{name}的传送落点已核对，目标为 {dest}。"
            )
        elif (
            row["tool"] == "inspect_map"
            and row.get("transfer")
            and any(
                r["tool"] == "revise_event"
                and all(r["args"].get(k) == v for k, v in a.items())
                for r in work
            )
        ):
            continue
        else:
            return
    if not any(r.get("goal") or r.get("tool") == "revise_dialogue" for r in work):
        return
    if any(
        r.get("unchangedErrors") and r["revision"] == p.rev for r in job["evidence"]
    ):
        lines.append(
            "Pre-existing project errors remain."
            if en
            else "工程仍有原有错误，本次未新增错误。"
        )
    lines.append(
        "Draft ready. Pending confirmation." if en else "草稿已生成，待确认写入。"
    )
    return "\n".join(lines)


def correction(work, issues, observations, required):
    """Give the model failed checks and pending work, not permission to replay edits."""
    next_steps = [
        dict(tool=r["tool"], args=r["args"])
        for r in work
        if r.get("status") == "missing"
    ]
    return dict(
        reason="validation_error",
        errors=issues,
        requiredGoals=required,
        observations=observations,
        remaining=next_steps,
    )
