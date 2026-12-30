"""Independent request coverage, progress and delivery checks.

The request snapshot lives in the existing encrypted checkpoint. It is never
reconstructed from a model's todo list, a call result, or the final answer.
"""

from copy import deepcopy
import os
import re
from .contracts import PARAMS, STAT_KEYS, STAT, VALUE, RELATIVE, COMPARISONS
from .semantics import QUOTES, ENEMY, CORRECTION
from .store import dump, sha
from .understand import fold, numbers
from .intent import clauses


def identity(value):
    return sha(dump(value))[:20]


def stat_requirements(p, text, rule):
    if rule:
        match = COMPARISONS[rule["operator"]](rule["current"], rule["threshold"])
        yield dict(
            kind="stat",
            field=rule["field"],
            enemy=rule["id"],
            expected=rule["target"] if match else rule["current"],
            original=rule["current"],
            conditional=True,
            span=[0, len(text)],
        )
        return
    q = fold(QUOTES.sub(" ", text))
    enemies = numbers(ENEMY, q)
    if len(enemies) != 1 or p.legacy:
        return
    eid = enemies[0]
    table = p.db.get("Enemies", [])
    if (
        not 0 < eid < len(table)
        or not table[eid]
        or len(table[eid].get("params", [])) != 8
    ):
        return
    stats = table[eid]["params"]
    parts = list(clauses(text))
    for pos, part in enumerate(parts):
        cmd = fold(part.command)
        until = part.end
        # A stated initial value may be separated from its new value by
        # a comma. Keep the original source range for both pieces.
        if (
            pos + 1 < len(parts)
            and text[part.end : parts[pos + 1].start] in (",", "，")
            and re.search(r"(?:是|为)\s*\d{1,8}$", cmd)
        ):
            nxt = fold(parts[pos + 1].command)
            if re.match(
                r"^(?:我|请)?(?:想|要|希望)?(?:调|改|设|调整)(?:为|到|成|至)\s*\d+", nxt
            ) and not STAT.search(nxt):
                cmd += " " + nxt
                until = parts[pos + 1].end
        if not cmd or re.search(
            "假设|不要|不改|别动|如果|请问|不低于|不高于|至多|至少|最多|怎么样|假如|例如|比如|若|还是|否则|超过|小于|低于",
            cmd,
        ):
            continue
        fields = list(STAT.finditer(cmd))
        # In a distributive list the final field is followed by every
        # number. Bind by position before reading scalar assignments.
        if len(fields) > 1:
            group = cmd[fields[0].start() : fields[-1].end()]
            tail = cmd[fields[-1].end() :]
            residues = STAT.sub("", group)
            if re.fullmatch(r"(?:[、,和与及\s]|以及)*", residues):
                order = re.match(
                    r"\s*(分别|依次|按(?:这个|上述|以上)?顺序|都|均|统一)", tail
                )
                if order and VALUE.search(tail):
                    amounts = [int(x) for x in re.findall(r"\d{1,8}", tail)]
                    if order[1] in ("都", "均", "统一") and len(amounts) == 1:
                        amounts *= len(fields)
                    if len(amounts) == len(fields) and not re.search(
                        r"%|倍|小数|[0-9]\.[0-9]", tail
                    ):
                        for field, expected in zip(fields, amounts, strict=True):
                            index = PARAMS[field[1]]
                            yield dict(
                                kind="stat",
                                enemy=eid,
                                field=STAT_KEYS[index],
                                original=stats[index],
                                expected=expected,
                                span=[part.start, until],
                            )
                        continue
        for i, field in enumerate(fields):
            index = PARAMS[field[1]]
            tail = cmd[
                field.end() : fields[i + 1].start() if i + 1 < len(fields) else None
            ]
            exact = VALUE.findall(tail)
            delta = RELATIVE.findall(tail)
            if not exact and not delta and len(fields) == 1:
                delta = RELATIVE.findall(cmd[: field.start()])
            if len(exact) + len(delta) != 1 or re.search(
                r"%|倍|个百分点|[\d.]\.\d", tail
            ):
                continue
            value = (
                int(exact[0])
                if exact
                else stats[index]
                + int(delta[0][1])
                * (
                    -1
                    if delta[0][0] in ("减", "减少", "减去", "降低", "调低", "-")
                    else 1
                )
            )
            yield dict(
                kind="stat",
                enemy=eid,
                field=STAT_KEYS[index],
                original=stats[index],
                expected=value,
                span=[part.start, until],
            )


