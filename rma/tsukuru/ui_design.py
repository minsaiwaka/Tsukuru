"""Portable, editable local artwork documents. Reference drawings are never sent to a game."""

import base64
import copy
import json
import io
from pathlib import Path
from PIL import Image, ImageOps, UnidentifiedImageError
from .composition import SCENES, defaults, pack, path, referenced, schema
from .store import atomic, check, dump


def read_art(file):
    from .aseprite import read, SUFFIX

    file = Path(file)
    check(file.stat().st_size <= 128 * 1024**2, "文件过大。")
    if file.suffix.lower() in SUFFIX:
        return read(file)
    try:
        with Image.open(file, formats=("PNG", "JPEG", "WEBP", "BMP")) as im:
            check(
                im.width * im.height <= 16000000 and max(im.size) <= 8192,
                "图片分辨率过大。",
            )
            return ImageOps.exif_transpose(im).convert("RGBA")
    except (UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise ValueError("无法读取图片。") from exc


def fit(im):
    ratio = min(816 / im.width, 624 / im.height)
    w = max(1, round(im.width * ratio))
    h = max(1, round(im.height * ratio))
    return dict(x=(816 - w) // 2, y=(624 - h) // 2, w=w, h=h)


def starter(scene, names):
    items = []

    def panel(x, y, w, h, color, r=0, alpha=255):
        items.append(
            dict(kind="panel", x=x, y=y, w=w, h=h, fill=color, radius=r, alpha=alpha)
        )

    def label(x, y, w, h, text, size, ink, bold=False):
        items.append(
            dict(
                kind="text",
                x=x,
                y=y,
                w=w,
                h=h,
                text=text,
                size=size,
                ink=ink,
                bold=bold,
                align="left",
            )
        )

    def button(x, y, key):
        items.append(
            dict(
                kind="button",
                x=x,
                y=y,
                w=198,
                h=48,
                fill="#24453F",
                focus="#B55C39",
                text=names[key],
                action=key,
                ink="#FFFAED",
                radius=5,
                size=20,
            )
        )

    if scene == "start":
        panel(0, 0, 816, 624, "#F0E8D5")
        panel(402, 40, 374, 544, "#355B52")
        panel(484, 116, 210, 210, "#F1BA72", 105)
        panel(402, 272, 374, 312, "#9AB599")
        panel(402, 301, 254, 5, "#F3DBAD")
        panel(524, 336, 252, 4, "#F3DBAD")
        panel(402, 399, 374, 185, "#517D6F")
        panel(402, 454, 221, 4, "#A6BBA3")
        panel(592, 488, 184, 3, "#A6BBA3")
        panel(402, 536, 374, 48, "#24453F")
        label(60, 70, 290, 30, "01    /    P R O L O G U E", 15, "#976140", True)
        label(57, 142, 330, 66, "{title}", 46, "#24453F", True)
        panel(60, 236, 46, 4, "#B55C39")
        for i, k in enumerate(("newGame", "continue", "options")):
            button(60, 335 + 60 * i, k)
    elif scene == "menu":
        panel(0, 0, 816, 624, "#162F2A", 0, 236)
        label(64, 62, 650, 60, "{actor}      {hp}", 34, "#F0E8D5", True)
        label(64, 139, 640, 36, "{map}      /      {gold} G", 21, "#FABE75")
        for i, k in enumerate(
            (
                "item",
                "skill",
                "equip",
                "status",
                "formation",
                "options",
                "save",
                "gameEnd",
                "cancel",
            )
        ):
            button(64 + 238 * (i % 3), 236 + 90 * (i // 3), k)
    else:
        items.append(
            dict(
                kind="message",
                x=32,
                y=397,
                w=752,
                h=202,
                fill="#162F2A",
                ink="#FFFAED",
                radius=16,
                alpha=231,
                size=24,
            )
        )
        panel(55, 396, 86, 4, "#F1BA72")
    return [defaults(v) for v in items]


def write(file, cfg, refs, get_bytes):
    used = referenced(cfg["scenes"]) | {v["picture"] for v in refs.values()}
    images = {}
    size = 0
    for k in sorted(used):
        data = get_bytes(k)
        size += len(data)
        check(size <= 24000000, "界面素材过大。")
        images[k] = base64.b64encode(data).decode("ascii")
    atomic(
        Path(file),
        dump(
            dict(format="tsukuru-art-1", layout=cfg, refs=refs, images=images)
        ).encode(),
    )


def read(file):
    from .catalog import validate
    from .game_ui import merge, BASE
    from .sprite_forge import load_png

    check(Path(file).stat().st_size <= 33000000, "文件过大。")
    obj = json.loads(Path(file).read_bytes())
    check(
        isinstance(obj, dict) and obj.get("format") == "tsukuru-art-1",
        "无法读取设计稿。",
    )
    cfg = copy.deepcopy(obj["layout"])
    rows = cfg.pop("scenes")
    cfg = merge(copy.deepcopy(BASE), cfg)
    validate(schema(), rows)
    refs = obj["refs"]
    check(isinstance(refs, dict) and set(refs) <= set(SCENES), "无法读取设计稿。")
    used = referenced(rows) | {v["picture"] for v in refs.values()}
    check(used == set(obj["images"]) and len(used) <= 51, "无法读取设计稿。")
    new = {}
    rename = {}
    for name in used:
        path(name)
        im = load_png(io.BytesIO(base64.b64decode(obj["images"][name], validate=True)))
        k, data = pack(im)
        rename[name] = k
        new[k] = data
    for group in rows.values():
        for v in group:
            for k in ("picture", "focusPicture"):
                if v.get(k):
                    v[k] = rename[v[k]]
            check(v["x"] + v["w"] <= 816 and v["y"] + v["h"] <= 624, "图层超出画布。")
            for k in ("fill", "ink", "focus"):
                if k in v:
                    import re

                    check(
                        re.fullmatch("#[a-fA-F0-9]{6}", v[k]), "颜色格式应为 #RRGGBB。"
                    )
    for k, ref in list(refs.items()):
        key = rename[ref["picture"]]
        check(
            type(ref["alpha"]) is int and 0 <= ref["alpha"] <= 100, "无法读取设计稿。"
        )
        refs[k] = dict(
            fit(Image.open(io.BytesIO(new[key]))), picture=key, alpha=ref["alpha"]
        )
    cfg["scenes"] = rows
    return cfg, refs, new
