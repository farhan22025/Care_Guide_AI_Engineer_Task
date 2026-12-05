from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from sqlalchemy import text
import hashlib
import uuid
from pathlib import Path

from app.api.dependencies import require_api_key
from app.api.routes import documents as document_routes
from app.api.routes import invoices as invoice_routes
from app.api.routes import search as search_routes
from app.core.config import Settings
from app.db.session import SessionLocal
from app.db.models import Document, Job, ProcessingEvent

settings = Settings()
app = FastAPI(
    title="AI-Powered Document Intelligence",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
limiter = Limiter(key_func=get_remote_address, default_limits=[settings.rate_limit])
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

if settings.env.lower() == "production" and settings.api_key == "change-me-dev-key":
    raise RuntimeError("Production API key must not equal the development default")

app.include_router(document_routes.router)
app.include_router(invoice_routes.router)
app.include_router(search_routes.router)


def detect_mime(data: bytes) -> str | None:
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"II*\x00") or data.startswith(b"MM\x00*"):
        return "image/tiff"
    if data.startswith(b"PK\x03\x04"):
        return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    if data.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return "application/vnd.ms-excel"
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if b"\x00" not in data and len(data) > 0:
        return "text/csv"
    return None


def count_pages(data: bytes, mime: str) -> int | None:
    if mime == "application/pdf":
        import fitz
        with fitz.open(stream=data, filetype="pdf") as pdf:
            if pdf.needs_pass:
                raise HTTPException(status_code=422, detail="Encrypted PDF")
            return pdf.page_count
    if mime == "image/tiff":
        from PIL import Image
        from io import BytesIO
        Image.MAX_IMAGE_PIXELS = 100_000_000
        with Image.open(BytesIO(data)) as image:
            try:
                return image.n_frames
            except Exception:
                return 1
    return None


def filename_mime_matches(filename: str | None, mime: str) -> bool:
    if not filename:
        return True
    suffix = Path(filename).suffix.lower()
    expected = {
        ".pdf": "application/pdf",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".tif": "image/tiff",
        ".tiff": "image/tiff",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".xls": "application/vnd.ms-excel",
        ".csv": "text/csv",
    }.get(suffix)
    return expected is None or expected == mime


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, str]:
    with SessionLocal() as session:
        session.execute(text("SELECT 1"))
    return {"status": "ready"}


@app.post("/documents", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_api_key)])
@limiter.limit(settings.rate_limit)
async def upload_documents(request: Request, files: list[UploadFile] = File(...)) -> dict:
    limit_bytes = settings.max_upload_mb * 1024 * 1024
    results: list[dict] = []

    for upload in files:
        chunks: list[bytes] = []
        size = 0
        digest = hashlib.sha256()
        try:
            while chunk := await upload.read(1024 * 1024):
                size += len(chunk)
                if size > limit_bytes:
                    raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Upload too large")
                digest.update(chunk)
                chunks.append(chunk)
        finally:
            await upload.close()

        data = b"".join(chunks)
        mime = detect_mime(data)
        if mime is None:
            raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="Unsupported file type")
        if not filename_mime_matches(upload.filename, mime):
            raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="File content does not match type")

        if mime == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet":
            from io import BytesIO
            import zipfile
            try:
                with zipfile.ZipFile(BytesIO(data)) as archive:
                    if "[Content_Types].xml" not in archive.namelist():
                        raise HTTPException(status_code=415, detail="Unsupported file type")
            except zipfile.BadZipFile:
                raise HTTPException(status_code=415, detail="Unsupported file type")

        try:
            page_count = count_pages(data, mime)
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=422, detail="Unreadable document") from exc
        if page_count is not None and page_count > settings.max_pages:
            raise HTTPException(status_code=422, detail="Document page count exceeds limit")

        sha256 = digest.hexdigest()
        with SessionLocal() as session:
            existing = session.query(Document).filter(Document.sha256 == sha256).one_or_none()
            if existing is not None:
                results.append({
                    "id": str(existing.id),
                    "status": existing.status,
                    "sha256": sha256,
                    "duplicate": True,
                })
                continue

            document_id = uuid.uuid4()
            upload_dir = Path(settings.upload_dir)
            upload_dir.mkdir(parents=True, exist_ok=True)
            stored_path = upload_dir / f"{document_id}"
            stored_path.write_bytes(data)

            document = Document(
                id=document_id,
                sha256=sha256,
                filename=upload.filename or "document",
                mime=mime,
                size_bytes=size,
                status="queued",
                page_count=page_count,
                pages_done=0,
            )
            job = Job(document_id=document_id, status="queued", attempts=0)
            session.add(document)
            session.add(job)
            session.flush()
            session.add(ProcessingEvent(
                document_id=document_id,
                stage="upload",
                status="completed",
                detail="Document stored and job queued",
            ))
            session.commit()
            results.append({
                "id": str(document_id),
                "status": "queued",
                "sha256": sha256,
                "duplicate": False,
            })

    return {"documents": results}
