"""In-process Python engine. Desktop, CLI, web and MCP share this dispatcher."""

from __future__ import annotations

import asyncio
import difflib
import json
import re
from uuid import uuid4

from .catalog import LIVE, data_for, registry, tool, validate
from .journal import Book
from .ask import ask
from .project import Project
from .providers import ENDPOINTS, normalize
from .store import Gate, atomic, base, check, child
from .transfers import review_transfers
from .turn import Turn, pending


class EngineError(ValueError):
    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


class Engine:
    def __init__(self, standalone=False):
        from .player import Player

        self.standalone = standalone
        self.gate = Gate()
        self.session = ""
        self.turn = None
        self.listener = None
        self.player = Player()
        self.project = None
        self.book = None

    @property
    def store(self):
        return self.gate.store

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        await self.player.close()
        self.gate.lock()

    def load(self, root, log=None, focus=None):
        p = Project(root)
        if focus in p.maps:
            p.focus = focus
        for entry in log or []:
            p.stage(entry["name"], entry["args"])
        if self.store and (
            not self.book or not self.project or self.project.root != p.root
        ):
            self.book = Book(self.store, p)
        self.project = p
        return p

    def record(self, p, sid, messages, log):
        row = dict(
            root=p.root,
            messages=messages,
            log=log,
            focus=p.focus,
            bases=p.files,
            title=p.title,
            drafts=p.edits,
        )
        self.store.save(sid, row)
        self.book.index(sid, row, p)
        return dict(
            tasks=[
                dict(
                    sid=sid,
                    title=m.get("title", ""),
                    started=m.get("started", 0),
                    id=m["taskId"],
                    state=m.get("state"),
                )
                for m in messages
                if m.get("taskId")
            ],
            warning="",
            project=p.view(),
        )

    def jobs(self):
        rows = []
        for f in self.store.work.glob("run-*.json"):
            j = self.store.get(f.stem)
            if isinstance(j, dict) and "fingerprint" in j and "evidence" in j:
                rows.append(pending(j))
        return rows

    async def notes(self, name, a):
        notes = self.book.data["notes"]
        if name == "vault_read":
            return dict(name=a["name"], text=notes[a["name"]]["text"][:14000])
        if (
            self.store.get("embedding", {}).get("endpoint")
            and notes
            and not (self.turn and self.turn.api.get("local"))
        ):
            from .embedding import query

            return await query(self.store, self.book, a["query"])
        return dict(matches=self.book.lookup(self.project, "", a["query"])["notes"])

    async def call(self, op, *, _session=None, _active=False, **d):
        try:
            return await self.dispatch(
                op, self.session if _session is None else _session, _active, d
            )
        except EngineError:
            raise
        except (
            KeyError,
            ValueError,
            TypeError,
            IndexError,
            OverflowError,
            ArithmeticError,
            OSError,
            RuntimeError,
        ) as exc:
            raise EngineError(str(exc), getattr(exc, "code", None)) from exc

    async def dispatch(self, op, session, active, d):
        if op == "auth":
            route = d["route"]
            if self.turn and route not in ("/auth/status", "/auth/lock"):
                raise ValueError("任务进行中。")
            result = await asyncio.to_thread(self.gate.auth, route, d["body"], session)
            if result.get("session") or result.get("locked"):
                if self.turn:
                    self.turn.canceled = True
                self.book = None
                self.project = None
                self.turn = None
                self.session = result.get("session", "")
                await self.player.close()
            return result
        if not self.standalone:
            try:
                ticket = self.gate.ping(session, active, bool(self.turn))
            except ValueError as e:
                raise EngineError("账户已锁定。", "LOCKED") from e
            if op == "ping":
                return ticket
        p = self.project
        name = d.get("name")
        a = d.get("args", {})
        if op == "open":
            p = self.load(d.get("root", ""), focus=d.get("focus"))
            return p.info() if self.standalone else p.view()
        if op == "ask":
            from .run_context import live_history

            if d.get("history"):
                d = dict(d, history=live_history(p, d["history"]))
            return await asyncio.to_thread(
                ask, p, aliases=self.book.data["aliases"] if self.book else (), **d
            )
        if op == "transfers":
            return await asyncio.to_thread(review_transfers, p, full=True)
        if op == "rows":
            return list(p.rows())
        if op == "design":
            return data_for(p, name, a)
        if op == "tools":
            return [
                r
                for k, r in registry(p).items()
                if k not in ("vault_read", "vault_search")
            ]
        if op in ("inspect", "invoke"):
            check(name not in LIVE and not name.startswith("vault_"), "请从桌面运行。")
            if op == "invoke":
                r = registry(p)[name]
                validate(r["parameters"], a)
            else:
                check(
                    not name.startswith(("draft_", "revise_", "stage_")), "仅限检查。"
                )
            return await asyncio.to_thread(tool, p, name, a)
        check(not self.standalone, "该命令需要本地账户。")
        if op == "init":
            await asyncio.to_thread(self.store.checkpoint)
            return dict(
                accountBase=str(base()),
                tasks=[],
                paused=self.jobs(),
                native=self.player.detect(),
                providers=ENDPOINTS,
            )
        if op == "move_candidate":
            return self.book.moved_from(self.project)
        if op == "resolve_move":
            return self.book.resolve_move(self.project, d["source"], d["confirm"])
        if op == "read":
            return self.store.get(d["key"], d.get("fallback"))
        if op == "save":
            return self.store.save(d["key"], d["value"])
        if op == "clear":
            return self.store.remove("run-" + d["sid"])
        if op == "restore":
            row = self.store.get(d["id"])
            check(row, "会话不存在。")
            saved = self.load(row["root"], focus=row.get("focus"))
            log = row.get("log", [])
            conflict = False
            if log:
                try:
                    check(row.get("bases") == saved.files, "版本冲突。")
                    self.load(saved.root, log, saved.focus)
                except (ValueError, IndexError, KeyError, TypeError):
                    log = []
                    conflict = True
            return dict(
                project=self.project.view(),
                messages=row["messages"],
                log=log,
                conflict=conflict,
                drafts=row.get("drafts", []),
            )
        if op == "reload":
            return self.load(p.root, d.get("log"), p.focus).view()
        if op == "stamp":
            return p.stamp()
        if op == "snapshot":
            return dict(
                **p.view(),
                production=self.book.view(p, d["sid"]),
                account=self.store.get("profile"),
                facts=self.book.facts(),
                language=d["language"],
                journal=self.book.data,
                threads=d["threads"],
                tasks=d["tasks"],
            )
        if op == "record":
            return self.record(p, **d)
        if op == "batch":
            from .taskplan import stage_dialogues

            entries = d["log"][len(p.edits) :]
            check(
                all(x["name"] == "revise_dialogue" for x in entries), "请核对对白修改。"
            )
            candidate = stage_dialogues(p, [x["args"] for x in entries])
            result = self.record(candidate, **d)
            self.project = candidate
            return result
        if op in ("commit", "retarget", "manual"):
            if op != "commit":
                candidate = p.fork()
                entry = d["log"][-1]
                method, args = entry["name"], entry["args"]
                check(
                    method
                    in (
                        "revise_event",
                        "revise_dialogue",
                        "draft_event",
                        "import_sprite",
                        "draft_native_plugin",
                        "draft_game_ui",
                        "revise_plugin",
                        "stage_plugin_command",
                    ),
                    "不支持此操作。",
                )
                if method != "import_sprite":
                    public = dict(args)
                    if method == "draft_game_ui" and op == "manual":
                        public.pop("_images", None)
                    validate(registry(p)[method]["parameters"], public)
                if method == "draft_event" and len(d["log"]) > 1:
                    prior = d["log"][-2]
                    if (
                        prior["taskId"] == entry["taskId"]
                        and prior["name"] == "import_sprite"
                    ):
                        added = candidate.stage("import_sprite", prior["args"])
                        check(
                            added["character"] == args.get("character")
                            and not args.get("characterIndex"),
                            "角色图与事件不一致。",
                        )
                if method == "draft_event":
                    from .routes import Grid
                    from .transfers import landing

                    check(
                        args["type"] == "npc"
                        and args["name"].strip()
                        and args["text"].strip(),
                        "请填写角色名和对白。",
                    )
                    grid = Grid(p, args["mapId"], sparse=True)
                    xy = args["x"], args["y"]
                    check(
                        [args["mapId"], *xy] != p.start
                        and landing(grid, *xy) in ("clear", "unknown_tile"),
                        "请选择可以放置角色的空格。",
                    )
                    if args.get("character"):
                        check(
                            args["character"] in candidate.sheets
                            and 0 <= args.get("characterIndex", 0) <= 7,
                            "请选择工程内的行走图。",
                        )
                candidate.stage(method, args)
                if op == "manual" and p.legacy:
                    candidate.outputs()
            else:
                candidate = self.turn.p
            result = self.record(candidate, **d)
            self.project = candidate
            return result
        if op == "production":
            return self.book.update(p, {**d["body"], "sid": d["sid"]})
        if op == "focus":
            p.map(d["mapId"])
            p.focus = d["mapId"]
            return
        if op == "models":
            return True
        if op == "live":
            return self.player.state()
        if op == "detect":
            return self.player.detect()
        if op == "create":
            return await self.player.create(d["root"], d.get("version") or "MV")
        if op in ("editor", "play", "editorPlay"):
            return await self.player.invoke(
                p,
                "editor"
                if op == "editor"
                else "rgss_playtest"
                if p.legacy
                else "live_start",
                {},
            )
        if op == "cell":
            return tool(p, "inspect_cell", d)
        if op == "diff":
            result = []
            # The bundled example has no project directory. Compare to the
            # pristine sample so the preview includes removed lines as well.
            baseline = Project() if p.demo else None
            for f, b in sorted(p.outputs().items()):
                old = p.original(f)
                if (
                    baseline is not None
                    and f.startswith("data/")
                    and f.endswith(".json")
                ):
                    key = f[5:-5]
                    original = (
                        baseline.maps.get(int(key[3:]))
                        if re.fullmatch(r"Map\d+", key)
                        else baseline.db.get(key)
                    )
                    if original is not None:
                        old = json.dumps(original).encode()
                if f.endswith((".json", ".md", ".js")):

                    def lines(v):
                        if not v:
                            return []
                        return (
                            json.dumps(json.loads(v), ensure_ascii=False, indent=2)
                            if f.endswith(".json")
                            else v.decode("utf8")
                        ).splitlines()

                    diff = "\n".join(
                        difflib.unified_diff(
                            lines(old), lines(b), fromfile=f, tofile=f, lineterm=""
                        )
                    )
                else:
                    diff = f"{f}   {len(old)} → {len(b)} bytes"
                result.append(diff)
            return "\n".join(result)
        if op in ("export", "apply"):
            check(d["rev"] == p.rev, "工程版本已变化。")
            return p.save(self.store, op == "apply")
        if op == "deliver":
            msg = d["message"]
            ok = False
            if (
                msg["state"] == "已完成"
                and not p.demo
                and not any(f.endswith(".js") for f in p.assets)
                and not any(row["name"] == "stage_plugin_command" for row in p.edits)
            ):
                try:
                    msg.update(
                        folder=p.save(self.store, True),
                        delivery="已写入",
                        verification="已写入",
                    )
                    ok = True
                except (ValueError, OSError) as e:
                    msg.update(delivery="草稿", state="未完成", verification="待确认")
                    msg["content"] += "\n未写入工程。请检查备份和工程状态。\n" + str(e)
            return dict(ok=ok, message=msg)
        if op == "backup_list":
            from .transactions import catalog

            return catalog(self.store, p)
        if op == "restore_backup":
            from .transactions import preview

            return preview(self.store, p, **d)
        if op == "deliveries":
            return [
                f.parent.relative_to(self.store.root).as_posix()
                for f in (self.store.root / "output").glob("*/review.json")
            ]
        if op == "release":
            folder = d["folder"]
            check(re.fullmatch("output/[a-f0-9]{32}", folder), "无效的交付编号。")
            target = child(base(), "exports/" + folder[7:])
            if target.exists():
                target = child(
                    base(),
                    "exports/" + folder[7:] + "-" + uuid4().hex[:8],
                )
            report = json.loads(self.store.read(folder + "/review.json"))
            for key in report["files"]:
                for prefix in ("before/", "after/"):
                    rel = folder + "/" + prefix + key
                    if child(self.store.root, rel).is_file():
                        atomic(child(target, prefix + key), self.store.read(rel), True)
            return str(target)
        if op == "start":
            check(not self.turn, "另一个任务正在执行。")
            self.turn = Turn(self, **d)
            return
        t = self.turn
        if op == "launch":
            return t.api
        if op == "begin":
            return t.state()
        if op == "accept":
            return t.accept(d["message"])
        if op == "normalize":
            return normalize(t.api["protocol"], d["raw"])
        if op == "shrink":
            return t.shrink()
        if op == "prepare":
            return await t.prepare_request()
        if op == "next":
            return await t.next()
        if op == "notify":
            t.emit(d)
            return
        if op == "usage":
            v = d.get("usage") or {}
            inp = v.get(
                "prompt_tokens", v.get("input_tokens", v.get("promptTokenCount"))
            )
            out = v.get(
                "completion_tokens",
                v.get("output_tokens", v.get("candidatesTokenCount")),
            )
            t.j["readings"].append(
                dict(
                    input=inp,
                    output=out,
                    total=v.get(
                        "total_tokens",
                        v.get(
                            "totalTokenCount",
                            inp + out
                            if type(inp) is int and type(out) is int
                            else None,
                        ),
                    ),
                )
            )
            return
        if op == "pause":
            t.paused = True
            return
        if op == "steer":
            t.j["steering"].append(d["text"])
            t.j["steered"] = True
            return
        if op == "stop":
            if t:
                t.canceled = True
            return
        if op == "finish":
            return t.finish(d["stamp"])
        if op == "failure":
            if d["pause"] and not d["canceled"] and not t.j["effect"]:
                t.save()
                return dict(paused=pending(t.j))
            return dict(pair=t.pair(d["error"]))
        if op == "end":
            self.turn = None
            return
        if op == "abandon":
            return [dict(role="assistant", content="已放弃暂停任务。")]
        raise ValueError("未知操作 " + op)
