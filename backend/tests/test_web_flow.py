"""Browser checks for the real HTTPS web review flows."""

from __future__ import annotations

import json
import socket
import threading
import time
from io import BytesIO
from pathlib import Path

import pytest
from docx import Document

from lexguard.api import create_app

ROOT = Path(__file__).resolve().parents[2]
CERT = ROOT / ".local" / "cert.pem"
KEY = ROOT / ".local" / "key.pem"
PASSWORD = "local-test-password-27!"
MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def contract_docx(extra: str = "") -> bytes:
    document = Document()
    for text in (
        "软件开发委托合同（合成浏览器样本）",
        "第一条 验收以甲方满意为准。",
        "第二条 付款期限由甲方决定。",
        "第三条 乙方承担无限责任。",
        "第四条 软件著作权自交付时起归甲方。",
        extra,
    ):
        if text:
            document.add_paragraph(text)
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


@pytest.fixture
def browser_server(db):
    """Run this test's own database schema behind a temporary local HTTPS port."""
    uvicorn = pytest.importorskip("uvicorn")
    if not CERT.is_file() or not KEY.is_file():
        pytest.skip("本机 .local HTTPS 开发证书不可用")

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as reserve:
        reserve.bind(("127.0.0.1", 0))
        port = reserve.getsockname()[1]

    app = create_app(db, worker=True)
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="error",
        access_log=False,
        ssl_certfile=str(CERT),
        ssl_keyfile=str(KEY),
        timeout_graceful_shutdown=5,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name="lexguard-web-test-server", daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started and thread.is_alive() and time.monotonic() < deadline:
        time.sleep(0.05)
    if not server.started:
        server.should_exit = True
        thread.join(timeout=6)
        pytest.fail("本机 HTTPS 测试服务没有启动")

    try:
        yield f"https://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=8)
        if thread.is_alive():
            server.force_exit = True
            thread.join(timeout=3)
        assert not thread.is_alive(), "HTTPS 测试服务未正常关闭"


@pytest.fixture
def browser():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as runtime:
        instance = runtime.chromium.launch(channel="msedge", headless=True)
        try:
            yield instance
        finally:
            instance.close()


def register(page, origin: str, email: str, nickname: str):
    page.goto(origin, wait_until="networkidle")
    page.get_by_role("button", name="注册").click()
    page.locator('[name="nickname"]').fill(nickname)
    page.locator('[name="email"]').fill(email)
    page.get_by_role("button", name="获取验证码").click()
    page.get_by_text("本机调试验证码已填入", exact=False).wait_for()
    assert page.locator('[name="code"]').input_value().isdigit()
    page.locator('[name="password"]').fill(PASSWORD)
    page.locator(".login-submit").click()
    page.locator("[data-import]").first.wait_for()


def login(page, email: str):
    page.locator("[data-logout]").click()
    page.locator(".login-form").wait_for()
    page.locator('[data-mode="login"]').click()
    page.locator('[name="email"]').fill(email)
    page.locator('[name="password"]').fill(PASSWORD)
    page.locator(".login-submit").click()
    page.locator("[data-team]").wait_for()


