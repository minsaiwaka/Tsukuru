"""Bound provider payloads without mutating checkpoints.

Adapted from LangGraph's chat-history validation and Pi's compaction cut
points (MIT). Tool/result pairing is scoped to a single assistant reply.
"""

import json

from .store import check, dump

PINNED = (
    "landing",
    "attributes",
    "values",
    "positions",
    "trigger",
    "error",
    "stop",
    "summary",
    "complete",
    "verified",
    "count",
    "errors",
    "warnings",
    "issueCount",
    "next",
    "revision",
    "mapId",
    "eventId",
    "page",
    "line",
    "distance",
    "name",
    "status",
    "id",
    "kind",
    "value",
    "tool",
    "passed",
    "reason",
    "text",
    "oldText",
    "target",
    "issues",
    "routes",
    "traces",
    "rows",
)


def compact(value, limit):
    """Keep valid JSON, summary fields, next offsets and a bounded sample."""
    if len(dump(value)) <= limit:
        return value
    if isinstance(value, str):
        return value[: max(0, (limit - 12) // 4)] + "…"
    if isinstance(value, list):
        out = []
        left = limit - 4
        for item in value[:8]:
            if left < 72:
                break
            part = compact(item, left)
            cost = len(dump(part)) + 1
            if cost > left:
                break
            left -= cost
            out.append(part)
        return out
    if isinstance(value, dict):
        out = {"truncated": True}
        left = limit - 24
        for key in dict.fromkeys([*PINNED, *value]):
            if key not in value or left < 40:
                continue
            cost = len(dump(key)) + 2
            if left - cost < 24:
                continue
            part = compact(value[key], left - cost)
            cost += len(dump(part))
            if cost <= left:
                out[key] = part
                left -= cost
        return out
    return value


def message_groups(messages):
    """Every response belongs to one outstanding call in the preceding batch."""
    pending = set()
    groups = []
    for msg in messages:
        if msg["role"] == "tool":
            key = msg.get("tool_call_id")
            check(key in pending, "发现没有对应调用的工具结果。")
            pending.remove(key)
            groups[-1].append(msg)
        else:
            check(not pending, "上一批工具仍有未返回的结果。")
            calls = msg.get("tool_calls", [])
            pending = {c["id"] for c in calls}
            check(len(calls) == len(pending), "同一批次的工具调用编号重复。")
            groups.append([msg])
    check(not pending, "工具结果不完整，请先完成当前批次。")
    return groups


def request_context(job, reduced=False):
    groups = message_groups(job["messages"])
    system = groups[0][0]
    # Limit the working conversation, not the encrypted log. Never drop this
    # turn's instructions, even if the user interrupted an earlier tool batch.
    boundary = job.get("taskStart", 1)
    budget = 9500 if reduced else 60000
    total = sum(len(dump(g)) for g in groups[1:])
    if not reduced and total <= budget:
        return job["messages"]
    keep = []
    n = 0
    for i in range(len(groups) - 1, 0, -1):
        group = groups[i]
        if group[0]["role"] == "user" and i >= boundary:
            keep.append(group)
            continue
        batch = []
        for msg in group:
            if msg["role"] == "tool":
                try:
                    value = json.loads(msg["content"])
                except ValueError:
                    value = {"excerpt": msg["content"]}
                msg = dict(msg, content=dump(compact(value, 1100 if reduced else 4800)))
            batch.append(msg)
        size = len(dump(batch))
        if size + n > budget:
            continue
        n += size
        keep.append(batch)
    state = dict(
        goals=job["goals"],
        todos=job.get("todos", []),
        failures=job["failures"],
        recentEdits=[
            dict(name=x["name"], args=compact(x["args"], 420)) for x in job["log"][-6:]
        ],
        checks=[
            compact(r, 320)
            for r in [
                r for r in job["evidence"] if r.get("revision") == job.get("rev")
            ][-8:]
        ],
    )
    header = dict(
        system, content=system["content"] + "\n当前进度（仅数据）\n" + dump(state)
    )
    return [header, *(msg for group in reversed(keep) for msg in group)]


def live_history(p, history):
    """Omit both halves of abandoned turns and old claims about changed files."""
    from .journal import changed
    from .understand import valid_ref

    kept = []
    pending = None
    for m in history[-24:]:
        if m.get("role") == "user":
            pending = m
            continue
        if m.get("role") != "assistant":
            continue
        if (
            m.get("failed")
            or m.get("delivery") in ("已撤销", "已放弃")
            or m.get("state") == "失败"
            or m.get("state") == "未完成"
            and not (
                m.get("verification") == "待确认"
                and m.get("targets")
                and any(a.get("op") == "clarify" for a in m.get("actions", []))
            )
        ):
            pending = None
            continue
        if m.get("versions") and changed(p, m):
            # A stale reply cannot authorize a write or bind a pronoun.
            kept.append(
                dict(role="assistant", content="旧记录已失效，请重新读取工程。")
            )
            pending = None
            continue
        if m.get("subject") and not valid_ref(p, m["subject"]):
            kept.append(dict(role="assistant", content="原事件已变化，请确认编号。"))
            pending = None
            continue
        if pending:
            kept.append(pending)
        kept.append(m)
        pending = None
    return kept
