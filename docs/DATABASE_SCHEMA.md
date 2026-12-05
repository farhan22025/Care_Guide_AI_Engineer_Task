# Database Schema

## ER diagram

```mermaid
erDiagram
    DOCUMENTS ||--o{ PAGES : has
    DOCUMENTS ||--o{ INVOICES : has
    DOCUMENTS ||--o{ PROCESSING_EVENTS : has
    DOCUMENTS ||--o{ CHUNKS : has
    DOCUMENTS ||--o{ JOBS : queued_for
    DOCUMENTS ||--o{ CORRECTIONS : records
    INVOICES ||--o{ LINE_ITEMS : has
    INVOICES ||--o{ VALIDATION_ISSUES : has
    INVOICES o|--o{ CORRECTIONS : corrected_by

    DOCUMENTS {
        uuid id PK
        string sha256 UK
        string filename
        string mime
        int size_bytes
        string status
        int page_count
        int pages_done
        text error
        datetime created_at
        datetime updated_at
    }
    PAGES {
        uuid document_id PK_FK
        int page_no PK
        text text
        string method
        numeric ocr_conf
        tsvector tsv
    }
    INVOICES {
        uuid id PK
        uuid identity_key UK
        uuid document_id FK
        int page_start
        int page_end
        string invoice_number
        string invoice_date
        string supplier_name
        string customer_name
        numeric subtotal
        numeric tax
        numeric total
        string currency
        numeric confidence
        string review_status
        string source
        json raw_json
    }
    LINE_ITEMS {
        int id PK
        uuid invoice_id FK
        text description
        numeric quantity
        numeric unit_price
        numeric amount
    }
    VALIDATION_ISSUES {
        int id PK
        uuid invoice_id FK
        string code
        string severity
        string field
        text message
    }
    PROCESSING_EVENTS {
        int id PK
        uuid document_id FK
        string stage
        string status
        text detail
        datetime ts
    }
    CORRECTIONS {
        int id PK
        uuid invoice_id FK_nullable
        uuid document_id FK_nullable
        uuid invoice_key
        string invoice_match_number
        int page_start
        int page_end
        string field
        text old_value
        text new_value
        datetime ts
    }
    JOBS {
        uuid id PK
        uuid document_id FK
        string status
        int attempts
        datetime locked_at
        datetime heartbeat_at
        uuid lease_token
        datetime run_after
        text error
    }
    CHUNKS {
        int id PK
        uuid document_id FK
        int page_no
        text text
        vector embedding_384
        tsvector tsv
    }
```

## Indexes

- `documents.sha256` unique index.
- `documents.status` index.
- Supplier and invoice-number index.
- GIN indexes on page and chunk `tsvector`.
- HNSW cosine index on chunk embeddings.
- Correction invoice-key and document indexes.
- Active one-job-per-document partial unique index.
