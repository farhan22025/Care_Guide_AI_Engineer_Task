from decimal import Decimal
from typing import Iterator

import cv2
import numpy as np
import pytesseract
from PIL import Image

from app.readers.base import PageData, UnreadableDocument


def preprocess(image: Image.Image) -> Image.Image:
    gray = cv2.cvtColor(np.array(image), cv2.COLOR_RGB2GRAY)
    coordinates = cv2.findNonZero(cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1])
    if coordinates is not None:
        angle = cv2.minAreaRect(coordinates)[-1]
        if angle < -45:
            angle = 90 + angle
        if abs(angle) > 0.5:
            height, width = gray.shape
            matrix = cv2.getRotationMatrix2D((width / 2, height / 2), angle, 1.0)
            gray = cv2.warpAffine(gray, matrix, (width, height), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    height, width = gray.shape
    if min(height, width) < 1200:
        scale = max(2.0, 1200 / min(height, width))
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    threshold = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 10
    )
    return Image.fromarray(threshold)


class ImageReader:
    def __init__(self, path: str) -> None:
        self.path = path
        Image.MAX_IMAGE_PIXELS = 100_000_000

    def read(self) -> Iterator[PageData]:
        try:
            with Image.open(self.path) as source:
                frame_count = getattr(source, "n_frames", 1)
                for page_no in range(1, frame_count + 1):
                    source.seek(page_no - 1)
                    rgb = source.convert("RGB")
                    processed = preprocess(rgb)
                    data = pytesseract.image_to_data(
                        processed,
                        output_type=pytesseract.Output.DICT,
                        timeout=60,
                    )
                    values = [
                        float(value) for value in data["conf"]
                        if value not in (-1, "-1") and str(value).strip()
                    ]
                    text = pytesseract.image_to_string(processed, timeout=60)
                    confidence = Decimal(str(round(sum(values) / len(values), 2))) if values else None
                    yield PageData(page_no, text, "ocr", confidence)
        except Exception as exc:
            raise UnreadableDocument(str(exc)) from exc
