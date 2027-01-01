"""Local picture semantics and alpha-aware composition for MV/MZ events."""

import hashlib
import io
import json
import os
import re
import sys
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageOps

from .store import check, child, sha
from .tools import definition

DIRECTORIES = {
    "pictures",
    "parallaxes",
    "characters",
    "faces",
    "enemies",
    "sv_enemies",
    "sv_actors",
    "tilesets",
    "battlebacks1",
    "battlebacks2",
    "titles1",
    "titles2",
    "system",
    "animations",
}
ROLES = {
    "characters": "sprites",
    "sv_actors": "sprites",
    "faces": "portrait",
    "tilesets": "tiles",
    "enemies": "monster",
    "sv_enemies": "monster",
    "animations": "effect",
    "system": "ui",
    "parallaxes": "background",
    "battlebacks1": "background",
    "battlebacks2": "background",
    "titles1": "background",
    "titles2": "overlay",
}
HINTS = {
    "shadow": "shadow|阴影|投影|影子|그림자",
    "light": "lighting|glow|lightfx|光效|光晕|发光|조명",
    "weather": "fog|rain|snow|mist|薄雾|雾气|雨滴|안개",
    "foreground": "foreground|前景|树冠|屋檐|전경",
    "background": r"background|^bg(?:\d|[-_])|背景|远景|배경",
    "portrait": "portrait|bust|立绘|立ち絵|半身|表情|초상",
    "ui": "button|window|hud|panel|按钮|图标|버튼",
}
MODEL = "583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299"
LABELS = "eba17022510671464f06e671bae7853c499c93f5cd920ac3731261a9fbe32e79"


def inspector():
    file = {"type": "string", "minLength": 1, "maxLength": 260}
    return definition(
        "inspect_art",
        "离线检查工程图片，返回尺寸、透明占比、主体范围、脚点、候选用途与事件引用。先用 asset_catalog 获取 img/ 下路径。推断类别不代表已确认身份。",
        {"files": {"type": "array", "items": file, "minItems": 1, "maxItems": 12}},
        ["files"],
    )


def load(p, rel):
    parts = rel.split("/")
    check(
        len(parts) >= 3
        and parts[0] == "img"
        and parts[1] in DIRECTORIES
        and all(
            segment and segment not in (".", "..") and "\\" not in segment
            for segment in parts
        )
        and rel.lower().endswith(".png"),
        "请选择工程 img 目录中的 PNG。",
    )
    if rel in p.assets:
        data = p.assets[rel]
    else:
        check(not p.demo, "示例没有此图片。")
        file = child(p.root, rel)
        check(
            file.is_file() and file.stat().st_size <= 32000000, "请检查图片文件或大小。"
        )
        data = file.read_bytes()
    with Image.open(io.BytesIO(data), formats=("PNG",)) as im:
        check(im.width * im.height <= 16000000, "图片分辨率过大。")
        return im.convert("RGBA")


