"""Real HTTPS/Edge coverage for the three review panes and the decision contract."""

import os
from io import BytesIO
from pathlib import Path

from docx import Document
from test_export_contract import open_report, summary
from test_review import export_body, save_all
from test_web_flow import browser as browser
from test_web_flow import browser_server as browser_server
from test_web_flow import (
    contract_docx,
    import_contract,
    queue_contract,
    register,
    wait_route,
    workspace_state,
)


def test_manual_issue_is_persistent_and_excluded_from_revisions(api, upload):
    task = upload()
    path = save_all(api, task)
    item = task["findings"][0]
    body = export_body(task, "flag") | {"action": "issue"}
    url = path + "/decisions/" + item["id"]
    assert api.put(url, json=body | {"text": "不能夹带修改"}).status_code == 422
    response = api.put(url, json=body)
    assert response.status_code == 200
    assert api.put(url, json=body).json() == response.json()
    snapshot = api.get(path).json()
    assert snapshot["decisions"][item["id"]]["action"] == "issue"
    assert snapshot["unresolved_count"] == 1 and snapshot["can_confirm"]
    assert snapshot["unresolved_items"][0]["unresolved_reason"] == "issue"
    confirmation = api.post(path + "/confirm", json=export_body(snapshot, "lock")).json()
    assert confirmation["revision_count"] == len(task["findings"]) - 1
    doc = open_report(api.post(path + "/export", json=export_body(confirmation, "download")))
    assert summary(doc)[0][:3] == [item["anchor"], item["title"], "问题项"]
    assert "人工标记" in summary(doc)[0][3]


def long_contract():
    doc = Document()
    for line in (
        "软件开发委托合同",
        "甲方（委托方）  澄海科技有限公司",
        "乙方（开发方）  山屿数字技术有限公司",
        "第一条  项目内容",
        "甲方委托乙方开发企业采购管理系统，包含采购申请、供应商管理与数据分析模块。",
        "第二条  交付与验收",
        "2.1  乙方应按双方书面约定的里程碑交付项目成果。",
        "2.2  项目最终验收以甲方满意为准。甲方有权单方决定是否通过验收。",
        "第三条  合同价款与支付",
        "本合同总价款为人民币叁拾万元整。付款期限由甲方决定。",
        "第四条  知识产权",
        "软件著作权自交付时起归甲方。",
        "第五条  违约责任",
        "乙方对因履行本合同而产生的所有损失承担无限责任。",
        "第六条  其他约定",
    ):
        doc.add_paragraph(line)
    for index in range(1, 11):
        doc.add_paragraph(f"6.{index}  子系统 {index} 的独立验收以甲方满意为准。")
    doc.add_paragraph("项目编号 " + "LW" * 180)
    stream = BytesIO()
    doc.save(stream)
    return stream.getvalue()


def capture(page, name):
    if folder := os.getenv("LEXGUARD_REVIEW_CAPTURE"):
        page.locator("#notice").wait_for(state="hidden")
        page.mouse.move(1, 1)
        page.screenshot(path=Path(folder) / (name + ".png"), animations="disabled")


def open_workspace(browser, origin, data=None):
    context = browser.new_context(ignore_https_errors=True, viewport={"width": 1440, "height": 900})
    page = context.new_page()
    register(page, origin, "workspace@example.test", "林知远")
    import_contract(page, data or contract_docx(), "企业采购系统软件开发合同.docx")
    page.wait_for_load_state("networkidle")
    return page


def wait_version(page, number):
    page.wait_for_function(
        "v => document.querySelector('[data-decision-version]')?.dataset.decisionVersion === String(v)",
        arg=number,
        timeout=10000,
    )


def accept(page):
    page.locator("[data-checked]").check()
    page.locator("[data-save]").click()


