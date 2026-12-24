"""Private and team knowledge, immutable revisions and review snapshots."""

import re
from io import BytesIO
from typing import Literal
from uuid import UUID, uuid4

from docx import Document
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from . import documents, quality
from .accounts import task_user

router = APIRouter(prefix="/knowledge", tags=["knowledge"])
Kind = Literal["clause", "template", "standard"]
Contract = Literal["software", "lease"]
Domain = Literal[
    "acceptance",
    "payment",
    "liability",
    "ip",
    "rent",
    "deposit",
    "lease_liability",
    "housing",
    "privacy",
    "lease_term",
]
_DOMAINS = {
    "验收": "acceptance",
    "付款": "payment",
    "回款": "payment",
    "违约": "liability",
    "责任": "liability",
    "知识产权": "ip",
    "租金": "rent",
    "押金": "deposit",
    "退租": "lease_term",
    "维修": "housing",
    "隐私": "privacy",
}
_ALLOWED = {
    "software": {"acceptance", "payment", "liability", "ip"},
    "lease": {"rent", "deposit", "lease_liability", "housing", "privacy", "lease_term"},
}


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def clean(cls, value):
        if isinstance(value, str):
            value = value.strip()
            if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff]", value):
                raise ValueError("含非法字符")
        return value


class Create(Input):
    team_id: UUID | None = None
    kind: Kind
    contract_type: Contract
    title: str = Field(min_length=1, max_length=160)
    body: str = Field(min_length=1, max_length=20000)
    enabled: bool = True
    domain: Domain | None = None


class Update(Input):
    version: int = Field(strict=True, ge=1)
    title: str = Field(min_length=1, max_length=160)
    body: str = Field(min_length=1, max_length=20000)
    enabled: bool
    domain: Domain | None = None


class Favorite(Input):
    favorite: bool


class Preview(Input):
    task_id: UUID
    finding_id: str = Field(min_length=1, max_length=128)
    team_id: UUID | None = None


class FromDecision(Preview):
    source_version: UUID
    title: str | None = Field(default=None, min_length=1, max_length=160)
    body: str = Field(min_length=1, max_length=20000)
    confirmed: bool


def _team(conn, user, team_id, *, write=False):
    if team_id is None:
        return
    row = conn.execute(
        """SELECT m.role FROM team_members m JOIN users u ON u.id=m.user_id
        WHERE m.team_id=%s AND m.user_id=%s AND u.deleted_at IS NULL""",
        (team_id, user),
    ).fetchone()
    if not row:
        raise HTTPException(404, "团队不存在或没有访问权限")
    if write and row["role"] != "owner":
        raise HTTPException(403, "只有团队所有者可以维护团队知识")


def _item(conn, user, identifier, *, write=False, lock=False):
    row = conn.execute(
        "SELECT * FROM knowledge_items WHERE id=%s" + (" FOR UPDATE" if lock else ""),
        (identifier,),
    ).fetchone()
    if not row or (row["team_id"] is None and row["owner_id"] != user):
        raise HTTPException(404, "知识条目不存在")
    _team(conn, user, row["team_id"], write=write)
    return row


def _domain(kind, contract_type, domain, title):
    if kind != "standard":
        if domain is not None:
            raise HTTPException(422, "只有团队标准可以设置审查领域")
        return None
    if domain is None:
        domain = next((value for key, value in _DOMAINS.items() if key in title), None)
    if domain not in _ALLOWED[contract_type]:
        raise HTTPException(422, "请选择与合同类型对应的标准领域")
    return domain


def _public(db, conn, row, user):
    data = db.read(row["id"], "knowledge", row["payload"])
    source_task = row["source_task_id"]
    source_finding = row["source_finding_id"]
    if (
        source_task
        and not conn.execute(
            """SELECT 1 FROM tasks t WHERE t.id=%s AND t.expires_at>now()
        AND (t.owner=%s OR EXISTS (SELECT 1 FROM task_members m
            WHERE m.task_id=t.id AND m.member=%s AND m.status='active'))""",
            (source_task, user, user),
        ).fetchone()
    ):
        source_task = source_finding = None
    favorite = row.get("favorite")
    if favorite is None:
        favorite = bool(
            conn.execute(
                "SELECT 1 FROM knowledge_favorites WHERE item_id=%s AND user_id=%s", (row["id"], user)
            ).fetchone()
        )
    return {
        **{
            key: row[key]
            for key in (
                "id",
                "team_id",
                "kind",
                "contract_type",
                "version",
                "enabled",
                "source_task_id",
                "source_finding_id",
                "updated_at",
            )
        },
        **data,
        "favorite": favorite,
        "source_task_id": source_task,
        "source_finding_id": source_finding,
    }


