"""Portable title, menu, dialogue and input layout on the RPG Maker plugin path."""

import json
import re
from copy import deepcopy

from .store import ROOT, check, dump, sha
from .tools import definition
from . import composition

NAME = "TsukuruInterface"
RANGES = {
    "menuWidth": (152, 360),
    "messageWidth": (55, 100),
    "messageY": (-1, 100),
    "font": (16, 32),
    "messageFont": (16, 32),
    "opacity": (60, 255),
}
ACTIONS = ("ok", "cancel", "menu", "shift", "pageup", "pagedown")
BASE = {
    "scenes": {},
    "title": {"width": 270, "x": 50, "y": 78},
    "menuWidth": 240,
    "right": False,
    "messageWidth": 96,
    "messageY": -1,
    "font": 24,
    "messageFont": 26,
    "opacity": 210,
    "frame": True,
    "button": "#253939",
    "accent": "#D3B571",
    "text": "#FFFAE9",
    "tone": [-24, 0, -4],
    "labels": {"newGame": "", "continue": "", "options": ""},
    "menuLabels": dict.fromkeys(
        ("item", "skill", "equip", "status", "formation", "options", "save", "gameEnd"),
        "",
    ),
    "keys": {},
}


def reader():
    return definition(
        "inspect_game_ui",
        "读取一个场景的图层、热区、绑定、重叠与按键。无图层表示沿用原生窗口。",
        {"scene": {"type": "string", "enum": list(composition.SCENES)}},
        ("scene",),
    )


def inspect_layout(p, a):
    cfg = current(p)
    rows = cfg["scenes"].get(a["scene"], [])
    warnings = []
    for i, v in enumerate(rows):
        x, y, r, b = composition.rect(v)
        if v["kind"] not in ("text", "button", "message"):
            continue
        for j, other in enumerate(rows[i + 1 :], i + 1):
            if (
                other["kind"] not in ("panel", "image", "message")
                or other.get("alpha", 255) < 220
            ):
                continue
            l, t, u, d = composition.rect(other)
            if (
                max(0, min(u, r) - max(x, l)) * max(0, min(d, b) - max(y, t))
                >= 0.7 * v["w"] * v["h"]
            ):
                warnings.append([i + 1, j + 1])
    return dict(
        scene=a["scene"],
        layers=rows,
        keys=cfg["keys"],
        possibleOcclusion=warnings[:24],
        native=not rows,
    )


def schema():
    def integer(lo, hi):
        return {"type": "integer", "minimum": lo, "maximum": hi}

    def obj(fields):
        return {"type": "object", "properties": fields, "additionalProperties": False}

    return definition(
        "draft_game_ui",
        "自定义界面。scenes 按需替换 start 标题、menu 菜单或 dialogue 对话的完整图层列表（816×624，从底到顶），[] 恢复原生。picture 使用 img/pictures 内不带扩展名的素材名。hotspot 为手绘按钮热区。标题须有 newGame，dialogue 须有一个 message。未指定场景保留。keys 追加 A–Z 快捷键。",
        {
            "scenes": composition.schema(),
            "title": obj(
                {"width": integer(160, 640), "x": integer(0, 100), "y": integer(0, 100)}
            ),
            **{k: integer(*limits) for k, limits in RANGES.items()},
            **{
                k: {"type": "string", "maxLength": 7}
                for k in ("accent", "button", "text")
            },
            "tone": {
                "type": "array",
                "minItems": 3,
                "maxItems": 3,
                "items": integer(-255, 255),
            },
            "right": {"type": "boolean"},
            "frame": {"type": "boolean"},
            **{
                k: obj({n: {"type": "string", "maxLength": 32} for n in BASE[k]})
                for k in ("labels", "menuLabels")
            },
            "keys": obj({k: {"type": "string", "maxLength": 1} for k in ACTIONS}),
        },
    )


def current(p):
    from .plugins import manifest

    row = next((v for v in manifest(p) if v["name"] == NAME), None)
    if not row:
        return deepcopy(BASE)
    raw = json.loads(row["parameters"].get("Layout", "{}"))
    check(
        isinstance(raw, dict) and isinstance(raw.get("keys"), dict), "界面配置不完整。"
    )
    raw["keys"] = {
        k: chr(v) for k, v in raw["keys"].items() if type(v) is int and 65 <= v <= 90
    }
    return merge(deepcopy(BASE), raw)


def merge(cfg, patch):
    from .catalog import validate

    validate(schema()["parameters"], patch)
    for k, v in patch.items():
        if isinstance(v, dict):
            cfg[k].update(v)
        else:
            cfg[k] = v
    for k in ("accent", "button", "text"):
        check(re.fullmatch(r"#[\da-fA-F]{6}", cfg[k]), "颜色格式应为 #RRGGBB。")
    for key in ("labels", "menuLabels"):
        check(
            all(
                v.strip() == v and not re.search(r"[\x00-\x1f]", v)
                for v in cfg[key].values()
            ),
            "按钮名称不能包含控制符或首尾空格。",
        )
    keys = {k: v.upper() for k, v in cfg["keys"].items() if v}
    check(
        all(re.fullmatch("[A-Z]", v) for v in keys.values())
        and len(set(keys.values())) == len(keys),
        "请为每个功能指定不同的英文字母。",
    )
    cfg["keys"] = keys
    composition.validate(cfg["scenes"])
    return cfg


def stage(p, a, rows):
    from .plugins import available, path, save_list

    check(a, "请选择界面设置。")
    a = dict(a)
    images = a.pop("_images", {})
    cfg = merge(current(p), a)
    composition.attach(p, cfg["scenes"], images)
    cfg["keys"] = {k: ord(v) for k, v in cfg["keys"].items()}
    rel = path(NAME)
    source = (ROOT / "resources/TsukuruInterface.js").read_bytes()
    found = next((r for r in rows if r["name"].casefold() == NAME.casefold()), None)
    if found is not None:
        check(
            found["name"] == NAME and found["parameters"].get("Layout") is not None,
            "同名插件已登记。",
        )
        from .store import child

        data = p.assets.get(rel)
        if data is None and not p.demo:
            file = child(p.root, rel)
            data = file.read_bytes() if file.is_file() else None
        check(data == source, "界面脚本已被修改，已保留原文件。")
        check(
            found["parameters"]["Layout"] != dump(cfg) or not found["status"],
            "界面设置没有变化。",
        )
        found["parameters"]["Layout"] = dump(cfg)
        found["status"] = True
    else:
        check(
            NAME.casefold() not in {v.casefold() for v in available(p)},
            "已存在同名插件文件。",
        )
        p.assets[rel] = source
        rows.append(
            {
                "name": NAME,
                "status": True,
                "description": "Tsukuru Interface",
                "parameters": {"Layout": dump(cfg)},
            }
        )
    p.native_files = {**getattr(p, "native_files", {}), rel: sha(source)}
    save_list(p, rows)
    check(current(p) == merge(current(p), a), "界面配置回读不一致。")
    return {"summary": NAME + " · " + p.version, "enabled": True}
