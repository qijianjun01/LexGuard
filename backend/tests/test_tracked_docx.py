"""Word track changes preserve source packages and refuse ambiguous edits."""

from io import BytesIO
from zipfile import ZipFile

import pytest
from docx import Document
from lxml import etree

from lexguard.documents import W, parse_docx
from lexguard.tracked_docx import render_tracked_docx


def make_docx(*, table=False, complex_run=False, pretracked=False):
    doc = Document()
    paragraph = doc.add_paragraph()
    first = paragraph.add_run("验收标准为")
    first.bold = True
    paragraph.add_run("甲方单方满意，且须完成付款。")
    if complex_run:
        paragraph.add_run("\t附表")
    if table:
        doc.add_table(rows=1, cols=1).cell(0, 0).text = "乙方承担无限责任。"
    data = BytesIO()
    doc.save(data)
    raw = data.getvalue()
    if pretracked:
        with ZipFile(BytesIO(raw)) as source:
            output = BytesIO()
            with ZipFile(output, "w") as target:
                for info in source.infolist():
                    value = source.read(info.filename)
                    if info.filename == "word/document.xml":
                        root = etree.fromstring(value)
                        paragraph = root.find(".//" + W + "body/" + W + "p")
                        mark = etree.SubElement(paragraph, W + "ins")
                        etree.SubElement(mark, W + "r")
                        value = etree.tostring(root, xml_declaration=True, encoding="UTF-8")
                    target.writestr(info, value)
            raw = output.getvalue()
    return raw


def docx_bytes(document):
    data = BytesIO()
    document.save(data)
    return data.getvalue()


def reviewed(data, *, version="v1"):
    document = parse_docx(data, version)
    clause = document["clauses"][0]
    return document, {
        "id": "finding-1",
        "clause_id": clause["id"],
        "title": "验收标准",
        "anchor": clause["anchor"],
        "original": clause["text"],
        "text": "双方按书面清单验收。",
        "evidence": "甲方单方满意",
    }


def xml(data):
    with ZipFile(BytesIO(data)) as archive:
        return etree.fromstring(archive.read("word/document.xml"))


def test_track_changes_preserve_original_package_and_run_format():
    data = make_docx()
    document, revision = reviewed(data)
    revision["evidence"] = "验收标准为"
    output, pending = render_tracked_docx(data, document, [revision])
    root = xml(output)
    assert not pending
    assert len(root.xpath(".//w:del/w:r/w:delText", namespaces={"w": W[1:-1]})) == 1
    assert len(root.xpath(".//w:ins/w:r/w:t", namespaces={"w": W[1:-1]})) == 1
    assert root.xpath(".//w:del/w:r[1]/w:rPr/w:b", namespaces={"w": W[1:-1]})
    assert root.xpath(".//w:ins/w:r/w:rPr/w:b", namespaces={"w": W[1:-1]})
    with ZipFile(BytesIO(data)) as before, ZipFile(BytesIO(output)) as after:
        assert before.namelist() == after.namelist()
        for name in before.namelist():
            if name != "word/document.xml":
                assert before.read(name) == after.read(name)
    assert "".join(root.xpath(".//w:delText/text()", namespaces={"w": W[1:-1]})) == revision["evidence"]
    assert "".join(root.xpath(".//w:ins/w:r/w:t/text()", namespaces={"w": W[1:-1]})) == revision["text"]


def test_supported_single_cell_table_uses_real_cell_text():
    data = make_docx(table=True)
    document = parse_docx(data, "table-v1")
    clause = document["clauses"][1]
    revision = {
        "id": "finding-table",
        "clause_id": clause["id"],
        "original": clause["text"],
        "text": "责任以直接损失为限。",
        "evidence": "无限责任",
    }
    output, pending = render_tracked_docx(data, document, [revision])
    assert pending == []
    tree = xml(output)
    assert (
        tree.xpath(
            "string(.//w:tc/w:p/w:ins/w:r/w:t)",
            namespaces={"w": W[1:-1]},
        )
        == "责任以直接损失为限。"
    )


@pytest.mark.parametrize(
    ("mutation", "reason"),
    [
        (lambda row: row | {"original": "已变化"}, "不一致"),
        (lambda row: row | {"evidence": "没有证据"}, "证据"),
        (lambda row: row | {"text": ""}, "为空"),
    ],
)
def test_unsafe_revisions_are_pending_and_source_is_unchanged(mutation, reason):
    data = make_docx()
    document, revision = reviewed(data)
    output, pending = render_tracked_docx(data, document, [mutation(revision)])
    assert output == data
    assert pending[0]["id"] == revision["id"]
    assert reason in pending[0]["reason"]


