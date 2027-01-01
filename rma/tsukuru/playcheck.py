"""Bind MV decisions before input. Judge only fresh, independent engine observations."""

from __future__ import annotations

import re
import unicodedata

from .events import execute, state_for
from .project import at
from .store import check

ROUTES = {"playtest_routes", "live_quest"}
OUTCOMES = {
    "expectedGold",
    "expectedGoldDelta",
    "expectedPosition",
    "switchesOn",
    "switchesOff",
    "expectedVariables",
    "expectedItems",
}
STEP = OUTCOMES | {
    "mapId",
    "eventId",
    "page",
    "action",
    "choices",
    "choice",
    "choiceText",
}


class Divergence(ValueError):
    def __init__(self, message, **detail):
        super().__init__(message)
        self.detail = detail


def normalized(label):
    # Keep punctuation, case and internal whitespace significant.
    return unicodedata.normalize("NFC", label).strip()


def selectors(step):
    check(isinstance(step, dict) and not step.keys() - STEP, "未知的试玩断言。")
    for k in ("mapId", "eventId", "page"):
        v = step.get(k, 1 if k == "page" else None)
        check(type(v) is int and v > 0, "目标编号无效。")
    check("choice" not in step or "choices" not in step, "请只提供一种选项顺序。")
    seq = step.get("choices", [step["choice"]] if "choice" in step else [])
    check(isinstance(seq, list) and len(seq) <= 12, "选项序列无效。")
    if "choiceText" in step:
        check(
            len(seq) <= 1
            and isinstance(step["choiceText"], str)
            and (not seq or type(seq[0]) is int or seq[0] == step["choiceText"]),
            "选项要求冲突。",
        )
        seq = [step["choiceText"]]
    for v in seq:
        check(
            type(v) is int
            and (v == -2 or 0 <= v < 48)
            or isinstance(v, str)
            and 0 < len(v) <= 256
            and normalized(v),
            "使用选项原文、从 0 起的序号或 -2 取消。",
        )
    return list(seq)


def expectations(p, step, source):
    """Flatten the caller's immutable postconditions. No guesses from final values."""
    out = {}
    for field, on in (("switchesOn", True), ("switchesOff", False)):
        ids = step.get(field, [])
        check(isinstance(ids, list) and len(ids) <= 128, "开关列表无效。")
        for i in ids:
            check(
                type(i) is int and 0 < i < len(p.system["switches"]), "开关编号无效。"
            )
            check(("switch", i) not in out, "开关条件重复或冲突。")
            out["switch", i] = on
    for field, kind in (("expectedItems", "item"), ("expectedVariables", "variable")):
        values = step.get(field, {})
        check(isinstance(values, dict) and len(values) <= 128, "请按编号提供预期值。")
        for k, v in values.items():
            check(
                re.fullmatch("[1-9][0-9]{0,7}", str(k)) and type(v) is int,
                "预期编号或值无效。",
            )
            i = int(k)
            if kind == "item":
                check(v >= 0 and at(p.db.get("Items", []), i), "道具编号或数量无效。")
            else:
                check(i < len(p.system["variables"]), "变量编号无效。")
            out[kind, i] = v
    for k in ("expectedGold", "expectedGoldDelta"):
        if k in step:
            v = step[k]
            check(type(v) is int, "金币条件无效。")
            v += source["gold"] if k == "expectedGoldDelta" else 0
            check(v >= 0 and out.get(("gold", 0), v) == v, "金币条件冲突。")
            out["gold", 0] = v
    if "expectedPosition" in step:
        loc = step["expectedPosition"]
        check(
            isinstance(loc, list)
            and len(loc) == 3
            and all(type(v) is int and v >= 0 for v in loc)
            and loc[0] > 0,
            "落点应为 [地图编号,x,y]。",
        )
        out["position", 0] = loc
    return out


def actual(s, key):
    kind, i = key
    if kind == "position":
        return [s.get(k) for k in ("mapId", "x", "y")]
    if kind == "gold":
        return s.get("gold")
    if kind == "switch" and 0 < i <= s.get("switchCount", 0):
        return i in s["switches"]
    if (
        kind == "variable"
        and i <= s.get("variableCount", 0)
        and i not in s.get("nonNumeric", [])
    ):
        return s["variables"].get(str(i), 0)
    if kind == "item" and "items" in s:
        return s["items"].get(str(i), 0)
    if kind == "self" and "selfSwitches" in s:
        return i in s["selfSwitches"]
    return None


