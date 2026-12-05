from app.readers.base import PageData, UnreadableDocument
from app.readers.image_reader import ImageReader
from app.readers.pdf_reader import PdfReader
from app.readers.spreadsheet_reader import SpreadsheetReader


def reader_for(path: str, mime: str):
    if mime == "application/pdf":
        return PdfReader(path)
    if mime.startswith("image/"):
        return ImageReader(path)
    if mime in (
        "text/csv",
        "application/vnd.ms-excel",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ):
        return SpreadsheetReader(path)
    raise UnreadableDocument("Unsupported document type")
