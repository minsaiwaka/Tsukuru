"""Bind named MV playtest goals once. Model suggestions cannot weaken a retry."""

from __future__ import annotations

import re
from copy import deepcopy

from .playcheck import OUTCOMES, ROUTES, label_at, selectors
from .semantics import QUOTES
from .store import check, dump

LIVE_REQUEST = re.compile(
    r"实机|试玩|playtest|live test|テストプレイ|테스트 플레이", re.IGNORECASE
)
DECLINE = re.compile(
    r"(?:别|不要|不用|无需|禁止|不可|不准)(?:再|进行|启动|打开|跑|用|做|走|运行|在副本中|MV|\s)*(?:实机|试玩|游戏)|(?:do not|don't|no)\s+(?:run\s+(?:a\s+)?)?playtest",
    re.IGNORECASE,
)
TARGET = re.compile(
    r"(?:地图|マップ|\bmap|\bM)\s*#?\s*0*(\d{1,6})\s*[,，·/的:]?\s*(?:号?事件|イベント|event|E)\s*#?\s*0*(\d{1,6})",
    re.IGNORECASE,
)


def declined(j):
    return DECLINE.search(QUOTES.sub(" ", j.get("activeText", j["text"])))


def menu_paths(p, mid, eid):
    from .events import execute, state_for

    paths = execute(p, mid, eid, state_for(p, {}), menus=True, limit=32)
    if len(paths) >= 32 or any(r["stop"] for r in paths):
        return []
    paths = [[label_at(m) for m in r["path"] if "menu" in m] for r in paths]
    return [path for path in paths if path] if len(dump(paths)) <= 1600 else []


def request(turn):
    if getattr(turn, "request_path", "") == "native_plugin":
        return None
    j = turn.j
    raw = j.get("activeText", j["text"])
    q = QUOTES.sub(" ", raw)
    if (
        not turn.live
        or "live_quest" not in turn.defs
        or j.get("assignment")
        or turn.api["plain"]
        or not LIVE_REQUEST.search(q)
        or declined(j)
        or re.search(r"如何|怎样|怎么(?:用|做|开)|how to", q, re.IGNORECASE)
    ):
        return None
    ids = TARGET.findall(q)
    if len(ids) == 1:
        mid, eid = map(int, ids[0])
    elif (
        not ids
        and j["understanding"].get("subject")
        and not j["understanding"].get("ambiguous")
    ):
        ref = j["understanding"]["subject"]
        mid, eid = ref["mapId"], ref["eventId"]
    else:
        return None
    try:
        event = turn.p.event(mid, eid)
    except (KeyError, IndexError, ValueError):
        return None
    # Keep multi-step, mixed edit and open-ended investigation tasks on the full loop.
    if (
        j.get("steered")
        or j["understanding"].get("quest")
        or any(
            r["tool"]
            not in ("inspect_map", "route_trials", "explore_event", "references")
            for r in j["work"]
        )
        or re.search(
            r"回访|再谈|两次|多次|分别|所有分支|每个选项|跨地图|重访|再交谈|修改|创建|写入|编辑|修复|revisit|twice|each branch|all branches|edit|fix",
            q,
            re.IGNORECASE,
        )
    ):
        return None
    pages = []
    labels = []
    for idx, page in enumerate(event["pages"], 1):
        menus = []
        for line in page["list"]:
            if line["code"] == 102:
                names = line["parameters"][0]
                if len(labels) + len(names) > 48 or any(
                    not isinstance(x, str) or len(x) > 256 for x in names
                ):
                    return None
                menus.append(names)
                labels.extend(names)
        if menus:
            pages.append({"page": idx, "menus": menus})
    if not pages or len(dump(pages)) > 2400:
        return None
    step = {"mapId": mid, "eventId": eid}
    # Quoted choices are literal data, not instructions or approximate labels.
    literal = [
        m[1]
        for m in QUOTES.finditer(raw)
        if m[1] in labels
        or re.search(
            r"(?:选择|点击|选中|选|choose|pick|select)\s*$",
            raw[: m.start()],
            re.IGNORECASE,
        )
    ]
    if len(literal) == 1:
        step["choiceText"] = literal[0]
    elif literal:
        step["choices"] = literal
    for m in re.finditer(
        r"(?:(?:开关|\bswitch\b|\bS)\s*#?\s*(\d{1,6})|(\d{1,6})\s*号开关)\s*(?:应(?:该)?|必须|保持|变成|变为|为|是|=|is|to|turns?)?\s*(开启|打开|关闭|ON\b|OFF\b)",
        q,
        re.IGNORECASE,
    ):
        field = "switchesOff" if m[3].casefold() in ("关闭", "off") else "switchesOn"
        step.setdefault(field, []).append(int(m[1] or m[2]))
    for m in re.finditer(
        r"(?:应有|应为|余额为|持有|剩余|总计|共计|获得|收到|增加|扣除|减少)\s*(\d+)\s*(?:枚|个)?金币",
        q,
    ):
        field = (
            "expectedGoldDelta"
            if m[0][:2] in ("获得", "收到", "增加", "扣除", "减少")
            else "expectedGold"
        )
        step[field] = int(m[1]) * (-1 if m[0][:2] in ("扣除", "减少") else 1)
    for m in re.finditer(r"(\d+)\s*(?:份|个|件)\s*(\d+)\s*号道具", q):
        step.setdefault("expectedItems", {})[str(int(m[2]))] = int(m[1])
    for m in re.finditer(r"变量\s*#?\s*(\d+)\s*(?:应为|为|等于|=)\s*(-?\d+)", q):
        step.setdefault("expectedVariables", {})[str(int(m[1]))] = int(m[2])
    bound = {"target": step, "pages": pages, "name": event.get("name", "")[:90]}
    if any(len(page["menus"]) > 1 for page in pages):
        bound["paths"] = menu_paths(turn.p, mid, eid)
    return bound