def effects(s):
    return {
        ("gold", 0): s["gold"],
        **{("switch", i): True for i in s["switches"]},
        **{("self", i): True for i in s["selfSwitches"]},
        **{("variable", int(i)): v for i, v in s["variables"].items()},
        **{("item", int(i)): v for i, v in s["counts"].items()},
    }


def alternatives(p, step, s, page):
    mid, eid = step["mapId"], step["eventId"]
    state = state_for(
        p,
        {
            "gold": s["gold"],
            "actors": s["actors"],
            "variables": s["variables"],
            "items": [int(i) for i in s["items"] if s["items"][i]],
            "switches": s["switches"],
            "selfSwitches": s["selfSwitches"],
        },
    )
    state["counts"] = dict(s["items"])
    paths = execute(p, mid, eid, state, menus=True, limit=64)
    if (
        not paths
        or len(paths) >= 64
        or any(t["stop"] or t["page"] != page for t in paths)
    ):
        return []
    rows = []
    for t in paths:
        menus = [n for n in t["path"] if "option" in n]
        if any("menu" not in m for m in menus):
            return []
        values = effects(t["state"])
        if t["landing"]:
            values["position", 0] = list(t["landing"])
        rows.append((menus, values))
    return rows


def matches(values, want):
    # A missing transfer cannot be used to infer an interaction tile.
    return all(
        (k[0] == "position" and k not in values) or values.get(k, 0) == v
        for k, v in want.items()
    )


def label_at(m):
    return -2 if m["option"] == -2 else m["menu"][m["option"]]


def corresponds(path, seq):
    return len(path) == len(seq) and all(
        (
            (v == m["option"] or (v == -2 and m["option"] == m["cancel"]))
            if type(v) is int
            else m["option"] >= 0 and normalized(label_at(m)) == normalized(v)
        )
        for m, v in zip(path, seq)
    )


