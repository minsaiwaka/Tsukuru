"""Per-project retrieval. Source material stays in the encrypted workspace."""

import re
import unicodedata
from collections import Counter
from math import log1p


def tokens(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    for word in re.findall(r"[一-鿿぀-ヿ가-힣]+|[^\W_]+", text):
        if re.search(r"[一-鿿぀-ヿ가-힣]", word):
            if len(word) == 1:
                yield word
            for i in range(len(word) - 1):
                yield word[i : i + 2]
        else:
            yield word


def rank(query, documents):
    """BM25 ranking, with short CJK n-grams and exact identifier matching."""
    terms = set(tokens(query))
    for group in (
        ("路线", "路程", "几步", "多少格", "怎么走"),
        ("传送", "落点", "送到", "目的地"),
        ("血量", "生命值", "生命上限"),
        ("车票", "乘车凭证", "乘车券"),
        ("金币", "金钱", "货币"),
        ("传送", "场所移动", "转移玩家"),
        ("角色", "队员", "伙伴"),
        ("对白", "台词", "对话"),
    ):
        if any(word in query for word in group):
            for word in group:
                terms.update(tokens(word))
    if not terms or not documents:
        return []
    # A one-character place or character name can be embedded in a longer CJK word.
    single = [t for t in terms if re.fullmatch(r"[一-鿿぀-ヿ가-힣]", t)]
    counts = []
    for doc in documents:
        count = Counter(tokens(doc))
        if single:
            normalized = unicodedata.normalize("NFKC", doc).casefold()
            for t in single:
                count[t] = normalized.count(t)
        counts.append(count)
    freq = Counter(t for c in counts for t in c.keys() & terms)
    lengths = [sum(c.values()) for c in counts]
    n = len(documents)
    avg = sum(lengths) / n or 1
    weights = {t: log1p((n - df + 0.5) / (df + 0.5)) for t, df in freq.items()}
    scores = []
    for i, c in enumerate(counts):
        penalty = 1.2 * (0.25 + 0.75 * lengths[i] / avg)
        score = sum(
            weights[t] * 2.2 * c[t] / (c[t] + penalty) for t in c.keys() & terms
        )
        if score:
            scores.append((i, score))
    return [i for i, _ in sorted(scores, key=lambda p: -p[1])]


def fuse(*orders):
    scores = Counter()
    for order in orders:
        for i, key in enumerate(order, 1):
            scores[key] += 1 / (60 + i)
    return [k for k, _ in scores.most_common()]


def recall(entries, query, continuing=False, limit=5):
    # Source selection and per-object drift checks are performed against the live project.
    eligible = [
        e
        for e in entries
        if e.get("delivery") not in ("已撤销", "已放弃")
        and (not e.get("changes") or e.get("delivery") == "已写入")
    ]
    eligible.sort(key=lambda row: -row["at"])
    docs = [
        e["title"] + " " + e.get("artifacts", "") + " " + e["excerpt"] for e in eligible
    ]
    lexical = rank(query, docs)
    candidates = fuse(lexical, range(min(2, len(docs))) if continuing else [])
    result = []
    seen = set()
    for i in candidates:
        row = eligible[i]
        if row["id"] in seen:
            continue
        seen.add(row["id"])
        result.append(
            {
                "task": row["id"],
                "at": row["at"],
                "delivery": row.get("delivery") or "参考",
                "note": row["excerpt"][:480],
            }
        )
        if len(result) >= limit:
            break
    return result


def hybrid_notes(payload, args):
    chunks = payload["chunks"]
    dense = sorted(range(len(chunks)), key=lambda i: -chunks[i]["score"])
    lexical = rank(args["query"], [c["name"] + " " + c["text"] for c in chunks])
    return [
        {
            "name": chunks[i]["name"],
            "line": chunks[i]["line"],
            "score": chunks[i]["score"],
            "excerpt": chunks[i]["text"][:390],
        }
        for i in fuse(dense, lexical)[:6]
    ]


def excerpt(text, query, size=600):
    """Keep the matching passage, even when the note is longer than the prompt budget."""
    if len(text) <= size:
        return text
    stride = max(1, size // 2)
    starts = list(range(0, len(text) - size, stride)) + [len(text) - size]
    spans = [text[i : i + size] for i in starts]
    order = rank(query, spans)
    return spans[order[0] if order else 0]


def locate(key, query):
    """Find literal keys or question spans for qualified attributes."""
    key = unicodedata.normalize("NFKC", key).casefold()
    q = unicodedata.normalize("NFKC", query).casefold()
    pos = q.find(key)
    if pos >= 0:
        return pos
    for suffix, question in (
        ("姓名", "名字|姓名|名叫|叫什么|叫啥"),
        ("名字", "名字|姓名|名叫|叫什么|叫啥"),
        ("名称", "名称|名字|叫什么"),
        ("地点", "地点|哪里|哪儿|何处"),
        ("编号", "编号|几号|多少号"),
    ):
        if key.endswith(suffix) and len(key) > len(suffix):
            for match in re.finditer(re.escape(key[: -len(suffix)]), q):
                if re.match(
                    r"(?:的|最终|最后|现在|是|在|确认的|定的|叫|叫做|什么){0,5}(?:"
                    + question
                    + r")",
                    q[match.end() :],
                ):
                    return match.start()
    return -1


def requested_decisions(values, query):
    selected = []
    for item in values:
        pos = locate(item["key"], query)
        if pos >= 0:
            selected.append(dict(item, questionOffset=pos))
    return sorted(selected, key=lambda v: v["questionOffset"])


def select_decisions(values, query, limit=16):
    """Prefer explicit references, then relevant facts and recent confirmations."""
    rows = list(values)
    if len(rows) <= limit:
        return rows
    q = unicodedata.normalize("NFKC", query).casefold()
    exact = [i for i in reversed(range(len(rows))) if locate(rows[i]["key"], q) >= 0]
    matches = rank(query, [v["key"] + " " + v["value"] for v in rows]) if q else []
    chosen = list(dict.fromkeys([*exact, *matches, *reversed(range(len(rows)))]))[
        :limit
    ]
    return [rows[i] for i in sorted(chosen)]