def test_web_refresh_two_tabs_and_logout(browser, browser_server, db):
    context = browser.new_context(ignore_https_errors=True)
    page = context.new_page()
    register(page, browser_server, "two-tabs@example.test", "多标签页")
    import_contract(page, contract_docx(), "刷新样本.docx")
    page.locator("[data-skip]").click()
    page.locator("[data-processed]").filter(has_text="1 / 4").wait_for()
    saved = workspace_state(page)
    before = next(c for c in context.cookies() if c["name"] == "lexguard_refresh")
    with page.expect_response(browser_server + "/auth/refresh") as renewed:
        page.reload()
    assert renewed.value.status == 200
    page.locator("[data-processed]").filter(has_text="1 / 4").wait_for(timeout=10000)
    restored = wait_route(page, saved["resume_target"], saved["task_id"])
    for field in ("contract_version", "version", "decision_version", "decisions"):
        assert restored[field] == saved[field]
    after = next(c for c in context.cookies() if c["name"] == "lexguard_refresh")
    assert before["httpOnly"] and after["httpOnly"] and before["value"] != after["value"]
    second = context.new_page()
    second.goto(browser_server)
    second.locator("[data-open]").first.wait_for(timeout=10000)
    for tab in (page, second):
        assert not tab.evaluate("document.cookie.includes('lexguard_refresh')")
        assert tab.evaluate("localStorage.length + sessionStorage.length") == 0
    with db.connect() as conn:
        conn.execute("UPDATE user_sessions SET access_until=now()")
    # Start overlapping requests in both pages without serializing their promises.
    for tab in (page, second):
        tab.evaluate("""() => {
          window.check = import('/web/shared.js').then(({api}) =>
            Promise.all([api('/auth/me'), api('/tasks')]).then(([user]) => user.email));
        }""")
    for tab in (page, second):
        assert tab.evaluate("window.check") == "two-tabs@example.test"
    page.locator("[data-logout]").click()
    for tab in (page, second):
        tab.locator(".login-form").wait_for(timeout=8000)
    second.reload()
    second.locator(".login-form").wait_for(timeout=8000)
    assert not any(c["name"] == "lexguard_refresh" for c in context.cookies())
    context.close()


def queue_contract(page):
    page.locator("[data-import]").first.click()
    page.locator("[data-import-file]").set_input_files(
        {"name": "进度.docx", "mimeType": MIME, "buffer": contract_docx()}
    )
    page.locator("[data-import-consent]").check()
    page.locator("[data-import-detect]").click()
    page.locator("[data-import-create]").click()


def test_web_stale_terminal_event_cannot_restart_polling(browser, browser_server, monkeypatch, db):
    from lexguard import workflow

    monkeypatch.setattr(workflow, "process_one", lambda db: False)
    page = browser.new_page(ignore_https_errors=True)
    register(page, browser_server, "stale-event@example.test", "延迟事件")
    events = []

    def old_completion(route):
        events.append(route.request.url)
        if len(events) > 1:
            return route.abort("connectionreset")
        payload = {
            "event": "completed", "status": "review", "product_stage": "review", "resume_target": "review",
            "task_id": events[0].split("/")[-2], "version": "00000000-0000-0000-0000-000000000000",
            "contract_version": 1, "decision_version": 0, "step": "review",
        }
        route.fulfill(content_type="text/event-stream", body=f"event: completed\r\ndata: {json.dumps(payload)}\r\n\r\n")

    page.route("**/events", old_completion)
    queue_contract(page)
    page.locator(".task-state[role=alert]").wait_for(timeout=12000)
    assert len(events) == 1
    with db.connect() as conn:
        conn.execute("UPDATE tasks SET status='failed',step='failed'")
    page.locator("[data-reload]").click()
    page.locator("[data-reimport]").wait_for(timeout=10000)
    assert len(events) == 1
    page.close()


def test_web_stream_reconnect_fallback_and_cleanup(browser, browser_server, monkeypatch, db):
    from lexguard import workflow

    process = workflow.process_one
    monkeypatch.setattr(workflow, "process_one", lambda db: False)
    page = browser.new_page(ignore_https_errors=True)
    register(page, browser_server, "stream@example.test", "进度测试")
    events = []
    requests = []

    def fail_stream(route):
        events.append(route.request)
        route.abort("connectionreset")

    page.on("request", lambda request: requests.append(request.url))
    page.route("**/events", fail_stream)
    queue_contract(page)
    page.locator(".task-state[role=alert]").wait_for(timeout=12000)
    assert len(events) == 3
    url = events[0].url.removesuffix("/events")
    assert requests.index(url) < requests.index(events[0].url) and requests.count(url) >= 2
    assert all(r.headers.get("authorization", "").startswith("Bearer ") for r in events)
    assert all("?" not in r.url for r in events)
    page.unroute("**/events", fail_stream)
    with page.expect_response(url + "/events", timeout=10000):
        page.locator("[data-reload]").click()
    with page.expect_event("requestfailed", predicate=lambda r: r.url == url + "/events", timeout=8000):
        page.locator("[data-home]").click()
    with page.expect_response(url + "/events", timeout=10000):
        page.locator("[data-open]").first.click()
    # An already open stream must end when the access token expires. Its next
    # handshake must refresh credentials and resume without reloading the page.
    with page.expect_response(
        lambda r: r.url == url + "/events" and r.status == 200, timeout=12000
    ), page.expect_response(
        lambda r: r.url == browser_server + "/auth/refresh" and r.status == 200, timeout=10000
    ):
        with db.connect() as conn:
            conn.execute("UPDATE user_sessions SET access_until=now()")
    monkeypatch.setattr(workflow, "process_one", process)
    page.locator("[data-processed]").wait_for(timeout=20000)
    assert requests.count(url) == 5
    count = requests.count(url + "/events")
    page.reload()
    page.locator("[data-processed]").wait_for(timeout=10000)
    assert requests.count(url + "/events") == count
    page.close()