class BranchPlan:
    """Derive a unique route and distinguishing effects before interacting."""

    def __init__(self, p, step, source, page):
        self.seq = selectors(step)
        self.want = expectations(p, step, source)
        self.observed = []
        self.predictions = {}
        self.derived = False
        self.weak = False
        self.lines = []
        self.page_commands = p.event(step["mapId"], step["eventId"])["pages"][page - 1][
            "list"
        ]
        if not self.seq and not any(
            c["code"] in (102, 117) for c in self.page_commands
        ):
            return
        rows = alternatives(p, step, source, page)
        valid = [row for row in rows if matches(row[1], self.want)]
        if not self.seq and self.want and len(valid) == 1 and valid[0][0]:
            self.seq = [label_at(m) for m in valid[0][0]]
            self.derived = True
        if not self.seq:
            return
        named = all(type(x) is str or x == -2 for x in self.seq)
        # A positional route is not evidence of intent. Every unnamed decision
        # must be disambiguated by the requested outcome, including nested menus.
        candidates = [r for r in rows if corresponds(r[0], self.seq)]
        self.weak = not named and (len(valid) != 1 or valid != candidates)
        if len(candidates) != 1:
            self.weak = True
            return
        path, chosen = candidates[0]
        self.lines = [m["line"] for m in path]
        keys = set().union(*(r.keys() for _, r in rows))
        for k in sorted(keys):
            if k[0] == "position" and k not in chosen:
                continue
            if len({str(other.get(k, 0)) for _, other in rows}) > 1:
                self.predictions[k] = chosen.get(
                    k, False if k[0] in ("switch", "self") else 0
                )
        if not named and not (self.want.keys() & self.predictions.keys()):
            self.weak = True

    def choose(self, menu):
        check(menu.get("name") == "_choiceWindow", "当前窗口不是事件选项。")
        check(
            len(self.observed) < len(self.seq), "遇到未规划的选项，请明确要选的分支。"
        )
        wanted = self.seq[len(self.observed)]
        options = menu["options"]
        check(
            menu["count"] == len(options)
            and 0 < len(options) <= 48
            and all(isinstance(o.get("label"), str) for o in options),
            "无法读全选项。",
        )
        if wanted == -2:
            check(menu["cancel"] != -1, "当前分支不能取消。")
            return -2
        if type(wanted) is int:
            idx = wanted
        else:
            found = [
                i
                for i, o in enumerate(options)
                if normalized(o["label"]) == normalized(wanted)
            ]
            if len(found) != 1:
                raise Divergence(
                    "选项重名，无法唯一确定。" if found else "未找到目标选项。",
                    requested=wanted,
                    available=[o["label"] for o in options],
                )
            idx = found[0]
        check(
            0 <= idx < len(options) and options[idx].get("enabled") is True,
            "目标选项不存在或已禁用。",
        )
        return idx

    def confirm(self, menu, index, s):
        taken = s.get("choiceTaken")
        expected = menu["cancel"] if index == -2 else index
        check(
            taken
            == {"epoch": menu["epoch"], "index": expected, "request": s["request"]},
            "未收到与本次选择一致的引擎回执。",
        )
        self.observed.append(
            {
                "index": index,
                "label": menu["options"][index]["label"] if index >= 0 else None,
                "branch": expected,
                "epoch": taken["epoch"],
                "request": taken["request"],
            }
        )

    def verify(self, s):
        check(len(self.observed) == len(self.seq), "实际选项数量与路线不符。")
        checks = []
        for key, v in {**self.predictions, **self.want}.items():
            got = actual(s, key)
            kind, i = key
            fact = {
                "kind": kind,
                "id": i,
                "expected": v,
                "actual": got,
                "origin": "goal" if key in self.want else "branch",
            }
            if got != v or (key in self.predictions and self.predictions[key] != got):
                names = {
                    "gold": "金币",
                    "switch": "开关",
                    "self": "独立开关",
                    "variable": "变量",
                    "position": "位置",
                    "item": "道具",
                }
                info = {"divergence": fact, "choices": self.observed}
                if key in self.predictions:
                    fact["predicted"] = self.predictions[key]
                if kind in ("switch", "variable"):
                    code = 121 if kind == "switch" else 122
                    info["writers"] = [
                        n
                        for n, c in enumerate(self.page_commands, 1)
                        if c["code"] == code
                        and c["parameters"][0] <= i <= c["parameters"][1]
                    ][:16]

                def display(x):
                    if type(x) is bool:
                        return "开启" if x else "关闭"
                    return str(x)

                note = (
                    "，分支推演为" + display(self.predictions[key])
                    if key in self.predictions and self.predictions[key] != v
                    else ""
                )
                raise Divergence(
                    f"{names[kind]}{i or ''}回执不匹配，预期{display(v)}，实际{display(got)}{note}。",
                    **info,
                )
            checks.append(fact)
        if self.weak:
            raise Divergence(
                "仅凭选项序号和当前条件无法验收分支。请指定选项原文或能区分分支的结果。",
                choices=self.observed,
                insufficient=True,
            )
        return {
            "choices": self.observed,
            "checks": checks,
            "inferred": self.derived,
            "choiceLines": self.lines,
        }


def failed_attempt(player, steps, results, exc):
    i = min(len(results), len(steps) - 1)
    goal = steps[i]
    state = player.state()
    page = next(
        (r[3] for r in state.get("events", []) if r[0] == goal["eventId"]), None
    )
    reason = str(exc)[:260]
    retry = isinstance(exc, OSError) or reason in (
        "未收到试玩回执。",
        "试玩状态已过期。",
    )
    detail = getattr(exc, "detail", {})
    return dict(
        verified=False,
        steps=results,
        step=i + 1,
        mapId=goal["mapId"],
        eventId=goal["eventId"],
        page=goal.get("page", page),
        state={
            k: state[k]
            for k in (
                "mapId",
                "x",
                "y",
                "gold",
                "switches",
                "variables",
                "items",
                "scene",
                "status",
                "note",
                "pid",
            )
            if k in state
        },
        stop=f"M{goal['mapId']} E{goal['eventId']} · 第 {i + 1} 步 · {reason}",
        recovery="restart_copy" if retry else "inspect_branch",
        **detail,
    )


