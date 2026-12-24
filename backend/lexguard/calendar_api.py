"""Contract and personal obligations, with versioned changes and event dependencies."""

import json
from calendar import monthrange
from datetime import date, timedelta
from hashlib import sha256
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from . import contract_library
from .accounts import task_user

router = APIRouter(prefix="/calendar", tags=["calendar"])
Unit = Literal["days", "months", "working_days"]
Status = Literal["unconfirmed", "confirmed", "completed", "dismissed"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Recurrence(Input):
    unit: Literal["days", "months", "years"]
    interval: int = Field(default=1, ge=1, le=120, strict=True)
    count: int = Field(ge=1, le=120, strict=True)


class Fields(Input):
    title: str = Field(min_length=1, max_length=300)
    domain: str = Field(min_length=1, max_length=40, pattern=r"^[a-z_]+$")
    due_date: date | None = None
    amount: str | None = Field(default=None, max_length=80)
    depends_on: str | None = Field(default=None, max_length=100)
    offset_count: int | None = Field(default=None, ge=-3650, le=3650, strict=True)
    offset_unit: Unit | None = None


class Create(Fields):
    task_id: UUID | None = None
    recurrence: Recurrence | None = None


class Change(Input):
    revision: int = Field(ge=0, strict=True)
    title: str | None = Field(default=None, min_length=1, max_length=300)
    domain: str | None = Field(default=None, min_length=1, max_length=40, pattern=r"^[a-z_]+$")
    due_date: date | None = None
    amount: str | None = Field(default=None, max_length=80)
    depends_on: str | None = Field(default=None, max_length=100)
    offset_count: int | None = Field(default=None, ge=-3650, le=3650, strict=True)
    offset_unit: Unit | None = None
    status: Status | None = None
    actual_date: date | None = None
    actual_amount: str | None = Field(default=None, max_length=80)
    reminder_days: int | None = Field(default=None, ge=0, le=365, strict=True)


class Revision(Input):
    revision: int = Field(ge=0, strict=True)


def shift(day, count, unit):
    if not day or unit == "working_days":
        return None
    try:
        if unit == "days":
            return day + timedelta(days=count)
        if unit == "months":
            n = day.year * 12 + day.month - 1 + count
            year, month = n // 12, n % 12 + 1
            return date(year, month, min(day.day, monthrange(year, month)[1]))
    except (ValueError, OverflowError):
        pass
    return None


def iso(value):
    return value.isoformat() if isinstance(value, date) else value


def scope_lock(conn, owner, task_id):
    # One lock covers creation, changes and dependent date validation within a scope.
    key = f"calendar:task:{task_id}" if task_id else f"calendar:user:{owner}"
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (key,))


def entry_key(identifier):
    return f"calendar:{identifier}"


def unpack(db, row):
    value = db.read(row["owner"], entry_key(row["id"]), row["payload"])
    return value | {
        "revision": row["revision"],
        "task_id": str(row["task_id"]) if row["task_id"] else None,
        "version": str(row["version"]) if row["version"] else None,
    }


def save(db, conn, owner, item, *, deleted=False):
    identifier = item["id"]
    revision = item["revision"] + 1
    value = item | {"revision": revision}
    blob = db.seal(owner, entry_key(identifier), value)
    conn.execute(
        """INSERT INTO calendar_entries(id,owner,task_id,version,revision,payload,deleted)
        VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(id) DO UPDATE SET
        revision=EXCLUDED.revision,payload=EXCLUDED.payload,deleted=EXCLUDED.deleted,updated_at=now()""",
        (identifier, owner, item.get("task_id"), item.get("version"), revision, blob, deleted),
    )
    conn.execute(
        "INSERT INTO calendar_history(entry_id,revision,payload) VALUES (%s,%s,%s)",
        (
            identifier,
            revision,
            db.seal(owner, f"calendar-history:{identifier}:{revision}", value | {"deleted": deleted}),
        ),
    )
    return value


def legacy_item(item):
    rule = item.get("date_rule") or {}
    unit = rule.get("unit", "")
    unit = "working_days" if "工作日" in unit else "months" if "月" in unit else "days"
    return item | {
        "revision": 0,
        "manual": False,
        "actual_date": None,
        "actual_amount": None,
        "amount": item.get("amount"),
        "depends_on": None,
        "offset_count": rule.get("count"),
        "offset_unit": unit if rule.get("count") else None,
    }


