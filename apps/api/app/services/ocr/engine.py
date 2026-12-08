import io
import re
import shutil
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import pymupdf
import pytesseract
from PIL import Image, ImageEnhance, ImageFilter, ImageOps, ImageStat
from pytesseract import Output
from pytesseract.pytesseract import TesseractError, TesseractNotFoundError

from app.services.ocr.document_classifier import classify_document
from app.services.ocr.pan_extractor import extract_pan_fields
from app.services.ocr.text_extraction import redact_lines, redact_sensitive_text

MAX_IMAGE_PIXELS = 25_000_000
MAX_PDF_PAGES = 10
TESSERACT_TIMEOUT_SECONDS = 30


def _otsu_threshold(image: Image.Image) -> int:
    histogram = image.histogram()
    total = sum(histogram)
    weighted_total = sum(level * count for level, count in enumerate(histogram))
    background_weight = 0
    background_total = 0
    best_variance = 0.0
    threshold = 127
    for level, count in enumerate(histogram):
        background_weight += count
        if not background_weight:
            continue
        foreground_weight = total - background_weight
        if not foreground_weight:
            break
        background_total += level * count
        background_mean = background_total / background_weight
        foreground_mean = (weighted_total - background_total) / foreground_weight
        variance = (
            background_weight
            * foreground_weight
            * (background_mean - foreground_mean) ** 2
        )
        if variance > best_variance:
            best_variance = variance
            threshold = level
    return threshold


def _deskew(image: Image.Image) -> Image.Image:
    sample = ImageOps.autocontrast(image.convert("L"))
    sample.thumbnail((400, 400))
    width, height = sample.size
    pixels = list(sample.get_flattened_data())

    def projection_score(angle: float) -> int:
        rotated = sample.rotate(
            angle,
            resample=Image.Resampling.BICUBIC,
            expand=False,
            fillcolor=255,
        )
        values = list(rotated.get_flattened_data())
        row_counts = [
            sum(pixel < 160 for pixel in values[row * width : (row + 1) * width])
            for row in range(height)
        ]
        return sum(count * count for count in row_counts)

    baseline = sum(
        count * count
        for count in (
            sum(pixel < 160 for pixel in pixels[row * width : (row + 1) * width])
            for row in range(height)
        )
    )
    angles = [step / 2 for step in range(-10, 11) if step]
    best_angle = max(angles, key=projection_score)
    if projection_score(best_angle) <= baseline * 1.08:
        return image
    return image.rotate(
        best_angle,
        resample=Image.Resampling.BICUBIC,
        expand=True,
        fillcolor="white",
    )


@dataclass(frozen=True)
class OcrResult:
    engine: str
    detected_language: str
    detected_document_type: str
    extracted_text_redacted: str
    text_regions: list[dict[str, str | int | float]]
    extracted_fields: dict[str, str]
    field_confidence: dict[str, float]
    confidence_score: float
    processing_duration: float
    processed_at: str
    review_status: str


def _preprocess(image: Image.Image) -> Image.Image:
    image = ImageOps.exif_transpose(image).convert("RGB")
    if image.width * image.height > MAX_IMAGE_PIXELS:
        raise ValueError("Image dimensions exceed the configured processing limit.")
    try:
        orientation = pytesseract.image_to_osd(
            image,
            output_type=Output.DICT,
            timeout=15,
        )
        rotation = int(orientation.get("rotate", 0))
        if rotation:
            image = image.rotate(-rotation, expand=True)
    except (TesseractError, KeyError, ValueError):
        pass
    image = _deskew(image)
    if max(image.size) < 1600:
        scale = min(2, 1600 / max(image.size))
        image = image.resize(
            (round(image.width * scale), round(image.height * scale)),
            Image.Resampling.LANCZOS,
        )
    image = ImageOps.grayscale(image)
    image = ImageOps.autocontrast(image)
    image = ImageEnhance.Contrast(image).enhance(1.35)
    if ImageStat.Stat(image).stddev[0] < 45:
        threshold = _otsu_threshold(image)
        image = image.point(lambda pixel: 255 if pixel > threshold else 0)
    image = ImageEnhance.Sharpness(image).enhance(1.5)
    return image.filter(ImageFilter.MedianFilter(size=3))


def _images(content: bytes, mime_type: str) -> Iterator[Image.Image]:
    if mime_type == "application/pdf":
        document = pymupdf.open(stream=content, filetype="pdf")
        if document.is_encrypted or not 1 <= document.page_count <= MAX_PDF_PAGES:
            document.close()
            raise ValueError("PDF is encrypted or outside the supported page limit.")
        try:
            for page in document:
                if page.rect.width * page.rect.height * 4 > MAX_IMAGE_PIXELS:
                    raise ValueError("PDF page dimensions exceed the processing limit.")
                pixmap = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
                yield Image.open(io.BytesIO(pixmap.tobytes("png"))).copy()
        finally:
            document.close()
        return
    with Image.open(io.BytesIO(content)) as image:
        if image.width * image.height > MAX_IMAGE_PIXELS:
            raise ValueError("Image dimensions exceed the configured processing limit.")
        yield image.copy()


