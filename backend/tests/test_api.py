import uuid
from datetime import datetime, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models import (
    Chunk,
    Correction,
    Document,
    Invoice,
    Job,
    LineItem,
    Page,
    ProcessingEvent,
    ValidationIssue,
)
from app.db.session import SessionLocal
from app.search.indexer import index_page
from app.readers.base import PageData
from app.worker.main import complete_job, process_job

API_HEADERS = {"X-API-Key": "change-me-dev-key"}


def add_document(session, status: str, filename: str) -> Document:
    document = Document(
        sha256=uuid.uuid4().hex,
        filename=filename,
        mime="application/pdf",
        size_bytes=100,
        status=status,
        page_count=1,
        pages_done=1,
    )
    session.add(document)
    session.flush()
    return document


def add_invoice(
    session,
    document_id: uuid.UUID,
    *,
    number: str = "INV-API-1",
    supplier: str = "API Test Supplier",
    total: Decimal = Decimal("11.00"),
    invoice_date: str = "2024-01-15",
) -> Invoice:
    invoice = Invoice(
        document_id=document_id,
        page_start=1,
        page_end=1,
        invoice_number=number,
        invoice_date=invoice_date,
        supplier_name=supplier,
        subtotal=Decimal("10.00"),
        tax=Decimal("1.00"),
        total=total,
        confidence=Decimal("0.9"),
        review_status="needs_review",
        source="pdf",
        raw_json={},
    )
    session.add(invoice)
    session.flush()
    return invoice


def test_document_and_invoice_read_endpoints_and_filters(client: TestClient) -> None:
    supplier_marker = f"API Test Supplier {uuid.uuid4().hex}"
    first_invoice_number = f"INV-API-A-{uuid.uuid4().hex}"
    with SessionLocal() as session:
        first = add_document(session, "needs_review", "api-first.pdf")
        second = add_document(session, "needs_review", "api-second.pdf")
        first_invoice = add_invoice(
            session,
            first.id,
            number=first_invoice_number,
            supplier=supplier_marker,
        )
        add_invoice(
            session,
            second.id,
            number=f"INV-API-B-{uuid.uuid4().hex}",
            supplier=supplier_marker,
        )
        session.add(ProcessingEvent(
            document_id=first.id,
            stage="test",
            status="completed",
            detail="API test event",
        ))
        session.add(LineItem(
            invoice_id=first_invoice.id,
            description="Widget",
            quantity=Decimal("1"),
            unit_price=Decimal("10"),
            amount=Decimal("10"),
        ))
        session.add(ValidationIssue(
            invoice_id=first_invoice.id,
            code="MISSING_FIELD",
            severity="error",
            field="supplier_name",
            message="Supplier is missing",
        ))
        session.commit()
        first_id = str(first.id)
        first_invoice_id = str(first_invoice.id)

    response = client.get(
        "/documents",
        headers=API_HEADERS,
        params={
            "status": "needs_review",
            "supplier": supplier_marker,
            "invoice_date_from": "2024-01-01",
            "invoice_date_to": "2024-12-31",
            "limit": 1,
            "offset": 0,
        },
    )
    assert response.status_code == 200
    assert response.json()["total"] == 2
    assert len(response.json()["items"]) == 1

    created_range = client.get(
        "/documents",
        headers=API_HEADERS,
        params={
            "supplier": supplier_marker,
            "created_from": "2000-01-01",
            "created_to": "2999-12-31",
        },
    )
    assert created_range.status_code == 200
    assert created_range.json()["total"] == 2
    assert client.get(
        "/documents",
        headers=API_HEADERS,
        params={"created_from": "2999-01-01"},
    ).json()["total"] == 0
    assert client.get(
        "/documents",
        headers=API_HEADERS,
        params={"created_from": "2024-12-31", "created_to": "2024-01-01"},
    ).status_code == 422

    page_two = client.get(
        "/documents",
        headers=API_HEADERS,
        params={"supplier": supplier_marker, "limit": 1, "offset": 1},
    )
    assert page_two.status_code == 200
    assert page_two.json()["total"] == 2
    assert page_two.json()["items"][0]["id"] != response.json()["items"][0]["id"]

    document = client.get(f"/documents/{first_id}", headers=API_HEADERS)
    assert document.status_code == 200
    assert document.json()["filename"] == "api-first.pdf"

    events = client.get(f"/documents/{first_id}/events", headers=API_HEADERS)
    assert events.status_code == 200
    assert events.json()[0]["detail"] == "API test event"

    invoices = client.get(f"/documents/{first_id}/invoices", headers=API_HEADERS)
    assert invoices.status_code == 200
    assert invoices.json()[0]["line_items"][0]["description"] == "Widget"
    assert invoices.json()[0]["validation_issues"][0]["code"] == "MISSING_FIELD"

    invoice = client.get(f"/invoices/{first_invoice_id}", headers=API_HEADERS)
    assert invoice.status_code == 200
    assert invoice.json()["invoice_number"] == first_invoice_number


