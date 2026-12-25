"""HTTPS task API. Only authenticated owners can dereference document IDs."""

import asyncio
import hmac
import json
import os
import re
import threading
from contextlib import asynccontextmanager, contextmanager
from datetime import date
from hashlib import sha256
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, Response, UploadFile
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from . import (
    accounts,
    calendar_api,
    contract_library,
    contracts,
    documents,
    exports_api,
    knowledge,
    laws,
    obligations,
    quality,
    risk_comparison,
    teams,
    todos,
    versions,
    workflow,
)
from .accounts import task_user as auth
from .db import Database, lock_task, remove

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MAX_UPLOAD_BODY = documents.MAX_FILE + 2 * 1024 * 1024  # Multipart envelope, not extra file bytes.
WEB_INDEX = Path(__file__).resolve().parents[2] / "frontend" / "index.html"
WEB_ROOT = WEB_INDEX.parent
WEB_ASSETS = frozenset(
    {
        "app.js",
        "shared.js",
        "account.js",
        "collaboration.js",
        "review.js",
        "import.js",
        "app.css",
        "account.css",
        "review.css",
        "import.css",
    }
)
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
MemberRole = Literal["reviewer"]
AssignmentStatus = Literal["open", "in_review", "approved", "changes_requested"]


class Version(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: UUID
    decision_version: int = Field(strict=True, ge=0)


class ComparisonExport(Version):
    task_id: UUID
    contract_version: int = Field(strict=True, ge=1)
    idempotency_key: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")


class WorkspaceWrite(Version):
    # Existing clients submit just the two revision fields.
    task_id: UUID | None = None
    contract_version: int | None = Field(default=None, strict=True, ge=1)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")

    @model_validator(mode="after")
    def validate_identity(self):
        fields = {"task_id", "contract_version", "idempotency_key"}
        if fields & self.model_fields_set and any(getattr(self, key) is None for key in fields):
            raise ValueError("请同时提供任务编号、合同版次和幂等键")
        return self


class Decision(WorkspaceWrite):
    action: Literal["accept", "edit", "skip", "issue"]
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


def navigation(stage, resume=None):
    return {"product_stage": stage, "resume_target": resume or stage}


def is_contract_upload(request):
    path = request.url.path
    return request.method == "POST" and (
        path in ("/tasks", "/contracts/detect")
        or re.fullmatch(r"/tasks/[^/]+/versions", path) is not None
    )


class ImportFailure(Exception):
    def __init__(self, code, detail, status_code=422):
        super().__init__(detail)
        self.code = code
        self.status_code = status_code

    def response(self):
        payload = navigation("import") | {"code": self.code, "detail": str(self)}
        if self.code == "parse_failed":
            # Parsing precedes INSERT. Never persist a broken source to create a failure state.
            payload["status"] = "parse_failed"
        return JSONResponse(payload, status_code=self.status_code)


def read_contract(file: UploadFile, version: UUID):
    if not file.filename or not file.filename.lower().endswith(".docx"):
        raise ImportFailure("invalid_format", "请上传 DOCX 文件")
    data = file.file.read(documents.MAX_FILE + 1)
    try:
        return data, documents.parse_docx(data, str(version))
    except documents.DocxLimitError as exc:
        raise ImportFailure(exc.code, str(exc), 413) from None
    except documents.InvalidDocx as exc:
        raise ImportFailure("invalid_format", str(exc)) from None
    except (ValueError, RecursionError):
        raise ImportFailure("parse_failed", "DOCX 正文解析失败，请检查文档后重新导入") from None


def review_profile(document, contract_type, perspective):
    detected = contracts.detect(document["clauses"])["contract_type"]
    if detected == "unsupported":
        raise ImportFailure("unsupported_contract", "暂未支持这类合同的专项审查，请核对文档")
    if contract_type is None:
        # Clients from the first release sent only a mode. Keep recognized
        # software contracts working without guessing the role on a lease.
        if detected != "software":
            raise ImportFailure("profile_required", "请先确认合同类型及审查身份")
        contract_type = detected
    if contract_type == "software" and perspective in (None, "developer"):
        return "software", "developer"
    if contract_type == "lease" and perspective in ("tenant", "landlord"):
        return "lease", perspective
    raise ImportFailure("invalid_profile", "审查身份与合同类型不匹配，请重新选择")


def get_row(conn, tid, user, *, lock=False, metadata_only=False):
    fields = "id,version,status,decision_version" if metadata_only else "*"
    row = conn.execute(
        f"SELECT {fields} FROM tasks WHERE id=%s AND owner=%s AND expires_at>now()"
        + (" FOR UPDATE" if lock else ""),
        (tid, user),
    ).fetchone()
    if not row:
        raise HTTPException(404, "任务不存在或已到期")
    return row


def get_access_row(conn, tid, user, *, lock=False, metadata_only=False):
    fields = "id,version,status,decision_version" if metadata_only else "*"
    row = conn.execute(
        f"SELECT {fields} FROM tasks WHERE id=%s AND expires_at>now() AND "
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
            clauses = document["clauses"]
            tokens = {token for c in clauses for token in documents.TOKEN_RE.findall(c["masked"])}
            if (
                isinstance(mapping, dict)
                and mapping.keys() == tokens
                and all(isinstance(v, str) and v for v in mapping.values())
                and all(documents.restore(c["masked"], mapping) == c["text"] for c in clauses)
            ):
                return mapping
    except (InvalidToken, ValueError):
        pass
    raise HTTPException(409, "脱敏映射缺失或损坏，请先恢复")


def contract_number(conn, row):
    number = row.get("contract_version")
    if number is None:
        versions = conn.execute(
            "SELECT version,parent_version FROM task_versions WHERE task_id=%s ORDER BY created_at,version",
            (row["id"],),
        ).fetchall()
        number = version_numbers(versions).get(row["version"], 1)
    return number


def reserve_intent(db, conn, row, user, operation, body):
    """Bind a key to one authorized operation under the existing task row lock."""
    if body.idempotency_key is None:
        return False
    if body.task_id != row["id"] or body.contract_version != contract_number(conn, row):
        raise HTTPException(409, "任务或合同版次已变更，请重新查询")
    key = sha256(body.idempotency_key.encode()).digest()
    payload = json.dumps([str(user), operation, body.model_dump(mode="json")], sort_keys=True)
    digest = hmac.digest(db.auth_key, payload.encode(), "sha256")
    existing = conn.execute(
        "SELECT request_hash FROM workspace_writes WHERE task_id=%s AND key_hash=%s",
        (row["id"], key),
    ).fetchone()
    if existing:
        if existing["request_hash"] != digest:
            raise HTTPException(409, "幂等键已用于其他操作或版本，请重新查询")
        return True
    conn.execute(
        "INSERT INTO workspace_writes(task_id,key_hash,request_hash) VALUES (%s,%s,%s)",
        (row["id"], key, digest),
    )
    return False


def task_snapshot(db, conn, row, *, full=False, confirmation=False):
    """Project one saved task revision for reads, writes and homepage rows."""
    value = {key: row[key] for key in PUBLIC}
    status = row["status"]
    value.update(
        task_id=row["id"],
        contract_version=contract_number(conn, row),
        exported=status == "confirmed" and bool(row["exported"]),
    )
    # Retries may retain an older report until the worker replaces it.
    ready = status in ("review", "confirmed") and row["report"] is not None
    document = db.unpack(row, "document") if full or ready else None
    decisions = db.unpack(row, "draft") if ready and row["draft"] else {}
    report = db.unpack(row, "report") if ready else None
    unresolved = quality.annotate_unresolved(document, report, decisions) if ready else []
    value.update(quality.unresolved_fields(unresolved[0]["unresolved_reason"] if unresolved else None))
    value["unresolved_count"] = len(unresolved)
    if status == "failed":
        value["step"] = "failed"
        if full:
            value["failure_reason"] = {
                "failed_timeout": "自动审查处理超时。",
                "failed_scanning": "合同条款扫描中断。",
                "failed_analyzing": "模型分析中断。",
                "failed_verifying": "原文与依据核验中断。",
            }.get(row["step"], "审查流程中断，未记录具体原因。")
        target = navigation("audit", "import")
    elif status == "confirmed":
        target = navigation("export")
    elif status != "review":
        target = navigation("audit")
    elif not ready or any(f["id"] not in decisions for f in report["findings"]):
        target = navigation("review")
    else:
        # A reminder, never a gate on the existing confirm/export operations.
        target = navigation("unresolved" if unresolved else "confirm")
    value.update(target)
    if full or confirmation:
        value["unresolved_items"] = unresolved
        value["mapping_available"] = row["mapping"] is not None
    if ready and (full or confirmation):
        try:
            mapping = mapping_for(db, row, document)
        except HTTPException:
            if confirmation:
                raise
            mapping = {}
            value["mapping_available"] = False
        for item in unresolved:
            for field in ("title", "message"):
                item[field] = documents.restore(item[field], mapping)
        if confirmation:
            value["revision_count"] = sum(not f["is_unresolved"] for f in report["findings"])
            value["export_notice"] = (
                f"含 {len(unresolved)} 项未决事项，将保留原文并列入对照稿汇总表。"
                if unresolved else "没有未决事项。"
            )
    if not full:
        return value

    value.update(
        warnings=document["warnings"],
        missing_attachments=document["missing_attachments"],
        clauses=[{k: c[k] for k in ("id", "anchor", "text")} for c in document["clauses"]],
        decisions=decisions,
    )
    if ready:
        for item in report["findings"]:
            for field in ("evidence", "title", "message", "suggestion", "reason"):
                item[field] = documents.restore(item[field], mapping)
        value.update(report)
    return value


def scoped_details(db, conn, row, user):
    result = task_snapshot(db, conn, row, full=True) | contract_library.public_metadata(db, row)
    result["can_confirm"] = (
        row["owner"] == user
        and result["resume_target"] in ("unresolved", "confirm")
        and result["mapping_available"]
        and not conn.execute(
            """SELECT 1 FROM task_assignments WHERE task_id=%s AND version=%s
            AND status <> 'approved' LIMIT 1""", (row["id"], row["version"])
        ).fetchone()
    )
    if (
        "team_standards" in result
        and not conn.execute(
            "SELECT 1 FROM team_members WHERE team_id=%s AND user_id=%s",
            (row["knowledge_team_id"], user),
        ).fetchone()
    ):
        result.pop("team_standards")
    return result


def page_snapshots(db, conn, user, items_by_id=None):
    """Read a visible page in one query, without fetching source files or exported bytes."""
    if items_by_id is not None and not items_by_id:
        return {}
    # Current versions form a single chain. Older imports may predate task_versions.
    query = f"""SELECT {",".join(PUBLIC)},contract_meta,owner,
        GREATEST(1,(SELECT count(*) FROM task_versions WHERE task_id=tasks.id)) AS contract_version,
        exported IS NOT NULL AS exported,
        CASE WHEN status IN ('review','confirmed') THEN document END AS document,
        CASE WHEN status IN ('review','confirmed') THEN report END AS report,
        draft
        FROM tasks WHERE expires_at>now() AND (owner=%s OR EXISTS (
            SELECT 1 FROM task_members WHERE task_id=tasks.id AND member=%s AND status='active'))"""
    params = [user, user]
    if items_by_id is not None:
        query += " AND id=ANY(%s)"
        params.append(list(items_by_id))
    query += " ORDER BY created_at DESC LIMIT 100"
    result = {}
    with conn.cursor(name="task_snapshots") as rows:
        rows.itersize = 10
        rows.execute(query, params)
        for row in rows:
            try:
                snapshot = task_snapshot(db, conn, row)
            except InvalidToken:
                # Leave other contracts accessible. Opening the damaged task still returns 409.
                snapshot = task_snapshot(db, conn, row | {"report": None})
                snapshot.update(quality.unresolved_fields("issue"), unresolved_count=1)
            if items_by_id is None:
                snapshot.update(
                    contract_library.public_metadata(db, row), can_delete=row["owner"] == user
                )
            else:
                item = items_by_id[row["id"]]
                if "risks" in item and item["status"] != row["status"]:
                    # The worker may have published the report since the library selected this page.
                    snapshot["risks"], snapshot["risk_incomplete"] = contract_library._risk_data(db, row)
            result[row["id"]] = snapshot
    return result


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
    return {
        "version": row["version"],
        "decision_version": row["decision_version"],
        "members": members,
        "assignments": assignments,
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
    return obligations.extract_calendar(
        document["clauses"],
        report.get("findings", []),
        str(row["version"]),
        contract_type=row["contract_type"],
        perspective=row["perspective"],
    )


def obligation_details(db, row, user):
    with db.connect() as conn:
        values = calendar_api.task_items(db, conn, row)
    for item in values:
        item["decision_version"] = row["decision_version"]
    return [calendar_api.present(item, owner=row["owner"], user=user, task=row) for item in values]


def version_numbers(rows):
    by_id = {row["version"]: row for row in rows}
    numbers = {}
    for row in rows:
        chain = []
        seen = set()
        current = row["version"]
        while current in by_id and current not in numbers and current not in seen:
            seen.add(current)
            chain.append(current)
            current = by_id[current]["parent_version"]
        number = numbers.get(current, len(numbers))
        for identifier in reversed(chain):
            number += 1
            numbers[identifier] = number
    return numbers


def _compare_versions(db, conn, tid, user, from_version, to_version, *, access=False):
    task = (get_access_row if access else get_row)(conn, tid, user, lock=True, metadata_only=True)
    if from_version == to_version:
        raise HTTPException(422, "请选择两个不同的合同版本")
    rows = conn.execute(
        "SELECT version,parent_version FROM task_versions WHERE task_id=%s ORDER BY created_at,version",
        (tid,),
    ).fetchall()
    snapshots = conn.execute(
        """SELECT version,status,document,report FROM task_versions
        WHERE task_id=%s AND version IN (%s,%s)""",
        (tid, from_version, to_version),
    ).fetchall()
    by_id = {row["version"]: row for row in snapshots}
    if from_version not in by_id or to_version not in by_id:
        raise HTTPException(404, "合同版本不存在")
    numbers = version_numbers(rows)

    def load(identifier):
        snapshot = by_id[identifier]
        document = db.read(tid, f"version:{identifier}:document", snapshot["document"])
        report = None
        if identifier == task["version"]:
            if task["status"] in ("review", "confirmed"):
                current = conn.execute("SELECT report FROM tasks WHERE id=%s", (tid,)).fetchone()
                if current["report"]:
                    report = db.read(tid, "report", current["report"])
        elif snapshot["status"] in ("review", "confirmed") and snapshot["report"]:
            report = db.read(tid, f"version:{identifier}:report", snapshot["report"])
        return document, report

    old_doc, old_report = load(from_version)
    new_doc, new_report = load(to_version)
    diff = versions.compare_documents(old_doc, new_doc)
    incomplete = any(doc.get("warnings") or doc.get("missing_attachments") for doc in (old_doc, new_doc))
    return {
        "from_version": from_version,
        "to_version": to_version,
        "from_number": numbers[from_version],
        "to_number": numbers[to_version],
        **diff,
        "risk_comparison": risk_comparison.compare_risks(
            diff["changes"], old_report, new_report, incomplete=incomplete
        ),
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

    app.include_router(exports_api.export_router())
    app.include_router(accounts.router)
    app.include_router(teams.router)
    app.include_router(knowledge.router)
    app.include_router(calendar_api.router)
    # Reuse the library's filters and pagination as a dependency. Register its other
    # routes unchanged, without mutating the shared router or shadowing GET /contracts.
    library = APIRouter()
    library.routes.extend(
        route
        for route in contract_library.router.routes
        if route.endpoint is not contract_library.list_contracts
    )
    app.include_router(library)

    @app.get("/contracts", tags=["contracts"])
    def home(request: Request, page=Depends(contract_library.list_contracts), user=Depends(auth)):
        db = request.app.state.db
        items = {UUID(item["id"]): item for item in page["items"]}
        with db.connect() as conn, conn.transaction():
            snapshots = page_snapshots(db, conn, user, items)
        for tid, item in items.items():
            state = snapshots.get(tid)
            if not state or str(state["version"]) != item["version"]:
                raise HTTPException(409, "合同列表已变化，请刷新后重试")
            item.update(state)
        return page | navigation("home")

    @app.middleware("http")
    async def guard(request, call_next):
        if request.url.scheme != "https":
            return JSONResponse({"detail": "需要 HTTPS"}, status_code=400)
        if request.method in ("POST", "PUT", "PATCH"):
            upload = is_contract_upload(request)
            length = request.headers.get("content-length", "")
            limit = MAX_UPLOAD_BODY if upload else 65536
            if not length.isascii() or not length.isdigit() or len(length) > 10 or int(length) > limit:
                if upload:
                    return ImportFailure(
                        "request_too_large", "请提供不超过 22 MiB 的有效请求大小", 413
                    ).response()
                return JSONResponse({"detail": "请提供正确的请求大小"}, status_code=413)
        response = await call_next(request)
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request, exc):
        if is_contract_upload(request):
            return ImportFailure("invalid_input", "请检查 DOCX 文件、合同类型及审查身份").response()
        return JSONResponse({"detail": "无效参数，请检查版本、文件及操作字段"}, status_code=422)

    @app.exception_handler(ImportFailure)
    async def import_failure(request, exc):
        return exc.response()

    @app.exception_handler(413)
    async def body_too_large(request, exc):
        if is_contract_upload(request):
            return ImportFailure("request_too_large", "上传请求超过 22 MiB", 413).response()
        return await http_exception_handler(request, exc)

    @app.exception_handler(InvalidToken)
    async def invalid_payload(request, exc):
        return JSONResponse({"detail": "数据无法解密，请检查密钥或恢复备份"}, status_code=409)

    @app.get("/", include_in_schema=False)
    def root():
        return FileResponse(
            WEB_INDEX,
            media_type="text/html; charset=utf-8",
            headers={
                "Content-Security-Policy": (
                    "default-src 'none'; base-uri 'self'; form-action 'self'; "
                    "frame-ancestors 'none'; object-src 'none'; "
                    "connect-src 'self'; script-src 'self'; "
                    "style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:"
                ),
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "strict-origin-when-cross-origin",
            },
        )

    @app.get("/web/{name}", include_in_schema=False)
    def web_asset(name: str):
        if name not in WEB_ASSETS:
            raise HTTPException(404, "网页资源不存在")
        asset = WEB_ROOT / name
        if not asset.is_file():
            raise HTTPException(404, "网页资源不存在")
        media_type = "text/css; charset=utf-8" if name.endswith(".css") else "text/javascript; charset=utf-8"
        return FileResponse(
            asset,
            media_type=media_type,
            headers={"X-Content-Type-Options": "nosniff"},
        )

    @app.get("/health")
    def health(request: Request):
        with request.app.state.db.connect() as conn:
            conn.execute("SELECT 1")
        configured = all(os.getenv("LEXGUARD_" + k) for k in ("BASE_URL", "MODEL", "API_KEY"))
        return {"status": "ok", "model_configured": configured}

    @app.get("/laws")
    def law_catalog(
        q: str = Query("", max_length=160),
        domain: laws.Domain | None = None,
        contract_type: Literal["software", "lease"] | None = None,
        history: bool = False,
        offset: int = Query(0, ge=0, le=2147483647),
        user=Depends(auth),
    ):
        return laws.catalog(q, domain, contract_type, history, offset)

    @app.post("/contracts/detect", max_body_size=MAX_UPLOAD_BODY)
    def detect_contract(file: UploadFile, mode: Literal["rules", "dual"] = "rules", user=Depends(auth)):
        """Inspect without creating a task. Model assistance is explicitly opt-in."""
        _, document = read_contract(file, uuid4())
        return contracts.detect(document["clauses"], assist=mode == "dual") | navigation("import")

    @app.post("/tasks", status_code=202, max_body_size=MAX_UPLOAD_BODY)
    def upload(
        request: Request,
        file: UploadFile,
        mode: Mode | None = None,
        contract_type: Literal["software", "lease"] | None = None,
        perspective: Literal["developer", "tenant", "landlord"] | None = None,
        team_id: UUID | None = None,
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
                snapshot = knowledge.snapshot(conn, user, team_id, contract_type, db)
                row = conn.execute(
                    """INSERT INTO tasks
                    (id,owner,version,mode,contract_type,perspective,source,document,mapping,expires_at,
                    knowledge_team_id,knowledge_snapshot)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,now()+%s*interval '1 day',%s,%s)
                    RETURNING *""",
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
                        team_id,
                        db.seal(tid, "knowledge_snapshot", snapshot) if team_id else None,
                    ),
                ).fetchone()
                contract_library.save_import_meta(db, conn, tid, file.filename, contract_type)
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
                return task_snapshot(db, conn, row)

    @app.get("/tasks")
    def recent(request: Request, user=Depends(auth)):
        db = request.app.state.db
        with db.connect() as conn, conn.transaction():
            return list(page_snapshots(db, conn, user).values())

    @app.get("/tasks/todos")
    def my_todos(request: Request, offset: int = Query(0, ge=0, le=2147483647), user=Depends(auth)):
        db = request.app.state.db
        with db.connect() as conn, conn.transaction():
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            items = todos.list_todos(db, conn, user, offset)
            states = page_snapshots(db, conn, user, {item["id"]: item for item in items})
            # Keep the assignment's own status, distinct from the task status.
            return [states[item["id"]] | item for item in items]

    @app.get("/tasks/{tid}")
    def task(request: Request, tid: UUID, user=Depends(auth)):
        db = request.app.state.db
        with db.connect() as conn, conn.transaction():
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            row = get_access_row(conn, tid, user)
            return scoped_details(db, conn, row, user)

    @app.get("/tasks/{tid}/versions")
    def list_versions(request: Request, tid: UUID, user=Depends(auth)):
        db = request.app.state.db
        with db.connect() as conn, conn.transaction():
            task = get_access_row(conn, tid, user, lock=True, metadata_only=True)
            rows = conn.execute(
                """SELECT version,parent_version,created_at,label,status,summary
                FROM task_versions WHERE task_id=%s ORDER BY created_at,version""",
                (tid,),
            ).fetchall()
            numbers = version_numbers(rows)
            return [
                row
                | {
                    "number": numbers[row["version"]],
                    "label": f"版本 {numbers[row['version']]}",
                    "status": task["status"] if row["version"] == task["version"] else row["status"],
                }
                for row in sorted(rows, key=lambda row: numbers[row["version"]], reverse=True)
            ]

    @app.get("/tasks/{tid}/versions/compare")
    def compare_versions(
        request: Request,
        tid: UUID,
        from_version: UUID,
        to_version: UUID,
        user=Depends(auth),
    ):
        db = request.app.state.db
        with db.connect() as conn, conn.transaction():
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
        with db.connect() as conn, conn.transaction():
            comparison = _compare_versions(db, conn, tid, user, from_version, to_version, access=True)
        data = documents.render_version_diff_docx(
            comparison["changes"],
            str(from_version),
            str(to_version),
            risk_comparison=comparison["risk_comparison"],
            from_number=comparison["from_number"],
            to_number=comparison["to_number"],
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

    @app.post("/tasks/{tid}/versions", status_code=202, max_body_size=MAX_UPLOAD_BODY)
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
                    status=EXCLUDED.status,
                    source=EXCLUDED.source, document=EXCLUDED.document,
                    report=EXCLUDED.report, draft=EXCLUDED.draft""",
                (
                    tid,
                    old_version,
                    None,
                    "历史版本",
                    row["status"],
                    Jsonb(
                        {
                            "added": 0,
                            "removed": 0,
                            "changed": 0,
                            "unchanged": len(old_document["clauses"]),
                        }
                    ),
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
            calendar_api.archive_task(db, conn, row)
            conn.execute("DELETE FROM task_assignments WHERE task_id=%s", (tid,))
            team_id = row["knowledge_team_id"]
            if (
                team_id
                and not conn.execute(
                    "SELECT 1 FROM team_members WHERE team_id=%s AND user_id=%s", (team_id, user)
                ).fetchone()
            ):
                team_id = None
            snapshot = knowledge.snapshot(conn, user, team_id, row["contract_type"], db)
            current = conn.execute(
                """UPDATE tasks SET version=%s,source=%s,document=%s,mapping=%s,
                knowledge_team_id=%s,knowledge_snapshot=%s,
                report=NULL,draft=NULL,exported=NULL,status='queued',step='queued',
                decision_version=0,cycle=cycle+1 WHERE id=%s RETURNING *""",
                (
                    new_version,
                    db.seal(tid, "source", data),
                    db.seal(tid, "document", document),
                    db.seal(tid, "mapping", mapping),
                    team_id,
                    db.seal(tid, "knowledge_snapshot", snapshot) if team_id else None,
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
            return task_snapshot(db, conn, current) | {"comparison": diff["counts"]}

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
        with collaboration_write(db, tid, user, body, ("owner", "reviewer")) as (conn, row):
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
        with db.connect() as conn, conn.transaction():
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            row = get_access_row(conn, tid, user)
            data = collaboration_payload(db, conn, row)
            role = member_role(conn, tid, user)
            return data | {
                "task_id": tid,
                "my_role": role,
                "my_id": user,
            }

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
                """UPDATE task_assignments SET assignee=%s,status='open',updated_by=%s,updated_at=now()
                WHERE task_id=%s AND assignee=%s AND version=%s AND status<>'approved'""",
                (user, user, tid, member, row["version"]),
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
            if row["status"] != "review":
                raise HTTPException(409, "当前不能修改指派")
            role = member_role(conn, tid, user)
            target_role = member_role(conn, tid, body.assignee)
            if target_role is None:
                raise HTTPException(404, "指派成员不存在或已移除")
            existing = conn.execute(
                """SELECT finding_id,assignee,status,version,decision_version,updated_by,updated_at
                FROM task_assignments WHERE task_id=%s AND finding_id=%s""",
                (tid, finding_id),
            ).fetchone()
            if role == "reviewer":
                if (
                    body.assignee != user
                    or body.status != "in_review"
                    or (existing and existing["assignee"] != user)
                ):
                    raise HTTPException(403, "复核人只能认领或处理自己的条款")
                if existing and existing["status"] not in ("open", "in_review", "changes_requested"):
                    raise HTTPException(409, "已处理条款需由所有者重新指派")
                if not existing and row["draft"] and finding_id in db.unpack(row, "draft"):
                    raise HTTPException(409, "该条款已有复核决定，请由所有者指派")
            elif body.status not in ("open", "changes_requested"):
                raise HTTPException(403, "完成状态由保存复核决定自动更新")
            elif body.status == "changes_requested" and (
                not existing or existing["assignee"] != body.assignee
            ):
                raise HTTPException(409, "请先指派条款再要求重新处理")
            report = db.unpack(row, "report") if row["report"] else {"findings": []}
            if not any(item["id"] == finding_id for item in report["findings"]):
                raise HTTPException(404, "审查项不存在")
            if existing and existing["assignee"] == body.assignee and existing["status"] == body.status:
                return {
                    "version": row["version"],
                    "decision_version": row["decision_version"],
                    "assignment": existing,
                }
            if existing and role == "owner":
                # Reject delayed submissions from before reassignment or a request for rework.
                row["decision_version"] = conn.execute(
                    "UPDATE tasks SET decision_version=decision_version+1 WHERE id=%s "
                    "RETURNING decision_version",
                    (tid,),
                ).fetchone()["decision_version"]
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

    @app.get("/tasks/{tid}/obligations")
    def list_obligations(request: Request, tid: UUID, user=Depends(auth)):
        db = request.app.state.db
        with db.connect() as conn:
            row = get_access_row(conn, tid, user)
        return obligation_details(db, row, user)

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
            return calendar_api.legacy_update(db, conn, user, row, obligation_id, body)

    @app.get("/tasks/{tid}/events")
    async def events(request: Request, tid: UUID, user=Depends(auth)):
        db = request.app.state.db

        def progress():
            with db.connect() as conn, conn.transaction():
                if (
                    hasattr(request.state, "session_id")
                    and not conn.execute(
                        """SELECT 1 FROM user_sessions WHERE id=%s AND access_hash=%s
                        AND access_until>now() AND expires_at>now()""",
                        (request.state.session_id, request.state.access_hash),
                    ).fetchone()
                ):
                    return None
                return page_snapshots(db, conn, user, {tid: {}}).get(tid)

        first = await asyncio.to_thread(progress)
        if not first:
            raise HTTPException(404, "未找到任务")

        async def stream():
            row = first
            while row:
                status = row["status"]
                event = "progress" if status in ("processing", "queued") else (
                    "failed" if status == "failed" else "completed"
                )
                data = {key: row[key] for key in (
                    "task_id", "status", "step", "product_stage", "resume_target",
                    "version", "contract_version", "decision_version",
                )}
                data["event"] = event
                yield f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"
                if event != "progress":
                    break
                await asyncio.sleep(1)
                row = await asyncio.to_thread(progress)

        return StreamingResponse(
            stream(), media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.put("/tasks/{tid}/decisions/{finding_id}")
    def decide(request: Request, tid: UUID, finding_id: str, body: Decision, user=Depends(auth)):
        db = request.app.state.db
        with db.connect() as conn, conn.transaction():
            row = get_access_row(conn, tid, user, lock=True)
            if body.version != row["version"]:
                raise HTTPException(409, "合同版本已变更，请重新查询")
            role = require_role(conn, tid, user, ("owner", "reviewer"))
            assignment = conn.execute(
                """SELECT assignee,status FROM task_assignments
                WHERE task_id=%s AND finding_id=%s AND version=%s""",
                (tid, finding_id, row["version"]),
            ).fetchone()
            if role == "reviewer" and (not assignment or assignment["assignee"] != user):
                raise HTTPException(403, "复核人只能处理本人已指派的条款")
            if not lock_task(conn, tid):
                raise HTTPException(409, "审查仍在运行，请稍后重试")
            if row["status"] != "review":
                raise HTTPException(409, "当前不在待复核状态")
            draft = db.unpack(row, "draft") if row["draft"] else {}
            replay = reserve_intent(db, conn, row, user, "decide/" + finding_id, body)
            change = body.model_dump(include={"action", "text", "applicability_confirmed"})
            current = row["decision_version"]
            if body.idempotency_key and not replay and current != body.decision_version:
                raise HTTPException(409, "决策版本已变更")
            last = draft.get(finding_id, {})
            if (
                last.get("revision") == current
                and body.decision_version in (current, current - 1)
                and all(change[k] == last[k] for k in change)
                and (not assignment or assignment["status"] == "approved")
            ):
                return task_snapshot(db, conn, row) | {"decision": last}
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
                "INSERT INTO decisions(task_id,version,revision,payload) VALUES (%s,%s,%s,%s)",
                (
                    tid,
                    row["version"],
                    current + 1,
                    db.seal(tid, "decision", {"finding_id": finding_id, **change}),
                ),
            )
            row["draft"] = db.seal(tid, "draft", draft)
            conn.execute(
                "UPDATE tasks SET draft=%s,decision_version=decision_version+1 WHERE id=%s",
                (row["draft"], tid),
            )
            if assignment and assignment["status"] != "approved":
                conn.execute(
                    """UPDATE task_assignments SET status='approved',decision_version=%s,
                    updated_by=%s,updated_at=now() WHERE task_id=%s AND finding_id=%s""",
                    (current + 1, user, tid, finding_id),
                )
            row["decision_version"] = current + 1
            record_event(db, conn, row, user, "decision_saved", {"finding_id": finding_id})
            return task_snapshot(db, conn, row) | {"decision": change}

    @app.post("/tasks/{tid}/confirm")
    def confirm(request: Request, tid: UUID, body: WorkspaceWrite, user=Depends(auth)):
        db = request.app.state.db
        with write(db, tid, user, body) as (conn, row):
            reserve_intent(db, conn, row, user, "confirm", body)
            if row["status"] == "confirmed":
                return task_snapshot(db, conn, row, confirmation=True)
            if row["status"] != "review":
                raise HTTPException(409, "当前不能确认")
            report = db.unpack(row, "report")
            draft = db.unpack(row, "draft") if row["draft"] else {}
            if set(draft) != {f["id"] for f in report["findings"]}:
                raise HTTPException(409, "请先逐条处理审查项")
            assignments = conn.execute(
                """SELECT finding_id,status FROM task_assignments
                WHERE task_id=%s AND version=%s""",
                (tid, row["version"]),
            ).fetchall()
            if any(a["status"] != "approved" or a["finding_id"] not in draft for a in assignments):
                raise HTTPException(409, "请先完成所有指派条款")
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
            return task_snapshot(db, conn, confirmed, confirmation=True)

    @app.post("/tasks/{tid}/export")
    def export(request: Request, tid: UUID, body: ComparisonExport, user=Depends(auth)):
        db = request.app.state.db
        with write(db, tid, user, body) as (conn, row):
            reserve_intent(db, conn, row, user, "export", body)
            if row["status"] != "confirmed" or not row["report"] or not row["draft"]:
                raise HTTPException(409, "请先确认复核结果")
            key = sha256(body.idempotency_key.encode()).digest()
            # The task row lock serializes the lookup, generation and audit event.
            # An existing key takes precedence over a cache for another request.
            cached = conn.execute(
                """SELECT * FROM comparison_exports WHERE task_id=%s AND (
                    key_hash=%s OR (contract_version=%s AND version=%s AND decision_version=%s)
                ) ORDER BY (key_hash=%s) DESC LIMIT 1""",
                (tid, key, body.contract_version, body.version, body.decision_version, key),
            ).fetchone()
            if cached and (
                cached["contract_version"] != body.contract_version
                or cached["version"] != body.version
                or cached["decision_version"] != body.decision_version
            ):
                raise HTTPException(409, "导出幂等键已用于其他版本，请重新查询")
            document = db.unpack(row, "document")
            mapping = mapping_for(db, row, document)
            if any("⟦LG" in c["text"] for c in document["clauses"]):
                raise HTTPException(409, "原文含脱敏占位符，请核对原始合同")
            report = db.unpack(row, "report")
            draft = db.unpack(row, "draft")
            if set(draft) != {f["id"] for f in report["findings"]}:
                raise HTTPException(409, "复核记录不完整，请重新核对")
            if cached:
                if not row["exported"]:
                    raise HTTPException(409, "对照稿缓存缺失，请恢复备份")
                data = db.unpack(row, "exported")
                if sha256(data).digest() != cached["result_hash"]:
                    raise HTTPException(409, "对照稿缓存校验失败，请恢复备份")
                revisions = cached["revision_ids"]
                included = set(revisions)
                if any(
                    f["id"] in included and not laws.verify(f["domain"], f["citation"])
                    for f in report["findings"]
                ):
                    raise HTTPException(409, "法源发生变化，暂停提供旧稿，请重新审查")
            else:
                # Pre-migration copies have no verified receipt. Regenerate from the confirmed draft.
                data, revisions = quality.export_report(document, report, draft, mapping)
                if documents.contains_placeholder(data):
                    raise HTTPException(409, "对照稿含未还原的脱敏占位符，已停止导出")
                conn.execute(
                    "UPDATE tasks SET exported=%s WHERE id=%s", (db.seal(tid, "exported", data), tid)
                )
                record_event(db, conn, row, user, "docx_exported")
            if not cached or cached["key_hash"] != key:
                conn.execute(
                    """INSERT INTO comparison_exports
                    (task_id,key_hash,contract_version,version,decision_version,result_hash,revision_ids)
                    VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                    (tid, key, body.contract_version, body.version, body.decision_version,
                     sha256(data).digest(), revisions),
                )
            return Response(
                data,
                media_type=DOCX,
                headers={
                    "Content-Disposition": f'attachment; filename="lexguard-{tid}-{body.decision_version}.docx"'
                },
            )

    @app.post("/tasks/{tid}/retry", status_code=202)
    def retry(request: Request, tid: UUID, body: WorkspaceWrite, user=Depends(auth)):
        db = request.app.state.db
        with write(db, tid, user, body, allow_replay=bool(body.idempotency_key)) as (conn, row):
            replay = reserve_intent(db, conn, row, user, "retry", body)
            if replay and row["decision_version"] == body.decision_version + 1:
                return task_snapshot(db, conn, row)
            if body.decision_version != row["decision_version"]:
                raise HTTPException(409, "决策版本已变更")
            if row["draft"]:
                raise HTTPException(409, "已开始人工复核，不能覆盖已有决策")
            if row["status"] == "review" and db.unpack(row, "report")["metrics"]["errors"]:
                inc = 1
            elif row["status"] == "failed":
                inc = 0
            else:
                raise HTTPException(409, "当前没有可重试项")
            queued = conn.execute(
                """UPDATE tasks SET status='queued',step='queued',
                cycle=cycle+%s,decision_version=decision_version+1 WHERE id=%s RETURNING *""",
                (inc, tid),
            ).fetchone()
            return task_snapshot(db, conn, queued)

    @app.post("/tasks/{tid}/restore")
    def restore(request: Request, tid: UUID, body: WorkspaceWrite, user=Depends(auth)):
        db = request.app.state.db
        with write(db, tid, user, body) as (conn, row):
            if reserve_intent(db, conn, row, user, "restore", body):
                return task_snapshot(db, conn, row)
            parsed = documents.parse_docx(db.unpack(row, "source"), str(body.version))
            mapping = parsed.pop("mapping")
            if parsed != db.unpack(row, "document"):
                raise HTTPException(409, "原文解析结果不一致，请重新导入")
            conn.execute(
                "UPDATE tasks SET mapping=%s WHERE id=%s", (db.seal(tid, "mapping", mapping), tid)
            )
            return task_snapshot(db, conn, row)

    @app.delete("/tasks/{tid}", status_code=204)
    def delete(request: Request, tid: UUID, user=Depends(auth)):
        db = request.app.state.db
        with write(db, tid, user) as (conn, row):
            remove(conn, tid)
        return Response(status_code=204)

    return app


app = create_app()
