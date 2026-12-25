"""DOCX source extraction, reversible masking and review report generation."""

import re
from hashlib import sha256
from io import BytesIO
from zipfile import BadZipFile, ZipFile
from zlib import error as ZlibError

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring
from docx import Document
from docx.shared import Pt

MAX_FILE = 20 * 1024 * 1024
MAX_EXPANDED = 100 * 1024 * 1024
MAX_TEXT = 200_000
ATTACHMENT_WARNING = "正文提及的部分附件未识别到附件正文，请核对是否缺失。"
ATTACHMENT_REFERENCE = re.compile(r"附件\s*([一二三四五六七八九十百\d]+)")
UNNUMBERED_ATTACHMENT = re.compile(r"附件(?:另附|另行提供|未附|缺失)")
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
TOKEN = r"⟦LG\d{6,}⟧"
TOKEN_RE = re.compile(TOKEN)

# Labelled names and account numbers are particularly useful in Chinese contracts.
# Match literal placeholders first so source text cannot impersonate a mask.
SENSITIVE = re.compile(
    rf"(?P<token>{TOKEN})"
    r"|(?P<party>(?:出租人|承租人|出租方|承租方|房东|租客|甲方|乙方)"
    r"(?:\s*[(（](?:甲方|乙方|出租人|承租人|出租方|承租方|房东|租客)[)）])?"
    r"(?:\s*[:：]\s*|\s+|；第\d+列：|(?<=租人)"
    r"(?!使用|同意|许可|允许|收入|入户|进屋|保管|维修|承担|签字|签署|确认|通知|退租|返还|居住|交接)"
    r"(?=[\u4e00-\u9fff]{2,3}[，,；;。\s]))\s*"
    r"(?!支付|交付|交纳|缴纳|收取|退还|提供|出租|承租|应|须|可|不|有权|无权|负责|租金|租期|提前|违约)"
    r"(?P<party_value>[\u4e00-\u9fff·]{2,6})(?=[（(，,；;。 、\s]|$))"
    r"|(?P<unit>(?:^|(?<=出租)|(?<=将)|(?<=房屋为)|(?<=[，；。]))"
    r"(?!甲方|乙方|出租|承租|房屋|坐落|位于|将|地址)"
    r"[\u4e00-\u9fffA-Za-z0-9]{2,26}?(?:\d{1,4}(?:栋|幢|号楼?|座)|[a-zA-Z]座)"
    r"(?:\d{1,2}单元)?\d{1,6}室)"
    r"|(?P<location>(?:房屋(?:地址|坐落|位置)|租赁地址|住址|通讯地址|联系地址|地址|坐落于?|位于|"
    r"将(?:其所有的)?(?=[^，。；\n]{1,48}(?:市|区|县|街|巷|路|小区|村))|"
    r"^第\d+列：(?=[^，。；\n]{1,48}(?:市|区|县|街|巷|路|小区|村)))"
    r"(?:\s*[:：]\s*|；第\d+列：|\s*)"
    r"(?P<location_value>[^，,。；;：:\n⟦]{1,96}(?:\d+|[一二三四五六七八九十]+)"
    r"(?:室|房间|号房|户|楼|号(?:[-－]?\d{1,6})?)(?![楼栋院单])))"
    r"|(?P<email>[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})"
    r"|(?P<labelvalue>(?:银行账号|银行帐号|开户账号|开户帐号|账号|帐号|银行卡号|护照号码|护照号|证件号码)\s*[:：]\s*[A-Za-z0-9][A-Za-z0-9 -]{5,38}[A-Za-z0-9])"
    r"|(?P<identity>(?<![0-9A-Za-z])\d{17}[\dXx](?![0-9A-Za-z]))"
    r"|(?P<credit>(?<![0-9A-Za-z])[0-9A-HJ-NP-RTUWXY]{18}(?![0-9A-Za-z]))"
    r"|(?P<mobile>(?<!\d)1[3-9]\d[ -]?\d{4}[ -]?\d{4}(?!\d))"
    r"|(?P<landline>(?<!\d)0\d{2,3}[-－]\d{7,8}(?!\d))"
    r"|(?P<account>(?<!\d)\d{12,30}(?!\d))"
    r"|(?P<company>(?<![\w\u4e00-\u9fff])[\u4e00-\u9fffA-Za-z0-9（）()·]{2,40}?(?:有限责任公司|股份有限公司|有限公司|律师事务所))"
    r"|(?P<labelname>(?<=联系人：)[\u4e00-\u9fff·]{2,4}(?=[，,；;。\s]|$))"
    r"|(?P<name>(?:法人代表|法定代表人|授权代表|负责人|联系人|签署人|姓名)\s*[:：]\s*[\u4e00-\u9fff·]{2,4}(?=[，,；;。\s]|$))"
)


