import hashlib
import io
import logging
import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pymupdf
from fastapi import HTTPException, UploadFile, status
from PIL import Image, UnidentifiedImageError
from storage3.exceptions import StorageApiError, StorageException
from supabase import Client

from app.core.config import get_settings
from app.core.supabase import SupabasePersistenceError, execute_supabase_query
from app.providers.kyc import (
    AadhaarProviderNotConfigured,
    KycProviderResult,
    PanProviderNotConfigured,
    PhotoManualReviewProvider,
)
from app.schemas.kyc import ManualPhotoReview, OcrReviewRequest, UserCreate, UserUpdate
from app.services.ocr.text_extraction import redact_sensitive_text

ALLOWED_DOCUMENT_TYPES: dict[str, set[str]] = {
    "pan": {"image/jpeg", "image/png", "image/webp", "application/pdf"},
    "photo": {"image/jpeg", "image/png", "image/webp"},
    "aadhaar": {"image/jpeg", "image/png", "image/webp", "application/pdf"},
}
ALLOWED_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/webp": (b"RIFF",),
    "application/pdf": (b"%PDF-",),
}
SAFE_FILENAME = re.compile(r"[^A-Za-z0-9._-]+")
MIME_EXTENSIONS = {
    "image/jpeg": {".jpg", ".jpeg"},
    "image/png": {".png"},
    "image/webp": {".webp"},
    "application/pdf": {".pdf"},
}
MAX_IMAGE_PIXELS = 25_000_000
logger = logging.getLogger(__name__)


def _data(response: Any) -> list[dict[str, Any]]:
    return response.data or []


def _single(response: Any, label: str) -> dict[str, Any]:
    records = _data(response)
    if not records:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{label} was not found.",
        )
    return records[0]


def _validate_document_content(
    content: bytes,
    document_type: str,
    filename: str,
    max_upload_bytes: int,
) -> str:
    if document_type not in ALLOWED_DOCUMENT_TYPES:
        raise HTTPException(status_code=422, detail="Unsupported document type.")
    if not content or len(content) > max_upload_bytes:
        raise HTTPException(
            status_code=413,
            detail="The document is empty or exceeds the configured upload limit.",
        )
    extension = Path(filename).suffix.lower()
    detected_mime = next(
        (
            mime_type
            for mime_type, signatures in ALLOWED_SIGNATURES.items()
            if any(content.startswith(signature) for signature in signatures)
        ),
        None,
    )
    if detected_mime == "image/webp" and content[8:12] != b"WEBP":
        detected_mime = None
    if detected_mime not in ALLOWED_DOCUMENT_TYPES[document_type]:
        raise HTTPException(status_code=415, detail="File content does not match its format.")
    if extension not in MIME_EXTENSIONS[detected_mime]:
        raise HTTPException(status_code=415, detail="File content does not match its format.")
    if detected_mime.startswith("image/"):
        try:
            with Image.open(io.BytesIO(content)) as image:
                if image.width * image.height > MAX_IMAGE_PIXELS:
                    raise HTTPException(
                        status_code=413,
                        detail="Image dimensions exceed the configured processing limit.",
                    )
                expected_format = {
                    "image/jpeg": "JPEG",
                    "image/png": "PNG",
                    "image/webp": "WEBP",
                }[detected_mime]
                if image.format != expected_format:
                    raise HTTPException(
                        status_code=415,
                        detail="File content does not match its format.",
                    )
                image.verify()
            with Image.open(io.BytesIO(content)) as image:
                image.load()
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
            raise HTTPException(
                status_code=415,
                detail="The uploaded image is corrupt or unsupported.",
            ) from exc
    else:
        try:
            pdf = pymupdf.open(stream=content, filetype="pdf")
            valid_pdf = not pdf.is_encrypted and 1 <= pdf.page_count <= 10
            valid_pdf = valid_pdf and all(
                page.rect.width * page.rect.height * 4 <= MAX_IMAGE_PIXELS
                for page in pdf
            )
            pdf.close()
        except (
            pymupdf.FileDataError,
            pymupdf.EmptyFileError,
            RuntimeError,
            ValueError,
        ) as exc:
            raise HTTPException(status_code=415, detail="The uploaded PDF is corrupt.") from exc
        if not valid_pdf:
            raise HTTPException(
                status_code=415,
                detail="Encrypted or overlong PDFs are not supported.",
            )
    return detected_mime


