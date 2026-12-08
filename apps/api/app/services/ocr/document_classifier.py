import re
from collections.abc import Sequence

from app.services.ocr.pan_extractor import PAN_PATTERN

PAN_LABEL = re.compile(
    r"\b(?:income tax department|permanent account number)\b",
    re.IGNORECASE,
)
PASSPORT_LABEL = re.compile(r"\b(?:passport|passport no)\b", re.IGNORECASE)
DRIVING_LICENCE_LABEL = re.compile(
    r"\b(?:driving licence|driving license)\b",
    re.IGNORECASE,
)
VOTER_ID_LABEL = re.compile(
    r"\b(?:election commission|elector photo identity)\b",
    re.IGNORECASE,
)
AADHAAR_LABEL = re.compile(
    r"\b(?:aadhaar|aadhar|unique identification authority)\b",
    re.IGNORECASE,
)


def classify_document(lines: Sequence[tuple[str, float]]) -> tuple[str, float]:
    text = "\n".join(line for line, _ in lines)
    if PAN_PATTERN.search(text) or PAN_LABEL.search(text):
        return "pan", 0.95 if PAN_PATTERN.search(text) else 0.82
    if AADHAAR_LABEL.search(text):
        return "aadhaar", 0.86
    if PASSPORT_LABEL.search(text):
        return "passport", 0.82
    if DRIVING_LICENCE_LABEL.search(text):
        return "driving_licence", 0.82
    if VOTER_ID_LABEL.search(text):
        return "voter_id", 0.8
    return "other", 0.0
