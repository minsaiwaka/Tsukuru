"""Optional MV/MZ quest rules, compiled exclusively to native event commands."""

from copy import deepcopy
from .editing import cmd, say
from .project import at
from .review import references
from .store import check


def schema():
    ident = dict(type="integer", minimum=1, maximum=9999)
    return dict(
        type="object",
        additionalProperties=False,
        properties=dict(
            requiredItemId=ident,
            reputationVariableId=ident,
            reputationGain=dict(type="integer", minimum=1, maximum=99999),
            parallelSwitchIds=dict(type="array", minItems=2, maxItems=2, items=ident),
            deadlineVariableId=ident,
            clockVariableId=ident,
            timeLimitSeconds=dict(type="integer", minimum=1, maximum=86400),
            expiredText=dict(type="string", minLength=1, maxLength=500),
            declineText=dict(type="string", minLength=1, maxLength=500),
        ),
    )


def validate(p, a):
    from .catalog import validate as validate_args

    r = a.get("rules", {})
    validate_args(schema(), r)
    if not r:
        return
    check(not p.legacy, "仅 MV 和 MZ 支持支线条件。")
    if r.get("requiredItemId"):
        check(at(p.db.get("Items", []), r["requiredItemId"]), "交付物品不存在。")
    for group in (
        ("reputationGain", "reputationVariableId"),
        ("timeLimitSeconds", "clockVariableId", "deadlineVariableId", "expiredText"),
    ):
        check(
            not any(k in r for k in group) or all(k in r for k in group),
            "请补齐支线条件 " + ", ".join(group),
        )
    switches = r.get("parallelSwitchIds", [])
    check(
        not switches or len(a.get("milestones", [])) == 2, "并行支线需要两个中间角色。"
    )
    variables = [a["variableId"]] + [
        v for k, v in r.items() if k.endswith("VariableId")
    ]
    for kind, ids in (("switch", switches), ("variable", variables)):
        check(len(ids) == len(set(ids)), "同一支线不得重复占用编号。")
        for key in ids:
            check(
                0
                < key
                < len(
                    p.system.get(kind + "es" if kind == "switch" else "variables", [])
                ),
                "开关或变量不存在。",
            )
            used = references(p, dict(kind=kind, id=key))
            check(not used["count"], f"{kind} {key} 已有引用 " + str(used["rows"][:3]))


def start(p, r, lines):
    if "timeLimitSeconds" in r:
        key = r["deadlineVariableId"]
        lines += [
            cmd(122, key, key, 0, 3, 7, 4, 0),
            cmd(122, key, key, 1, 0, r["timeLimitSeconds"]),
        ]
    if "declineText" not in r:
        return lines
    return [
        cmd(102, ["接受", "拒绝"], -2, 0, 2, 0),
        cmd(402, 0, "接受"),
        *(dict(c, indent=c["indent"] + 1) for c in lines),
        cmd(0, d=1),
        cmd(402, 1, "拒绝"),
        *say(p, r["declineText"], 1),
        cmd(0, d=1),
        cmd(403),
        cmd(0, d=1),
        cmd(404),
    ]


def claim(p, r, lines, finish):
    if "requiredItemId" in r:
        lines.insert(0, cmd(126, r["requiredItemId"], 1, 0, 1))
    if "reputationGain" in r:
        key = r["reputationVariableId"]
        lines.append(cmd(122, key, key, 1, 0, r["reputationGain"]))
    if "timeLimitSeconds" in r:
        key = r["clockVariableId"]
        lines = [
            cmd(122, key, key, 0, 3, 7, 4, 0),
            cmd(111, 1, key, 1, r["deadlineVariableId"], 2),
            *(dict(c, indent=c["indent"] + 1) for c in lines),
            cmd(0, d=1),
            cmd(411),
            *say(p, r["expiredText"], 1),
            dict(finish, indent=1),
            cmd(0, d=1),
            cmd(412),
        ]
    return lines


def verify(p, a, refs, interact, silent, changed):
    """Run the compiled pages for positive, negative, deadline and revisit paths."""
    from .questflow import endings, nodes
    from .events import state_for

    r = a["rules"]
    branches = endings(a)
    parallel = r.get("parallelSwitchIds", [])
    count = len(refs)
    paid = count + len(branches)
    item = r.get("requiredItemId")
    first = state_for(p, {})
    first["playSeconds"] = 100
    runs = []

    def step(i, s, pos=None):
        point, rows = interact(i, s, pos)
        check(len(rows) == 1, "支线步骤存在未知分支。")
        return point, rows[0]

    for i in range(1, count):
        silent(i, first)
    pos, accept = interact(0, first, p.start)
    if r.get("declineText"):
        check(
            len(accept) == 3 and [x["path"][0]["option"] for x in accept] == [0, 1, -2],
            "缺少接受、拒绝或取消分支。",
        )
        check(accept[1]["lines"] == r["declineText"].split("\n"), "拒绝对白异常。")
        check(
            all(x["state"] == first and not x["rewards"] for x in accept[1:]),
            "拒绝或取消时推进了进度。",
        )
    else:
        check(len(accept) == 1, "接取分支异常。")
    initial = deepcopy(first)
    if r.get("timeLimitSeconds"):
        initial["variables"][str(r["deadlineVariableId"])] = 100 + r["timeLimitSeconds"]
    accepted = changed(accept[0], initial, 1, a["offer"].split("\n"))
    silent(0, accepted)
    orders = [[1, 2], [2, 1]] if parallel else [list(range(1, count - 1))]
    for order in orders:
        point, state = pos, accepted
        for i in order:
            silent(-1, state)
            point, event = step(i, state, point)
            expected = deepcopy(state)
            if parallel:
                expected["switches"] = sorted([*state["switches"], parallel[i - 1]])
            state = changed(
                event,
                expected,
                1 if parallel else i + 1,
                nodes(a)[i]["text"].split("\n"),
            )
            silent(i, state)
        point, choices = interact(-1, state, point)
        check(len(choices) == len(branches), "末站结局数量错误。")
        for i, (row, b) in enumerate(zip(choices, branches)):
            lines = a["contact"].split("\n")
            if len(branches) > 1:
                check(row["path"][0].get("option") == i, "选项索引错误。")
                lines += b["reply"].split("\n")
            ready = changed(row, state, count + i, lines)
            silent(-1, ready)
            if item:
                silent(0, ready)
                ready = deepcopy(ready)
                ready["items"] = [item]
                ready["counts"] = {str(item): 1}
            if r.get("timeLimitSeconds"):
                deadline = ready["variables"][str(r["deadlineVariableId"])]
                late = deepcopy(ready)
                late["playSeconds"] = deadline + 1
                _, failed = step(0, late)
                late["variables"][str(r["clockVariableId"])] = deadline + 1
                expired = changed(failed, late, paid, r["expiredText"].split("\n"))
                silent(0, expired)
                ready["playSeconds"] = deadline
            _, out = step(0, ready, point)
            expected = deepcopy(ready)
            if r.get("timeLimitSeconds"):
                expected["variables"][str(r["clockVariableId"])] = deadline
            if item:
                expected["items"] = []
                expected["counts"][str(item)] = 0
            if "reputationGain" in r:
                expected["variables"][str(r["reputationVariableId"])] = r[
                    "reputationGain"
                ]
            done = changed(out, expected, paid, b["complete"].split("\n"), b["gold"])
            for k in range(count):
                silent(k, done)
            check(
                silent(0, done)["lines"] == a["after"].split("\n"), "再次访问对白不符。"
            )
            runs.append(dict(order=order, choice=i, gold=b["gold"], revisit=True))
    return runs