def _overall_status(statuses: list[str]) -> str:
    if statuses and all(value == "verified" for value in statuses):
        return "verified"
    if "rejected" in statuses:
        return "rejected"
    if "pending_manual_review" in statuses:
        return "pending_review"
    if any(value == "verified" for value in statuses):
        return "partially_verified"
    if all(value in {"not_started", "provider_not_configured"} for value in statuses):
        return "not_started"
    return "in_progress"


def _update_case_status(
    supabase: Client,
    user_id: str,
    document_type: str,
    verification_status: str,
) -> dict[str, Any]:
    column = {
        "aadhaar": "aadhaar_status",
        "pan": "pan_status",
        "photo": "photo_status",
    }[document_type]
    current = _single(
        execute_supabase_query(
            supabase.table("kyc_cases").select("*").eq("user_id", user_id)
        ),
        "KYC case",
    )
    old_status = str(current[column])
    next_values = {
        "aadhaar_status": (
            verification_status if document_type == "aadhaar" else current["aadhaar_status"]
        ),
        "pan_status": verification_status if document_type == "pan" else current["pan_status"],
        "photo_status": (
            verification_status if document_type == "photo" else current["photo_status"]
        ),
    }
    overall = _overall_status(list(next_values.values()))
    completed_at = datetime.now(UTC).isoformat() if overall == "verified" else None
    updated = _single(
        execute_supabase_query(
            supabase.table("kyc_cases")
            .update(
                {
                    **next_values,
                    "overall_status": overall,
                    "completed_at": completed_at,
                    "updated_at": datetime.now(UTC).isoformat(),
                    "started_at": current["started_at"] or datetime.now(UTC).isoformat(),
                }
            )
            .eq("user_id", user_id)
            .select("*")
        ),
        "KYC case",
    )
    return {"previous": old_status, "overall": overall, "case": updated}


def _write_audit(
    supabase: Client,
    user_id: str,
    actor_id: str,
    action: str,
    previous_status: str | None = None,
    new_status: str | None = None,
    reason: str | None = None,
    document_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    entry: dict[str, Any] = {
        "user_id": user_id,
        "actor_id": actor_id,
        "action": action,
        "previous_status": previous_status,
        "new_status": new_status,
        "reason": reason,
    }
    if document_id is not None:
        entry["document_id"] = document_id
    if details is not None:
        entry["details"] = details
    execute_supabase_query(supabase.table("kyc_audit_logs").insert(entry))


def list_users(
    supabase: Client,
    *,
    search: str | None = None,
    kyc_status: str | None = None,
    registered_from: str | None = None,
    registered_to: str | None = None,
    sort_by: str = "created_at",
    sort_order: str = "desc",
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    allowed_sort_fields = {"created_at", "full_name", "email", "overall_kyc_status"}
    if sort_by not in allowed_sort_fields:
        raise HTTPException(status_code=422, detail="Unsupported sort field.")
    if kyc_status and kyc_status not in {
        "not_started",
        "in_progress",
        "pending_review",
        "verified",
        "rejected",
        "partially_verified",
    }:
        raise HTTPException(status_code=422, detail="Unsupported KYC status.")
    query = supabase.table("kyc_users").select("*", count="exact")
    if search:
        safe_search = (
            search.replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
            .replace(",", "\\,")
            .replace("(", "\\(")
            .replace(")", "\\)")
        )
        query = query.or_(
            ",".join(
                f"{field}.ilike.%{safe_search}%"
                for field in ("full_name", "email", "phone", "user_code")
            )
        )
    if kyc_status:
        query = query.eq("overall_kyc_status", kyc_status)
    if registered_from:
        query = query.gte("created_at", registered_from)
    if registered_to:
        query = query.lte("created_at", registered_to)
    response = execute_supabase_query(
        query.order(sort_by, desc=sort_order == "desc").range(
            (page - 1) * page_size,
            page * page_size - 1,
        )
    )
    return {
        "items": _data(response),
        "total": response.count or 0,
        "page": page,
        "page_size": page_size,
    }


def create_user(
    supabase: Client,
    payload: UserCreate,
    actor_id: str,
) -> dict[str, Any]:
    existing = execute_supabase_query(
        supabase.table("kyc_users")
        .select("id")
        .eq("email", payload.email)
        .limit(1)
    )
    if _data(existing):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists.",
        )
    try:
        user = _single(
            execute_supabase_query(
                supabase.table("kyc_users")
                .insert(
                    {
                        **payload.model_dump(),
                        "overall_kyc_status": "not_started",
                    }
                )
                .select("*")
            ),
            "Created user",
        )
    except SupabasePersistenceError as exc:
        if exc.error_code == "23505":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A user with this email already exists.",
            ) from exc
        raise
    _write_audit(supabase, user["id"], actor_id, "user_created")
    return user


