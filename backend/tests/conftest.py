import os
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://docint:docint@db:5432/docint")
os.environ.setdefault("API_KEY", "change-me-dev-key")
os.environ.setdefault("MAX_UPLOAD_MB", "50")
os.environ.setdefault("UPLOAD_DIR", "/tmp/docint-test-uploads")


@pytest.fixture
def client() -> TestClient:
    from app.api.main import app
    return TestClient(app)
