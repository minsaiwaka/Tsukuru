"""Shared, deterministic extraction of request slots. Never rewrite dialogue data."""

import re
from unicodedata import normalize

QUOTES = re.compile(r'["“「『《](.*?)["”」』》]', re.S)
REFERENCE = re.compile(
    r"(开关|变量|switch|variable)\s*#?\s*(\d{1,9})(?!\d)|(?<!\d)(\d{1,9})\s*号\s*(开关|变量)",
    re.I,
)
SPEECH = r"(?:让|叫|请)\s*(?:他|她|它|对方|这位(?:角色|村民)|该角色|这个人|这名NPC)\s*(?:改口|改为|改成|再)?\s*(?:说|讲|回答|回复|回应|道)"
REPLACE_VERB = (
    r"(?:改成|改为|换成|替换为|替换成|对白为|台词为|\bto\b|\bwith\b|" + SPEECH + r")"
)
REPLACEMENT = re.compile(REPLACE_VERB + r'\s*[:：]?\s*[「“"『]([^”」"』]+)', re.I)
EDIT = re.compile(
    r"修改|改为|改成|换成|替换|换掉|改一下|编辑|改写|改.{0,28}(?:对白|台词)|\b(?:change|replace|edit|rewrite|update)\b|"
    + SPEECH,
    re.I,
)
DEST_VERB = re.compile(
    r"(?:改|调|挪|移|换|设|修正|修复|调整|修改|重设|设置|指向|移到|传送|送)(?:成|为|到|至|往|去|向)?\s*[:：]?\s*(?=(?:目标|目的地|落点|地图|M\s*#?\s*\d|\d+\s*号地图|坐标|\(|map\b|[\d]+\s*,))|\b(?:to|into|destination)\s+(?=map\b|m\d|\()",
    re.I,
)
TRANSFER_WRITE = re.compile(
    r"(?:把|将).{1,40}传送(?:到|至|去)|修改|修好|修正|修复|重设|设置|调整|重定向|改|换成|挪到|移到|移至|设为|指向改|改指向|(?:change|set|move|fix|repair|retarget|update|redirect)\b",
    re.I,
)
POINT = re.compile(
    r"(?<![\d.-])(?:x\s*[:=]?\s*)?(-?\d{1,6})\s*[,、]\s*(?:y\s*[:=]?\s*)?(-?\d{1,6})(?![\d.])",
    re.I,
)


def words(text):
    return " ".join(normalize("NFKC", QUOTES.sub(" ", text)).casefold().split())


def reference_ids(text):
    result = []
    for a, b, c, d in REFERENCE.findall(text):
        key = int(b or c)
        kind = "switch" if (a or d).lower() in ("开关", "switch") else "variable"
        if key and (kind, key) not in result:
            result.append((kind, key))
    return result[:12]


def source_and_destination(q):
    """Keep the target map out of source-event matching."""
    if not TRANSFER_WRITE.search(q) or not re.search(
        r"传送|落点|出口|入口|门|transfer|destination|teleport|landing", q, re.I
    ):
        return q, None
    markers = list(DEST_VERB.finditer(q))
    if not markers and POINT.search(q):
        # A named destination can precede the coordinates.
        markers = list(
            re.finditer(
                r"(?:改到|改至|改为|设为|移至|传送到|传送至|调到|\bto\s+)(?=[^,。;()]{1,60}\()",
                q,
                re.I,
            )
        )
    if markers:
        last = markers[-1]
        return q[: last.start()], q[last.end() :]
    return q, None


# A trailing unit applies to every value in the list. Match only after
# masking class and enemy IDs so a comma after the ID can't add a level.
LIST = r"\d{1,4}(?:(?:\s*[,、/和与及]\s*|\s+and\s+)\d{1,4}){0,9}"
LEVELS = re.compile(
    r"(?:等级|级别|\blevels?|\blv\.?)\s*(" + LIST + r")|(?<!\d)(" + LIST + r")\s*级",
    re.I,
)
CLASS = re.compile(r"(?:职业|class)\s*#?\s*(\d+)", re.I)
ENEMY = re.compile(
    r"(?:敌人|敌方|敌方单位|怪物|enemy)\s*#?\s*(\d+)|(?<!\d)(\d+)\s*号(?:敌人|怪物)",
    re.I,
)


def level_list(text):
    masked = CLASS.sub(" ", ENEMY.sub(" ", text))
    return list(
        dict.fromkeys(
            n
            for hit in LEVELS.finditer(masked)
            for n in re.findall(r"\d+", hit[1] or hit[2])
        )
    )