def get_user(supabase: Client, user_id: str) -> dict[str, Any]:
    return _single(
        execute_supabase_query(
            supabase.table("kyc_users").select("*").eq("id", user_id)
        ),
        "User",
    )


def update_user(
    supabase: Client,
    user_id: str,
    payload: UserUpdate,
    actor_id: str,
) -> dict[str, Any]:
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="No profile fields were supplied.")
    try:
        user = _single(
            execute_supabase_query(
                supabase.table("kyc_users")
                .update(changes)
                .eq("id", user_id)
                .select("*")
            ),
            "User",
        )
        _write_audit(supabase, user_id, actor_id, "user_profile_updated")
        return user
    except SupabasePersistenceError as exc:
        if exc.error_code == "23505":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A user with this email already exists.",
            ) from exc
        raise


def get_kyc_overview(supabase: Client, user_id: str) -> dict[str, Any]:
    user = get_user(supabase, user_id)
    case = _single(
        execute_supabase_query(
            supabase.table("kyc_cases").select("*").eq("user_id", user_id)
        ),
        "KYC case",
    )
    documents = _data(
        execute_supabase_query(
            supabase.table("kyc_documents")
            .select(
                "id,document_type,original_filename,mime_type,file_size,"
                "document_status,uploaded_at,expires_at,masked_identifier,ocr_status"
            )
            .eq("user_id", user_id)
            .is_("deleted_at", "null")
            .order("uploaded_at", desc=True)
        )
    )
    if documents:
        jobs = _data(
            execute_supabase_query(
                supabase.table("document_ocr_jobs")
                .select("document_id,last_error")
                .in_("document_id", [document["id"] for document in documents])
            )
        )
        errors_by_document = {
            job["document_id"]: job["last_error"] for job in jobs if job["last_error"]
        }
        documents = [
            {**document, "ocr_error": errors_by_document.get(document["id"])}
            for document in documents
        ]
    attempts = _data(
        execute_supabase_query(
            supabase.table("kyc_verification_attempts")
            .select("*")
            .eq("user_id", user_id)
            .order("created_at", desc=True)
        )
    )
    consents = _data(
        execute_supabase_query(
            supabase.table("kyc_consents")
            .select("*")
            .eq("user_id", user_id)
            .order("consent_timestamp", desc=True)
        )
    )
    return {"user": user, "case": case, "documents": documents, "attempts": attempts, "consents": consents}


def record_consent(
    supabase: Client,
    user_id: str,
    actor_id: str,
    verification_type: str,
    consent_given: bool,
    consent_version: str,
    consent_confirmed: bool,
) -> dict[str, Any]:
    get_user(supabase, user_id)
    record = _single(
        execute_supabase_query(
            supabase.table("kyc_consents")
            .insert(
                {
                    "user_id": user_id,
                    "verification_type": verification_type,
                    "consent_given": consent_given,
                    "consent_confirmed": consent_confirmed,
                    "consent_version": consent_version,
                    "consent_withdrawn_at": (
                        None if consent_given else datetime.now(UTC).isoformat()
                    ),
                }
            )
            .select("*")
        ),
        "Consent",
    )
    if not consent_given:
        _purge_ocr_after_consent_withdrawal(
            supabase,
            user_id,
            verification_type,
            actor_id,
        )
    _write_audit(
        supabase,
        user_id,
        actor_id,
        f"{verification_type}_consent_{'given' if consent_given else 'withdrawn'}",
        reason=(
            "Administrator confirmed the user explicitly provided consent."
            if consent_given
            else None
        ),
    )
    return record


def _has_current_consent(
    supabase: Client,
    user_id: str,
    verification_type: str,
) -> bool:
    response = execute_supabase_query(
        supabase.table("kyc_consents")
        .select("consent_given,consent_withdrawn_at")
        .eq("user_id", user_id)
        .eq("verification_type", verification_type)
        .order("consent_timestamp", desc=True)
        .limit(1)
    )
    records = _data(response)
    return bool(
        records
        and records[0].get("consent_given")
        and not records[0].get("consent_withdrawn_at")
    )