def test_api_auth_and_not_found_responses(client: TestClient) -> None:
    missing_id = str(uuid.uuid4())
    assert client.get("/documents").status_code == 401
    assert client.get("/search", params={"q": "missing"}).status_code == 401

    for path in (
        f"/documents/{missing_id}",
        f"/documents/{missing_id}/events",
        f"/documents/{missing_id}/invoices",
        f"/invoices/{missing_id}",
        f"/documents/{missing_id}/reprocess",
    ):
        response = client.get(path, headers=API_HEADERS) if "reprocess" not in path else client.post(
            path,
            headers=API_HEADERS,
        )
        assert response.status_code == 404


def test_invoice_correction_revalidates_without_reindexing_source_chunks(client: TestClient) -> None:
    supplier = f"Correction Supplier {uuid.uuid4().hex}"
    corrected_supplier = f"Corrected Supplier {uuid.uuid4().hex}"
    with SessionLocal() as session:
        document = add_document(session, "needs_review", "correction.pdf")
        invoice = add_invoice(
            session,
            document.id,
            number="INV-CORRECTION",
            supplier=supplier,
            total=Decimal("12.00"),
        )
        page = Page(
            document_id=document.id,
            page_no=1,
            text="Invoice correction searchabletoken",
            method="text",
        )
        session.add(page)
        session.flush()
        index_page(session, page)
        session.commit()
        invoice_id = str(invoice.id)
        document_id = str(document.id)
        original_chunk = session.query(Chunk).filter_by(
            document_id=uuid.UUID(document_id),
        ).one()
        original_chunk_id = original_chunk.id
        original_embedding = original_chunk.embedding

    initial_patch = client.patch(
        f"/invoices/{invoice_id}",
        headers=API_HEADERS,
        json={"total": "13.00"},
    )
    assert initial_patch.status_code == 200
    response = client.patch(
        f"/invoices/{invoice_id}",
        headers=API_HEADERS,
        json={"total": "11.00", "supplier_name": corrected_supplier},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == "11.00"
    assert body["supplier_name"] == corrected_supplier
    assert body["review_status"] == "corrected"
    assert not [issue for issue in body["validation_issues"] if issue["severity"] == "error"]

    with SessionLocal() as session:
        corrections = session.query(Correction).filter_by(
            invoice_id=uuid.UUID(invoice_id),
        ).order_by(Correction.id).all()
        assert [correction.field for correction in corrections] == [
            "total",
            "total",
            "supplier_name",
        ]
        assert corrections[0].old_value == "12.0000"
        assert corrections[0].new_value == "13.00"
        assert corrections[1].old_value == "13.0000"
        assert corrections[1].new_value == "11.00"
        assert all(correction.document_id == uuid.UUID(document_id) for correction in corrections)
        assert all(correction.invoice_key == corrections[0].invoice_key for correction in corrections)
        assert all(correction.invoice_match_number == "INV-CORRECTION" for correction in corrections)
        assert all(correction.page_start == 1 and correction.page_end == 1 for correction in corrections)
        chunk = session.query(Chunk).filter_by(document_id=uuid.UUID(document_id)).one()
        assert chunk.id == original_chunk_id
        assert chunk.embedding == original_embedding
        assert chunk.tsv is not None
        assert session.get(Document, uuid.UUID(document_id)).status == "completed"

    search = client.get(
        "/search",
        headers=API_HEADERS,
        params={"q": "searchabletoken", "supplier": corrected_supplier},
    )
    assert search.status_code == 200
    assert search.json()["total"] == 1
    old_supplier_search = client.get(
        "/search",
        headers=API_HEADERS,
        params={"q": "searchabletoken", "supplier": supplier},
    )
    assert old_supplier_search.status_code == 200
    assert old_supplier_search.json()["total"] == 0


def test_reprocess_clears_derived_data(client: TestClient) -> None:
    with SessionLocal() as session:
        document = add_document(session, "needs_review", "reprocess.pdf")
        invoice = add_invoice(session, document.id, number="INV-REPROCESS")
        session.add_all(
            [
                Page(
                    document_id=document.id,
                    page_no=1,
                    text="Reprocess source page",
                    method="text",
                ),
                LineItem(
                    invoice_id=invoice.id,
                    description="Old item",
                    quantity=Decimal("1"),
                    unit_price=Decimal("2"),
                    amount=Decimal("2"),
                ),
                ValidationIssue(
                    invoice_id=invoice.id,
                    code="MISSING_FIELD",
                    severity="error",
                    field="supplier_name",
                    message="Missing supplier",
                ),
            ]
        )
        session.add(Chunk(
            document_id=document.id,
            page_no=1,
            text="Old chunk",
        ))
        session.add(Job(document_id=document.id, status="done", attempts=1))
        session.commit()
        document_id = str(document.id)

    response = client.post(f"/documents/{document_id}/reprocess", headers=API_HEADERS)
    assert response.status_code == 202
    assert response.json()["status"] == "queued"
    assert response.json()["pages_done"] == 0

    with SessionLocal() as session:
        assert session.query(Page).filter_by(document_id=uuid.UUID(document_id)).count() == 0
        assert session.query(Invoice).filter_by(document_id=uuid.UUID(document_id)).count() == 0
        assert session.query(Chunk).filter_by(document_id=uuid.UUID(document_id)).count() == 0
        job = session.query(Job).filter_by(
            document_id=uuid.UUID(document_id),
            status="queued",
        ).one()
        assert job.status == "queued"

    invalid_state = client.post(f"/documents/{document_id}/reprocess", headers=API_HEADERS)
    assert invalid_state.status_code == 409


def test_reprocess_replays_corrections_and_preserves_history(
    client: TestClient,
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path))

    class FakeReader:
        def read(self):
            yield PageData(
                1,
                "Invoice Number: INV-CORRECTED-REPROCESS\n"
                "Supplier: Restored Supplier\n"
                "Subtotal: 10.00\nTax: 1.00\nTotal: 12.00",
                "text",
            )

    monkeypatch.setattr("app.readers.reader_for", lambda _path, _mime: FakeReader())

    with SessionLocal() as session:
        document = add_document(session, "needs_review", "corrected-reprocess.pdf")
        invoice = add_invoice(
            session,
            document.id,
            number="INV-CORRECTED-REPROCESS",
            supplier=None,
            total=Decimal("12.00"),
        )
        document_id = document.id
        invoice_id = invoice.id
        session.commit()
    (tmp_path / str(document_id)).write_bytes(b"original document")

    correction_response = client.patch(
        f"/invoices/{invoice_id}",
        headers=API_HEADERS,
        json={"total": "11.00"},
    )
    assert correction_response.status_code == 200
    assert correction_response.json()["review_status"] == "needs_review"

    response = client.post(f"/documents/{document_id}/reprocess", headers=API_HEADERS)
    assert response.status_code == 202
    assert response.json()["status"] == "queued"
    assert (tmp_path / str(document_id)).read_bytes() == b"original document"

    with SessionLocal() as session:
        assert session.get(Invoice, invoice_id) is None
        history = session.scalars(
            select(Correction).where(Correction.document_id == document_id)
        ).all()
        assert len(history) == 1
        correction_key = history[0].invoice_key
        assert history[0].invoice_id is None
        assert correction_key is not None
        assert history[0].invoice_match_number == "INV-CORRECTED-REPROCESS"

        job = session.scalar(
            select(Job).where(
                Job.document_id == document_id,
                Job.status == "queued",
            )
        )
        assert job is not None
        job.status = "running"
        job.attempts = 1
        job.locked_at = datetime.now(timezone.utc)
        job.heartbeat_at = job.locked_at
        job.lease_token = uuid.uuid4()
        session.get(Document, document_id).status = "processing"
        session.commit()
        job_id = job.id

    with SessionLocal() as session:
        job = session.get(Job, job_id)
        process_job(session, job, lease_seconds=600)
        complete_job(session, job, lease_seconds=600)

    with SessionLocal() as session:
        corrected = session.scalar(
            select(Invoice).where(Invoice.document_id == document_id)
        )
        assert corrected is not None
        assert corrected.identity_key == correction_key
        assert corrected.total == Decimal("11.00")
        assert corrected.supplier_name == "Restored Supplier"
        assert corrected.review_status == "corrected"
        assert session.get(Document, document_id).status == "completed"
        replayed_history = session.scalars(
            select(Correction).where(Correction.document_id == document_id)
        ).all()
        assert len(replayed_history) == 1
        assert replayed_history[0].invoice_id == corrected.id
        assert replayed_history[0].invoice_key == corrected.identity_key


def test_docs_and_openapi_are_disabled(client: TestClient) -> None:
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404