def task_items(db, conn, task):
    from .api import extract_obligations

    tid, version = str(task["id"]), str(task["version"])
    generated = [legacy_item(x) for x in extract_obligations(db, task)]
    old = conn.execute(
        "SELECT * FROM obligations WHERE task_id=%s AND version=%s", (tid, version)
    ).fetchall()
    saved = {r["obligation_id"]: r for r in old}
    for item in generated:
        if r := saved.get(item["id"]):
            item.update(
                status=r["status"],
                due_date=iso(r["due_date"]),
                reminder_days=r["reminder_days"],
                revision=0,
            )
    rows = conn.execute(
        "SELECT * FROM calendar_entries WHERE task_id=%s AND version=%s", (tid, version)
    ).fetchall()
    by_id = {x["id"]: x for x in generated}
    for row in rows:
        if row["deleted"]:
            by_id.pop(row["id"], None)
        else:
            by_id[row["id"]] = unpack(db, row)
    values = list(by_id.values())
    # Link a relative payment rule to a unique acceptance event when it is explicit in the source.
    acceptance = [x for x in values if x["domain"] == "acceptance"]
    for item in values:
        rule = item.get("date_rule") or {}
        if (
            not item.get("manual")
            and not item["revision"]
            and item["id"] not in saved
            and item["domain"] == "payment"
            and "验收" in rule.get("base", "")
            and len(acceptance) == 1
        ):
            item.update(depends_on=acceptance[0]["id"])
        item.update(task_id=tid, version=version)
    return resolve(values)


def resolve(values):
    by_id = {x["id"]: x for x in values}
    result = {}

    def visit(item, visiting):
        identifier = item["id"]
        if identifier in result:
            return result[identifier]
        value = dict(item)
        if identifier in visiting:
            return value | {"due_date": None}
        parent = by_id.get(value.get("depends_on"))
        if value.get("depends_on"):
            actual = visit(parent, visiting | {identifier}) if parent else None
            base = actual.get("actual_date") if actual and actual.get("status") == "completed" else None
            try:
                base = date.fromisoformat(base) if isinstance(base, str) else base
            except ValueError:
                base = None
            value["due_date"] = iso(
                shift(base, value.get("offset_count") or 0, value.get("offset_unit"))
            )
        result[identifier] = value
        return value

    return [visit(x, set()) for x in values]


def present(item, *, owner, user, task=None, historical=False):
    value = dict(item)
    value["can_edit"] = owner == user and not historical
    value["can_migrate"] = owner == user and historical and task is not None
    value["version_status"] = "historical" if historical else "current"
    value["task_title"] = (
        None if task is None else task.get("title") or f"合同 {str(task['id'])[:8].upper()}"
    )
    if (
        value.get("status") == "confirmed"
        and value.get("due_date")
        and value["due_date"] < date.today().isoformat()
    ):
        value["status"] = "overdue"
    return value


def visible_tasks(conn, user, task_id=None):
    return conn.execute(
        """SELECT t.id,t.owner,t.version,t.contract_meta,t.contract_type,t.perspective,t.document,t.report,
        t.status,t.decision_version FROM tasks t WHERE t.expires_at>now()
        AND (%s::uuid IS NULL OR t.id=%s) AND
        (t.owner=%s OR EXISTS (SELECT 1 FROM task_members m WHERE m.task_id=t.id
        AND m.member=%s AND m.status='active')) AND t.status IN ('review','confirmed')
        ORDER BY t.id""",
        (task_id, task_id, user, user),
    ).fetchall()


def all_items(db, conn, user, historical=False, task_id=None):
    values = []
    for task in visible_tasks(conn, user, task_id):
        task.update(contract_library.public_metadata(db, task))
        for item in task_items(db, conn, task):
            values.append(present(item, owner=task["owner"], user=user, task=task))
        if historical:
            rows = conn.execute(
                "SELECT * FROM calendar_entries WHERE task_id=%s AND version<>%s AND NOT deleted",
                (task["id"], task["version"]),
            ).fetchall()
            # Dependencies are bound to version-specific IDs. Recalculate using the
            # archived actual dates before determining whether an entry is overdue.
            values.extend(
                present(item, owner=task["owner"], user=user, task=task, historical=True)
                for item in resolve([unpack(db, r) for r in rows])
            )
    rows = (
        []
        if task_id
        else conn.execute(
            "SELECT * FROM calendar_entries WHERE task_id IS NULL AND owner=%s AND NOT deleted", (user,)
        ).fetchall()
    )
    # Standalone dependencies are limited to the same owner's standalone entries.
    standalone = resolve([unpack(db, r) for r in rows])
    values.extend(present(item, owner=user, user=user) for item in standalone)
    return values