def _purge_ocr_after_consent_withdrawal(
    supabase: Client,
    user_id: str,
    document_type: str,
    actor_id: str,
) -> None:
    documents = _data(
        execute_supabase_query(
            supabase.table("kyc_documents")
            .select("id")
            .eq("user_id", user_id)
            .eq("document_type", document_type)
            .is_("deleted_at", "null")
        )
    )
    document_ids = [document["id"] for document in documents]
    if not document_ids:
        return
    execute_supabase_query(
        supabase.table("document_ocr_results")
        .delete()
        .in_("document_id", document_ids)
    )
    execute_supabase_query(
        supabase.table("document_ocr_jobs")
        .update(
            {
                "job_status": "failed",
                "last_error": "Consent was withdrawn; OCR data was removed.",
                "completed_at": datetime.now(UTC).isoformat(),
                "updated_at": datetime.now(UTC).isoformat(),
            }
        )
        .in_("document_id", document_ids)
        .in_("job_status", ["queued", "processing", "completed"])
    )
    execute_supabase_query(
        supabase.table("kyc_documents")
        .update({"ocr_status": "failed"})
        .in_("id", document_ids)
    )
    execute_supabase_query(
        supabase.table("kyc_audit_logs")
        .update({"details": {}})
        .eq("user_id", user_id)
        .in_("document_id", document_ids)
    )
    execute_supabase_query(
        supabase.table("kyc_audit_logs").insert(
            [
                {
                    "user_id": user_id,
                    "actor_id": actor_id,
                    "action": "document_ocr_deleted_consent_withdrawal",
                    "document_id": document_id,
                    "reason": "OCR data removed after consent withdrawal.",
                }
                for document_id in document_ids
            ]
        )
    )


async def upload_document(
    supabase: Client,
    user_id: str,
    actor_id: str,
    document_type: str,
    upload: UploadFile,
) -> dict[str, Any]:
    get_user(supabase, user_id)
    if document_type not in ALLOWED_DOCUMENT_TYPES:
        raise HTTPException(status_code=422, detail="Unsupported document type.")
    if not _has_current_consent(supabase, user_id, document_type):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Current explicit {document_type.upper()} consent is required.",
        )

    settings = get_settings()
    content = await upload.read(settings.kyc_max_upload_bytes + 1)
    supplied_filename = upload.filename or "document"
    detected_mime = _validate_document_content(
        content,
        document_type,
        supplied_filename,
        settings.kyc_max_upload_bytes,
    )

    checksum = hashlib.sha256(content).hexdigest()
    duplicate = _data(
        execute_supabase_query(
            supabase.table("kyc_documents")
            .select("id")
            .eq("user_id", user_id)
            .eq("file_checksum", checksum)
            .is_("deleted_at", "null")
            .limit(1)
        )
    )
    if duplicate:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This document has already been uploaded.",
        )

    document_id = str(uuid.uuid4())
    extension = {
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
        "application/pdf": ".pdf",
    }[detected_mime]
    path = f"{user_id}/{document_type}/{document_id}{extension}"
    filename = redact_sensitive_text(
        SAFE_FILENAME.sub("_", supplied_filename)[:160]
    )
    try:
        supabase.storage.from_(settings.kyc_storage_bucket).upload(
            path,
            content,
            {"content-type": detected_mime, "upsert": "false"},
        )
    except StorageException as exc:
        storage_detail = ""
        if isinstance(exc, StorageApiError):
            storage_detail = (
                f" Storage returned {exc.code} (HTTP {exc.status})."
            )
        logger.warning(
            "Private storage rejected KYC document upload "
            "(type=%s, code=%s, status=%s)",
            document_type,
            exc.code if isinstance(exc, StorageApiError) else "unknown",
            exc.status if isinstance(exc, StorageApiError) else "unknown",
        )
        raise HTTPException(
            status_code=503,
            detail=(
                "Private document storage rejected the upload. Verify that the "
                "private kyc-documents bucket exists and the API secret key has "
                f"storage access.{storage_detail}"
            ),
        ) from exc

    expires_at = datetime.now(UTC) + timedelta(
        hours=settings.kyc_document_retention_hours
    )
    try:
        record = _single(
            execute_supabase_query(
                supabase.table("kyc_documents")
                .insert(
                    {
                        "id": document_id,
                        "user_id": user_id,
                        "document_type": document_type,
                        "storage_bucket": settings.kyc_storage_bucket,
                        "storage_path": path,
                        "original_filename": filename,
                        "mime_type": detected_mime,
                        "file_size": len(content),
                        "file_checksum": checksum,
                        "upload_status": "uploaded",
                        "ocr_status": "queued",
                        "document_status": (
                            "pending_manual_review"
                            if document_type in {"photo", "aadhaar"}
                            else "pending_provider"
                        ),
                        "expires_at": expires_at.isoformat(),
                    }
                )
                .select(
                    "id,document_type,original_filename,mime_type,file_size,"
                    "document_status,uploaded_at,expires_at,ocr_status"
                )
            ),
            "Uploaded document",
        )
    except (SupabasePersistenceError, HTTPException) as upload_error:
        try:
            supabase.storage.from_(settings.kyc_storage_bucket).remove([path])
        except StorageException as cleanup_error:
            raise HTTPException(
                status_code=503,
                detail="Document metadata could not be saved and uploaded content cleanup failed.",
            ) from cleanup_error
        if isinstance(upload_error, SupabasePersistenceError) and upload_error.error_code == "23505":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This document has already been uploaded.",
            ) from upload_error
        raise

    try:
        execute_supabase_query(
            supabase.table("document_ocr_jobs").insert(
                {"document_id": document_id, "user_id": user_id}
            )
        )
    except SupabasePersistenceError:
        try:
            supabase.storage.from_(settings.kyc_storage_bucket).remove([path])
            execute_supabase_query(
                supabase.table("kyc_documents").delete().eq("id", document_id)
            )
        except (StorageException, SupabasePersistenceError) as cleanup_error:
            raise HTTPException(
                status_code=503,
                detail=(
                    "OCR could not be queued and document cleanup failed; "
                    "administrator cleanup is required."
                ),
            ) from cleanup_error
        raise

    initial_status = (
        "pending_manual_review"
        if document_type in {"photo", "aadhaar"}
        else "document_uploaded"
    )
    _update_case_status(supabase, user_id, document_type, initial_status)
    _write_audit(
        supabase,
        user_id,
        actor_id,
        f"{document_type}_document_uploaded",
        document_id=document_id,
    )
    return record


