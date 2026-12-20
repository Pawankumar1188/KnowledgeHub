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
