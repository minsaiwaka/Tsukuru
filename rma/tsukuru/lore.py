"""Searchable project memories. All links stay inside the open journal."""

import re
from collections import defaultdict
from dataclasses import dataclass
from html import escape

from .journal import normalize

TOKEN = re.compile(
    r"\[\[([^\[\]\n|]{1,160})(?:\|([^\[\]\n|]{1,160}))?\]\]|(?<!\w)#([\w/-]{1,64})"
)
KINDS = {
    "": ("全部来源", "All sources"),
    "note": ("笔记", "Notes"),
    "fact": ("生效设定", "Active facts"),
    "rules": ("工程约定", "Rules"),
    "lesson": ("经验与反馈", "Feedback"),
    "guide": ("设计参考", "Design guides"),
    "task": ("制作记录", "Task history"),
}


@dataclass(frozen=True)
class Entry:
    key: tuple
    title: str
    body: str
    source: str = ""
    time: int = 0


class Library:
    def __init__(self, data, facts, rules, rows, guides=()):
        self.items = {}
        self.docs = {}
        self.by_title = defaultdict(list)
        self.back = defaultdict(list)
        self.aliases = [tuple(normalize(v) for v in group) for group in data["aliases"]]
        for name, note in data["notes"].items():
            self.add(
                Entry(
                    ("note", name),
                    name,
                    note["text"],
                    source=f"v{note.get('version', 1)}",
                    time=note.get("time", 0),
                )
            )
        for fact in facts["current"]:
            self.add(
                Entry(
                    ("fact", fact["id"]),
                    fact["key"],
                    fact["value"],
                    f"v{fact['version']} · {fact['source']}",
                    fact.get("time", 0),
                )
            )
        for item in data["lessons"]:
            self.add(
                Entry(
                    ("lesson", item["id"]),
                    item["text"][:48],
                    item["text"],
                    item["source"],
                    item.get("time", 0),
                )
            )
        for item in rows:
            if item.get("delivery") in ("已撤销", "已放弃") or (
                item.get("changes") and item.get("delivery") != "已写入"
            ):
                continue
            self.add(
                Entry(
                    ("task", item["sid"], item["id"]),
                    item["title"] or item["excerpt"][:48],
                    item["excerpt"],
                    item.get("delivery", ""),
                    item["at"],
                )
            )
        if rules:
            self.add(Entry(("rules",), "工程约定", rules))
        self.guides = {}
        for key, title, body in guides:
            entry = Entry(("guide", key), title, body)
            self.add(entry)
            self.guides[normalize(title)] = entry.key
        for item in self.items.values():
            seen = set()
            for m in TOKEN.finditer(item.body):
                if not m[1]:
                    continue
                for dest in self.resolve(m[1], item.key):
                    if dest != item.key and dest not in seen:
                        self.back[dest].append(item.key)
                        seen.add(dest)

    def add(self, entry):
        self.items[entry.key] = entry
        self.docs[entry.key] = (
            normalize(entry.title),
            normalize(entry.body + "\n" + entry.source),
        )
        if entry.key[0] in ("note", "fact"):
            self.by_title[normalize(entry.title)].append(entry.key)

    def resolve(self, name, source=None):
        if source and source[0] == "guide":
            dest = self.guides.get(normalize(name))
            return [dest] if dest else []
        return self.by_title.get(normalize(name), [])

    def search(self, query, kind=""):
        terms = []
        for term in dict.fromkeys(normalize(query).split()):
            variants = {term}
            for group in self.aliases:
                if term in group:
                    variants.update(group)
            terms.append(variants)
        result = []
        for key, (title, body) in self.docs.items():
            if key[0] == "guide" and not terms and not kind:
                continue
            if kind and key[0] != kind:
                continue
            score = 0
            for group in terms:
                weight = max(
                    8 if t == title else 4 if t in title else 1 if t in body else 0
                    for t in group
                )
                if not weight:
                    break
                score += weight
            else:
                result.append(
                    (
                        key[0] == "guide",
                        -score,
                        key[0] not in ("note", "fact"),
                        -self.items[key].time,
                        key,
                    )
                )
        return [r[-1] for r in sorted(result)]

    def neighbors(self, key):
        links = set(self.back.get(key, ()))
        links.update(k for k, refs in self.back.items() if key in refs)
        return sorted(links, key=lambda k: (self.items[k].title, k))

    def related(self, query, kind=""):
        """Combine full text and project terminology with explicit graph links."""
        from .memory import rank

        direct = self.search(query, kind)
        if not query.strip():
            return direct
        keys = list(self.docs)
        expanded = [query]
        for group in self.aliases:
            if any(v in normalize(query) for v in group):
                expanded.extend(group)
        ranked = rank(" ".join(expanded), [" ".join(self.docs[k]) for k in keys])
        seeds = [keys[i] for i in ranked[:32]]
        near = [n for k in seeds[:6] for n in self.neighbors(k)]
        return list(
            dict.fromkeys(
                k for k in [*direct, *seeds, *near] if not kind or k[0] == kind
            )
        )

    def render(self, key, tr):
        # Use opaque, local indices. Never render untrusted HTML or load remote resources.
        item = self.items[key]
        actions = []

        def link(label, op, target):
            actions.append((op, target))
            return f'<a style="color:#245e8e;text-decoration:none" href="lore:{len(actions) - 1}">{escape(label)}</a>'

        body = []
        start = 0
        for m in TOKEN.finditer(item.body):
            body.append(escape(item.body[start : m.start()]))
            start = m.end()
            if m[3]:
                body.append(link(m[0], "search", m[0]))
                continue
            name = m[1].strip()
            keys = self.resolve(name, key)
            caption = m[2] or name
            if not name:
                body.append(escape(m[0]))
            elif len(keys) == 1:
                body.append(link(caption, "open", keys[0]))
            elif keys:
                body.append(link(caption, "search", name))
            elif key[0] == "guide":
                body.append(escape(caption))
            else:
                body.append(link(caption + " ＋", "new", name))
        body.append(escape(item.body[start:]))
        text = "".join(body).replace("\n", "<br>")
        title = tr("工程约定", "Rules") if key[0] == "rules" else item.title
        out = [
            f'<p style="font-size:21px;font-weight:600">{escape(title)}</p>',
            f'<p style="line-height:145%">{text}</p>',
        ]
        if self.back.get(key):
            out.append(
                '<hr><p style="color:#777">' + tr("反向链接", "Backlinks") + "</p>"
            )
            for k in self.back[key]:
                out.append("<p>" + link(self.items[k].title, "open", k) + "</p>")
        return "".join(out), actions
