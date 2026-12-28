"""Ground visual requests in project evidence. Never grant edit permissions."""

import re

from .semantics import POINT, words

# Retrieval cues, production guidance and an inspection path share one topic.
# Numeric observations are separated from judgements that need a rendered view.
TOPICS = {
    "depth": (
        "2.5d 2d仿3d 伪3d 仿3d 假3d 2d转3d 纸片人 斜45度 斜俯视 等距投影 高低差 轴测 isometric axonometric pseudo-3d diorama",
        "先画地面网格和人物脚点，再给墙、台阶、桥面标高度。菱形格宽 W、高 H 时，格坐标 (i,j) 的屏幕偏移为 ((i−j)W/2, (i+j)H/2−高度像素)。2∶1 是常见像素近似。区分地面深度与离地高度，跳起时按脚下投影排序。桥上、桥下需分层通行和遮挡。MV/MZ 的矩形通行网格不会随贴图自动旋转。",
        "Separate ground depth from elevation. Project a diamond grid at ((i−j)W/2, (i+j)H/2−height). Sort by the ground anchor during jumps. Split bridge decks and underpasses. MV/MZ collision stays on its rectangular grid.",
    ),
    "scroll": (
        "视差 分层滚动 背景滚动 远景滑动 镜头移动 无限卷轴 跟镜 滚屏 错层 parallax scrolling scroll",
        "以相机位移为基准。镜头右移 96 px，远景按 0.25 倍左移 24 px，碰撞地面与物件底座按 1 倍左移 96 px，近景可按 1.25 倍左移 120 px。只对最终屏幕位置取整，勿逐帧舍弃小数。检查反向慢移、边界露白、平铺接缝和缩放。多速滚动需确认工程支持。",
        "For a 96 px pan right, shift distant art 24 px left, grounded geometry 96 px and optional foreground 120 px. Use absolute offsets, round only at display, then test reversal, wrap seams, zoom and camera limits. Check engine support.",
    ),
    "relief": (
        "法线 法向图 凹凸 高光贴图 逐像素光照 动态光照 材质光照 浮雕 normalmap normals specular bump",
        "底色保留材质固有色。用一盏移动点光从四边扫过，检验法线的绿色通道方向和接缝。高光强度按材质分区。遮光轮廓负责投影，法线只改变受光。先核实渲染插件支持，无动态光照时改用分档高光和独立接触影。",
        "Keep albedo unlit. Sweep a point light from four sides to check normal Y orientation and seams. Mask specular by material. Normals change shading, occluders cast shadows. Without shader support, use painted highlights and separate contact shadows.",
    ),
    "turntable": (
        "八方向 多方向 转面 预渲染 序列帧 纸片旋转 假旋转 八向 billboard prerender turntable",
        "固定正交相机、缩放与地面支点，在相同动作相位采样各方向。按全方向最大轮廓统一裁框，绘制转角遮住的背面。方向切换保持步态相位，检查武器左右手、切换临界角和脚影。额外方向需有对应播放逻辑。",
        "Lock orthographic scale, ground pivot and gait phase across views. Crop all directions to common bounds. Draw hidden surfaces, preserve handedness, check angle thresholds and foot shadows. Extra directions need playback support.",
    ),
    "layers": (
        "图层 分层 遮挡 树冠 屋檐 前景 后景 远景 穿帮 叠图 视差 遮住 挡住 层级 layer parallax occlusion レイヤー 레이어",
        "先分远景、可走地面、物件根部、遮挡前景、天气与界面。树干落脚格管碰撞，树冠单独验角色从前后经过。图块层号、星标、事件优先级与通行分别核对，别靠挪碰撞修遮挡。",
        "Separate distant scenery, walkable ground, object bases, overhead foliage, weather and UI. Check star flags, event priority and passage separately. Test walking in front and behind.",
    ),
    "light": (
        "光影 灯光 主光 背光 投影 阴影 阴暗 环境光 光源 烘焙 发黑 补光 逆光 明暗 受光 光照 shadow lighting shadows 陰影 그림자",
        "按光源位置与高度定投影方向和长度。脚底、墙脚接触阴影最紧，离地越高偏移越远。分开看贴图烘焙、阴影笔、事件和叠加光，逐层关掉排查二次压暗。保留暗部色相与可走边界。",
        "Use light position and height for cast direction and length. Keep contact shadows tight. Isolate baked shading, shadow pen, event and light overlays to find double darkening. Keep walkable edges readable.",
    ),
    "scene": (
        "场景 背景 构图 透视 建筑 镜头 雨夜 夜景 村庄 室内 空间感 看不清 等距 environment background perspective composition 背景美術 배경",
        "先用两档明度缩图找入口、主角和任务焦点。统一投影方式、地平线与门窗比例，远处降低对比和细节密度。夜景留出角色轮廓，沿玩家路线逐屏检查交互点、出口和镜头边界。",
        "Block a two-value thumbnail around the player, objective and exit. Match projection, horizon and door scale. Reduce distant contrast and detail. Check silhouette and interaction points along the camera path.",
    ),
    "terrain": (
        "自动图块 地砖 图块接缝 拼缝 平铺 接缝 过渡块 地表 地形拼接 autotile seam tileset タイル 타일",
        "先画可重复的中块，再补外边、内角、外角和孤岛。按图块组检查四分块组合、岸线转角、动画水面与循环边界。铺一片再看重复纹理，最后复核窄路双向通行。",
        "Test the repeatable centre, edges, concave and convex corners and isolated tiles. Check quarter-tile joins, animated water, shoreline seams, large repeats and passage in both directions.",
    ),
    "walk": (
        "走路 步态 行走图 走动 跑步 动作连贯 滑步 滑脚 脚底 步幅 落脚 脚滑 抖动 帧间 走帧 走路图 帧动画 walk cycle sprite sheet walkcycle gait foot sliding 歩行 걷기",
        "按播放顺序对照接触、重心经过与下一次接触。支撑脚在世界坐标锁地，步幅要匹配移动速度；允许躯干起伏，检查肩胯反摆、装备延迟、换向与末帧回环。边界框只能提示漂移，不能证明滑步。",
        "Review contacts, weight transfer and the loop seam in playback order. Match stride to world travel, keep the planted foot fixed, allow torso bob and check opposing shoulders, gear lag and direction changes. Bounds alone cannot prove foot sliding.",
    ),
    "motion": (
        "动作 连贯性 帧率 关键帧 僵硬 卡顿 转身 起手 收招 挥刀 攻击动画 打击感 连招 逐帧 跳帧 过渡帧 待机 animation keyframe motion timing posing アニメーション 애니메이션",
        "先验关键姿势的剪影与重心，再按预备、发力、接触、缓冲、回稳安排时间。用洋葱皮核对关节弧线、帧间距和武器轨迹，命中帧对齐判定与特效。按游戏速度复看起停、打断和循环，不要均匀补帧。",
        "Check key silhouettes and balance before timing anticipation, force, impact, follow-through and recovery. Onion-skin joint arcs, spacing and weapon tips. Align contact with damage and VFX, then test interrupts and loops at game speed.",
    ),
    "effects": (
        "特效 视效 粒子 法术 刀光 拖尾 闪光 爆炸 火焰 雨夜 光晕 命中帧 打击感 预警 vfx particle trails エフェクト 이펙트",
        "按玩法危险程度安排视觉强弱。先让预警轮廓贴合判定区，命中时短促聚焦亮度，余波用形状、碎屑和透明度衰减。检查前后景遮挡、叠加过曝、快速闪烁及多人同屏时的可读性。",
        "Set contrast by gameplay importance. Match telegraphs to hit areas, concentrate light at impact, then taper shapes, debris and alpha. Test occlusion, additive clipping, flashing and readability in crowds.",
    ),
    "portrait": (
        "立绘 表情 头像 脸图 差分 口型 换装 五官 人设 portrait expression faceset 表情差分 초상화",
        "沿用基准脸的头身、视角、瞳距和光向。眉眼、眼睑、口型、发束及道具分层，表情联动面颊与下颌。叠回原姿势检查眼线、衣领、裁切安全区和透明边。",
        "Lock likeness, pose and lighting. Separate brows, lids, mouth, hair and props. Coordinate cheeks and jaw. Overlay on the base to inspect eye line, collar, safe crop and alpha edges.",
    ),
    "surface": (
        "像素画 像素风 贴图 材质 美术 画风 色板 质感 调色 轮廓 pixel art texture palette material ドット絵 픽셀",
        "先比对工程同类素材的画幅、线宽、色阶、视角和光向。用大色块分出轮廓与材质，金属强调窄高光，布料按受力走褶，木纹沿结构。像素画在原尺寸检查色簇、孤点、杂边与整数缩放。",
        "Match project scale, stroke, palette, perspective and light. Group values and distinguish narrow metal highlights, tension folds and structural grain. Check pixel clusters, stray pixels and edge halos at native and integer scale.",
    ),
    "ui": (
        "图标 窗口皮肤 血条 界面设计 对比度 hud icon windowskin contrast アイコン 아이콘",
        "在实际显示大小和最亮、最暗底图上检查边缘与字形。区分可用、禁用、选中和告警，形状和明度也要传递状态。复核九宫格拉伸、文本内边距和长译文。",
        "Test at display size against bright and dark backgrounds. Encode active, disabled, selected and warning states in shape and value as well as hue. Check nine-slice stretching, padding and long translations.",
    ),
}


