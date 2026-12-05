from dataclasses import dataclass
from decimal import Decimal
from typing import Iterator, Protocol


@dataclass(frozen=True)
class PageData:
    page_no: int
    text: str
    method: str
    ocr_conf: Decimal | None = None


class Reader(Protocol):
    def read(self) -> Iterator[PageData]:
        ...


class UnreadableDocument(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason
