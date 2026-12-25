"""Controlled migration checks across the worker, HTTP snapshots and real HTTPS pages."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from shutil import copyfile
from uuid import uuid4

from conftest import sample
from test_contract_types import doc
from test_review import export_body
from test_sse_events import messages
from test_web_flow import MIME, queue_contract, register, wait_route, workspace_state
from test_web_flow import browser as browser
from test_web_flow import browser_server as browser_server

from lexguard import db as storage
from lexguard import workflow


def test_web_audit_failure_reason_survives_refresh_and_retry(browser, browser_server, monkeypatch):
    scan = workflow.rules.scan

    def timeout_once(*args, **kwargs):
        monkeypatch.setattr(workflow.rules, "scan", scan)
        raise TimeoutError("private-scan-detail")

    monkeypatch.setattr(workflow.rules, "scan", timeout_once)
    page = browser.new_page(ignore_https_errors=True)
    register(page, browser_server, "audit-failure@example.test", "审查重试")
    queue_contract(page)
    page.locator("[data-reimport]").wait_for(timeout=15000)
    tid = workspace_state(page)["task_id"]
    failed = wait_route(page, "import", tid)
    assert failed["status"] == "failed"
    assert "超时" in page.locator(".task-state").inner_text()
    assert "private-scan-detail" not in str(failed)
    page.reload()
    page.locator("[data-retry]").wait_for()
    assert "超时" in page.locator(".task-state").inner_text()
    page.locator("[data-retry]").click()
    recovered = wait_route(page, "review", tid)
    assert recovered["decision_version"] == failed["decision_version"] + 1
    assert recovered["status"] == "review" and recovered["findings"]
    assert not recovered.get("failure_reason")
    page.close()


def test_verification_failure_reason_is_safe_and_snapshot_only(api, db, monkeypatch):
    def broken_report(*args, **kwargs):
        raise RuntimeError("private-quality-detail")

    monkeypatch.setattr(workflow.quality, "build_report", broken_report)
    task = api.post("/tasks", files={"file": ("failure.docx", sample())}).json()
    path = "/tasks/" + task["id"]
    assert workflow.process_one(db)
    snapshot = api.get(path).json()
    assert snapshot["status"] == snapshot["step"] == "failed"
    assert "核验" in snapshot.get("failure_reason", "")
    assert "private-quality-detail" not in str(snapshot)
    (event,) = messages(api.get(path + "/events"))
    assert event["event"] == "failed" and event["step"] == "failed"
    assert all(snapshot[k] == v for k, v in event.items() if k != "event")
    assert "failure_reason" not in api.get("/tasks").json()[0]


def test_web_detect_back_and_confirm_tenant_before_creation(browser, browser_server, db):
    page = browser.new_page(ignore_https_errors=True)
    register(page, browser_server, "tenant-import@example.test", "导入验收")
    page.locator("[data-import]").first.click()

    def detect(title, kind):
        page.locator("[data-import-file]").set_input_files(
            {"name": title + ".docx", "mimeType": MIME, "buffer": doc(title)}
        )
        assert page.locator("[data-import-detect]").is_disabled()
        page.locator("[data-import-consent]").check()
        page.locator("[data-import-detect]").click()
        page.locator("[data-import-back]").wait_for()
        state = wait_route(page, "import")
        assert state["detection"]["contract_type"] == kind
        assert state["product_stage"] == state["resume_target"] == "import"

    create = page.locator("[data-import-create]")
    for title, kind in (("合作协议", "unknown"), ("劳动合同", "unsupported")):
        detect(title, kind)
        if kind == "unknown":
            assert create.is_disabled() and page.locator("[data-import-type]").is_enabled()
        else:
            assert create.count() == 0 and page.locator("[data-import-reselect]").is_visible()
        page.locator("[data-import-back]").click()
        page.locator('[data-import-view="select"]').wait_for()
        assert wait_route(page, "import")["task_id"] is None

    detect("住宅租赁合同", "lease")
    assert create.is_disabled()
    page.locator("[data-import-perspective]").select_option("tenant")
    with db.connect() as conn:
        assert not conn.execute("SELECT 1 FROM tasks").fetchone()
    with page.expect_response(browser_server + "/tasks?*") as response:
        create.click()
    assert response.value.status == 202
    task = response.value.json()
    assert (task["contract_type"], task["perspective"], task["product_stage"]) == ("lease", "tenant", "audit")
    with db.connect() as conn:
        assert conn.execute("SELECT id::text FROM tasks").fetchall() == [{"id": task["task_id"]}]
    page.close()


def test_four_decisions_replay_and_concurrent_confirmation(api, db, upload):
    task = upload()
    path = "/tasks/" + task["task_id"]
    fields = {
        "acceptance": {"action": "accept", "applicability_confirmed": True},
        "payment": {
            "action": "edit", "applicability_confirmed": True,
            "text": "甲方应在验收通过后七个工作日内支付尾款。",
        },
        "liability": {"action": "skip"},
        "ip": {"action": "issue"},
    }
    ids = {f["domain"]: f["id"] for f in task["findings"]}
    for index, (domain, change) in enumerate(fields.items(), 1):
        url = path + "/decisions/" + ids[domain]
        body = export_body(task, "save-" + domain) | change
        first = api.put(url, json=body)
        second = api.put(url, json=body)
        assert first.status_code == second.status_code == 200
        assert first.json() == second.json()
        task = api.get(path).json()
        assert first.json()["decision_version"] == task["decision_version"] == index
        assert len(task["decisions"]) == index
        decision = task["decisions"][ids[domain]]
        assert all(decision[k] == v for k, v in change.items())
    assert {i["finding_id"]: i["unresolved_reason"] for i in task["unresolved_items"]} == {
        ids["liability"]: "user_skipped", ids["ip"]: "issue",
    }
    confirmation = export_body(task, "confirm-once")
    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(lambda _: api.post(path + "/confirm", json=confirmation), range(2))
    assert a.status_code == b.status_code == 200 and a.json() == b.json()
    assert a.json()["decision_version"] == 4 and a.json()["revision_count"] == 2
    assert api.get(path).json()["decisions"] == task["decisions"]
    actions = [e["action"] for e in api.get(path + "/audit").json()]
    assert actions.count("decision_saved") == 4 and actions.count("review_confirmed") == 1
    with db.connect() as conn:
        assert conn.execute(
            "SELECT count(*) AS n FROM decisions WHERE task_id=%s", (task["task_id"],)
        ).fetchone()["n"] == 4


def test_upgrade_from_014_preserves_existing_task_and_resets_export(db, monkeypatch, tmp_path):
    # Restrict the real startup migrator to the last pre-workbench release.
    scripts = Path(storage.__file__).with_name("migrations")
    previous = tmp_path / "migrations"
    previous.mkdir()
    for script in scripts.glob("*.sql"):
        if script.name[:3] <= "014":
            copyfile(script, previous / script.name)
    with monkeypatch.context() as patch:
        patch.setattr(storage, "__file__", str(tmp_path / "db.py"))
        db.migrate()
    tid, version = uuid4(), uuid4()
    original = db.seal(tid, "source", sample())
    exported = db.seal(tid, "exported", b"previous export")
    with db.connect() as conn:
        assert conn.execute("SELECT max(name) AS last FROM migrations").fetchone()["last"].startswith("014_")
        conn.execute(
            """INSERT INTO tasks (id,owner,version,mode,status,step,expires_at,source,document,exported)
               VALUES (%s,'old-owner',%s,'rules','confirmed','confirmed',now()+interval '1 day',%s,%s,%s)""",
            (tid, version, original, db.seal(tid, "document", {}), exported),
        )
    db.migrate()
    db.migrate()
    with db.connect() as conn:
        names = conn.execute("SELECT name FROM migrations WHERE name BETWEEN '015' AND '017' ORDER BY name")
        assert [r["name"] for r in names] == ["015_comparison_exports.sql", "016_workspace_writes.sql"]
        row = conn.execute("SELECT * FROM tasks WHERE id=%s", (tid,)).fetchone()
        assert (row["version"], row["source"], row["exported"]) == (version, original, exported)
        conn.execute("INSERT INTO workspace_writes VALUES (%s,%s,%s)", (tid, b"key", b"request"))
        conn.execute(
            "INSERT INTO comparison_exports VALUES (%s,%s,1,%s,0,%s,'{}')", (tid, b"key", version, b"result")
        )
        for update in ("decision_version=decision_version+1", "version=gen_random_uuid()"):
            conn.execute("UPDATE tasks SET exported=%s WHERE id=%s", (exported, tid))
            result = conn.execute(f"UPDATE tasks SET {update} WHERE id=%s RETURNING exported", (tid,))
            assert result.fetchone()["exported"] is None
        conn.execute("DELETE FROM tasks WHERE id=%s", (tid,))
        assert not conn.execute("SELECT 1 FROM workspace_writes").fetchone()
        assert not conn.execute("SELECT 1 FROM comparison_exports").fetchone()