async def run_routes(player, p, name, a):
    multi = name == "playtest_routes"
    allowed = {"routes", "retries"} if multi else {"steps", "retries", "mode"}
    check(
        isinstance(a, dict)
        and not a.keys() - allowed
        and ("routes" in a) == multi
        and a.get("mode", "runtime") == "runtime",
        "请按试玩工具的参数提供路线。",
    )
    routes = a.get("routes", [a])
    retries = a.get("retries", 0)
    check(type(retries) is int and 0 <= retries <= 2, "重试次数无效。")
    check(
        isinstance(routes, list) and 1 <= len(routes) <= 8,
        "请选择 1–8 条事件路线，战斗与演出需另行验证。",
    )
    for item in routes:
        check(
            isinstance(item, dict)
            and (name != "playtest_routes" or set(item) <= {"steps", "name"}),
            "请在 steps 中逐项指定预期值。",
        )
        check(
            isinstance(item.get("steps"), list) and 1 <= len(item["steps"]) <= 16,
            "需要 1–16 个实际交互。",
        )
        for step in item["steps"]:
            selectors(step)
    runs = []
    for item in routes:
        attempts = []
        runs.append(attempts)
        for _ in range(retries + 1):
            results = []
            try:
                await player.quest(p, item["steps"], results)
                check(player.rev == p.rev, "试玩时工程版本发生变化。")
                attempts.append({"verified": True, "steps": results})
                break
            except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
                failure = failed_attempt(player, item["steps"], results, e)
                attempts.append(failure)
                if failure["recovery"] != "restart_copy":
                    break
            finally:
                await player.close()
    failures = [r[-1] for r in runs if not r[-1]["verified"]]
    ok = not failures
    return {
        "verified": ok,
        "complete": ok,
        "closed": player.process is None,
        "revision": p.rev,
        "runs": runs,
        "stop": failures[0]["stop"] if failures else "",
    }


def route_tools():
    from .tools import definition, pos, uint

    ids = {"type": "array", "items": pos, "maxItems": 128}
    label = {"type": "string", "minLength": 1, "maxLength": 256}
    selection = {"anyOf": [label, uint, {"type": "integer", "enum": [-2]}]}
    step = {
        "type": "object",
        "required": ["mapId", "eventId"],
        "additionalProperties": False,
        "properties": {
            "mapId": pos,
            "eventId": pos,
            "page": pos,
            "action": {
                "type": "string",
                "enum": ["step", "front", "counter", "bump", "here", "touch"],
            },
            "choiceText": label,
            "choice": selection,
            "choices": {"type": "array", "items": selection, "maxItems": 12},
            "switchesOn": ids,
            "switchesOff": ids,
            "expectedVariables": {"type": "object"},
            "expectedItems": {"type": "object"},
            "expectedGold": uint,
            "expectedGoldDelta": {"type": "integer"},
            "expectedPosition": {
                "type": "array",
                "items": uint,
                "minItems": 3,
                "maxItems": 3,
            },
        },
    }
    steps = {"type": "array", "items": step, "minItems": 1, "maxItems": 16}
    retries = {"type": "integer", "minimum": 0, "maximum": 2}
    route = {
        "type": "object",
        "required": ["steps"],
        "additionalProperties": False,
        "properties": {"steps": steps, "name": {"type": "string"}},
    }
    desc = (
        "在 MV 副本从新游戏按顺序试玩，每次传送也要列为一步。单次选择用 choiceText 原文，"
        "嵌套用 choices 原文数组，-2 表示取消。只有明确按序号选择时才用数字（从0开始）。"
        "按用户目标指定 switchesOn、switchesOff、expectedVariables、expectedItems（编号到值）、"
        "expectedGold、expectedGoldDelta 或 expectedPosition [地图,x,y]。核对 verified 和每步 checks。"
    )
    return [
        definition(
            "live_quest",
            desc,
            {
                "steps": steps,
                "mode": {"type": "string", "enum": ["runtime"]},
                "retries": retries,
            },
            ["steps"],
        ),
        definition(
            "playtest_routes",
            desc + "每条路线独立开启副本。",
            {
                "routes": {
                    "type": "array",
                    "items": route,
                    "minItems": 1,
                    "maxItems": 8,
                },
                "retries": retries,
            },
            ["routes"],
        ),
    ]


