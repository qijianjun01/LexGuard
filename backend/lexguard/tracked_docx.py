"""Conservative OOXML tracked changes applied to an original DOCX copy."""

from __future__ import annotations

import re
import stat
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from lxml import etree

from . import documents

W = documents.W
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_MAIN = "word/document.xml"
_NS = {"w": W[1:-1]}
_SAFE_RUN_CHILDREN = {W + "rPr", W + "t"}
_SAFE_PARA_CHILDREN = {W + "pPr", W + "r"}
_REVISION_TAGS = {
    W + name
    for name in (
        "ins",
        "del",
        "moveFrom",
        "moveTo",
        "cellIns",
        "cellDel",
        "numberingChange",
        "rPrChange",
        "pPrChange",
        "tblPrChange",
        "trPrChange",
        "tcPrChange",
        "sectPrChange",
        "tblGridChange",
        "customXmlInsRangeStart",
        "customXmlInsRangeEnd",
        "customXmlDelRangeStart",
        "customXmlDelRangeEnd",
    )
}
_DOCX_MAIN_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"


def _plain(paragraph) -> str:
    return documents._paragraph_text(paragraph)


def _simple_paragraph(paragraph) -> bool:
    children = list(paragraph)
    if any(child.tag not in _SAFE_PARA_CHILDREN for child in children):
        return False
    runs = [child for child in children if child.tag == W + "r"]
    return all(
        all(part.tag in _SAFE_RUN_CHILDREN for part in run) and bool(run.findall(W + "t"))
        for run in runs
    )


def _run_fragment(source, value, text_tag=W + "t"):
    if not value:
        return None
    run = etree.Element(W + "r")
    rpr = source.find(W + "rPr")
    if rpr is not None:
        run.append(etree.fromstring(etree.tostring(rpr)))
    text = etree.SubElement(run, text_tag)
    text.text = value
    text.set(XML_SPACE, "preserve")
    return run


def _evidence_span(original, evidence):
    if not isinstance(original, str) or not isinstance(evidence, str) or not evidence:
        return None
    start = original.find(evidence)
    if start < 0 or original.find(evidence, start + 1) >= 0:
        return None
    return start, start + len(evidence)


def _would_remove_number(original, span, replacement):
    match = re.match(
        r"^\s*(第[一二三四五六七八九十百零〇两\d]+条(?:之[一二三四五六七八九十百零〇两\d]+)?)(?=\s|[、.．:：。！？]|$)",
        original,
    )
    if not match:
        return False
    prefix_end = match.end(1)
    start, end = span
    if start >= prefix_end:
        return False
    return start != 0 or end < prefix_end or not replacement.lstrip().startswith(match.group(1))


def _insert_revision(paragraph, original, start, end, replacement, change_id):
    children = list(paragraph)
    runs = [child for child in children if child.tag == W + "r"]
    if not _simple_paragraph(paragraph) or "".join(_plain(run) for run in runs) != original:
        raise ValueError("unsupported or changed paragraph")
    if not (0 <= start < end <= len(original)):
        raise ValueError("invalid replacement range")
    ppr = paragraph.find(W + "pPr")
    for child in children:
        paragraph.remove(child)
    if ppr is not None:
        paragraph.append(ppr)

    prefix_runs = []
    deleted_runs = []
    suffix_runs = []
    position = 0
    for run in runs:
        value = "".join(node.text or "" for node in run.findall(W + "t"))
        run_end = position + len(value)
        delete_start = max(0, min(len(value), start - position))
        delete_end = max(0, min(len(value), end - position))
        if delete_start:
            prefix_runs.append(_run_fragment(run, value[:delete_start]))
        if delete_end > delete_start:
            deleted_runs.append(_run_fragment(run, value[delete_start:delete_end], W + "delText"))
        if run_end > end:
            suffix_runs.append(_run_fragment(run, value[max(0, end - position) :]))
        position = run_end

    for run in prefix_runs:
        paragraph.append(run)
    deleted = etree.SubElement(paragraph, W + "del")
    deleted.set(W + "id", str(change_id))
    deleted.set(W + "author", "LexGuard")
    for run in deleted_runs:
        deleted.append(run)
    inserted = etree.SubElement(paragraph, W + "ins")
    inserted.set(W + "id", str(change_id + 1))
    inserted.set(W + "author", "LexGuard")
    run = etree.SubElement(inserted, W + "r")
    source_run = runs[0] if runs else None
    rpr = source_run.find(W + "rPr") if source_run is not None else None
    if rpr is not None:
        run.append(etree.fromstring(etree.tostring(rpr)))
    text = etree.SubElement(run, W + "t")
    text.text = replacement
    text.set(XML_SPACE, "preserve")
    for run in suffix_runs:
        paragraph.append(run)


