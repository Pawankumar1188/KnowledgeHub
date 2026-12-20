"""Opt-in Phase 1 integration check using real embeddings and isolated Chroma.

Run with: .venv\Scripts\python.exe tests\phase1_live_integration.py
No production storage path is opened for writes.
"""
import io
import json
import gc
import os
import secrets
import tempfile
import threading
import time
import uuid
from pathlib import Path
import sys

import requests
import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import document_management, indexing, main, rag_service
from app.retrieval import retrieve
from app.retrieval_config import RetrievalConfig


FACTS = {
    "pdf": ("Atlas project code is P-731.", "What is the Atlas project code?", "P-731", "Page 1"),
    "csv": ("Employee: Mira; Badge: C-284.", "What is Mira's badge?", "C-284", "Row 2"),
    "json": ("$.vessel.name: Northstar\n$.vessel.port: Bergen", "Which port is listed for Northstar?", "Bergen", "$.vessel"),
    "xlsx": ("Item: cobalt; Bin: R-19.", "Which bin stores cobalt?", "R-19", "Sheet: Inventory, Row: 2"),
    "docx": ("The archive key is KESTREL-62.", "What is the archive key?", "KESTREL-62", "Paragraph 1"),
    "txt": ("Signal phrase: ORBIT-508.", "What is the signal phrase?", "ORBIT-508", "Lines 1-1"),
}


def office_bytes(ext):
    out = io.BytesIO()
    if ext == "xlsx":
        import openpyxl
        wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Inventory"
        ws.append(["Item", "Bin"]); ws.append(["cobalt", "R-19"]); wb.save(out)
    else:
        from docx import Document
        doc = Document(); doc.add_paragraph("The archive key is KESTREL-62."); doc.save(out)
    return out.getvalue()


def content_for(ext):
    if ext == "pdf":
        import pymupdf
        doc=pymupdf.open(); doc.new_page().insert_text((72,72), FACTS[ext][0]); data=doc.tobytes(); doc.close(); return data
    if ext == "csv": return b"Employee,Badge\nMira,C-284\n"
    if ext == "json": return b'{"vessel":{"name":"Northstar","port":"Bergen"}}'
    if ext in {"xlsx", "docx"}: return office_bytes(ext)
    return b"Signal phrase: ORBIT-508.\n"


