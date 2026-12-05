from decimal import Decimal
from typing import Iterator

import charset_normalizer
import pandas as pd

from app.readers.base import PageData, UnreadableDocument


def is_blank_or_total(row: pd.Series) -> bool:
    values = [str(value).strip().lower() for value in row.values if pd.notna(value)]
    if not values:
        return True
    return any(value in ("total", "grand total", "subtotal") for value in values)


class SpreadsheetReader:
    def __init__(self, path: str) -> None:
        self.path = path

    def read(self) -> Iterator[PageData]:
        try:
            if self.path.lower().endswith(".csv"):
                with open(self.path, "rb") as handle:
                    detected = charset_normalizer.from_bytes(handle.read()).best()
                if detected is None:
                    raise UnreadableDocument("CSV encoding could not be detected")
                frame = pd.read_csv(self.path, encoding=str(detected.encoding))
                yield from self._read_frame(frame, 1)
                return

            sheets = pd.read_excel(self.path, sheet_name=None)
            page_no = 1
            for _name, frame in sheets.items():
                for record in self._read_frame(frame, page_no):
                    yield record
                    page_no = record.page_no + 1
        except UnreadableDocument:
            raise
        except Exception as exc:
            raise UnreadableDocument(str(exc)) from exc

    def _read_frame(self, frame: pd.DataFrame, start_page: int) -> Iterator[PageData]:
        page_no = start_page
        for row_index, row in frame.iterrows():
            if is_blank_or_total(row):
                continue
            text = " | ".join(
                f"{column}: {value}"
                for column, value in row.items()
                if pd.notna(value)
            )
            if text:
                yield PageData(page_no, text, "text", None)
                page_no += 1
