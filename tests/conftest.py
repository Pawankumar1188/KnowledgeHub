import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def auth_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "test-only-signing-key-0123456789abcdef0123456789")
    monkeypatch.setenv("JWT_EXPIRE_MINUTES", "60")
    monkeypatch.setenv("AUTH_DB_PATH", str(tmp_path / "auth" / "test-users.db"))
    from app.auth_db import init_auth_db
    init_auth_db()
    return {"secret": "test-only-signing-key-0123456789abcdef0123456789",
            "database": tmp_path / "auth" / "test-users.db"}


@pytest.fixture
def admin_client(auth_environment):
    from app import main
    from app.auth import hash_password
    from app.auth_db import create_user

    create_user("testadmin", hash_password("Admin-test-password-123"), "admin")
    client = TestClient(main.app)
    response = client.post("/auth/login", json={
        "username": "testadmin", "password": "Admin-test-password-123"
    })
    assert response.status_code == 200, response.text
    client.headers.update({"Authorization": f"Bearer {response.json()['access_token']}"})
    return client
