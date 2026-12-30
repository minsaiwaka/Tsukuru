"""Compile and check a draft_quest transaction against the staged project.

The compiler owns the progress variable and builds only ordinary MV/MZ commands.
The verifier follows active pages and route search, never the compiler's list
of generated commands. The contract survives a checkpoint and draft replay.
"""

import re
from copy import deepcopy

from . import quest_rules
from .editing import cmd, page, place, say
from .events import execute, state_for
from .project import active
from .review import references
from .routes import Grid, locate, route
from .semantics import QUOTES, reference_ids, words
from .store import check
from .tools import definition


def extend_schema(original):
    spec = deepcopy(original)
    props = spec["parameters"]["properties"]
    text = props["offer"]
    if "milestones" in props:
        return spec
    node = deepcopy(props["target"])
    node["properties"]["text"] = text
    node["required"].append("text")
    branch = definition(
        "",
        "",
        dict(
            label=dict(type="string", minLength=1, maxLength=64),
            reply=text,
            complete=text,
            gold=props["gold"],
        ),
        ["label", "reply", "complete", "gold"],
    )["parameters"]
    props.update(
        rules=quest_rules.schema(),
        milestones=dict(type="array", items=node, minItems=1, maxItems=6),
        outcomes=dict(type="array", items=branch, minItems=2, maxItems=6),
    )
    spec["description"] = (
        spec["description"].replace("两个 NPC", "多角色")
        + " 可用 milestones 按顺序指定中间角色和对白。多结局用 outcomes 定义末站选项、回应、交付对白和一次性金币，取代顶层 complete/gold。先登记各角色 event 目标。可选 rules 仅按明确要求添加。requiredItemId 交付一件物品，reputationVariableId 与 reputationGain 增加声望，parallelSwitchIds 指定两个并行节点的独立开关，timeLimitSeconds、clockVariableId、deadlineVariableId 与 expiredText 限时交付，declineText 启用拒绝和取消。"
    )
    # Ordinary two-actor requests keep their existing arguments.
    spec["parameters"]["required"] = [
        k for k in spec["parameters"]["required"] if k not in ("complete", "gold")
    ]
    return spec


def nodes(a):
    return [a["giver"], *a.get("milestones", []), a["target"]]


def endings(a):
    if a.get("outcomes"):
        return a["outcomes"]
    check("complete" in a and "gold" in a, "请提供支线交付对白和金币。")
    return [dict(complete=a["complete"], gold=a["gold"])]


def bind(p, a):
    ids = []
    for n in nodes(a):
        found = [
            e["id"]
            for e in p.map(n["mapId"])["events"]
            if e and all(e[k] == n[k] for k in ("x", "y", "name"))
        ]
        check(len(found) == 1, "支线角色缺失或不唯一。")
        ids.append((n["mapId"], found[0]))
    return ids