def _save(db, conn, user, body, *, source_task=None, source_finding=None):
    _team(conn, user, body.team_id, write=True)
    if body.kind == "standard" and body.team_id is None:
        raise HTTPException(422, "团队标准需要选择团队")
    domain = _domain(body.kind, body.contract_type, body.domain, body.title)
    identifier = uuid4()
    payload = db.seal(
        identifier, "knowledge", {"title": body.title, "body": body.body, "domain": domain}
    )
    row = conn.execute(
        """INSERT INTO knowledge_items
        (id,owner_id,team_id,kind,contract_type,version,enabled,payload,source_task_id,source_finding_id)
        VALUES (%s,%s,%s,%s,%s,1,%s,%s,%s,%s) RETURNING *""",
        (
            identifier,
            user,
            body.team_id,
            body.kind,
            body.contract_type,
            body.enabled,
            payload,
            source_task,
            source_finding,
        ),
    ).fetchone()
    conn.execute(
        "INSERT INTO knowledge_versions(item_id,version,payload,enabled) VALUES (%s,1,%s,%s)",
        (identifier, payload, body.enabled),
    )
    return _public(db, conn, row, user)


@router.get("")
def list_items(
    request: Request,
    team_id: UUID | None = None,
    contract_type: Contract | None = None,
    kind: Kind | None = None,
    q: str = Query("", max_length=160),
    favorites: bool = False,
    offset: int = Query(0, ge=0, le=2147483647),
    user=Depends(task_user),
):
    db = request.app.state.db
    with db.connect() as conn, conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        _team(conn, user, team_id)
        needle = q.strip().casefold()
        query = """SELECT k.*, f.item_id IS NOT NULL AS favorite FROM knowledge_items k
            LEFT JOIN knowledge_favorites f ON f.item_id=k.id AND f.user_id=%s WHERE
            ((%s::uuid IS NULL AND k.team_id IS NULL AND k.owner_id=%s) OR k.team_id=%s)
            AND (%s::text IS NULL OR k.contract_type=%s) AND (%s::text IS NULL OR k.kind=%s)
            AND (NOT %s OR f.item_id IS NOT NULL)
            ORDER BY k.updated_at DESC,k.id LIMIT %s OFFSET %s"""
        # Text is encrypted. Filter only this user's scoped rows, stopping after one page.
        params = (
            user,
            team_id,
            user,
            team_id,
            contract_type,
            contract_type,
            kind,
            kind,
            favorites,
            None if needle else 41,
            0 if needle else offset,
        )
        skip = offset if needle else 0
        items = []
        with conn.cursor(name="library_page") as rows:
            rows.itersize = 41
            rows.execute(query, params)
            for row in rows:
                item = _public(db, conn, row, user)
                if needle and needle not in (item["title"] + "\n" + item["body"]).casefold():
                    continue
                if skip:
                    skip -= 1
                    continue
                items.append(item)
                if len(items) > 40:
                    break
        return {"items": items[:40], "next_offset": offset + 40 if len(items) > 40 else None}


@router.post("", status_code=201)
def create(body: Create, request: Request, user=Depends(task_user)):
    db = request.app.state.db
    with db.connect() as conn, conn.transaction():
        return _save(db, conn, user, body)


def _decision_preview(db, conn, user, body):
    from .api import get_access_row, mapping_for

    task = get_access_row(conn, body.task_id, user, lock=True)
    _team(conn, user, body.team_id, write=True)
    if task["status"] != "confirmed" or not task["draft"] or not task["report"]:
        raise HTTPException(409, "请先确认合同和复核决定")
    entry = db.unpack(task, "draft").get(body.finding_id)
    finding = next(
        (f for f in db.unpack(task, "report")["findings"] if f["id"] == body.finding_id), None
    )
    if not entry or not finding or entry["action"] not in ("accept", "edit") or entry.get("issue"):
        raise HTTPException(409, "只能保存已确认且通过核验的采纳或编辑建议")
    document = db.unpack(task, "document")
    mapping = mapping_for(db, task, document)
    clause = next((c for c in document["clauses"] if c["id"] == finding["clause_id"]), None)
    if quality.check_decision(finding, entry, clause, mapping):
        raise HTTPException(409, "建议依据需重新核验，请核对原文和法源版本")
    text = entry["text"] if entry["action"] == "edit" else finding["suggestion"]
    return {
        "title": _sanitize(finding["title"], mapping),
        "body": _sanitize(text, mapping),
        "contract_type": task["contract_type"],
        "source_version": task["version"],
    }, mapping


