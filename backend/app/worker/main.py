"""PostgreSQL-backed worker with atomic job claiming."""

import os
import signal
import time
from datetime import datetime, timedelta, timezone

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
        document.status = "completed"
        document.error = None
    session.add(ProcessingEvent(
        document_id=job.document_id,
        stage="job",
        status="completed",
        detail="Document processing completed",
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
            complete_job(session, job)


if __name__ == "__main__":
    run_worker()
