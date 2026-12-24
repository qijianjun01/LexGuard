"""Browser checks for the real HTTPS web review flows."""

from __future__ import annotations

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
    with page.expect_download(timeout=30_000) as result:
        page.locator(f'[data-collaboration-action="{action}"]').click()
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
    first = export_bytes(page)
    second = export_bytes(page)
    assert first == second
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
    assert "附件一" in missing_report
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
    picker.set_input_files({"name": "normal.docx", "buffer": contract_docx(), "mimeType": MIME})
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
