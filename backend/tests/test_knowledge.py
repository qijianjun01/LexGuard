"""Knowledge access, revisions and review evidence."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from lexguard import knowledge


def knowledge_client(db, token="a" * 40):
    app = FastAPI()
    app.state.db = db
    app.include_router(knowledge.router)
    return TestClient(app, base_url="https://testserver", headers={"Authorization": "Bearer " + token})


def test_personal_knowledge_is_private_and_versioned(db, api):
    with knowledge_client(db) as owner, knowledge_client(db, "b" * 40) as other:
        data = {"kind": "clause", "contract_type": "software", "title": "验收", "body": "十日内验收"}
        created = owner.post("/knowledge", json=data)
        assert created.status_code == 201, created.text
        item = created.json()
        path = "/knowledge/" + item["id"]
        assert other.get(path).status_code == 404
        assert other.get("/knowledge").json()["items"] == []
        assert owner.put(path + "/favorite", json={"favorite": True}).is_success
        changed = owner.put(
            path, json={"version": 1, "title": "验收期限", "body": "五日内验收", "enabled": True}
        )
        assert changed.status_code == 200, changed.text
        assert changed.json()["version"] == 2 and changed.json()["favorite"]
        assert (
            owner.put(
                path, json={"version": 1, "title": "旧", "body": "旧", "enabled": True}
            ).status_code
            == 409
        )
        assert [v["version"] for v in owner.get(path + "/versions").json()] == [2, 1]
        assert other.delete(path, params={"version": 2}).status_code == 404


def test_standard_snapshot_requires_team_membership_and_keeps_version(db, api, account):
    a, b = account("knowledge-owner@x.test"), account("knowledge-member@x.test")
    ah = {"Authorization": "Bearer " + a["access_token"]}
    bh = {"Authorization": "Bearer " + b["access_token"]}
    team = api.post("/teams", headers=ah, json={"name": "知识团队"}).json()["team"]["id"]
    with knowledge_client(db) as client:
        item = client.post(
            "/knowledge",
            headers=ah,
            json={
                "team_id": team,
                "kind": "standard",
                "contract_type": "software",
                "title": "付款",
                "body": "验收后十日付款",
            },
        )
        assert item.status_code == 201, item.text
        assert client.get("/knowledge", headers=bh, params={"team_id": team}).status_code == 404
        with db.connect() as conn:
            try:
                knowledge.snapshot(conn, b["user"]["id"], team, "software")
            except Exception as exc:
                assert getattr(exc, "status_code", None) == 404
            else:
                raise AssertionError("unauthorized snapshot")
            snap = knowledge.snapshot(conn, a["user"]["id"], team, "software")
        assert snap["standards"][0]["version"] == 1
        report = knowledge.apply_standards(
            {"findings": [{"id": "f1", "domain": "payment", "evidence": "付款时间由甲方决定"}]}, snap
        )
        assert report["team_standards"][0]["version"] == 1
