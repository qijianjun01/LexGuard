"""HTTPS task API. Only authenticated owners can dereference document IDs."""

import asyncio
import json
import os
import re
import threading
from contextlib import asynccontextmanager, contextmanager
from datetime import date
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from cryptography.fernet import InvalidToken
from fastapi import Depends, FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from . import accounts, contracts, documents, obligations, quality, teams, versions, workflow
from .accounts import task_user as auth
from .db import Database, lock_task, remove

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
WEB_INDEX = Path(__file__).resolve().parents[2] / "frontend" / "index.html"
PUBLIC = (
    "id",
    "version",
    "mode",
    "contract_type",
    "perspective",
    "status",
    "step",
    "decision_version",
    "created_at",
    "expires_at",
)
Mode = Literal["rules", "single", "dual", "full"]
MemberRole = Literal["reviewer", "approver"]
AssignmentStatus = Literal["open", "in_review", "approved", "changes_requested"]
ApprovalStatus = Literal["pending", "approved", "changes_requested"]


class Version(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: UUID
    decision_version: int = Field(strict=True, ge=0)


class Decision(Version):
    action: Literal["accept", "edit", "skip"]
    text: str = Field(default="", max_length=4000)
    applicability_confirmed: StrictBool = False

    @model_validator(mode="after")
    def validate_edit(self):
        if (self.action == "edit") != bool(self.text.strip()):
            raise ValueError("仅编辑时需要提供确认文本")
        if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]|⟦LG", self.text):
            raise ValueError("编辑含非法字符")
        return self


class CommentCreate(Version):
    model_config = ConfigDict(extra="forbid")
    finding_id: str | None = Field(default=None, max_length=128)
    parent_id: UUID | None = None
    text: str = Field(min_length=1, max_length=4000)

    @model_validator(mode="after")
    def validate_text(self):
        if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", self.text):
            raise ValueError("备注含非法字符")
        return self


class ObligationUpdate(Version):
    model_config = ConfigDict(extra="forbid")
    status: Literal["unconfirmed", "confirmed", "dismissed"]
    due_date: date | None = None
    reminder_days: int = Field(strict=True, ge=0, le=365)


class MemberCreate(Version):
    model_config = ConfigDict(extra="forbid")
    member: str = Field(min_length=1, max_length=254, pattern=r"^[A-Za-z0-9_@+%.\-]+$")
    role: MemberRole


class AssignmentUpdate(Version):
    model_config = ConfigDict(extra="forbid")
    assignee: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.-]+$")
    status: AssignmentStatus


class ApprovalUpdate(Version):
    model_config = ConfigDict(extra="forbid")
    status: ApprovalStatus
    note: str = Field(default="", max_length=4000)

    @model_validator(mode="after")
    def validate_note(self):
        if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", self.note):
            raise ValueError("审批备注含非法字符")
        return self


def summary(row):
    return {key: row[key] for key in PUBLIC}


def read_contract(file: UploadFile, version: UUID):
    if not file.filename or not file.filename.lower().endswith(".docx"):
        raise HTTPException(422, "请上传 DOCX 文件")
    data = file.file.read(documents.MAX_FILE + 1)
    try:
        return data, documents.parse_docx(data, str(version))
    except (ValueError, RecursionError):
        raise HTTPException(422, "DOCX 无效、为空或超出解析限制") from None


def review_profile(document, contract_type, perspective):
    detected = contracts.detect(document["clauses"])["contract_type"]
    if detected == "unsupported":
        raise HTTPException(422, "暂未支持这类合同的专项审查，请核对文档")
    if contract_type is None:
        # Clients from the first release sent only a mode. Keep recognized
        # software contracts working without guessing the role on a lease.
        if detected != "software":
            raise HTTPException(422, "请先确认合同类型及审查身份")
        contract_type = detected
    if contract_type == "software" and perspective in (None, "developer"):
        return "software", "developer"
    if contract_type == "lease" and perspective in ("tenant", "landlord"):
        return "lease", perspective
    raise HTTPException(422, "审查身份与合同类型不匹配，请重新选择")


def get_row(conn, tid, user, *, lock=False):
    row = conn.execute(
        "SELECT * FROM tasks WHERE id=%s AND owner=%s AND expires_at>now()"
        + (" FOR UPDATE" if lock else ""),
        (tid, user),
    ).fetchone()
    if not row:
        raise HTTPException(404, "任务不存在或已到期")
    return row


def get_access_row(conn, tid, user, *, lock=False):
    row = conn.execute(
        "SELECT * FROM tasks WHERE id=%s AND expires_at>now() AND "
        "(owner=%s OR EXISTS (SELECT 1 FROM task_members "
        "WHERE task_id=tasks.id AND member=%s AND status='active'))" + (" FOR UPDATE" if lock else ""),
        (tid, user, user),
    ).fetchone()
    if not row:
        raise HTTPException(404, "任务不存在、已到期或没有访问权限")
    return row


def member_role(conn, tid, user):
    row = conn.execute(
        "SELECT role FROM task_members WHERE task_id=%s AND member=%s AND status='active'",
        (tid, user),
    ).fetchone()
    return row["role"] if row else None


