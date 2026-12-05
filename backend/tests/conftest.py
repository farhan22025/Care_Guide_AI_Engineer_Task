import os
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client() -> TestClient:
    os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://docint:docint@db:5432/docint")
    from app.api.main import app
    return TestClient(app)
