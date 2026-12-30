"""Render narrow factual answers from current tool receipts, without embellishment."""

import re

from .contracts import PARAMS, STAT, STAT_KEYS
from .semantics import reference_ids, words
from .understand import dialogue_blocks

FACING = {2: "下", 4: "左", 6: "右", 8: "上"}
TRIGGERS = ("确定键", "玩家接触", "事件接触", "自动执行", "并行处理")
METHOD = re.compile(
    r"方法|操作步骤|怎么(?:样)?(?:改|调|设|修)|如何|怎样|how (?:can i|do i|to)\b", re.I
)
EXTRA = re.compile(
    r"假设|假如|如果|原因|为什么|为何|(?<!不)绕路|(?<!不)绕行|几条|备选|替代|分别走|对比|策略|差多少|相差|差距|差值|绝对差|总和|之和|合计|平均|多少倍|比率|占比|百分|"
    r"说明理由|推测|剧情|评价|润色|翻译|建议|技能|掉落|脚本|插件|全工程检查|奖励|分支|"
    r"表格|格式|json|只给数字|逐条列出|引用位置|引用在哪|哪里用|每一处|why|explain|compare",
    re.I,
)


def transfer_howto(en=False):
    if en:
        return (
            "Open the event page, edit Transfer Player, select a destination map and "
            "a passable tile, then check the return path in a draft. No changes made."
        )
    return (
        "在事件页打开「场所移动」，选择目标地图和可通行的落点，核对朝向与淡入淡出。"
        "先在草稿中检查往返路线。当前工程未改动。"
    )


def transfer_lines(p, event, points, method):
    lines = []
    for hit in points:
        page = hit.get("page")
        if not page or not 1 <= page <= len(event["pages"]):
            return
        source = event["pages"][page - 1]
        trigger = source.get("trigger")
        label = (
            TRIGGERS[trigger]
            if type(trigger) is int and 0 <= trigger < len(TRIGGERS)
            else "未知"
        )
        title = f"{event['name']} · P{page} L{hit['line']} · 触发方式为{label}"
        point = hit.get("target")
        if not point or len(point) != 3:
            lines.append(title + "。传送目标待确认。")
            continue
        mid, x, y = point
        if hit["status"] == "missing_map":
            value = (
                f"目标地图 M{mid} 不存在，传送落点 ({x}, {y}) 的范围和通行性无法核实。"
            )
        elif hit["status"] == "clear":
            value = f"目标地图 M{mid} 存在，传送落点 ({x}, {y}) 通过静态检查。"
        else:
            value = f"目标地图 M{mid} 存在，传送落点 ({x}, {y}) 未通过静态检查。"
        lines.append(title + "。\n" + value)
    if not lines:
        return
    if method:
        lines.append(transfer_howto())
    return lines


def route_line(p, event, record):
    distance = record.get("distance")
    if distance is None or not record.get("positions"):
        if record.get("stop"):
            return record["stop"] + "。按当前事件页静态计算。"
        return
    dest = record["positions"][0]
    facing = FACING.get(dest.get("d"))
    point = f"M{dest['mapId']} ({dest['x']}, {dest['y']})"
    line = f"{event['name']} · 从出生点最短 {distance} 步，交互站位 {point}"
    line += f"，面朝{facing}。" if facing else "，朝向未知。"
    if record.get("singleMap") and record.get("moves"):
        moves = record["moves"][0]
        if len(moves) == distance and moves and all(d in FACING for d in moves):
            line += "\n" + " → ".join(FACING[d] for d in moves)
    pg = event["pages"]
    if (
        record.get("conditionalEvents")
        or len(pg) > 1
        or any(
            any(v for k, v in page.get("conditions", {}).items() if k.endswith("Valid"))
            for page in pg
        )
    ):
        line += "\n按当前事件页静态计算，条件变化后需重新核对。"
    return line