def _latest_document(
    supabase: Client,
    user_id: str,
    document_type: str,
) -> dict[str, Any]:
    return _single(
        execute_supabase_query(
            supabase.table("kyc_documents")
            .select("id,storage_path,expires_at,document_status")
            .eq("user_id", user_id)
            .eq("document_type", document_type)
            .is_("deleted_at", "null")
            .gt("expires_at", datetime.now(UTC).isoformat())
            .order("uploaded_at", desc=True)
            .limit(1)
        ),
        f"{document_type.upper()} document",
    )


def _save_attempt(
    supabase: Client,
    user_id: str,
    document_type: str,
    result: KycProviderResult,
) -> dict[str, Any]:
    return _single(
        execute_supabase_query(
            supabase.table("kyc_verification_attempts")
            .insert(
                {
                    "user_id": user_id,
                    "document_type": document_type,
                    "provider_name": result.provider_name,
                    "verification_status": result.status,
                    "provider_reference": result.provider_reference,
                    "sanitized_response": result.sanitized_response,
                    "failure_reason": result.failure_reason,
                }
            )
            .select("*")
        ),
        "Verification attempt",
    )


def verify_document(
    supabase: Client,
    user_id: str,
    actor_id: str,
    document_type: str,
) -> dict[str, Any]:
    get_user(supabase, user_id)
    if document_type == "aadhaar":
        if not _has_current_consent(supabase, user_id, "aadhaar"):
            raise HTTPException(
                status_code=409,
                detail="Current explicit Aadhaar consent is required.",
            )
        provider_result = AadhaarProviderNotConfigured().verify("")
    elif document_type == "pan":
        if not _has_current_consent(supabase, user_id, "pan"):
            raise HTTPException(
                status_code=409,
                detail="Current explicit PAN consent is required.",
            )
        document = _latest_document(supabase, user_id, "pan")
        provider_result = PanProviderNotConfigured().verify(document["storage_path"])
    elif document_type == "photo":
        if not _has_current_consent(supabase, user_id, "photo"):
            raise HTTPException(
                status_code=409,
                detail="Current explicit photo consent is required.",
            )
        document = _latest_document(supabase, user_id, "photo")
        provider_result = PhotoManualReviewProvider().verify(document["storage_path"])
    else:
        raise HTTPException(status_code=422, detail="Unsupported verification type.")

    attempt = _save_attempt(supabase, user_id, document_type, provider_result)
    transition = _update_case_status(
        supabase,
        user_id,
        document_type,
        provider_result.status,
    )
    _write_audit(
        supabase,
        user_id,
        actor_id,
        f"{document_type}_verification_attempted",
        transition["previous"],
        provider_result.status,
        provider_result.failure_reason,
    )
    return {
        "status": provider_result.status,
        "provider_name": provider_result.provider_name,
        "message": provider_result.failure_reason or (
            "Photo submitted for authorized administrator review."
        ),
        "attempt": attempt,
        "case": transition["case"],
    }


