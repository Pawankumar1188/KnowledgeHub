import io
import json
import zipfile

import pytest

from app.chunking import split_into_chunks
from app.document_parsers import parse_document, validate_document
from app.duplicate_detection import find_duplicate, remember


def zip_bytes(filename, content=b"<x/>"):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr(filename, content)
    return buffer.getvalue()


def test_chunk_boundaries_and_parameters():
    assert split_into_chunks("") == []
    assert split_into_chunks("a b c d", 3, 1) == ["a b c", "c d"]
    with pytest.raises(ValueError): split_into_chunks("a", 2, 2)


def test_csv_json_txt_sources_and_content():
    csv_rows = parse_document("x.csv", "csv", b"id,name\n1,\"A, B\"\n")
    assert csv_rows[0].locator == "Row 2" and "A, B" in csv_rows[0].text
    json_rows = parse_document("x.json", "json", b'{"items":[{"v":null}]}')
    assert json_rows[0].metadata["json_path"] == "$.items"
    txt = parse_document("x.txt", "txt", b"first\n\nsecond")
    assert [x.locator for x in txt] == ["Lines 1-1", "Lines 3-3"]


def test_file_validation_and_empty_documents():
    with pytest.raises(ValueError): validate_document("a.pdf", b"not pdf")
    with pytest.raises(ValueError): validate_document("a.txt", b"")
    with pytest.raises(ValueError): validate_document("a.docx", b"not zip")
    with pytest.raises(ValueError): validate_document("a.docx", zip_bytes("x"))
    with pytest.raises(ValueError): parse_document("a.csv", "csv", b"h\n")
    with pytest.raises(ValueError): parse_document("a.txt", "txt", b"\xff")


def test_duplicates_persist_and_scan_legacy(tmp_path):
    uploads, metadata = tmp_path / "uploads", tmp_path / "metadata"
    uploads.mkdir(); metadata.mkdir()
    content = b"old historical upload"
    (uploads / ("a" * 32 + ".txt")).write_bytes(content)
    assert find_duplicate(content, uploads, metadata) == "a" * 32
    fresh = b"new content"
    remember(fresh, "b" * 32, metadata)
    assert find_duplicate(fresh, uploads, metadata) == "b" * 32


def test_pdf_parser_source_and_empty_pdf_error():
    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open(); page = doc.new_page(); page.insert_text((72,72), "Synthetic PDF")
    data = doc.tobytes(); doc.close()
    result = parse_document("sample.pdf", "pdf", data)
    assert result[0].metadata["page_number"] == 1
    blank = pymupdf.open(); blank.new_page(); blank_data = blank.tobytes(); blank.close()
    with pytest.raises(ValueError, match="no extractable text"):
        parse_document("blank.pdf", "pdf", blank_data)


def test_excel_and_docx_synthetic_sources():
    openpyxl = pytest.importorskip("openpyxl")
    workbook = openpyxl.Workbook(); ws=workbook.active; ws.title="People"
    ws.append(["name", "team"]); ws.append(["Ada", "Research"])
    buffer=io.BytesIO(); workbook.save(buffer)
    rows=parse_document("book.xlsx", "xlsx", buffer.getvalue())
    assert rows[0].metadata == {"sheet_name":"People", "row_number":2, "record_type":"structured_row"}
    docx = pytest.importorskip("docx")
    doc=docx.Document(); doc.add_paragraph("Hello"); table=doc.add_table(rows=1, cols=2)
    table.cell(0,0).text="Name"; table.cell(0,1).text="Ada"
    buffer=io.BytesIO(); doc.save(buffer)
    items=parse_document("word.docx", "docx", buffer.getvalue())
    assert items[0].locator == "Paragraph 1"
    assert any(x.locator == "Table 1, Row 1" for x in items)
