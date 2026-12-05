# Evaluation Report

Status: NOT MEASURED.

No labeled document dataset, extraction gold standard, benchmark runner or performance measurement has produced reportable metrics.

Do not interpret passing unit tests as extraction accuracy or processing performance.

## Required metrics

| Metric | Status |
|---|---|
| Per-field extraction accuracy | NOT MEASURED |
| Line-item F1 | NOT MEASURED |
| Success/failure rate by document type | NOT MEASURED |
| p50/p95 processing latency | NOT MEASURED |
| Validation precision/recall | NOT MEASURED |
| Duplicate recall | NOT MEASURED |

## Proposed methodology

Create a labeled dataset under `backend/eval/data/` with source documents and gold JSON fields. Include PDF, JPG, PNG, TIFF, XLSX, XLS and CSV cases. Include digital and scanned examples, multipage files and corrupted inputs.

Run extraction without manual correction. Compare:

- Invoice number, date, supplier, customer, subtotal, tax, total and currency with exact or tolerance-based rules.
- Line items with F1 over normalized description, quantity, unit price and amount.
- Validation findings against labeled issue codes.
- Duplicates against labeled duplicate groups.
- Processing success/failure by MIME type.
- Processing latency with p50 and p95 percentiles.

## Commands

No evaluation runner is currently implemented. The expected future command is:

```bash
docker compose run --rm api pytest -q backend/eval
```

Until this runner and labeled dataset exist, this document remains NOT MEASURED.
