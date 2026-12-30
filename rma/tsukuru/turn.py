"""Model turns with write isolation and a durable checkpoint between tools."""

from __future__ import annotations

from copy import deepcopy

from . import (
    steering,
    tool_runtime,
    turn_actions,
    turn_context,
    turn_request,
    turn_review,
)
from .catalog import registry
from .execution import (
    BATCH,
    LOOKUPS,
    agenda,
    batch_schema,
    eligible,
    schedule,
)
from .journal import proof
from .orchestration import (
    FORGE_TOOLS,
    restricted,
)
from .providers import configure
from .run_context import compact
from .store import check, dump, now
from .taskplan import check_row, dialogue_rows, gaps


class Pause(ValueError):
    code = "CHECKPOINT_PAUSE"


def pending(j):
    return {
        k: j[k]
        for k in (
            "id",
            "sid",
            "root",
            "provider",
            "model",
            "started",
            "text",
            "readings",
            "assignment",
            "effect",
        )
    }


class Turn:
    def __init__(self, engine, body, sid, language, log, memory, history, **unused):
        self.e = engine
        self.p = engine.project.fork()
        self.book = engine.book
        self.b = body
        self.sid = sid
        self.language = language
        self.api = configure(body)
        self.token = body.get("key", "")
        self.paused = False
        self.canceled = False
        self.key = "run-" + sid
        self.limit = min(body.get("requestLimit", 36), 36)
        self.round = 0
        self.base = len(log)
        self.reduced = False
        self.read_only = body.get("readOnly") is True or self.p.version == "VX"
        self.live = not self.read_only and body.get("allowPlay") is True
        turn_context.initialize(self, engine, body, sid, language, log, memory, history)

    def configure_forge(self, understanding, stage):
        self.set_forge(
            "forge" in understanding.get("intents", [])
            or bool(set((stage or {}).get("requires", [])).intersection(FORGE_TOOLS))
        )

    def set_forge(self, enabled):
        if enabled:
            self.defs = registry(self.p, True, self.live)
        else:
            for name in FORGE_TOOLS:
                self.defs.pop(name, None)

    def align_tools(self):
        from .questflow import extend_schema

        if "draft_quest" in self.defs:
            self.defs["draft_quest"] = extend_schema(self.defs["draft_quest"])
        self.defs.pop(BATCH, None)
        if eligible(self.j):
            self.defs[BATCH] = batch_schema()
        # The normal creation tool replaces a whole enemy. A scoped stat request
        # exposes only the fields needed to patch an existing record.
        if "draft_foe" not in self.defs:
            return
        if not any(
            r["tool"] == "draft_foe" and r.get("goal") for r in self.j.get("work", [])
        ):
            if getattr(self, "scoped_foe", False):
                self.defs["draft_foe"] = registry(self.p, True, self.live)["draft_foe"]
                self.scoped_foe = False
            return
        self.scoped_foe = True
        schema = deepcopy(self.defs["draft_foe"])
        schema["description"] = (
            "调整指定敌人的八项参数，按 steps 中的 enemyId、name 和 params 提交。"
        )
        schema["parameters"]["required"] = ["enemyId", "name", "params"]
        schema["parameters"]["properties"] = {
            k: v
            for k, v in schema["parameters"]["properties"].items()
            if k in ("enemyId", "name", "params")
        }
        self.defs["draft_foe"] = schema

    def save(self):
        self.j["rev"] = self.p.rev
        self.e.store.save(self.key, self.j)

    def emit(self, event):
        self.j["timeline"].append({**event, "at": now()})
        if self.e.listener:
            self.e.listener(event)

    def state(self):
        if self.canceled:
            raise ValueError("已停止。")
        if self.paused:
            raise Pause("已暂停。")
        return dict(pending=bool(self.j["pending"]), done=self.j["answer"] is not None)

    def shrink(self):
        check(not self.reduced, "上下文仍然过长，请缩小任务范围。")
        self.reduced = True
        self.j["reduced"] = True
        self.save()

    async def prepare_request(self):
        """Resolve deterministic project reads before asking the model to decide."""
        for _ in range(4):
            await self._observe()
            if (
                not self.j["steering"]
                and not self.j["assignment"]
                and self.j["understanding"].get("clarification")
                and not self.j["work"]
                and not self.j["pending"]
                and len(self.j["log"]) == self.base
            ):
                self.accept(dict(role="assistant", content=""))
                return None
            if not self.j["steering"]:
                return self.wire()
            self.round -= 1
        raise Pause("指令持续变化，请确认最新要求后继续。")

    async def _observe(self):
        self.prepare(refresh=False)
        from .progress import recheck_condition

        recheck_condition(self)
        await self.refresh_reads()

    async def refresh_reads(self):
        j = self.j
        for step in agenda(self.p, j).steps[:12]:
            row = j["work"][step["id"] - 1]
            self.state()
            name, args = row["tool"], row["args"]
            if j["steering"] or len(j["trace"]) >= 240:
                break
            if name not in LOOKUPS or name not in self.defs:
                continue
            if step["status"] != "missing":
                continue
            if any(
                o["revision"] == self.p.rev and o["row"] == row and not o.get("failed")
                for o in j.get("observations", [])
            ):
                continue
            # One fresh observation may supersede a failed read. Charge it
            # to the bound row, independent of other steps using the tool.
            attempts = sum(
                r["tool"] == name
                and r["revision"] == self.p.rev
                and r.get("args") == args
                and bool(r.get("error"))
                for r in j["evidence"]
            )
            if attempts >= 2:
                continue
            try:
                result = await self.read_with_retry(name, args)
            except PermissionError:
                raise ValueError("工程文件读取权限不足。") from None
            except (
                ValueError,
                KeyError,
                IndexError,
                TypeError,
                OSError,
                RuntimeError,
                ArithmeticError,
            ) as exc:
                result = dict(
                    error="工程文件读取失败，请核对文件状态。"
                    if isinstance(exc, OSError)
                    else str(exc)[:220]
                )
            self.state()
            if j["steering"]:
                break
            r, result = await tool_runtime.collect(self, name, args, result, row)
            data = compact(result, 1600)
            trace = dict(
                type="step",
                tool=name,
                error=bool(result.get("error")),
                summary=r["reason"] or name,
                detail=dump(data),
                args=args,
            )
            j["trace"].append(trace)
            self.emit(trace)
            self.save()

    async def read_with_retry(self, name, args):
        try:
            result = await self.dispatch(name, args)
        except ValueError as exc:
            # Retry a bound, validated local lookup once. Never retry a
            # permission/subclass denial or an unvalidated model argument.
            if not (
                type(exc) is ValueError
                and self.api.get("qwenLocal")
                and name in LOOKUPS
                and not self.j["steering"]
                and any(s["tool"] == name and s["args"] == args for s in self.j["work"])
            ):
                raise
            from .catalog import validate

            validate(self.defs[name]["parameters"], args)
            self.state()
            result = dict(await self.dispatch(name, args), retried=True)
        except OSError as exc:
            self.state()
            if (
                isinstance(exc, PermissionError)
                or name not in LOOKUPS
                or self.j["steering"]
            ):
                raise
            result = dict(await self.dispatch(name, args), retried=True)
        return result

    def wire(self):
        from .objectives import trace, coverage

        wire = turn_request.wire(self)
        trace(
            self.j,
            "request",
            steps=len(self.j["work"]),
            gaps=coverage(self.j),
            path=getattr(self, "request_path", "unknown"),
            visible=[
                x.get("function", {}).get("name")
                for x in wire.get("payload", {}).get("tools", [])
                if isinstance(x, dict)
            ]
            if isinstance(wire, dict)
            else [],
            tools=len(wire.get("payload", {}).get("tools", []))
            if isinstance(wire, dict)
            else None,
        )
        return wire

    def prepare(self, refresh=True):
        self.state()
        if self.round >= self.limit:
            raise Pause("已到本次请求上限，可继续。")
        # Avoid looping on identical tool failures. Allow a changed request,
        # a successful intervening read and an explicit resume to make progress.
        if self.api.get("qwenLocal") and self.round >= 3 and not self.j["steering"]:
            tail = self.j["trace"][-3:]
            if len(tail) == 3 and all(
                row.get("error")
                and row.get("tool") == tail[0].get("tool")
                and row.get("summary") == tail[0].get("summary")
                for row in tail
            ):
                reason = tail[-1]["summary"][:160]
                if reason.endswith("。blocked"):
                    reason = "传送落点无法通行，请重新指定坐标。"
                raise Pause("已暂停重复操作。" + reason)
        self.round += 1
        j = self.j
        if j["steering"]:
            steering.replan(self)
        self.save()
        if refresh:
            return self.wire()

    def accept(self, message):
        j = self.j
        from .progress import recheck_condition

        if j["steering"] or recheck_condition(self):
            self.save()
            return self.state()
        if (
            j.get("understanding", {}).get("clarification")
            and not j["assignment"]
            and len(j["log"]) == self.base
        ):
            j["answer"] = j["understanding"]["clarification"]
            j["issues"] = ["需要补充信息。"]
            self.save()
            return self.state()
        j["messages"].append(message)
        if message.get("tool_calls"):
            j["reply"] = j.get("reply", 0) + 1
            j["parallelTodos"] = (
                sum(
                    c["function"]["name"] == "write_todos"
                    for c in message["tool_calls"]
                )
                > 1
            )
            j["pending"] = schedule(deepcopy(message["tool_calls"]), j)
            names = [item["function"]["name"] for item in j["pending"]]
            j["mixedBatch"] = BATCH in names and sum(restricted(n) for n in names) > 1
            self.save()
            return self.state()
        return turn_review.decide(self, message)

    async def dispatch(self, name, a):
        return await turn_actions.dispatch(self, name, a)

    async def next(self):
        return await tool_runtime.advance(self)

    def pair(self, error=""):
        j = self.j
        stage = j["assignment"]
        status = "失败" if error else "未完成" if j["issues"] else "已完成"
        msg = dict(
            role="assistant",
            owner=self.sid,
            taskId=j["id"],
            started=j["started"],
            finished=now(),
            state=status,
            title=j["text"][:160],
            failed=bool(error),
            content=error or j["answer"],
            trace=j["trace"],
            subject=j.get("understanding", {}).get("subject"),
            targets=j.get("understanding", {}).get("matches", []),
            todos=j.get("todos", []),
            readings=j["readings"],
            timeline=j["timeline"],
            audit=j.get("audit", []),
            changes=0 if error else len(j["log"]) - self.base,
            evidence=j["evidence"],
            goals=j["goals"],
            playtests=j.get("plays", []),
        )
        msg["delivery"] = "草稿" if msg["changes"] else ""
        msg["verification"] = (
            "失败"
            if error
            else "待确认"
            if j["issues"]
            else "已试玩"
            if any(isinstance(v, dict) and v.get("passed") for v in msg["playtests"])
            else "草稿"
            if msg["changes"]
            else "已检查"
            if j["evidence"]
            else "已回复"
        )
        if msg["changes"] and not error:
            from .handoff import attach

            attach(self, msg)
        intent = j.get("understanding", {})
        if intent.get("ambiguous") and j.get("issues") and not error and not stage:
            msg["actions"] = [
                dict(
                    op="clarify",
                    ref=r,
                    label="{mapName} · {name}   M{mapId:03} E{eventId:03}".format(**r),
                )
                for r in intent["matches"][:8]
            ]
        if stage:
            msg["stage"] = {
                **stage,
                "passed": status == "已完成",
                "tools": [r["tool"] for r in j["evidence"] if r["passed"]],
            }
        if j.get("proposal"):
            msg["proposal"] = j["proposal"]
        if not error:
            msg["versions"] = proof(
                self.p, j["evidence"], [*j["goals"], *(stage or {}).get("checks", [])]
            )
        return [dict(role="user", content=j["text"]), msg]

    def finish(self, stamp):
        check(self.p.stamp() == stamp, "任务期间工程已变化，本轮草稿未提交。")
        if len(self.j["log"]) > self.base and not self.j["issues"]:
            from .handoff import independently_check

            independently_check(self)
        changes = dialogue_rows(self.j.get("work", []))
        if len(self.j["log"]) > self.base and (
            (
                bool(self.j["issues"])
                and (
                    changes
                    or self.j.get("requirements")
                    or self.j["understanding"].get("quest")
                    or any(
                        r["name"] == "draft_quest" for r in self.j["log"][self.base :]
                    )
                )
            )
            or self.j.get("readOnly")
            or (
                any(r.get("goal") for r in self.j.get("work", []))
                and (
                    self.j.get("issues")
                    or gaps(self.p, self.j["work"], self.j["evidence"])
                )
            )
            or (
                len(changes) > 1
                and any(
                    check_row(self.p, dict(tool="revise_dialogue", args=a), [])
                    != "done"
                    for a in changes
                )
            )
        ):
            self.p = self.e.project.fork()
            self.j["log"] = self.j["log"][: self.base]
            self.j["issues"].append("本轮修改已撤回。")
            self.j["answer"] += "\n本轮修改已撤回。"
        findings = (
            self.p.findings(self.e.project) if len(self.j["log"]) > self.base else []
        )
        for v in self.j.get("suggestions", []):
            try:
                self.book.update(
                    self.p,
                    dict(
                        operation="propose",
                        revision=self.book.data["revision"],
                        key=v["key"],
                        value=v["value"],
                        source=self.j["id"],
                    ),
                    model=True,
                )
            except ValueError:
                pass
        if self.j.get("plays"):
            for record in self.j["plays"]:
                if record["stop"] or record["verified"]:
                    self.book.update(
                        self.p,
                        dict(
                            operation="feedback",
                            revision=self.book.data["revision"],
                            value="试玩 " + dump(record)[:650],
                            source=self.j["id"],
                        ),
                    )
        return dict(
            pair=self.pair(),
            log=self.j["log"],
            steered=self.j.get("steered", False),
            findings=findings[:24],
        )
