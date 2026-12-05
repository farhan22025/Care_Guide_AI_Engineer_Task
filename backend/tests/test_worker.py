import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import delete

from app.db.models import Document, Invoice, Job, ValidationIssue
from app.db.session import SessionLocal
from app.readers.base import PageData
from app.worker.main import claim_next_job, complete_job, process_job, release_stale_locks


def test_two_sessions_claim_different_jobs() -> None:
    job_ids: set[uuid.UUID] = set()
    with SessionLocal() as session:
        for _ in range(2):
            document_id = uuid.uuid4()
            session.add(Document(
                id=document_id,
                sha256=uuid.uuid4().hex,
                filename="test.pdf",
                mime="application/pdf",
                size_bytes=10,
                status="queued",
                pages_done=0,
            ))
            job = Job(document_id=document_id, status="queued", attempts=0)
            session.add(job)
            session.flush()
            job_ids.add(job.id)
        session.commit()

    first_id: uuid.UUID
    with SessionLocal() as first:
        claimed = claim_next_job(first)
        assert claimed is not None
        first_id = claimed.id
    with SessionLocal() as second:
        claimed = claim_next_job(second)
        assert claimed is not None
        assert claimed.id in job_ids
        assert claimed.id != first_id


def test_stale_lock_is_released() -> None:
    with SessionLocal() as session:
        document_id = uuid.uuid4()
        session.add(Document(
            id=document_id,
            sha256=uuid.uuid4().hex,
            filename="stale.pdf",
            mime="application/pdf",
            size_bytes=10,
            status="processing",
            pages_done=0,
        ))
        job = Job(
            document_id=document_id,
            status="running",
            attempts=1,
            locked_at=datetime.now(timezone.utc) - timedelta(minutes=11),
        )
        session.add(job)
        session.commit()
        assert release_stale_locks(session) == 1
        assert job.status == "queued"
        assert job.locked_at is None


def test_complete_job_preserves_needs_review_status() -> None:
    with SessionLocal() as session:
        document = Document(
            sha256=uuid.uuid4().hex,
            filename="review.pdf",
            mime="application/pdf",
            size_bytes=10,
            status="needs_review",
            pages_done=1,
        )
        session.add(document)
        session.flush()
        job = Job(document_id=document.id, status="running", attempts=1)
        session.add(job)
        session.flush()

        complete_job(session, job)

        assert session.get(Document, document.id).status == "needs_review"


def test_process_job_persists_validation_and_review_status(
    tmp_path,
    monkeypatch,
) -> None:
    class FakeReader:
        def read(self):
            yield PageData(
                1,
                "Invoice Number: INV-REVIEW-1\nTotal: 100.00",
                "text",
            )

    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr("app.readers.reader_for", lambda _path, _mime: FakeReader())

    with SessionLocal() as session:
        document = Document(
            sha256=uuid.uuid4().hex,
            filename="review.pdf",
            mime="application/pdf",
            size_bytes=10,
            status="processing",
            pages_done=0,
        )
        session.add(document)
        session.flush()
        (tmp_path / str(document.id)).write_bytes(b"test")
        job = Job(document_id=document.id, status="running", attempts=1)
        session.add(job)
        session.flush()
        document_id = document.id

        process_job(session, job)

        invoice = session.query(Invoice).filter_by(document_id=document_id).one()
        issue_codes = {
            issue.code
            for issue in session.query(ValidationIssue).filter_by(invoice_id=invoice.id)
        }
        assert "MISSING_FIELD" in issue_codes
        assert invoice.confidence == Decimal("0.9")
        assert invoice.review_status == "needs_review"
        assert session.get(Document, document_id).status == "needs_review"

        session.execute(delete(Document).where(Document.id == document_id))
        session.commit()
