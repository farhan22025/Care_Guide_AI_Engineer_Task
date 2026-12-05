import uuid
from decimal import Decimal

from fastapi.testclient import TestClient

from app.db.models import Document, Invoice, Page
from app.db.session import SessionLocal
from app.search.indexer import index_page


def test_keyword_semantic_search_filters_and_pagination(client: TestClient) -> None:
    headers = {"X-API-Key": "change-me-dev-key"}
    query_token = f"phase6uniquequery{uuid.uuid4().hex}"
    supplier_name = f"Search Supplier {uuid.uuid4().hex}"
    with SessionLocal() as session:
        for index in range(2):
            document = Document(
                sha256=uuid.uuid4().hex,
                filename=f"search-{index}.pdf",
                mime="application/pdf",
                size_bytes=100,
                status="needs_review",
                page_count=1,
                pages_done=1,
            )
            session.add(document)
            session.flush()
            session.add(Invoice(
                document_id=document.id,
                page_start=1,
                page_end=1,
                invoice_number=f"INV-SEARCH-{index}",
                invoice_date="2024-05-01",
                supplier_name=supplier_name,
                subtotal=Decimal("10.00"),
                tax=Decimal("1.00"),
                total=Decimal("11.00"),
                confidence=Decimal("0.9"),
                review_status="needs_review",
                source="pdf",
                raw_json={},
            ))
            page = Page(
                document_id=document.id,
                page_no=1,
                text=f"{query_token} searchableinvoice {index}",
                method="text",
            )
            session.add(page)
            session.flush()
            index_page(session, page)
        session.commit()

    keyword = client.get(
        "/search",
        headers=headers,
        params={
            "q": query_token,
            "mode": "keyword",
            "supplier": supplier_name,
            "status": "needs_review",
            "invoice_date_from": "2024-01-01",
            "invoice_date_to": "2024-12-31",
            "created_from": "2000-01-01",
            "created_to": "2999-12-31",
            "limit": 1,
            "offset": 0,
        },
    )
    assert keyword.status_code == 200
    assert keyword.json()["total"] == 2
    assert len(keyword.json()["items"]) == 1
    invalid_range = client.get(
        "/search",
        headers=headers,
        params={"q": query_token, "created_from": "2024-12-31", "created_to": "2024-01-01"},
    )
    assert invalid_range.status_code == 422

    second_page = client.get(
        "/search",
        headers=headers,
        params={"q": query_token, "mode": "keyword", "limit": 1, "offset": 1},
    )
    assert second_page.status_code == 200
    assert second_page.json()["total"] == 2
    assert second_page.json()["items"][0]["document_id"] != keyword.json()["items"][0]["document_id"]

    semantic = client.get(
        "/search",
        headers=headers,
        params={"q": query_token, "mode": "semantic", "supplier": supplier_name},
    )
    assert semantic.status_code == 200
    assert semantic.json()["mode"] == "semantic"
    assert semantic.json()["total"] == 2
