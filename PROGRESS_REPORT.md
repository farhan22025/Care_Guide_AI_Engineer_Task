# Project Progress Report

Last updated: 2026-12-05

## Overall status

- Completed: Phases 0-5
- Not started: Phases 6-9

## Phase 0: Environment

- Status: Complete
- Commit: `30ef630` `phase 0: environment`
- Preserved standing rules in `.github/copilot-instructions.md`.
- Added Fedora setup and environment-check scripts.
- Added `REQUIREMENTS.md`, `.env.example`, and project documentation files.
- Verified Docker, Compose, Node.js, npm, disk, and required ports.
- Pulled required Python, PostgreSQL pgvector, Node.js, and nginx images.

## Phase 1: Foundation

- Status: Complete
- Commit: `0702bfa` `phase 1: foundation`
- Added SQLAlchemy models and Alembic migration.
- Added pgvector vector column and HNSW cosine index.
- Added GIN full-text indexes and required btree indexes.
- Added FastAPI health and database-ready endpoints.
- Added pydantic-settings configuration.
- Added API, database, worker, and web compose services.
- Tests: 3 passed against real PostgreSQL.

## Phase 2: Secure upload and job worker

- Status: Complete
- Commit: `8d7696d` `phase 2: secure upload and job worker`
- Added `X-API-Key` authentication.
- Added PDF, JPG, PNG, TIFF, XLSX, XLS, and CSV magic-byte validation.
- Added 50 MB streaming upload limit.
- Added UUID storage names and SHA-256 duplicate detection.
- Added slowapi rate limiting and CORS configuration.
- Added PostgreSQL `FOR UPDATE SKIP LOCKED` queue claiming.
- Added stale-lock release, exponential retry backoff, and three-attempt limit.
- Added processing events and SIGTERM-aware worker shutdown.
- Fixed named-volume permissions for the non-root worker/API user.
- Tests: 8 passed against real PostgreSQL.

## Phase 3: Readers

- Status: Complete
- Commit: `2e2f5c9` `phase 3: readers`
- Added typed PDF, image, TIFF, XLSX, XLS, and CSV readers.
- Added PyMuPDF digital text extraction.
- Added in-memory scanned-PDF OCR fallback below 30 characters per page.
- Added grayscale, deskew, low-DPI upscale, and adaptive-threshold image preprocessing.
- Added 60-second Tesseract timeout and OCR confidence capture.
- Added 100-million-pixel decompression-bomb guard.
- Added spreadsheet header and data-row processing.
- Added immediate worker page persistence and `pages_done` updates.
- Tests: 12 passed against real PostgreSQL.

## Phase 4: Segmentation and extraction

- Status: Complete
- Commit: `a0c457e` `phase 4: segmentation and extraction`
- Added Pydantic `InvoiceData` model using `Decimal` fields.
- Added invoice segment detection by invoice title or changed invoice number.
- Prevented repeating invoice-number labels from starting new segments.
- Added anchored invoice-number extraction and total/subtotal regex fallback.
- Added US and European decimal parsing.
- Added text/OCR grounding issues.
- Added Anthropic/OpenAI provider interface with regex fallback.
- Added invoice and validation-issue worker persistence.
- Added extraction and segmentation tests.
- Tests: 4 extraction tests and 16 tests in the full suite pass in Docker.

## Phase 5: Validation and duplicates

- Status: Complete
- Added validation for required fields, numeric values, negative values, total and line-item reconciliation, dates, and grounding.
- Added Decimal confidence scoring with grounding, OCR-confidence, and error penalties.
- Added normalized duplicate-invoice detection and conflict errors; SHA-256 duplicate-file handling remains at upload.
- Persisted validation issues and retained `needs_review` on completed jobs when required.
- Tests: 32 passed in Docker.

## Phase 6: API, search, and corrections

- Status: Not started

## Phase 7: Frontend

- Status: Not started

## Phase 8: Evaluation

- Status: Not started

## Phase 9: Reconcile, benchmark, and documentation

- Status: Not started