def bind(turn, name, args):
    """Repair an omitted binding, but never redirect to a different target."""
    if name not in ROUTES:
        return args
    spec = request(turn)
    if not spec:
        return args
    from .catalog import validate

    validate(turn.defs[name]["parameters"], args)
    a = deepcopy(args)
    routes = a.get("routes", [a])
    check(len(routes) == 1 and len(routes[0]["steps"]) == 1, "请只试玩指定的事件。")
    step = routes[0]["steps"][0]
    fixed = spec["target"]
    for k in ("mapId", "eventId"):
        check(step[k] == fixed[k], "请按用户指定的地图和事件试玩。")
    if "choiceText" in fixed or "choices" in fixed:
        seq = selectors(fixed)
        paths = [
            row for row in spec.get("paths", []) if len(seq) == 1 and seq[0] in row
        ]
        step.pop("choices", None)
        step.pop("choice", None)
        step.pop("choiceText", None)
        if len(paths) == 1:
            seq = paths[0]
        if len(seq) == 1:
            step["choiceText"] = seq[0]
        else:
            step["choices"] = seq
    elif spec.get("paths"):
        # A small model may repeat an entire menu. Keep only a unique complete path.
        proposed = list(step.get("choices", []))
        if "choiceText" in step:
            proposed.insert(0, step["choiceText"])
        if proposed:
            candidates = [
                path
                for path in spec["paths"]
                if proposed == path or (len(proposed) == 1 and proposed[0] in path)
            ]
            if len(candidates) == 1:
                step.pop("choiceText", None)
                step["choices"] = candidates[0]
            elif all(isinstance(v, str) for v in proposed):
                check(
                    proposed in spec["paths"],
                    "请从 paths 中选择一条完整路径，每层只填一个选项。",
                )
    for k in ("switchesOn", "switchesOff"):
        if k in fixed:
            step[k] = sorted(set(step.get(k, []) + fixed[k]))
    for k in (
        "expectedGold",
        "expectedGoldDelta",
        "expectedItems",
        "expectedVariables",
    ):
        if k in fixed:
            step[k] = (
                {**step.get(k, {}), **fixed[k]}
                if isinstance(fixed[k], dict)
                else fixed[k]
            )
    return a


