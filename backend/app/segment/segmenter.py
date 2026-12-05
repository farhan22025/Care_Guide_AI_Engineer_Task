import re
from dataclasses import dataclass

from app.readers.base import PageData


HEADER = re.compile(
    r"(?im)^[ \t]*(?:tax[ \t]+)?invoice[ \t]*(?:$|[-–—][ \t]*[^\r\n]+$)",
)
INVOICE_NUMBER = re.compile(
    r"(?im)\b(?:invoice\s*(?:no\.?|number|#)|inv\s*no\.?)\s*[:#-]?\s*([A-Za-z0-9][A-Za-z0-9._/-]*)",
)


@dataclass(frozen=True)
class Segment:
    page_start: int
    page_end: int
    text: str
    methods: tuple[str, ...]


def segment_pages(pages: list[PageData]) -> list[Segment]:
    if not pages:
        return []
    segments: list[Segment] = []
    start = 0
    segment_number: str | None = None
    for index, page in enumerate(pages):
        match = INVOICE_NUMBER.search(page.text)
        number = match.group(1).strip().lower() if match else None
        header = HEADER.search(page.text) is not None
        different_number = (
            number is not None
            and segment_number is not None
            and number != segment_number
        )
        if index > start and (
            different_number or (number is None and header)
        ):
            segments.append(build_segment(pages[start:index]))
            start = index
        if number is not None:
            segment_number = number
        elif start == index:
            segment_number = None
    segments.append(build_segment(pages[start:]))
    return segments


def build_segment(pages: list[PageData]) -> Segment:
    return Segment(
        page_start=pages[0].page_no,
        page_end=pages[-1].page_no,
        text="\n".join(page.text for page in pages),
        methods=tuple(dict.fromkeys(page.method for page in pages)),
    )