_NUMBER = r"\d+(?:[,，]\d{3})*(?:\.\d+)?"
_MONEY = re.compile(
    rf"(?:人民币|[¥￥])\s*{_NUMBER}\s*(?:[万亿]?元|[万亿])?"
    rf"|(?<!\d){_NUMBER}\s*[万亿]?元"
    r"|[零壹贰叁肆伍陆柒捌玖拾佰仟万亿]+[元圆](?:整|正)?"
)


def _sanitize(text, mapping):
    # Strip known contract values and recognizable sensitive values before sharing.
    mapping = dict(mapping)
    for value in sorted(set(mapping.values()), key=len, reverse=True):
        if value:
            text = text.replace(value, "【待填写】")
    text = documents.mask(_MONEY.sub("【待填写】", text), mapping)
    return documents.TOKEN_RE.sub("【待填写】", text)


@router.post("/from-decision/preview")
def preview(body: Preview, request: Request, user=Depends(task_user)):
    db = request.app.state.db
    with db.connect() as conn, conn.transaction():
        info, _ = _decision_preview(db, conn, user, body)
        return info


@router.post("/from-decision", status_code=201)
def from_decision(body: FromDecision, request: Request, user=Depends(task_user)):
    if not body.confirmed:
        raise HTTPException(422, "请确认脱敏内容后保存")
    db = request.app.state.db
    with db.connect() as conn, conn.transaction():
        info, mapping = _decision_preview(db, conn, user, body)
        if info["source_version"] != body.source_version:
            raise HTTPException(409, "合同版本已变化，请重新预览")
        try:
            item = Create(
                team_id=body.team_id,
                kind="clause",
                contract_type=info["contract_type"],
                title=_sanitize(body.title or info["title"], mapping),
                body=_sanitize(body.body, mapping),
            )
        except ValidationError:
            raise HTTPException(422, "脱敏后的标题或正文无效，请缩短并重新核对") from None
        return _save(db, conn, user, item, source_task=body.task_id, source_finding=body.finding_id)


@router.get("/{identifier}")
def get_item(identifier: UUID, request: Request, user=Depends(task_user)):
    db = request.app.state.db
    with db.connect() as conn:
        return _public(db, conn, _item(conn, user, identifier), user)


@router.put("/{identifier}")
def update(identifier: UUID, body: Update, request: Request, user=Depends(task_user)):
    db = request.app.state.db
    with db.connect() as conn, conn.transaction():
        row = _item(conn, user, identifier, write=True, lock=True)
        if row["version"] != body.version:
            raise HTTPException(409, "条目版本已变化，请刷新")
        previous = db.read(identifier, "knowledge", row["payload"])
        domain = _domain(
            row["kind"], row["contract_type"], body.domain or previous.get("domain"), body.title
        )
        payload = db.seal(
            identifier, "knowledge", {"title": body.title, "body": body.body, "domain": domain}
        )
        row = conn.execute(
            """UPDATE knowledge_items SET version=version+1,payload=%s,enabled=%s,updated_at=now()
            WHERE id=%s RETURNING *""",
            (payload, body.enabled, identifier),
        ).fetchone()
        conn.execute(
            "INSERT INTO knowledge_versions(item_id,version,payload,enabled) VALUES (%s,%s,%s,%s)",
            (identifier, row["version"], payload, body.enabled),
        )
        return _public(db, conn, row, user)


@router.delete("/{identifier}", status_code=204)
def delete(identifier: UUID, request: Request, version: int = Query(ge=1), user=Depends(task_user)):
    db = request.app.state.db
    with db.connect() as conn, conn.transaction():
        row = _item(conn, user, identifier, write=True, lock=True)
        if row["version"] != version:
            raise HTTPException(409, "条目版本已变化，请刷新")
        conn.execute("DELETE FROM knowledge_items WHERE id=%s", (identifier,))
    return Response(status_code=204)


@router.put("/{identifier}/favorite")
def favorite(identifier: UUID, body: Favorite, request: Request, user=Depends(task_user)):
    db = request.app.state.db
    with db.connect() as conn, conn.transaction():
        row = _item(conn, user, identifier, lock=True)
        if body.favorite:
            conn.execute(
                "INSERT INTO knowledge_favorites VALUES (%s,%s) ON CONFLICT DO NOTHING",
                (identifier, user),
            )
        else:
            conn.execute(
                "DELETE FROM knowledge_favorites WHERE item_id=%s AND user_id=%s", (identifier, user)
            )
        return _public(db, conn, row, user)