def thumbnail(im):
    tile = Image.new("RGB", (224, 224), (145, 145, 145))
    sample = ImageOps.contain(im, (224, 224), Image.Resampling.BICUBIC)
    tile.paste(sample, ((224 - sample.width) // 2, (224 - sample.height) // 2), sample)
    return tile


@lru_cache(maxsize=1)
def model():
    home = Path(
        os.getenv("TSUKURU_VISION_DIR")
        or Path(sys.executable).resolve().parent / "TsukuruVision"
    )
    file = home / "clip.onnx"
    if not file.is_file():
        return None
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    import numpy as np
    import onnxruntime as ort

    raw = (home / "labels.json").read_bytes()
    with file.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    check(digest == MODEL and sha(raw) == LABELS, "本地视觉组件校验失败。")
    labels = json.loads(raw)
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    opts.inter_op_num_threads = 1
    opts.enable_cpu_mem_arena = False
    opts.enable_mem_pattern = False
    opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
    opts.add_session_config_entry("session.inter_op.allow_spinning", "0")
    session = ort.InferenceSession(
        str(file), sess_options=opts, providers=["CPUExecutionProvider"]
    )
    return session, list(labels), np.array(list(labels.values()), dtype=np.float32)


def predict(im):
    data = model()
    if data is None:
        return []
    import numpy as np

    runner, names, labels = data
    pixels = np.array(thumbnail(im), dtype=np.float32) / 255.0
    pixels = (pixels - [0.48145466, 0.4578275, 0.40821073]) / [
        0.26862954,
        0.26130258,
        0.27577711,
    ]
    v = runner.run(
        None, {"pixel_values": pixels.transpose(2, 0, 1)[None].astype("float32")}
    )[0][0]
    scores = labels @ (v / np.linalg.norm(v))
    return [
        {"role": names[i], "similarity": round(float(scores[i]), 4)}
        for i in scores.argsort()[-3:][::-1]
    ]


def describe(im, rel, vision=True):
    alpha = im.getchannel("A")
    box = alpha.point(lambda v: 255 if v > 12 else 0).getbbox()
    check(box, "图片没有可见像素。")
    area = im.width * im.height
    histogram = alpha.histogram()
    name = Path(rel).stem
    group = rel.split("/")[1]
    role = ROLES.get(group) or next(
        (k for k, pat in HINTS.items() if re.search(pat, name, re.IGNORECASE)), None
    )
    result = {
        "file": rel,
        "size": list(im.size),
        "bounds": list(box),
        "foot": [(box[0] + box[2]) // 2, box[3]],
        "visible": round(sum(histogram[13:]) / area, 3),
        "opaque": round(sum(histogram[245:]) / area, 3),
        "role": role or "unknown",
        "basis": "directory" if group in ROLES else "filename" if role else "unknown",
    }
    if vision:
        try:
            guesses = predict(im)
        except (ImportError, RuntimeError, ValueError, OSError):
            guesses = []
            result["warning"] = "本地视觉组件不可用。"
        if guesses:
            result["candidates"] = guesses
            if (
                not role
                and guesses[0]["similarity"] >= 0.22
                and guesses[0]["similarity"] - guesses[1]["similarity"] >= 0.012
            ):
                result.update(role=guesses[0]["role"], basis="visual_candidate")
    return result


def analyze_assets(p, a):
    rows = []
    for rel in a["files"]:
        row = describe(load(p, rel), rel)
        rows.append(row)
        if not rel.startswith("img/pictures/"):
            continue
        row["uses"] = []
        for mid, m in p.maps.items():
            for event in filter(None, m["events"]):
                for i, page in enumerate(event["pages"], 1):
                    for line, c in enumerate(page["list"], 1):
                        if (
                            c["code"] == 231
                            and c["parameters"][1] == rel[13:-4]
                            and len(row["uses"]) < 32
                        ):
                            v = c["parameters"]
                            row["uses"].append(
                                {
                                    "mapId": mid,
                                    "eventId": event["id"],
                                    "page": i,
                                    "line": line,
                                    "slot": v[0],
                                    "xy": v[4:6],
                                    "scale": v[6:8],
                                    "opacity": v[8],
                                    "blend": v[9],
                                }
                            )
    return {"rows": rows}


def coverage(p, v):
    name = v[1]
    rel = f"img/pictures/{name}.png"
    im = load(p, rel)
    info = describe(im, rel, False)
    w, h = round(im.width * v[6] / 100), round(im.height * v[7] / 100)
    x, y = v[4:6]
    if v[2] == 1:
        x -= w // 2
        y -= h // 2
    width, height = 816, 624
    if p.version == "MZ":
        adv = p.system.get("advanced") or {}
        width, height = adv.get("screenWidth", width), adv.get("screenHeight", height)
    check(
        w > 0 and h > 0 and x < width and y < height and x + w > 0 and y + h > 0,
        "图片位于画面之外。",
    )
    scale = 192 / max(width, height)
    canvas = Image.new("L", (round(width * scale), round(height * scale)))
    alpha = im.getchannel("A").resize(
        (max(1, min(4096, round(w * scale))), max(1, min(4096, round(h * scale))))
    )
    canvas.paste(alpha, (round(x * scale), round(y * scale)))
    check(canvas.getbbox(), "图片主体位于画面之外。")
    return info, canvas


def check_pair(p, v, others):
    if p.demo:
        return
    info, mask = coverage(p, v)
    for other in others:
        if other[0] == v[0] or other[3] != 0 or other[8] < 230 or other[9] != 0:
            continue
        try:
            old, prior = coverage(p, other)
        except (ValueError, OSError):
            continue
        if not ImageChops.multiply(mask, prior).getbbox():
            continue
        if {info["role"], old["role"]} & {
            "shadow",
            "light",
            "weather",
            "foreground",
            "ui",
            "overlay",
        }:
            continue
        if "background" in (info["role"], old["role"]) and info["role"] != old["role"]:
            bg = v if info["role"] == "background" else other
            check(bg[0] < max(v[0], other[0]), "背景应放在主体下方的图片槽。")
            continue

        def area(a):
            return sum(n for i, n in enumerate(a.histogram()) if i > 90)

        lower, upper = (mask, prior) if v[0] < other[0] else (prior, mask)
        hidden = area(ImageChops.multiply(lower, upper)) / max(1, area(lower))
        same = v[1] == other[1]
        check(
            hidden < (0.65 if same else 0.90),
            f"图片槽 {v[0]} 与 {other[0]} 大面积重叠。换图请复用原槽，叠加请调整位置或明确图层用途。",
        )


def compose(p, lines):
    """Scope draft-scene images to this scene, retaining explicit erases."""
    from .editing import cmd

    active = {}
    out = []
    for c in lines:
        v = c["parameters"]
        if c["code"] == 231:
            check(
                type(v[0]) is int
                and 1 <= v[0] <= 100
                and all(type(n) is int for n in v[4:6]),
                "请检查图片槽和坐标。",
            )
            if active.get(v[0]) == v:
                continue
            check_pair(p, v, active.values())
            active[v[0]] = v
        if c["code"] == 235:
            active.pop(v[0], None)
        out.append(c)
    return out + [cmd(235, k) for k in reversed(active)]


def active_pictures(lines, depth):
    active = {}
    for c in lines:
        if c["indent"] != depth:
            continue
        v = c["parameters"]
        if c["code"] == 231:
            active[v[0]] = v
        if c["code"] == 235:
            active.pop(v[0], None)
        if c["code"] == 232 and v[0] in active:
            active[v[0]] = [v[0], active[v[0]][1], *v[2:10]]
    return active


def portrait(p, lines, idx, a):
    from .editing import cmd, picture

    check(lines[idx]["code"] == 101, "立绘请从对话框首行开始。")
    d = lines[idx]["indent"]
    check(
        not any(
            c["code"] in (231, 232, 233, 234, 235) and c["parameters"][0] == a["slot"]
            for c in lines
        ),
        "图片槽已有用途，请换一个空槽。",
    )
    end = idx
    while (
        end < len(lines)
        and lines[end]["code"] in (101, 401)
        and lines[end]["indent"] == d
    ):
        end += 1
    if end < len(lines) and lines[end]["code"] == 102:
        while end < len(lines) and not (
            lines[end]["indent"] == d and lines[end]["code"] == 404
        ):
            end += 1
        check(end < len(lines), "选项分支不完整。")
        end += 1
    elif end < len(lines) and lines[end]["code"] in (103, 104):
        end += 1
    active = active_pictures(lines[:idx], d)
    show = picture(a)
    check_pair(p, show["parameters"], active.values())
    show["indent"] = d
    lines.insert(end, cmd(235, a["slot"], d=d))
    lines[idx:idx] = [show, *([cmd(230, a["frames"], d=d)] if a["frames"] else [])]