def import_contract(page, body: bytes, filename: str):
    page.locator("[data-import]").first.click()
    page.locator("[data-import-file]").set_input_files(
        {"name": filename, "mimeType": MIME, "buffer": body}
    )
    page.locator("[data-import-consent]").check()
    page.locator("[data-import-detect]").click()
    page.locator('[data-import-view="confirm"] [data-import-create]').wait_for()
    page.locator('[data-import-view="confirm"] [data-import-create]').click()
    page.locator(".paper").wait_for(timeout=60_000)
    page.locator("[data-processed]").wait_for(timeout=60_000)
    assert page.locator(".paper").inner_text()


def apply_decisions(page, edit_payment: bool, skip_first: bool, *, expected_count: int = 4):
    completed = 0
    targets = []
    if edit_payment:
        targets.append(("付款时间由甲方决定", "edit"))
    risks = page.locator("[data-risk]")
    risk_count = risks.count()
    assert risk_count == expected_count
    for index in range(risk_count):
        label = risks.nth(index).inner_text()
        decision = next(
            (kind for title, kind in targets if title in label),
            "skip" if skip_first and index == 0 else "accept",
        )
        risks.nth(index).click()
        if decision == "edit":
            page.locator("[data-edit]").click()
            text = page.locator("[data-text]")
            text.fill("甲方应在阶段验收完成并收到发票后十个工作日内支付该阶段款项。")
            page.locator("[data-checked]").check()
            page.locator("[data-save]").click()
        elif decision == "skip" or not page.locator("[data-checked]").count():
            page.locator("[data-skip]").click()
        else:
            page.locator("[data-checked]").check()
            page.locator("[data-save]").click()
        completed += 1
        page.wait_for_function(
            "expected => document.querySelector('[data-processed]')?.textContent.includes(`${expected} / 4`)",
            arg=completed,
            timeout=20_000,
        )
        assert not page.locator("[data-checked]:checked").count(), "保存后应清除旧核验勾选"


def export_bytes(page, *, action: str = "export") -> bytes:
    page.locator(f'[data-collaboration-action="{action}"]').click()
    with page.expect_download(timeout=30_000) as result:
        page.locator("[data-confirm-export]").click(timeout=5000)
    return result.value.path().read_bytes()


def document_text(data: bytes) -> str:
    document = Document(BytesIO(data))
    lines = [paragraph.text for paragraph in document.paragraphs]
    lines.extend(cell.text for table in document.tables for row in table.rows for cell in row.cells)
    return "\n".join(lines)