def test_three_columns_desktop_and_narrow(browser, browser_server):
    page = open_workspace(browser, browser_server, long_contract())
    assert page.locator("[data-pane]").count() == 3
    assert page.locator("[data-risk]").count() >= 8
    for width, height in [(1440, 900), (1280, 720), (1024, 768)]:
        page.set_viewport_size({"width": width, "height": height})
        capture(page, f"workspace-{width}")
        assert page.locator(".focus-clause").evaluate(
            "el => el.getBoundingClientRect().bottom <= el.closest('.paper').getBoundingClientRect().bottom + 1"
        )
        size = page.evaluate("""() => {
          const root = document.documentElement;
          const panes = Array.from(document.querySelectorAll('[data-pane]'));
          return [root.scrollWidth, root.scrollHeight, panes.map(p => {
            const box = p.getBoundingClientRect();
            return [box.x, box.right, box.bottom, p.scrollWidth - p.clientWidth];
          })];
        }""")
        print("Viewport", width, height, size)
        assert size[:2] == [width, height]
        left, middle, right = size[2]
        assert 0 <= left[0] < left[1] <= middle[0] < middle[1] <= right[0] < right[1] <= width
        assert all(row[2] <= height and row[3] == 0 for row in size[2])
    for _ in range(6):
        before = workspace_state(page)["decision_version"]
        accept(page)
        wait_version(page, before + 1)
    for width, height in [(1440, 900), (1280, 720)]:
        page.set_viewport_size({"width": width, "height": height})
        for index in range(3):
            positions = page.evaluate("""i => {
              const scrollers = Array.from(document.querySelectorAll('[data-pane-scroll]'));
              scrollers.forEach(el => { el.scrollTop = 0; });
              scrollers[i].scrollTop = 88;
              return scrollers.map(el => [el.scrollTop, el.scrollWidth - el.clientWidth]);
            }""", index)
            assert len(positions) == 3
            assert all(dx == 0 and (y > 0) == (j == index) for j, (y, dx) in enumerate(positions))
    for width in [1023, 768, 390, 320]:
        page.set_viewport_size({"width": width, "height": 780})
        for name in ("source", "risks", "preview"):
            page.locator(f'[data-show-pane="{name}"]').click()
            assert page.locator("[data-pane]:visible").count() == 1
            assert page.locator(f'[data-pane="{name}"]').is_visible()
            assert page.evaluate("""() => document.documentElement.scrollWidth === innerWidth &&
              [...document.querySelectorAll('[data-pane], [data-pane-scroll]')]
                .every(p => p.scrollWidth <= p.clientWidth)""")
            if width == 390:
                capture(page, f"workspace-390-{name}")
    page.context.close()


def test_linked_selection_issue_filters_and_preview(browser, browser_server):
    page = open_workspace(browser, browser_server, long_contract())
    tid = workspace_state(page)["task_id"]
    risk = page.locator("[data-risk]").last
    fid = risk.get_attribute("data-risk")
    risk.click()
    assert page.locator(".focus-clause mark").is_visible()
    assert page.locator(".focus-clause [data-clause]").first.get_attribute("data-clause") == fid
    assert page.locator(".focus-clause").evaluate(
        "el => el.getBoundingClientRect().bottom <= el.closest('.paper').getBoundingClientRect().bottom + 1"
    )
    page.locator("[data-pending]").click()
    assert wait_route(page, "unresolved", tid)["selected_finding_id"] == fid
    page.locator("[data-pending]").click()
    assert wait_route(page, "review", tid)["selected_finding_id"] == fid
    other = page.locator("[data-clause]").first
    other_id = other.get_attribute("data-clause")
    assert other_id != fid
    other.click()
    assert page.locator("[data-risk][aria-pressed=true]").get_attribute("data-risk") == other_id
    page.locator("[data-clause-jump]").select_option(index=0)
    page.locator(f'[data-risk="{other_id}"]').click()
    page.locator("[data-issue]").evaluate("button => { button.click(); button.click(); }")
    wait_version(page, 1)
    assert workspace_state(page)["unresolved_count"] == 1
    page.locator(f'[data-risk="{other_id}"]').click()
    page.locator("[data-pending]").click()
    assert wait_route(page, "unresolved", tid)["selected_finding_id"] == other_id
    assert page.locator("[data-reason-filter]").count() == 4
    page.locator('[data-reason-filter="missing_law"]').click()
    assert not page.locator("[data-risk]").count()
    page.locator('[data-reason-filter="issue"]').click()
    assert page.locator("[data-risk]").count() == 1
    assert "问题项" in page.locator("[data-risk]").inner_text()
    assert workspace_state(page)["selected_finding_id"] == page.locator("[data-preview-focus]").get_attribute(
        "data-preview-focus"
    )
    accept(page)
    wait_version(page, 2)
    assert workspace_state(page)["unresolved_count"] == 0
    assert page.locator("[data-revision]").count() == 1
    page.locator("[data-revision]").click()
    assert wait_route(page, "review", tid)["selected_finding_id"] == other_id
    page.locator("[data-skip]").click()
    wait_version(page, 3)
    assert not page.locator("[data-revision]").count()
    page.locator('[data-reason-link="user_skipped"]').click()
    assert page.locator("[data-risk]").count() == 1
    page.reload()
    snap = wait_route(page, "review", tid)
    assert snap["decision_version"] == 3 and snap["unresolved_count"] == 1
    page.locator("[data-summary] summary").click()
    assert not page.locator("[data-summary]").evaluate("el => el.open")
    page.context.close()


