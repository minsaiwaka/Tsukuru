"""Original paper-doll walk cycles. All poses use the same 24px coordinate system."""

import re
from PIL import Image, ImageDraw, ImageColor, ImageFilter

from .store import check

PRESETS = {
    "courier": dict(
        style="short",
        outfit="jacket",
        accessory="scarf",
        hair="#375a86",
        coat="#347575",
        accent="#f4b444",
        skin="#ffcc9c",
        boots="#744136",
    ),
    "ranger": dict(
        style="ponytail",
        outfit="tunic",
        accessory="satchel",
        hair="#a04833",
        coat="#4c8752",
        accent="#ffc65a",
        skin="#ebad81",
        boots="#684035",
    ),
    "mage": dict(
        style="long",
        outfit="cloak",
        accessory="hood",
        hair="#ddd3fa",
        coat="#584988",
        accent="#66ded4",
        skin="#e4aa85",
        boots="#534162",
    ),
    "sailor": dict(
        style="bob",
        outfit="jacket",
        accessory="cap",
        hair="#593637",
        coat="#345889",
        accent="#f4e6c3",
        skin="#fbc89b",
        boots="#633d3e",
    ),
}
INK = "#201d33"


def ramp(value):
    check(
        isinstance(value, str) and re.fullmatch("#[0-9a-fA-F]{6}", value),
        "颜色格式应为 #RRGGBB。",
    )
    base = ImageColor.getrgb(value)

    def mix(other, t):
        return tuple(round(c * (1 - t) + v * t) for c, v in zip(base, other))

    return mix((31, 21, 62), 0.48), base, mix((255, 232, 177), 0.37)


