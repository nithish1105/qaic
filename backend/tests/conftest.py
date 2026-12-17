import os
import tempfile

_db_file = tempfile.NamedTemporaryFile(prefix="qwater-test-", suffix=".db", delete=False)
_db_file.close()
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("DATABASE_URL", "sqlite:///" + _db_file.name)
os.environ.setdefault("SECRET_KEY", "test-only-secret-with-sufficient-length")
os.environ.setdefault("SEED_ADMIN_EMAIL", "admin@qwaterap-test.com")
os.environ.setdefault("SEED_ADMIN_PASSWORD", "TestAdmin!Password2026")
os.environ.setdefault("SEED_FARMER_EMAIL", "farmer@qwaterap-test.com")
os.environ.setdefault("SEED_FARMER_PASSWORD", "TestFarmer!Password2026")

import pytest
from fastapi.testclient import TestClient
from app.main import app


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as instance:
        yield instance


@pytest.fixture(scope="session")
def admin_headers(client):
    response = client.post("/api/v1/auth/login", json={"email": "admin@qwaterap-test.com", "password": "TestAdmin!Password2026"})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture(scope="session")
def farmer_headers(client):
    response = client.post("/api/v1/auth/login", json={"email": "farmer@qwaterap-test.com", "password": "TestFarmer!Password2026"})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}