def shadow_report(p, job):
    """Render a tile-mask lookup only from matching, current receipts."""
    query = words(job.get("activeText", job["text"]))
    if (
        not job.get("readOnly")
        or job.get("assignment")
        or job.get("failures")
        or not re.search("阴影", query)
        or not re.search("象限|哪.*角|阴影位|掩码|哪一块|对角|四角", query)
        or EXTRA.search(query)
        or re.search(
            "来源|投影|光源|怎么|如何|渲染|实际画面|图层|通行|占比|覆盖|遮挡|区域|整张|全图|分析|为什么|颜色|星标|事件",
            re.sub(
                r"(哪(?:些|几)?个?角)(?:被(?:阴影)?覆盖|有覆盖)|覆盖了?(?=的象限|哪(?:些|几)?个?角|哪(?:些|几)?阴影)",
                r"\1",
                query,
            ),
        )
    ):
        return
    work = job.get("work", [])
    if not work or any(
        row["tool"] not in {"inspect_cell", "review_layers"} for row in work
    ):
        return
    cells = [row for row in work if row["tool"] == "inspect_cell"]
    if not cells or any(
        row["args"]["mapId"] not in {c["args"]["mapId"] for c in cells} for row in work
    ):
        return
    labels = dict(TL="左上", TR="右上", BL="左下", BR="右下")
    lines = []
    for row in cells:
        a = row["args"]
        receipt = next(
            (
                r
                for r in reversed(job["evidence"])
                if r["revision"] == p.rev
                and r["tool"] == "inspect_cell"
                and r["args"] == a
            ),
            None,
        )
        if not receipt or receipt.get("error"):
            return
        fact = receipt.get("fact", {})
        quarters = fact.get("quarters")
        if (
            quarters is None
            or not isinstance(fact.get("shadow"), int)
            or any(k not in labels for k in quarters)
        ):
            return
        desc = "、".join(labels[k] for k in quarters) or "无阴影"
        lines.append(
            f"M{a['mapId']} ({a['x']}, {a['y']}) · 阴影掩码 {fact['shadow']} · {desc}"
        )
    return "\n".join(lines)


def read_report(p, job):
    """A report is all-or-nothing. Never turn a missing read into a successful answer."""
    work = job.get("work", [])
    kinds = {row["tool"] for row in work}
    allowed = {"inspect_map", "route_trials", "references", "database"}
    if (
        not work
        or kinds - allowed
        or kinds == {"database"}
        or job.get("assignment")
        or not job.get("readOnly")
        or job.get("failures")
        or job.get("issues")
    ):
        return
    query = words(job.get("activeText", job["text"]))
    method = bool(METHOD.search(query))
    if re.search("事件编号|在哪一|哪一格|原本坐标|触发条件|详细步骤|为什么", query):
        return
    # A question about taking an existing exit is answered from its
    # actual command. A hypothetical edit still needs an explanation.
    simple_destination = (
        all(row.get("transfer") for row in work)
        and re.search(r"目的地|去哪|通向|通到|到哪|目标地图|去向|落点|传送", query)
        and not re.search(
            r"改变|修改|换|改成|设为|新建|移到|挪|修好|修复|[()]\s*\d|变量|开关|条件|假设|举例|比较|步骤|路线|分支|为什么|原因|建议|路径|如果.{0,16}(?:改|调|设|移)",
            query,
        )
    )
    if simple_destination:
        query = re.sub(r"如果|假如", "", query)
    if EXTRA.search(query) or (method and not any(row.get("transfer") for row in work)):
        return
    if (
        re.search(
            r"修改|编辑|改成|修复|目标改|重设|改为|调整|更换",
            words(job.get("understanding", {}).get("positiveText", query)),
        )
        and not method
    ):
        return
    if "route_trials" in kinds and not re.search(
        "怎么走|路线|几步|几格|多少[格步]|步数|距离|站位|朝向|面向|面朝|走法|多远|steps?",
        query,
    ):
        return
    refs = set(reference_ids(query))
    measured = {
        (s["args"]["kind"], s["args"]["id"]) for s in work if s["tool"] == "references"
    }
    if refs - measured or (STAT.search(query) and "database" not in kinds):
        return
    if re.search("几步|步数|多少格|最短|站位", query) and "route_trials" not in kinds:
        return
    if re.search("对白|原文|台词|说什么|说了啥", query) and not any(
        r["tool"] == "inspect_map" and not r.get("transfer") for r in work
    ):
        return

    lines = []
    for row in work:
        name, a = row["tool"], row["args"]
        evidence = next(
            (
                r
                for r in reversed(job["evidence"])
                if r["revision"] == p.rev
                and r["tool"] == name
                and all(r.get("args", {}).get(k) == v for k, v in a.items())
            ),
            None,
        )
        if not evidence or evidence.get("error"):
            return
        fact = evidence.get("fact", {})
        if (
            name == "references"
            and "count" in fact
            and a["kind"] in ("switch", "variable")
        ):
            label = "开关" if a["kind"] == "switch" else "变量"
            lines.append(f"{label} {a['id']} · 静态引用 {fact['count']} 处。")
        elif name == "database" and a.get("table") == "Enemies":
            keys = list(
                dict.fromkeys(
                    STAT_KEYS[PARAMS[m[1].lower()]] for m in STAT.finditer(query)
                )
            )
            foe = next(
                (f for f in fact.get("attributes", []) if f["id"] == a.get("id")), None
            )
            if not keys or not foe or any(k not in foe["values"] for k in keys):
                return
            lines.append(
                f"敌人 {foe['id']} · {foe['name']} · "
                + " · ".join(f"{k} {foe['values'][k]}" for k in keys)
            )
        elif name in ("inspect_map", "route_trials") and a.get("eventId"):
            event = p.event(a["mapId"], a["eventId"])
            if name == "route_trials":
                line = route_line(p, event, fact)
                if not line:
                    return
                lines.append(line)
            elif row.get("transfer"):
                report = transfer_lines(p, event, fact.get("landings", []), method)
                if not report:
                    return
                lines.extend(report)
            else:
                blocks = list(dialogue_blocks(event))
                want_line = re.search(
                    "对话|台词|说|原文|对白|原话|原句|首句|第一句|逐字|抄录|抄出来",
                    query,
                )
                location = ""
                if re.search("地图名|哪张图|坐标|格子|位置|定位|在哪", query):
                    title = p.map(a["mapId"]).get("displayName", "")
                    location = f" · {title} ({event['x']}, {event['y']})"
                if want_line and len(blocks) == 1:
                    location += f" · 「{blocks[0]['text']}」"
                elif (
                    want_line
                    or not location
                    or not re.fullmatch(
                        r"[^？?，,。；;]{0,32}(?:位置|坐标)[？?。]*(?:[，,]列出横纵坐标[。]?)?",
                        query,
                    )
                ):
                    return
                lines.append(
                    f"{event['name']} · M{a['mapId']} E{a['eventId']}{location}"
                )
        else:
            return
    return "\n".join(dict.fromkeys(lines))