def _safe_package(zin: ZipFile, entries) -> bytes:
    names = [entry.filename for entry in entries]
    lowered = [name.casefold() for name in names]
    if (
        len(names) != len(set(names))
        or sum(entry.file_size for entry in entries) > documents.MAX_EXPANDED
        or any(entry.flag_bits & 1 for entry in entries)
        or any(stat.S_ISLNK(entry.external_attr >> 16) for entry in entries)
        or _MAIN not in names
        or "[Content_Types].xml" not in names
        or any(
            name == "word/vbaproject.bin"
            or name == "word/vbadata.xml"
            or name.startswith(("word/embeddings/", "word/activex/"))
            or name.startswith("_xmlsignatures/")
            or name.endswith("/origin.sigs")
            or name.startswith("/")
            or ".." in name.split("/")
            or "\\" in name
            for name in lowered
        )
    ):
        raise ValueError("DOCX 包含宏、对象、签名或不安全的文件结构")

    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False)

    def read_xml(name):
        payload = zin.read(name)
        if re.search(rb"<!\s*(?:DOCTYPE|ENTITY)\b", payload, re.IGNORECASE):
            raise ValueError("DOCX 包含不安全的 XML 声明")
        return etree.fromstring(payload, parser)

    content_types = read_xml("[Content_Types].xml")
    overrides = {
        item.get("PartName"): item.get("ContentType")
        for item in content_types
        if item.tag.endswith("}Override")
    }
    content_values = list(overrides.values()) + [
        item.get("ContentType") for item in content_types if item.tag.endswith("}Default")
    ]
    if overrides.get("/word/document.xml") != _DOCX_MAIN_TYPE or any(
        any(
            marker in str(value).casefold()
            for marker in ("macroenabled", "vba", "oleobject", "digital-signature")
        )
        for value in content_values
    ):
        raise ValueError("输入文件不是未签名的 DOCX 文档")
    if "_rels/.rels" not in names:
        raise ValueError("DOCX 缺少文档关系")
    root_rels = read_xml("_rels/.rels")
    office = [
        item
        for item in root_rels
        if item.get("Type", "").endswith("/officeDocument")
        and item.get("TargetMode", "Internal").casefold() == "internal"
        and item.get("Target", "").lstrip("/") == _MAIN
    ]
    if len(office) != 1:
        raise ValueError("输入文件的文档类型或入口无效")
    for name in names:
        if name.casefold().endswith(".rels"):
            rels = read_xml(name)
            if any(item.get("Type", "").endswith("/attachedTemplate") for item in rels):
                raise ValueError("外部模板可能加载不可信内容，未生成修订")
    main = read_xml(_MAIN)
    if main.tag != W + "document":
        raise ValueError("DOCX 正文格式错误")
    if main.xpath(".//w:object | .//w:altChunk", namespaces=_NS):
        raise ValueError("DOCX 正文包含嵌入对象或外部内容")
    for name in names:
        if name.casefold().startswith("word/") and name.casefold().endswith(".xml"):
            part = main if name == _MAIN else read_xml(name)
            if any(node.tag in _REVISION_TAGS for node in part.iter()):
                raise ValueError("原合同已含 Word 修订记录，请先在 Word 中处理现有修订")
    return zin.read(_MAIN)