def topics(text):
    q = words(text)
    q = re.sub(r"normal maps?", "normalmap", q)
    ranks = {}
    for name, (keys, *_) in TOPICS.items():
        matches = [
            k
            for k in keys.split()
            if (
                re.search(r"(?<![a-z0-9])" + re.escape(k) + r"s?(?![a-z0-9])", q)
                if k.isascii()
                else k in q
            )
        ]
        if matches:
            ranks[name] = sum(len(k) for k in matches)
    return sorted(ranks, key=ranks.get, reverse=True)[:4]


SCENE = {"layers", "light", "terrain", "scene", "depth", "scroll", "relief"}


def guidance(p, keys, en=False):
    notes = [TOPICS[k][2 if en else 1] for k in keys]
    if "depth" in keys and set(keys) & {"walk", "motion", "turntable"}:
        notes.append(
            "Compare support-foot drift in world space at each angle before camera motion."
            if en
            else "先关镜头跟随，在同一地面格核对各方向支撑脚的位置。开启跟随后再看脚底漂移和换向跳帧。"
        )
    if "light" in keys and "scene" in keys:
        notes.append(
            "Inside, check both door jambs one tile apart. Keep contact shade under the feet as the cast shadow turns away from the lamp."
            if en
            else "室内先标出灯位，让角色从门框左右各走一格。投影应背向灯位，接触阴影留在脚底。"
        )
    if "scene" in keys and "effects" in keys:
        notes.append(
            "For wet streets, put reflections below the actors, mask rain under eaves and compare the doorway with weather off."
            if en
            else "雨夜把积水反光放在人物下层，屋檐下遮掉雨线。开关天气层，对照门口轮廓和地面反光的透明度。"
        )
    if "effects" in keys and "scene" not in keys:
        notes.append(
            "Compare the frame before, at and after impact with all actors present. Move bursts behind allies if a second telegraph disappears."
            if en
            else "多人战斗逐帧对照命中前一帧、判定帧和后一帧。若下一处预警被盖住，把余波移到角色后层，再叠放两次技能复查。"
        )
    if not p.legacy and keys:
        unit = p.system.get("tileSize", 48) if p.version == "MZ" else 48
        if SCENE.intersection(keys):
            notes.append(
                f"{p.version} · {unit} px · "
                + (
                    "Tile slots 0–3, shadow mask 4, region 5. Rectangular quarter-tile shadow bits TL/TR/BL/BR = 1/2/4/8."
                    if en
                    else "图块槽 0–3，阴影 4，区域 5。每个阴影位占一个矩形四分格。掩码不能确定投影来自哪个物体，也不能证明贴图遮住了人物。左上、右上、左下、右下的位值分别为 1、2、4、8。按图块 ID 判断空槽，标志值 0 仍可有图块。星标以 starLayers 为准。"
                )
            )
        if "walk" in keys:
            notes.append(
                "MV/MZ · $ 3×4 · 12×8 · ↓ ← → ↑ · "
                + (
                    "Centre idle. ! removes vertical shift."
                    if en
                    else "中帧站立。文件名前缀 ! 取消图像默认上移，它与脚底水平滑动无关。帧尺寸按原图切分。"
                )
            )
    return notes