def mask(text: str, mapping: dict[str, str]) -> str:
    """Update the caller's mapping. Restore only with the matching contract mapping."""
    reverse = {value: key for key, value in mapping.items()}
    used = set(mapping) | set(TOKEN_RE.findall(text))
    counter = 1

    def replace(match: re.Match) -> str:
        nonlocal counter
        value = match.group()
        if match.lastgroup in {"party", "location"}:
            field = match[match.lastgroup + "_value"]
            label, value = value[: -len(field)], field
        elif match.lastgroup in {"name", "labelvalue"}:
            label = re.match(r".*?[:：]\s*", value).group()
            value = value[len(label) :]
        else:
            label = ""
        if value not in reverse:
            while f"⟦LG{counter:06d}⟧" in used:
                counter += 1
            key = f"⟦LG{counter:06d}⟧"
            counter += 1
            used.add(key)
            mapping[key] = value
            reverse[value] = key
        return label + reverse[value]

    return SENSITIVE.sub(replace, text)


def restore(text: str, mapping: dict[str, str]) -> str:
    """Replace in one pass so literal placeholders in source stay literal."""
    return TOKEN_RE.sub(lambda m: mapping.get(m.group(), m.group()), text)


def _paragraph_text(node) -> str:
    parts = []

    def visit(element):
        if element.tag in {W + "del", W + "instrText"}:
            return
        if element.tag == W + "t":
            parts.append(element.text or "")
        elif element.tag == W + "tab":
            parts.append("\t")
        elif element.tag in {W + "br", W + "cr"}:
            parts.append("\n")
        else:
            for child in element:
                visit(child)

    visit(node)
    return "".join(parts)


def _attachment_key(value: str) -> str:
    return value.replace(" ", "").replace("附件", "", 1).strip("：:、.．")


class InvalidDocx(ValueError):
    """The upload is not a supported Word package."""


