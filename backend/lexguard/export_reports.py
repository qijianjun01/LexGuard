"""Create standalone risk reports and obligation lists without model calls."""

from __future__ import annotations

import re
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor

_LEVEL = {"high": "高风险", "medium": "中风险", "low": "低风险"}
_TYPE = {"legal": "法律风险", "commercial": "商业风险", "optimization": "一般优化建议"}
_DOMAIN = {
    "acceptance": "验收",
    "payment": "回款",
    "liability": "违约责任",
    "ip": "知识产权",
    "rent": "租金",
    "deposit": "押金",
    "lease_liability": "租赁违约",
    "housing": "房屋",
    "privacy": "隐私",
    "lease_term": "租期",
}
_STATUS = {
    "unconfirmed": "待确认",
    "confirmed": "日期已确认",
    "completed": "已完成",
    "dismissed": "已忽略",
    "overdue": "已逾期",
}
_ACTION = {"accept": "已采纳", "edit": "已编辑", "skip": "已跳过", "issue": "问题项"}
MAX_CALENDAR_ROWS = 100000


def _text(value, limit=12000):
    """Return bounded XML-safe text and never interpret user text as markup."""
    if value is None:
        return "—"
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "", str(value))
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    return text.strip() or "—"


def _risk_count(findings, level):
    return sum(1 for finding in findings if finding.get("severity") == level)


def _style_doc(doc):
    section = doc.sections[0]
    section.top_margin = Inches(0.65)
    section.bottom_margin = Inches(0.65)
    section.left_margin = Inches(0.7)
    section.right_margin = Inches(0.7)
    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal.font.size = Pt(9)
    normal.font.color.rgb = RGBColor(29, 53, 53)
    for name in ("Title", "Heading 1", "Heading 2"):
        doc.styles[name].font.name = "Microsoft YaHei"
    doc.styles["Title"].font.color.rgb = RGBColor(0, 92, 83)
    doc.styles["Heading 1"].font.color.rgb = RGBColor(0, 92, 83)
    doc.styles["Heading 2"].font.color.rgb = RGBColor(43, 91, 81)


def _table(doc, headers, rows):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Light Shading Accent 1"
    for cell, value in zip(table.rows[0].cells, headers, strict=True):
        cell.text = _text(value, 512)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        for run in cell.paragraphs[0].runs:
            run.bold = True
            run.font.color.rgb = RGBColor(255, 255, 255)
    for values in rows:
        cells = table.add_row().cells
        for cell, value in zip(cells, values, strict=True):
            cell.text = _text(value)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP
    return table


def _stable_docx(data):
    """Normalize generated Word package metadata and entry timestamps for replay."""
    source = BytesIO(data)
    output = BytesIO()
    with ZipFile(source) as original, ZipFile(output, "w", ZIP_DEFLATED, compresslevel=6) as stable:
        for name in sorted(original.namelist()):
            entry = ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            entry.compress_type = ZIP_DEFLATED
            entry.external_attr = 0o600 << 16
            content = original.read(name)
            if name == "docProps/core.xml":
                content = re.sub(
                    rb"(<dcterms:(?:created|modified)[^>]*>)[^<]*(</dcterms:(?:created|modified)>)",
                    rb"\g<1>2000-01-01T00:00:00Z\g<2>",
                    content,
                )
            stable.writestr(entry, content)
    return output.getvalue()