def inspections(p, data, text):
    keys = topics(text)
    if p.legacy or not keys:
        return []
    rows = []
    if SCENE.intersection(keys):
        maps = data.get("mapIds") or [p.focus]
        points = list(POINT.finditer(words(text)))
        for mid in maps[:4]:
            if mid not in p.maps:
                continue
            rows.append(dict(tool="review_layers", args=dict(mapId=mid), verify=False))
            if len(maps) == 1:
                for point in points[:4]:
                    x, y = map(int, point.groups())
                    m = p.map(mid)
                    if 0 <= x < m["width"] and 0 <= y < m["height"]:
                        rows.append(
                            dict(
                                tool="inspect_cell",
                                args=dict(mapId=mid, x=x, y=y),
                                verify=False,
                            )
                        )
    if {"walk", "motion", "turntable"}.intersection(keys):
        q = words(text)
        names = [
            s
            for s in p.sheets
            if s
            and re.search(
                r"(?<![a-z0-9_$!])" + re.escape(s.casefold()) + r"(?![a-z0-9_])", q
            )
        ]
        if len(names) == 1:
            rows.append(
                dict(tool="sprites", args=dict(character=names[0]), verify=False)
            )
    return rows


def quadrants(mask):
    if type(mask) is int and 0 <= mask <= 15:
        return [q for i, q in enumerate(("TL", "TR", "BL", "BR")) if mask & (1 << i)]