def require_role(conn, tid, user, roles):
    role = member_role(conn, tid, user)
    if role is None:
        raise HTTPException(403, "没有合同成员权限")
    if role not in roles:
        raise HTTPException(403, "当前成员角色不能执行此操作")
    return role


@contextmanager
def write(db, tid, user, body=None, *, allow_replay=False):
    with db.connect() as conn, conn.transaction():
        row = get_row(conn, tid, user, lock=True)
        if body and (
            body.version != row["version"]
            or (not allow_replay and body.decision_version != row["decision_version"])
        ):
            raise HTTPException(409, "合同或决策版本已变更，请重新查询")
        if not lock_task(conn, tid):
            raise HTTPException(409, "审查仍在运行，请稍后重试")
        yield conn, row


def mapping_for(db, row, document):
    try:
        if row["mapping"] is not None:
            mapping = db.unpack(row, "mapping")
            if all(documents.restore(c["masked"], mapping) == c["text"] for c in document["clauses"]):
                return mapping
    except InvalidToken:
        pass
    raise HTTPException(409, "脱敏映射缺失或损坏，请先恢复")


def details(db, row):
    value = summary(row)
    document = db.unpack(row, "document")
    value.update(
        warnings=document["warnings"],
        missing_attachments=document["missing_attachments"],
        clauses=[{k: c[k] for k in ("id", "anchor", "text")} for c in document["clauses"]],
        decisions=db.unpack(row, "draft") if row["draft"] else {},
        mapping_available=row["mapping"] is not None,
    )
    if row["status"] in ("review", "confirmed"):
        report = db.unpack(row, "report")
        try:
            mapping = mapping_for(db, row, document)
        except HTTPException:
            mapping = {}
            value["mapping_available"] = False
        for item in report["findings"]:
            for field in ("evidence", "title", "message", "suggestion", "reason"):
                item[field] = documents.restore(item[field], mapping)
            if item["citation"] and not quality.laws.verify(item["domain"], item["citation"]):
                item.update(verified=False, citation=None)
                item["issues"].append("法源版本已变化，请重新核对")
        value.update(report)
    return value


def collaboration_payload(db, conn, row):
    members = conn.execute(
        """SELECT m.member,m.role,m.status,m.created_by,m.created_at,u.nickname
        FROM task_members m LEFT JOIN users u ON m.member=u.id
        WHERE m.task_id=%s ORDER BY m.created_at,m.member""",
        (row["id"],),
    ).fetchall()
    assignments = conn.execute(
        """SELECT finding_id,assignee,status,version,decision_version,updated_by,updated_at
        FROM task_assignments WHERE task_id=%s AND version=%s
        ORDER BY updated_at DESC""",
        (row["id"], row["version"]),
    ).fetchall()
    approval = conn.execute(
        """SELECT status,reviewer,version,decision_version,note,updated_at
        FROM task_approvals WHERE task_id=%s""",
        (row["id"],),
    ).fetchone()
    if approval:
        approval = dict(approval)
        approval["note"] = (
            db.read(row["id"], "approval", approval["note"])["note"] if approval["note"] else ""
        )
    return {
        "version": row["version"],
        "decision_version": row["decision_version"],
        "members": members,
        "assignments": assignments,
        "approval": approval,
    }


@contextmanager
def collaboration_write(db, tid, user, body, roles):
    with db.connect() as conn, conn.transaction():
        row = get_access_row(conn, tid, user, lock=True)
        if body.version != row["version"] or body.decision_version != row["decision_version"]:
            raise HTTPException(409, "合同或决策版本已变更，请重新查询")
        require_role(conn, tid, user, roles)
        if not lock_task(conn, tid):
            raise HTTPException(409, "审查仍在运行，请稍后重试")
        yield conn, row


def record_event(db, conn, row, actor, action, payload=None):
    identifier = uuid4()
    conn.execute(
        """INSERT INTO workspace_events
        (id,task_id,actor,action,version,decision_version,payload)
        VALUES (%s,%s,%s,%s,%s,%s,%s)""",
        (
            identifier,
            row["id"],
            actor,
            action,
            row["version"],
            row["decision_version"],
            db.seal(row["id"], f"event:{identifier}", payload or {}),
        ),
    )


def extract_obligations(db, row):
    document = db.unpack(row, "document")
    report = db.unpack(row, "report") if row["report"] else {"findings": []}
    return obligations.extract(
        document["clauses"],
        report.get("findings", []),
        str(row["version"]),
        contract_type=row["contract_type"],
        perspective=row["perspective"],
    )


def obligation_details(db, row):
    document = db.unpack(row, "document")
    values = extract_obligations(db, row)
    try:
        mapping = mapping_for(db, row, document)
    except HTTPException:
        mapping = {}
    for item in values:
        item["source"] = documents.restore(item["source"], mapping)
        item["title"] = documents.restore(item["title"], mapping)
    with db.connect() as conn:
        saved = conn.execute(
            """SELECT obligation_id,status,due_date,reminder_days,version,decision_version
            FROM obligations WHERE task_id=%s AND version=%s""",
            (row["id"], row["version"]),
        ).fetchall()
    saved_by_id = {item["obligation_id"]: item for item in saved}
    for item in values:
        saved_item = saved_by_id.get(item["id"])
        if saved_item:
            due_date = saved_item["due_date"]
            status = saved_item["status"]
            if status == "confirmed" and due_date and due_date < date.today():
                status = "overdue"
            item.update(
                status=status,
                due_date=due_date.isoformat() if due_date else None,
                reminder_days=saved_item["reminder_days"],
            )
        item["version"] = row["version"]
        item["decision_version"] = row["decision_version"]
    return values


