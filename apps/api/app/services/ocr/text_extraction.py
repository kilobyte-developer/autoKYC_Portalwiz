import re
from collections.abc import Sequence

AADHAAR_NUMBER = re.compile(r"(?<!\d)(?:\d[\s-]?){11}\d(?!\d)")
PAN_NUMBER = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", re.IGNORECASE)
VID_VALUE = re.compile(r"(?i)\b(?:VID|VIRTUAL\s+ID)\s*[:#-]?\s*[A-Z0-9 -]{8,24}")
MAX_TEXT_LENGTH = 100_000


def redact_sensitive_text(value: str) -> str:
    def mask_aadhaar(match: re.Match[str]) -> str:
        return "XXXX XXXX XXXX"

    text = AADHAAR_NUMBER.sub(mask_aadhaar, value)
    text = re.sub(
        r"(?i)(?<![A-Z0-9])(?:X{4}[\s-]?){2}\d{4}(?!\d)",
        "XXXX XXXX XXXX",
        text,
    )
    text = VID_VALUE.sub("VID [REDACTED]", text)
    text = PAN_NUMBER.sub(
        lambda match: f"{match.group(0)[:5]}****{match.group(0)[-1]}",
        text,
    )
    return text[:MAX_TEXT_LENGTH]


def redact_lines(lines: Sequence[tuple[str, float]]) -> list[tuple[str, float]]:
    if not lines:
        return []
    redacted_text = redact_sensitive_text(
        "\n".join(text for text, _ in lines)
    ).splitlines()
    if len(redacted_text) != len(lines):
        return [("[REDACTED]", score) for _, score in lines]
    return [
        (text, lines[index][1])
        for index, text in enumerate(redacted_text)
    ]
