import time
from datetime import UTC, datetime, timedelta
from typing import Any

import pymupdf
from PIL import Image
from pytesseract.pytesseract import TesseractError
from storage3.exceptions import StorageException
from supabase import Client

from app.core.config import Settings, get_settings
from app.core.supabase import SupabasePersistenceError, execute_supabase_query
from app.services.kyc import _has_current_consent
from app.services.ocr.engine import extract_document_text

MAX_ATTEMPTS = 3
POLL_SECONDS = 3
STALE_AFTER = timedelta(minutes=15)


class ConsentWithdrawnError(RuntimeError):
    pass


def _records(response: Any) -> list[dict[str, Any]]:
    return response.data or []


def _recover_stale_jobs(supabase: Client) -> None:
    stale_before = (datetime.now(UTC) - STALE_AFTER).isoformat()
    jobs = _records(
        execute_supabase_query(
            supabase.table("document_ocr_jobs")
            .select("id,document_id,user_id,attempts")
            .eq("job_status", "processing")
            .lt("started_at", stale_before)
        )
    )
    for job in jobs:
        retry = int(job["attempts"]) < MAX_ATTEMPTS
        job_status = "queued" if retry else "failed"
        ocr_status = "queued" if retry else "failed"
        execute_supabase_query(
            supabase.table("document_ocr_jobs")
            .update(
                {
                    "job_status": job_status,
                    "last_error": "Worker stopped during OCR processing.",
                    "next_attempt_at": datetime.now(UTC).isoformat(),
                    "updated_at": datetime.now(UTC).isoformat(),
                    "completed_at": None if retry else datetime.now(UTC).isoformat(),
                }
            )
            .eq("id", job["id"])
            .eq("job_status", "processing")
        )
        execute_supabase_query(
            supabase.table("kyc_documents")
            .update({"ocr_status": ocr_status})
            .eq("id", job["document_id"])
        )


