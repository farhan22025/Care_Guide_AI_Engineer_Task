# Architecture

## System overview

```mermaid
flowchart LR
    User[Browser] --> Web[Vite build + nginx]
    Web -->|/api proxy| API[FastAPI]
    API --> Upload[(UUID upload storage)]
    API --> DB[(PostgreSQL 16)]
    Worker[Worker process] -->|claim jobs| DB
    Worker --> Upload
    Worker --> Reader[PDF/Image/Spreadsheet readers]
    Reader --> OCR[OCR or digital text]
    OCR --> Segment[Page segmentation]
    Segment --> Extract[Regex extraction]
    Extract --> Validate[Validation and duplicate checks]
    Validate --> DB
    Worker --> Index[Keyword and semantic indexing]
    Index --> DB
    User -->|nginx proxy| Search[Search API]
    Search --> DB
```

## Upload and processing

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API
    participant S as Upload storage
    participant D as PostgreSQL
    participant W as Worker

    C->>A: POST /documents with files
    A->>A: Stream, cap and validate magic bytes
    A->>S: Store under document UUID
    A->>D: Create document and queued job
    W->>D: Claim queued job SKIP LOCKED
    W->>S: Read stored document
    W->>D: Persist pages and progress
    W->>W: Segment, extract and validate
    W->>D: Persist invoices, issues and chunks
    W->>D: Complete or mark needs_review
```

## Search

Keyword search uses `Chunk.tsv` with PostgreSQL `tsvector` and GIN indexes.

Semantic search embeds the query with `all-MiniLM-L6-v2`, computes pgvector cosine distance, and returns matching document chunks.

## Corrections

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API
    participant D as PostgreSQL
    participant W as Worker

    C->>A: PATCH /invoices/{id}
    A->>D: Lock invoice, append correction
    A->>D: Revalidate and update review status
    C->>A: POST /documents/{id}/reprocess
    A->>D: Queue reprocessing and preserve correction history
    W->>D: Freshly extract and validate
    W->>D: Match and replay append-only corrections
```

## Failure and retry

Workers renew leases through heartbeats. Stale running leases revert to queued or failed after the maximum attempt count. Retries use exponential `run_after` delays. A lease token fences stale workers.

## Services

- `db`: PostgreSQL 16 with pgvector
- `api`: FastAPI, Alembic startup migration and upload endpoint
- `worker`: separate scalable job processor
- `web`: nginx static frontend and `/api` proxy
