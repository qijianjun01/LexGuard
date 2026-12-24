"""Owner-scoped contract library, searchable workspace metadata, and batch actions."""

from pathlib import PurePath
from typing import Literal
from uuid import UUID, uuid4

from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .accounts import task_user
from .db import lock_task, remove

router = APIRouter(tags=["contracts"])
Risk = Literal["all", "high", "medium", "low", "pending", "none"]
Action = Literal["favorite", "unfavorite", "move", "remove", "delete"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def clean(cls, value):
        if isinstance(value, str):
            value = value.strip()
            if not value or any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in value):
                raise ValueError("字段含无效字符")
        return value


class FolderCreate(Input):
    name: str = Field(min_length=1, max_length=80)


class FolderRename(FolderCreate):
    pass


class Rename(Input):
    version: UUID
    title: str = Field(min_length=1, max_length=160)


class BulkItem(Input):
    task_id: UUID
    version: UUID


class Bulk(Input):
    action: Action
    items: list[BulkItem] = Field(min_length=1, max_length=100)
    folder_id: UUID | None = None

    @field_validator("items")
    @classmethod
    def unique_items(cls, value):
        if len({x.task_id for x in value}) != len(value):
            raise ValueError("合同不能重复")
        return value


def save_import_meta(db, conn, tid, filename, contract_type):
    """Store a sanitized display name and source name within the task's encrypted payload."""
    raw = PurePath(str(filename or "").replace("\\", "/")).name
    raw = "".join(c for c in raw if ord(c) >= 32 and ord(c) != 127).strip(" .")
    if not raw:
        raw = f"合同-{str(tid)[:8]}.docx"
    if len(raw) > 180:
        ext = ".docx" if raw.casefold().endswith(".docx") else ""
        raw = raw[: 180 - len(ext)] + ext
    title = raw[:-5] if raw.casefold().endswith(".docx") else raw
    title = title.strip(" .") or f"合同-{str(tid)[:8]}"
    # Legacy clients use a constant multipart filename. Keep it searchable.
    if raw.casefold() == "contract.docx":
        stem = "软件开发合同" if contract_type == "software" else "住宅租赁合同"
        title = f"{stem}-{str(tid)[:8]}"
    conn.execute(
        "UPDATE tasks SET contract_meta=%s WHERE id=%s",
        (db.seal(tid, "contract_meta", {"title": title[:160], "original_filename": raw}), tid),
    )
    return {"title": title[:160], "original_filename": raw}


def public_metadata(db, row):
    fallback = f"{'软件开发合同' if row.get('contract_type') == 'software' else '住宅租赁合同'}-{str(row['id'])[:8]}"
    if not row.get("contract_meta"):
        return {"title": fallback, "original_filename": None}
    try:
        data = db.read(row["id"], "contract_meta", row["contract_meta"])
        return {"title": data["title"], "original_filename": data["original_filename"]}
    except (InvalidToken, KeyError, TypeError, ValueError):
        return {"title": fallback, "original_filename": None}


def _folder(conn, user, identifier, *, lock=False):
    row = conn.execute(
        "SELECT * FROM contract_folders WHERE id=%s AND owner=%s" + (" FOR UPDATE" if lock else ""),
        (identifier, user),
    ).fetchone()
    if not row:
        raise HTTPException(404, "文件夹不存在")
    return row


def _visible_task(conn, user, item, *, lock=False, owner_only=False):
    query = """SELECT t.id,t.owner,t.version FROM tasks t WHERE t.id=%s AND t.expires_at>now()
        AND (t.owner=%s OR EXISTS (SELECT 1 FROM task_members m
            WHERE m.task_id=t.id AND m.member=%s AND m.status='active'))"""
    if lock:
        query += " FOR UPDATE OF t"
    row = conn.execute(query, (item.task_id, user, user)).fetchone()
    if not row:
        raise HTTPException(404, "合同不存在或无权访问")
    if owner_only and row["owner"] != user:
        raise HTTPException(403, "只有合同所有者可以修改或删除合同")
    if row["version"] != item.version:
        raise HTTPException(409, "合同版本已变化，请刷新列表后重试")
    return row


def _risk_data(db, row):
    counts = dict(high=0, medium=0, low=0, pending=0, total=0)
    if row["status"] not in ("review", "confirmed"):
        return counts, False
    try:
        report = db.unpack(row, "report") if row["report"] else {}
    except (InvalidToken, KeyError, TypeError, ValueError):
        report = {}
    incomplete = report.get("metrics", {}).get("errors") != [] or "findings" not in report
    for finding in report.get("findings", []):
        counts["total"] += 1
        severity = finding.get("severity")
        if severity in counts:
            counts[severity] += 1
        if not finding.get("verified") or finding.get("issues") or not finding.get("citation"):
            counts["pending"] += 1
    return counts, incomplete


