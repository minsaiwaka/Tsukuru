"""Tool selection, task tracking and detection of unproductive model turns.

Selection and task updates adapted from LangChain's tool_selection.py and
todo.py (MIT, LangChain, Inc.). Loop detection adapted from OpenHands SDK's
stuck_detector.py (MIT, 2026 OpenHands contributors). See THIRD_PARTY_NOTICES.md.
"""

import json
import re
from itertools import zip_longest

from .semantics import SPEECH
from .store import check, sha

CORE = "project resolve_task ask_project inspect_map search_project select_tools recall_project set_goals write_todos verify audit read_skill".split()
FORGE = re.compile(
    r"(?<![a-z])(?:agent[-_ ]*)?sprite[-_ ]*forge(?![a-z])|行走图工坊|精灵工坊", re.I
)
FORGE_TOOLS = ("draft_forge_character", "sprite_report")
GROUPS = {
    "forge": "draft_forge_character sprite_report sprites draft_event inspect_cell",
    "route": "route_trials pathfind journey inspect_cell event_contact trace_quest map_layout review_layers",
    "event": "review_events explore_event simulate_events trace_quest references revise_event revise_page draft_event",
    "dialogue": "review_story revise_dialogue revise_event review_scene draft_scene draft_event experience_review",
    "transfer": "review_transfers review_events revise_event draft_link journey inspect_cell references",
    "map": "map_grid map_layout review_layers inspect_cell experience_review tileset_catalog draft_room draft_tiles revise_tile",
    "battle": "database battle_trials balance_report actor_stats growth_scenario draft_foe draft_encounter draft_actor draft_curve draft_learning",
    "quest": "draft_quest draft_battle_quest trace_quest explore_event references simulate_events draft_event",
    "assets": "sprites asset_catalog music_audit draft_pixel draft_character revise_costume revise_picture stage_portrait plugins draft_plugin draft_native_plugin revise_plugin stage_plugin_command",
    "live": "playtest_routes rgss_playtest live_quest live_start live_state live_input live_walk live_cues",
    "plan": "plan_production game_plan review_game knowledge rm_guide suggest_fact vault_search draft_document",
}
PATTERNS = {
    "forge": FORGE.pattern,
    "route": r"多少\s*(?:格|步)|几格|步数|最短路|最短距离|几个格子|多长的路|走几步|怎么走|怎么去|能到|到达|走到|通往|寻路|路径|路线|路程|多远|几步|怎么过去|走不|可达|动线|路途|脚程|route|path|reach|walk|get to|distance|steps?\b",
    "dialogue": SPEECH
    + r"|原话|原文|说的话|发言|说话|对白|台词|对话|说什么|说了|说[「“\"]|文本|剧情|dialog|speech|says?|lines?|text",
    "transfer": r"带我去|通到|通往哪|去向|通向|送去|送到|传到|传送|落在地图|目标图|指向|送人的地方|场所移动|转移玩家|落点|回程|出口|入口|去不了|门往|teleport|transfer|landing|exits?|door",
    "event": r"事件|奖励|重复|分支|选项|回访|开关|变量|金币|扣款|卡死|触发|再聊|再对话|npc|event|reward|repeat|switch|variable|branch|gold|choice",
    "map": r"地图|图块|图层|地形|区域|通行|构图|map|tile|layer|terrain",
    "quest": r"支线|任务[链线]|委托|剧情任务|交付任务|quest",
    "battle": r"战斗|敌人|敌方|怪物|胜率|职业|经验值|技能|成长|装备|经济|商店|battle|skill|enemy|econom|level|combat|win rate",
    "assets": r"素材|行走图|插件|立绘|音乐|图片|贴图|sprite|asset|image|plugin|music",
    "live": r"试玩|实机|playtest|live test",
    "plan": r"计划|企划|阶段|设计文档|制作流程|plan|milestone|roadmap",
}
READ_ONLY = re.compile(
    r"只(?:给我)?(?:说说|解释|想了解)|仅解释|不动手|别真|只打听|只咨询|保留现状|不实际(?:调整|修改)|咨询|只想知道|只要方法|只给方案|只讲|只提供|不执行|不操作|仅建议|仅讨论|不做修改|保持(?:工程|项目)不变|不用改|不需要改|不改动|不更改|不动工程|不改工程|不改图|不修改|不写入|不生成草稿|保持工程原样|仅询问|只(?:读|查|看|检查|分析|解释|给建议|做检查)|(?:不要|不许|先别|(?<!分)别|暂不|禁止|无需|勿|不做|不能).{0,8}(?:碰|动|改|写|编辑|新增|创建|生成草稿)|仅查看|只浏览|不允许修改|保持原样|保留原样|"
    r"\bonly (?:look|explain|show|read|check)|\bkeep (?:it|the project) as is|\bread[- ]only\b|\b(?:do not|don['’]t|never|without|no)\s+(?:\w+\s+){0,2}(?:edit|chang|writ|modif|draft|touch)|\b(?:inspect|check|analyse|analyze) only\b",
    re.I,
)