def test_three_pane_conflict_refresh_and_edited_diff(browser, browser_server):
    page = open_workspace(browser, browser_server)
    tid = workspace_state(page)["task_id"]
    sibling = page.context.new_page()
    sibling.goto(page.url)
    wait_route(sibling, "review", tid)
    sibling.locator("[data-issue]").click()
    wait_version(sibling, 1)
    page.locator("[data-risk]").nth(2).click()
    page.locator("[data-edit]").click()
    page.locator("[data-text]").fill("将被丢弃的过期草稿")
    prompts = []
    page.on("dialog", lambda dialog: (prompts.append(dialog.message), dialog.accept()))
    with page.expect_response(lambda r: r.status == 409 and "/decisions/" in r.url):
        accept(page)
    wait_version(page, 1)
    assert len(prompts) == 1
    assert not page.locator("[data-text]").count()
    assert "将被丢弃" not in page.locator(".review-grid").inner_text()
    assert "问题项" in page.locator(".source-column").inner_text()
    assert "问题项" in page.locator(".risk-column").inner_text()
    assert "问题项" in page.locator(".preview-column").inner_text()
    page.locator("[data-risk]").filter(has_text="付款时间由甲方决定").first.click()
    page.locator("[data-edit]").click()
    edit = "甲方应在阶段验收完成并收到发票后十个工作日内支付该阶段款项。"
    page.locator("[data-text]").fill(edit)
    accept(page)
    wait_version(page, 2)
    assert edit in page.locator("[data-revision]").inner_text()
    page.locator("[data-revision]").click()
    assert edit in page.locator(".diff-add").inner_text()
    assert "第二条 付款期限由甲方决定。" in page.locator(".diff-remove").inner_text()
    capture(page, "workspace-edited")
    page.locator("[data-pending]").click()
    capture(page, "workspace-unresolved")
    page.context.close()


def test_document_gaps_and_failure_return_to_import(browser, browser_server, monkeypatch, db):
    from lexguard import workflow

    page = open_workspace(browser, browser_server, contract_docx("验收范围详见附件一。"))
    assert "附件一" in page.locator(".source-column").inner_text()
    page.locator("[data-pending]").click()
    page.locator('[data-reason-filter="missing_attachment"]').click()
    page.locator("[data-document-note]").filter(has_text="附件一").click()
    assert "附件一" in page.locator(".focus-clause").inner_text()
    page.locator("[data-home]").click()
    monkeypatch.setattr(workflow, "process_one", lambda db: False)
    queue_contract(page)
    page.locator(".task-state[role=status]").wait_for()
    with db.connect() as conn:
        conn.execute("UPDATE tasks SET status='failed',step='failed' WHERE status='queued'")
    page.locator("[data-reimport]").click(timeout=15000)
    page.locator("[data-import-file]").wait_for()
    assert wait_route(page, "import")["task_id"] is None
    assert not page.locator("[data-pane]").count()
    page.context.close()


def test_related_source_and_missing_law(browser, browser_server, monkeypatch):
    from lexguard import laws

    page = open_workspace(browser, browser_server, contract_docx("第一条 验收以甲方满意为准。"))
    snapshot = workspace_state(page)
    finding = next(f for f in snapshot["findings"] if f["related_clause_ids"])
    related = finding["related_clause_ids"][0]
    page.locator("[data-clause-jump]").select_option(related)
    assert workspace_state(page)["selected_clause_id"] == related
    assert page.locator(".focus-clause").get_attribute("data-source-id") == related
    assert page.locator("[data-risk][aria-pressed=true]").get_attribute("data-risk") == finding["id"]
    page.locator("[data-edit]").click()
    page.locator("[data-text]").fill("临时修订，仅用于检查定位")
    page.locator(".diff-remove [data-related]").click()
    assert workspace_state(page)["selected_clause_id"] == finding["clause_id"]
    assert page.locator("[data-text]").input_value() == "临时修订，仅用于检查定位"
    page.once("dialog", lambda d: d.accept())
    monkeypatch.setattr(laws, "verify", lambda *args: False)
    page.locator("[data-reload]").click()
    page.locator('[data-reason-link="missing_law"]').click()
    assert page.locator("[data-risk]").count() == len(snapshot["findings"])
    assert not page.locator("[data-save]").count()
    assert "0 / 4 项有可核验引文" in page.locator("[data-summary]").inner_text()
    page.context.close()
