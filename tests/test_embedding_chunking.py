import pytest

from app.chunking import chunk_segments
from app.document_parsers import Segment
from app.embeddings import OllamaEmbeddings, QUERY_INSTRUCTION
from app.indexing import contextualized_embedding_text


class Response:
    def __init__(self, payload):
        self.payload = payload
    def raise_for_status(self):
        return None
    def json(self):
        return self.payload


def test_ollama_embeddings_validate_dimension_and_instruct_queries():
    calls = []
    def post(url, json, timeout):
        calls.append((url, json, timeout))
        return Response({"embeddings": [[0.6, 0.8] for _ in json["input"]]})
    model = OllamaEmbeddings(model="test-embed", dimensions=2, post=post)
    vectors = model.embed_documents(["Name: Mina\nOffice: Pune"])
    query = model.embed_query("Where does Mina work?")
    assert vectors == [[0.6, 0.8]]
    assert query == [0.6, 0.8]
    assert calls[0][1]["input"] == ["Name: Mina\nOffice: Pune"]
    assert calls[1][1]["input"][0].startswith(QUERY_INSTRUCTION)
    assert calls[0][0].endswith("/api/embed")

    bad = OllamaEmbeddings(model="test-embed", dimensions=3,
                           post=lambda *args, **kwargs: Response({"embeddings": [[0.6, 0.8]]}))
    with pytest.raises(RuntimeError, match="embedding service"):
        bad.embed_query("question")


def test_structured_rows_and_json_records_remain_whole():
    rows = [Segment("Name: Mina\nOffice: Pune", "Row 2", {"row_number": 2,
                                                          "record_type": "structured_row"}),
            Segment("Name: Joel\nOffice: Austin", "Row 3", {"row_number": 3,
                                                               "record_type": "structured_row"})]
    chunks = chunk_segments(rows, "csv", "employees.csv")
    assert [item["text"] for item in chunks] == [item.text for item in rows]
    assert [item["source_locator"] for item in chunks] == ["Row 2", "Row 3"]


def test_prose_heading_stays_with_content_and_embedding_prefix_keeps_source_text():
    segments = [Segment("REMOTE WORK POLICY", "Page 1", {"page_number": 1}),
                Segment("Employees may work remotely two days per week.", "Page 1", {"page_number": 1})]
    chunks = chunk_segments(segments, "pdf", "Handbook.pdf")
    assert len(chunks) == 1
    assert "REMOTE WORK POLICY" in chunks[0]["text"]
    assert "Employees may work remotely" in chunks[0]["text"]
    chunk = {**chunks[0], "filename": "Handbook.pdf", "text": "Name: Mina\nOffice: Pune"}
    original = chunk["text"]
    embedding_input = contextualized_embedding_text(chunk)
    assert embedding_input.startswith("Document: Handbook.pdf\nSection: REMOTE WORK POLICY\n")
    assert chunk["text"] == original


def test_long_structured_row_is_not_split():
    text = "Employee: Mina\nNotes: " + "important " * 700
    chunks = chunk_segments([Segment(text, "Row 2", {"record_type": "structured_row"})],
                            "csv", "employees.csv", chunk_size=50, overlap=5)
    assert len(chunks) == 1
    assert chunks[0]["text"] == text


def test_pdf_labeled_records_keep_each_entity_with_its_fields():
    segments = [
        Segment("Assessment results\nPassing score: 700 out of 1,000.\n\n"
                "Candidate record - Aarav Sen\nCandidate ID:\nLB-C101", "Page 1",
                {"page_number": 1}),
        Segment("Department:\nCloud Engineering\nCandidate score:\n842 / 1,000\n"
                "Pass/Fail:\nPASS\nCertification status:\nAwarded\n\n"
                "Candidate record - Mira Das\nCandidate ID:\nLB-C102", "Page 1",
                {"page_number": 1}),
        Segment("Department:\nData Engineering\nCandidate score:\n648 / 1,000\n"
                "Pass/Fail:\nFAIL\nCertification status:\nNot awarded\n\n"
                "Candidate record - Kabir Roy\nCandidate ID:\nLB-C103", "Page 1",
                {"page_number": 1}),
        Segment("Department:\nCybersecurity\nCandidate score:\n700 / 1,000\n"
                "Pass/Fail:\nPASS\nCertification status:\nAwarded", "Page 1",
                {"page_number": 1}),
    ]

    chunks = chunk_segments(segments, "pdf", "assessment.pdf")
    records = [chunk for chunk in chunks if chunk.get("record_type") == "pdf_labeled_record"]
    assert len(records) == 3
    by_name = {name: next(chunk["text"] for chunk in records if name in chunk["text"])
               for name in ("Aarav Sen", "Mira Das", "Kabir Roy")}
    assert "842 / 1,000" in by_name["Aarav Sen"] and "PASS" in by_name["Aarav Sen"]
    assert "Mira Das" not in by_name["Aarav Sen"]
    assert "648 / 1,000" in by_name["Mira Das"] and "FAIL" in by_name["Mira Das"]
    assert "Aarav Sen" not in by_name["Mira Das"]
    assert "700 / 1,000" in by_name["Kabir Roy"] and "PASS" in by_name["Kabir Roy"]
