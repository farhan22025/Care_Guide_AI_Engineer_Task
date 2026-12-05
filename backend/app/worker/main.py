"""PostgreSQL-backed worker with atomic job claiming."""

import os
import signal
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select

from app.db.models import Document, Job, ProcessingEvent
from app.db.session import SessionLocal

MAX_ATTEMPTS = 3
STALE_AFTER = timedelta(minutes=10)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def release_stale_locks(session) -> int:
    cutoff = utcnow() - STALE_AFTER
    jobs = session.scalars(
        select(Job).where(Job.status == "running", Job.locked_at.is_not(None), Job.locked_at < cutoff)
    ).all()
    for job in jobs:
        job.status = "queued"
        job.locked_at = None
        job.run_after = None
    return len(jobs)


def claim_next_job(session) -> Job | None:
    release_stale_locks(session)
    now = utcnow()
    query = (
        select(Job)
        .where(
            Job.status == "queued",
            (Job.run_after.is_(None) | (Job.run_after <= now)),
            Job.attempts < MAX_ATTEMPTS,
        )
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    job = session.scalars(query).first()
    if job is None:
        return None
    job.status = "running"
    job.attempts += 1
    job.locked_at = now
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


def retry_job(session, job: Job, error: str) -> None:
    job.attempts = max(job.attempts, 1)
    if job.attempts >= MAX_ATTEMPTS:
        job.status = "failed"
        job.locked_at = None
        job.error = error
        job.run_after = None
        document = session.get(Document, job.document_id)
        if document is not None:
            document.status = "failed"
            document.error = error
    else:
        delay = 2 ** (job.attempts - 1)
        job.status = "queued"
        job.locked_at = None
        job.run_after = utcnow() + timedelta(seconds=delay)
        job.error = error
    session.add(ProcessingEvent(
        document_id=job.document_id,
        stage="job",
        status="failed" if job.status == "failed" else "queued",
        detail="Job will retry" if job.status == "queued" else "Maximum retries reached",
    ))
    session.commit()


def complete_job(session, job: Job) -> None:
    job.status = "done"
    job.locked_at = None
    job.error = None
    document = session.get(Document, job.document_id)
    if document is not None:
        if document.status != "needs_review":
            document.status = "completed"
        document.error = None
    session.add(ProcessingEvent(
        document_id=job.document_id,
        stage="job",
        status="completed",
        detail="Document processing completed",
    ))
    session.commit()


def process_job(session, job: Job) -> None:
    document = session.get(Document, job.document_id)
    if document is None:
        raise RuntimeError("Document not found")

    from app.readers import reader_for
    from app.db.models import Page
    import os
    from app.core.config import Settings

    path = os.path.join(Settings().upload_dir, str(document.id))
    if not os.path.isfile(path):
        raise RuntimeError("Stored document not found")

    reader = reader_for(path, document.mime)
    page_count = 0
    collected_pages = []
    for page in reader.read():
        session.add(Page(
            document_id=document.id,
            page_no=page.page_no,
            text=page.text,
            method=page.method,
            ocr_conf=page.ocr_conf,
        ))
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
    document.page_count = page_count
    document.pages_done = page_count
    session.commit()

    if collected_pages:
        from app.segment.segmenter import segment_pages
        from app.extract.regex_extractor import regex_extract
        from app.db.models import Invoice, LineItem, ValidationIssue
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
        session.commit()


def run_worker(poll_seconds: float = 1.0) -> None:
    stopping = False

    def stop_handler(_signum, _frame) -> None:
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop_handler)
    signal.signal(signal.SIGINT, stop_handler)

    while not stopping:
        with SessionLocal() as session:
            job = claim_next_job(session)
            if job is None:
                time.sleep(poll_seconds)
                continue
            try:
                with SessionLocal() as session:
                    process_job(session, job)
                    complete_job(session, job)
            except Exception as exc:
                with SessionLocal() as session:
                    retry_job(session, job, str(exc))


if __name__ == "__main__":
    run_worker()