def test_web_personal_review_exports_idempotent_reports_with_pending_items(browser, browser_server):
    page = browser.new_page(ignore_https_errors=True, accept_downloads=True)
    register(page, browser_server, "solo@example.test", "网页复核人")

    import_contract(page, contract_docx(), "标准复核样本.docx")
    apply_decisions(page, edit_payment=True, skip_first=True)
    assert "4 / 4" in page.locator("[data-processed]").inner_text()
    page.locator('[data-collaboration-action="confirm"]').click()
    page.locator('[data-collaboration-action="confirm-task"]').click()
    page.locator('[data-collaboration-action="export"]').wait_for()
    exports = []
    page.on("request", lambda r: exports.append(r.post_data_json) if r.url.endswith("/export") else None)
    page.locator('[data-collaboration-action="export"]').click()
    page.locator("dialog").filter(has_text="人工跳过").wait_for(timeout=5000)
    page.locator("[data-cancel-export]").click()
    assert not exports
    first = export_bytes(page)
    second = export_bytes(page)
    assert first == second
    assert len(exports) == 2 and exports[0]["idempotency_key"] != exports[1]["idempotency_key"]
    assert exports[0] | {"idempotency_key": exports[1]["idempotency_key"]} == exports[1]
    assert set(exports[0]) == {"task_id", "version", "contract_version", "decision_version", "idempotency_key"}
    report = document_text(first)
    assert "甲方应在阶段验收完成并收到发票后十个工作日内支付该阶段款项。" in report
    assert "跳过" in report and "未决事项" in report

    page.locator("[data-home]").click()
    import_contract(page, contract_docx("验收范围详见附件一。"), "缺附件复核样本.docx")
    assert "附件一" in page.locator(".review-page").inner_text()
    apply_decisions(page, edit_payment=False, skip_first=True)
    page.locator('[data-collaboration-action="confirm"]').click()
    pending = page.locator("[data-pending]").inner_text().split()[-1]
    assert f"未决事项 {pending} 项" in page.locator("dialog").inner_text()
    page.locator('[data-collaboration-action="confirm-task"]').click()
    page.locator('[data-collaboration-action="export"]').wait_for()
    missing_report = document_text(export_bytes(page))
    assert "附件一" in missing_report and "缺附件" in missing_report
    assert f"未决事项 {pending} 项" in missing_report
    page.close()


def test_web_export_without_pending_refreshes_snapshot_on_conflict(browser, browser_server):
    page = browser.new_page(ignore_https_errors=True, accept_downloads=True)
    register(page, browser_server, "export-retry@example.test", "导出复核人")
    import_contract(page, contract_docx(), "导出版本冲突.docx")
    apply_decisions(page, edit_payment=False, skip_first=False)
    page.locator('[data-collaboration-action="confirm"]').click()
    page.locator('[data-collaboration-action="confirm-task"]').click()
    download = page.locator('[data-collaboration-action="export"]')
    download.wait_for()
    conflicts = []
    page.once("dialog", lambda dialog: (conflicts.append(dialog.message), dialog.accept()))
    page.route("**/export", lambda r: r.fulfill(status=409, json={"detail": "合同版本变化"}), times=1)
    task_url = browser_server + "/tasks/" + page.evaluate("history.state.taskId")
    with page.expect_response(task_url), page.expect_response(task_url + "/collaboration"):
        download.click()
    assert len(conflicts) == 1 and "合同版本变化" in conflicts[0]
    with page.expect_download(timeout=15000) as result:
        download.click()
    data = result.value.path().read_bytes()
    assert "已确认修订 4 项，未决事项 0 项" in document_text(data)
    page.close()


def test_import_file_scope_and_unknown_submission_outcome(browser, browser_server):
    page = browser.new_page(ignore_https_errors=True)
    register(page, browser_server, "import@example.test", "导入人")
    page.locator("[data-import]").first.click()
    picker = page.locator("[data-import-file]")
    consent = page.locator("[data-import-consent]")
    detect = page.locator("[data-import-detect]")
    for name, data in (("empty.docx", b""), ("wrong.doc", b"data")):
        picker.set_input_files({"name": name, "buffer": data, "mimeType": MIME})
        consent.check()
        assert detect.is_disabled()
    picker.set_input_files({"name": "broken.docx", "buffer": b"invalid", "mimeType": MIME})
    assert not consent.is_checked()
    consent.check()
    detect.click()
    page.locator(".im-error:visible").filter(has_text="DOCX 无效").wait_for(timeout=10000)
    empty = BytesIO()
    Document().save(empty)
    picker.set_input_files({"name": "blank.docx", "buffer": empty.getvalue(), "mimeType": MIME})
    consent.check()
    detect.click()
    page.locator(".im-error:visible").filter(has_text="解析失败").wait_for(timeout=10000)
    assert wait_route(page, "import")["status"] == "parse_failed"
    picker.set_input_files({"name": "normal.docx", "buffer": contract_docx(), "mimeType": MIME})
    assert "status" not in workspace_state(page)
    assert not consent.is_checked()
    consent.check()
    detect.click()
    create = page.locator("[data-import-create]")
    create.wait_for()
    assert page.locator("[data-import-type]").is_disabled()
    page.route("**/tasks?*", lambda route: route.abort("connectionreset"))
    create.click()
    page.locator(".im-error:visible").filter(has_text="上传结果尚未确认").wait_for(timeout=3000)
    assert create.is_disabled()
    page.close()


