# Test Results

Execution date: 2026-12-05.

## Backend tests

Command:

```bash
docker compose run --rm api pytest -q
```

Result: 48 passed, 3 warnings.

Coverage command:

```bash
docker compose run --rm -e COVERAGE_FILE=/tmp/.coverage api pytest --cov=app --cov-report=term-missing
```

Result: 48 passed. Total measured coverage: 82%.

Warnings:

- FastAPI OpenTelemetry telemetry deprecation warning.
- PyMuPDF import future warning.
- pytest cache directory permission warning in the container.

## Integration coverage

Tests use the real PostgreSQL 16 container and cover:

- Upload and magic-byte validation
- PostgreSQL job claiming and leases
- Digital PDF, CSV, XLSX and corrupt-PDF readers
- Extraction and grounding
- Validation and duplicate detection
- API reads, filters, corrections and reprocessing
- Keyword and semantic search
- Migration schema

## Frontend verification

Command:

```bash
docker run --rm -v "$PWD/frontend:/app:z" -w /app node:20-alpine sh -c 'npm test && npm run build'
```

Result: 1 Vitest test passed and production build succeeded.

The current frontend test is a shell-level module smoke test, not end-to-end browser coverage.

## Untested areas

- Real OCR accuracy across varied scanned documents
- XLS/XLS and multi-sheet edge cases beyond existing fixtures
- 1,000-page PDF performance
- PDF-to-PDF reconciliation
- PDF-to-Excel reconciliation
- Browser upload and correction workflow end to end
- Production API-key rotation