def pose(options, direction, step):
    """step -1 / 0 / 1. Draw far limbs first, then torso, then near limbs."""
    a = {**PRESETS[options.get("preset", "courier")], **options}
    hd, h, hl = ramp(a["hair"])
    cd, c, cl = ramp(a["coat"])
    ad, z, zl = ramp(a["accent"])
    sd, s, sl = ramp(a["skin"])
    bd, b, bl = ramp(a["boots"])
    style, wear, acc = a["style"], a["outfit"], a["accessory"]
    side = direction in (1, 2)
    back = direction == 3
    if direction == 1:
        step = -step
    bob = int(step != 0)
    # Head and shoulders lift on the passing pose. The planted boot stays still.
    layers = []

    def layer():
        nonlocal pen
        img = Image.new("RGBA", (24, 24))
        layers.append(img)
        pen = ImageDraw.Draw(img)

    pen = None

    def rect(x, y, r, d, color):
        pen.rectangle((x, y + bob, r, d + bob), fill=color)

    def dot(x, y, color):
        pen.point((x, y + bob), fill=color)

    def path(color, *coords):
        pen.line([(x, y + bob) for x, y in coords], fill=color, width=1)

    def poly(color, *coords):
        pen.polygon([(x, y + bob) for x, y in coords], fill=color)

    def boot(x, floor, near):
        y = floor - bob
        rect(x, y - 4, x + 2, y - 2, cd if near else hd)
        rect(x, y - 2, x + 2, y - 1, b if near else bd)
        rect(x, y, x + (3 if side else 2), y, bd)
        rect(x, y - 1, x + (3 if side else 2), y - 1, b if near else bd)
        dot(x + 1, y - 2, bl if near else b)

    layer()
    if wear == "cloak":
        poly(
            cd,
            (8, 11),
            (15, 11),
            (18, 18),
            (16, 18),
            (16, 19),
            (6, 19),
            (6, 17),
            (5, 17),
        )
        rect(7, 18, 15, 18, ad)
    if style == "long":
        rect(6, 7, 16, 14, hd)
        rect(5, 9, 7, 15, hd)
        rect(5, 11, 5, 13, h)
        if not side:
            rect(16, 10, 18, 15, hd)
    if style == "ponytail" and side:
        poly(
            hd,
            (6, 5),
            (4, 5),
            (2, 8),
            (2, 12 + step),
            (2, 14 + step),
            (4, 13 + step),
            (6, 8),
        )
        rect(3, 7, 4, 10 + step, h)
        rect(5, 5, 6, 7, z)
    if acc == "scarf" and side:
        path(ad, (9, 11), (6, 12), (2, 11 + step), (2, 12 + step))
        path(z, (8, 12), (5, 13), (2, 12 + step))
        dot(3, 12 + step, zl)
    layer()
    if side:
        boot(10 - step * 3, 22 - int(step < 0), False)
        boot(10 + step * 3, 22 - int(step > 0), True)
    else:
        boot(8, 22 - int(step < 0), step >= 0)
        boot(13, 22 - int(step > 0), step <= 0)
    layer()
    if side:
        rect(14, 12, 15, 15, cd)
        rect(14, 15, 15, 16, sd)
    x = 9 if side else 8
    right = 15
    rect(x, 11, right, 16, c)
    rect(x, 14, x + 1, 17, cd)
    rect(x + 1, 11, right - 1, 11, cl)
    rect(x, 15, right, 15, bd)
    if not back:
        line = 14 if side else 11
        rect(line, 12, line, 14, cd)
        rect(line, 15, line + 1, 15, z)
        dot(line, 15, zl)
        if wear == "jacket":
            dot(line + 1, 13, z)
            rect(line, 16, line, 17, cd)
    if wear == "tunic":
        rect(x - 1, 16, right + 1, 17, c)
        rect(x - 1, 18, right + 1, 18, ad)
        rect(x + 1, 18, right - 1, 18, z)
    elif wear == "cloak":
        poly(c, (x, 11), (right, 11), (right + 1, 15), (12, 14), (x - 1, 16))
        path(cl, (x, 12), (10, 13), (13, 13))
        if back:
            rect(x, 13, right, 17, c)
    else:
        rect(x, 17, right, 17, cd)
    if side:
        offset = -step * 2
        path(cd, (11, 12), (11 + offset, 15))
        rect(10 + offset, 14, 12 + offset, 15, cd)
        rect(10 + offset, 15, 12 + offset, 15, cl)
        rect(10 + offset, 16, 12 + offset, 17, sd)
        rect(11 + offset, 16, 12 + offset, 16, s)
        rect(10, 12, 12, 13, c)
    else:
        for i, xx in enumerate((6, 16)):
            end = 14 + step * (1 if i else -1)
            rect(xx, 12, xx + 1, end, cd)
            rect(xx, 12, xx + 1, 13, c)
            rect(xx, end, xx + 1, end, cl)
            rect(xx, end + 1, xx + 1, end + 2, sd)
            rect(xx, end + 1, xx + 1, end + 1, s)
    if acc == "satchel":
        path(b, (14, 11), (8, 16))
        rect(7, 15, 10, 18, bd)
        rect(7, 15, 10, 16, b)
        dot(9, 16, z)
    if acc == "scarf":
        rect(8, 10, 15, 12, ad)
        rect(8, 11, 15, 11, z)
        rect(10, 12, 13, 12, z)
        if not side:
            xx = 14 if back else 8
            rect(xx, 12, xx + 1, 14, z)
            dot(xx, 15, ad)
            rect(10, 11, 13, 11, zl)
    layer()
    rect(6, 4, 17, 9, hd)
    rect(7, 3, 16, 10, hd)
    rect(9, 2, 14, 10, hd)
    rect(7, 4, 16, 8, h)
    rect(8, 3, 15, 5, h)
    rect(10, 2, 13, 4, h)
    if not back:
        face = 11 if side else 8
        end = 17 if side else 15
        rect(face, 5, end, 9, sd)
        rect(face + 1, 6, end, 9, s)
        rect(face + 1, 10, end - 1, 10, s)
        rect(face + 2, 9, end - 1, 9, sl)
        for eye in [15] if side else [9, 14]:
            rect(eye, 7, eye, 8, INK)
            dot(eye, 7, "#3e2838")
            dot(eye - 1 if eye < 11 or side else eye + 1, 9, "#ea8868")
        if side:
            dot(17, 8, s)
        else:
            dot(12, 9, "#b8604a")
        rect(7, 5, 12, 5, h)
        rect(8, 5, 9, 6, h)
        rect(11, 5, 11, 6, h)
        rect(13, 5, 14, 5, hd)
        if side:
            rect(8, 6, 11, 9, hd)
            rect(8, 5, 10, 7, h)
            dot(11, 7, h)
            rect(10, 8, 11, 9, sd)
            dot(11, 8, s)
        else:
            rect(7, 6, 7, 8, h)
            rect(16, 5, 16, 8, h)
    else:
        rect(7, 6, 16, 8, h)
        rect(9, 8, 14, 9, h)
        rect(9, 9, 9, 10, hd)
        if style == "ponytail":
            rect(10, 6, 13, 7, z)
            rect(10, 8, 13, 12, hd)
            rect(10 + step, 10, 12 + step, 14, h)
            rect(11 + step, 10, 11 + step, 12, hl)
        if style == "long":
            rect(7, 8, 16, 13, h)
            rect(8, 14, 15, 14, hd)
            rect(8, 9, 8, 12, hl)
            rect(14, 12, 14, 14, hd)
    if style == "bob":
        rect(6, 7, 7, 11, hd)
        rect(6, 6, 6, 9, h)
        if not side:
            rect(16, 7, 17, 11, hd)
        if back:
            rect(7, 9, 16, 11, hd)
    if style == "short":
        dot(6, 3, h)
        rect(10, 2, 11, 2, h)
        dot(15, 2, h)
        dot(5, 6, hd)
    rect(8, 4, 10, 4, hl)
    dot(11, 3, hl)
    dot(14, 4, hl)
    if acc == "cap":
        rect(6, 3, 17, 4, ad)
        rect(7, 3, 16, 3, z)
        rect(9, 2, 14, 3, z)
        rect(9, 2, 11, 2, zl)
        rect(7, 4, 19 if side else 16, 4, cd)
        if not back:
            rect(14 if side else 11, 2, 15 if side else 12, 3, c)
    if acc == "hood":
        path(cd, (6, 10), (5, 8), (5, 4), (9, 2), (14, 2), (18, 4), (18, 8), (17, 10))
        rect(7, 3, 16, 4, c)
        rect(8, 2, 15, 3, c)
        rect(9, 2, 14, 2, cl)
        rect(5, 5, 7, 9, c)
        if not side:
            rect(16, 5, 18, 9, c)
        if back:
            rect(7, 4, 16, 9, c)
            rect(9, 10, 14, 10, cd)
        path(z, (7, 6), (9, 4), (14, 4), (16, 6))
    sprite = Image.new("RGBA", (24, 24))
    for part in layers:
        sprite.alpha_composite(part)
    border = Image.new("RGBA", sprite.size, INK)
    mask = sprite.getchannel("A")
    border.putalpha(mask.filter(ImageFilter.MaxFilter(3)))
    border.alpha_composite(sprite)
    border.paste(
        (0, 0, 0, 0), mask=border.getchannel("A").point(lambda a: 255 if not a else 0)
    )
    return (
        border.transpose(Image.Transpose.FLIP_LEFT_RIGHT) if direction == 1 else border
    )


