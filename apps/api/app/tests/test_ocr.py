import io

import pytest
from PIL import Image
from pytesseract.pytesseract import TesseractNotFoundError

from app.services.ocr import engine
from app.services.ocr.document_classifier import classify_document
from app.services.ocr.pan_extractor import extract_pan_fields
from app.services.ocr.text_extraction import redact_sensitive_text


def test_pan_extraction_masks_identifier_and_keeps_field_confidence() -> None:
    fields, confidence = extract_pan_fields(
        [
            ("Permanent Account Number", 92.0),
            ("ABCDE1234F", 88.0),
            ("Name", 90.0),
            ("Example Person", 84.0),
            ("Date of Birth 12/03/1990", 81.0),
        ]
    )

    assert fields == {
        "pan_number": "ABCDE****F",
        "holder_name": "Example Person",
        "date_of_birth": "12/03/1990",
    }
    assert confidence["pan_number"] == 88.0
    assert confidence["holder_name"] == 84.0


def test_classifier_deterministically_recognizes_pan() -> None:
    assert classify_document(
        [("INCOME TAX DEPARTMENT", 90.0), ("ABCDE1234F", 86.0)]
    ) == ("pan", 0.95)


def test_persisted_text_masks_pan_aadhaar_and_virtual_id() -> None:
    value = (
        "PAN ABCDE1234F; Aadhaar 1234 5678 9012; "
        "VID: 1234567890123456"
    )

    redacted = redact_sensitive_text(value)

    assert "ABCDE****F" in redacted
    assert "XXXX XXXX XXXX" in redacted
    assert "VID [REDACTED]" in redacted
    assert "1234 5678 9012" not in redacted
    assert "1234567890123456" not in redacted
    assert "9012" not in redacted
    assert "XXXX XXXX 9012" not in redact_sensitive_text("XXXX XXXX 9012")


def test_ocr_engine_returns_redacted_lines_and_normalized_confidence(monkeypatch) -> None:
    image = Image.new("RGB", (400, 300), "white")
    image_bytes = io.BytesIO()
    image.save(image_bytes, format="PNG")
    words = [
        ("INCOME", "90", 1),
        ("TAX", "90", 1),
        ("DEPARTMENT", "90", 1),
        ("ABCDE1234F", "88", 2),
        ("Aadhaar", "90", 3),
        ("123456789012", "90", 3),
    ]
    monkeypatch.setattr(engine.shutil, "which", lambda _: "tesseract")
    monkeypatch.setattr(engine.pytesseract, "get_languages", lambda **_: ["eng"])
    monkeypatch.setattr(
        engine.pytesseract,
        "image_to_osd",
        lambda *_args, **_kwargs: {"rotate": 0},
    )
    monkeypatch.setattr(
        engine.pytesseract,
        "image_to_data",
        lambda *_args, **_kwargs: {
            "text": [word for word, _, _ in words],
            "conf": [confidence for _, confidence, _ in words],
            "page_num": ["1"] * len(words),
            "block_num": ["1"] * len(words),
            "line_num": [str(line) for _, _, line in words],
            "left": ["10"] * len(words),
            "top": ["10"] * len(words),
            "width": ["20"] * len(words),
            "height": ["8"] * len(words),
        },
    )

    result = engine.extract_document_text(image_bytes.getvalue(), "image/png")

    assert result.detected_document_type == "pan"
    assert result.detected_language == "en"
    assert result.extracted_fields["pan_number"] == "ABCDE****F"
    assert result.field_confidence["pan_number"] == 0.88
    assert "123456789012" not in result.extracted_text_redacted
    assert "123456789012" not in str(result.text_regions)
    assert result.text_regions[0]["width"] == 20


def test_aadhaar_classification_persists_only_fully_redacted_content(monkeypatch) -> None:
    image = Image.new("RGB", (400, 300), "white")
    image_bytes = io.BytesIO()
    image.save(image_bytes, format="PNG")
    monkeypatch.setattr(engine.shutil, "which", lambda _: "tesseract")
    monkeypatch.setattr(engine.pytesseract, "get_languages", lambda **_: ["eng"])
    monkeypatch.setattr(
        engine.pytesseract,
        "image_to_osd",
        lambda *_args, **_kwargs: {"rotate": 0},
    )
    monkeypatch.setattr(
        engine.pytesseract,
        "image_to_data",
        lambda *_args, **_kwargs: {
            "text": ["AADHAAR", "123456789012"],
            "conf": ["90", "90"],
            "page_num": ["1", "1"],
            "block_num": ["1", "1"],
            "line_num": ["1", "1"],
            "left": ["10", "10"],
            "top": ["10", "10"],
            "width": ["20", "20"],
            "height": ["8", "8"],
        },
    )

    result = engine.extract_document_text(image_bytes.getvalue(), "image/png")

    assert result.detected_document_type == "aadhaar"
    assert "AADHAAR" in result.extracted_text_redacted
    assert "XXXX XXXX XXXX" in result.extracted_text_redacted
    assert "123456789012" not in result.extracted_text_redacted
    assert result.extracted_fields == {}
    assert all("123456789012" not in str(region) for region in result.text_regions)
    assert all("XXXX XXXX XXXX" in str(region) for region in result.text_regions)


def test_aadhaar_upload_type_forces_redacted_aadhaar_result(monkeypatch) -> None:
    image = Image.new("RGB", (400, 300), "white")
    image_bytes = io.BytesIO()
    image.save(image_bytes, format="PNG")
    monkeypatch.setattr(engine.shutil, "which", lambda _: "tesseract")
    monkeypatch.setattr(engine.pytesseract, "get_languages", lambda **_: ["eng"])
    monkeypatch.setattr(
        engine.pytesseract,
        "image_to_osd",
        lambda *_args, **_kwargs: {"rotate": 0},
    )
    monkeypatch.setattr(
        engine.pytesseract,
        "image_to_data",
        lambda *_args, **_kwargs: {
            "text": ["Name", "Example", "123456789012"],
            "conf": ["90", "90", "90"],
            "page_num": ["1"] * 3,
            "block_num": ["1"] * 3,
            "line_num": ["1", "1", "2"],
            "left": ["10"] * 3,
            "top": ["10"] * 3,
            "width": ["20"] * 3,
            "height": ["8"] * 3,
        },
    )

    result = engine.extract_document_text(
        image_bytes.getvalue(),
        "image/png",
        expected_type="aadhaar",
    )

    assert result.detected_document_type == "aadhaar"
    assert result.extracted_fields == {}
    assert "123456789012" not in result.extracted_text_redacted
    assert "XXXX XXXX XXXX" in result.extracted_text_redacted


def test_missing_local_tesseract_is_an_explicit_failure(monkeypatch) -> None:
    monkeypatch.setattr(engine.shutil, "which", lambda _: None)

    with pytest.raises(TesseractNotFoundError):
        engine.extract_document_text(b"not processed", "image/png")