def risk_docx(task: dict) -> bytes:
    """Build a self-contained review report from already authorized API details."""
    task = dict(task or {})
    findings = [x for x in task.get("findings", []) if isinstance(x, dict)]
    decisions = task.get("decisions") if isinstance(task.get("decisions"), dict) else {}
    clauses = {c["id"]: c.get("text") for c in task.get("clauses", [])}
    doc = Document()
    _style_doc(doc)
    heading = doc.add_heading("契盾 LexGuard 合同风险审查报告", 0)
    heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph("基于当前合同版本保存的审查结果生成。").alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_heading("一、合同信息", level=1)
    _table(
        doc,
        ("项目", "内容"),
        [
            ("合同名称", task.get("title") or f"合同 {str(task.get('id', ''))[:8].upper()}"),
            ("合同编号", task.get("id", "")),
            (
                "合同类型",
                {"software": "软件开发", "lease": "房屋租赁"}.get(
                    task.get("contract_type"), task.get("contract_type")
                ),
            ),
            (
                "审查身份",
                {"developer": "开发方", "tenant": "承租方", "landlord": "出租方"}.get(
                    task.get("perspective"), task.get("perspective")
                ),
            ),
            ("版本", task.get("version_number") or task.get("version") or "—"),
            ("合同创建时间", task.get("created_at") or "—"),
        ],
    )

    doc.add_heading("二、风险统计", level=1)
    status = task.get("status")
    metric_errors = task["metrics"].get("errors") if isinstance(task.get("metrics"), dict) else None
    complete = status in {"review", "confirmed"} and metric_errors == []
    status_label = {
        "review": "待复核",
        "confirmed": "已确认",
        "processing": "审查中",
        "failed": "审查失败",
    }.get(status, status)
    unresolved = {}
    for finding in findings:
        decision = decisions.get(finding.get("id"), {})
        reasons = list(finding.get("issues") or [])
        if decision.get("issue") and decision["action"] != "skip":
            reasons.append(decision["issue"])
        if reasons or not finding.get("verified"):
            unresolved[finding["id"]] = "，".join(dict.fromkeys(reasons)) or "条目尚未核实"
    counts = [("高风险", "high"), ("中风险", "medium"), ("低风险", "low")]
    _table(
        doc,
        ("统计项", "数量"),
        [(label, _risk_count(findings, key) if complete else "待核实") for label, key in counts]
        + [
            ("风险项目总数", len(findings) if complete else "待核实"),
            ("已发现的待核实项", len(unresolved)),
            ("审查状态", status_label),
        ],
    )
    if not complete:
        doc.add_paragraph("审查结果不完整，以上数量不代表已排除未发现的风险。", style="Caption")

    doc.add_heading("三、风险与处理记录", level=1)
    if not findings:
        doc.add_paragraph("没有可展示的风险条目。审查结果不完整时，此状态不代表没有风险。")
    for index, finding in enumerate(findings, 1):
        level = _LEVEL.get(finding.get("severity"), "风险等级待核实")
        kind = _TYPE.get(finding.get("risk_type"), "风险类型待核实")
        decision = decisions.get(finding.get("id"), {})
        doc.add_heading(f"{index}. {level} · {kind} · {_text(finding.get('title'), 512)}", level=2)
        _table(
            doc,
            ("项目", "内容"),
            [
                ("领域", _DOMAIN.get(finding.get("domain"), finding.get("domain"))),
                ("原文位置", finding.get("anchor")),
                ("原文条款", clauses.get(finding.get("clause_id"))),
                ("风险说明", finding.get("message")),
                ("原文证据", finding.get("evidence")),
                ("原因分析", finding.get("reason")),
                (
                    "建议文本",
                    decision.get("text")
                    if decision.get("action") == "edit"
                    else finding.get("suggestion"),
                ),
                ("复核决定", _ACTION.get(decision.get("action"), "待复核")),
                (
                    "核实状态",
                    "待核实" if finding["id"] in unresolved else "已核验",
                ),
                (
                    "待核实原因",
                    unresolved.get(finding["id"]),
                ),
            ],
        )
        citation = finding.get("citation")
        doc.add_paragraph("法律依据")
        if isinstance(citation, dict):
            _table(
                doc,
                ("项目", "内容"),
                [
                    ("法律文件", citation.get("law")),
                    ("条款", citation.get("article")),
                    (
                        "版本与生效日期",
                        f"{citation.get('version', '—')}；{citation.get('effective', '—')}",
                    ),
                    ("引文", citation.get("quote")),
                    ("适用条件", citation.get("applicability")),
                    ("来源", citation.get("url")),
                ],
            )
        else:
            doc.add_paragraph("未提供经核验的法源引文。")

    standards = [x for x in task.get("team_standards", []) if isinstance(x, dict)]
    doc.add_heading("四、团队商业标准", level=1)
    if standards:
        _table(
            doc,
            ("标准", "版本", "标准正文", "参考提示", "对应条款"),
            [
                (
                    x.get("title"),
                    x.get("version"),
                    x.get("body"),
                    x.get("notice") or "—",
                    ", ".join(a.get("anchor", "") for a in x.get("anchors", []) if isinstance(a, dict)),
                )
                for x in standards
            ],
        )
        doc.add_paragraph("团队标准用于商业讨论，不能代替法律适用性判断。")
    else:
        doc.add_paragraph("当前任务没有可展示的团队标准。")

    pending = (
        list(task.get("warnings", []) or [])
        + list(task.get("missing_attachments", []) or [])
        + list(metric_errors or [])
    )
    pending += [
        f"{x.get('title', '风险条目')}，{unresolved[x['id']]}" for x in findings if x["id"] in unresolved
    ]
    doc.add_heading("五、附件与待核实事项", level=1)
    if pending:
        for item in dict.fromkeys(str(x) for x in pending if x):
            doc.add_paragraph(_text(item), style="List Bullet")
    else:
        doc.add_paragraph("当前没有记录的待核实事项。")

    doc.add_heading("六、人工复核与决定", level=1)
    _table(
        doc,
        ("项目", "内容"),
        [
            ("合同状态", status_label),
            ("决定记录", f"{len(decisions)} 项"),
        ],
    )
    doc.add_heading("审查范围与使用说明", level=1)
    doc.add_paragraph(
        "本报告仅供合同风险提示，根据已保存的审查结果和人工决定整理，不构成律师法律意见。风险提示不等同于认定违法或无效。合同原文、条款位置、法源版本及适用性均应由使用者结合完整合同和实际情况复核。未核实条目不应直接用于签署或替换合同。"
    )
    output = BytesIO()
    doc.save(output)
    return _stable_docx(output.getvalue())


