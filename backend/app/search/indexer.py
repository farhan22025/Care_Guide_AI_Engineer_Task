from typing import Sequence
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db.models import Chunk, Page
from app.search.chunking import chunk_text

_embedding_model = None


def embed_texts(texts: Sequence[str]) -> list[list[float]]:
    global _embedding_model
    if _embedding_model is None:
        from sentence_transformers import SentenceTransformer

        _embedding_model = SentenceTransformer("all-MiniLM-L6-v2")
    vectors = _embedding_model.encode(list(texts), normalize_embeddings=True)
    return [vector.tolist() for vector in vectors]


def index_page(session: Session, page: Page) -> None:
    page.tsv = func.to_tsvector("english", page.text)
    session.execute(
        delete(Chunk).where(
            Chunk.document_id == page.document_id,
            Chunk.page_no == page.page_no,
        )
    )
    chunks = chunk_text(page.text)
    vectors = embed_texts(chunks) if chunks else []
    session.add_all(
        Chunk(
            document_id=page.document_id,
            page_no=page.page_no,
            text=chunk,
            embedding=vector,
            tsv=func.to_tsvector("english", chunk),
        )
        for chunk, vector in zip(chunks, vectors, strict=True)
    )


def reindex_document_text(session: Session, document_id: UUID) -> None:
    pages = session.scalars(
        select(Page).where(Page.document_id == document_id).order_by(Page.page_no)
    ).all()
    existing_embeddings = {
        (chunk.page_no, chunk.text): chunk.embedding
        for chunk in session.scalars(
            select(Chunk).where(Chunk.document_id == document_id)
        ).all()
    }
    session.execute(delete(Chunk).where(Chunk.document_id == document_id))
    for page in pages:
        page.tsv = func.to_tsvector("english", page.text)
        session.add_all(
            Chunk(
                document_id=document_id,
                page_no=page.page_no,
                text=text,
                embedding=existing_embeddings.get((page.page_no, text)),
                tsv=func.to_tsvector("english", text),
            )
            for text in chunk_text(page.text)
        )