def _compare_versions(db, conn, tid, user, from_version, to_version, *, access=False):
    (get_access_row if access else get_row)(conn, tid, user)
    rows = conn.execute(
        """SELECT version FROM task_versions
        WHERE task_id=%s AND version IN (%s,%s)""",
        (tid, from_version, to_version),
    ).fetchall()
    if len(rows) != 2:
        raise HTTPException(404, "合同版本不存在")
    old = conn.execute(
        "SELECT * FROM task_versions WHERE task_id=%s AND version=%s", (tid, from_version)
    ).fetchone()
    new = conn.execute(
        "SELECT * FROM task_versions WHERE task_id=%s AND version=%s", (tid, to_version)
    ).fetchone()
    old_doc = db.read(tid, f"version:{from_version}:document", old["document"])
    new_doc = db.read(tid, f"version:{to_version}:document", new["document"])
    return {
        "from_version": from_version,
        "to_version": to_version,
        **versions.compare_documents(old_doc, new_doc),
    }


def create_app(database=None, *, worker=True):
    @asynccontextmanager
    async def lifespan(app):
        db = database or Database()
        db.migrate()
        app.state.db = db
        stop = threading.Event()
        if worker:
            thread = threading.Thread(target=workflow.run_worker, args=(db, stop), daemon=True)
            thread.start()
        try:
            yield
        finally:
            stop.set()
            if worker:
                thread.join(timeout=3)

    app = FastAPI(title="契盾 LexGuard", version="0.1.0", lifespan=lifespan)

    app.include_router(accounts.router)
    app.include_router(teams.router)

    @app.middleware("http")
    async def guard(request, call_next):
        if request.url.scheme != "https":
            return JSONResponse({"detail": "需要 HTTPS"}, status_code=400)
        if request.method in ("POST", "PUT"):
            upload = request.url.path in ("/tasks", "/contracts/detect") or request.url.path.endswith(
                "/versions"
            )
            limit = documents.MAX_FILE + 65536 if upload else 65536
            length = request.headers.get("content-length", "")
            if not length.isdigit() or len(length) > 10 or int(length) > limit:
                return JSONResponse({"detail": "请提供正确的请求大小"}, status_code=413)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request, exc):
        return JSONResponse({"detail": "无效参数，请检查版本、文件及操作字段"}, status_code=422)

    @app.exception_handler(InvalidToken)
    async def invalid_payload(request, exc):
        return JSONResponse({"detail": "数据无法解密，请检查密钥或恢复备份"}, status_code=409)

    @app.get("/", include_in_schema=False)
    def root():
        return FileResponse(WEB_INDEX, media_type="text/html; charset=utf-8")

    @app.get("/health")
    def health(request: Request):
        with request.app.state.db.connect() as conn:
            conn.execute("SELECT 1")
        configured = all(os.getenv("LEXGUARD_" + k) for k in ("BASE_URL", "MODEL", "API_KEY"))
        return {"status": "ok", "model_configured": configured}

    @app.post("/contracts/detect")
    def detect_contract(file: UploadFile, mode: Literal["rules", "dual"] = "rules", user=Depends(auth)):
        """Inspect without creating a task. Model assistance is explicitly opt-in."""
        _, document = read_contract(file, uuid4())
        return contracts.detect(document["clauses"], assist=mode == "dual")

    @app.post("/tasks", status_code=202)
    def upload(
        request: Request,
        file: UploadFile,
        mode: Mode | None = None,
        contract_type: Literal["software", "lease"] | None = None,
        perspective: Literal["developer", "tenant", "landlord"] | None = None,
        user=Depends(auth),
    ):
        db = request.app.state.db
        mode = mode or ("dual" if os.getenv("LEXGUARD_MODEL") else "rules")
        tid, version = uuid4(), uuid4()
        data, document = read_contract(file, version)
        contract_type, perspective = review_profile(document, contract_type, perspective)
        mapping = document.pop("mapping")
        with db.connect() as conn:
            with conn.transaction():
                if (
                    hasattr(request.state, "session_id")
                    and not conn.execute(
                        "SELECT 1 FROM users WHERE id=%s AND deleted_at IS NULL FOR SHARE", (user,)
                    ).fetchone()
                ):
                    raise HTTPException(401, "账号不可用")
                source = db.seal(tid, "source", data)
                payload = db.seal(tid, "document", document)
                row = conn.execute(
                    """INSERT INTO tasks
                    (id,owner,version,mode,contract_type,perspective,source,document,mapping,expires_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,now()+%s*interval '1 day') RETURNING *""",
                    (
                        tid,
                        user,
                        version,
                        mode,
                        contract_type,
                        perspective,
                        source,
                        payload,
                        db.seal(tid, "mapping", mapping),
                        db.days,
                    ),
                ).fetchone()
                conn.execute(
                    """INSERT INTO task_versions
                    (task_id,version,label,status,summary,source,document)
                    VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                    (
                        tid,
                        version,
                        "版本 1",
                        row["status"],
                        Jsonb(
                            {
                                "added": 0,
                                "removed": 0,
                                "changed": 0,
                                "unchanged": len(document["clauses"]),
                            }
                        ),
                        db.seal(tid, f"version:{version}:source", data),
                        db.seal(tid, f"version:{version}:document", document),
                    ),
                )
                conn.execute(
                    """INSERT INTO task_members (task_id,member,role,created_by)
                    VALUES (%s,%s,'owner',%s)""",
                    (tid, user, user),
                )
        return summary(row)

    @app.get("/tasks")
    def recent(request: Request, user=Depends(auth)):
        with request.app.state.db.connect() as conn:
            return conn.execute(
                "SELECT "
                + ",".join(PUBLIC)
                + " FROM tasks WHERE expires_at>now() AND "
                + "(owner=%s OR EXISTS (SELECT 1 FROM task_members "
                + "WHERE task_id=tasks.id AND member=%s AND status='active')) "
                + "ORDER BY created_at DESC LIMIT 100",
                (user, user),
            ).fetchall()

    @app.get("/tasks/{tid}")
    def task(request: Request, tid: UUID, user=Depends(auth)):
        db = request.app.state.db
        with db.connect() as conn:
            return details(db, get_access_row(conn, tid, user))

    @app.get("/tasks/{tid}/versions")
    def list_versions(request: Request, tid: UUID, user=Depends(auth)):
        db = request.app.state.db
        with db.connect() as conn:
            get_access_row(conn, tid, user)
            rows = conn.execute(
                """SELECT version,parent_version,created_at,label,status,summary
                FROM task_versions WHERE task_id=%s ORDER BY created_at DESC""",
                (tid,),
            ).fetchall()
            return rows

    @app.get("/tasks/{tid}/versions/compare")
    def compare_versions(
        request: Request,
        tid: UUID,
        from_version: UUID,
        to_version: UUID,
        user=Depends(auth),
    ):
        db = request.app.state.db
        with db.connect() as conn:
            return _compare_versions(db, conn, tid, user, from_version, to_version, access=True)

    @app.post("/tasks/{tid}/versions/compare/export")
    def export_version_comparison(
        request: Request,
        tid: UUID,
        from_version: UUID,
        to_version: UUID,
        user=Depends(auth),
    ):
        db = request.app.state.db
        with db.connect() as conn:
            comparison = _compare_versions(db, conn, tid, user, from_version, to_version, access=True)
        data = documents.render_version_diff_docx(
            comparison["changes"], str(from_version), str(to_version)
        )
        return Response(
            data,
            media_type=DOCX,
            headers={
                "Content-Disposition": (
                    f'attachment; filename="lexguard-{tid}-versions-'
                    f'{str(from_version)[:8]}-{str(to_version)[:8]}.docx"'
                )
            },
        )

    @app.post("/tasks/{tid}/versions", status_code=202)
    def upload_version(
        request: Request,
        tid: UUID,
        file: UploadFile,
        base_version: UUID | None = None,
        user=Depends(auth),
    ):
        db = request.app.state.db
        new_version = uuid4()
        data, document = read_contract(file, new_version)
        detected = contracts.detect(document["clauses"])["contract_type"]
        mapping = document.pop("mapping")
        with db.connect() as conn, conn.transaction():
            row = get_row(conn, tid, user, lock=True)
            if base_version is not None and base_version != row["version"]:
                raise HTTPException(409, "合同版本已变化，请重新查询后上传")
            if row["status"] in ("queued", "processing"):
                raise HTTPException(409, "当前合同仍在审查，请稍后上传新版本")
            if detected not in ("unknown", row["contract_type"]):
                raise HTTPException(422, "新版本与原合同类型不一致，请作为新合同导入")
            if not lock_task(conn, tid):
                raise HTTPException(409, "审查仍在运行，请稍后重试")
            old_version = row["version"]
            old_document = db.unpack(row, "document")
            diff = versions.compare_documents(old_document, document)
            old_source = db.unpack(row, "source")
            old_report = db.unpack(row, "report") if row["report"] else None
            old_draft = db.unpack(row, "draft") if row["draft"] else None
            conn.execute(
                """INSERT INTO task_versions
                (task_id,version,parent_version,label,status,summary,source,document,report,draft)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (task_id, version) DO UPDATE SET
                    label=EXCLUDED.label, status=EXCLUDED.status, summary=EXCLUDED.summary,
                    source=EXCLUDED.source, document=EXCLUDED.document,
                    report=EXCLUDED.report, draft=EXCLUDED.draft""",
                (
                    tid,
                    old_version,
                    None,
                    "历史版本",
                    row["status"],
                    Jsonb(diff["counts"]),
                    db.seal(tid, f"version:{old_version}:source", old_source),
                    db.seal(tid, f"version:{old_version}:document", old_document),
                    None
                    if old_report is None
                    else db.seal(tid, f"version:{old_version}:report", old_report),
                    None
                    if old_draft is None
                    else db.seal(tid, f"version:{old_version}:draft", old_draft),
                ),
            )
            workflow.reset_workflow(conn, tid)
            conn.execute("DELETE FROM obligations WHERE task_id=%s", (tid,))
            conn.execute("DELETE FROM task_assignments WHERE task_id=%s", (tid,))
            conn.execute("DELETE FROM task_approvals WHERE task_id=%s", (tid,))
            current = conn.execute(
                """UPDATE tasks SET version=%s,source=%s,document=%s,mapping=%s,
                report=NULL,draft=NULL,exported=NULL,status='queued',step='queued',
                decision_version=0,cycle=cycle+1 WHERE id=%s RETURNING *""",
                (
                    new_version,
                    db.seal(tid, "source", data),
                    db.seal(tid, "document", document),
                    db.seal(tid, "mapping", mapping),
                    tid,
                ),
            ).fetchone()
            conn.execute(
                """INSERT INTO task_versions
                (task_id,version,parent_version,label,status,summary,source,document)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                (
                    tid,
                    new_version,
                    old_version,
                    "当前版本",
                    current["status"],
                    Jsonb(diff["counts"]),
                    db.seal(tid, f"version:{new_version}:source", data),
                    db.seal(tid, f"version:{new_version}:document", document),
                ),
            )
        return summary(current) | {"comparison": diff["counts"]}

    @app.get("/tasks/{tid}/comments")
    def comments(request: Request, tid: UUID, user=Depends(auth)):
        db = request.app.state.db
        with db.connect() as conn:
            row = get_access_row(conn, tid, user)
            rows = conn.execute(
                """SELECT id,parent_id,finding_id,author,version,decision_version,created_at,payload
                FROM comments WHERE task_id=%s AND version=%s
                ORDER BY created_at DESC""",
                (tid, row["version"]),
            ).fetchall()
            return [
                {
                    "id": row["id"],
                    "parent_id": row["parent_id"],
                    "finding_id": row["finding_id"],
                    "author": row["author"],
                    "version": row["version"],
                    "decision_version": row["decision_version"],
                    "created_at": row["created_at"],
                    "text": db.read(tid, f"comment:{row['id']}", row["payload"])["text"],
                }
                for row in rows
            ]

    @app.post("/tasks/{tid}/comments", status_code=201)
    def add_comment(request: Request, tid: UUID, body: CommentCreate, user=Depends(auth)):
        db = request.app.state.db
        with collaboration_write(db, tid, user, body, ("owner", "reviewer", "approver")) as (conn, row):
            if row["status"] not in ("review", "confirmed"):
                raise HTTPException(409, "当前状态不能添加备注")
            if body.finding_id:
                report = db.unpack(row, "report") if row["report"] else {"findings": []}
                if not any(item["id"] == body.finding_id for item in report["findings"]):
                    raise HTTPException(404, "审查项不存在")
            if body.parent_id:
                parent = conn.execute(
                    "SELECT id FROM comments WHERE id=%s AND task_id=%s AND version=%s",
                    (body.parent_id, tid, row["version"]),
                ).fetchone()
                if not parent:
                    raise HTTPException(404, "父级备注不存在")
            identifier = uuid4()
            conn.execute(
                """INSERT INTO comments
                (id,task_id,parent_id,finding_id,author,version,decision_version,payload)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                (
                    identifier,
                    tid,
                    body.parent_id,
                    body.finding_id,
                    user,
                    row["version"],
                    row["decision_version"],
                    db.seal(tid, f"comment:{identifier}", {"text": body.text}),
                ),
            )
            record_event(
                db,
                conn,
                row,
                user,
                "comment_added",
                {"comment_id": str(identifier), "finding_id": body.finding_id},
            )
            return {
                "id": identifier,
                "parent_id": body.parent_id,
                "finding_id": body.finding_id,
                "author": user,
                "version": row["version"],
                "decision_version": row["decision_version"],
                "text": body.text,
            }

    @app.get("/tasks/{tid}/collaboration")
    def collaboration(request: Request, tid: UUID, user=Depends(auth)):
        db = request.app.state.db
        with db.connect() as conn:
            row = get_access_row(conn, tid, user)
            return collaboration_payload(db, conn, row)

    @app.get("/tasks/{tid}/audit")
    def audit(request: Request, tid: UUID, user=Depends(auth)):
        db = request.app.state.db
        with db.connect() as conn:
            row = get_access_row(conn, tid, user)
            events = conn.execute(
                """SELECT id,actor,action,version,decision_version,created_at,payload
                FROM workspace_events WHERE task_id=%s ORDER BY created_at DESC LIMIT 100""",
                (tid,),
            ).fetchall()
            return [
                {
                    "id": event["id"],
                    "actor": event["actor"],
                    "action": event["action"],
                    "version": event["version"],
                    "decision_version": event["decision_version"],
                    "created_at": event["created_at"],
                    "payload": db.read(row["id"], f"event:{event['id']}", event["payload"]),
                }
                for event in events
            ]

    @app.post("/tasks/{tid}/members", status_code=201)
    def add_member(request: Request, tid: UUID, body: MemberCreate, user=Depends(auth)):
        db = request.app.state.db
        with collaboration_write(db, tid, user, body, ("owner",)) as (conn, row):
            member_id = body.member
            if hasattr(request.state, "session_id"):
                email = accounts.normalize_email(body.member)
                target = conn.execute(
                    "SELECT id FROM users WHERE email=%s AND deleted_at IS NULL FOR SHARE", (email,)
                ).fetchone()
                if not target or not teams.share_team(conn, user, target["id"]):
                    raise HTTPException(422, "请先邀请该邮箱加入团队")
                member_id = target["id"]
            elif (
                member_id not in db.tokens.values()
                or conn.execute("SELECT 1 FROM users WHERE id=%s", (member_id,)).fetchone()
            ):
                raise HTTPException(422, "未找到调试成员")
            if member_id == row["owner"]:
                raise HTTPException(409, "合同所有者已经是成员")
            existing = conn.execute(
                "SELECT status FROM task_members WHERE task_id=%s AND member=%s",
                (tid, member_id),
            ).fetchone()
            if existing and existing["status"] == "active":
                raise HTTPException(409, "成员已经加入合同")
            member = conn.execute(
                """INSERT INTO task_members (task_id,member,role,status,created_by)
                VALUES (%s,%s,%s,'active',%s)
                ON CONFLICT (task_id,member) DO UPDATE SET
                    role=EXCLUDED.role,status='active',created_by=EXCLUDED.created_by,
                    created_at=now()
                RETURNING member,role,status,created_by,created_at""",
                (tid, member_id, body.role, user),
            ).fetchone()
            record_event(
                db,
                conn,
                row,
                user,
                "member_added",
                {"member": member_id, "role": body.role},
            )
            return {
                "version": row["version"],
                "decision_version": row["decision_version"],
                "member": member,
            }

    @app.delete("/tasks/{tid}/members/{member}")
    def remove_member(request: Request, tid: UUID, member: str, body: Version, user=Depends(auth)):
        db = request.app.state.db
        with collaboration_write(db, tid, user, body, ("owner",)) as (conn, row):
            if member == row["owner"]:
                raise HTTPException(409, "不能移除合同所有者")
            changed = conn.execute(
                """UPDATE task_members SET status='revoked'
                WHERE task_id=%s AND member=%s AND status='active'""",
                (tid, member),
            ).rowcount
            if not changed:
                raise HTTPException(404, "成员不存在或已移除")
            conn.execute(
                """UPDATE task_assignments SET status='open',updated_by=%s,updated_at=now()
                WHERE task_id=%s AND assignee=%s""",
                (user, tid, member),
            )
            record_event(db, conn, row, user, "member_removed", {"member": member})
            return {"version": row["version"], "decision_version": row["decision_version"]}

    @app.put("/tasks/{tid}/assignments/{finding_id}")
    def update_assignment(
        request: Request,
        tid: UUID,
        finding_id: str,
        body: AssignmentUpdate,
        user=Depends(auth),
    ):
        db = request.app.state.db
        with collaboration_write(db, tid, user, body, ("owner", "reviewer")) as (conn, row):
            if member_role(conn, tid, body.assignee) is None:
                raise HTTPException(404, "指派成员不存在或已移除")
            report = db.unpack(row, "report") if row["report"] else {"findings": []}
            if not any(item["id"] == finding_id for item in report["findings"]):
                raise HTTPException(404, "审查项不存在")
            assignment = conn.execute(
                """INSERT INTO task_assignments
                (task_id,finding_id,assignee,status,version,decision_version,updated_by)
                VALUES (%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (task_id,finding_id) DO UPDATE SET
                    assignee=EXCLUDED.assignee,status=EXCLUDED.status,
                    version=EXCLUDED.version,decision_version=EXCLUDED.decision_version,
                    updated_by=EXCLUDED.updated_by,updated_at=now()
                RETURNING finding_id,assignee,status,version,decision_version,updated_by,updated_at""",
                (
                    tid,
                    finding_id,
                    body.assignee,
                    body.status,
                    row["version"],
                    row["decision_version"],
                    user,
                ),
            ).fetchone()
            record_event(
                db,
                conn,
                row,
                user,
                "assignment_updated",
                {"finding_id": finding_id, "assignee": body.assignee, "status": body.status},
            )
            return {
                "version": row["version"],
                "decision_version": row["decision_version"],
                "assignment": assignment,
            }

    @app.put("/tasks/{tid}/approval")
    def update_approval(request: Request, tid: UUID, body: ApprovalUpdate, user=Depends(auth)):
        db = request.app.state.db
        with collaboration_write(db, tid, user, body, ("owner", "approver")) as (conn, row):
            if row["status"] not in ("review", "confirmed"):
                raise HTTPException(409, "当前状态不能审批")
            if body.status == "approved":
                if row["mapping"] is None:
                    raise HTTPException(409, "脱敏映射缺失，不能审批")
                report = db.unpack(row, "report") if row["report"] else {"findings": []}
                draft = db.unpack(row, "draft") if row["draft"] else {}
                if set(draft) != {item["id"] for item in report["findings"]}:
                    raise HTTPException(409, "请先逐条处理审查项")
            note = db.seal(tid, "approval", {"note": body.note})
            approval = conn.execute(
                """INSERT INTO task_approvals
                (task_id,status,reviewer,version,decision_version,note)
                VALUES (%s,%s,%s,%s,%s,%s)
                ON CONFLICT (task_id) DO UPDATE SET
                    status=EXCLUDED.status,reviewer=EXCLUDED.reviewer,
                    version=EXCLUDED.version,decision_version=EXCLUDED.decision_version,
                    note=EXCLUDED.note,updated_at=now()
                RETURNING status,reviewer,version,decision_version,updated_at""",
                (
                    tid,
                    body.status,
                    user,
                    row["version"],
                    row["decision_version"],
                    note,
                ),
            ).fetchone()
            record_event(
                db,
                conn,
                row,
                user,
                "approval_updated",
                {"status": body.status, "note": body.note},
            )
            return {
                "version": row["version"],
                "decision_version": row["decision_version"],
                "approval": approval | {"note": body.note},
            }

    @app.get("/tasks/{tid}/obligations")
    def list_obligations(request: Request, tid: UUID, user=Depends(auth)):
        db = request.app.state.db
        with db.connect() as conn:
            row = get_access_row(conn, tid, user)
        return obligation_details(db, row)

    @app.put("/tasks/{tid}/obligations/{obligation_id}")
    def update_obligation(
        request: Request,
        tid: UUID,
        obligation_id: str,
        body: ObligationUpdate,
        user=Depends(auth),
    ):
        db = request.app.state.db
        with write(db, tid, user, body) as (conn, row):
            if row["status"] not in ("review", "confirmed"):
                raise HTTPException(409, "当前状态不能确认履约事项")
            generated = extract_obligations(db, row)
            item = next((value for value in generated if value["id"] == obligation_id), None)
            if item is None:
                raise HTTPException(404, "履约事项不存在或版本已变化")
            if body.status == "confirmed" and body.due_date is None:
                raise HTTPException(422, "确认履约事项前必须填写日期")
            conn.execute(
                """INSERT INTO obligations
                (task_id,obligation_id,version,decision_version,status,due_date,reminder_days,updated_by)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (task_id,obligation_id) DO UPDATE SET
                    version=EXCLUDED.version, decision_version=EXCLUDED.decision_version,
                    status=EXCLUDED.status, due_date=EXCLUDED.due_date,
                    reminder_days=EXCLUDED.reminder_days, updated_by=EXCLUDED.updated_by,
                    updated_at=now()""",
                (
                    tid,
                    obligation_id,
                    row["version"],
                    row["decision_version"],
                    body.status,
                    body.due_date,
                    body.reminder_days,
                    user,
                ),
            )
        return next(value for value in obligation_details(db, row) if value["id"] == obligation_id)

    @app.get("/tasks/{tid}/events")
    async def events(request: Request, tid: UUID, user=Depends(auth)):
        db = request.app.state.db

        def progress():
            with db.connect() as conn:
                if (
                    hasattr(request.state, "session_id")
                    and not conn.execute(
                        "SELECT 1 FROM user_sessions WHERE id=%s AND access_until>now() AND expires_at>now()",
                        (request.state.session_id,),
                    ).fetchone()
                ):
                    return None
                return conn.execute(
                    "SELECT status,step FROM tasks WHERE id=%s AND expires_at>now() AND "
                    "(owner=%s OR EXISTS (SELECT 1 FROM task_members "
                    "WHERE task_id=tasks.id AND member=%s AND status='active'))",
                    (tid, user, user),
                ).fetchone()

        first = await asyncio.to_thread(progress)
        if not first:
            raise HTTPException(404, "未找到任务")

        async def stream():
            row = first
            while row:
                yield "data: " + json.dumps(row) + "\n\n"
                if row["status"] not in ("processing", "queued"):
                    break
                await asyncio.sleep(1)
                row = await asyncio.to_thread(progress)

        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.put("/tasks/{tid}/decisions/{finding_id}")
    def decide(request: Request, tid: UUID, finding_id: str, body: Decision, user=Depends(auth)):
        db = request.app.state.db
        with write(db, tid, user, body, allow_replay=True) as (conn, row):
            if row["status"] != "review":
                raise HTTPException(409, "当前不在待复核状态")
            draft = db.unpack(row, "draft") if row["draft"] else {}
            change = body.model_dump(exclude={"version", "decision_version"})
            current = row["decision_version"]
            last = draft.get(finding_id, {})
            if (
                last.get("revision") == current
                and body.decision_version in (current, current - 1)
                and all(change[k] == last[k] for k in change)
            ):
                return summary(row) | {"decision": last}
            if current != body.decision_version:
                raise HTTPException(409, "决策版本已变更")
            item = next((f for f in db.unpack(row, "report")["findings"] if f["id"] == finding_id), None)
            if not item:
                raise HTTPException(404, "审查项不存在")
            document = db.unpack(row, "document")
            clause = next((c for c in document["clauses"] if c["id"] == item["clause_id"]), None)
            mapping = mapping_for(db, row, document)
            issue = quality.check_decision(item, change, clause, mapping)
            change.update(issue=issue, revision=current + 1)
            draft[finding_id] = change
            conn.execute(
                "INSERT INTO decisions(task_id,revision,payload) VALUES (%s,%s,%s)",
                (tid, current + 1, db.seal(tid, "decision", {"finding_id": finding_id, **change})),
            )
            conn.execute(
                "UPDATE tasks SET draft=%s,decision_version=decision_version+1 WHERE id=%s",
                (db.seal(tid, "draft", draft), tid),
            )
            event_row = dict(row)
            event_row["decision_version"] = current + 1
            record_event(db, conn, event_row, user, "decision_saved", {"finding_id": finding_id})
            return summary(row) | {"decision_version": current + 1, "decision": change}

    @app.post("/tasks/{tid}/confirm")
    def confirm(request: Request, tid: UUID, body: Version, user=Depends(auth)):
        db = request.app.state.db
        with write(db, tid, user, body) as (conn, row):
            if row["status"] == "confirmed":
                return summary(row)
            if row["status"] != "review":
                raise HTTPException(409, "当前不能确认")
            report = db.unpack(row, "report")
            draft = db.unpack(row, "draft") if row["draft"] else {}
            if set(draft) != {f["id"] for f in report["findings"]}:
                raise HTTPException(409, "请先逐条处理审查项")
            document = db.unpack(row, "document")
            mapping = mapping_for(db, row, document)
            clauses = {c["id"]: c for c in document["clauses"]}
            for f in report["findings"]:
                entry = draft[f["id"]]
                entry["issue"] = entry["issue"] or quality.check_decision(
                    f, entry, clauses.get(f["clause_id"]), mapping
                )
            try:
                workflow.confirm(db, conn, row)
            except ValueError:
                raise HTTPException(409, "复核检查点缺失或不匹配") from None
            confirmed = conn.execute(
                """UPDATE tasks SET status='confirmed',step='confirmed',
            draft=%s WHERE id=%s RETURNING *""",
                (db.seal(tid, "draft", draft), tid),
            ).fetchone()
            record_event(db, conn, confirmed, user, "review_confirmed")
            return summary(confirmed)

    @app.post("/tasks/{tid}/export")
    def export(request: Request, tid: UUID, body: Version, user=Depends(auth)):
        db = request.app.state.db
        with write(db, tid, user, body) as (conn, row):
            if row["status"] != "confirmed":
                raise HTTPException(409, "请先确认复核结果")
            document = db.unpack(row, "document")
            mapping = mapping_for(db, row, document)
            report = db.unpack(row, "report")
            draft = db.unpack(row, "draft")
            if row["exported"]:
                if any(
                    not draft[f["id"]]["issue"] and not quality.laws.verify(f["domain"], f["citation"])
                    for f in report["findings"]
                ):
                    raise HTTPException(409, "法源发生变化，暂停提供旧稿，请重新审查")
                data = db.unpack(row, "exported")
            else:
                data = quality.export_report(document, report, draft, mapping)
                conn.execute(
                    "UPDATE tasks SET exported=%s WHERE id=%s", (db.seal(tid, "exported", data), tid)
                )
            record_event(db, conn, row, user, "docx_exported")
            return Response(
                data,
                media_type=DOCX,
                headers={
                    "Content-Disposition": f'attachment; filename="lexguard-{tid}-{body.decision_version}.docx"'
                },
            )

    @app.post("/tasks/{tid}/retry", status_code=202)
    def retry(request: Request, tid: UUID, body: Version, user=Depends(auth)):
        db = request.app.state.db
        with write(db, tid, user, body) as (conn, row):
            if row["draft"]:
                raise HTTPException(409, "已开始人工复核，不能覆盖已有决策")
            if row["status"] == "review" and db.unpack(row, "report")["metrics"]["errors"]:
                inc = 1
            elif row["status"] == "failed":
                inc = 0
            else:
                raise HTTPException(409, "当前没有可重试项")
            return summary(
                conn.execute(
                    """UPDATE tasks SET status='queued',step='queued',
                cycle=cycle+%s,decision_version=decision_version+1 WHERE id=%s RETURNING *""",
                    (inc, tid),
                ).fetchone()
            )

    @app.post("/tasks/{tid}/restore")
    def restore(request: Request, tid: UUID, body: Version, user=Depends(auth)):
        db = request.app.state.db
        with write(db, tid, user, body) as (conn, row):
            parsed = documents.parse_docx(db.unpack(row, "source"), str(body.version))
            mapping = parsed.pop("mapping")
            if parsed != db.unpack(row, "document"):
                raise HTTPException(409, "原文解析结果不一致，请重新导入")
            conn.execute(
                "UPDATE tasks SET mapping=%s WHERE id=%s", (db.seal(tid, "mapping", mapping), tid)
            )
            return summary(row)

    @app.delete("/tasks/{tid}", status_code=204)
    def delete(request: Request, tid: UUID, user=Depends(auth)):
        db = request.app.state.db
        with write(db, tid, user) as (conn, row):
            remove(conn, tid)
        return Response(status_code=204)

    return app


app = create_app()