def _calendar_rows(items):
    if not isinstance(items, list) or len(items) > MAX_CALENDAR_ROWS:
        raise ValueError("履约清单数据无效或超过导出上限")
    result = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("履约清单项目格式无效")
        title = item.get("task_title") or "独立事项"
        if item.get("version_status") == "historical":
            title += f"（历史版本 {str(item.get('version') or '')[:8]}）"
        result.append(
            (
                _text(title, 512),
                _text(item.get("title")),
                _DOMAIN.get(item.get("domain"), _text(item.get("domain"), 128)),
                _text(item.get("due_date")),
                _text(item.get("amount"), 512),
                _text(item.get("actual_date")),
                _text(item.get("actual_amount"), 512),
                _STATUS.get(item.get("status"), "状态待确认"),
            )
        )
    return result


def _calendar_docx(items, title):
    doc = Document()
    _style_doc(doc)
    section = doc.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = section.page_height, section.page_width
    heading = doc.add_heading(_text(title, 512), 0)
    heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph("履约事项的日期和状态应根据合同文本及实际履行情况人工核对。")
    _table(
        doc,
        ("合同", "履约事项", "领域", "计划日期", "计划金额", "实际日期", "实际金额", "状态"),
        _calendar_rows(items),
    )
    doc.add_paragraph(f"共 {_text(len(items), 32)} 项。工作日及节假日安排需人工核实。")
    output = BytesIO()
    doc.save(output)
    return _stable_docx(output.getvalue())


def _column_name(number):
    result = ""
    while number:
        number, remainder = divmod(number - 1, 26)
        result = chr(65 + remainder) + result
    return result


def _xlsx_string(value):
    # Excel cells allow at most 32,767 UTF-16 code units.
    cleaned = _text(value, 32000)
    return cleaned[:32000]


def _calendar_xlsx(items, title):
    headers = ("合同", "履约事项", "领域", "计划日期", "计划金额", "实际日期", "实际金额", "状态")
    rows = [headers, *_calendar_rows(items)]
    xml_rows = []
    for row_number, row in enumerate(rows, 1):
        cells = []
        for column_number, value in enumerate(row, 1):
            style = 1 if row_number == 1 else 0
            address = f"{_column_name(column_number)}{row_number}"
            cells.append(
                f'<c r="{address}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{_escape_xml(_xlsx_string(value))}</t></is></c>'
            )
        xml_rows.append(f'<row r="{row_number}">{"".join(cells)}</row>')
    sheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<dimension ref="A1:H{len(rows)}"/><sheetViews><sheetView workbookViewId="0"/></sheetViews>'
        '<sheetFormatPr defaultRowHeight="20"/><cols>'
        '<col min="1" max="1" width="28" customWidth="1"/>'
        '<col min="2" max="2" width="30" customWidth="1"/>'
        '<col min="3" max="3" width="16" customWidth="1"/>'
        '<col min="4" max="8" width="20" customWidth="1"/>'
        "</cols><sheetData>" + "".join(xml_rows) + "</sheetData>"
        '<autoFilter ref="A1:H' + str(len(rows)) + '"/></worksheet>'
    )
    styles = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="2"><font><sz val="11"/><name val="Microsoft YaHei"/></font>'
        '<font><b/><color rgb="FFFFFFFF"/><sz val="11"/><name val="Microsoft YaHei"/></font></fonts>'
        '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FF006A60"/><bgColor indexed="64"/></patternFill></fill></fills>'
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>'
        '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf></cellXfs>'
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>'
    )
    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="履约事项" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
        "</Types>"
    )
    package_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
        "</Relationships>"
    )
    workbook_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        "</Relationships>"
    )
    core = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        f"<dc:title>{_escape_xml(_text(title, 512))}</dc:title><dc:creator>LexGuard</dc:creator>"
        '<dcterms:created xsi:type="dcterms:W3CDTF">2000-01-01T00:00:00Z</dcterms:created>'
        "</cp:coreProperties>"
    )
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        for name, data in {
            "[Content_Types].xml": content_types,
            "_rels/.rels": package_rels,
            "docProps/core.xml": core,
            "xl/workbook.xml": workbook,
            "xl/_rels/workbook.xml.rels": workbook_rels,
            "xl/styles.xml": styles,
            "xl/worksheets/sheet1.xml": sheet,
        }.items():
            info = ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            archive.writestr(info, data.encode("utf-8"))
    return _stable_docx(output.getvalue())


def _escape_xml(value):
    return (
        _text(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def calendar_export(items: list[dict], format: str, *, title: str) -> bytes:
    """Render an authorized, bounded obligation list as DOCX or XLSX."""
    if format == "docx":
        return _calendar_docx(items, title)
    if format == "xlsx":
        return _calendar_xlsx(items, title)
    raise ValueError("导出格式必须为 docx 或 xlsx")
