import uuid
from datetime import datetime, timedelta, timezone

from app.db.models import Document, Job
from app.db.session import SessionLocal
from app.worker.main import claim_next_job, release_stale_locks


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
        session.commit()
        assert claim_next_job(session) is not None