def requirements(p, text, u):
    out = deepcopy(u.get("requestedEffects", []))
    if not u.get("quest") and not u.get("createNpc"):
        for item in stat_requirements(p, text, u.get("condition")):
            out.append(item)
    # Corrections can replace a value in a separate clause without repeating
    # the field. Do not use the withdrawn value as an assertion.
    active = []
    for i, item in enumerate(out):
        a, b = item["span"]
        later = QUOTES.sub(" ", text[b:])
        if (
            item["kind"] == "stat"
            and not item.get("conditional")
            and CORRECTION.search(later)
        ):
            newer = [x for x in out[i + 1 :] if x.get("field") == item["field"]]
            if newer:
                continue
            tail = CORRECTION.split(later)[-1].split("。")[0]
            v = re.search(r"(?:改为|改成|设为|用|是|定为|调到)\s*(\d+)(?![\d.%])", tail)
            if v and not STAT.search(tail[: v.start()]):
                item.update(expected=int(v[1]), span=[a, len(text)])
            else:
                continue
        item["id"] = identity(item)
        active.append(item)
    return active


def start(turn, *, revise=False):
    j = turn.j
    u = j["understanding"]
    text = j.get("activeText", j["text"])
    old = j.get("requirements", [])
    if not revise and "requirements" in j:
        return
    j["generation"] = j.get("generation", 0) + 1
    j["requirements"] = []
    if not (
        j.get("assignment")
        or turn.api["plain"]
        or turn.read_only
        or u.get("prohibitChanges")
        or u.get("quest")
        or u.get("createNpc")
    ):
        if not j["readOnly"] or u.get("condition"):
            j["requirements"] = requirements(turn.e.project, text, u)
        elif not re.search(
            r"假设|假如|方案|解释|分析|假定|讨论|请问|如果|是否|会不会|怎么|如何|只查|只看|只读|只说|不要执行|先别|不执行|不修改|[?？]",
            QUOTES.sub("", text),
        ):
            # A negative bound to a separate object may suppress a write in
            # the planner. Never grant permission here. Retain the unsatisfied
            # positive clause so a lookup alone cannot count as delivery.
            from .orchestration import READ_ONLY

            for need in requirements(turn.e.project, text, u):
                a, b = need["span"]
                raw = QUOTES.sub("", text[a:b])
                if not READ_ONLY.search(raw) and not re.search(
                    "不动|不换|不要|不改|举例|示例|并非|撤销|撤回", raw
                ):
                    j["requirements"].append(need)
    if revise:
        if "scopedRequirements" in j and not j["readOnly"]:
            j["requirements"] = j.pop("scopedRequirements")
        else:
            j.pop("scopedRequirements", None)
        # Superseded sources must not leak back in through the original message.
        j["sessionFacts"] = []
        j["retiredFacts"] = []
        j["blockedTargets"] = {}
    from .progress import checkpoint

    checkpoint(j)
    trace(
        j,
        "revise" if revise else "bind",
        inputs=[v["id"] for v in j["requirements"]],
        clauses=[
            dict(
                id=v["id"],
                span=v["span"],
                kind=v["kind"],
                target=v.get("object") or v.get("field"),
                covered=any(matches(v, row) for row in j["work"]),
            )
            for v in j["requirements"]
        ],
        protected=u.get("lockedStats") or u.get("preserveFields", []),
        candidates=[
            [r.get("mapId"), r.get("eventId")] for r in u.get("matches", [])[:12]
        ],
        unresolved=bool(u.get("unresolvedStep") or u.get("ambiguous")),
        readOnly=bool(j.get("readOnly")),
        sources=[s.get("userTurn") for s in j.get("sessionFacts", [])],
        dropped=[v["id"] for v in old if v not in j["requirements"]],
    )


