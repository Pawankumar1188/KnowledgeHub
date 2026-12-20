import pytest

from app.chunking import split_into_chunks
from app.document_parsers import parse_document


def test_csv_preserves_row_locator_and_quoted_values():
    rows = parse_document("people.csv", "csv", b'name,note\nAda,"comma, and\nnewline"\n')
    assert rows[0].metadata["row_number"] == 2
    assert "comma, and\nnewline" in rows[0].text


def test_nested_json_retains_json_path():
    rows = parse_document("data.json", "json", b'{"employees":[{"name":"Ada","active":true}]}')
    assert any("$.employees[0].name: Ada" in row.text for row in rows)


def test_text_and_invalid_json():
    assert parse_document("memo.txt", "txt", b"one\n\ntwo")[1].metadata["line_start"] == 3
    with pytest.raises(ValueError, match="Malformed JSON"):
        parse_document("bad.json", "json", b"{")


def test_pdf_table_rows_keep_headers_and_entities_through_temporary_chroma(tmp_path):
    pymupdf = pytest.importorskip("pymupdf")
    chromadb = pytest.importorskip("chromadb")
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    xs, ys = [60, 250, 390, 550], [120, 155, 190, 225]
    for y in ys:
        page.draw_line((xs[0], y), (xs[-1], y), color=(0, 0, 0))
    for x in xs:
        page.draw_line((x, ys[0]), (x, ys[-1]), color=(0, 0, 0))
    rows = [
        ["Name", "Overall", "Decision"],
        ["Employee A", "75.60", "ISSUED"],
        ["Employee B", "91.15", "NOT ISSUED"],
    ]
    for row_index, row in enumerate(rows):
        for col_index, value in enumerate(row):
            page.insert_text((xs[col_index] + 6, ys[row_index] + 23), value, fontsize=10)
    pdf_bytes = doc.tobytes()
    doc.close()

    segments = parse_document("synthetic.pdf", "pdf", pdf_bytes)
    table_rows = [segment for segment in segments if segment.metadata.get("record_type") == "table_row"]
    assert len(table_rows) == 2
    assert "Name: Employee A" in table_rows[0].text
    assert "Overall: 75.60" in table_rows[0].text
    assert "Name: Employee B" in table_rows[1].text
    assert "Overall: 91.15" in table_rows[1].text
    assert "Decision: NOT ISSUED" in table_rows[1].text
    assert all(len(split_into_chunks(segment.text)) == 1 for segment in table_rows)
    assert all("Page 1, Table 1, Row" in segment.locator for segment in table_rows)

    client = chromadb.PersistentClient(path=str(tmp_path / "synthetic-chroma"))
    collection = client.create_collection("synthetic")
    collection.add(
        ids=[f"row-{i}" for i in range(len(table_rows))],
        documents=[segment.text for segment in table_rows],
        metadatas=[segment.metadata for segment in table_rows],
        embeddings=[[1.0, 0.0], [0.9, 0.1]],
    )
    stored = collection.get(include=["documents", "metadatas"])
    assert len(stored["documents"]) == 2
    assert all(meta["record_type"] == "table_row" for meta in stored["metadatas"])
    assert any("Name: Employee B" in text and "Overall: 91.15" in text
               for text in stored["documents"])


def _pdf_with_repeated_header(pymupdf, pages=3):
    doc = pymupdf.open()
    for number in range(1, pages + 1):
        page = doc.new_page(width=612, height=792)
        page.insert_text((60, 30), "ACME / POLICY MANUAL AC-01", fontsize=8)
        page.insert_text((60, 300), f"Section {number} body text about rule number {number}.", fontsize=11)
        page.insert_text((60, 780), f"Internal sample | Page {number}", fontsize=8)
    return doc.tobytes()


def test_repeated_page_headers_and_footers_are_kept_once():
    pymupdf = pytest.importorskip("pymupdf")
    segments = parse_document("manual.pdf", "pdf", _pdf_with_repeated_header(pymupdf))
    texts = [s.text for s in segments]
    assert sum("POLICY MANUAL" in t for t in texts) == 1
    assert sum("Internal sample" in t for t in texts) == 1
    assert all(any(f"rule number {n}" in t for t in texts) for n in (1, 2, 3))


def test_single_page_pdf_keeps_its_margin_text():
    pymupdf = pytest.importorskip("pymupdf")
    segments = parse_document("one.pdf", "pdf", _pdf_with_repeated_header(pymupdf, pages=1))
    assert any("POLICY MANUAL" in s.text for s in segments)


def test_wrapped_rows_merge_only_when_close_and_continuing():
    from app.document_parsers import _merge_wrapped_rows
    rows = [["Question", "Answer"], ["How many days may I work remotely each", "Up to two days with manager"],
            ["week?", "approval. Section 2.1."], ["How early must I ask?", "48 hours."],
            ["", "Section 2.2."], ["Who approves?", "The manager."]]
    gaps = [None, 22.5, 4.5, 22.5, 4.5, 22.5]
    merged, spans = _merge_wrapped_rows(rows, gaps)
    assert merged[1] == ["How many days may I work remotely each week?",
                         "Up to two days with manager approval. Section 2.1."]
    assert merged[2] == ["How early must I ask?", "48 hours. Section 2.2."]
    assert len(merged) == 4 and spans == [1, 2, 2, 1]


def test_tight_borderless_tables_and_new_records_are_not_merged():
    from app.document_parsers import _merge_wrapped_rows
    tight = [["Field", "Value"], ["Invoice", "A1"], ["Supplier", "B"], ["Total", "9"]]
    assert _merge_wrapped_rows(tight, [None, 2.5, 2.5, 2.5])[0] == tight
    # Close row whose first cell starts a new record (capitalised) stays separate.
    rows = [["Name", "Score"], ["Asha", "80"], ["Ravi", "75"], ["Meena", "90"]]
    assert _merge_wrapped_rows(rows, [None, 22.5, 4.5, 22.5])[0] == rows