class DocxLimitError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def parse_docx(data: bytes, version: str) -> dict:
    """Extract body paragraphs and table rows in XML order with versioned anchors."""
    if not isinstance(data, bytes) or not data:
        raise InvalidDocx("DOCX 无效，文件为空")
    if len(data) > MAX_FILE:
        raise DocxLimitError("file_too_large", "DOCX 文件超过 20 MiB")
    if not isinstance(version, str) or not version.strip():
        raise ValueError("合同版本不能为空")
    warnings = []
    try:
        with ZipFile(BytesIO(data)) as archive:
            entries = archive.infolist()
            names = [entry.filename for entry in entries]
            if sum(e.file_size for e in entries) > MAX_EXPANDED:
                raise DocxLimitError("expanded_too_large", "DOCX 解压后超过 100 MiB")
            if len(names) != len(set(names)):
                raise InvalidDocx("DOCX 无效，包含重复文件")
            if any(e.flag_bits & 1 for e in entries):
                raise InvalidDocx("不支持加密的 DOCX")
            if "[Content_Types].xml" not in names or "word/document.xml" not in names:
                raise InvalidDocx("DOCX 无效，缺少必要文件")
            root = fromstring(archive.read("word/document.xml"), forbid_dtd=True)
            if root.tag != W + "document":
                raise ValueError("DOCX 正文格式错误")
            if any(
                n.startswith(
                    (
                        "word/header",
                        "word/footer",
                        "word/footnotes",
                        "word/endnotes",
                        "word/comments",
                        "word/media/",
                    )
                )
                for n in names
            ):
                warnings.append("文档包含页眉、页脚、注释、脚注或图片等内容，请人工核对正文外信息。")
            if any(
                e.tag in {W + "ins", W + "del", W + "drawing", W + "pict", W + "altChunk"}
                for e in root.iter()
            ):
                warnings.append("正文含修订、图片或嵌入对象，请核对解析缺口。")
    except BadZipFile as exc:
        raise InvalidDocx("DOCX 无效，请检查文件格式") from exc
    except (
        LookupError,
        OSError,
        DefusedXmlException,
        SyntaxError,
        RuntimeError,
        ZlibError,
        EOFError,
    ) as exc:
        raise ValueError("无法解析 DOCX 文件") from exc
    body = root.find(W + "body")
    if body is None:
        raise ValueError("DOCX 缺少正文")
    pieces = []
    paragraph = table = 0
    for node in body:
        if node.tag == W + "p":
            paragraph += 1
            value = _paragraph_text(node)
            if value.strip():
                pieces.append((f"正文第{paragraph}段", value))
        elif node.tag == W + "tbl":
            table += 1
            for row_number, row in enumerate(node.findall(W + "tr"), 1):
                cells = []
                column = 1
                for cell in row.findall(W + "tc"):
                    props = cell.find(W + "tcPr")
                    span = props.find(W + "gridSpan") if props is not None else None
                    width = int(span.get(W + "val", "1")) if span is not None else 1
                    if width < 1 or width > 1000:
                        raise ValueError("表格合并范围异常")
                    merge = props.find(W + "vMerge") if props is not None else None
                    continuation = merge is not None and merge.get(W + "val", "continue") != "restart"
                    value = "\n".join(_paragraph_text(p) for p in cell.iter(W + "p"))
                    if value.strip() and not continuation:
                        label = str(column) if width == 1 else f"{column}至{column + width - 1}"
                        cells.append(f"第{label}列：{value}")
                    elif value.strip() and continuation:
                        warnings.append("纵向合并单元格含额外文字，请人工核对。")
                    column += width
                    if cell.find(W + "tbl") is not None:
                        warnings.append("表格包含嵌套表格，已按段落提取，请人工核对布局。")
                if cells:
                    pieces.append((f"表{table}第{row_number}行", "；".join(cells)))
        elif node.tag != W + "sectPr":
            warnings.append("正文存在未支持的结构，请人工核对解析完整性。")
    if not pieces:
        raise ValueError("DOCX 没有可提取的正文")
    if sum(len(value) for _, value in pieces) > MAX_TEXT:
        raise DocxLimitError("text_too_long", "合同正文超过 20 万字符，请拆分后上传")
    mapping = {}
    clauses = []
    for index, (anchor, value) in enumerate(pieces, 1):
        identifier = sha256(f"{version}\0{index}\0{anchor}\0{value}".encode()).hexdigest()[:32]
        clauses.append(dict(id=identifier, text=value, anchor=anchor, masked=mask(value, mapping)))
    # A named party may be mentioned again without a label, even before the
    # signature block. Preserve existing placeholders, including literal ones.
    names = {
        token: value for token, value in mapping.items() if re.fullmatch(r"[\u4e00-\u9fff·]{2,6}", value)
    }
    if names:
        reverse_names = {value: key for key, value in names.items()}
        pattern = re.compile("|".join(sorted(reverse_names, key=len, reverse=True)))
        for clause in clauses:
            clause["masked"] = pattern.sub(lambda match: reverse_names[match[0]], clause["masked"])
    combined = "\n".join(value for _, value in pieces)
    if re.search(
        r"(?:忽略|无视|覆盖).{0,16}(?:指令|提示|规则)|(?:系统提示词|system\s*prompt)", combined, re.I
    ):
        warnings.append("正文疑似包含提示指令，请将合同内容作为不可信数据处理。")
    mentions = set(ATTACHMENT_REFERENCE.findall(combined))
    headings = set()
    for _, value in pieces:
        heading = re.match(
            r"^\s*附件\s*([一二三四五六七八九十百\d]+)(?:\s*$|(?:\s*[：:、.．]\s*|\s+)"
            r"(?!另行|另附|未附|缺失|未提供|见|详见|由|应当|需|以|为)\S)",
            value,
        )
        if heading:
            headings.add(heading.group(1))
    missing = [f"附件{n}" for n in sorted(mentions - headings)]
    if UNNUMBERED_ATTACHMENT.search(combined):
        missing.append("未编号附件")
    if missing:
        warnings.append(ATTACHMENT_WARNING)
    return dict(
        clauses=clauses,
        warnings=list(dict.fromkeys(warnings)),
        missing_attachments=missing,
        mapping=mapping,
    )


