import os
from concurrent.futures import ProcessPoolExecutor, Future
from decimal import Decimal
from typing import Iterator

import fitz
import pytesseract
from PIL import Image

from app.readers.base import PageData, UnreadableDocument


def _ocr_pdf_page(path: str, page_no: int) -> tuple[str, Decimal | None]:
    try:
        with fitz.open(path) as pdf:
            if pdf.needs_pass:
                raise UnreadableDocument("Encrypted PDF")
            page = pdf.load_page(page_no - 1)
            pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
            image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
        data = pytesseract.image_to_data(
            image,
            output_type=pytesseract.Output.DICT,
            timeout=60,
        )
        confidences = [
            float(value) for value in data["conf"]
            if value not in (-1, "-1") and str(value).strip()
        ]
        text = pytesseract.image_to_string(image, timeout=60)
        confidence = Decimal(str(round(sum(confidences) / len(confidences), 2))) if confidences else None
        return text, confidence
    except Exception as exc:
        raise UnreadableDocument(str(exc)) from exc


class PdfReader:
    def __init__(self, path: str) -> None:
        self.path = path

    def read(self) -> Iterator[PageData]:
        try:
            pdf = fitz.open(self.path)
        except Exception as exc:
            raise UnreadableDocument(str(exc)) from exc
        if pdf.needs_pass:
            pdf.close()
            raise UnreadableDocument("Encrypted PDF")

        workers = int(os.cpu_count() or 1)
        with ProcessPoolExecutor(max_workers=workers) as pool:
            pending: dict[int, Future] = {}
            try:
                for page_no in range(1, pdf.page_count + 1):
                    page = pdf.load_page(page_no - 1)
                    text = page.get_text("text").strip()
                    if len(text) >= 30:
                        yield PageData(page_no, text, "text")
                    else:
                        pending[page_no] = pool.submit(_ocr_pdf_page, self.path, page_no)
                        ocr_text, confidence = pending[page_no].result()
                        yield PageData(page_no, ocr_text, "ocr", confidence)
            except Exception as exc:
                if isinstance(exc, UnreadableDocument):
                    raise
                raise UnreadableDocument(str(exc)) from exc
            finally:
                pdf.close()