def render_tracked_docx(
    source: bytes, document: dict, revisions: list[dict], *, include_applied: bool = False
):
    """Return a source-preserving DOCX and entries that need manual placement.

    Only unique evidence in a simple paragraph or unmerged table cell is
    eligible. The optional third return value lists the exact old text replaced
    and the inserted text for a user preview.
    """
    if not isinstance(source, bytes) or not source or len(source) > documents.MAX_FILE:
        raise ValueError("DOCX 为空或超过 20 MB")
    if not isinstance(document, dict) or not isinstance(revisions, list):
        raise ValueError("修订数据无效")
    parsed = documents.parse_docx(source, "tracked-export")
    provided_clauses = document.get("clauses")
    if not isinstance(provided_clauses, list):
        raise ValueError("缺少可定位的合同条款")
    clauses = {
        item["id"]: item
        for item in provided_clauses
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    }
    pending: list[dict] = []
    try:
        with ZipFile(BytesIO(source), "r") as zin:
            entries = zin.infolist()
            payload = _safe_package(zin, entries)
            parser = etree.XMLParser(
                resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False
            )
            root = etree.fromstring(payload, parser)
            if root.tag != W + "document":
                raise ValueError("DOCX 正文格式错误")
            body = root.find(W + "body")
            if body is None:
                raise ValueError("DOCX 缺少正文")

            anchor_paragraphs: dict[str, list[etree._Element]] = {}
            table_targets: dict[str, list[tuple[str, etree._Element]]] = {}
            parsed_by_anchor: dict[str, list[str]] = {}
            for item in parsed["clauses"]:
                parsed_by_anchor.setdefault(item["anchor"], []).append(item["text"])
            p_index = table_index = 0
            for child in body:
                if child.tag == W + "p":
                    p_index += 1
                    if _plain(child).strip():
                        anchor_paragraphs.setdefault(f"正文第{p_index}段", []).append(child)
                elif child.tag == W + "tbl":
                    table_index += 1
                    for row_index, row in enumerate(child.findall(W + "tr"), 1):
                        anchor = f"表{table_index}第{row_index}行"
                        cells = []
                        populated = []
                        column = 1
                        for cell in row.findall(W + "tc"):
                            cell_paragraphs = [p for p in cell.findall(W + "p") if _plain(p).strip()]
                            value = "\n".join(_plain(p) for p in cell.iter(W + "p"))
                            props = cell.find(W + "tcPr")
                            merge = props.find(W + "vMerge") if props is not None else None
                            if merge is not None or cell.find(W + "tbl") is not None:
                                value = ""
                            span = props.find(W + "gridSpan") if props is not None else None
                            width = int(span.get(W + "val", "1")) if span is not None else 1
                            if value.strip():
                                label = str(column) if width == 1 else f"{column}至{column + width - 1}"
                                cells.append(f"第{label}列：{value}")
                                if (
                                    merge is None
                                    and width == 1
                                    and cell.find(W + "tbl") is None
                                    and len(cell_paragraphs) == 1
                                ):
                                    populated.append((value, cell_paragraphs[0]))
                            column += width
                        if cells:
                            anchor_paragraphs.setdefault(anchor, []).extend(
                                p for p in row.iter(W + "p") if _plain(p).strip()
                            )
                        table_targets.setdefault(anchor, []).extend(populated)

            candidate_rows = []
            seen = set()
            for revision in revisions:
                rid = revision.get("id") if isinstance(revision, dict) else None
                if not isinstance(rid, str) or not rid:
                    continue
                if rid in seen:
                    pending.append({"id": rid, "reason": "重复修订建议，无法安全套用"})
                    continue
                seen.add(rid)
                clause = clauses.get(revision.get("clause_id"))
                reason = None
                target = None
                if not clause or clause["text"] not in parsed_by_anchor.get(clause.get("anchor"), []):
                    reason = "原文定位已失效，请人工确认条款位置"
                elif revision.get("original") != clause["text"]:
                    reason = "建议原文与当前合同不一致，请重新复核"
                else:
                    if clause["anchor"].startswith("表"):
                        table_candidates = [
                            (paragraph, _evidence_span(_plain(paragraph), revision.get("evidence")))
                            for _, paragraph in table_targets.get(clause["anchor"], [])
                        ]
                        table_occurrences = sum(
                            1
                            for _, paragraph in table_targets.get(clause["anchor"], [])
                            if isinstance(revision.get("evidence"), str)
                            for _ in range(_plain(paragraph).count(revision["evidence"]))
                        )
                        matches = (
                            [paragraph for paragraph, found in table_candidates if found is not None]
                            if table_occurrences == 1
                            else []
                        )
                    else:
                        matches = [
                            p
                            for p in anchor_paragraphs.get(clause["anchor"], [])
                            if _plain(p) == clause["text"]
                        ]
                    if len(matches) != 1:
                        reason = "条款无法唯一定位，请人工选择位置"
                    elif not revision.get("text"):
                        reason = "建议文本为空或与原文相同，未生成修订"
                    elif not revision.get("evidence") or revision["evidence"] not in clause["text"]:
                        reason = "风险证据未在目标段落找到，未生成修订"
                    elif not _simple_paragraph(matches[0]):
                        reason = "段落包含复杂格式或内容，未修改原文"
                    else:
                        target = matches[0]
                        target_original = _plain(target)
                        span = _evidence_span(target_original, revision["evidence"])
                        if span is None:
                            reason = "风险证据不唯一，无法安全定位修改范围"
                        elif target_original[span[0] : span[1]] == revision["text"]:
                            reason = "建议文本与目标原文相同，未生成修订"
                        elif _would_remove_number(target_original, span, revision["text"]):
                            reason = "建议可能删除或改变条款编号，需人工确认"
                        elif len(re.findall(r"[。！？]", revision["evidence"])) > 1:
                            reason = "风险证据跨越多个分句，需人工确认修改范围"
                        else:
                            target = (target, target_original, span[0], span[1])
                if reason:
                    pending.append({"id": rid, "reason": reason})
                elif target is not None:
                    candidate_rows.append(
                        (rid, target[0], target[1], target[2], target[3], revision["text"])
                    )

            counts: dict[int, int] = {}
            for _, target, _, _, _, _ in candidate_rows:
                counts[id(target)] = counts.get(id(target), 0) + 1
            applicable = []
            for record in candidate_rows:
                rid, target, original, start, end, replacement = record
                if counts[id(target)] != 1:
                    pending.append({"id": rid, "reason": "多条建议指向同一段落，请人工合并确认"})
                else:
                    applicable.append(record)
            if not applicable:
                return (source, pending, []) if include_applied else (source, pending)

            applied = []
            for index, (rid, target, original, start, end, replacement) in enumerate(applicable):
                try:
                    _insert_revision(target, original, start, end, replacement, index * 2 + 1)
                    applied.append({"id": rid, "original": original[start:end], "text": replacement})
                except ValueError:
                    pending.append({"id": rid, "reason": "段落包含复杂格式或内容，未修改原文"})
            if not root.xpath(".//w:ins", namespaces=_NS):
                return (source, pending, []) if include_applied else (source, pending)
            updated = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            out = BytesIO()
            with ZipFile(out, "w") as zout:
                for entry in entries:
                    zout.writestr(
                        entry, updated if entry.filename == _MAIN else zin.read(entry.filename)
                    )
            result = out.getvalue()
            return (result, pending, applied) if include_applied else (result, pending)
    except (BadZipFile, etree.XMLSyntaxError, OSError, KeyError, RuntimeError) as exc:
        raise ValueError("无法安全修改 DOCX 修订记录") from exc