def test_web_reloads_after_disconnect_and_stale_decision(browser, browser_server):
    page = browser.new_page(ignore_https_errors=True)
    register(page, browser_server, "recover@example.test", "恢复测试")
    import_contract(page, contract_docx("<img src=x onerror=alert(1)>"), "异常恢复.docx")
    assert not page.locator(".paper img").count()
    assert "<img src=x" in page.locator(".paper").inner_text()
    page.locator("[data-edit]").click()
    page.locator("[data-text]").fill("甲方应当基于可复测的验收清单完成验收。")
    page.locator("[data-checked]").check()
    page.locator("[data-text]").fill("甲方应基于验收清单完成验收。")
    assert page.locator("[data-save]").is_disabled()
    page.once("dialog", lambda prompt: prompt.dismiss())
    page.locator("[data-risk]").nth(1).click()
    assert "验收清单" in page.locator("[data-text]").input_value()
    page.once("dialog", lambda prompt: prompt.accept())
    page.locator("[data-edit]").click()
    route = "**/decisions/*"
    page.route(route, lambda req: req.abort("connectionreset"), times=1)
    page.locator("[data-skip]").click()
    page.locator(".task-state[role=alert]").wait_for()
    assert not page.locator("[data-save], [data-skip]").count()
    page.locator("[data-reload]").click()
    page.locator("[data-processed]").wait_for()
    assert page.locator("[data-processed]").inner_text() == "0 / 4"
    page.route(route, lambda req: req.fulfill(status=409, json={"detail": "决策版本已变更"}), times=1)
    page.locator("[data-checked]").check()
    page.locator("[data-save]").click()
    page.locator("#notice").filter(has_text="决策版本已变更").wait_for()
    assert page.locator("[data-save]").is_disabled()
    assert page.locator("[data-processed]").inner_text() == "0 / 4"
    page.locator("[data-skip]").click()
    page.locator("[data-processed]").filter(has_text="1 / 4").wait_for()
    page.locator("[data-home]").click()
    page.locator("[data-open]").first.click()
    page.locator("[data-processed]").filter(has_text="1 / 4").wait_for()
    page.close()


def workspace_state(page):
    return page.evaluate("async () => (await import('/web/shared.js')).State")


def wait_route(page, stage, tid=None):
    fragment = f"#{stage}" + (f"/{tid}" if tid else "")
    page.evaluate("async () => { window.testStore = await import('/web/shared.js'); }")
    page.wait_for_function(
        """hash => {
          const {State} = window.testStore;
          return location.hash === hash && State.route === hash.slice(1).split('/')[0] &&
            (!hash.includes('/') || State.version !== null);
        }""",
        arg=fragment,
        timeout=10000,
    )
    snapshot = workspace_state(page)
    assert snapshot["route"] == stage and snapshot["task_id"] == tid
    return snapshot