def _item(db, row, user):
    meta = public_metadata(db, row)
    folder_id = row["folder_id"]
    risks, incomplete = _risk_data(db, row)
    return {
        "id": str(row["id"]),
        "version": str(row["version"]),
        "contract_type": row["contract_type"],
        "perspective": row["perspective"],
        "status": row["status"],
        "step": row["step"],
        "created_at": row["created_at"],
        "expires_at": row["expires_at"],
        **meta,
        "owner": row["owner"],
        "is_owner": row["owner"] == user,
        "can_rename": row["owner"] == user,
        "can_delete": row["owner"] == user,
        "risks": risks,
        "risk_incomplete": incomplete,
        "favorite": row["favorite"],
        "folder_id": str(folder_id) if folder_id else None,
        "assignees": row["assignees"] or [],
    }


def _risk_matches(item, value):
    counts = item["risks"]
    if value == "all":
        return True
    if value == "none":
        return (
            item["status"] in {"review", "confirmed"}
            and not item["risk_incomplete"]
            and counts["total"] == 0
        )
    if value == "pending":
        return item["risk_incomplete"] or counts["pending"] > 0
    return counts[value] > 0


@router.get("/contract-assignees")
def assignees(request: Request, user=Depends(task_user)):
    db = request.app.state.db
    with db.connect() as conn:
        rows = conn.execute(
            """SELECT id,name,role FROM (
              SELECT person.id,person.name,person.role,
                row_number() OVER (PARTITION BY person.id ORDER BY
                CASE person.role WHEN 'owner' THEN 0 ELSE 1 END
                ) AS role_rank
              FROM (
                SELECT m.member AS id,COALESCE(u.nickname,m.member) AS name,'owner' AS role
                FROM task_members m LEFT JOIN users u ON u.id=m.member
                WHERE m.role='owner' AND m.status='active' AND
                  EXISTS (SELECT 1 FROM tasks t WHERE t.id=m.task_id AND t.expires_at>now()
                    AND (t.owner=%s OR EXISTS (SELECT 1 FROM task_members access
                        WHERE access.task_id=t.id AND access.member=%s AND access.status='active')))
                UNION
                SELECT m.member AS id,COALESCE(u.nickname,m.member) AS name,m.role
                FROM task_members m LEFT JOIN users u ON u.id=m.member
                JOIN tasks assigned ON assigned.id=m.task_id
                WHERE m.role='reviewer' AND m.status='active'
                  AND EXISTS (SELECT 1 FROM task_assignments a
                    WHERE a.task_id=m.task_id AND a.assignee=m.member AND a.status<>'approved')
                  AND EXISTS (SELECT 1 FROM tasks t WHERE t.id=m.task_id AND t.expires_at>now()
                    AND (t.owner=%s OR EXISTS (SELECT 1 FROM task_members access
                        WHERE access.task_id=t.id AND access.member=%s AND access.status='active')))
              ) AS person
            ) people WHERE role_rank=1 ORDER BY lower(name),id""",
            (user, user, user, user),
        ).fetchall()
    return {"items": rows}


@router.get("/contract-folders")
def folders(request: Request, user=Depends(task_user)):
    with request.app.state.db.connect() as conn:
        rows = conn.execute(
            """SELECT f.id,f.name,f.created_at,count(t.id)::int AS count
               FROM contract_folders f LEFT JOIN contract_folder_items i
                 ON i.folder_id=f.id AND i.owner=f.owner
               LEFT JOIN tasks t ON t.id=i.task_id AND t.expires_at>now()
                 AND (t.owner=f.owner OR EXISTS (
                   SELECT 1 FROM task_members member WHERE member.task_id=t.id
                   AND member.member=f.owner AND member.status='active'))
               WHERE f.owner=%s GROUP BY f.id ORDER BY f.created_at,f.id""",
            (user,),
        ).fetchall()
    return {"items": rows}


@router.post("/contract-folders", status_code=201)
def create_folder(body: FolderCreate, request: Request, user=Depends(task_user)):
    identifier = uuid4()
    try:
        with request.app.state.db.connect() as conn, conn.transaction():
            row = conn.execute(
                "INSERT INTO contract_folders(id,owner,name) VALUES (%s,%s,%s) RETURNING *",
                (identifier, user, body.name),
            ).fetchone()
    except Exception as exc:
        from psycopg.errors import UniqueViolation

        if isinstance(exc, UniqueViolation):
            raise HTTPException(409, "同名文件夹已存在") from None
        raise
    return row