def compile_quest(p, a):
    quest_rules.validate(p, a)
    rules = a.get("rules", {})
    parallel = rules.get("parallelSwitchIds")
    var = a["variableId"]
    check(0 < var < len(p.system.get("variables", [])), "支线进度变量不存在。")
    check(
        not references(p, dict(kind="variable", id=var))["count"],
        "支线进度变量已被占用，请改用未引用的变量。",
    )
    actors = nodes(a)
    branches = endings(a)
    if len(branches) > 1:
        check(
            len({b["label"].strip().casefold() for b in branches}) == len(branches),
            "结局选项名称重复。",
        )
        check(
            not {"gold", "complete"}.intersection(a),
            "多结局只在 outcomes 中指定交付条件。",
        )

    def advance(n, depth=0):
        return cmd(122, var, var, 0, 0, n, d=depth)

    def gate(n):
        return dict(variableValid=True, variableId=var, variableValue=n)

    reward_start = len(actors)
    paid = reward_start + len(branches)
    g = actors[0]
    pages = [
        page(g, quest_rules.start(p, rules, [*say(p, a["offer"]), advance(1)])),
        page(g, say(p, a["reminder"]), gate(1)),
    ]
    for i, b in enumerate(branches):
        pages.append(
            page(
                g,
                quest_rules.claim(
                    p,
                    rules,
                    [*say(p, b["complete"]), cmd(125, 0, 0, b["gold"]), advance(paid)],
                    advance(paid),
                ),
                gate(reward_start + i)
                | (
                    dict(itemValid=True, itemId=rules["requiredItemId"])
                    if rules.get("requiredItemId")
                    else {}
                ),
            )
        )
    pages.append(page(g, say(p, a["after"]), gate(paid)))
    result = [place(p, g, pages)]
    for i, n in enumerate(actors[1:], 1):
        last = i == len(actors) - 1
        lines = say(p, a["contact"] if last else n["text"])
        if last and len(branches) > 1:
            lines.append(cmd(102, [b["label"] for b in branches], -1, 0, 2, 0))
            for j, b in enumerate(branches):
                lines.extend(
                    [
                        cmd(402, j, b["label"]),
                        *say(p, b["reply"], 1),
                        advance(reward_start + j, 1),
                        cmd(0, d=1),
                    ]
                )
            lines.append(cmd(404))
        else:
            if parallel and not last:
                switch = parallel[i - 1]
                lines.append(cmd(121, switch, switch, 0))
            else:
                lines.append(advance(i + 1))
        entry, done = gate(i), gate(i + 1)
        if parallel:
            entry = gate(1)
            if last:
                entry.update(
                    switch1Valid=True,
                    switch2Valid=True,
                    switch1Id=parallel[0],
                    switch2Id=parallel[1],
                )
            else:
                done = dict(switch1Valid=True, switch1Id=parallel[i - 1])
        result.append(
            place(
                p,
                n,
                [
                    page(n, say(p, a.get("before", "…"))),
                    page(n, lines, entry),
                    page({}, [], done) | dict(through=True),
                ],
            )
        )
    return " / ".join(result)


def verify_quest(p, a):
    """Bounded state-space check. Deny incomplete routes and unknown effects."""
    refs = bind(p, a)
    branches = endings(a)
    if len(branches) > 1:
        for branch in branches:
            check(
                not re.search(
                    r"(请|再|重新|还要|需要你).{0,5}(?:选择|选一|挑选)|选哪个|怎么选|如何选择",
                    branch["reply"],
                ),
                "选定结局后的对白仍在要求选择。",
            )
        check(
            not re.search(
                r"请.{0,8}(?:去找|帮我|前往|去一趟)|有件事.{0,6}(?:请|拜托|帮)|还没完成",
                a["after"],
            ),
            "交付后对白仍在布置未完成的任务。",
        )
    start = state_for(p, {})
    var = str(a["variableId"])
    walked = []

    def interact(index, state, position=None):
        mid, eid = refs[index]
        e = p.event(mid, eid)
        tag = f"M{mid} E{eid}"
        page_id = active(e, state, mid)
        check(page_id, tag + " 没有生效页。")
        check(e["pages"][page_id - 1].get("trigger") == 0, tag + " 需使用确定键触发。")
        if position is not None:
            grid = Grid(p, mid, state)
            targets = grid.approaches(e, e["pages"][page_id - 1])
            path = route(p, position, mid, targets, state)
            check(path["complete"], tag + " 不可达。" + path.get("stop", ""))
            position = locate(path["at"])
            walked.append(dict(mapId=mid, eventId=eid, distance=path["distance"]))
        rows = execute(p, mid, eid, state, limit=8)
        check(
            rows
            and all(
                not (
                    r.get("stop")
                    or r.get("terminal")
                    or r.get("landing")
                    or r.get("erased")
                )
                for r in rows
            ),
            tag + " 分支无法完整推演。",
        )
        return position, rows

    def silent(index, state):
        _, rows = interact(index, state)
        check(
            len(rows) == 1 and rows[0]["state"] == state and not rows[0]["rewards"],
            "支线存在越序推进、重复发奖或额外状态变化。",
        )
        return rows[0]

    def changed(row, state, value, lines, amount=0):
        expected = deepcopy(state)
        expected["variables"][var] = value
        expected["gold"] += amount
        check(
            row["state"] == expected and row["lines"] == lines,
            "支线进度、对白或奖励不符合要求。",
        )
        check(len(row["rewards"]) == int(amount > 0), "支线奖励次数不符。")
        return row["state"]

    if a.get("rules"):
        runs = quest_rules.verify(p, a, refs, interact, silent, changed)
        return dict(
            scope="static", complete=True, branches=runs, route=walked, rules=a["rules"]
        )
    actors = nodes(a)
    state = start
    pos = p.start
    for i in range(len(refs) - 1):
        for future in range(i + 1, len(refs)):
            waiting = silent(future, state)
            check(
                waiting["lines"] == a.get("before", "…").split("\n"),
                "提前接触对白不符。",
            )
        pos, rows = interact(i, state, pos)
        check(len(rows) == 1, "中间步骤存在未声明的分支。")
        text = a["offer"] if i == 0 else actors[i]["text"]
        state = changed(rows[0], state, i + 1, text.split("\n"))
        for previous in range(i + 1):
            silent(previous, state)
        _, again = interact(0, state)
        check(again[0]["lines"] == a["reminder"].split("\n"), "催办对白不符。")
    pos, results = interact(-1, state, pos)
    check(len(results) == len(branches), "支线分支数量不符。")
    if len(branches) > 1:
        mid, eid = refs[-1]
        e = p.event(mid, eid)
        lines = e["pages"][active(e, state, mid) - 1]["list"]
        options = [c["parameters"] for c in lines if c["code"] == 102]
        check(
            len(options) == 1
            and options[0][0] == [b["label"] for b in branches]
            and options[0][1] == -1,
            "支线选项顺序或取消行为不符。",
        )
    checked = []
    for i, (row, b) in enumerate(zip(results, branches)):
        lines = a["contact"].split("\n")
        if len(branches) > 1:
            check(
                [v["option"] for v in row["path"] if "option" in v] == [i],
                "分支顺序不符。",
            )
            lines += b["reply"].split("\n")
        ready = changed(row, state, len(refs) + i, lines)
        for prior in range(1, len(refs)):
            silent(prior, ready)
        _, claim = interact(0, ready, pos)
        check(len(claim) == 1, "领取奖励时存在额外分支。")
        done = changed(
            claim[0],
            ready,
            len(refs) + len(branches),
            b["complete"].split("\n"),
            b["gold"],
        )
        for prior in range(len(refs)):
            silent(prior, done)
        _, again = interact(0, done)
        check(again[0]["lines"] == a["after"].split("\n"), "交付后对白不符。")
        checked.append(dict(choice=i, gold=b["gold"], revisit=True))
    return dict(scope="static", complete=True, branches=checked, route=walked)


