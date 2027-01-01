"""RPG Maker bridge for Agent Sprite Forge. Adapted from forge_core.py
and export_engine.py, MIT, Copyright (c) 2026 0x0funky. See THIRD_PARTY_NOTICES.md.

All input is local data. Manifest references are restricted to the selected
directory. The editor stores normalized PNG bytes, never a path to re-open.
"""

import base64
import io
import json
import math
import re
from collections import Counter
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from PIL import Image, ImageChops

from .store import check, child, sha
from .sprite_art import render

DIRECTIONS = ("down", "left", "right", "up")
WALK = (1, 2, 1, 0)
SCHEMAS = ("generate2dsprite.animation_clips.v1", "generate2dsprite.animation_clips.v2")
MAX_PIXELS = 16_777_216


def png(img):
    stream = io.BytesIO()
    img.save(stream, format="PNG")
    return stream.getvalue()


def load_png(source, limit=MAX_PIXELS):
    try:
        if isinstance(source, Path):
            check(
                source.is_file() and source.stat().st_size <= 32 * 1024**2,
                "PNG 文件不存在或过大。",
            )
        with Image.open(source, formats=["PNG"]) as im:
            check(
                im.width * im.height <= limit
                and max(im.size) <= 8192
                and not im.is_animated,
                "请使用尺寸较小的静态 PNG。",
            )
            return im.convert("RGBA")
    except (OSError, Image.DecompressionBombError) as exc:
        raise ValueError("无法读取 PNG。") from exc