def process_next_job(supabase: Client, settings: Settings) -> bool:
    now = datetime.now(UTC).isoformat()
    _recover_stale_jobs(supabase)
    candidates = _records(
        execute_supabase_query(
            supabase.table("document_ocr_jobs")
            .select("id,document_id,user_id,attempts")
            .eq("job_status", "queued")
            .lte("next_attempt_at", now)
            .order("created_at")
            .limit(1)
        )
    )
    if not candidates:
        return False

    candidate = candidates[0]
    attempt = int(candidate["attempts"]) + 1
    claimed = _records(
        execute_supabase_query(
            supabase.table("document_ocr_jobs")
            .update(
                {
                    "job_status": "processing",
                    "attempts": attempt,
                    "started_at": now,
                    "updated_at": now,
                }
            )
            .eq("id", candidate["id"])
            .eq("job_status", "queued")
            .select("id")
        )
    )
    if not claimed:
        return True
    execute_supabase_query(
        supabase.table("kyc_documents")
        .update({"ocr_status": "processing"})
        .eq("id", candidate["document_id"])
    )

    document: dict[str, Any] | None = None
    try:
        document_records = _records(
            execute_supabase_query(
                supabase.table("kyc_documents")
                .select(
                    "id,user_id,document_type,storage_bucket,storage_path,mime_type,"
                    "expires_at,deleted_at"
                )
                .eq("id", candidate["document_id"])
                .eq("user_id", candidate["user_id"])
                .is_("deleted_at", "null")
                .gt("expires_at", now)
            )
        )
        if not document_records:
            raise ValueError("Document is unavailable or has expired.")
        document = document_records[0]
        if not _has_current_consent(
            supabase,
            document["user_id"],
            document["document_type"],
        ):
            raise ConsentWithdrawnError()
        content = supabase.storage.from_(document["storage_bucket"]).download(
            document["storage_path"]
        )
        result = extract_document_text(
            content,
            document["mime_type"],
            settings.tesseract_cmd,
            document["document_type"],
        )
        if (
            result.detected_document_type == "aadhaar"
            and document["document_type"] != "aadhaar"
        ):
            deleted_at = datetime.now(UTC).isoformat()
            supabase.storage.from_(document["storage_bucket"]).remove(
                [document["storage_path"]]
            )
            execute_supabase_query(
                supabase.table("document_ocr_results")
                .delete()
                .eq("document_id", document["id"])
            )
            execute_supabase_query(
                supabase.table("kyc_audit_logs")
                .update({"details": {}})
                .eq("document_id", document["id"])
            )
            execute_supabase_query(
                supabase.table("kyc_documents")
                .update(
                    {
                        "deleted_at": deleted_at,
                        "original_filename": "deleted",
                        "file_checksum": None,
                        "upload_status": "failed",
                        "ocr_status": "failed",
                        "document_status": "aadhaar_not_supported",
                    }
                )
                .eq("id", document["id"])
            )
            execute_supabase_query(
                supabase.table("document_ocr_jobs")
                .update(
                    {
                        "job_status": "failed",
                        "last_error": (
                            "Aadhaar-classified upload was removed because it "
                            "was uploaded under a different document category."
                        ),
                        "completed_at": deleted_at,
                        "updated_at": deleted_at,
                    }
                )
                .eq("id", candidate["id"])
            )
            execute_supabase_query(
                supabase.table("kyc_audit_logs").insert(
                    {
                        "user_id": document["user_id"],
                        "actor_id": "system-ocr-worker",
                        "action": "aadhaar_classified_upload_removed",
                        "document_id": document["id"],
                    }
                )
            )
            return True
        if not _has_current_consent(
            supabase,
            document["user_id"],
            document["document_type"],
        ):
            raise ConsentWithdrawnError()
        active_document = _records(
            execute_supabase_query(
                supabase.table("kyc_documents")
                .select("id")
                .eq("id", document["id"])
                .is_("deleted_at", "null")
                .gt("expires_at", datetime.now(UTC).isoformat())
            )
        )
        if not active_document:
            raise ValueError("Document expired or was deleted during OCR processing.")
        execute_supabase_query(
            supabase.table("document_ocr_results").upsert(
                {
                    "document_id": document["id"],
                    "user_id": document["user_id"],
                    "ocr_engine": result.engine,
                    "detected_language": result.detected_language,
                    "detected_document_type": result.detected_document_type,
                    "extracted_text_redacted": result.extracted_text_redacted,
                    "text_regions": result.text_regions,
                    "extracted_fields": result.extracted_fields,
                    "reviewed_fields": {},
                    "confidence_score": result.confidence_score,
                    "field_confidence": result.field_confidence,
                    "processing_duration": result.processing_duration,
                    "processed_at": result.processed_at,
                    "review_status": result.review_status,
                    "reviewed_by": None,
                    "reviewed_at": None,
                    "updated_at": result.processed_at,
                },
                on_conflict="document_id",
            )
        )
        still_active = _records(
            execute_supabase_query(
                supabase.table("kyc_documents")
                .select("id")
                .eq("id", document["id"])
                .is_("deleted_at", "null")
                .gt("expires_at", datetime.now(UTC).isoformat())
            )
        )
        if not still_active:
            execute_supabase_query(
                supabase.table("document_ocr_results")
                .delete()
                .eq("document_id", document["id"])
            )
            raise ValueError("Document expired or was deleted during OCR processing.")
        if not _has_current_consent(
            supabase,
            document["user_id"],
            document["document_type"],
        ):
            execute_supabase_query(
                supabase.table("document_ocr_results")
                .delete()
                .eq("document_id", document["id"])
            )
            raise ConsentWithdrawnError()
        completed_at = datetime.now(UTC).isoformat()
        execute_supabase_query(
            supabase.table("document_ocr_jobs")
            .update(
                {
                    "job_status": "completed",
                    "last_error": None,
                    "completed_at": completed_at,
                    "updated_at": completed_at,
                }
            )
            .eq("id", candidate["id"])
        )
        execute_supabase_query(
            supabase.table("kyc_documents")
            .update({"ocr_status": "completed"})
            .eq("id", document["id"])
        )
    except (
        StorageException,
        SupabasePersistenceError,
        OSError,
        RuntimeError,
        ValueError,
        pymupdf.FileDataError,
        pymupdf.EmptyFileError,
        Image.DecompressionBombError,
        TesseractError,
    ) as exc:
        retry = attempt < MAX_ATTEMPTS and not isinstance(exc, ConsentWithdrawnError)
        retry_at = datetime.now(UTC) + timedelta(seconds=30 * (2 ** (attempt - 1)))
        safe_error = (
            "Consent is no longer active; OCR was not performed."
            if isinstance(exc, ConsentWithdrawnError)
            else (
                "Consent is no longer active; OCR was not performed."
                if isinstance(exc, ConsentWithdrawnError)
                else (
                    "Private storage is unavailable."
                    if isinstance(exc, StorageException)
                    else f"OCR processing failed ({type(exc).__name__})."
                )
            )
        )
        execute_supabase_query(
            supabase.table("document_ocr_jobs")
            .update(
                {
                    "job_status": "queued" if retry else "failed",
                    "last_error": safe_error,
                    "next_attempt_at": retry_at.isoformat(),
                    "updated_at": datetime.now(UTC).isoformat(),
                    "completed_at": None if retry else datetime.now(UTC).isoformat(),
                }
            )
            .eq("id", candidate["id"])
        )
        execute_supabase_query(
            supabase.table("kyc_documents")
            .update({"ocr_status": "queued" if retry else "failed"})
            .eq("id", candidate["document_id"])
        )
    return True


def run_worker() -> None:
    from app.core.supabase import get_supabase_client

    settings = get_settings()
    supabase = get_supabase_client()
    while True:
        if not process_next_job(supabase, settings):
            time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    run_worker()