def delivery(a, en=False):
    actors = nodes(a)
    locations = " → ".join(
        f"M{n['mapId']} {n['name']} ({n['x']}, {n['y']})" for n in [*actors, actors[0]]
    )
    rewards = " · ".join(
        f"{branch.get('label', '')} {branch['gold']}".strip() for branch in endings(a)
    )
    pending = [n["name"] for n in actors if not n.get("character")]
    if en:
        lines = [
            "Quest draft ready · not saved to disk",
            locations,
            f"Variable {a['variableId']} · Gold by ending: {rewards}",
            "Static checks passed for travel, sequence, rewards and revisits.",
        ]
        if pending:
            lines.append("No character graphic: " + ", ".join(pending))
    else:
        lines = [
            "支线草稿已生成，尚未写入工程。",
            locations,
            f"进度变量 {a['variableId']} · 各结局金币  {rewards}",
            "已静态核对往返路线、越序触发、分支奖励和重复领取。",
        ]
        if pending:
            lines.append("未指定行走图的角色  " + "、".join(pending))
    if a.get("rules"):
        r = a["rules"]
        for k, label, enlabel in [
            ("requiredItemId", "交付物品", "Item"),
            ("timeLimitSeconds", "限时（秒）", "Time limit (s)"),
            ("reputationGain", "声望", "Reputation"),
            ("parallelSwitchIds", "并行开关", "Parallel switches"),
        ]:
            if k in r:
                lines.append(f"{enlabel if en else label}  {r[k]}")
    return "\n".join(lines)


