import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import signal
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import delete, select

from app.db.models import Correction, Document, Invoice, Job, Page, ValidationIssue
from app.db.session import SessionLocal
from app.readers.base import PageData
from app.worker.leases import LeaseHeartbeat, LeaseLostError, assert_lease_owned, renew_lease
from app.worker.corrections import replay_document_corrections
from app.worker.main import (
    claim_next_job,
    complete_job,
    process_job,
    release_stale_locks,
    retry_job,
    run_worker,
)


def test_two_sessions_claim_different_jobs() -> None:
    job_ids: list[uuid.UUID] = []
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
            job = Job(
                id=uuid.uuid4(),
                document_id=document_id,
                status="queued",
                attempts=0,
            )
            session.add(job)
            session.flush()
            job_ids.append(job.id)
        session.commit()

    barrier = Barrier(3)

    def claim(job_id: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
        barrier.wait()
        with SessionLocal() as session:
            claimed = claim_next_job(session, job_id=job_id)
            assert claimed is not None
            assert claimed.lease_token is not None
            return claimed.id, claimed.lease_token

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(claim, job_ids[0])
        second = pool.submit(claim, job_ids[1])
        barrier.wait()
        first_id, first_token = first.result()
        second_id, second_token = second.result()
    assert first_id != second_id
    assert first_token != second_token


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
            heartbeat_at=datetime.now(timezone.utc) - timedelta(minutes=11),
            lease_token=uuid.uuid4(),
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
        job.locked_at = datetime.now(timezone.utc)
        job.heartbeat_at = job.locked_at
        job.lease_token = uuid.uuid4()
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
        job.locked_at = datetime.now(timezone.utc)
        job.heartbeat_at = job.locked_at
        job.lease_token = uuid.uuid4()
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


def _running_job(
    session,
    *,
    lease_token: uuid.UUID | None = None,
    age: timedelta = timedelta(),
) -> Job:
    document = Document(
        sha256=uuid.uuid4().hex,
        filename="lease.pdf",
        mime="application/pdf",
        size_bytes=10,
        status="processing",
        pages_done=0,
    )
    session.add(document)
    session.flush()
    now = datetime.now(timezone.utc) - age
    job = Job(
        document_id=document.id,
        status="running",
        attempts=1,
        locked_at=now,
        heartbeat_at=now,
        lease_token=lease_token or uuid.uuid4(),
    )
    session.add(job)
    session.flush()
    return job


def test_lease_heartbeat_renews_and_expired_lease_cannot_renew() -> None:
    with SessionLocal() as session:
        job = _running_job(session)
        session.commit()
        job_id = job.id
        token = job.lease_token
        original_heartbeat = job.heartbeat_at

    with LeaseHeartbeat(job_id, token, lease_seconds=1, heartbeat_seconds=0.05):
        time.sleep(0.15)

    with SessionLocal() as session:
        renewed = session.get(Job, job_id)
        assert renewed.heartbeat_at > original_heartbeat
        renewed.heartbeat_at = datetime.now(timezone.utc) - timedelta(seconds=2)
        session.commit()
        assert not renew_lease(session, job_id, token, lease_seconds=1)


def test_expired_lease_is_requeued_with_a_new_fencing_token() -> None:
    with SessionLocal() as session:
        job = _running_job(session, age=timedelta(seconds=5))
        session.commit()
        job_id = job.id
        old_token = job.lease_token

    with SessionLocal() as session:
        assert release_stale_locks(session, lease_seconds=1) >= 1
        recovered = session.get(Job, job_id)
        assert recovered.status == "queued"
        assert recovered.lease_token is None
        assert recovered.run_after is not None
        assert recovered.run_after > datetime.now(timezone.utc)
        assert recovered.lease_token != old_token


def test_old_worker_cannot_write_after_new_worker_takes_lease() -> None:
    worker_a_token = uuid.uuid4()
    with SessionLocal() as session:
        job = _running_job(session, lease_token=worker_a_token)
        session.commit()
        job_id = job.id

    worker_b_token = uuid.uuid4()
    with SessionLocal() as session:
        job = session.get(Job, job_id)
        job.lease_token = worker_b_token
        job.heartbeat_at = datetime.now(timezone.utc)
        session.commit()

    with SessionLocal() as session:
        try:
            assert_lease_owned(session, job_id, worker_a_token, lease_seconds=60, lock=True)
        except LeaseLostError:
            pass
        else:
            raise AssertionError("Worker A retained ownership after Worker B fenced its lease")
        assert_lease_owned(session, job_id, worker_b_token, lease_seconds=60)


def test_completion_rejects_an_expired_or_replaced_lease() -> None:
    worker_a_token = uuid.uuid4()
    with SessionLocal() as session:
        job = _running_job(session, lease_token=worker_a_token)
        session.commit()
        job_id = job.id

    with SessionLocal() as session:
        job = session.get(Job, job_id)
        job.lease_token = uuid.uuid4()
        job.heartbeat_at = datetime.now(timezone.utc)
        session.commit()

    with SessionLocal() as session:
        stale_job = Job(
            id=job_id,
            document_id=job.document_id,
            status="running",
            attempts=1,
            lease_token=worker_a_token,
        )
        try:
            complete_job(session, stale_job, lease_seconds=60)
        except LeaseLostError:
            pass
        else:
            raise AssertionError("Stale worker completed a job owned by another token")


def test_retry_releases_only_the_current_lease_owner() -> None:
    with SessionLocal() as session:
        job = _running_job(session)
        session.commit()
        job_id = job.id
        token = job.lease_token

    with SessionLocal() as session:
        retry_job(session, Job(id=job_id, document_id=job.document_id, lease_token=token), "test failure", 60)

    with SessionLocal() as session:
        retried = session.get(Job, job_id)
        assert retried.status == "queued"
        assert retried.attempts == 1
        assert retried.lease_token is None
        assert retried.run_after > datetime.now(timezone.utc)


def test_expired_worker_cannot_persist_page(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path))
    worker_a_token = uuid.uuid4()
    with SessionLocal() as session:
        job = _running_job(session, lease_token=worker_a_token)
        document_id = job.document_id
        job_id = job.id
        (tmp_path / str(document_id)).write_bytes(b"test")
        session.commit()

    with SessionLocal() as session:
        current = session.get(Job, job_id)
        current.lease_token = uuid.uuid4()
        current.heartbeat_at = datetime.now(timezone.utc)
        session.commit()

    stale_job = Job(
        id=job_id,
        document_id=document_id,
        status="running",
        attempts=1,
        lease_token=worker_a_token,
    )
    with SessionLocal() as session:
        with pytest.raises(LeaseLostError):
            process_job(session, stale_job, lease_seconds=60)

    with SessionLocal() as session:
        assert session.query(Page).filter_by(document_id=document_id).count() == 0
        session.execute(delete(Document).where(Document.id == document_id))
        session.commit()


