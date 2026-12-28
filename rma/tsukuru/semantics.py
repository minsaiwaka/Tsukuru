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
    r"(?:(?:新内容|新台词|新对白)(?:是|为)|"
    r"(?:换台词|换对白|改成|改为|换成|换为|换作|更新为|变更为|写为|写成|改写成|改写为|改作|设为|设成|调整为|替换为|替换成|对白为|台词为|\bto\b|\bwith\b|"
    + SPEECH
    + r"))"
)
REPLACEMENT = re.compile(
    REPLACE_VERB + r'\s*[:：]?\s*[「“"『]([^”」"』]+)[”」"』]', re.I
)
PREFIX_LITERAL = re.compile(
    r'(?:用|拿|使用)\s*[「“"『]([^”」"』]+)[”」"』]\s*(?:来)?(?:替换|换掉|代替)'
)
EDIT = re.compile(
    r"换台词|换对白|修改|更新|变更|改为|改成|换成|换为|换作|写为|写成|台词为|对白为|改作|设为|设成|调整为|替换|换掉|改一下|编辑|改写|改.{0,28}(?:对白|台词)|\b(?:change|replace|edit|rewrite|update)\b|"
    + SPEECH,
    re.I,
)
DEST_VERB = re.compile(
    r"(?:改|调|挪|移|替换|换|设|修到|修至|修正|修复|调整|修改|重设|设置|设在|落在|指向|移到|变更|更新|传送(?:目的地|目标|落点)?|传到|送)(?:成|为|到|至|往|去|向)?\s*[:：]?\s*(?=(?:目标|目的地|落点|地图|M\s*#?\s*\d|\d+\s*号地图|坐标|\(|map\b|[\d]+\s*,))|\b(?:to|into|destination)\s+(?=map\b|m\d|\()",
    re.I,
)
TRANSFER_WRITE = re.compile(
    r"(?:把|将).{1,40}(?:传送(?:到|至|去)|送往)|传到|修改|修好|修到|修至|修正|修复|重设|设置|调整|调到|重定向|更新|变更|改|替换为|替换成|换为|换成|挪到|移到|移至|设为|指向改|改指向|(?:change|set|move|fix|repair|retarget|update|redirect)\b",
    re.I,
)
POINT = re.compile(
    r"(?<![\d.-])(?:(?:x|横坐标)\s*[:=]?\s*)?(-?\d{1,6})\s*[,、]\s*(?:(?:y|纵坐标)\s*[:=]?\s*)?(-?\d{1,6})(?![\d.])",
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


CORRECTION = re.compile(
    r"(?:等等[,， ]*最后|不对|讲错了?|说错了?|搞错了?|口误|改一下主意|改主意了?|写错了?|更正(?:一下)?|纠正(?:一下)?|改口|弄错了|应该是|正确的是|以最后.{0,4}为准|\b(?:actually|correction|instead)\b)",
    re.I,
)


def source_and_destination(q):
    """Keep the target map out of source-event matching."""
    if not TRANSFER_WRITE.search(q) or not re.search(
        r"传送|传到|落在|落点|出口|入口|门|目标(?=.{0,8}(?:地图|[mM]\d))|transfer|destination|teleport|landing",
        q,
        re.I,
    ):
        return q, None
    markers = list(DEST_VERB.finditer(q))
    if not markers and POINT.search(q):
        markers = list(
            re.finditer(
                r"(?:传送|落点|目的地|出口)\s*[,;:]\s*(?:去|到|至|往|通往|前往|目标|目标为|目的地)\s*(?=地图|m\d|map\b)",
                q,
                re.I,
            )
        )
    if not markers and POINT.search(q):
        # A named destination can precede the coordinates.
        markers = list(
            re.finditer(
                r"(?:改到|改至|改为|设为|移至|传送到|传送至|调到|\bto\s+)(?=[^,。;()]{1,60}\()",
                q,
                re.I,
            )
        )
    if len(markers) > 1 and (pair := POINT.search(q)):
        # A stat assignment followed by a comma can look like the start of
        # coordinates. Prefer the verb in the clause containing the first pair.
        local = [
            m
            for m in markers
            if m.end() <= pair.start()
            and not re.search(r"[,;。!?]", q[m.end() : pair.start()])
        ]
        if len(local) == 1:
            markers = local
    if markers:
        # Keep the original source. Competing destinations must be resolved
        # explicitly, never by silently selecting the last pair of coordinates.
        first = markers[0]
        return q[: first.start()], q[first.end() :]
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
    r"(?:敌人|敌方单位|敌方|怪物|enemy)\s*(?:(?:编号|id)\s*[:：]?)?\s*#?\s*(\d+)|(?<!\d)(\d+)\s*号(?:敌人|怪物)",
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


def bound_reference(part, context, instruction, source):
    """Resolve an elliptical read from this utterance only, never an edit.

    An isolated subquestion can omit a shared subject. A different explicit
    reference, ambiguity or an incomplete match must not inherit a target.
    """

    def uncertain(obj):
        return any(
            obj.get(k)
            for k in (
                "missingEvent",
                "missingMaps",
                "partial",
                "ambiguous",
                "multiple",
                "missingTargets",
                "unresolvedStep",
                "followUp",
            )
        )

    if uncertain(part):
        return
    if part.get("subject"):
        return part["subject"]
    if uncertain(context) or any(
        part.get(k) for k in ("matches", "mapIds", "eventIds")
    ):
        return
    ref = context.get("subject")
    if not ref or instruction.count(source) != 1 or not ref.get("name"):
        return
    if words(ref["name"]) not in words(instruction):
        return
    return ref