def test_multiple_changes_to_one_paragraph_are_deferred_together():
    data = make_docx()
    document, revision = reviewed(data)
    duplicate = revision | {"id": "finding-2", "text": "无上限责任应另行约定。"}
    output, pending = render_tracked_docx(data, document, [revision, duplicate])
    assert output == data
    assert {item["id"] for item in pending} == {"finding-1", "finding-2"}
    assert all("同一段落" in item["reason"] for item in pending)


def test_existing_revisions_and_complex_paragraphs_are_rejected_or_pending():
    data = make_docx(pretracked=True)
    document, revision = reviewed(data)
    with pytest.raises(ValueError, match="Word"):
        render_tracked_docx(data, document, [revision])

    data = make_docx(complex_run=True)
    document, revision = reviewed(data)
    output, pending = render_tracked_docx(data, document, [revision])
    assert output == data
    assert "复杂格式" in pending[0]["reason"]


def test_missing_clause_is_reported_and_empty_operations_are_noops():
    data = make_docx()
    document, revision = reviewed(data)
    missing = revision | {"clause_id": "deleted-clause"}
    output, pending = render_tracked_docx(data, document, [missing])
    assert output == data
    assert "失效" in pending[0]["reason"]
    assert render_tracked_docx(data, document, [])[0] == data
    once = render_tracked_docx(data, document, [revision])[0]
    assert render_tracked_docx(data, document, [revision])[0] == once


@pytest.mark.parametrize("value", [b"", b"not zip", b"%PDF-1.7"])
def test_invalid_source_is_rejected(value):
    with pytest.raises((ValueError, OSError)):
        render_tracked_docx(value, {"clauses": []}, [])


def replace_member(data, name, transform):
    output = BytesIO()
    with ZipFile(BytesIO(data)) as source, ZipFile(output, "w") as target:
        for info in source.infolist():
            value = source.read(info.filename)
            if info.filename == name:
                value = transform(value)
            target.writestr(info, value)
    return output.getvalue()


def test_track_change_replaces_only_unique_evidence_and_keeps_clause_number():
    doc = Document()
    doc.add_paragraph("第九条 验收安排应书面确认。违约责任按全部损失承担。附件一另行提供。")
    data = docx_bytes(doc)
    parsed = parse_docx(data, "sentence-v1")
    clause = parsed["clauses"][0]
    original = clause["text"]
    evidence = "违约责任按全部损失承担"
    revision = {
        "id": "target-only",
        "clause_id": clause["id"],
        "original": original,
        "text": "乙方仅承担直接损失。",
        "evidence": evidence,
    }
    output, pending = render_tracked_docx(data, parsed, [revision])
    assert not pending
    root = xml(output)
    ns = {"w": W[1:-1]}
    visible = "".join(root.xpath(".//w:p/w:r/w:t/text()", namespaces=ns))
    deleted = "".join(root.xpath(".//w:delText/text()", namespaces=ns))
    inserted = "".join(root.xpath(".//w:ins/w:r/w:t/text()", namespaces=ns))
    start = original.index(evidence)
    expected = original[:start] + original[start + len(evidence) :]
    assert visible == expected
    assert deleted == evidence
    assert inserted == revision["text"]


def test_repeated_or_number_removing_evidence_is_deferred():
    doc = Document()
    doc.add_paragraph("第十条。重复违约。重复违约。")
    data = docx_bytes(doc)
    parsed = parse_docx(data, "duplicate-evidence")
    clause = parsed["clauses"][0]
    repeated = {
        "id": "repeat",
        "clause_id": clause["id"],
        "original": clause["text"],
        "text": "已修改。",
        "evidence": "重复违约",
    }
    output, pending = render_tracked_docx(data, parsed, [repeated])
    assert output == data
    assert "唯一" in pending[0]["reason"]

    numbered = repeated | {"id": "number", "evidence": "第十条", "text": "替换编号"}
    output, pending = render_tracked_docx(data, parsed, [numbered])
    assert output == data
    assert "编号" in pending[0]["reason"]


def test_output_does_not_depend_on_export_time(monkeypatch):
    data = make_docx()
    parsed, revision = reviewed(data)
    first, pending, applied = render_tracked_docx(data, parsed, [revision], include_applied=True)
    second, pending_again, applied_again = render_tracked_docx(
        data, parsed, [revision], include_applied=True
    )
    assert first == second
    assert pending == pending_again == []
    assert (
        applied
        == applied_again
        == [{"id": revision["id"], "original": revision["evidence"], "text": revision["text"]}]
    )
    assert not xml(first).xpath(".//*[@w:date]", namespaces={"w": W[1:-1]})


