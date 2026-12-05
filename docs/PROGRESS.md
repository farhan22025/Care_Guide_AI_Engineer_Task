# Progress

## Phase 0

- Scaffolding restored.
- Environment check passes; Docker, Compose, Node, npm, disk, and required ports were verified.
- Pulled `python:3.11-slim`, `pgvector/pgvector:pg16`, `node:20-alpine`, and `nginx:1.27-alpine`.
- Updated Fedora setup to preserve an already-compatible Node.js/npm installation.

## Phase 1

- Added the SQLAlchemy foundation models, Alembic migration, pgvector/HNSW and GIN indexes, FastAPI health/readiness endpoints, Docker services, and pydantic-settings configuration.
- Phase 1 tests pass against the real PostgreSQL container: 3 passed.

## Phase 2

- Added API-key authentication, magic-byte upload validation, 50 MB streaming limit, UUID storage names, SHA-256 deduplication, rate limiting, and job creation.
- Added PostgreSQL `FOR UPDATE SKIP LOCKED` claiming, stale-lock release, retry backoff, maximum-three-attempt handling, processing events, and SIGTERM-aware worker shutdown.
- Added upload and worker pytest coverage.
- Phase 2 tests pass against the real PostgreSQL container: 8 passed.

## Phase 3

- Added typed PDF, image, TIFF, XLSX, XLS, and CSV readers.
- Added digital/OCR page handling, 60-second OCR timeout, 100-million-pixel decompression guard, spreadsheet row records, and immediate worker page persistence.
- Added reader pytest coverage for digital PDF, CSV, multi-sheet XLSX, and corrupt PDF.
- Phase 3 tests pass against the real PostgreSQL container: 12 passed.

## Phase 4

- Added typed `InvoiceData`, invoice-page segmentation, regex extraction, Decimal parsing, European/US formats, grounding checks, and prompt-injection-safe LLM provider interfaces.
- Added worker persistence of extracted invoices and grounding issues.
- Added extraction and segmentation pytest coverage.
- Fixed segmentation so invoice-number labels do not act as headers, and repeated invoice numbers stay in the same segment.
- Container tests pass: 4 extraction tests and 16 tests in the full suite.
