import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException, UploadFile, status
from storage3.exceptions import StorageException
from supabase import Client

from app.core.config import get_settings
from app.core.supabase import SupabasePersistenceError, execute_supabase_query
from app.providers.kyc import (
    AadhaarProviderNotConfigured,
    KycProviderResult,
    PanProviderNotConfigured,
    PhotoManualReviewProvider,
)
from app.schemas.kyc import ManualPhotoReview, UserCreate, UserUpdate

ALLOWED_DOCUMENT_TYPES: dict[str, set[str]] = {
    "pan": {"image/jpeg", "image/png", "image/webp", "application/pdf"},
    "photo": {"image/jpeg", "image/png", "image/webp"},
}
ALLOWED_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/webp": (b"RIFF",),
    "application/pdf": (b"%PDF-",),
}
SAFE_FILENAME = re.compile(r"[^A-Za-z0-9._-]+")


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
) -> None:
    execute_supabase_query(
        supabase.table("kyc_audit_logs").insert(
            {
                "user_id": user_id,
                "actor_id": actor_id,
                "action": action,
                "previous_status": previous_status,
                "new_status": new_status,
                "reason": reason,
            }
        )
    )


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
                "document_status,uploaded_at,expires_at,masked_identifier"
            )
            .eq("user_id", user_id)
            .is_("deleted_at", "null")
            .order("uploaded_at", desc=True)
        )
    )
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


async def upload_document(
    supabase: Client,
    user_id: str,
    actor_id: str,
    document_type: str,
    upload: UploadFile,
) -> dict[str, Any]:
    get_user(supabase, user_id)
    if document_type == "aadhaar":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Aadhaar document upload and verification are currently on hold.",
        )
    if document_type not in ALLOWED_DOCUMENT_TYPES:
        raise HTTPException(status_code=422, detail="Unsupported document type.")
    if not _has_current_consent(supabase, user_id, document_type):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Current explicit {document_type.upper()} consent is required.",
        )

    settings = get_settings()
    if upload.content_type not in ALLOWED_DOCUMENT_TYPES[document_type]:
        raise HTTPException(status_code=415, detail="This file format is not supported.")
    content = await upload.read(settings.kyc_max_upload_bytes + 1)
    if not content or len(content) > settings.kyc_max_upload_bytes:
        raise HTTPException(
            status_code=413,
            detail="The document is empty or exceeds the configured upload limit.",
        )
    signatures = ALLOWED_SIGNATURES[upload.content_type]
    if not any(content.startswith(signature) for signature in signatures):
        raise HTTPException(status_code=415, detail="File content does not match its format.")
    if upload.content_type == "image/webp" and content[8:12] != b"WEBP":
        raise HTTPException(status_code=415, detail="File content does not match its format.")

    document_id = str(uuid.uuid4())
    extension = {
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
        "application/pdf": ".pdf",
    }[upload.content_type]
    path = f"{user_id}/{document_id}{extension}"
    filename = SAFE_FILENAME.sub("_", (upload.filename or "document"))[:160]
    try:
        supabase.storage.from_(settings.kyc_storage_bucket).upload(
            path,
            content,
            {"content-type": upload.content_type, "upsert": "false"},
        )
    except StorageException as exc:
        raise HTTPException(
            status_code=503,
            detail="Private document storage is unavailable or rejected the upload.",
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
                        "storage_path": path,
                        "original_filename": filename,
                        "mime_type": upload.content_type,
                        "file_size": len(content),
                        "document_status": (
                            "pending_manual_review"
                            if document_type == "photo"
                            else "pending_provider"
                        ),
                        "expires_at": expires_at.isoformat(),
                    }
                )
                .select(
                    "id,document_type,original_filename,mime_type,file_size,"
                    "document_status,uploaded_at,expires_at"
                )
            ),
            "Uploaded document",
        )
    except (SupabasePersistenceError, HTTPException):
        try:
            supabase.storage.from_(settings.kyc_storage_bucket).remove([path])
        except StorageException as cleanup_error:
            raise HTTPException(
                status_code=503,
                detail="Document metadata could not be saved and uploaded content cleanup failed.",
            ) from cleanup_error
        raise

    initial_status = (
        "pending_manual_review" if document_type == "photo" else "document_uploaded"
    )
    _update_case_status(supabase, user_id, document_type, initial_status)
    _write_audit(supabase, user_id, actor_id, f"{document_type}_document_uploaded")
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
            .select("id,storage_path,expires_at,document_status,document_type")
            .eq("id", document_id)
            .eq("user_id", user_id)
            .is_("deleted_at", "null")
        ),
        "Document",
    )
    if datetime.fromisoformat(document["expires_at"]) <= datetime.now(UTC):
        raise HTTPException(status_code=410, detail="Document has expired.")
    if not _has_current_consent(supabase, user_id, document["document_type"]):
        raise HTTPException(
            status_code=409,
            detail="Current consent is required to access this document.",
        )
    settings = get_settings()
    try:
        result = supabase.storage.from_(settings.kyc_storage_bucket).create_signed_url(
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
    )
    return {"url": signed_url, "expires_in": 60}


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
            .select("id,user_id,storage_path")
            .lte("expires_at", now)
            .is_("deleted_at", "null")
        )
    )
    if not expired:
        return {"deleted": 0}
    settings = get_settings()
    try:
        supabase.storage.from_(settings.kyc_storage_bucket).remove(
            [record["storage_path"] for record in expired]
        )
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
                }
                for record in expired
            ]
        )
    )
    return {"deleted": len(expired)}
