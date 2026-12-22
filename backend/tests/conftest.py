from io import BytesIO
from uuid import uuid4

import pytest
from docx import Document
from fastapi.testclient import TestClient
from lexguard.api import create_app
from lexguard.db import Database
from lexguard.workflow import process_one
from psycopg import sql
from psycopg.conninfo import make_conninfo


def sample(extra=""):
    doc = Document()
    for text in [
        "验收以甲方满意为准。",
        "付款期限由甲方决定。",
        "乙方承担无限责任。",
        "软件著作权自交付时起归甲方。",
        "联系人：张三，电话13812345678。",
        extra,
    ]:
        if text:
            doc.add_paragraph(text)
    data = BytesIO()
    doc.save(data)
    return data.getvalue()


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setenv("LEXGUARD_TOKENS", "one:" + "a" * 40 + ",two:" + "b" * 40)
    for k in ("MODEL", "BASE_URL", "API_KEY"):
        monkeypatch.setenv("LEXGUARD_" + k, "")
    admin = Database()
    name = "lg_test_" + uuid4().hex
    with admin.connect() as conn:
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(name)))
    db = Database()
    db.url = make_conninfo(admin.url, options="-csearch_path=" + name)
    try:
        yield db
    finally:
        with admin.connect() as conn:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(name)))


@pytest.fixture
def api(db):
    with TestClient(
        create_app(db, worker=False),
        base_url="https://testserver",
        headers={"Authorization": "Bearer " + "a" * 40},
    ) as client:
        yield client


@pytest.fixture
def upload(api, db):
    def create(mode="rules", extra=""):
        response = api.post(
            "/tasks", params={"mode": mode}, files={"file": ("sample.docx", sample(extra))}
        )
        assert response.status_code == 202, response.text
        assert process_one(db)
        task = api.get("/tasks/" + response.json()["id"]).json()
        assert task["status"] == "review", task
        return task

    return create