def brief(text):
    """Derive objective slots before tool selection. Only explicit values bind."""
    q = words(text)
    if not re.search(
        r"(?:做|生成|建(?:立|一条|个|一段)|制作|创建|添加|新建|设计|编写|搭建|草稿|create|make|build|draft)",
        q,
    ):
        return
    coords = [
        dict(mapId=int(m), x=int(x), y=int(y))
        for m, x, y in re.findall(
            r"(?:地图|map|(?<![a-z])m)\s*#?\s*(\d{1,4})\s*(?:的|坐标|at)?\s*\(\s*(-?\d{1,6})\s*,\s*(-?\d{1,6})\s*\)",
            q,
        )
    ]
    # A client may describe an ending first. Only move it to the end
    # when an explicit pick-up point and an intervening visit confirm it.
    if len(coords) >= 3:
        spans = list(
            re.finditer(
                r"(?:地图|map|(?<![a-z])m)\s*#?\s*\d{1,4}\s*(?:的|坐标|at)?\s*\(\s*-?\d{1,6}\s*,\s*-?\d{1,6}\s*\)",
                q,
            )
        )
        if len(spans) == len(coords):
            end = q[spans[0].end() : spans[1].start()]
            start = q[spans[1].end() : spans[2].start()]
            if (
                re.search(r"选项|选择|选一|让人选|分支|结局", end)
                and re.search(r"接取|接单|领取委托|接任务|接下任务|接委托", start)
                and re.search(r"先|再|经|之后|然后|中途", start)
            ):
                coords = coords[1:] + coords[:1]
    if len(coords) < 2 or re.search(r"战斗|敌群|battle", q):
        return
    variables = [n for kind, n in reference_ids(q) if kind == "variable"]
    limits = dict(places=coords)
    # Link each explicitly named participant to its coordinate, even if
    # the author described the ending first. Ambiguous names stay unbound.
    roles = {}
    for match in re.finditer(
        r"(?:地图|map|(?<![a-z])m)\s*#?\s*(\d{1,4})\s*(?:的|坐标|at)?\s*\(\s*(-?\d{1,6})\s*,\s*(-?\d{1,6})\s*\)\s*(?:的|找|见|向)?([\u4e00-\u9fff]{1,12}?)(?=处|那里|领取|发任务|给任务|委托|接取|给出|确认|核实|报到|问话|传话|选择|提供|是起点|决定|接任务|发布|接单|交代|[,。;])",
        q,
    ):
        k = tuple(map(int, match.groups()[:3]))
        roles.setdefault(k, set()).add(match[4])
    names = [roles.get((v["mapId"], v["x"], v["y"]), set()) for v in coords]
    if all(len(s) == 1 for s in names):
        limits["roleNames"] = [next(iter(s)) for s in names]
    if len(variables) == 1:
        limits["variableId"] = variables[0]
    prizes = re.findall(
        r"(?<![\d.\-])(\d{1,8}(?:\s*[,、/]\s*\d{1,8})*)\s*(?:枚?金币|gold\b)", q
    )
    if prizes:
        limits["gold"] = [
            int(v) for values in prizes for v in re.findall(r"\d+", values)
        ]
    # Preserve case and punctuation in explicitly enumerated choice captions.
    groups = re.findall(
        r"(?:选一|选项|选择|分支|结局)\s*[（(]([^()（）\n]{1,390})[）)]",
        QUOTES.sub(" ", text),
    )
    if not groups:
        groups = re.findall(
            r"(?:选项|选择|分支|结局)(?:按顺序|依次|分别)?(?:是|为|[：:])\s*([^。；，\n]{1,160}、[^。；，\n]{1,160})",
            QUOTES.sub(" ", text),
        )
    if not groups and re.search(r"分支|选项|结局|选择|选一", q):
        groups = re.findall(
            r"(?:按顺序|依次)(?:是|为|[：:])\s*([^。；，\n]{1,160}、[^。；，\n]{1,160})",
            QUOTES.sub(" ", text),
        )
    if not groups and limits.get("gold"):
        # An unquoted list directly following a choice verb can bind only
        # when every caption corresponds to a distinct reward slot.
        options = re.findall(
            r"(?:选择|让人选|(?:三个|两个|多个)?选项|决定)\s*([^、；，。,：:\d\n]{1,32}(?:、[^、；，。,：:\d\n]{1,32}){1,5})(?=[，,；。]|$)",
            QUOTES.sub(" ", text),
        )
        groups = [v for v in options if len(v.split("、")) == len(limits["gold"])]
    if not groups and len(limits.get("gold", [])) >= 2:
        pairs = re.findall(
            r"(?:选(?:择)?|选项)([^，,。；;：:、\d]{1,30}?)(?:回[^，,。；;\d]{1,18}?处)?(?:领取|得|拿到|领|奖励|获得)\s*(\d{1,8})\s*(?:枚?金币|gold\b)",
            QUOTES.sub(" ", text),
        )
        if [int(v) for _, v in pairs] == limits["gold"]:
            # Distinguish a return to the named giver from a choice that
            # itself contains a return verb. Don't strip arbitrary suffixes.
            giver = limits.get("roleNames", [None])[0]
            captions = [label.strip() for label, _ in pairs]
            if giver:
                suffix = r"(?:再)?回(?:到)?" + re.escape(giver) + r"(?:那里|处)?$"
                captions = [re.sub(suffix, "", v) or v for v in captions]
            groups = ["、".join(captions)]
    if len(groups) == 1:
        labels = [v.strip() for v in re.split("[、,，]", groups[0])]
        if 2 <= len(labels) <= 6 and all(labels) and len(set(labels)) == len(labels):
            limits["labels"] = labels
    limits["keepLinks"] = bool(
        re.search(
            r"(?:保留|沿用|不动|不改).{0,8}(?:传送|连接)|传送(?:连接)?(?:不改|不能动|不能改|不动|别动|照旧|保持(?:原样|不变))|keep.{0,15}transfers",
            q,
        )
    )
    return limits