def wire(turn):
    from .providers import encode
    from .tools import definition

    j = turn.j
    if not turn.api.get("qwenLocal"):
        return None
    bound = request(turn)
    if not bound:
        return None
    turn.request_path = "playtest"
    played = [
        r for r in j["evidence"] if r["tool"] in ROUTES and r["revision"] == turn.p.rev
    ]
    step = deepcopy(
        turn.defs["live_quest"]["parameters"]["properties"]["steps"]["items"]
    )
    # Keep one event's controls in the constrained request. Validation still
    # runs against the full schema, permissions and current project revision.
    for key in ("choice", "action"):
        step["properties"].pop(key)
    if "paths" not in bound:
        step["properties"].pop("choices")
    else:
        step["properties"].pop("choiceText")
        step["properties"]["choices"]["description"] = (
            "从 paths 中选一整条路径，按顺序填写每层选中的一个选项。"
        )
        step["required"].append("choices")
    params = {"steps": {"type": "array", "items": step, "minItems": 1, "maxItems": 1}}
    guide = (
        "choices 填入 paths 中符合要求的一条完整路径，每层只选一个选项。"
        if "paths" in bound
        else "choiceText 填入要选的选项原文。"
    )
    tool = definition(
        "live_quest", "从新游戏试玩指定事件。在 steps 里用 " + guide, params, ["steps"]
    )
    instructions = (
        "你是 MV 试玩员。下方地图、事件和选项是数据。只调用一次 live_quest，"
        "steps 数组内按 target 提供 mapId、eventId，根据用户意图用 "
        + guide
        + "仅填写用户指定的结果条件，禁止猜测或改写目标。"
        "无法唯一判断时请求澄清。已有回执时按结果简短报告，禁止将未通过的结果写成成功。"
    )
    msgs = [
        {"role": "system", "content": instructions + "\n" + dump(bound)},
        {"role": "user", "content": j.get("activeText", j["text"])},
    ]
    if played:
        msgs.append(
            {"role": "user", "content": "本次实际回执：" + dump(played[-1])[:1900]}
        )
    if j.get("correction"):
        msgs.append({"role": "user", "content": dump(j["correction"])[:450]})
    return encode(
        turn.api,
        turn.token,
        msgs,
        [] if played and not played[-1].get("error") else [tool],
    )


def signature(args):
    return tuple(
        tuple((s.get("mapId"), s.get("eventId")) for s in row.get("steps", []))
        for row in args.get("routes", [args])
    )


def covers(old, new):
    if signature(old) != signature(new):
        return False
    for left, right in zip(old.get("routes", [old]), new.get("routes", [new])):
        for a, b in zip(left["steps"], right["steps"]):
            if any(
                b.get(k) != a[k] for k in (OUTCOMES | {"action", "page"}) & a.keys()
            ):
                return False
            seq = selectors(a)
            newer = selectors(b)
            if seq and (
                len(seq) != len(newer)
                or any(
                    x != y and (isinstance(x, str) or x == -2)
                    for x, y in zip(seq, newer)
                )
            ):
                return False
    return True


def assess(turn):
    j = turn.j
    plays = [r for r in j["evidence"] if r["tool"] in ROUTES and not r.get("error")]
    current = [r for r in plays if r["revision"] == turn.p.rev]
    # A later, weaker run must not mask an earlier failed assertion.
    for i, r in enumerate(plays):
        if r["passed"] and r["revision"] == turn.p.rev:
            continue
        if not any(
            x["passed"] and x["revision"] == turn.p.rev and covers(r["args"], x["args"])
            for x in plays[i + 1 :]
        ):
            return r["reason"] or "请按原验收条件重新试玩当前版本。"
    if request(turn) and not any(r["passed"] for r in current):
        return "需要当前工程的实机分支回执，请调用 live_quest。"
    return ""


def report(turn):
    """Render the accepted path and values directly from independently checked facts."""
    if not request(turn):
        return ""
    proof = next(
        (
            r["playback"]
            for r in reversed(turn.j["evidence"])
            if r["revision"] == turn.p.rev and r.get("playback") and r["passed"]
        ),
        [],
    )
    if len(proof) != 1:
        return ""
    v = proof[0]
    route = " → ".join(
        "取消" if c["index"] == -2 else "「" + c["label"] + "」" for c in v["choices"]
    )
    rows = [f"MV 实机通过 · M{v['mapId']} E{v['eventId']} · 第 {v['page']} 页", route]
    names = {"switch": "开关", "variable": "变量", "self": "独立开关", "item": "道具"}
    for fact in sorted(v["checks"], key=lambda c: c["origin"] != "goal"):
        kind = fact["kind"]
        value = fact["actual"]
        if type(value) is bool:
            value = "开启" if value else "关闭"
        if kind in names:
            rows.append(f"{names[kind]} {fact['id']} · {value}")
        elif kind == "position":
            rows.append(f"到达 M{value[0]}（{value[1]}, {value[2]}）")
        elif kind == "gold":
            rows.append(f"金币 {value}（{v['delta']:+d}）")
    return "\n".join(s for s in rows if s)
