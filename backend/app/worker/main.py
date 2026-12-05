"""PostgreSQL-backed worker with atomic job claiming."""

import os
import signal
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from threading import Event
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select

from app.db.models import (
    Chunk,
    Document,
    Invoice,
    Job,
    LineItem,
    Page,
    ProcessingEvent,
    ValidationIssue,
)
from app.db.session import SessionLocal
from app.core.config import Settings
from app.worker.corrections import replay_document_corrections
from app.worker.leases import LeaseHeartbeat, LeaseLostError, assert_lease_owned, lease_cutoff

MAX_ATTEMPTS = 3


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def release_stale_locks(session, lease_seconds: int | None = None) -> int:
    lease_seconds = lease_seconds or Settings().job_lease_seconds
    jobs = session.scalars(
        select(Job)
        .where(
            Job.status == "running",
            func.coalesce(Job.heartbeat_at, Job.locked_at) < lease_cutoff(lease_seconds),
        )
    ).all()
    for job in jobs:
        document = session.get(Document, job.document_id)
        job.locked_at = None
        job.heartbeat_at = None
        job.lease_token = None
        if job.attempts >= MAX_ATTEMPTS:
            job.status = "failed"
            job.error = "Worker lease expired after maximum attempts"
            job.run_after = None
            if document is not None:
                document.status = "failed"
                document.error = job.error
        else:
            job.status = "queued"
            job.run_after = utcnow() + timedelta(seconds=2 ** max(job.attempts - 1, 0))
            if document is not None:
                document.status = "queued"
    return len(jobs)


def claim_next_job(
    session,
    lease_seconds: int | None = None,
    job_id: UUID | None = None,
) -> Job | None:
    settings = Settings()
    lease_seconds = lease_seconds or settings.job_lease_seconds
    released = release_stale_locks(session, lease_seconds)
    now = utcnow()
    query = (
        select(Job)
        .where(
            Job.status == "queued",
            (Job.run_after.is_(None) | (Job.run_after <= now)),
            Job.attempts < MAX_ATTEMPTS,
        )
        .with_for_update(skip_locked=True)
        .order_by(Job.run_after.nullsfirst(), Job.id)
        .limit(1)
    )
    if job_id is not None:
        query = query.where(Job.id == job_id)
    job = session.scalars(query).first()
    if job is None:
        if released:
            session.commit()
        return None
    job.status = "running"
    job.attempts += 1
    job.locked_at = now
    job.heartbeat_at = now
    job.lease_token = uuid4()
    document = session.get(Document, job.document_id)
    if document is not None:
        document.status = "processing"
    session.add(ProcessingEvent(
        document_id=job.document_id,
        stage="job",
        status="started",
        detail="Worker claimed job",
    ))
    session.commit()
    return job


def retry_job(
    session,
    job: Job,
    error: str,
    lease_seconds: int | None = None,
) -> None:
    lease_seconds = lease_seconds or Settings().job_lease_seconds
    owned_job = assert_lease_owned(
        session,
        job.id,
        job.lease_token,
        lease_seconds,
        lock=True,
    )
    owned_job.attempts = max(owned_job.attempts, 1)
    if owned_job.attempts >= MAX_ATTEMPTS:
        owned_job.status = "failed"
        owned_job.error = error
        owned_job.run_after = None
        document = session.get(Document, owned_job.document_id)
        if document is not None:
            document.status = "failed"
            document.error = error
    else:
        delay = 2 ** (owned_job.attempts - 1)
        owned_job.status = "queued"
        owned_job.run_after = utcnow() + timedelta(seconds=delay)
        owned_job.error = error
    owned_job.locked_at = None
    owned_job.heartbeat_at = None
    owned_job.lease_token = None
    session.add(ProcessingEvent(
        document_id=owned_job.document_id,
        stage="job",
        status="failed" if owned_job.status == "failed" else "queued",
        detail="Job will retry" if owned_job.status == "queued" else "Maximum retries reached",
    ))
    session.commit()


def complete_job(session, job: Job, lease_seconds: int | None = None) -> None:
    lease_seconds = lease_seconds or Settings().job_lease_seconds
    owned_job = assert_lease_owned(
        session,
        job.id,
        job.lease_token,
        lease_seconds,
        lock=True,
    )
    owned_job.status = "done"
    owned_job.locked_at = None
    owned_job.heartbeat_at = None
    owned_job.lease_token = None
    owned_job.error = None
    document = session.get(Document, owned_job.document_id)
    if document is not None:
        if document.status != "needs_review":
            document.status = "completed"
        document.error = None
    session.add(ProcessingEvent(
        document_id=owned_job.document_id,
        stage="job",
        status="completed",
        detail="Document processing completed",
    ))
    session.commit()