def review_photo(
    supabase: Client,
    user_id: str,
    actor_id: str,
    review: ManualPhotoReview,
) -> dict[str, Any]:
    get_user(supabase, user_id)
    if not _has_current_consent(supabase, user_id, "photo"):
        raise HTTPException(
            status_code=409,
            detail="Current explicit photo consent is required.",
        )
    document = _latest_document(supabase, user_id, "photo")
    if document.get("document_status") != "pending_manual_review":
        raise HTTPException(
            status_code=409,
            detail="The latest photo is not awaiting manual review.",
        )
    case_transition = _update_case_status(
        supabase,
        user_id,
        "photo",
        review.decision,
    )
    attempt = _save_attempt(
        supabase,
        user_id,
        "photo",
        KycProviderResult(
            status=review.decision,
            provider_name="manual-admin-review",
            sanitized_response={"decision": review.decision},
            failure_reason=review.reason if review.decision == "rejected" else None,
        ),
    )
    execute_supabase_query(
        supabase.table("kyc_documents")
        .update({"document_status": review.decision})
        .eq("id", document["id"])
    )
    _write_audit(
        supabase,
        user_id,
        actor_id,
        "photo_manual_review",
        case_transition["previous"],
        review.decision,
        review.reason,
    )
    return {"attempt": attempt, "case": case_transition["case"]}


def get_document_signed_url(
    supabase: Client,
    user_id: str,
    document_id: str,
    actor_id: str,
) -> dict[str, Any]:
    document = _single(
        execute_supabase_query(
            supabase.table("kyc_documents")
            .select(
                "id,storage_bucket,storage_path,expires_at,document_status,"
                "document_type,upload_status"
            )
            .eq("id", document_id)
            .eq("user_id", user_id)
            .is_("deleted_at", "null")
        ),
        "Document",
    )
    if datetime.fromisoformat(document["expires_at"]) <= datetime.now(UTC):
        raise HTTPException(status_code=410, detail="Document has expired.")
    if document["upload_status"] != "uploaded":
        raise HTTPException(
            status_code=410,
            detail="This document is unavailable and cannot be opened.",
        )
    if not _has_current_consent(supabase, user_id, document["document_type"]):
        raise HTTPException(
            status_code=409,
            detail="Current consent is required to access this document.",
        )
    try:
        result = supabase.storage.from_(document["storage_bucket"]).create_signed_url(
            document["storage_path"],
            60,
        )
    except StorageException as exc:
        raise HTTPException(
            status_code=503,
            detail="Private document access is unavailable.",
        ) from exc
    signed_url = result.get("signedURL") or result.get("signedUrl")
    if not signed_url:
        raise HTTPException(
            status_code=503,
            detail="Private document storage did not return a signed URL.",
        )
    _write_audit(
        supabase,
        user_id,
        actor_id,
        "document_signed_url_created",
        document_id=document_id,
    )
    return {"url": signed_url, "expires_in": 60}


def get_document_ocr(
    supabase: Client,
    user_id: str,
    document_id: str,
) -> dict[str, Any]:
    document = _single(
        execute_supabase_query(
            supabase.table("kyc_documents")
            .select("id,document_type,expires_at,deleted_at")
            .eq("id", document_id)
            .eq("user_id", user_id)
        ),
        "Document",
    )
    if document.get("deleted_at") or datetime.fromisoformat(document["expires_at"]) <= datetime.now(UTC):
        raise HTTPException(status_code=410, detail="Document has expired or was deleted.")
    if not _has_current_consent(supabase, user_id, document["document_type"]):
        raise HTTPException(
            status_code=409,
            detail="Current consent is required to access OCR results.",
        )
    result = _data(
        execute_supabase_query(
            supabase.table("document_ocr_results")
            .select(
                "id,document_id,ocr_engine,detected_language,detected_document_type,"
                "extracted_text_redacted,text_regions,extracted_fields,reviewed_fields,"
                "confidence_score,field_confidence,processing_duration,processed_at,"
                "review_status,reviewed_by,reviewed_at"
            )
            .eq("document_id", document_id)
            .eq("user_id", user_id)
            .limit(1)
        )
    )
    if not result:
        raise HTTPException(
            status_code=409,
            detail="OCR results are not available yet.",
        )
    return result[0]


