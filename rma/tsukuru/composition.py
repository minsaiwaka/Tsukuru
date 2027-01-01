"""Portable scene artwork. A layer's picture is a project asset name, never a file path."""

import base64
import io
import re
from .store import check, child, sha
from .sprite_forge import load_png

SIZES = (816, 624)
SCENES = ("start", "menu", "dialogue")
KINDS = ("panel", "image", "text", "button", "hotspot", "message")
COMMANDS = {
    "start": ("newGame", "continue", "options"),
    "menu": (
        "item",
        "skill",
        "equip",
        "status",
        "formation",
        "options",
        "save",
        "gameEnd",
        "cancel",
    ),
    "dialogue": (),
}
INTERACTIVE = ("button", "hotspot")
COLORS = ("fill", "ink", "focus")


def schema():
    def text(limit, options=None):
        return dict(
            type="string",
            maxLength=limit,
            **({"enum": list(options)} if options else {}),
        )

    def number(lo, hi):
        return dict(type="integer", minimum=lo, maximum=hi)

    def scene(k):
        props = dict(
            kind=text(12, KINDS),
            x=number(0, 815),
            y=number(0, 623),
            w=number(1, 816),
            h=number(1, 624),
            text=text(120),
            size=number(8, 144),
            align=text(8, ("left", "center", "right")),
            bold=dict(type="boolean"),
            radius=number(0, 312),
            alpha=number(0, 255),
            picture=text(120),
            focusPicture=text(120),
            **{c: text(7) for c in COLORS},
        )
        if COMMANDS[k]:
            props["action"] = text(20, COMMANDS[k])
        return dict(
            type="array",
            maxItems=64,
            items=dict(
                type="object",
                required=["kind", "x", "y", "w", "h"],
                additionalProperties=False,
                properties=props,
            ),
        )

    return dict(
        type="object",
        properties={k: scene(k) for k in SCENES},
        additionalProperties=False,
    )


def defaults(layer):
    return dict(
        {
            "fill": "#294D46",
            "ink": "#FFF6E0",
            "focus": "#B7754F",
            "alpha": 255,
            "size": 24,
            "radius": 8,
            "align": "center",
            "text": "",
            "bold": False,
        },
        **layer,
    )


def referenced(scenes):
    return {
        v[k]
        for rows in scenes.values()
        for v in rows
        for k in ("picture", "focusPicture")
        if v.get(k)
    }


def path(key):
    check(
        key.strip() == key and re.fullmatch(r"[\w \-()$!]+", key),
        "请选择 img/pictures 中的图片。",
    )
    return "img/pictures/" + key + ".png"


def rect(v):
    return v["x"], v["y"], v["x"] + v["w"], v["y"] + v["h"]


def validate(scenes):
    for scene, rows in scenes.items():
        if not rows:
            continue
        check(
            any(v["kind"] != "hotspot" and v.get("alpha", 255) > 0 for v in rows),
            "请先转入底稿或添加可见图层。",
        )
        check(sum(v["w"] * v["h"] for v in rows) <= 8000000, "图层总面积过大。")
        controls = {}
        for row in rows:
            v = defaults(row)
            a, b, c, d = rect(v)
            check(c <= 816 and d <= 624, "图层超出画布。")
            check(
                all(re.fullmatch("#[0-9a-fA-F]{6}", v[k]) for k in COLORS),
                "颜色格式应为 #RRGGBB。",
            )
            check(not re.search(r"[\x00-\x1f]", v["text"]), "文字图层只接受单行文字。")
            kind = v["kind"]
            if kind == "image":
                check(v.get("picture"), "请为图片图层选择素材。")
            if kind == "message":
                check(
                    scene == "dialogue"
                    and v["w"] >= 240
                    and v["h"] >= 180
                    and v["size"] <= 32,
                    "对白区域至少 240 × 180，字号不超过 32。",
                )
            if kind not in INTERACTIVE:
                check("action" not in v, "只有按钮和热区可以绑定操作。")
                continue
            key = v.get("action")
            check(
                key in COMMANDS[scene] and key not in controls,
                "请为按钮和热区绑定不同的操作。",
            )
            check(v["w"] >= 16 and v["h"] >= 16, "点击范围至少 16 × 16。")
            for x, y, r, s in controls.values():
                check(
                    min(r, c) <= max(x, a) or min(s, d) <= max(y, b),
                    "按钮点击范围重叠。",
                )
            controls[key] = (a, b, c, d)
        if scene == "start":
            check("newGame" in controls, "请绑定新游戏按钮。")
        elif scene == "menu":
            check(controls, "请至少绑定一个菜单操作。")
        else:
            check(
                sum(v["kind"] == "message" for v in rows) == 1, "请保留一个对白区域。"
            )
    for name in referenced(scenes):
        path(name)


def pack(im):
    buf = io.BytesIO()
    im = im.convert("RGBA")
    im.info.clear()
    im.save(buf, format="PNG")
    data = buf.getvalue()
    check(len(data) <= 8000000, "图片过大。")
    return "TsukuruUI_" + sha(data)[:24], data


def attach(p, scenes, images):
    from .artwork import load

    used = referenced(scenes)
    check(
        isinstance(images, dict) and set(images) <= used and len(used) <= 48,
        "请检查界面素材。",
    )
    check(
        all(isinstance(v, str) and v.isascii() for v in images.values())
        and sum(map(len, images.values())) <= 32000000,
        "界面素材过大。",
    )
    pixels = 0
    for key in used:
        rel = path(key)
        if key in images:
            data = base64.b64decode(images[key], validate=True)
            check(
                key == "TsukuruUI_" + sha(data)[:24] and len(data) <= 8000000,
                "界面素材校验失败。",
            )
            load_png(io.BytesIO(data))
            if rel in p.assets:
                check(p.assets[rel] == data, "素材名称冲突。")
            elif not p.demo and child(p.root, rel).exists():
                check(child(p.root, rel).read_bytes() == data, "素材名称冲突。")
            else:
                p.assets[rel] = data
        im = load(p, rel)
        pixels += im.width * im.height
        check(pixels <= 32000000, "请缩小界面图片。")