def check_existing_events(before, after):
    """Adding quest actors must preserve all pre-existing event pages."""
    for mid, original in before.maps.items():
        if original is after.maps.get(mid):
            continue
        current = after.map(mid)["events"]
        for eid, event in enumerate(original["events"]):
            if event:
                check(
                    eid < len(current) and current[eid] == event,
                    f"支线改动了原有事件 M{mid} E{eid}，已撤回。",
                )


def check_scope(p, a, checks, limits=None):
    if limits:
        if limits.get("variableId"):
            check(
                a["variableId"] == limits["variableId"],
                "支线进度变量与指定编号不一致。",
            )
        places = [{k: n[k] for k in ("mapId", "x", "y")} for n in nodes(a)]
        expected = limits["places"]
        if places != expected:
            i = next(
                (i for i, (a1, b1) in enumerate(zip(places, expected)) if a1 != b1),
                min(len(places), len(expected)),
            )
            if len(places) != len(expected):
                repeated = any(v == places[-1] for v in places[1:-1])
                raise ValueError(
                    f"支线角色顺序不符。中间站应有 {len(expected) - 2} 个，收到 {len(places) - 2} 个。"
                    + (
                        "中间站包含了终点，请核对阶段。"
                        if repeated
                        else "请核对中间站。"
                    )
                )
            raise ValueError(
                f"支线角色顺序不符。第 {i + 1} 站应为 {expected[i]}，实际为 {places[i]}。"
            )
        if limits.get("roleNames"):
            for i, (actor, expected_name) in enumerate(
                zip(nodes(a), limits["roleNames"], strict=True)
            ):
                check(
                    actor["name"] == expected_name,
                    f"第 {i + 1} 处角色应为{expected_name}。",
                )
        if limits.get("labels"):
            check(
                [v.get("label") for v in endings(a)] == limits["labels"],
                "请逐字使用指定选项并保留顺序：" + "、".join(limits["labels"]),
            )
        gold = limits.get("gold", [])
        amounts = [v["gold"] for v in endings(a)]
        if gold:
            check(
                gold == amounts or len(gold) == 1 and set(gold) == set(amounts),
                "请按指定结局顺序核对奖励。",
            )
    endings(a)
    from .review import goal_met

    for actor in nodes(a):
        goal = dict(kind="event", **{k: actor[k] for k in ("mapId", "x", "y", "name")})
        check(
            any(all(c.get(k) == v for k, v in goal.items()) for c in checks),
            "请先登记每位支线角色的地图、坐标和名称。",
        )
        check(not goal_met(p, goal), "该角色已存在。")
    if not (a.get("milestones") or a.get("outcomes")):
        check(
            not references(p, dict(kind="variable", id=a["variableId"]))["count"],
            "进度变量已被使用。",
        )