def retry_document_ocr(
    supabase: Client,
    user_id: str,
    document_id: str,
) -> dict[str, str]:
    document = _single(
        execute_supabase_query(
            supabase.table("kyc_documents")
            .select("id,document_type,deleted_at,expires_at")
            .eq("id", document_id)
            .eq("user_id", user_id)
            .is_("deleted_at", "null")
        ),
        "Document",
    )
    if datetime.fromisoformat(document["expires_at"]) <= datetime.now(UTC):
        raise HTTPException(status_code=410, detail="Document has expired.")
    if not _has_current_consent(supabase, user_id, document["document_type"]):
        raise HTTPException(status_code=409, detail="Current consent is required to retry OCR.")
    job = _single(
        execute_supabase_query(
            supabase.table("document_ocr_jobs")
            .select("id,job_status")
            .eq("document_id", document_id)
        ),
        "OCR job",
    )
    if job["job_status"] != "failed":
        raise HTTPException(status_code=409, detail="Only failed OCR jobs can be retried.")
    now = datetime.now(UTC).isoformat()
    execute_supabase_query(
        supabase.table("document_ocr_jobs")
        .update(
            {
                "job_status": "queued",
                "attempts": 0,
                "last_error": None,
                "next_attempt_at": now,
                "started_at": None,
                "completed_at": None,
                "updated_at": now,
            }
        )
        .eq("id", job["id"])
        .eq("job_status", "failed")
    )
    execute_supabase_query(
        supabase.table("kyc_documents")
        .update({"ocr_status": "queued"})
        .eq("id", document_id)
    )
    return {"document_id": document_id, "ocr_status": "queued"}


def review_document_ocr(
    supabase: Client,
    user_id: str,
    document_id: str,
    actor_id: str,
    review: OcrReviewRequest,
) -> dict[str, Any]:
    current = get_document_ocr(supabase, user_id, document_id)
    safe_fields = {
        key: redact_sensitive_text(value)
        for key, value in review.reviewed_fields.items()
    }
    reviewed_at = datetime.now(UTC).isoformat()
    result = _single(
        execute_supabase_query(
            supabase.table("document_ocr_results")
            .update(
                {
                    "reviewed_fields": safe_fields,
                    "review_status": "reviewed",
                    "reviewed_by": actor_id,
                    "reviewed_at": reviewed_at,
                    "updated_at": reviewed_at,
                }
            )
            .eq("id", current["id"])
            .eq("document_id", document_id)
            .select(
                "id,document_id,ocr_engine,detected_language,detected_document_type,"
                "extracted_text_redacted,text_regions,extracted_fields,reviewed_fields,"
                "confidence_score,field_confidence,processing_duration,processed_at,"
                "review_status,reviewed_by,reviewed_at"
            )
        ),
        "OCR review",
    )
    _write_audit(
        supabase,
        user_id,
        actor_id,
        "document_ocr_reviewed",
        document_id=document_id,
        details={"reviewed_fields": safe_fields},
    )
    return result


def delete_document(
    supabase: Client,
    user_id: str,
    document_id: str,
    actor_id: str,
) -> None:
    document = _single(
        execute_supabase_query(
            supabase.table("kyc_documents")
            .select("id,storage_bucket,storage_path,deleted_at")
            .eq("id", document_id)
            .eq("user_id", user_id)
        ),
        "Document",
    )
    if document.get("deleted_at"):
        raise HTTPException(status_code=404, detail="Document was not found.")
    try:
        supabase.storage.from_(document["storage_bucket"]).remove(
            [document["storage_path"]]
        )
    except StorageException as exc:
        raise HTTPException(
            status_code=503,
            detail="Private document storage is unavailable; the document was not deleted.",
        ) from exc
    execute_supabase_query(
        supabase.table("document_ocr_results").delete().eq("document_id", document_id)
    )
    execute_supabase_query(
        supabase.table("document_ocr_jobs").delete().eq("document_id", document_id)
    )
    execute_supabase_query(
        supabase.table("kyc_audit_logs")
        .update({"details": {}})
        .eq("user_id", user_id)
        .eq("document_id", document_id)
    )
    execute_supabase_query(
        supabase.table("kyc_documents")
        .update(
            {
                "deleted_at": datetime.now(UTC).isoformat(),
                "original_filename": "deleted",
                "file_checksum": None,
                "ocr_status": "failed",
                "upload_status": "failed",
                "document_status": "deleted",
            }
        )
        .eq("id", document_id)
    )
    _write_audit(
        supabase,
        user_id,
        actor_id,
        "document_deleted_manual",
        document_id=document_id,
    )