def trace(j, event, **details):
    if os.environ.get("TSUKURU_AGENT_AUDIT") == "0":
        return
    log = j.setdefault("audit", [])
    log.append(dict(event=event, version=j.get("generation", 0), **details))
    del log[:-64]


def matches(req, row):
    args = row["args"]
    kind = req["kind"]
    if kind == "stat":
        return (
            row["tool"] == "draft_foe"
            and args.get("enemyId") == req["enemy"]
            and len(args.get("params", [])) == 8
            and args["params"][STAT_KEYS.index(req["field"])] == req["expected"]
        )
    if req.get("object") and req["object"] != [args.get("mapId"), args.get("eventId")]:
        return False
    if kind == "dialogue":
        return row["tool"] == "revise_dialogue" and (
            req["literal"] == args.get("text")
            or req["literal"] in args.get("text", "").split("\n")
        )
    return row["tool"] == "revise_event" and req["destination"] == [
        args.get(k) for k in ("toMap", "toX", "toY")
    ]


def coverage(j, p=None):
    issues = []
    for item in j.get("requirements", []):
        found = [r for r in j["work"] if matches(item, r)]
        if item["kind"] == "stat":
            key = item["enemy"]
            i = STAT_KEYS.index(item["field"])
            current = item["original"]
            if p is not None:
                current = p.db["Enemies"][key]["params"][i]
            if not found and item["expected"] != item["original"]:
                issues.append(f"缺少敌人 {key} 的 {item['field']} 修改。")
            elif p is not None and current != item["expected"]:
                issues.append(
                    f"{item['field']} 应为 {item['expected']}，实际 {current}。"
                )
            continue
        label = "传送落点" if item["kind"] == "transfer" else "对白"
        if not found:
            issues.append("计划未覆盖指定" + label + "。")
        elif p is not None:
            from .taskplan import check_row

            if not any(check_row(p, r, []) == "done" for r in found):
                issues.append(label + "回读与原要求不符。")
    return issues


def verify_delta(turn, candidate):
    """Compare the baseline to the serialized candidate outside permitted fields."""
    j = turn.j
    from .store import check

    failures = coverage(j, candidate)
    check(not failures, "；".join(failures))
    entries = j["log"][turn.base :]
    scoped = {"patch_enemy_params", "revise_dialogue", "revise_event"}
    if not entries or not all(e["name"] in scoped for e in entries):
        return
    original = turn.e.project
    maps = dict(candidate.maps)
    db = dict(candidate.db)
    touched = set()
    for entry in entries:
        a = entry["args"]
        if entry["name"] == "patch_enemy_params":
            if "Enemies" not in touched:
                db["Enemies"] = deepcopy(db["Enemies"])
                touched.add("Enemies")
            target = a["enemyId"]
            prior_values = original.db["Enemies"][target]["params"]
            values = db["Enemies"][target]["params"]
            planned = [
                r["args"]["params"]
                for r in j["work"]
                if r["tool"] == "draft_foe" and r["args"]["enemyId"] == target
            ]
            check(
                values == a["params"] and (not planned or values in planned),
                "实际属性与已确认计划不一致。",
            )
            for index, (old, new) in enumerate(
                zip(prior_values, a["params"], strict=True)
            ):
                if old != new:
                    values[index] = old
        else:
            if entry["name"] == "revise_event" and a.get("type") != "transfer":
                return
            mid = a["mapId"]
            if mid not in touched:
                maps[mid] = deepcopy(candidate.maps[mid])
                touched.add(mid)

            def commands(m):
                return m[mid]["events"][a["eventId"]]["pages"][a["page"] - 1]["list"]

            actual, prior = commands(maps), commands(original.maps)
            line = a["line"] - 1
            if entry["name"] == "revise_event":
                actual[line]["parameters"][:4] = prior[line]["parameters"][:4]
            else:
                # A dialogue block may change line count. Mask only its 401
                # payload, keeping the surrounding branch and header intact.
                if actual[line]["code"] == 101:
                    line += 1

                def end(seq):
                    k = line
                    while k < len(seq) and seq[k]["code"] == 401:
                        k += 1
                    return k

                actual[line : end(actual)] = prior[line : end(prior)]
    check(maps == original.maps and db == original.db, "检测到指定范围以外的修改。")
