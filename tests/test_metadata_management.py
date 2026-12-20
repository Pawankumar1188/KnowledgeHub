import json

import pytest
from app import document_management as management
from app import indexing
from app.rag_service import format_source_locator
from app import main as api


@pytest.mark.parametrize("metadata,expected", [
    ({"page_number": 4}, "Page 4"),
    ({"source_locator": "Row 15"}, "Row 15"),
    ({"source_locator": "Sheet: Q1, Row: 24"}, "Sheet: Q1, Row: 24"),
    ({"source_locator": "$.products[3]"}, "$.products[3]"),
    ({"source_locator": "Paragraph 12"}, "Paragraph 12"),
    ({"source_locator": "Lines 10-25"}, "Lines 10-25"),
    ({}, ""),
])
def test_locator_compatibility(metadata, expected):
    assert format_source_locator(metadata) == expected


def test_indexing_failure_cleans_only_new_ids(monkeypatch, tmp_path):
    deleted = []
    class Collection:
        def upsert(self, **kwargs): raise RuntimeError("synthetic failure")
        def delete(self, **kwargs): deleted.extend(kwargs["ids"])
    class Client:
        def get_or_create_collection(self, **kwargs): return Collection()
    class Model:
        class Result(list):
            def tolist(self): return list(self)
        def encode(self, *args, **kwargs): return self.Result([[0.0]])
    monkeypatch.setattr(indexing, "get_client", lambda: Client())
    monkeypatch.setattr(indexing, "get_embedding_model", lambda: Model())
    chunk = {"chunk_id":"new-id", "document_id":"new", "filename":"x.txt", "text":"hello", "source_locator":"Lines 1-1"}
    with pytest.raises(RuntimeError): indexing.index_chunks([chunk])
    assert deleted == ["new-id"]


def test_delete_document_removes_only_selected_format_files(monkeypatch, tmp_path):
    upload, extracted, chunks, metadata = [tmp_path / n for n in ("uploads", "extracted", "chunks", "metadata")]
    for directory in (upload, extracted, chunks, metadata): directory.mkdir()
    monkeypatch.setattr(management, "UPLOAD_DIR", upload)
    monkeypatch.setattr(management, "TEXT_DIR", extracted)
    monkeypatch.setattr(management, "CHUNK_DIR", chunks)
    monkeypatch.setattr(management, "METADATA_DIR", metadata)
    selected, other = "a" * 32, "b" * 32
    (upload / f"{selected}.csv").write_text("x")
    (upload / f"{other}.txt").write_text("keep")
    (chunks / f"{selected}.json").write_text(json.dumps([{"filename":"x.csv","document_id":selected,"file_type":"csv"}]))
    (metadata / "content_hashes.json").write_text(json.dumps({"hash":selected,"other":other}))
    class Collection:
        def get(self, **kwargs): return {"ids":["selected-vector"]}
        def delete(self, **kwargs): self.deleted = kwargs["ids"]
    collection=Collection()
    class Client:
        def list_collections(self): return ["company_knowledge_qwen"]
        def get_collection(self, **kwargs): return collection
    monkeypatch.setattr(management, "get_client", lambda: Client())
    result=management.delete_document(selected)
    assert result["vectors_deleted"] == 1
    assert not (upload / f"{selected}.csv").exists()
    assert (upload / f"{other}.txt").read_text() == "keep"
    assert json.loads((metadata / "content_hashes.json").read_text()) == {"other":other}


def test_upload_all_formats_and_duplicate_without_real_indexing(monkeypatch, tmp_path, admin_client):
    import io
    import pymupdf
    import openpyxl
    import docx
    directories = {key: tmp_path / key for key in ("uploads", "extracted", "chunks", "metadata")}
    for d in directories.values(): d.mkdir()
    monkeypatch.setattr(api, "UPLOAD_DIR", directories["uploads"])
    monkeypatch.setattr(api, "TEXT_DIR", directories["extracted"])
    monkeypatch.setattr(api, "CHUNK_DIR", directories["chunks"])
    monkeypatch.setattr(api, "METADATA_DIR", directories["metadata"])
    monkeypatch.setattr(api, "index_chunks", lambda chunks: len(chunks))
    pdf=pymupdf.open(); pdf.new_page().insert_text((72,72), "Synthetic PDF"); pdf_data=pdf.tobytes(); pdf.close()
    wb=openpyxl.Workbook(); ws=wb.active; ws.append(["name"]); ws.append(["Ada"])
    b=io.BytesIO(); wb.save(b); xlsx_data=b.getvalue()
    word=docx.Document(); word.add_paragraph("Synthetic Word"); b=io.BytesIO(); word.save(b); docx_data=b.getvalue()
    samples={"pdf":pdf_data,"csv":b"name\nAda\n","json":b'{"name":"Ada"}',"xlsx":xlsx_data,"docx":docx_data,"txt":b"Synthetic text"}
    client=admin_client
    for ext, data in samples.items():
        response=client.post("/documents/upload", files={"file":(f"sample.{ext}", data)})
        assert response.status_code == 200, (ext, response.text)
        assert response.json()["file_type"] == ext
    duplicate=client.post("/documents/upload", files={"file":("renamed.txt", b"Synthetic text")})
    assert duplicate.status_code == 409
    assert len(list(directories["chunks"].glob("*.json"))) == 6