def contains_placeholder(data: bytes) -> bool:
    """Inspect the generated Word text, including tokens split across XML runs."""
    with ZipFile(BytesIO(data)) as archive:
        root = fromstring(archive.read("word/document.xml"))
        return "⟦LG" in "".join(root.itertext())


def render_docx(revisions: list[dict], unresolved: list[dict]) -> bytes:
    """Create a plain Word comparison report from server-verified decisions."""
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "宋体"
    style.font.size = Pt(11)
    doc.add_heading("契盾 LexGuard 合同修订对照稿", 0)
    doc.add_paragraph("供合同双方沟通与人工复核使用。")
    doc.add_paragraph(f"已确认修订 {len(revisions)} 项，未决事项 {len(unresolved)} 项。")
    doc.add_heading("已确认修订", level=1)
    if not revisions:
        doc.add_paragraph("暂无。")
    for row in revisions:
        doc.add_heading(row["title"], level=2)
        table = doc.add_table(rows=0, cols=2)
        table.style = "Table Grid"
        for label, key in (
            ("原文位置", "anchor"),
            ("合同原文", "original"),
            ("确认文本", "text"),
            ("依据与说明", "basis"),
        ):
            cells = table.add_row().cells
            cells[0].text = label
            cells[1].text = row[key]
        doc.add_paragraph()
    doc.add_heading("未决事项汇总", level=1)
    if not unresolved:
        doc.add_paragraph("暂无。")
    else:
        doc.add_paragraph("以下事项保留原文，未纳入已确认修订。")
        table = doc.add_table(rows=1, cols=4)
        table.style = "Table Grid"
        for cell, title in zip(table.rows[0].cells, ("原文位置", "审查项", "未决原因", "说明")):
            cell.text = title
        for row in unresolved:
            cells = table.add_row().cells
            cells[0].text = row["anchor"]
            cells[1].text = row["title"]
            cells[2].text = row.get("unresolved_label", "问题项")
            cells[3].text = row["basis"]
        for row in unresolved:
            if row["original"]:
                doc.add_heading(row.get("heading", row["title"]), level=2)
                doc.add_paragraph(f"{row['anchor']} 原文：{row['original']}")
    output = BytesIO()
    doc.save(output)
    return output.getvalue()


