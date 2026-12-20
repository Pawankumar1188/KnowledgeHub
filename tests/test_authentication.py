import logging
import sqlite3
import time

import jwt
import pytest
from fastapi.testclient import TestClient

from app import document_management, main
from app.auth import hash_password, verify_password
from app.auth_db import create_user, get_user_by_username


def _client_with_token(client, username, password):
    response = client.post("/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return response.json(), {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_password_is_argon2id_hash_and_successful_login_has_safe_response(auth_environment, caplog):
    password = "correct-horse-battery-44"
    create_user("employee", hash_password(password), "user")
    stored = get_user_by_username("employee")
    assert stored["password_hash"] != password
    assert stored["password_hash"].startswith("$argon2id$")
    assert verify_password(password, stored["password_hash"])

    client = TestClient(main.app)
    caplog.set_level(logging.INFO)
    response = client.post("/auth/login", json={"username": "employee", "password": password})
    assert response.status_code == 200
    data = response.json()
    assert data["token_type"] == "bearer"
    assert data["expires_in"] == 3600
    assert data["username"] == "employee" and data["role"] == "user"
    assert "password_hash" not in data and "password" not in data
    assert password not in caplog.text
    assert stored["password_hash"] not in caplog.text

    me = client.get("/auth/me", headers={"Authorization": f"Bearer {data['access_token']}"})
    assert me.status_code == 200
    assert me.json() == {"id": stored["id"], "username": "employee", "role": "user", "is_active": True}


def test_invalid_login_is_generic_and_inactive_account_cannot_login(auth_environment):
    create_user("employee", hash_password("correct-horse-battery-44"), "user")
    create_user("disabled", hash_password("disabled-account-password"), "user", is_active=False)
    client = TestClient(main.app)
    wrong = client.post("/auth/login", json={"username": "employee", "password": "wrong-password"})
    disabled = client.post("/auth/login", json={"username": "disabled", "password": "disabled-account-password"})
    assert wrong.status_code == disabled.status_code == 401
    assert wrong.json()["detail"] == disabled.json()["detail"] == "Invalid username or password."


def test_unauthenticated_api_request_is_rejected(auth_environment):
    response = TestClient(main.app).post("/chat/ask", json={"question": "What is in the documents?"})
    assert response.status_code == 401
    assert response.headers.get("www-authenticate") == "Bearer"


@pytest.mark.parametrize("token_kind", ["expired", "tampered"])
def test_expired_or_tampered_jwt_is_rejected(auth_environment, token_kind):
    user_id = create_user("employee", hash_password("correct-horse-battery-44"), "user")
    if token_kind == "expired":
        now = int(time.time())
        token = jwt.encode({"sub": str(user_id), "iat": now - 120, "exp": now - 60},
                           auth_environment["secret"], algorithm="HS256")
    else:
        client = TestClient(main.app)
        data, _ = _client_with_token(client, "employee", "correct-horse-battery-44")
        head, payload, signature = data["access_token"].split(".")
        signature = ("A" if signature[0] != "A" else "B") + signature[1:]
        token = f"{head}.{payload}.{signature}"
    response = TestClient(main.app).get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_admin_can_upload_and_delete(monkeypatch, tmp_path, admin_client):
    uploads, extracted, chunks, metadata = [tmp_path / name for name in ("uploads", "extracted", "chunks", "metadata")]
    for directory in (uploads, extracted, chunks, metadata):
        directory.mkdir()
    for module in (main, document_management):
        monkeypatch.setattr(module, "UPLOAD_DIR", uploads)
        monkeypatch.setattr(module, "TEXT_DIR", extracted)
        monkeypatch.setattr(module, "CHUNK_DIR", chunks)
        monkeypatch.setattr(module, "METADATA_DIR", metadata)
    monkeypatch.setattr(main, "find_duplicate", lambda *args: None)
    monkeypatch.setattr(main, "index_chunks", lambda rows: len(rows))

    class Collection:
        def get(self, **kwargs):
            return {"ids": ["created-vector"]}

        def delete(self, ids):
            self.deleted = ids

    collection = Collection()
    class Client:
        def list_collections(self): return ["company_knowledge_qwen"]
        def get_collection(self, **kwargs): return collection
    monkeypatch.setattr(document_management, "get_client", lambda: Client())
    uploaded = admin_client.post("/documents/upload", files={"file": ("sample.txt", b"Synthetic account test")})
    assert uploaded.status_code == 200, uploaded.text
    document_id = uploaded.json()["document_id"]
    deleted = admin_client.delete(f"/documents/{document_id}")
    assert deleted.status_code == 200
    assert deleted.json()["vectors_deleted"] == 1


def test_regular_user_can_chat_and_list_but_cannot_upload_or_delete(auth_environment, monkeypatch, tmp_path):
    create_user("reader", hash_password("reader-account-password"), "user")
    client = TestClient(main.app)
    _, headers = _client_with_token(client, "reader", "reader-account-password")
    monkeypatch.setattr(main, "answer_question", lambda question: {"answer": "A safe answer.", "retrieved_sources": []})
    monkeypatch.setattr(document_management, "CHUNK_DIR", tmp_path / "empty-chunks")

    class Collection:
        def get(self, **kwargs):
            return {"ids": []}

    monkeypatch.setattr(document_management, "get_collection", lambda: Collection())
    chat = client.post("/chat/ask", json={"question": "A routine question"}, headers=headers)
    listing = client.get("/documents", headers=headers)
    upload = client.post("/documents/upload", files={"file": ("x.txt", b"text")}, headers=headers)
    deletion = client.delete("/documents/" + "a" * 32, headers=headers)
    assert chat.status_code == 200
    assert listing.status_code == 200 and listing.json()["documents"] == []
    assert upload.status_code == deletion.status_code == 403


def test_current_role_is_read_from_database_and_inactive_token_is_rejected(auth_environment):
    user_id = create_user("employee", hash_password("correct-horse-battery-44"), "user")
    client = TestClient(main.app)
    data, headers = _client_with_token(client, "employee", "correct-horse-battery-44")
    with sqlite3.connect(auth_environment["database"]) as connection:
        connection.execute("UPDATE users SET role = 'admin' WHERE id = ?", (user_id,))
    assert client.get("/auth/me", headers=headers).json()["role"] == "admin"
    with sqlite3.connect(auth_environment["database"]) as connection:
        connection.execute("UPDATE users SET is_active = 0 WHERE id = ?", (user_id,))
    response = client.get("/auth/me", headers=headers)
    assert response.status_code == 401


def test_auth_configuration_fails_closed_when_secret_is_missing(auth_environment, monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "")
    response = TestClient(main.app).post("/auth/login", json={
        "username": "employee", "password": "some-password"
    })
    assert response.status_code == 503
    assert "not configured" in response.json()["detail"]


def test_duplicate_user_creation_does_not_overwrite_existing_account(auth_environment):
    original_hash = hash_password("first-account-password")
    create_user("sameuser", original_hash, "user")
    with pytest.raises(ValueError, match="already exists"):
        create_user("sameuser", hash_password("second-account-password"), "admin")
    assert get_user_by_username("sameuser")["password_hash"] == original_hash
