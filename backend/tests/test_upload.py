from io import BytesIO
import uuid

from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas


def valid_pdf() -> bytes:
    output = BytesIO()
    pdf = canvas.Canvas(output)
    pdf.drawString(72, 720, f"Invoice {uuid.uuid4()}")
    pdf.save()
    return output.getvalue()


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
    data = valid_pdf()
    first = client.post(
        "/documents",
        headers={"X-API-Key": "change-me-dev-key"},
        files={"files": ("first.pdf", data, "application/pdf")},
    )
    assert first.status_code == 201
    first_document = first.json()["documents"][0]
    assert first_document["duplicate"] is False

    second = client.post(
        "/documents",
        headers={"X-API-Key": "change-me-dev-key"},
        files={"files": ("renamed.pdf", data, "application/pdf")},
    )
    assert second.status_code == 201
    second_document = second.json()["documents"][0]
    assert second_document["duplicate"] is True
    assert second_document["id"] == first_document["id"]