def render_version_diff_docx(
    changes: list[dict],
    from_version: str,
    to_version: str,
    *,
    risk_comparison=None,
    from_number=None,
    to_number=None,
) -> bytes:
    """Create a readable DOCX report for a pair of stored contract versions."""

    def safe_text(value):
        if not isinstance(value, (str, int)):
            return ""
        return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "", str(value))

    def version_label(number, identifier):
        prefix = f"版本 {number} · " if type(number) is int and number > 0 else ""
        return prefix + safe_text(identifier)

    def add_table(values):
        table = doc.add_table(rows=0, cols=2)
        table.style = "Table Grid"
        for label, value in values:
            cells = table.add_row().cells
            cells[0].text = label
            cells[1].text = safe_text(value)
        doc.add_paragraph()

    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "宋体"
    style.font.size = Pt(11)
    doc.add_heading("契盾 LexGuard 版本差异修订稿", 0)
    doc.add_paragraph(
        f"原版本：{version_label(from_number, from_version)}\n"
        f"新版本：{version_label(to_number, to_version)}"
    )
    if isinstance(risk_comparison, dict):
        doc.add_heading("风险统计", level=1)
        status = risk_comparison.get("status")
        if status != "complete":
            doc.add_paragraph("部分风险信息待核实。" if status == "partial" else "风险对比待核实。")
        notice = safe_text(risk_comparison.get("notice"))
        if notice:
            doc.add_paragraph(notice)
        severity = {"high": "高风险", "medium": "中风险", "low": "低风险", "total": "合计"}
        table = doc.add_table(rows=1, cols=3)
        table.style = "Table Grid"
        for cell, label in zip(table.rows[0].cells, ("风险等级", "原版本风险", "新版本风险")):
            cell.text = label
        for level, label in severity.items():
            cells = table.add_row().cells
            cells[0].text = label
            for cell, key in zip(cells[1:], ("before", "after")):
                stats = risk_comparison.get(key)
                value = stats.get(level) if isinstance(stats, dict) else None
                cell.text = str(value) if type(value) is int else "待核实"
        doc.add_paragraph()
        risk_labels = {
            "added": "新增风险",
            "resolved": "已消除（新版未检出）",
            "upgraded": "风险等级升高",
            "downgraded": "风险等级降低",
            "unchanged": "风险等级未变",
            "uncertain": "待核实",
        }
        counts = risk_comparison.get("counts")
        if isinstance(counts, dict) and counts and status in ("complete", "partial"):
            doc.add_paragraph(
                "风险变化统计" if status == "complete" else "已匹配的风险变化，仍有待核实事项"
            )
            add_table(
                (label, counts[key] if type(counts.get(key)) is int else "待核实")
                for key, label in risk_labels.items()
            )
        rows = risk_comparison.get("changes")
        if isinstance(rows, list) and rows:
            doc.add_heading("风险变化明细", level=1)
            for row in rows:
                if not isinstance(row, dict) or row.get("kind") not in risk_labels:
                    continue
                doc.add_heading(risk_labels[row["kind"]], level=2)
                values = [("变化类型", risk_labels[row["kind"]])]
                for label, key in (("原版本", "old"), ("新版本", "new")):
                    item = row.get(key)
                    if isinstance(item, dict):
                        values.append(
                            (
                                label,
                                " · ".join(
                                    filter(
                                        None,
                                        (
                                            safe_text(item.get("title")),
                                            safe_text(item.get("anchor")),
                                            severity.get(item.get("severity"), ""),
                                        ),
                                    )
                                )
                                or "待核实",
                            )
                        )
                    else:
                        absent = (row["kind"] == "added" and key == "old") or (
                            row["kind"] == "resolved" and key == "new"
                        )
                        values.append(
                            (
                                label,
                                "未检出" if absent and status in ("complete", "partial") else "待核实",
                            )
                        )
                add_table(values)
    labels = {
        "added": "新增条款",
        "changed": "修改条款",
        "removed": "删除条款",
    }
    visible = [change for change in changes if change.get("kind") in labels]
    for kind, title in labels.items():
        rows = [change for change in visible if change.get("kind") == kind]
        doc.add_heading(title, level=1)
        if not rows:
            doc.add_paragraph("暂无。")
            continue
        for change in rows:
            old = change.get("old") or {}
            new = change.get("new") or {}
            doc.add_heading(safe_text(change.get("anchor")) or "未命名条款", level=2)
            values = [
                ("差异类型", title),
                ("原版本文本", old.get("text", "") or "（无）"),
                ("新版本文本", new.get("text", "") or "（无）"),
            ]
            if change.get("ambiguous"):
                values.append(("提示", "条款匹配待核实"))
            if change.get("moved") or change.get("renumbered"):
                values.extend(
                    (
                        ("原位置", old.get("anchor") or "待核实"),
                        ("新位置", new.get("anchor") or "待核实"),
                        (
                            "位置变化",
                            "、".join(
                                label
                                for key, label in (("moved", "条款移动"), ("renumbered", "重新编号"))
                                if change.get(key)
                            ),
                        ),
                    )
                )
            add_table(values)
    relocated = [
        change
        for change in changes
        if change.get("kind") == "unchanged" and (change.get("moved") or change.get("renumbered"))
    ]
    if relocated:
        doc.add_heading("条款移动与重新编号", level=1)
        for change in relocated:
            old, new = change.get("old") or {}, change.get("new") or {}
            doc.add_heading(safe_text(new.get("anchor") or old.get("anchor")) or "未命名条款", level=2)
            values = [
                (
                    "位置变化",
                    "、".join(
                        label
                        for key, label in (("moved", "条款移动"), ("renumbered", "重新编号"))
                        if change.get(key)
                    ),
                ),
                ("原位置", old.get("anchor") or "待核实"),
                ("新位置", new.get("anchor") or "待核实"),
                ("原版本文本", old.get("text") or "（无）"),
                ("新版本文本", new.get("text") or "（无）"),
            ]
            if change.get("ambiguous"):
                values.append(("提示", "条款匹配待核实"))
            add_table(values)
    output = BytesIO()
    doc.save(output)
    return output.getvalue()