def test_web_routes_resume_and_reset_between_tasks(browser, browser_server):
    page = browser.new_page(ignore_https_errors=True)
    register(page, browser_server, "history@example.test", "路由测试")
    wait_route(page, "home")
    page.locator("[data-import]").first.click()
    wait_route(page, "import")
    page.reload()
    page.locator("[data-import-file]").wait_for()
    page.keyboard.press("Escape")
    wait_route(page, "home")
    import_contract(page, contract_docx("合同唯一标记甲"), "甲.docx")
    first = page.evaluate("history.state.taskId")
    snap = wait_route(page, "review", first)
    assert snap["collaboration"]["version"] == snap["version"]
    assert snap["contract_version"] == 1 and not snap["exported"]
    page.locator("[data-pending]").click()
    wait_route(page, "unresolved", first)
    page.go_back()
    wait_route(page, "review", first)
    page.go_forward()
    wait_route(page, "unresolved", first)
    page.reload()
    page.locator("[data-processed]").wait_for()
    wait_route(page, "review", first)
    page.evaluate("location.hash = 'export/' + history.state.taskId")
    wait_route(page, "review", first)
    assert not page.locator('[data-collaboration-action="export"]').count()
    apply_decisions(page, edit_payment=False, skip_first=True)
    page.locator("[data-home]").click()
    home = wait_route(page, "home")
    assert home["version"] is None and home["unresolved_items"] == [] and "findings" not in home
    page.locator("[data-tab=todo]").click()
    page.locator("[data-open]").first.click()
    pending = wait_route(page, "unresolved", first)
    assert pending["resume_target"] == "unresolved" and pending["unresolved_count"] == 1
    assert pending["is_unresolved"] and pending["unresolved_reason"] == "user_skipped"
    assert pending["unresolved_label"] == "人工跳过" and pending["decision_version"] == 4
    page.locator('[data-collaboration-action="confirm"]').click()
    wait_route(page, "confirm", first)
    page.locator('[data-collaboration-action="cancel"]').click()
    wait_route(page, "unresolved", first)
    page.locator("[data-pending]").click()
    wait_route(page, "review", first)
    page.reload()
    wait_route(page, "unresolved", first)
    page.locator("[data-pending]").click()
    page.locator("[data-edit]").click()
    page.locator("[data-text]").fill("不应带入下一份合同的草稿")
    page.once("dialog", lambda d: d.accept())
    page.locator("[data-home]").click()
    import_contract(page, contract_docx("合同唯一标记乙"), "乙.docx")
    second = page.evaluate("history.state.taskId")
    assert second != first
    current = wait_route(page, "review", second)
    assert current["decision_version"] == 0 and not current["unresolved_items"]
    assert "合同唯一标记甲" not in str(current) and "合同唯一标记乙" in str(current)
    assert not page.locator("[data-text]").count()
    page.locator("[data-logout]").click()
    page.locator(".login-form").wait_for()
    assert workspace_state(page)["task_id"] is None and second not in page.url
    page.close()


def test_web_route_guards_audit_and_failed_import(browser, browser_server, db, monkeypatch):
    from lexguard import workflow

    monkeypatch.setattr(workflow, "process_one", lambda db: False)
    page = browser.new_page(ignore_https_errors=True)
    register(page, browser_server, "guard@example.test", "审查保护")
    queue_contract(page)
    page.locator(".task-state[role=status]").wait_for()
    tid = page.evaluate("history.state.taskId")
    wait_route(page, "audit", tid)
    for stage in ("confirm", "export", "review", "unresolved"):
        page.evaluate("stage => location.hash = stage + '/' + history.state.taskId", stage)
        wait_route(page, "audit", tid)
        assert not page.locator("[data-collaboration-action], [data-risk]").count()
    with db.connect() as conn:
        conn.execute("UPDATE tasks SET status='failed',step='failed'")
    page.locator("[data-reimport]").wait_for(timeout=12000)
    assert wait_route(page, "import", tid)["resume_target"] == "import"
    page.reload()
    page.locator("[data-reimport]").wait_for()
    retry = []
    page.on("request", lambda r: retry.append(r.post_data_json) if r.url.endswith("/retry") else None)
    page.locator("[data-retry]").click()
    assert wait_route(page, "audit", tid)["decision_version"] == 1
    assert len(retry) == 1 and retry[0]["task_id"] == tid and retry[0]["decision_version"] == 0
    assert retry[0]["idempotency_key"] and retry[0]["contract_version"] == 1
    with db.connect() as conn:
        conn.execute("UPDATE tasks SET status='failed',step='failed'")
    page.locator("[data-reimport]").wait_for(timeout=12000)
    page.locator("[data-reimport]").click()
    wait_route(page, "import")
    page.locator("[data-import-file]").wait_for()
    assert "clauses" not in workspace_state(page)
    page.close()