def locate(db, conn, user, identifier, *, historical=True):
    item = next((i for i in all_items(db, conn, user, historical) if i["id"] == identifier), None)
    if not item:
        raise HTTPException(404, "履约事项不存在或没有访问权限")
    return item


def owner_scope(conn, user, task_id, *, lock=False):
    if task_id is None:
        if lock:
            scope_lock(conn, user, None)
        return user, None
    from .api import get_row

    task = get_row(conn, task_id, user, lock=lock)
    if task["status"] not in ("review", "confirmed"):
        raise HTTPException(409, "合同尚未完成解析")
    if lock:
        scope_lock(conn, user, task_id)
    return user, task


def validate_dependency(db, conn, user, item):
    dep = item.get("depends_on")
    if not dep:
        item["offset_count"] = item["offset_unit"] = None
        return
    if item.get("offset_count") is None or item.get("offset_unit") is None:
        raise HTTPException(422, "关联事项需要填写时间间隔和单位")
    if dep == item["id"]:
        raise HTTPException(422, "事项不能依赖自身")
    items = {i["id"]: i for i in all_items(db, conn, user)}
    seen = {item["id"]}
    while dep:
        if dep in seen:
            raise HTTPException(422, "履约事项不能循环关联")
        seen.add(dep)
        target = items.get(dep)
        if (
            not target
            or target.get("task_id") != item.get("task_id")
            or target.get("version") != item.get("version")
        ):
            raise HTTPException(422, "关联事项必须属于同一合同版本或同一私人日历")
        dep = target.get("depends_on")


def filtered_items(items, start, end, include_undated, task_id=None):
    def in_range(item):
        due = item.get("due_date")
        return (
            include_undated
            if not due
            else (not start or due >= start.isoformat()) and (not end or due <= end.isoformat())
        )

    return sorted(
        (x for x in items if in_range(x) and (task_id is None or x.get("task_id") == str(task_id))),
        key=lambda x: (x.get("due_date") or "9999", x["id"]),
    )


@router.get("/obligations")
def list_calendar(
    request: Request,
    start: date | None = None,
    end: date | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    include_undated: bool = True,
    include_historical: bool = False,
    task_id: UUID | None = None,
    user=Depends(task_user),
):
    if start and end and start > end:
        raise HTTPException(422, "起始日期不能晚于结束日期")
    db = request.app.state.db
    with db.connect() as conn, conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        items = all_items(db, conn, user, include_historical, task_id)

    items = filtered_items(items, start, end, include_undated, task_id)
    return {
        "items": items[offset : offset + limit],
        "next_offset": offset + limit if offset + limit < len(items) else None,
    }


@router.post("/obligations", status_code=201)
def create_calendar(
    request: Request,
    body: Create,
    request_key: str | None = Header(
        default=None, alias="Idempotency-Key", min_length=8, max_length=128, pattern=r"^[A-Za-z0-9_-]+$"
    ),
    user=Depends(task_user),
):
    db = request.app.state.db
    with db.connect() as conn, conn.transaction():
        fingerprint = sha256(
            json.dumps(body.model_dump(mode="json"), sort_keys=True).encode()
        ).hexdigest()
        if request_key:
            conn.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                (f"calendar:request:{user}:{request_key}",),
            )
            conn.execute(
                "DELETE FROM calendar_requests WHERE owner=%s AND request_key=%s AND expires_at<=now()",
                (user, request_key),
            )
            previous = conn.execute(
                "SELECT fingerprint,response FROM calendar_requests WHERE owner=%s AND request_key=%s",
                (user, request_key),
            ).fetchone()
            if previous:
                if previous["fingerprint"] != fingerprint:
                    raise HTTPException(409, "请求标识已用于其他内容")
                return db.read(user, f"calendar-request:{request_key}", previous["response"])
        owner, task = owner_scope(conn, user, body.task_id, lock=True)
        if not body.title.strip():
            raise HTTPException(422, "标题不能为空")
        if body.recurrence and (not body.due_date or body.depends_on):
            raise HTTPException(422, "周期事项需要固定起始日期")
        recurrence = body.recurrence
        count = recurrence.count if recurrence else 1
        out = []
        for index in range(count):
            due = body.due_date
            if recurrence:
                unit = "months" if recurrence.unit == "years" else recurrence.unit
                step = recurrence.interval * index * (12 if recurrence.unit == "years" else 1)
                due = shift(due, step, unit)
                if not due:
                    raise HTTPException(422, "周期日期超出范围")
            item = {
                "id": "cal_" + uuid4().hex,
                "task_id": str(body.task_id) if task else None,
                "version": str(task["version"]) if task else None,
                "revision": 0,
                "title": body.title,
                "domain": body.domain,
                "due_date": iso(due),
                "amount": body.amount,
                "depends_on": body.depends_on,
                "offset_count": body.offset_count,
                "offset_unit": body.offset_unit,
                "status": "unconfirmed",
                "actual_date": None,
                "actual_amount": None,
                "manual": True,
                "source": "",
                "anchor": "",
                "date_rule": {
                    "kind": "explicit" if due else "relative" if body.depends_on else "unspecified",
                    "text": "",
                },
            }
            validate_dependency(db, conn, user, item)
            out.append(present(save(db, conn, owner, item), owner=owner, user=user, task=task))
        if body.depends_on:
            out = [locate(db, conn, user, out[0]["id"])]
        response = {"items": out, "next_offset": None}
        if request_key:
            conn.execute(
                """INSERT INTO calendar_requests(owner,task_id,request_key,fingerprint,response)
                         VALUES (%s,%s,%s,%s,%s)""",
                (
                    user,
                    body.task_id,
                    request_key,
                    fingerprint,
                    db.seal(user, f"calendar-request:{request_key}", response),
                ),
            )
    return response


