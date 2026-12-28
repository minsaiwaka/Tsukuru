"""Read-only design references shared by the project library and knowledge tool."""

from .art_direction import TOPICS

# A reference link stays in this collection, even if a project has a note
# of the same name. No guide is added to user memory or embedding requests.
VISUAL = {
    "depth": (
        "2.5D 与等距投影",
        "2.5D and isometric projection",
        "layers scroll turntable",
    ),
    "scroll": ("分层视差与镜头", "Parallax and camera", "depth layers"),
    "layers": ("前景遮挡与通行", "Occlusion and passage", "scene depth light"),
    "light": ("接触影与投影", "Contact and cast shadows", "layers relief"),
    "relief": ("法线贴图与高光", "Normals and highlights", "light surface"),
    "turntable": ("多方向预渲染", "Directional renders", "depth walk motion"),
    "walk": ("步态与脚底定位", "Gait and foot contact", "motion turntable"),
    "motion": ("关键帧与动作衔接", "Posing and transitions", "walk effects"),
    "effects": ("特效与命中反馈", "VFX and hit response", "motion light"),
    "scene": ("场景构图与动线", "Scene composition", "terrain layers place"),
    "terrain": ("图块接缝与过渡", "Tile seams and transitions", "scene scroll"),
    "portrait": ("角色与立绘", "Character portraits", "actor surface"),
    "surface": ("材质与色彩", "Materials and colour", "light relief"),
    "ui": ("界面可读性", "Interface readability", "scene effects"),
}
WORLD = {
    "place": (
        "地点与交通",
        "Places and travel",
        "faction scene timeline",
        "先记地点靠什么维持、谁能进入、物资从哪里来。再画出常走路线、禁行条件和绕路代价。\n例：潮汐退去才开放盐道。涨潮时商人改乘渡船，过河时间和盐价一起变化。\n复核两个方向的出口、返程条件和剧情封路后的替代路线。",
        "Record livelihoods, access, imports, detours and their costs. A tidal road closes at high water. Merchants then need a ferry and salt prices rise. Check both exits and the return journey after a closure.",
    ),
    "actor": (
        "人物动机与关系",
        "Motives and relationships",
        "faction branch portrait",
        "分别记录人物想要的结果、底线、掌握的线索和误信的消息。给关系标方向。欠债的人与债主知道的事可能不同。\n例：守门人想保住职位，也想救出妹妹。主角出示调令和出示药方时，他会冒不同的风险。\n回访时核对每人从哪一幕得知消息。",
        "Record goals, limits, evidence and false beliefs. A guard wants to keep a job and save a sibling. A warrant and a prescription create different risks. Check when each speaker could have learned each fact.",
    ),
    "faction": (
        "阵营、资源与冲突",
        "Factions and resources",
        "actor place rule",
        "为每个阵营列出控制的资源、依赖的外部供给、能接受的交换和不可退让的条件。\n例：矿镇有燃料，河港控制运输。封航后可走陆路、谈判或偷运。分别记下受益者和损失方。\n检查任务奖励与当地稀缺物资是否冲突。",
        "List resources, dependencies, concessions and hard limits. A mine supplies fuel and a port controls shipping. After a blockade, track who benefits from negotiation, smuggling or a detour. Check rewards against local scarcity.",
    ),
    "timeline": (
        "年代、因果与知情顺序",
        "Chronology and causality",
        "actor rule branch",
        "为一件事分开记发生时间、被发现时间和对外公布时间。补上路程与消息传播所需时间。\n例：灯塔昨夜熄灭，船队天亮才发现，内城中午才收到信。\n倒叙可改变玩家看到的顺序。角色发言仍受当时的知情范围约束。",
        "Separate occurrence, discovery and announcement. Allow time for travel and news. A beacon went dark overnight, ships noticed at dawn and the city learned at noon. Keep dialogue consistent when scenes appear out of order.",
    ),
    "rule": (
        "世界规则与例外",
        "World rules and exceptions",
        "timeline faction",
        "记录规则的触发条件、代价、有效范围、例外和可观察的后果。\n例：借火术只转移热量。灯亮时杯水结冰，封闭房间里的热量仍需交代去向。\n试着让商人、普通居民和对手使用同一规则，检查是否会绕过稀缺资源或剧情阻碍。",
        "Record trigger, cost, scope, exceptions and visible consequences. A heat-transfer spell lights a lamp and freezes a cup. Apply the same rule to merchants, residents and rivals and look for shortcuts around scarce resources.",
    ),
    "branch": (
        "支线分支与回访",
        "Quest branches and revisits",
        "actor place timeline",
        "按地点列前置条件、触发、状态变化和下一次对话。每个结局分别记录奖励和领取标记，零奖励也要结束流程。\n从未接任务、跳过中间人、先到终点、读档和重复交谈五种入口复走。\n检查封路后能否返回，以及尚未到场的人物会不会提前透露结局。",
        "For each location, list preconditions, triggers, state changes and next dialogue. Track redemption separately from reward amount. Test early arrival, skipped contacts, reloads and repeated visits. Check return routes and premature spoilers.",
    ),
}


def cards(english=False):
    entries = {**WORLD, **VISUAL}
    i = int(english)
    for key, fields in entries.items():
        title = fields[i]
        body = TOPICS[key][i + 1] if key in VISUAL else fields[3 + i]
        links = "　·　".join(
            "[[" + entries[dest][i] + "]]" for dest in fields[2].split()
        )
        tag = (
            ("#Art" if english else "#美术")
            if key in VISUAL
            else ("#Worldbuilding" if english else "#世界观")
        )
        yield key, title, f"{tag}\n\n{body}\n\n{links}"


def references():
    for english in (False, True):
        for key, title, body in cards(english):
            lang = "en" if english else "zh"
            yield f"design/{lang}/{key}", title + "\n" + body
