# AI-Powered Document Intelligence System

## Overview

This project uploads and processes PDF, image, spreadsheet and CSV documents, extracts invoice fields, validates results, stores structured records, and provides keyword and semantic search. It also supports manual invoice corrections and reprocessing.

## Problem statement

Assessment scope is invoice document intelligence. The system should accept mixed document formats, extract invoice records, identify validation problems, let operators review corrected records, and make records searchable.

## Implemented features

- Multiple-file upload with magic-byte validation and a 50 MB limit.
- PDF, JPG, PNG, TIFF, XLSX, XLS and CSV reader routing.
- Digital PDF text extraction and OCR through PyMuPDF, Pillow and pytesseract.
- Invoice field extraction using regex fallback.
- Decimal arithmetic and invoice validation.
- Duplicate invoice and total-conflict checks.
- PostgreSQL job queue with atomic claiming, leases, retries and stale-lock recovery.
- Document, invoice, correction, event and search APIs.
- Keyword search using PostgreSQL `tsvector`.
- Semantic search using 384-dimensional pgvector embeddings.
- React upload, document, correction and search screens.
- Nginx reverse proxy with server-side `X-API-Key` injection.

## Technology stack

- Python 3.11, FastAPI, SQLAlchemy 2, Alembic, Pydantic v2
- PostgreSQL 16, pgvector, GIN and HNSW indexes
- PyMuPDF, pytesseract, Pillow, pandas, openpyxl, xlrd
- sentence-transformers `all-MiniLM-L6-v2`
- React 18, TypeScript, Vite, nginx
- Docker Compose
- pytest, pytest-cov, Vitest

## Architecture

See [Architecture](/home/farhanalam/Projects/doc-intel/docs/ARCHITECTURE.md) and [Database Schema](/home/farhanalam/Projects/doc-intel/docs/DATABASE_SCHEMA.md).

The API stores uploads and queues jobs. A separate worker claims jobs atomically, reads pages, persists page text, extracts and validates invoices, and indexes chunks. The frontend calls nginx `/api` routes; nginx adds the API key.

## Prerequisites

- Docker Engine 24 or newer
- Docker Compose v2
- Available ports: 5433, 8000 and 8080
- 8 GB RAM minimum; 16 GB recommended

Python runs in containers. Do not create a host virtual environment.

## Environment setup

Copy the example file:

```bash
cp .env.example .env
```

Change `API_KEY` outside development. Production refuses the development default. Keep `.env` untracked.

## Docker setup

```bash
docker compose up -d --build db
docker compose run --rm api alembic upgrade head
docker compose up -d --build api worker web
```

Published host ports:

- Frontend: `http://127.0.0.1:8080`
- API: `http://127.0.0.1:8000`
- PostgreSQL: `127.0.0.1:5433`

Scale workers:

```bash
docker compose up -d --scale worker=3 worker
```

## API access

FastAPI documentation is disabled. `/health` and `/ready` are unauthenticated.

Send `X-API-Key` with protected requests:

```bash
curl -H "X-API-Key: change-me-dev-key" http://127.0.0.1:8000/documents
```

The nginx frontend proxy adds this header automatically at `/api`.

Main endpoints:

- `POST /documents`
- `GET /documents`
- `GET /documents/{id}`
- `GET /documents/{id}/events`
- `GET /documents/{id}/invoices`
- `POST /documents/{id}/reprocess`
- `GET /invoices/{id}`
- `PATCH /invoices/{id}`
- `GET /search`

## Running tests

Backend:

```bash
docker compose run --rm api pytest -q
docker compose run --rm -e COVERAGE_FILE=/tmp/.coverage api pytest --cov=app --cov-report=term-missing
```

Frontend:

```bash
docker run --rm -v "$PWD/frontend:/app:z" -w /app node:20-alpine sh -c 'npm test && npm run build'
```

See [Test Results](/home/farhanalam/Projects/doc-intel/docs/TEST_RESULTS.md).

## Evaluation

No labeled extraction dataset or benchmark harness has produced measured accuracy or latency. See [Evaluation](/home/farhanalam/Projects/doc-intel/docs/EVALUATION.md).

## Design decisions

- Money is stored and compared with `Decimal`, not floats.
- Missing values remain `None`.
- Text extraction never validates; validation is separate.
- Upload names are UUID-based.
- Reprocessing preserves append-only correction history.
- Search uses PostgreSQL-native indexes.

## Known limitations

- AI LLM providers are interfaces, not a verified extraction pipeline.
- Reader test coverage is narrower than the supported format matrix.
- Scanned PDFs, JPG, PNG and TIFF need broader real-document validation.
- XLS and XLSX reader behavior needs broader multi-sheet and corrupt-file testing.
- Reconciliation is not implemented.
- Frontend is functional but not a complete assessment-grade review UI.
- No measured extraction accuracy or processing latency exists.
- No production walkthrough recording exists.

## Future development

- Finish broader format and OCR verification.
- Add labeled evaluation data and measured metrics.
- Add PDF-to-PDF and PDF-to-Excel reconciliation.
- Benchmark approximately 1,000-page PDFs.
- Expand frontend tests and review workflow.
- Record the walkthrough.

## Walkthrough video

Link added after recording