def process_job(
    session,
    job: Job,
    lease_seconds: int | None = None,
) -> None:
    lease_seconds = lease_seconds or Settings().job_lease_seconds
    assert_lease_owned(session, job.id, job.lease_token, lease_seconds)
    document = session.get(Document, job.document_id)
    if document is None:
        raise RuntimeError("Document not found")

    from app.readers import reader_for
    from app.search.indexer import index_page
    import os
    path = os.path.join(Settings().upload_dir, str(document.id))
    if not os.path.isfile(path):
        raise RuntimeError("Stored document not found")

    assert_lease_owned(
        session,
        job.id,
        job.lease_token,
        lease_seconds,
        lock=True,
    )
    session.execute(delete(Chunk).where(Chunk.document_id == document.id))
    session.execute(delete(Page).where(Page.document_id == document.id))
    session.execute(delete(Invoice).where(Invoice.document_id == document.id))
    document.pages_done = 0
    session.commit()

    reader = reader_for(path, document.mime)
    page_count = 0
    collected_pages = []
    for page in reader.read():
        assert_lease_owned(
            session,
            job.id,
            job.lease_token,
            lease_seconds,
            lock=True,
        )
        page_record = Page(
            document_id=document.id,
            page_no=page.page_no,
            text=page.text,
            method=page.method,
            ocr_conf=page.ocr_conf,
        )
        session.add(page_record)
        session.flush()
        index_page(session, page_record)
        page_count = max(page_count, page.page_no)
        document.pages_done = page_count
        session.add(ProcessingEvent(
            document_id=document.id,
            stage="page",
            status="progress",
            detail=f"Processed page {page.page_no}",
        ))
        session.commit()
        collected_pages.append(page)
    assert_lease_owned(
        session,
        job.id,
        job.lease_token,
        lease_seconds,
        lock=True,
    )
    document.page_count = page_count
    document.pages_done = page_count
    session.commit()

    if collected_pages:
        from app.segment.segmenter import segment_pages
        from app.extract.regex_extractor import regex_extract
        from app.validate.duplicates import duplicate_invoice_issue
        from app.validate.validator import calculate_confidence, validate_invoice

        source = "sheet_row" if document.mime in (
            "text/csv",
            "application/vnd.ms-excel",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ) else "pdf"
        if document.mime.startswith("image/"):
            source = "image"

        for segment in segment_pages(collected_pages):
            assert_lease_owned(
                session,
                job.id,
                job.lease_token,
                lease_seconds,
                lock=True,
            )
            method = "ocr" if "ocr" in segment.methods else "text"
            invoice_data, extraction_issues, _warnings = regex_extract(segment.text, method)
            invoice = Invoice(
                document_id=document.id,
                page_start=segment.page_start,
                page_end=segment.page_end,
                invoice_number=invoice_data.invoice_number,
                invoice_date=invoice_data.invoice_date,
                supplier_name=invoice_data.supplier_name,
                customer_name=invoice_data.customer_name,
                subtotal=invoice_data.subtotal,
                tax=invoice_data.tax,
                total=invoice_data.total,
                currency=invoice_data.currency,
                confidence=Decimal("0"),
                review_status="needs_review",
                source=source,
                raw_json=invoice_data.model_dump(mode="json"),
            )
            session.add(invoice)
            session.flush()

            page_confidences = [
                page.ocr_conf
                for page in collected_pages
                if segment.page_start <= page.page_no <= segment.page_end
                and page.method == "ocr"
            ]
            issues = validate_invoice(
                invoice_data,
                session.scalars(
                    select(LineItem).where(LineItem.invoice_id == invoice.id)
                ).all(),
                extraction_issues,
            )
            duplicate_issue = duplicate_invoice_issue(session, invoice)
            if duplicate_issue is not None:
                issues.append(duplicate_issue)

            invoice.confidence = calculate_confidence(invoice_data, issues, page_confidences)
            has_errors = any(issue.severity == "error" for issue in issues)
            invoice.review_status = (
                "needs_review"
                if has_errors or invoice.confidence < Decimal("0.6")
                else "ok"
            )
            if invoice.review_status == "needs_review":
                document.status = "needs_review"

            for issue in issues:
                session.add(ValidationIssue(
                    invoice_id=invoice.id,
                    code=issue.code,
                    severity=issue.severity,
                    field=issue.field,
                    message=issue.message,
                ))
    assert_lease_owned(
        session,
        job.id,
        job.lease_token,
        lease_seconds,
        lock=True,
    )
    replayed_count, manual_review = replay_document_corrections(session, document.id)
    if replayed_count or manual_review:
        session.add(ProcessingEvent(
            document_id=document.id,
            stage="correction_replay",
            status="manual_review" if manual_review else "completed",
            detail=(
                "Some saved corrections could not be matched; manual review required"
                if manual_review
                else f"Reapplied {replayed_count} saved corrections"
            ),
        ))
    session.commit()


def run_worker(poll_seconds: float = 1.0, job_id: UUID | None = None) -> None:
    stopping = Event()
    settings = Settings()

    def stop_handler(_signum, _frame) -> None:
        stopping.set()

    signal.signal(signal.SIGTERM, stop_handler)
    signal.signal(signal.SIGINT, stop_handler)

    while not stopping.is_set():
        with SessionLocal() as session:
            job = claim_next_job(session, settings.job_lease_seconds, job_id)
        if job is None:
            stopping.wait(poll_seconds)
            continue
        if job.lease_token is None:
            raise RuntimeError("Claimed job has no lease token")
        try:
            with LeaseHeartbeat(
                job.id,
                job.lease_token,
                settings.job_lease_seconds,
                settings.job_heartbeat_seconds,
            ):
                with SessionLocal() as session:
                    process_job(session, job, settings.job_lease_seconds)
                with SessionLocal() as session:
                    complete_job(session, job, settings.job_lease_seconds)
        except LeaseLostError:
            continue
        except Exception as exc:
            try:
                with SessionLocal() as session:
                    retry_job(session, job, str(exc), settings.job_lease_seconds)
            except LeaseLostError:
                continue


if __name__ == "__main__":
    run_worker()