def change_item(db, conn, user, identifier, body):
    item = locate(db, conn, user, identifier)
    owner, task = owner_scope(conn, user, item.get("task_id"), lock=True)
    # Re-read after acquiring the scope lock, including any changes from other requests.
    item = locate(db, conn, user, identifier)
    if item["version_status"] == "historical":
        raise HTTPException(409, "历史事项只可查看或迁移")
    fields = body.model_dump(exclude_unset=True, exclude={"revision"})
    if item["revision"] != body.revision:
        comparable = item | {"status": "confirmed" if item["status"] == "overdue" else item["status"]}
        if item["revision"] == body.revision + 1 and all(
            iso(v) == comparable.get(k) for k, v in fields.items()
        ):
            return item
        raise HTTPException(409, "履约事项已变化，请刷新后重试")
    if not item["manual"] and any(k in fields for k in ("title", "domain")):
        raise HTTPException(422, "提取事项的标题和类别由合同原文决定")
    if any(k in fields and fields[k] is None for k in ("title", "domain", "status")):
        raise HTTPException(422, "标题、类别和状态不能为空")
    if "title" in fields and not fields["title"].strip():
        raise HTTPException(422, "标题不能为空")
    value = dict(item)
    for key in ("can_edit", "can_migrate", "version_status", "task_title"):
        value.pop(key, None)
    if value["status"] == "overdue":
        value["status"] = "confirmed"
    value.update({k: iso(v) for k, v in fields.items()})
    # An explicit date replaces the calculated dependency unless the caller
    # also explicitly supplies a dependency in the same update.
    if fields.get("due_date") is not None and "depends_on" not in fields:
        value["depends_on"] = None
        value["offset_count"] = value["offset_unit"] = None
    if value["status"] == "completed" and not value.get("actual_date"):
        raise HTTPException(422, "完成事项必须填写实际完成日期")
    if value["status"] != "completed":
        value["actual_date"] = value["actual_amount"] = None
    if value["status"] == "confirmed" and not value.get("due_date") and not value.get("depends_on"):
        raise HTTPException(422, "确认事项前请填写期限或关联事项")
    validate_dependency(db, conn, user, value)
    save(db, conn, owner, value)
    # Preserve the pre-edit state for extracted entries and migrated legacy entries.
    if item["revision"] == 0:
        conn.execute(
            """INSERT INTO calendar_history(entry_id,revision,payload) VALUES (%s,0,%s)
            ON CONFLICT DO NOTHING""",
            (identifier, db.seal(owner, f"calendar-history:{identifier}:0", item)),
        )
    return locate(db, conn, user, identifier)


@router.patch("/obligations/{identifier}")
def update_calendar(request: Request, identifier: str, body: Change, user=Depends(task_user)):
    db = request.app.state.db
    with db.connect() as conn, conn.transaction():
        return change_item(db, conn, user, identifier, body)


@router.delete("/obligations/{identifier}", status_code=204)
def delete_calendar(
    request: Request, identifier: str, revision: int = Query(ge=1), user=Depends(task_user)
):
    db = request.app.state.db
    with db.connect() as conn, conn.transaction():
        item = locate(db, conn, user, identifier)
        owner, _ = owner_scope(conn, user, item.get("task_id"), lock=True)
        item = locate(db, conn, user, identifier)
        if not item["manual"] or item["version_status"] == "historical":
            raise HTTPException(409, "仅可删除当前版本的手工事项")
        if item["revision"] != revision:
            raise HTTPException(409, "履约事项已变化，请刷新后重试")
        if any(x.get("depends_on") == identifier for x in all_items(db, conn, user)):
            raise HTTPException(409, "请先解除其他事项的关联")
        save(db, conn, owner, item, deleted=True)
    return Response(status_code=204)