def test_sigterm_during_active_job_allows_worker_to_finish(monkeypatch, tmp_path) -> None:
    signal_handlers: dict[int, object] = {}
    monkeypatch.setattr(
        "app.worker.main.signal.signal",
        lambda signum, handler: signal_handlers.__setitem__(signum, handler),
    )
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path))

    class SignalReader:
        def read(self):
            signal_handlers[signal.SIGTERM](signal.SIGTERM, None)
            yield PageData(1, "Invoice Number: INV-SIGTERM-1\nTotal: 100.00", "text")

    monkeypatch.setattr("app.readers.reader_for", lambda _path, _mime: SignalReader())

    document_id = uuid.uuid4()
    job_id = uuid.uuid4()
    with SessionLocal() as session:
        session.add(Document(
            id=document_id,
            sha256=uuid.uuid4().hex,
            filename="sigterm.pdf",
            mime="application/pdf",
            size_bytes=10,
            status="queued",
            pages_done=0,
        ))
        session.add(Job(
            id=job_id,
            document_id=document_id,
            status="queued",
            attempts=0,
        ))
        session.commit()
    (tmp_path / str(document_id)).write_bytes(b"test")

    run_worker(poll_seconds=0.01, job_id=job_id)

    with SessionLocal() as session:
        assert session.get(Job, job_id).status == "done"
        assert session.get(Document, document_id).status in ("completed", "needs_review")
        session.execute(delete(Document).where(Document.id == document_id))
        session.commit()