@router.patch("/contract-folders/{identifier}")
def rename_folder(identifier: UUID, body: FolderRename, request: Request, user=Depends(task_user)):
    with request.app.state.db.connect() as conn, conn.transaction():
        _folder(conn, user, identifier, lock=True)
        try:
            return conn.execute(
                "UPDATE contract_folders SET name=%s WHERE id=%s RETURNING *",
                (body.name, identifier),
            ).fetchone()
        except Exception as exc:
            from psycopg.errors import UniqueViolation

            if isinstance(exc, UniqueViolation):
                raise HTTPException(409, "同名文件夹已存在") from None
            raise


@router.delete("/contract-folders/{identifier}", status_code=204)
def delete_folder(identifier: UUID, request: Request, user=Depends(task_user)):
    with request.app.state.db.connect() as conn, conn.transaction():
        _folder(conn, user, identifier, lock=True)
        conn.execute("DELETE FROM contract_folders WHERE id=%s", (identifier,))


@router.get("/contracts")
def list_contracts(
    request: Request,
    q: str = Query("", max_length=160),
    status: str | None = None,
    contract_type: Literal["software", "lease"] | None = None,
    risk: Risk = "all",
    assignee: str | None = None,
    folder_id: UUID | None = None,
    favorites: bool = False,
    offset: int = Query(0, ge=0, le=2147483647),
    limit: int = Query(40, ge=1, le=100),
    user=Depends(task_user),
):
    if status is not None and status not in {"queued", "processing", "review", "confirmed", "failed"}:
        raise HTTPException(422, "合同状态无效")
    db = request.app.state.db
    needle = q.strip().casefold()
    with db.connect() as conn, conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        if folder_id is not None:
            _folder(conn, user, folder_id)
        if assignee and assignee != "me":
            # Avoid disclosing an identity the caller has never seen in a contract.
            allowed = conn.execute(
                """SELECT 1 FROM task_members m JOIN tasks t ON t.id=m.task_id
                   WHERE m.member=%s AND m.status='active' AND t.expires_at>now()
                     AND (t.owner=%s OR EXISTS (SELECT 1 FROM task_members access
                         WHERE access.task_id=t.id AND access.member=%s AND access.status='active'))
                   LIMIT 1""",
                (assignee, user, user),
            ).fetchone()
            if not allowed:
                raise HTTPException(404, "负责人不存在或无权访问")
        statement = """SELECT t.id,t.owner,t.version,t.contract_type,t.perspective,t.status,
                 t.step,t.created_at,t.expires_at,t.contract_meta,t.report,
                 EXISTS (SELECT 1 FROM contract_favorites f
                    WHERE f.task_id=t.id AND f.owner=%s) AS favorite,
                 (SELECT i.folder_id FROM contract_folder_items i
                    WHERE i.task_id=t.id AND i.owner=%s) AS folder_id
               ,people.assignees
               FROM tasks t
               LEFT JOIN LATERAL (
                 SELECT jsonb_agg(
                   jsonb_build_object('id',member.id,'name',member.name,'role',member.role)
                   ORDER BY lower(member.name),member.id
                 ) AS assignees FROM (
                   SELECT DISTINCT m.member AS id,COALESCE(u.nickname,m.member) AS name,m.role
                   FROM task_members m LEFT JOIN users u ON u.id=m.member
                   WHERE m.task_id=t.id AND m.status='active' AND (
                     m.role='owner'
                     OR m.role='reviewer' AND EXISTS (
                       SELECT 1 FROM task_assignments a WHERE a.task_id=m.task_id
                       AND a.assignee=m.member AND a.status<>'approved'))
                 ) member
               ) people ON true
               WHERE t.expires_at>now()
               AND (t.owner=%s OR EXISTS (SELECT 1 FROM task_members m
                   WHERE m.task_id=t.id AND m.member=%s AND m.status='active'))
               AND (%s::text IS NULL OR t.status=%s)
               AND (%s::text IS NULL OR t.contract_type=%s)
               AND (NOT %s OR EXISTS (SELECT 1 FROM contract_favorites f
                    WHERE f.task_id=t.id AND f.owner=%s))
               AND (%s::uuid IS NULL OR EXISTS (SELECT 1 FROM contract_folder_items i
                    WHERE i.task_id=t.id AND i.owner=%s AND i.folder_id=%s))
               AND (%s::text IS NULL OR t.owner=%s OR
                    people.assignees @> jsonb_build_array(jsonb_build_object('id', %s::text)))
               ORDER BY t.created_at DESC,t.id"""
        person = user if assignee == "me" else assignee
        params = (
            user,
            user,
            user,
            user,
            status,
            status,
            contract_type,
            contract_type,
            favorites,
            user,
            folder_id,
            user,
            folder_id,
            person,
            person,
            person,
        )
        page = []
        total = 0
        with conn.cursor(name="contract_library_rows") as rows:
            rows.itersize = 100
            rows.execute(statement, params)
            for row in rows:
                item = _item(db, row, user)
                if (
                    needle
                    and needle
                    not in (item["title"] + "\n" + (item["original_filename"] or "")).casefold()
                ):
                    continue
                if not _risk_matches(item, risk):
                    continue
                if offset <= total < offset + limit:
                    page.append(item)
                total += 1
        return {
            "items": page,
            "next_offset": offset + limit if total > offset + limit else None,
            "total_after_filters": total,
        }