def test_multicolumn_table_edits_only_the_cell_with_unique_evidence():
    doc = Document()
    row = doc.add_table(rows=1, cols=2).rows[0]
    row.cells[0].text = "第一期付款5000元。"
    row.cells[1].text = "第二期付款10000元。"
    data = docx_bytes(doc)
    parsed = parse_docx(data, "multi-cell")
    clause = parsed["clauses"][0]
    revision = {
        "id": "second-cell",
        "clause_id": clause["id"],
        "original": clause["text"],
        "text": "第二期款项按时支付。",
        "evidence": "第二期付款10000元",
    }
    output, pending = render_tracked_docx(data, parsed, [revision])
    assert pending == []
    root = xml(output)
    ns = {"w": W[1:-1]}
    assert root.xpath("string((.//w:tr/w:tc)[1])", namespaces=ns).find("第一期付款5000元") >= 0
    assert (
        root.xpath("string((.//w:tr/w:tc)[2]/w:p/w:del/w:r/w:delText)", namespaces=ns)
        == "第二期付款10000元"
    )


def test_gridspan_and_vmerge_cells_are_never_modified():
    doc = Document()
    doc.add_table(rows=1, cols=2).cell(0, 0).merge(doc.tables[0].cell(0, 1)).text = "第十二条 责任不限。"
    data = docx_bytes(doc)
    parsed, revision = reviewed(data)
    revision = revision | {
        "clause_id": parsed["clauses"][0]["id"],
        "original": parsed["clauses"][0]["text"],
        "evidence": "责任不限",
    }
    output, pending = render_tracked_docx(data, parsed, [revision])
    assert output == data
    assert pending and "定位" in pending[0]["reason"]


def test_multicolumn_table_defers_evidence_repeated_across_cells():
    doc = Document()
    row = doc.add_table(rows=1, cols=2).rows[0]
    row.cells[0].text = "逾期每天支付违约金。"
    row.cells[1].text = "逾期每天支付违约金。"
    data = docx_bytes(doc)
    parsed = parse_docx(data, "repeated-table-evidence")
    clause = parsed["clauses"][0]
    revision = {
        "id": "ambiguous-table-evidence",
        "clause_id": clause["id"],
        "original": clause["text"],
        "text": "违约金按合理标准计算。",
        "evidence": "逾期每天支付违约金",
    }
    output, pending = render_tracked_docx(data, parsed, [revision])
    assert output == data
    assert len(pending) == 1
    assert pending[0]["id"] == revision["id"]


@pytest.mark.parametrize(
    "entry",
    [
        "word/vbaProject.bin",
        "word/embeddings/oleObject1.bin",
        "_xmlsignatures/sig1.xml",
        "word/activeX/activeX1.bin",
    ],
)
def test_dangerous_package_parts_are_rejected(entry):
    data = make_docx()
    data = replace_member(
        data,
        "word/document.xml",
        lambda value: value,
    )
    output = BytesIO()
    with ZipFile(BytesIO(data)) as source, ZipFile(output, "w") as target:
        for info in source.infolist():
            target.writestr(info, source.read(info.filename))
        target.writestr(entry, b"unsafe")
    doc, revision = reviewed(output.getvalue())
    with pytest.raises(ValueError, match="安全"):
        render_tracked_docx(output.getvalue(), doc, [revision])


def test_attached_external_template_is_rejected():
    data = make_docx()
    rel_name = "_rels/.rels"

    def attach_template(payload):
        root = etree.fromstring(payload)
        relationship = etree.SubElement(
            root,
            "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship",
        )
        relationship.set("Id", "rIdLexGuardExternalTemplate")
        relationship.set(
            "Type",
            "http://schemas.openxmlformats.org/officeDocument/2006/relationships/attachedTemplate",
        )
        relationship.set("Target", "https://example.invalid/template.dotx")
        relationship.set("TargetMode", "External")
        return etree.tostring(root, xml_declaration=True, encoding="UTF-8")

    data = replace_member(data, rel_name, attach_template)
    doc, revision = reviewed(data)
    with pytest.raises(ValueError, match="模板"):
        render_tracked_docx(data, doc, [revision])


def test_non_docx_content_type_and_existing_move_tracking_are_rejected():
    data = make_docx()

    def macro_content_type(payload):
        return payload.replace(
            b"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",
            b"application/vnd.ms-word.document.macroEnabled.main+xml",
        )

    disguised = replace_member(data, "[Content_Types].xml", macro_content_type)
    doc, revision = reviewed(disguised)
    with pytest.raises(ValueError, match="DOCX"):
        render_tracked_docx(disguised, doc, [revision])

    def prior_move(payload):
        root = etree.fromstring(payload)
        paragraph = root.find(".//" + W + "body/" + W + "p")
        mark = etree.SubElement(paragraph, W + "moveFrom")
        etree.SubElement(mark, W + "r")
        return etree.tostring(root, xml_declaration=True, encoding="UTF-8")

    moved = replace_member(data, "word/document.xml", prior_move)
    doc, revision = reviewed(moved)
    with pytest.raises(ValueError, match="Word"):
        render_tracked_docx(moved, doc, [revision])
