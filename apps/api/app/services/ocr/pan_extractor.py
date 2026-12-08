import re
from collections.abc import Sequence

PAN_PATTERN = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", re.IGNORECASE)
DATE_PATTERN = re.compile(r"\b(?:[0-3]?\d[./-][01]?\d[./-](?:19|20)?\d{2})\b")
NAME_LABELS = ("name", "नाम")
FATHER_LABELS = ("father", "पिता")


def extract_pan_fields(
    lines: Sequence[tuple[str, float]],
) -> tuple[dict[str, str], dict[str, float]]:
    fields: dict[str, str] = {}
    confidence: dict[str, float] = {}
    for index, (line, score) in enumerate(lines):
        pan_match = PAN_PATTERN.search(line)
        if pan_match:
            pan = pan_match.group(0).upper()
            fields["pan_number"] = f"{pan[:5]}****{pan[-1]}"
            confidence["pan_number"] = score

        date_match = DATE_PATTERN.search(line)
        if date_match and "date_of_birth" not in fields:
            fields["date_of_birth"] = date_match.group(0)
            confidence["date_of_birth"] = score

        lowered = line.lower()
        if any(label in lowered for label in NAME_LABELS) and index + 1 < len(lines):
            fields["holder_name"] = lines[index + 1][0].strip()
            confidence["holder_name"] = lines[index + 1][1]
        if any(label in lowered for label in FATHER_LABELS) and index + 1 < len(lines):
            fields["father_name"] = lines[index + 1][0].strip()
            confidence["father_name"] = lines[index + 1][1]
    return fields, confidence
