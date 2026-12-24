"""Export operations use the same contract access checks as the review workspace."""

import hashlib
import json
import re
from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from . import calendar_api, contract_library, documents, quality, versions
from .accounts import task_user
from .export_reports import MAX_CALENDAR_ROWS, calendar_export, risk_docx
from .tracked_docx import render_tracked_docx

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def attachment(data, filename):
    from .api import DOCX

    return Response(
        data,
        media_type=XLSX if filename.endswith(".xlsx") else DOCX,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


def check_version(row, body):
    if row["version"] != body.version or row["decision_version"] != body.decision_version:
        raise HTTPException(409, "合同或复核版本已变化，请刷新")


class Schedule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    format: Literal["xlsx", "docx"]
    task_id: UUID | None = None
    version: UUID | None = None
    start: date | None = None
    end: date | None = None
    include_undated: bool = True
    include_historical: bool = False
    status: Literal["all", "unconfirmed", "confirmed", "overdue", "completed", "dismissed"] = "all"


def replacement_span(clause, evidence, replacement):
    """A rule may cite a phrase while its suggested revision is a complete sentence."""
    text = clause["text"]
    if not evidence or evidence not in text or text.find(evidence, text.index(evidence) + 1) >= 0:
        return None
    if clause["anchor"].startswith("表"):
        cells = re.split(r"(?:^|；)第\d+(?:至\d+)?列：", text)
        text = next((cell for cell in cells if evidence in cell), "")
    # Preserve neighbouring obligations and document numbering. A short quote
    # is not permission to remove additional conditions, amounts or deadlines.
    sentence = next(
        (m.group() for m in re.finditer(r"[^。！？；;\n]+[。！？；;]?", text) if evidence in m.group()),
        None,
    )
    if not sentence:
        return None
    sentence = versions._NUMBER.sub("", sentence.strip(), count=1)
    if evidence not in sentence or versions._NUMBER.match(replacement):
        return None
    prefix, _, suffix = sentence.partition(evidence)
    if not re.fullmatch(
        r"(?:本项目|本合同)?(?:软件|项目|系统|成果|验收|验收标准|软件验收|乙方承担|乙方应承担)?",
        prefix.strip(),
    ):
        return None
    if suffix.rstrip("。！？；;").strip() not in {"", "为准", "为标准", "所有", "本合同", "合同"}:
        return None
    if sentence.endswith(("；", ";")):
        return None
    if sentence.endswith(("。", "！", "？")) and not replacement.endswith(
        ("。", "！", "？", "!", "?", ".")
    ):
        return sentence[:-1]
    return sentence


def prepare_tracked(db, conn, row):
    from .api import mapping_for

    if row["status"] != "confirmed":
        raise HTTPException(409, "请先完成合同确认")
    document = db.unpack(row, "document")
    mapping = mapping_for(db, row, document)
    draft = db.unpack(row, "draft")
    clauses = {c["id"]: c for c in document["clauses"]}
    revisions = []
    pending = []
    skipped = 0
    for finding in db.unpack(row, "report")["findings"]:
        identifier = finding["id"]
        entry = draft.get(identifier)
        clause = clauses.get(finding["clause_id"])
        ref = {
            "id": identifier,
            "title": documents.restore(finding["title"], mapping),
            "anchor": finding["anchor"],
        }
        if entry and entry["action"] == "skip":
            skipped += 1
            continue
        issue = (
            (entry.get("issue") or quality.check_decision(finding, entry, clause, mapping))
            if entry
            else "缺少复核记录"
        )
        if issue or not clause:
            pending.append(ref | {"reason": issue or "无法定位原文"})
            continue
        text = (
            entry["text"]
            if entry["action"] == "edit"
            else documents.restore(finding["suggestion"], mapping)
        )
        evidence = replacement_span(clause, documents.restore(finding["evidence"], mapping), text)
        if not evidence:
            pending.append(ref | {"reason": "无法安全确定整句修订范围，请人工核对原文和附加条件"})
            continue
        revisions.append(
            ref
            | {
                "clause_id": clause["id"],
                "original": clause["text"],
                "text": text,
                "evidence": evidence,
            }
        )
    try:
        data, rejected, changes = render_tracked_docx(
            db.unpack(row, "source"), document, revisions, include_applied=True
        )
    except ValueError as exc:
        raise HTTPException(422, "文档结构不支持安全修订，请使用修订对照稿") from exc
    reasons = {x["id"]: x["reason"] for x in rejected}
    positions = {change["id"]: change for change in changes}
    applied = []
    for r in revisions:
        if r["id"] in reasons:
            pending.append({k: r[k] for k in ("id", "title", "anchor")} | {"reason": reasons[r["id"]]})
        else:
            applied.append(r | positions[r["id"]])
    preview = {"applied": applied, "pending": pending, "skipped": skipped}
    # Bind the visible preview to this task, decision set and the exact generated copy.
    binding = [str(row["id"]), str(row["version"]), row["decision_version"], preview]
    digest = hashlib.sha256(json.dumps(binding, ensure_ascii=False, sort_keys=True).encode())
    digest.update(data)
    return data, preview | {"preview_id": digest.hexdigest()}


def export_router():
    from .api import DOCX, Version, get_access_row, record_event, scoped_details, version_numbers, write

    router = APIRouter(tags=["exports"])
    binary = {"schema": {"type": "string", "format": "binary"}}
    word_response = {200: {"content": {DOCX: binary}}}

    @router.post("/tasks/{tid}/report/export", response_class=Response, responses=word_response)
    def report_export(tid: UUID, body: Version, request: Request, user=Depends(task_user)):
        db = request.app.state.db
        with db.connect() as conn, conn.transaction():
            row = get_access_row(conn, tid, user, lock=True)
            check_version(row, body)
            if row["status"] not in {"review", "confirmed"}:
                raise HTTPException(409, "审查尚未完成")
            task = scoped_details(db, conn, row, user)
            if not task["mapping_available"]:
                raise HTTPException(409, "请先恢复脱敏映射")
            versions = conn.execute(
                "SELECT version,parent_version FROM task_versions WHERE task_id=%s ORDER BY created_at,version",
                (tid,),
            ).fetchall()
            task["version_number"] = version_numbers(versions).get(row["version"], 1)
            data = risk_docx(task)
            record_event(db, conn, row, user, "risk_report_exported")
        return attachment(data, f"lexguard-{tid}-risk.docx")

    @router.post(
        "/calendar/export",
        response_class=Response,
        responses={200: {"content": {DOCX: binary, XLSX: binary}}},
    )
    def calendar_export_file(body: Schedule, request: Request, user=Depends(task_user)):
        if body.start and body.end and body.start > body.end:
            raise HTTPException(422, "日期范围无效")
        if bool(body.task_id) != bool(body.version):
            raise HTTPException(422, "单份合同需指定合同版本")
        db = request.app.state.db
        with db.connect() as conn, conn.transaction():
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            title = "履约事项"
            if body.task_id:
                row = get_access_row(conn, body.task_id, user)
                if row["version"] != body.version or row["status"] not in ("review", "confirmed"):
                    raise HTTPException(409, "合同状态或版本已变化")
                title = contract_library.public_metadata(db, row)["title"]
            items = calendar_api.all_items(db, conn, user, body.include_historical, body.task_id)
            rows = calendar_api.filtered_items(items, body.start, body.end, body.include_undated)
            if body.status != "all":
                rows = [r for r in rows if r["status"] == body.status]
            if not rows:
                raise HTTPException(422, "没有可导出的履约事项")
            if len(rows) > MAX_CALENDAR_ROWS:
                raise HTTPException(413, "履约事项过多，请缩小日期范围后导出")
            data = calendar_export(rows, body.format, title=title)
            for tid in {r["task_id"] for r in rows if r.get("task_id")}:
                task = get_access_row(conn, tid, user, metadata_only=True)
                record_event(db, conn, task, user, "calendar_exported", {"format": body.format})
        return attachment(data, f"lexguard-calendar.{body.format}")

    class TrackedExport(Version):
        preview_id: str = Field(pattern="^[a-f0-9]{64}$")

    @router.post("/tasks/{tid}/tracked/preview")
    def tracked_preview(tid: UUID, body: Version, request: Request, user=Depends(task_user)):
        db = request.app.state.db
        with write(db, tid, user, body) as (conn, row):
            _, preview = prepare_tracked(db, conn, row)
            return preview

    @router.post("/tasks/{tid}/tracked/export", response_class=Response, responses=word_response)
    def tracked_export(tid: UUID, body: TrackedExport, request: Request, user=Depends(task_user)):
        db = request.app.state.db
        with write(db, tid, user, body) as (conn, row):
            data, preview = prepare_tracked(db, conn, row)
            if not preview["applied"] or preview["preview_id"] != body.preview_id:
                raise HTTPException(409, "没有可安全应用的修订或预览已变化，请重新核对")
            record_event(
                db,
                conn,
                row,
                user,
                "tracked_docx_exported",
                {"applied": len(preview["applied"]), "pending": len(preview["pending"])},
            )
        return attachment(data, f"lexguard-{tid}-tracked.docx")

    return router
