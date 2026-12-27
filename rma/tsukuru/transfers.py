"""Project-wide transfer inventory and static landing checks."""

from collections import Counter, defaultdict

from .routes import Grid

ERRORS = {"malformed", "missing_map", "out_of_bounds", "missing_start"}
PAGE_SIZE = 40


def landing(grid, x, y):
    """Inspect a destination under the initial event state, without running scripts."""
    xy = x, y
    if not grid.inside(xy):
        return "out_of_bounds"
    key = grid.index(xy)
    if key in grid.busy:
        return "occupied"
    mask = grid.mask[key]
    if mask is None:
        return "unknown_tile"
    if mask == 15:
        return "blocked"
    if xy in grid.hazards:
        return "touch_transfer"
    if any(dest != xy for _, dest in grid.exits(xy)):
        return "clear"
    for d in (2, 4, 6, 8):
        dest = grid.step(xy, d)
        if grid.inside(dest) and grid.mask[grid.index(dest)] is None:
            return "unknown_tile"
    return "no_exit"


def sources(p):
    for mid in sorted(p.maps):
        for event in filter(None, p.maps[mid]["events"]):
            for idx, page in enumerate(event["pages"], 1):
                yield (
                    mid,
                    dict(
                        mapId=mid,
                        eventId=event["id"],
                        page=idx,
                        name=event["name"][:80],
                    ),
                    page["list"],
                )
    for cid, event in enumerate(p.common):
        if event and cid:
            yield (
                ("common", cid),
                dict(commonId=cid, name=event.get("name", "")[:80]),
                event.get("list", []),
            )


def reachable(edges, start):
    seen = {start}
    todo = [start]
    while todo:
        for other in edges.get(todo.pop(), ()):
            if other not in seen:
                seen.add(other)
                todo.append(other)
    return seen


def review_transfers(p, offset=0, *, full=False):
    # A single node per common event handles nested calls and cycles. An
    # uncalled common event is inspected but adds no path from a map.
    forward = defaultdict(set)
    reverse = defaultdict(set)
    landings = defaultdict(list)
    rows = []

    def link(src, dest):
        forward[src].add(dest)
        reverse[dest].add(src)

    for src, where, commands in sources(p):
        for line, command in enumerate(commands, 1):
            args = command.get("parameters")
            if (
                command["code"] == 117
                and isinstance(args, list)
                and args
                and type(args[0]) is int
                and args[0] > 0
            ):
                link(src, ("common", args[0]))
            if command["code"] != 201:
                continue
            row = dict(**where, line=line, status="malformed")
            rows.append(row)
            if (
                not isinstance(args, list)
                or len(args) < 4
                or not all(type(v) is int for v in args[:4])
            ):
                continue
            mode, mid, x, y = args[:4]
            if mode == 1:
                row.update(status="variable", variableIds=[mid, x, y])
                continue
            if mode != 0:
                continue
            row["target"] = [mid, x, y]
            if mid not in p.maps:
                row["status"] = "missing_map"
            elif not (0 <= x < p.maps[mid]["width"] and 0 <= y < p.maps[mid]["height"]):
                row["status"] = "out_of_bounds"
            else:
                link(src, mid)
                landings[mid].append(row)

    for mid, items in landings.items():
        grid = Grid(p, mid, sparse=True)
        for row in items:
            row["status"] = landing(grid, *row["target"][1:])

    count = len(rows)
    start = p.start[0]
    if type(start) is not int or start not in p.maps:
        rows.append(dict(status="missing_start"))
    else:
        outbound = reachable(forward, start)
        inbound = reachable(reverse, start)
        for mid in sorted(p.maps):
            if mid not in outbound or mid not in inbound:
                rows.append(
                    dict(
                        mapId=mid,
                        name=p.name(mid)[:80],
                        status="no_path" if mid not in outbound else "no_return",
                    )
                )

    totals = Counter(r["status"] for r in rows)
    errors = sum(totals[s] for s in ERRORS)
    for row in rows:
        status = row["status"]
        row["level"] = (
            "ok" if status == "clear" else "error" if status in ERRORS else "warning"
        )
    rows.sort(key=lambda r: {"error": 0, "warning": 1, "ok": 2}[r["level"]])
    end = len(rows) if full else offset + PAGE_SIZE
    return dict(
        scope="static_transfers",
        startMapId=start,
        maps=len(p.maps),
        transfers=count,
        errors=errors,
        warnings=len(rows) - errors - totals["clear"],
        counts=dict(totals),
        count=len(rows),
        rows=rows[offset:end],
        next=end if end < len(rows) else None,
    )