def test_web_intent_keys_double_click_and_conflict_recovery(browser, browser_server):
    page = browser.new_page(ignore_https_errors=True)
    register(page, browser_server, "write@example.test", "并发测试")
    import_contract(page, contract_docx(), "写入.docx")
    tid = page.evaluate("history.state.taskId")
    path = browser_server + "/tasks/" + tid
    bodies, dialogs = [], []
    page.on("request", lambda r: bodies.append(r.post_data_json) if "/decisions/" in r.url else None)
    page.on("dialog", lambda d: (dialogs.append(d.message), d.accept()))
    page.route("**/decisions/*", lambda route: route.abort("connectionreset"), times=1)
    page.locator("[data-skip]").evaluate("button => {button.click(); button.click()}")
    page.locator(".task-state[role=alert]").wait_for()
    assert len(bodies) == 1 and bodies[0]["idempotency_key"]
    page.locator("[data-reload]").click()
    page.locator("[data-skip]").click()
    page.locator("[data-processed]").filter(has_text="1 / 4").wait_for()
    assert len(bodies) == 2 and bodies[0] == bodies[1]
    page.route("**/decisions/*", lambda route: route.fulfill(status=409, json={"detail": "版本冲突"}), times=1)
    with page.expect_response(path), page.expect_response(path + "/collaboration"):
        page.locator("[data-skip]").click()
    page.locator("#notice").filter(has_text="版本冲突").wait_for()
    assert len(dialogs) == 1 and "版本冲突" in dialogs[0]
    assert bodies[2]["decision_version"] == 1 and bodies[2]["idempotency_key"] != bodies[1]["idempotency_key"]
    snap = workspace_state(page)
    assert snap["decision_version"] == snap["collaboration"]["decision_version"] == 1
    assert snap["unresolved_count"] == len(snap["unresolved_items"]) == 1
    assert bodies[2]["task_id"] == tid and bodies[2]["version"] == snap["version"]
    assert bodies[2]["contract_version"] == snap["contract_version"]
    page.locator("[data-skip]").click()
    page.locator("[data-processed]").filter(has_text="2 / 4").wait_for()
    assert bodies[3]["idempotency_key"] != bodies[2]["idempotency_key"]
    page.close()


def test_web_confirm_conflict_and_export_refresh(browser, browser_server):
    page = browser.new_page(ignore_https_errors=True, accept_downloads=True)
    register(page, browser_server, "confirm@example.test", "确认重试")
    import_contract(page, contract_docx(), "确认与导出.docx")
    tid = page.evaluate("history.state.taskId")
    path = browser_server + "/tasks/" + tid
    apply_decisions(page, edit_payment=False, skip_first=False)
    assert wait_route(page, "review", tid)["resume_target"] == "confirm"
    page.reload()
    snap = wait_route(page, "confirm", tid)
    assert snap["can_confirm"] and not snap["exported"]
    requests, dialogs = [], []
    page.on("dialog", lambda d: (dialogs.append(d.message), d.accept()))
    page.on("request", lambda r: requests.append(r.post_data_json) if r.url.endswith("/confirm") else None)
    page.route("**/confirm", lambda r: r.fulfill(status=409, json={"detail": "确认冲突"}), times=1)
    submit = page.locator('[data-collaboration-action="confirm-task"]')
    with page.expect_response(path), page.expect_response(path + "/collaboration"):
        submit.evaluate("b => { b.click(); b.click(); }")
    submit.wait_for()
    assert len(dialogs) == 1 and "确认冲突" in dialogs[0] and len(requests) == 1
    assert wait_route(page, "confirm", tid)["collaboration"]["decision_version"] == 4
    submit.click()
    exported = wait_route(page, "export", tid)
    assert not exported["exported"] and not exported["can_confirm"]
    assert len(requests) == 2 and requests[0]["idempotency_key"] != requests[1]["idempotency_key"]
    for field in ("task_id", "version", "contract_version", "decision_version"):
        assert requests[0][field] == requests[1][field] == snap[field]
    with page.expect_download(), page.expect_response(path), page.expect_response(path + "/collaboration"):
        page.locator('[data-collaboration-action="export"]').click()
    page.wait_for_function("() => window.testStore.State.exported")
    page.locator("[data-pending]").click()
    wait_route(page, "unresolved", tid)
    page.reload()
    assert wait_route(page, "export", tid)["exported"]
    assert not page.locator("[data-save], [data-skip]").count()
    page.close()