@router.get("/{identifier}/versions")
def versions(identifier: UUID, request: Request, user=Depends(task_user)):
    db = request.app.state.db
    with db.connect() as conn, conn.transaction():
        row = _item(conn, user, identifier)
        rows = conn.execute(
            "SELECT * FROM knowledge_versions WHERE item_id=%s ORDER BY version DESC", (identifier,)
        ).fetchall()
        return [
            _public(
                db,
                conn,
                row
                | {
                    "version": v["version"],
                    "payload": v["payload"],
                    "enabled": v["enabled"],
                    "updated_at": v["created_at"],
                },
                user,
            )
            for v in rows
        ]


@router.get("/{identifier}/docx")
def docx(identifier: UUID, request: Request, user=Depends(task_user)):
    db = request.app.state.db
    with db.connect() as conn:
        row = _item(conn, user, identifier)
        if row["kind"] != "template":
            raise HTTPException(409, "仅合同模板可以下载 DOCX")
        data = db.read(identifier, "knowledge", row["payload"])
    document = Document()
    document.add_heading(data["title"], 0)
    for paragraph in data["body"].splitlines():
        document.add_paragraph(paragraph)
    out = BytesIO()
    document.save(out)
    return Response(
        out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": 'attachment; filename="lexguard-template.docx"'},
    )


def snapshot(conn, user, team_id, contract_type, db=None):
    """Capture enabled team standards at import time, with current membership checked."""
    if team_id is None:
        return {"team_id": None, "standards": []}
    if db is None:
        from .db import Database

        db = Database()
    _team(conn, user, team_id)
    rows = conn.execute(
        """SELECT * FROM knowledge_items WHERE team_id=%s AND contract_type=%s
        AND kind='standard' AND enabled ORDER BY id""",
        (team_id, contract_type),
    ).fetchall()
    return {
        "team_id": str(team_id),
        "standards": [
            {
                "id": str(row["id"]),
                "version": row["version"],
                **db.read(row["id"], "knowledge", row["payload"]),
            }
            for row in rows
        ],
    }


_TERMS = {
    "acceptance": ("验收", "验收标准"),
    "payment": ("付款", "支付", "回款", "尾款"),
    "liability": ("违约", "赔偿", "责任"),
    "ip": ("知识产权", "著作权", "专利", "成果归属"),
    "rent": ("租金", "租赁费"),
    "deposit": ("押金", "保证金"),
    "lease_liability": ("违约", "赔偿", "违约金"),
    "housing": ("维修", "修缮", "房屋安全"),
    "privacy": ("隐私", "进入房屋", "入户"),
    "lease_term": ("退租", "解除", "租期", "续租"),
}
_DAYS = r"(\d{1,4})\s*(个?工作日|个?自然日|日历日|天|日)"


def _duration(text, *, limit=False):
    if "验收" not in text:
        return None
    # Require an explicit acceptance deadline adjacent to the duration.
    prefix = r"验收(?:期限|时间|期|时限)?\s*(?:应当|应|须|需|为|在|于|不得|不)?\s*"
    pattern = prefix + (r"(?:超过|最多|最长|上限为|至多|不得超过|不超过)\s*" if limit else "")
    matches = re.findall(pattern + _DAYS, text)
    if len(matches) != 1:
        return None
    number, unit = matches[0]
    unit = "工作日" if "工作日" in unit else "自然日" if "自然日" in unit or "日历日" in unit else "日"
    return int(number), unit


def apply_standards(report, snapshot, clauses=None):
    """Attach commercial standards and clause anchors for human review."""
    standards = (snapshot or {}).get("standards", [])
    matches = []
    for standard in standards:
        ids = [
            f["id"]
            for f in report.get("findings", [])
            if f.get("domain") == standard.get("domain") and "id" in f
        ]
        terms = _TERMS.get(standard.get("domain"), ())
        anchors, notices = [], []
        for clause in clauses or []:
            text = clause.get("masked", "")
            if not any(term in text for term in terms):
                continue
            anchors.append({"id": clause["id"], "anchor": clause["anchor"]})
            if standard.get("domain") == "acceptance":
                maximum = _duration(standard.get("body", ""), limit=True)
                actual = _duration(text)
                if maximum and actual and maximum[1] == actual[1] and actual[0] > maximum[0]:
                    notices.append(f"{clause['anchor']}的验收期限超过团队标准，请人工核对。")
        if ids or anchors:
            matches.append(
                {
                    **standard,
                    "finding_ids": ids,
                    "anchors": anchors,
                    "notice": "\n".join(notices) or None,
                    "kind": "commercial",
                }
            )
    return report | {"team_standards": matches}