def condition_report(p, job):
    """Describe an unchanged branch only from a current, verified observation."""
    from .contracts import COMPARISONS

    rule = job["understanding"]["condition"]
    if rule.get("apply"):
        return
    key, attribute = rule["id"], rule["field"]
    for receipt in reversed(job.get("evidence", [])):
        if (
            receipt["revision"] != p.rev
            or receipt.get("error")
            or receipt["tool"] != "database"
        ):
            continue
        for row in receipt.get("fact", {}).get("attributes", []):
            if row["id"] != key:
                continue
            value = row["values"].get(attribute)
            if value != rule["current"]:
                return
            cond = rule["operator"]
            threshold = rule["threshold"]
            if COMPARISONS[cond](value, threshold):
                if value != rule["target"]:
                    return
                reason = "已是目标值"
            else:
                reason = f"不满足「{cond} {threshold}」"
            return f"敌人 {key} · {attribute} {value}，{reason}，保持原值。"


def recall_report(job):
    """Render exact, confirmed user values without inventing project facts."""
    if (
        not job.get("sessionFacts")
        or job.get("steered")
        or job.get("work")
        or job.get("assignment")
    ):
        return
    q = job["text"]
    if not re.search(
        r"只(?:报|列|要|写)|仅(?:报|列)|叫什么|最终确定|定下的|是什么|分别是", q
    ) or re.search(
        r"为什么|改过|来源|哪轮|由来|比较|解释|区别|第几|分析|版本|顺序|表格|英文|查工程|冲突|还有谁|哪些|是否|有没有|原先",
        q,
    ):
        return
    entries = sorted(
        job["sessionFacts"], key=lambda v: v.get("questionOffset", q.find(v["key"]))
    )
    # Do not suppress a second unknown question, or infer a value from a key substring.
    if len(entries) != 1 + len(re.findall(r"及|、|还有|和|与|并且", q)):
        return
    # Only override generated values for a direct lookup of all named
    # decisions. Never treat a partial match or an unrelated ask as complete.
    if not all(
        v["value"] in (job["messages"][-1].get("content") or "") for v in entries
    ):
        rest = q
        for v in entries:
            rest = rest.replace(v["key"], "")
        if not re.fullmatch(
            r"(?:我|上次|只|按|最后|确认|决定|确定|约定|过|的|定稿|定下|回忆|最新|最终|与|和|、|以及|分别|是什么|请|报|出|只要|结果|值|设定|不要|带|备选|拍板|看|说|[?？,，。 ])+",
            rest,
        ):
            return
    return "\n".join(f"{v['key']} · {v['value']}" for v in entries)