def search_document_text(
    supabase: Client,
    user_id: str,
    query: str,
) -> list[dict[str, Any]]:
    search_query = query.strip()
    if not search_query:
        raise HTTPException(status_code=422, detail="A search query is required.")
    documents = _data(
        execute_supabase_query(
            supabase.table("kyc_documents")
            .select("id,document_type")
            .eq("user_id", user_id)
            .is_("deleted_at", "null")
            .gt("expires_at", datetime.now(UTC).isoformat())
        )
    )
    consented_types = {
        document["document_type"]
        for document in documents
        if _has_current_consent(supabase, user_id, document["document_type"])
    }
    permitted_ids = [
        document["id"]
        for document in documents
        if document["document_type"] in consented_types
    ]
    if not permitted_ids:
        return []
    return _data(
        execute_supabase_query(
            supabase.table("document_ocr_results")
            .select(
                "document_id,detected_document_type,review_status,"
                "extracted_text_redacted,created_at"
            )
            .eq("user_id", user_id)
            .in_("document_id", permitted_ids)
            .text_search(
                "extracted_text_redacted",
                search_query,
                options={"config": "simple", "type": "websearch"},
            )
            .order("created_at", desc=True)
            .limit(50)
        )
    )


def get_history(supabase: Client, user_id: str) -> dict[str, list[dict[str, Any]]]:
    get_user(supabase, user_id)
    attempts = _data(
        execute_supabase_query(
            supabase.table("kyc_verification_attempts")
            .select("*")
            .eq("user_id", user_id)
            .order("created_at", desc=True)
        )
    )
    audit_logs = _data(
        execute_supabase_query(
            supabase.table("kyc_audit_logs")
            .select("*")
            .eq("user_id", user_id)
            .order("created_at", desc=True)
        )
    )
    return {"attempts": attempts, "audit_logs": audit_logs}


def cleanup_expired_documents(supabase: Client) -> dict[str, int]:
    now = datetime.now(UTC).isoformat()
    expired = _data(
        execute_supabase_query(
            supabase.table("kyc_documents")
            .select("id,user_id,storage_bucket,storage_path")
            .lte("expires_at", now)
            .is_("deleted_at", "null")
        )
    )
    if not expired:
        return {"deleted": 0}
    by_bucket: dict[str, list[str]] = {}
    for record in expired:
        by_bucket.setdefault(record["storage_bucket"], []).append(record["storage_path"])
    try:
        for bucket, paths in by_bucket.items():
            supabase.storage.from_(bucket).remove(paths)
    except StorageException as exc:
        raise HTTPException(
            status_code=503,
            detail="Expired private documents could not be removed from storage.",
        ) from exc
    ids = [record["id"] for record in expired]
    execute_supabase_query(
        supabase.table("kyc_documents")
        .update({"deleted_at": now})
        .in_("id", ids)
    )
    execute_supabase_query(
        supabase.table("kyc_audit_logs").insert(
            [
                {
                    "user_id": record["user_id"],
                    "actor_id": "system-retention-cleanup",
                    "action": "document_deleted_retention",
                    "reason": "Document reached its configured retention deadline.",
                    "document_id": record["id"],
                }
                for record in expired
            ]
        )
    )
    execute_supabase_query(
        supabase.table("document_ocr_results")
        .delete()
        .in_("document_id", ids)
    )
    execute_supabase_query(
        supabase.table("kyc_audit_logs")
        .update({"details": {}})
        .in_("document_id", ids)
    )
    execute_supabase_query(
        supabase.table("document_ocr_jobs")
        .delete()
        .in_("document_id", ids)
    )
    return {"deleted": len(expired)}