def test_web_late_write_and_dirty_back_navigation(browser, browser_server):
    page = browser.new_page(ignore_https_errors=True)
    register(page, browser_server, "delayed@example.test", "迟到请求")
    import_contract(page, contract_docx("合同甲"), "合同甲.docx")
    first = page.evaluate("history.state.taskId")
    page.locator("[data-edit]").click()
    page.locator("[data-text]").fill("临时修改")
    prompts = []
    page.on("dialog", lambda d: (prompts.append(d.message), d.accept()))
    page.go_back()
    wait_route(page, "home")
    assert len(prompts) == 1
    import_contract(page, contract_docx("合同乙"), "合同乙.docx")
    second = page.evaluate("history.state.taskId")
    assert second != first
    # Hold a completed server response even after the browser signal is aborted.
    page.evaluate("""() => {
      const fetch = window.fetch;
      window.fetch = async (url, options) => {
        const response = await fetch(url, options);
        if (String(url).includes('/decisions/')) {
          window.oldSignal = options.signal;
          const saved = await response.json();
          await new Promise(resolve => { window.releaseWrite = resolve; });
          return Response.json(saved);
        }
        return response;
      };
    }""")
    page.locator("[data-skip]").click()
    page.wait_for_function("() => Boolean(window.releaseWrite)")
    page.evaluate("tid => location.hash = 'review/' + tid", first)
    wait_route(page, "review", first)
    assert page.evaluate("window.oldSignal.aborted")
    page.evaluate("window.releaseWrite()")
    page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => resolve()))")
    current = workspace_state(page)
    assert current["task_id"] == first and current["decision_version"] == 0
    assert "合同乙" not in str(current) and "合同甲" in str(current)
    assert page.locator("[data-processed]").inner_text() == "0 / 4"
    assert not page.locator("[data-text]").count()
    page.close()


def test_web_concurrent_tabs_recover_real_conflict(browser, browser_server):
    context = browser.new_context(ignore_https_errors=True)
    first = context.new_page()
    register(first, browser_server, "tab-conflict@example.test", "并发复核")
    import_contract(first, contract_docx(), "多窗口复核.docx")
    tid = first.evaluate("history.state.taskId")
    second = context.new_page()
    second.goto(first.url)
    wait_route(second, "review", tid)
    second.locator("[data-risk]").nth(2).click()
    second.locator("[data-edit]").click()
    second.locator("[data-text]").fill("另一窗口已失效的修改")
    second.locator("[data-checked]").check()
    first.locator("[data-skip]").click()
    first.locator("[data-processed]").filter(has_text="1 / 4").wait_for()
    prompts = []
    second.on("dialog", lambda d: (prompts.append(d.message), d.accept()))
    second.evaluate("""() => {
      window.changes = [];
      addEventListener('lexguard:state', ({detail}) => {
        window.changes.push([detail.version, detail.decision_version, detail.collaboration?.decision_version]);
      });
    }""")
    with second.expect_response(lambda r: "/decisions/" in r.url and r.status == 409):
        second.locator("[data-save]").click()
    second.locator("[data-processed]").filter(has_text="1 / 4").wait_for()
    assert len(prompts) == 1 and "版本" in prompts[0]
    fresh = wait_route(second, "review", tid)
    assert fresh["decisions"] == workspace_state(first)["decisions"]
    assert second.evaluate("window.changes") == [[None, None, None], [fresh["version"], 1, 1]]
    assert not second.locator("[data-text], [data-checked]:checked").count()
    assert fresh["unresolved_count"] == 1
    second.locator("[data-pending]").click()
    assert wait_route(second, "unresolved", tid)["unresolved_label"] == "人工跳过"
    assert second.locator("[data-risk]").count() == 1
    context.close()