def test_correction_replay_is_ordered_and_idempotent() -> None:
    invoice_number = f"INV-REPLAY-{uuid.uuid4().hex}"
    with SessionLocal() as session:
        document = Document(
            sha256=uuid.uuid4().hex,
            filename="correction-replay.pdf",
            mime="application/pdf",
            size_bytes=10,
            status="processing",
            pages_done=1,
        )
        session.add(document)
        session.flush()
        invoice = Invoice(
            document_id=document.id,
            page_start=1,
            page_end=1,
            invoice_number=invoice_number,
            supplier_name="Original Supplier",
            subtotal=Decimal("10.00"),
            tax=Decimal("1.00"),
            total=Decimal("12.00"),
            confidence=Decimal("0.8"),
            review_status="needs_review",
            source="pdf",
            raw_json={},
        )
        session.add(invoice)
        session.flush()
        key = uuid.uuid4()
        for field, old_value, new_value in (
            ("total", "12.0000", "13.00"),
            ("total", "13.00", "11.00"),
            ("supplier_name", "Original Supplier", "Replay Supplier"),
        ):
            session.add(Correction(
                document_id=document.id,
                invoice_key=key,
                invoice_match_number=invoice_number,
                page_start=1,
                page_end=1,
                field=field,
                old_value=old_value,
                new_value=new_value,
            ))
        document_id = document.id
        invoice_id = invoice.id
        session.commit()

    with SessionLocal() as session:
        applied, manual = replay_document_corrections(session, document_id)
        assert applied == 3
        assert not manual
        session.commit()

    with SessionLocal() as session:
        invoice = session.get(Invoice, invoice_id)
        assert invoice.identity_key == key
        assert invoice.total == Decimal("11.00")
        assert invoice.supplier_name == "Replay Supplier"
        assert invoice.review_status == "corrected"
        assert session.get(Document, document_id).status == "completed"
        assert not [
            issue for issue in session.query(ValidationIssue).filter_by(invoice_id=invoice_id)
            if issue.severity == "error"
        ]
        applied_again, manual_again = replay_document_corrections(session, document_id)
        assert applied_again == 3
        assert not manual_again
        session.commit()

    with SessionLocal() as session:
        assert session.get(Invoice, invoice_id).total == Decimal("11.00")
        session.execute(delete(Document).where(Document.id == document_id))
        session.commit()


def test_ambiguous_correction_target_requires_manual_review() -> None:
    invoice_number = f"INV-AMBIGUOUS-{uuid.uuid4().hex}"
    with SessionLocal() as session:
        document = Document(
            sha256=uuid.uuid4().hex,
            filename="ambiguous-correction.pdf",
            mime="application/pdf",
            size_bytes=10,
            status="processing",
            pages_done=1,
        )
        session.add(document)
        session.flush()
        for start_page, end_page in ((1, 1), (1, 1)):
            session.add(Invoice(
                document_id=document.id,
                page_start=start_page,
                page_end=end_page,
                invoice_number=invoice_number,
                supplier_name="Ambiguous Supplier",
                subtotal=Decimal("10.00"),
                tax=Decimal("1.00"),
                total=Decimal("12.00"),
                confidence=Decimal("0.8"),
                review_status="needs_review",
                source="pdf",
                raw_json={},
            ))
        session.add(Correction(
            document_id=document.id,
            invoice_key=uuid.uuid4(),
            invoice_match_number=invoice_number,
            page_start=1,
            page_end=1,
            field="total",
            old_value="12.0000",
            new_value="11.00",
        ))
        document_id = document.id
        session.commit()

    with SessionLocal() as session:
        applied, manual = replay_document_corrections(session, document_id)
        assert applied == 0
        assert manual
        assert session.get(Document, document_id).status == "needs_review"
        assert all(
            invoice.total == Decimal("12.00")
            for invoice in session.scalars(
                select(Invoice).where(Invoice.document_id == document_id)
            ).all()
        )
        session.execute(delete(Document).where(Document.id == document_id))
        session.commit()