def _read_lines(
    image: Image.Image,
    language: str,
) -> tuple[list[tuple[str, float]], list[dict[str, str | int | float]]]:
    data: dict[str, Any] = pytesseract.image_to_data(
        _preprocess(image),
        lang=language,
        output_type=Output.DICT,
        timeout=TESSERACT_TIMEOUT_SECONDS,
    )
    grouped: dict[
        tuple[int, int, int],
        list[tuple[str, float, int, int, int, int, int]],
    ] = {}
    for index, word in enumerate(data["text"]):
        word = word.strip()
        try:
            score = float(data["conf"][index])
        except (ValueError, TypeError):
            continue
        if word and score >= 0:
            key = (
                int(data["page_num"][index]),
                int(data["block_num"][index]),
                int(data["line_num"][index]),
            )
            grouped.setdefault(key, []).append(
                (
                    word,
                    score,
                    int(data["left"][index]),
                    int(data["top"][index]),
                    int(data["width"][index]),
                    int(data["height"][index]),
                    int(data["page_num"][index]),
                )
            )
    lines: list[tuple[str, float]] = []
    regions: list[dict[str, str | int | float]] = []
    for words in grouped.values():
        text = " ".join(word for word, *_ in words)
        line_confidence = sum(score for _, score, *_ in words) / len(words)
        left = min(x for _, _, x, *_ in words)
        top = min(y for _, _, _, y, *_ in words)
        right = max(x + width for _, _, x, _, width, *_ in words)
        bottom = max(y + height for _, _, _, y, _, height, *_ in words)
        lines.append((text, line_confidence))
        regions.append(
            {
                "page": words[0][6],
                "text": "",
                "confidence": round(line_confidence / 100, 4),
                "x": left,
                "y": top,
                "width": right - left,
                "height": bottom - top,
            }
        )
    return lines, regions


def extract_document_text(
    content: bytes,
    mime_type: str,
    tesseract_command: str | None = None,
    expected_type: str | None = None,
) -> OcrResult:
    started = time.monotonic()
    if tesseract_command:
        pytesseract.pytesseract.tesseract_cmd = tesseract_command
    elif shutil.which("tesseract") is None:
        raise TesseractNotFoundError()

    languages = pytesseract.get_languages(config="")
    if "eng" not in languages:
        raise RuntimeError("The local OCR engine has no English language data installed.")
    language = "eng+hin" if "hin" in languages else "eng"
    lines: list[tuple[str, float]] = []
    regions: list[dict[str, str | int | float]] = []
    for page_number, image in enumerate(_images(content, mime_type), start=1):
        image_lines, image_regions = _read_lines(image, language)
        lines.extend(image_lines)
        for region in image_regions:
            region["page"] = page_number
        regions.extend(image_regions)

    detected_type, classification_confidence = classify_document(lines)
    if expected_type == "aadhaar":
        detected_type, classification_confidence = "aadhaar", 0.86
    elif detected_type == "other" and expected_type == "photo" and not lines:
        detected_type, classification_confidence = "photograph", 0.8
    fields: dict[str, str] = {}
    field_confidence: dict[str, float] = {}
    if detected_type == "pan":
        fields, field_confidence = extract_pan_fields(lines)
    fields = {key: redact_sensitive_text(value) for key, value in fields.items()}
    field_confidence = {
        key: round(score / 100, 4) for key, score in field_confidence.items()
    }
    redacted_lines = redact_lines(lines)
    extracted_text = redact_sensitive_text("\n".join(text for text, _ in redacted_lines))
    redacted_line_texts = extracted_text.splitlines()
    for index, region in enumerate(regions):
        region["text"] = (
            redacted_line_texts[index]
            if index < len(redacted_line_texts)
            else "[REDACTED]"
        )
    confidence_scores = [score for _, score in lines]
    confidence_score = (
        sum(confidence_scores) / len(confidence_scores) / 100
        if confidence_scores
        else 0.0
    )
    extracted_script = "\n".join(text for text, _ in lines)
    has_hindi = bool(re.search(r"[\u0900-\u097f]", extracted_script))
    has_english = bool(re.search(r"[A-Za-z]", extracted_script))
    detected_language = (
        "en+hi" if has_hindi and has_english else
        "hi" if has_hindi else
        "en" if has_english else
        "unknown"
    )
    review_status = (
        "needs_manual_review"
        if classification_confidence < 0.75 or confidence_score < 0.65
        else "pending_review"
    )
    return OcrResult(
        engine="tesseract",
        detected_language=detected_language,
        detected_document_type=detected_type,
        extracted_text_redacted=extracted_text,
        text_regions=regions,
        extracted_fields=fields,
        field_confidence=field_confidence,
        confidence_score=round(confidence_score, 4),
        processing_duration=round(time.monotonic() - started, 3),
        processed_at=datetime.now(UTC).isoformat(),
        review_status=review_status,
    )