def render(options, w, h):
    out = Image.new("RGBA", (3 * w, 4 * h))
    side = min(w, h)
    for row in range(4):
        for col in range(3):
            image = pose(options, row, col - 1).resize(
                (side, side), Image.Resampling.NEAREST
            )
            out.paste(image, (col * w + (w - side) // 2, (row + 1) * h - side))
    return out


def parse_options(q):
    """Only used when the user explicitly requests the workshop."""
    opts = {}
    choices = {
        "preset": [
            ("ranger", "游侠|猎人|ranger"),
            ("sailor", "水手|sailor"),
            ("mage", "巫师|法师|mage"),
            ("courier", "信使|邮差|courier"),
        ],
        "style": [
            ("ponytail", "马尾|pony"),
            ("long", "长发|long hair"),
            ("bob", "波波头|齐耳|bob"),
            ("short", "短发|short hair"),
        ],
        "outfit": [
            ("jacket", "外套|夹克|jacket"),
            ("tunic", "束腰|tunic"),
            ("cloak", "披风|斗篷|cloak"),
        ],
        "accessory": [
            ("none", "无配饰|无饰品|no accessory"),
            ("scarf", "围巾|scarf"),
            ("satchel", "挎包|背包|satchel"),
            ("cap", "帽子|cap"),
            ("hood", "兜帽|hood"),
        ],
    }
    for field, values in choices.items():
        for v, rx in values:
            if re.search(rx, q):
                opts[field] = v
                break
    size = re.search(r"(\d{2,3})\s*[x×*]\s*(\d{2,3})", q)
    if size and 24 <= int(size[1]) <= 192 and 24 <= int(size[2]) <= 192:
        opts.update(width=int(size[1]), height=int(size[2]))
    colors = {
        "蓝|blue": "#375a86",
        "黄|金|gold|yellow": "#f4b444",
        "红|red": "#c14d41",
        "绿|green": "#44885b",
        "紫|purple": "#795294",
        "白|white": "#e3e7ed",
        "黑|black": "#29253b",
        "棕|brown": "#864d37",
        "粉|pink": "#e383a0",
    }
    for key, part in (
        ("hair", "头发|短发|长发|发|hair"),
        ("coat", "衣|外套|夹克|披风|斗篷|coat|jacket|cloak"),
        ("accent", "围巾|帽子|scarf|cap"),
        ("boots", "靴|鞋|boots"),
    ):
        for patterns, color in colors.items():
            if re.search(r"(?:" + patterns + r")(?:色的?|的)?\s*(?:" + part + r")", q):
                opts[key] = color
                break
    return opts