def audit_result(p, args, r):
    """Verify target coverage and requested outcomes without trusting the run flag."""
    routes = args.get("routes", [args])
    check(
        r.get("revision") == p.rev
        and r.get("closed") is True
        and r.get("complete") is True,
        "试玩回执已失效或未完成。",
    )
    check(routes and len(routes) == len(r.get("runs", [])), "缺少路线回执。")
    summary = []
    requests = set()
    for route, run in zip(routes, r["runs"]):
        check(
            run
            and run[-1].get("verified") is True
            and route["steps"]
            and len(run[-1].get("steps", [])) == len(route["steps"]),
            "试玩步骤未全部通过。",
        )
        pid = run[-1]["steps"][0]["pid"]
        last_epoch = -1
        for goal, proof in zip(route["steps"], run[-1]["steps"]):
            check(
                type(pid) is int
                and pid > 0
                and proof["pid"] == pid
                and all(
                    proof[k] == goal[k]
                    for k in ("mapId", "eventId", "page", "action")
                    if k in goal
                ),
                "试玩回执的进程、事件或页码不符。",
            )
            check(
                proof["delta"] == proof["gold"] - proof["beforeGold"],
                "金币变化与回执不符。",
            )
            seq = selectors(goal)
            choices = proof["choices"]
            check(
                len(seq) == len(choices)
                or not seq
                and proof["inferred"]
                and bool(choices),
                "分支回执不完整。",
            )
            for i, choice in enumerate(choices):
                check(choice["epoch"] > last_epoch, "选项窗口回执已使用。")
                last_epoch = choice["epoch"]
                check(
                    choice["request"] and choice["request"] not in requests,
                    "选择请求回执已使用。",
                )
                requests.add(choice["request"])
                check(
                    choice["index"] == -2 or choice["branch"] == choice["index"] >= 0,
                    "选择回调编号不符。",
                )
                if seq:
                    v = seq[i]
                    check(
                        (
                            v == choice["index"]
                            if type(v) is int
                            else normalized(choice["label"]) == normalized(v)
                        ),
                        "实际选择与要求不符。",
                    )
            source = proof["source"]
            check(source["gold"] == proof["beforeGold"], "起始金币与现场不符。")
            plan = BranchPlan(p, goal, source, proof["page"])
            check(
                not plan.weak
                and proof["inferred"] == plan.derived
                and proof["choiceLines"] == plan.lines,
                "分支计划与实际回执不符。",
            )
            if plan.derived:
                check(
                    len(plan.seq) == len(choices)
                    and all(
                        (entry["index"] if entry["index"] == -2 else entry["label"])
                        == expected
                        for expected, entry in zip(plan.seq, choices)
                    ),
                    "实际分支与预期目标不符。",
                )
            want = plan.want
            facts = {(v["kind"], v["id"]): v for v in proof["checks"]}
            check(
                set(facts) == plan.predictions.keys() | want.keys()
                and all(facts[k]["expected"] == v for k, v in plan.predictions.items()),
                "缺少区分分支的实机状态或预测不一致。",
            )
            check(len(facts) == len(proof["checks"]), "重复的实机条件回执。")
            check(not proof["inferred"] or bool(want), "推演路线缺少目标条件。")
            if any(type(v) is int and v != -2 for v in seq):
                check(bool(want), "仅凭序号无法独立核对分支。")
            check(
                all(k in facts and facts[k]["expected"] == v for k, v in want.items()),
                "缺少目标条件回执。",
            )
            for (kind, i), fact in facts.items():
                actual_value = fact["actual"]
                if kind == "switch":
                    actual_value = i in proof["switches"]
                if kind == "self":
                    actual_value = i in proof["selfSwitches"]
                if kind == "item":
                    actual_value = proof["items"].get(str(i), 0)
                if kind == "variable":
                    actual_value = proof["variables"].get(str(i), 0)
                if kind in ("gold", "position"):
                    actual_value = proof[kind]
                check(
                    actual_value == fact["actual"] == fact["expected"],
                    "独立核对发现状态与验收条件不一致。",
                )
            brief = {
                k: proof[k]
                for k in ("mapId", "eventId", "page", "delta", "position", "gold")
            }
            brief["choices"] = [{k: v[k] for k in ("index", "label")} for v in choices]
            brief["checks"] = proof["checks"][:128]
            summary.append(brief)
    return summary