@router.patch("/contracts/{task_id}")
def rename_contract(task_id: UUID, body: Rename, request: Request, user=Depends(task_user)):
    db = request.app.state.db
    with db.connect() as conn, conn.transaction():
        row = conn.execute(
            """SELECT id,owner,version,contract_type,contract_meta FROM tasks
               WHERE id=%s AND owner=%s AND expires_at>now() FOR UPDATE""",
            (task_id, user),
        ).fetchone()
        if not row or row["owner"] != user:
            raise HTTPException(404, "合同不存在或无权修改")
        if row["version"] != body.version:
            raise HTTPException(409, "合同版本已变化，请刷新后重试")
        previous = public_metadata(db, row)
        meta = previous | {"title": body.title}
        conn.execute(
            "UPDATE tasks SET contract_meta=%s WHERE id=%s",
            (db.seal(task_id, "contract_meta", meta), task_id),
        )
        return {"id": str(task_id), "version": str(body.version), **meta}


@router.post("/contracts/batch")
def bulk_contracts(body: Bulk, request: Request, user=Depends(task_user)):
    if body.action == "move" and body.folder_id is None:
        raise HTTPException(422, "请选择目标文件夹")
    if body.action != "move" and body.folder_id is not None:
        raise HTTPException(422, "仅移动操作可以指定文件夹")
    db = request.app.state.db
    results = []
    with db.connect() as conn, conn.transaction():
        if body.folder_id is not None:
            _folder(conn, user, body.folder_id, lock=True)
        # Authorize and lock only visible tasks, always in a consistent order.
        for item in sorted(body.items, key=lambda entry: entry.task_id):
            try:
                _visible_task(conn, user, item, lock=True, owner_only=body.action == "delete")
                if body.action != "delete":
                    if body.action == "favorite":
                        conn.execute(
                            "INSERT INTO contract_favorites(owner,task_id) VALUES (%s,%s) ON CONFLICT DO NOTHING",
                            (user, item.task_id),
                        )
                    elif body.action == "unfavorite":
                        conn.execute(
                            "DELETE FROM contract_favorites WHERE owner=%s AND task_id=%s",
                            (user, item.task_id),
                        )
                    elif body.action == "move":
                        conn.execute(
                            """INSERT INTO contract_folder_items(owner,task_id,folder_id)
                               VALUES (%s,%s,%s) ON CONFLICT(owner,task_id) DO UPDATE
                                 SET folder_id=EXCLUDED.folder_id,updated_at=now()""",
                            (user, item.task_id, body.folder_id),
                        )
                    else:
                        conn.execute(
                            "DELETE FROM contract_folder_items WHERE owner=%s AND task_id=%s",
                            (user, item.task_id),
                        )
                else:
                    if not lock_task(conn, item.task_id):
                        raise HTTPException(409, "合同正在处理，请稍后重试")
                    remove(conn, item.task_id)
                results.append({"task_id": str(item.task_id), "success": True})
            except HTTPException as exc:
                results.append(
                    {
                        "task_id": str(item.task_id),
                        "success": False,
                        "status": exc.status_code,
                        "error": exc.detail,
                    }
                )
        by_id = {entry["task_id"]: entry for entry in results}
        return {"results": [by_id[str(item.task_id)] for item in body.items]}


def cleanup_user(conn, user):
    """Remove personal library metadata at account deletion. Tasks cascade their related rows."""
    conn.execute("DELETE FROM contract_favorites WHERE owner=%s", (user,))
    conn.execute("DELETE FROM contract_folder_items WHERE owner=%s", (user,))
    conn.execute("DELETE FROM contract_folders WHERE owner=%s", (user,))