def grid_boxes(width, height, rows, cols):
    # Port of rounded_grid_boxes. A half-pixel boundary belongs to the earlier cell.
    check(1 <= rows <= height and 1 <= cols <= width, "行列数超过图片尺寸。")
    xs = [(2 * i * width + cols) // (2 * cols) for i in range(cols + 1)]
    ys = [(2 * i * height + rows) // (2 * rows) for i in range(rows + 1)]
    return [(x, y, r, b) for y, b in zip(ys, ys[1:]) for x, r in zip(xs, xs[1:])]


def split(img):
    check(img.width % 3 == 0 and img.height % 4 == 0, "单人行走图应为 3 列 × 4 行。")
    return [img.crop(box) for box in grid_boxes(*img.size, 4, 3)]


def stance(frame):
    # Pillow equivalent of ground_row + anchor_from_mask(mode="stance").
    mask = frame.getchannel("A").point(lambda v: 255 if v >= 128 else 0)
    box = mask.getbbox()
    check(box, "存在空白帧或透明度过低。")
    bottom = box[3]
    band = max(1, round((bottom - box[1]) * 0.12))
    support = mask.crop((0, bottom - band, frame.width, bottom)).getbbox()
    return ((support[0] + support[2]) / 2, bottom)


def _unique(pairs):
    result = {}
    for k, v in pairs:
        check(k not in result, "清单包含重复字段。")
        result[k] = v
    return result


def _relative(root, value):
    check(
        isinstance(value, str)
        and value.lower().endswith(".png")
        and "\\" not in value
        and len(value) < 512,
        "清单需要相对 PNG 路径。",
    )
    return child(root, value)


def _num(n, lo=0, hi=65535):
    check(type(n) is int and lo <= n <= hi, "帧索引、尺寸或时长无效。")
    return n


def _direction(clips, dir):
    aliases = {
        "down": ("down", "south", "s", "front", "下"),
        "left": ("left", "west", "w", "左"),
        "right": ("right", "east", "e", "右"),
        "up": ("up", "north", "n", "back", "上"),
    }[dir]
    matches = []
    for name in clips:
        key = re.sub(r"[\s_.:/-]+", "", name.casefold())
        for a in aliases:
            if key in ("walk" + a, a + "walk", "行走" + a, a + "行走"):
                matches.append((0, name))
            elif key == a:
                matches.append((1, name))
            elif key in ("run" + a, a + "run"):
                matches.append((2, name))
    check(matches, f"缺少 walk_{dir} 动作。")
    matches.sort()
    check(len(matches) == 1 or matches[0][0] != matches[1][0], f"存在多个 {dir} 动作。")
    return clips[matches[0][1]]


def _pick(ids, durations):
    """Sample the two contacts either side of the rest frame on a played timeline."""
    check(isinstance(ids, list) and 3 <= len(ids) <= 4096, "每个方向至少需要 3 帧。")
    check(
        isinstance(durations, list) and len(durations) == len(ids),
        "动作时长与帧数不符。",
    )
    total = sum(_num(t, 1, 600000) for t in durations)
    if len(ids) == 3:
        return ids

    def at(target):
        elapsed = 0
        for i, t in zip(ids, durations):
            elapsed += t
            if elapsed > target:
                return i

    return [at(total * 0.75), ids[0], at(total * 0.25)]


def _clips(root, data):
    records = data["frames"]
    check(isinstance(records, list) and 1 <= len(records) <= 4096, "帧清单无效。")
    raw = all(isinstance(r, str) for r in records)
    if raw:
        check(data["schema"] == SCHEMAS[0], "请先用 Sprite Forge 构建动画清单。")
        records = [dict(index=i, file=r) for i, r in enumerate(records)]
        size = None
    else:
        size = data["frame_size"]
        check(
            isinstance(size, list)
            and len(size) == 2
            and all(_num(v, 1, 4096) for v in size),
            "帧尺寸无效。",
        )
        check(
            all(_num(r["index"]) == i for i, r in enumerate(records)), "帧序号不连续。"
        )
    ids = []
    for direction in DIRECTIONS:
        clip = _direction(data["clips"], direction)
        seq = clip["frames"]
        check(
            isinstance(seq, list)
            and len(seq) <= 4096
            and isinstance(clip["loop"], bool),
            "动作序列无效。",
        )
        durations = clip["duration_ms"]
        if raw and type(durations) is int:
            durations = [durations] * len(seq)
        ids.extend(_pick([_num(i, 0, len(records) - 1) for i in seq], durations))
    images = {}
    for i in dict.fromkeys(ids):
        record = records[i]
        im = load_png(_relative(root, record["file"]), MAX_PIXELS // 12)
        if size is None:
            size = list(im.size)
        check(size == list(im.size), "各帧尺寸不一致。")
        expected = record.get("rgba_pixel_sha256")
        check(
            expected is None or sha(im.tobytes()) == expected,
            f"第 {i + 1} 帧与清单校验值不符。",
        )
        images[i] = im
    anchor = data["anchor_px"]
    check(
        isinstance(anchor, list)
        and len(anchor) == 2
        and all(
            type(v) in (int, float) and math.isfinite(v) and 0 <= v <= limit
            for v, limit in zip(anchor, size)
        ),
        "动画锚点越界。",
    )
    return [images[i] for i in ids]


def _atlas(root, data):
    meta = data["meta"]
    sheet = load_png(_relative(root, meta["image"]))
    records = data["frames"]
    if isinstance(records, dict):
        records = list(records.values())
    check(isinstance(records, list) and 1 <= len(records) <= 8192, "图集帧列表无效。")
    clips = _unique((tag["name"], tag) for tag in meta["frameTags"])
    frames = []
    for direction in DIRECTIONS:
        tag = _direction(clips, direction)
        first = _num(tag["from"], 0, len(records) - 1)
        last = _num(tag["to"], first, len(records) - 1)
        check(tag.get("direction", "forward") == "forward", "请导出正向播放的动画。")
        ids = list(range(first, last + 1))
        for i in _pick(ids, [records[i]["duration"] for i in ids]):
            rec = records[i]
            check(
                not rec.get("rotated") and not rec.get("trimmed"),
                "请导出未旋转、未裁切的图集。",
            )
            region = rec["frame"]
            x, y, w, h = (_num(region[k]) for k in ("x", "y", "w", "h"))
            check(
                0 < w * h <= MAX_PIXELS // 12
                and x + w <= sheet.width
                and y + h <= sheet.height,
                "图集帧越界。",
            )
            frames.append(sheet.crop((x, y, x + w, y + h)))
    check(len({im.size for im in frames}) == 1, "图集各帧尺寸不一致。")
    return frames


def source(path, columns=3):
    """Open an explicit user-selected sheet or a single Forge manifest."""
    path = Path(path)
    if path.suffix.lower() in (".ase", ".aseprite"):
        from .aseprite import read

        return read(path, columns)
    if path.suffix.lower() == ".png":
        sheet = load_png(path)
        columns = _num(columns, 3, 32)
        boxes = grid_boxes(*sheet.size, 4, columns)
        ids = _pick(list(range(columns)), [1] * columns)
        return [sheet.crop(boxes[r * columns + i]) for r in range(4) for i in ids]
    check(
        path.suffix.lower() == ".json" and path.stat().st_size <= 8 * 1024**2,
        "请选择 PNG 或动画 JSON 文件。",
    )
    try:
        data = json.loads(path.read_text("utf-8-sig"), object_pairs_hook=_unique)
        if data.get("schema") in SCHEMAS:
            return _clips(path.parent, data)
        check("meta" in data and "frames" in data, "不支持的动画清单。")
        return _atlas(path.parent, data)
    except (
        KeyError,
        IndexError,
        AttributeError,
        TypeError,
        OverflowError,
        RecursionError,
        json.JSONDecodeError,
        UnicodeError,
    ) as exc:
        raise ValueError("请检查动画清单中的帧、方向和时长。") from exc


def normalize(frames, w, h, align=True, key=None):
    """Fit with one scale for all frames. Optional exact-key knockout."""
    check(len(frames) == 12, "需要四方向共 12 帧。")
    _num(w, 24, 192)
    _num(h, 24, 192)
    parts = []
    for frame in frames:
        img = frame.convert("RGBA")
        if key:
            rgb = img.convert("RGB")
            diff = ImageChops.difference(rgb, Image.new("RGB", rgb.size, key))
            r, g, b = diff.split()
            mask = ImageChops.lighter(ImageChops.lighter(r, g), b).point(
                lambda c: 255 if c else 0
            )
            img.putalpha(ImageChops.multiply(mask, img.getchannel("A")))
        img.putalpha(img.getchannel("A").point(lambda a: 255 if a >= 128 else 0))
        img.paste((0, 0, 0, 0), mask=ImageChops.invert(img.getchannel("A")))
        x, y = stance(img)
        if align:
            l, t, r, b = img.getbbox()
            parts.append((img.crop((l, t, r, b)), x - l, y - t))
        else:
            parts.append((img, img.width / 2, img.height))
    half = max(max(x, im.width - x) for im, x, _ in parts)
    scale = min((w / 2) / half, h / max(y for _, _, y in parts))
    sheet = Image.new("RGBA", (3 * w, 4 * h))
    for i, (im, x, y) in enumerate(parts):
        width = min(w, max(1, round(im.width * scale)))
        height = min(h, max(1, round(im.height * scale)))
        frame = im.resize((width, height), Image.Resampling.NEAREST)
        left = min(w - width, max(0, round(w / 2 - x * width / im.width)))
        sheet.paste(frame, (i % 3 * w + left, i // 3 * h + h - height))
    return sheet


def report(sheet):
    frames = split(sheet)
    width, height = frames[0].size
    warnings = []
    ground = []
    for i, im in enumerate(frames):
        box = im.getchannel("A").getbbox()
        check(box, f"第 {i + 1} 帧为空。")
        ground.append(box[3])
        if box[0] == 0 or box[2] == width or box[1] == 0:
            warnings.append("edge")
    for i in range(0, 12, 3):
        if len({im.tobytes() for im in frames[i : i + 3]}) < 3:
            warnings.append("duplicate")
    if len(set(ground)) > 1:
        warnings.append("drift")
    if any(sheet.getchannel("A").histogram()[1:-1]):
        warnings.append("alpha")
    return dict(
        frame=[width, height],
        frames=12,
        size=list(sheet.size),
        ground=ground,
        warnings=list(dict.fromkeys(warnings)),
        sha256=sha(png(sheet)),
    )


def motion_report(p, a):
    """Measure only visible pixels. A planted foot needs world-space playback."""
    name = a["character"]
    img = sheet_image(p, name)
    single = name.lstrip("!").startswith("$")
    cols, rows = (3, 4) if single else (12, 8)
    w, h = img.width // cols, img.height // rows
    check(w and h and (w * cols, h * rows) == img.size, "角色帧尺寸不整除。")
    count = 1 if single else 8
    indices = [a["characterIndex"]] if "characterIndex" in a else range(count)
    motion = []
    for index in indices:
        check(0 <= index < count, "角色编号超出图集。")
        x, y = (index % 4) * 3 * w, (index // 4) * 4 * h
        actor = img.crop((x, y, x + w * 3, y + h * 4))
        if not actor.getchannel("A").getbbox() and len(indices) > 1:
            continue
        frames = split(actor)
        directions = []
        for i, direction in enumerate(DIRECTIONS):
            poses = frames[i * 3 : i * 3 + 3]
            masks = [
                im.getchannel("A").point(lambda v: 255 if v >= 128 else 0)
                for im in poses
            ]
            boxes = [mask.getbbox() for mask in masks]
            flags = []
            if not all(boxes):
                flags.append("empty_or_translucent")
            if any(b and (not b[0] or not b[1] or b[2] == w) for b in boxes):
                flags.append("edge")
            ground = [b[3] if b else None for b in boxes]
            valid = [v for v in ground if v]
            drift = max(valid) - min(valid) if valid else None
            if drift:
                flags.append("baseline_shift")
            if len({im.convert("RGBa").tobytes() for im in poses}) < 3:
                flags.append("repeated_pose")
            delta = []
            for src, dst in zip(WALK, (*WALK[1:], WALK[0])):
                union = ImageChops.lighter(masks[src], masks[dst]).histogram()[255]
                changed = ImageChops.difference(masks[src], masks[dst]).histogram()[255]
                delta.append(round(100 * changed / union, 1) if union else None)
            changes = dict(
                jumpRiskFrames=[],
                upperMotionFrames=[],
                footMotionFrames=[],
                baselineRiskFrames=[],
            )
            centre = boxes[1]
            if centre:
                left, top, right, bottom = centre
                height = bottom - top
                for j in (0, 2):
                    box = boxes[j]
                    if box is None:
                        continue
                    diff = ImageChops.difference(masks[j], masks[1]).getbbox()
                    if diff is None:
                        continue
                    dx, dy = box[0] - left, box[1] - top
                    # A translation moves opposite bounds together. A raised limb
                    # or changing cape usually changes just one side.
                    if (
                        abs(dx) >= max(2, (right - left) * 0.12)
                        and abs(box[2] - right - dx) <= 1
                    ) or (
                        abs(dy) >= max(2, height * 0.1)
                        and abs(box[3] - bottom - dy) <= 1
                    ):
                        changes["jumpRiskFrames"].append(j + 1)
                    elif box[3] != bottom:
                        changes["baselineRiskFrames"].append(j + 1)
                    elif diff[3] <= top + height * 0.7:
                        changes["upperMotionFrames"].append(j + 1)
                    elif diff[1] >= top + height * 0.7:
                        changes["footMotionFrames"].append(j + 1)
            directions.append(
                dict(
                    **changes,
                    direction=direction,
                    ground=ground,
                    cycleGround=[ground[t] for t in WALK],
                    emptyFrames=[j + 1 for j, b in enumerate(boxes) if b is None],
                    edgeFrames=[
                        j + 1
                        for j, b in enumerate(boxes)
                        if b and (b[0] == 0 or b[1] == 0 or b[2] == w or b[3] == h)
                    ],
                    baselineOffsets=[
                        max(valid) - v if valid and v is not None else None
                        for v in ground
                    ],
                    loopBoundary=dict(
                        source=WALK[-1] + 1,
                        target=WALK[0] + 1,
                        outlineChangePct=delta[-1],
                    ),
                    drift=drift,
                    outlineChangePct=delta,
                    flags=flags,
                )
            )
        motion.append(dict(index=index, directions=directions))
    check(motion, "没有可见角色。")
    return dict(
        character=name,
        frame=[w, h],
        cycle=list(WALK),
        motion=motion,
        scope="alpha_128_pixel_bounds",
    )


def export_pack(sheet, ms=150):
    """Portable input for the upstream build_animation_clips.py."""
    report(sheet)
    _num(ms, 30, 1000)
    out = io.BytesIO()
    data = dict(
        schema=SCHEMAS[0],
        anchor_px=[sheet.width // 6, sheet.height // 4],
        frames=[],
        clips={},
        pixel_art=True,
        sampling="nearest",
    )
    with ZipFile(out, "w", compression=ZIP_DEFLATED) as pack:
        for i, im in enumerate(split(sheet)):
            direction = DIRECTIONS[i // 3]
            name = f"frames/{direction}-{i % 3}.png"
            pack.writestr(name, png(im))
            data["frames"].append(name)
            if i % 3 == 0:
                data["clips"]["walk_" + direction] = dict(
                    frames=[i + j for j in WALK], duration_ms=ms, loop=True
                )
        pack.writestr("clips.json", json.dumps(data, indent=2))
    return out.getvalue()


def sheet_image(p, name):
    check(name in p.sheets, "工程内没有该角色图。")
    rel = ("Graphics/Characters/" if p.legacy else "img/characters/") + name + ".png"
    return load_png(
        io.BytesIO(p.assets[rel]) if rel in p.assets else child(p.root, rel)
    )


def frame_size(p):
    sizes = Counter()
    if not p.demo:
        for name in sorted(p.sheets)[:90]:
            try:
                with Image.open(
                    child(p.root, "img/characters/" + name + ".png"), formats=["PNG"]
                ) as im:
                    cols, rows = (3, 4) if name.lstrip("!").startswith("$") else (12, 8)
                    w, h = im.width // cols, im.height // rows
                    if (
                        w * cols == im.width
                        and h * rows == im.height
                        and 24 <= min(w, h)
                        and max(w, h) <= 192
                    ):
                        sizes[w, h] += 1
            except (OSError, ValueError, Image.DecompressionBombError):
                continue
    return sizes.most_common(1)[0][0] if sizes else (48, 48)


def filename(name):
    check(isinstance(name, str), "请填写文件名。")
    name = name.strip().removesuffix(".png").lstrip("$")
    check(
        0 < len(name) <= 48
        and not re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
        and ".." not in name
        and not name.endswith(".")
        and not name.startswith("!"),
        "请填写有效的角色图名称。",
    )
    return "$" + name


def stage_sheet(p, method, a):
    check(not p.legacy, "请在 MV 或 MZ 工程中添加行走图。")
    name = filename(a["name"])
    rel = "img/characters/" + name + ".png"
    check(
        name.casefold() not in {s.casefold() for s in p.sheets}
        and rel not in p.assets
        and (p.demo or not child(p.root, rel).exists()),
        "行走图已存在，请更换名称。",
    )
    if method == "import_sprite":
        encoded = a["png"]
        check(isinstance(encoded, str) and 0 < len(encoded) <= 3200000, "行走图过大。")
        binary = base64.b64decode(encoded, validate=True)
        sheet = load_png(io.BytesIO(binary), 192 * 192 * 12)
        check(
            72 <= sheet.width <= 576
            and 96 <= sheet.height <= 768
            and sha(binary) == a["digest"],
            "行走图尺寸或校验值无效。",
        )
    else:
        w, h = frame_size(p) if "width" not in a or "height" not in a else (48, 48)
        sheet = render(
            a, _num(a.get("width", w), 24, 192), _num(a.get("height", h), 24, 192)
        )
    info = report(sheet)
    p.assets[rel] = png(sheet)
    p.sheets.append(name)
    return dict(summary=rel, character=name, file=rel, **info)


def snapshot(name, sheet):
    data = png(sheet)
    return dict(
        name=filename(name)[1:],
        png=base64.b64encode(data).decode("ascii"),
        digest=sha(data),
    )
