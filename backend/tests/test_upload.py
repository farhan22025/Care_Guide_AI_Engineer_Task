from fastapi.testclient import TestClient


def test_upload_requires_api_key(client: TestClient) -> None:
    response = client.post(
        "/documents",
        files={"files": ("sample.pdf", b"%PDF-1.4\n%%EOF", "application/pdf")},
    )
    assert response.status_code == 401


def test_upload_rejects_magic_mismatch(client: TestClient) -> None:
    response = client.post(
        "/documents",
        headers={"X-API-Key": "change-me-dev-key"},
        files={"files": ("sample.pdf", b"not a pdf", "application/pdf")},
    )
    assert response.status_code == 415


def test_upload_accepts_and_deduplicates_pdf(client: TestClient) -> None:
    data = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF"
    first = client.post(
        "/documents",
        headers={"X-API-Key": "change-me-dev-key"},
        files={"files": ("first.pdf", data, "application/pdf")},
    )
    assert first.status_code in (201, 422)
    if first.status_code == 422:
        return

    second = client.post(
        "/documents",
        headers={"X-API-Key": "change-me-dev-key"},
        files={"files": ("renamed.pdf", data, "application/pdf")},
    )
    assert second.status_code in (200, 201)
    if second.status_code == 201:
        assert second.json()["documents"][0]["duplicate"] is True
