"""A durable queue and a small graph. Only opaque IDs enter checkpoints."""

import logging
import time
from typing import TypedDict

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from . import contracts, knowledge, lease, model, quality, rules
from .db import purge_expired

logger = logging.getLogger("lexguard")


class State(TypedDict, total=False):
    task_id: str
    cycle: int
    branches: list[str]
    confirmed: bool


def config(task_id):
    return {"configurable": {"thread_id": str(task_id)}}


def reset_workflow(conn, task_id):
    """Remove checkpoints and branch results before a new contract version runs."""
    PostgresSaver(conn).delete_thread(str(task_id))
    conn.execute("DELETE FROM parts WHERE task_id=%s", (task_id,))


def build_graph(db, conn, task, *, checkpoint_conn=None):
    tid, cycle, mode = task["id"], task["cycle"], task["mode"]
    rental = task["contract_type"] == "lease"
    perspective = task["perspective"]
    routes = contracts.lease_routes if rental else rules.routes

    def progress(step):
        conn.execute("UPDATE tasks SET step=%s WHERE id=%s", (step, tid))

    def read_part(name):
        row = conn.execute("SELECT * FROM parts WHERE task_id=%s AND branch=%s", (tid, name)).fetchone()
        if not row:
            return None, None
        return row["cycle"], db.read(tid, name, row["payload"])

    def save(name, value):
        conn.execute(
            """INSERT INTO parts VALUES (%s,%s,%s,%s)
            ON CONFLICT(task_id,branch) DO UPDATE SET
            payload=excluded.payload, cycle=excluded.cycle""",
            (tid, name, cycle, db.seal(tid, name, value)),
        )

    def inputs():
        document = db.unpack(task, "document")
        masked = [{k: c[k] for k in ("id", "anchor", "masked")} for c in document["clauses"]]
        return masked, document["missing_attachments"]

    def scan(state):
        progress("scanning")
        masked, _ = inputs()
        if mode != "full" and not read_part("rules")[1]:
            findings = lease.scan(masked, perspective) if rental else rules.scan(masked)
            save("rules", {"findings": findings})
        if mode == "rules":
            branches = []
        elif mode == "dual":
            branches = list(routes(masked))
        else:
            branches = ["all"]
        return {"branches": branches, "cycle": cycle}

    def branch(name):
        def analyze(state):
            previous_cycle, previous = read_part(name)
            if previous_cycle == cycle or (previous and not previous["error"]):
                return {}
            progress("analyzing")
            masked, missing = inputs()
            selected = masked
            if name != "all":
                ids = set(routes(masked)[name])
                selected = [c for c in masked if c["id"] in ids]
            # A completed window is never resubmitted after a partial failure.
            result = model.analyze(
                selected,
                name,
                missing,
                mode=mode,
                perspective=perspective,
                all_clauses=masked,
                retry_ids=previous["failed_ids"] or None if previous else None,
            )
            if previous:
                result["findings"] = previous["findings"] + result["findings"]
                for k in ("input_tokens", "output_tokens"):
                    result[k] += previous[k]
            save(name, result)
            return {}

        return analyze

    def aggregate(state):
        progress("verifying")
        parts = {name: read_part(name)[1] for name in ["rules"] + state["branches"]}
        document = db.unpack(task, "document")
        document.update(contract_type=task["contract_type"], perspective=perspective)
        report = quality.build_report(document, parts)
        if task.get("knowledge_snapshot"):
            snapshot = db.unpack(task, "knowledge_snapshot")
            report = knowledge.apply_standards(report, snapshot, inputs()[0])
        conn.execute("UPDATE tasks SET report=%s WHERE id=%s", (db.seal(tid, "report", report), tid))
        return {}

    def human(state):
        action = interrupt({"task_id": state["task_id"], "cycle": state["cycle"]})
        return {"confirmed": action == "confirm"}

    builder = StateGraph(State)
    builder.add_node("scan", scan)
    builder.add_edge(START, "scan")
    for name in ("all", "trade", "rights"):
        builder.add_node(name, branch(name))
        builder.add_edge(name, "aggregate")
    builder.add_conditional_edges("scan", lambda s: s["branches"] or ["aggregate"])
    builder.add_node("aggregate", aggregate)
    builder.add_node("human", human)
    builder.add_edge("aggregate", "human")
    builder.add_conditional_edges("human", lambda s: END if s["confirmed"] else "scan")
    return builder.compile(
        checkpointer=PostgresSaver(checkpoint_conn if checkpoint_conn is not None else conn)
    )


def confirm(db, conn, task):
    graph = build_graph(db, conn, task)
    cfg = config(task["id"])
    snapshot = graph.get_state(cfg)
    if not snapshot.interrupts or snapshot.values.get("cycle") != task["cycle"]:
        raise ValueError("无法恢复对应的复核检查点")
    result = graph.invoke(Command(resume="confirm"), cfg, durability="sync")
    if not result.get("confirmed"):
        raise ValueError("复核未完成")


def process_one(db):
    # Session locks survive commits between nodes and are released on process death.
    with db.connect() as conn:
        candidates = conn.execute("""SELECT id FROM tasks
          WHERE status IN ('queued','processing') AND expires_at>now()
          ORDER BY created_at LIMIT 32""").fetchall()
        for row in candidates:
            tid = row["id"]
            if not conn.execute(
                "SELECT pg_try_advisory_lock(hashtextextended(%s,0)) AS locked", (str(tid),)
            ).fetchone()["locked"]:
                continue
            task = conn.execute(
                """UPDATE tasks SET status='processing'
                WHERE id=%s AND status IN ('queued','processing') AND expires_at>now() RETURNING *""",
                (tid,),
            ).fetchone()
            if not task:
                continue
            try:
                # LangGraph writes checkpoints in pipeline mode on a separate
                # thread. Keep branch queries off that connection.
                with db.connect() as checkpoint_conn:
                    graph = build_graph(db, conn, task, checkpoint_conn=checkpoint_conn)
                    cfg = config(tid)
                    snapshot = graph.get_state(cfg)
                    if snapshot.interrupts:
                        if snapshot.values["cycle"] < task["cycle"]:
                            graph.invoke(Command(resume="retry"), cfg, durability="sync")
                    elif snapshot.next:
                        graph.invoke(None, cfg, durability="sync")
                    else:
                        graph.invoke(
                            {"task_id": str(tid), "cycle": task["cycle"]}, cfg, durability="sync"
                        )
                    snapshot = graph.get_state(cfg)
                if not snapshot.interrupts or snapshot.values["cycle"] != task["cycle"]:
                    raise RuntimeError("checkpoint missing")
                conn.execute("UPDATE tasks SET status='review',step='review' WHERE id=%s", (tid,))
            except Exception as exc:
                logger.error("task=%s error=%s", tid, type(exc).__name__)
                # Keep a safe failure category across reloads, never the exception text.
                conn.execute(
                    """UPDATE tasks SET status='failed',step=CASE
                        WHEN %s THEN 'failed_timeout'
                        WHEN step IN ('scanning','analyzing','verifying') THEN 'failed_' || step
                        ELSE 'failed' END WHERE id=%s""",
                    (isinstance(exc, TimeoutError), tid),
                )
            return True
        return False


def run_worker(db, stop):
    cleanup = 0
    while not stop.is_set():
        try:
            if time.monotonic() >= cleanup:
                purge_expired(db)
                cleanup = time.monotonic() + 60
            if not process_one(db):
                stop.wait(0.5)
        except psycopg.Error as exc:
            logger.error("database unavailable: %s", type(exc).__name__)
            stop.wait(2)