def local_review(p, data, text, en):
    from .catalog import tool

    keys = topics(text)
    if not keys:
        return
    lines = []
    actions = []
    for row in inspections(p, data, text):
        a = row["args"]
        try:
            r = tool(p, row["tool"], a)
        except (ValueError, OSError) as exc:
            lines.append(str(exc))
            continue
        if row["tool"] == "inspect_cell":
            corners = r["shadowQuadrants"]
            labels = dict(TL="左上", TR="右上", BL="左下", BR="右下")
            shade = " ".join(v if en else labels[v] for v in corners or []) or "—"
            title = (
                "Layers / overhead slots / shadow / exits"
                if en
                else "图块 / 星标层 / 阴影 / 通行方向"
            )
            lines.append(
                f"M{a['mapId']} ({a['x']}, {a['y']})  {title}  {r['layers']} / {r['starLayers']} / {r['shadow']} {shade} / {r['directions']}"
            )
            if corners and r["starLayers"]:
                lines.append(
                    "Compare the canopy, baked shade and shadow brush separately during playback."
                    if en
                    else "逐层切换星标图块、贴图暗部和阴影笔，对照角色经过时的遮挡与叠暗。"
                )
        elif row["tool"] == "review_layers":
            s = r["shading"]
            mid = a["mapId"]
            title = "Layer review" if en else "图层检查"
            lines.append(
                f"M{mid:03}  "
                + ("Filled tiles per layer" if en else "各层非空格数")
                + " "
                + str([v["filled"] for v in r["layers"]])
                + "  "
                + ("Shaded cells" if en else "阴影格数")
                + f" {s['cells']} · {s['coveragePct']}%"
            )
            actions.append(dict(op="review_layers", mapId=mid, label=title))
        else:
            labels = dict(
                up="上",
                down="下",
                left="左",
                right="右",
                empty_or_translucent="空白或高透明",
                baseline_shift="底边变化",
                edge="贴边",
                repeated_pose="重复姿势",
            )

            def label(key):
                return key.replace("_", " ") if en else labels.get(key, key)

            for item in r["motion"]:
                for d in item["directions"]:
                    value = str(d["drift"]) + " px" if d["drift"] is not None else "—"
                    lines.append(
                        f"{a['character']} [{item['index']}] {label(d['direction'])}  "
                        + ("Baseline range" if en else "底边波动")
                        + f" {value}"
                        + (
                            " · " + ", ".join(map(label, d["flags"]))
                            if d["flags"]
                            else ""
                        )
                    )
                    for field, zh, eng in (
                        ("emptyFrames", "空白或高透明", "Empty or translucent"),
                        ("edgeFrames", "贴边", "Edge contact"),
                        ("jumpRiskFrames", "整体跳移风险", "Possible pose jump"),
                        ("baselineRiskFrames", "底边偏移", "Baseline offset"),
                        ("upperMotionFrames", "上部轮廓变化", "Upper outline change"),
                        ("footMotionFrames", "脚部轮廓变化", "Foot outline change"),
                    ):
                        if d.get(field):
                            indices = ", ".join(map(str, d[field]))
                            lines[-1] += (
                                f" · {eng} #{indices}"
                                if en
                                else f" · {zh} 第 {indices} 帧"
                            )
    return dict(
        content="\n".join(lines + guidance(p, keys, en)),
        actions=actions,
        intents=data["intents"],
        readOnly=True,
    )
