"""Renewable ownership leases for PostgreSQL jobs."""

from threading import Event, Thread
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db.models import Job
from app.db.session import SessionLocal


class LeaseLostError(RuntimeError):
    """Raised when a worker no longer owns its job lease."""


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def lease_cutoff(lease_seconds: int, now: datetime | None = None) -> datetime:
    return (now or utcnow()) - timedelta(seconds=lease_seconds)


def assert_lease_owned(
    session: Session,
    job_id: UUID,
    lease_token: UUID | None,
    lease_seconds: int,
    *,
    lock: bool = False,
) -> Job:
    if lease_token is None:
        raise LeaseLostError("Job has no active lease token")

    statement = select(Job).where(
        Job.id == job_id,
        Job.status == "running",
        Job.lease_token == lease_token,
        func.coalesce(Job.heartbeat_at, Job.locked_at) >= lease_cutoff(lease_seconds),
    )
    if lock:
        statement = statement.with_for_update()
    job = session.scalar(statement)
    if job is None:
        raise LeaseLostError("Job lease is no longer owned by this worker")
    return job


def renew_lease(
    session: Session,
    job_id: UUID,
    lease_token: UUID,
    lease_seconds: int,
) -> bool:
    now = utcnow()
    result = session.execute(
        update(Job)
        .where(
            Job.id == job_id,
            Job.status == "running",
            Job.lease_token == lease_token,
            func.coalesce(Job.heartbeat_at, Job.locked_at) >= lease_cutoff(lease_seconds, now),
        )
        .values(heartbeat_at=now)
        .execution_options(synchronize_session=False)
    )
    session.commit()
    return result.rowcount == 1


class LeaseHeartbeat:
    def __init__(
        self,
        job_id: UUID,
        lease_token: UUID,
        lease_seconds: int,
        heartbeat_seconds: int,
    ) -> None:
        self.job_id = job_id
        self.lease_token = lease_token
        self.lease_seconds = lease_seconds
        self.heartbeat_seconds = heartbeat_seconds
        self._stop = Event()
        self._lost = Event()
        self._failure: Exception | None = None
        self._thread = Thread(target=self._run, daemon=True)

    def __enter__(self) -> "LeaseHeartbeat":
        self._thread.start()
        return self

    def __exit__(self, _exc_type, _exc, _traceback) -> None:
        self._stop.set()
        self._thread.join()

    def ensure_owned(self, session: Session, *, lock: bool = False) -> Job:
        if self._lost.is_set():
            raise LeaseLostError("Job lease renewal failed") from self._failure
        return assert_lease_owned(
            session,
            self.job_id,
            self.lease_token,
            self.lease_seconds,
            lock=lock,
        )

    def _run(self) -> None:
        while not self._stop.wait(self.heartbeat_seconds):
            try:
                with SessionLocal() as session:
                    renewed = renew_lease(
                        session,
                        self.job_id,
                        self.lease_token,
                        self.lease_seconds,
                    )
                if not renewed:
                    self._lost.set()
                    return
            except Exception as exc:
                self._failure = exc
                self._lost.set()
                return