def intents(text):
    groups = [k for k, pattern in PATTERNS.items() if re.search(pattern, text, re.I)]
    if "forge" in groups and re.search(
        r"(?:不用|别用|别使用|禁止|关闭|无需|不要|别开|不使用|不需要|不启用|取消|跳过|skip|without|no\b|do not|don['’]t|disable).{0,12}(?:"
        + FORGE.pattern
        + ")",
        text,
        re.I,
    ):
        groups.remove("forge")
    return groups


def restricted(name):
    return name.startswith(("revise_", "draft_", "stage_")) or name in (
        "suggest_fact",
        "set_goals",
    )


def select_names(names, valid, limit=20):
    """Validate the model's list before applying its ordered, distinct budget."""
    chosen, invalid = [], []
    for name in names:
        if name not in valid:
            invalid.append(name)
        elif name not in chosen and len(chosen) < limit:
            chosen.append(name)
    if invalid:
        from .safety import ToolUnavailable

        raise ToolUnavailable("未知或未授权工具 " + ", ".join(invalid))
    return chosen


def shortlist(defs, job, reduced=False):
    # Required and explicitly selected tools don't consume the inferred budget.
    required = (job["assignment"] or {}).get("requires", [])
    fixed = set(CORE + required + job["selected"]) | {"stage_plan"}
    if re.search(
        r"插件|plugin|プラグイン|플러그인",
        job.get("activeText", job.get("text", "")),
        re.I,
    ):
        fixed.update(
            (
                "plugins",
                "draft_native_plugin",
                "draft_plugin",
                "revise_plugin",
                "stage_plugin_command",
            )
        )
    if re.search(
        r"菜单|标题画面|对话框|主界面|按钮|功能键|热区|界面设计|menu|game UI|title screen|메뉴|제목 화면|대화창|버튼",
        job.get("activeText", job.get("text", "")),
        re.I,
    ):
        fixed.update(("inspect_game_ui", "draft_game_ui"))
    if re.search(
        r"图层|堆叠|立绘|素材|叠图|图像|配图|picture|layer|asset|이미지",
        job.get("activeText", job.get("text", "")),
        re.I,
    ):
        fixed.add("inspect_art")
    fixed.update(r["tool"] for r in job.get("work", []))
    if job.get("understanding", {}).get("quest"):
        fixed.add("draft_quest")
    if job.get("readOnly"):
        defs = {k: v for k, v in defs.items() if not restricted(k)}
    groups = job.get("understanding", {}).get("intents", [])
    if not groups:
        groups = ["event", "dialogue", "route", "plan"]
    # Interleave domains. A long group must not crowd out a later request.
    pools = [
        [n for n in GROUPS[k].split() if n in defs and n not in fixed] for k in groups
    ]
    preferred = [n for rank in zip_longest(*pools) for n in rank if n]
    selected = select_names(preferred, defs, 4 if reduced else 24)
    return [d for k, d in defs.items() if k in selected or k in fixed]


def write_todos(job, todo):
    check(not job.get("parallelTodos"), "同轮只能提交一份完整的任务清单。")
    names = [t["content"].strip() for t in todo]
    check(all(names) and len(names) == len(set(names)), "任务名称为空或重复。")
    check(
        sum(t["status"] == "in_progress" for t in todo) <= 1, "一次只推进一个子任务。"
    )
    job["todos"] = [
        dict(content=name, status=t["status"]) for name, t in zip(names, todo)
    ]
    return dict(todos=job["todos"])


def loop_kind(pairs):
    """Compare action AND observation, across distinct model replies."""
    for period, size, kind in ((1, 3, "repeat"), (2, 6, "alternating")):
        tail = pairs[-size:]
        if len(tail) < size or len({p["reply"] for p in tail}) < 3:
            continue
        if all(
            tail[i]["action"] == tail[i + period]["action"]
            and tail[i]["result"] == tail[i + period]["result"]
            for i in range(size - period)
        ):
            return kind
    return None


def observe(job, name, args, result):
    def fingerprint(value):
        return sha(json.dumps(value, ensure_ascii=False, sort_keys=True))

    pairs = job.setdefault("recentCalls", [])
    pairs.append(
        dict(
            reply=job.get("reply", 0),
            action=fingerprint([name, args]),
            result=fingerprint(result),
        )
    )
    del pairs[:-10]
    kind = loop_kind(pairs)
    if not kind or job.get("pending"):
        return
    # Give the agent one correction before closing a stalled turn. Never re-run
    # a tool to detect a loop, and never leave a tool_call without its reply.
    job["loopWarnings"] = job.get("loopWarnings", 0) + 1
    pairs.clear()
    if job["loopWarnings"] == 1:
        job["messages"].append(
            dict(
                role="user",
                content=(
                    f"重复调用 {name} 没有新结果。请改用其他工具或参数，结合已有记录回答。缺少关键信息时请直接询问。"
                ),
            )
        )
    else:
        reason = f"{name} 多次返回相同结果，任务已停止。请补充目标或调整条件。"
        job["issues"] = [reason]
        job["answer"] = reason
    return kind