@router.get("/obligations/{identifier}/history")
def calendar_history(request: Request, identifier: str, user=Depends(task_user)):
    db = request.app.state.db
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM calendar_entries WHERE id=%s", (identifier,)).fetchone()
        if row:
            if row["task_id"]:
                from .api import get_access_row

                get_access_row(conn, row["task_id"], user)
            elif row["owner"] != user:
                raise HTTPException(404, "履约事项不存在或没有访问权限")
            records = conn.execute(
                "SELECT revision,changed_at,payload FROM calendar_history WHERE entry_id=%s ORDER BY revision DESC",
                (identifier,),
            ).fetchall()
            return {
                "items": [
                    {
                        "revision": r["revision"],
                        "changed_at": r["changed_at"],
                        "entry": db.read(
                            row["owner"], f"calendar-history:{identifier}:{r['revision']}", r["payload"]
                        ),
                    }
                    for r in records
                ]
            }
        item = locate(db, conn, user, identifier)
        return {"items": [{"revision": 0, "changed_at": None, "entry": item}]}


@router.post("/obligations/{identifier}/migrate", status_code=201)
def migrate_calendar(request: Request, identifier: str, body: Revision, user=Depends(task_user)):
    db = request.app.state.db
    with db.connect() as conn, conn.transaction():
        item = locate(db, conn, user, identifier)
        if item["version_status"] != "historical" or not item.get("task_id"):
            raise HTTPException(409, "仅可迁移历史合同事项")
        owner, task = owner_scope(conn, user, item["task_id"], lock=True)
        item = locate(db, conn, user, identifier)
        if item["revision"] != body.revision:
            raise HTTPException(409, "履约事项已变化，请刷新后重试")
        # Repeated migration of the same source into the same version returns the existing copy.
        for row in conn.execute(
            "SELECT * FROM calendar_entries WHERE task_id=%s AND version=%s AND NOT deleted",
            (task["id"], task["version"]),
        ).fetchall():
            existing = unpack(db, row)
            if existing.get("migrated_from") == identifier:
                return present(existing, owner=owner, user=user, task=task)
        value = {
            k: v
            for k, v in item.items()
            if k not in ("can_edit", "can_migrate", "version_status", "task_title")
        }
        value.update(
            id="cal_" + uuid4().hex,
            version=str(task["version"]),
            revision=0,
            manual=True,
            status="unconfirmed",
            actual_date=None,
            actual_amount=None,
            depends_on=None,
            offset_count=None,
            offset_unit=None,
            migrated_from=identifier,
        )
        saved = save(db, conn, owner, value)
        return present(saved, owner=owner, user=user, task=task)


def archive_task(db, conn, task):
    """Preserve extracted and manually maintained entries before replacing a contract version."""
    scope_lock(conn, task["owner"], task["id"])
    for item in task_items(db, conn, task):
        exists = conn.execute("SELECT 1 FROM calendar_entries WHERE id=%s", (item["id"],)).fetchone()
        if not exists:
            save(db, conn, task["owner"], item)


def legacy_update(db, conn, user, task, identifier, body):
    # The old endpoint shares the same revisioned store as the calendar.
    item = locate(db, conn, user, identifier, historical=False)
    if item.get("task_id") != str(task["id"]):
        raise HTTPException(404, "履约事项不存在")
    change = Change(
        revision=item["revision"],
        status=body.status,
        due_date=body.due_date,
        reminder_days=body.reminder_days,
    )
    result = change_item(db, conn, user, identifier, change)
    # Keep the legacy reminder preference in the original table.
    conn.execute(
        """INSERT INTO obligations(task_id,obligation_id,version,decision_version,status,due_date,reminder_days,updated_by)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(task_id,obligation_id) DO UPDATE SET
        status=EXCLUDED.status,due_date=EXCLUDED.due_date,reminder_days=EXCLUDED.reminder_days,
        updated_by=EXCLUDED.updated_by,updated_at=now()""",
        (
            task["id"],
            identifier,
            task["version"],
            task["decision_version"],
            body.status,
            body.due_date,
            body.reminder_days,
            user,
        ),
    )
    return result | {"reminder_days": body.reminder_days}