def main_run():
    report = {"formats": {}, "duplicate": None, "management": None, "qa": {}, "unanswerable": None, "streamlit": None}
    with tempfile.TemporaryDirectory(prefix="phase1-isolated-", ignore_cleanup_errors=True) as tmp:
        root=Path(tmp); uploads=root/"uploads"; extracted=root/"extracted"; chunks=root/"chunks"; metadata=root/"metadata"; db=root/"chroma"
        for path in (uploads, extracted, chunks, metadata, db): path.mkdir()
        previous_auth_env = {key: os.environ.get(key) for key in ("JWT_SECRET_KEY", "JWT_EXPIRE_MINUTES", "AUTH_DB_PATH")}
        os.environ["JWT_SECRET_KEY"] = secrets.token_hex(32)
        os.environ["JWT_EXPIRE_MINUTES"] = "60"
        os.environ["AUTH_DB_PATH"] = str(root / "auth" / "users.db")
        from app.auth import hash_password
        from app.auth_db import create_user
        smoke_password = secrets.token_urlsafe(24)
        create_user("phase1-admin", hash_password(smoke_password), "admin")
        # Redirect all app persistence to this isolated temporary project.
        for module, attrs in ((main, {"UPLOAD_DIR":uploads,"TEXT_DIR":extracted,"CHUNK_DIR":chunks,"METADATA_DIR":metadata}),
                              (document_management, {"UPLOAD_DIR":uploads,"TEXT_DIR":extracted,"CHUNK_DIR":chunks,"METADATA_DIR":metadata}),
                              (rag_service, {"DB_DIR":db}), (indexing, {"DB_DIR":db})):
            for key, value in attrs.items(): setattr(module, key, value)
        # The app and verifier share one PersistentClient for this path.
        # Independent clients opening the same HNSW directory can race segment
        # initialization and produce "Nothing found on disk".
        rag_service.get_collection.cache_clear()
        rag_service.get_client.cache_clear()
        client=rag_service.get_client()
        collection = client.get_or_create_collection(name="company_knowledge", embedding_function=None)
        server_config=uvicorn.Config(main.app, host="127.0.0.1", port=8765, log_level="error")
        server=uvicorn.Server(server_config)
        thread=threading.Thread(target=server.run, daemon=True); thread.start()
        base="http://127.0.0.1:8765"
        try:
            for _ in range(100):
                try:
                    if requests.get(base+"/health", timeout=1).ok: break
                except requests.RequestException: time.sleep(.1)
            else: raise RuntimeError("isolated FastAPI did not start")
            login=requests.post(base+"/auth/login",json={"username":"phase1-admin","password":smoke_password},timeout=15)
            login.raise_for_status()
            auth_headers={"Authorization":f"Bearer {login.json()['access_token']}"}
            model=rag_service.get_embedding_model()
            ids={}
            for ext, (fact, query, expected, locator) in FACTS.items():
                filename=f"synthetic_{ext}.{ext}"
                response=requests.post(base+"/documents/upload", files={"file":(filename, content_for(ext))}, headers=auth_headers, timeout=300)
                response.raise_for_status(); uploaded=response.json(); ids[ext]=uploaded["document_id"]
                saved=json.loads((chunks/(uploaded["document_id"]+".json")).read_text(encoding="utf-8"))
                result=collection.get(where={"document_id":uploaded["document_id"]}, include=["metadatas","documents"])
                query_vec=model.encode([query], normalize_embeddings=True).tolist()
                found=collection.query(query_embeddings=query_vec, n_results=1, where={"document_id":uploaded["document_id"]}, include=["documents","metadatas","distances"])
                assert uploaded["chunks_created"] > 0 and len(result["ids"]) > 0
                assert found["documents"][0] and expected.lower() in " ".join(found["documents"][0]).lower()
                meta=found["metadatas"][0][0]
                assert meta["filename"] == filename and meta["source_locator"] == locator, meta
                report["formats"][ext]={"upload":"passed","parsing":"passed","chunks":len(saved),"embedding":"passed","vector_storage":"passed","retrieval":"passed","locator":meta["source_locator"],"answer":"pending"}

            dupe=requests.post(base+"/documents/upload", files={"file":("renamed.txt",content_for("txt"))}, headers=auth_headers, timeout=30)
            assert dupe.status_code == 409
            report["duplicate"]={"status":dupe.status_code,"existing_document_id":dupe.json()["detail"]["document_id"]}
            listing=requests.get(base+"/documents",headers=auth_headers,timeout=30); listing.raise_for_status()
            assert len(listing.json()["documents"]) == 6
            # Run the real RAG+Ollama flow against a real per-format Chroma
            # collection. This avoids top-five competition between six tiny
            # synthetic files while still exercising actual vector retrieval.
            for ext, (_, question, expected, locator) in FACTS.items():
                saved=json.loads((chunks/(ids[ext]+".json")).read_text(encoding="utf-8"))
                # Re-encode these synthetic QA-only rows with the real model
                # rather than asking Chroma to read HNSW-owned embedding files.
                # Retrieval itself still runs against real Chroma collections.
                vectors=collection.get(where={"document_id":ids[ext]}, include=["documents","metadatas"])
                qa_embeddings=model.encode(vectors["documents"], normalize_embeddings=True).tolist()
                qa_collection=client.get_or_create_collection(name="qa_"+ext+"_"+uuid.uuid4().hex[:8], embedding_function=None)
                qa_collection.upsert(ids=vectors["ids"], embeddings=qa_embeddings, documents=vectors["documents"], metadatas=vectors["metadatas"])
                original_get=rag_service.get_collection
                rag_service.get_collection=lambda: qa_collection
                answer=rag_service.answer_question(question)
                rag_service.get_collection=original_get
                source=next((s for s in answer["retrieved_sources"] if s["filename"] == f"synthetic_{ext}.{ext}"), None)
                citations_valid=answer["citation_status"] in {"valid","not_required"}
                correct=expected.lower() in answer["answer"].lower()
                report["formats"][ext]["answer"]={"correct_content":correct,"citation_status":answer["citation_status"],"filename":source["filename"] if source else None,"source_locator":source["source_locator"] if source else None,"locator_correct":bool(source and source["source_locator"]==locator)}
                if not correct or not citations_valid or answer.get("grounding_status") != "supported_by_verifier" or not source or source["source_locator"] != locator:
                    raise AssertionError(f"QA source/citation mismatch for {ext}: {answer}")
            all_vectors=collection.get(include=["documents","metadatas"])
            all_embeddings=model.encode(all_vectors["documents"], normalize_embeddings=True).tolist()
            all_qa=client.get_or_create_collection(name="qa_all_"+uuid.uuid4().hex[:8], embedding_function=None)
            all_qa.upsert(ids=all_vectors["ids"], embeddings=all_embeddings, documents=all_vectors["documents"], metadatas=all_vectors["metadatas"])
            rag_service.get_collection=lambda: all_qa
            unanswerable=rag_service.answer_question("What is the launch date of Project Zephyr? Give an exact date?")
            rag_service.get_collection=original_get
            report["unanswerable"]={"answer":unanswerable["answer"],"citation_status":unanswerable["citation_status"]}

            # Exercise bounded second-pass retrieval with real MiniLM vectors
            # and a separate collection in the same isolated Chroma database.
            hop_collection=client.get_or_create_collection(name="retrieval_hop_"+uuid.uuid4().hex[:8], embedding_function=None)
            hop_texts=["Project Juniper uses Nimbus Edge Plus (VHS-P411).",
                       "Product VHS-P411 battery life is 21 hours."]
            hop_collection.upsert(ids=["hop_notes","hop_catalog"], documents=hop_texts,
                embeddings=model.encode(hop_texts, normalize_embeddings=True).tolist(),
                metadatas=[{"filename":"juniper.txt","source_locator":"Lines 1-1"},
                           {"filename":"catalog.json","source_locator":"$.products[0]"}])
            hop_result=retrieve("Which device does Project Juniper use, and what is its battery life?", model,
                hop_collection, RetrievalConfig(candidate_count=1, final_context_count=2,
                                                max_multihop_iterations=1))
            hop_sources={x["metadata"]["filename"] for x in hop_result["contexts"]}
            assert hop_result["diagnostics"]["multihop_iterations"] == 1, hop_result
            assert {"juniper.txt","catalog.json"}.issubset(hop_sources), hop_result
            report["bounded_second_pass"]={"status":"passed","iterations":hop_result["diagnostics"]["multihop_iterations"],
                "sources":sorted(hop_sources),"evidence":[x["text"] for x in hop_result["contexts"]]}

            before=set(collection.get(include=[])["ids"])
            deleted_chunk_ids={c["chunk_id"] for c in json.loads((chunks/(ids["txt"]+".json")).read_text(encoding="utf-8"))}
            removed=requests.delete(base+"/documents/"+ids["txt"], headers=auth_headers, timeout=30); removed.raise_for_status()
            after=set(collection.get(include=[])["ids"])
            assert before-after == deleted_chunk_ids and after == before-deleted_chunk_ids
            report["management"]={"listed":len(listing.json()["documents"]),"deleted_vectors":removed.json()["vectors_deleted"],"unrelated_vectors_preserved":len(after)>0}

            # Streamlit startup check against the isolated live API.
            import subprocess, sys
            proc=subprocess.Popen([sys.executable,"-m","streamlit","run",str(Path(__file__).resolve().parents[1]/"frontend.py"),"--server.headless","true","--server.port","8766"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                for _ in range(60):
                    try:
                        ui=requests.get("http://127.0.0.1:8766",timeout=1)
                        if ui.status_code==200: report["streamlit"]={"started":True,"http_status":200}; break
                    except requests.RequestException: time.sleep(.25)
                else: report["streamlit"]={"started":False}
            finally: proc.terminate(); proc.wait(timeout=10)
        finally:
            server.should_exit=True; thread.join(timeout=10); rag_service.get_collection.cache_clear()
            for key, value in previous_auth_env.items():
                if value is None: os.environ.pop(key, None)
                else: os.environ[key] = value
            del collection
            del client
            gc.collect()
            rag_service.get_client.cache_clear()
    print(json.dumps(report, indent=2))


if __name__ == "__main__": main_run()
