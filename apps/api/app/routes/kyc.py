from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status
from supabase import Client

from app.core.auth import AdminDependency
from app.core.supabase import get_supabase_client
from app.schemas.kyc import (
    ConsentRequest,
    KycHistory,
    KycOverview,
    KycStatusResponse,
    ManualPhotoReview,
    OcrReviewRequest,
    UserCreate,
    UserListResponse,
    UserRecord,
    UserUpdate,
    VerificationType,
)
from app.services import kyc

router = APIRouter(prefix="/api/v1", tags=["administrator KYC"])
SupabaseDependency = Annotated[Client, Depends(get_supabase_client)]


@router.get("/users", response_model=UserListResponse)
def list_users(
    admin: AdminDependency,
    supabase: SupabaseDependency,
    search: str | None = Query(default=None, max_length=100),
    kyc_status: str | None = Query(default=None, max_length=32),
    registered_from: datetime | None = None,
    registered_to: datetime | None = None,
    sort_by: str = Query(default="created_at", max_length=32),
    sort_order: Literal["asc", "desc"] = "desc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> dict[str, object]:
    del admin
    return kyc.list_users(
        supabase,
        search=search,
        kyc_status=kyc_status,
        registered_from=registered_from.isoformat() if registered_from else None,
        registered_to=registered_to.isoformat() if registered_to else None,
        sort_by=sort_by,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
    )


@router.post("/users", response_model=UserRecord, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    admin: AdminDependency,
    supabase: SupabaseDependency,
) -> dict[str, object]:
    return kyc.create_user(supabase, payload, admin.email)


@router.get("/users/{user_id}", response_model=UserRecord)
def get_user(
    user_id: UUID,
    admin: AdminDependency,
    supabase: SupabaseDependency,
) -> dict[str, object]:
    del admin
    return kyc.get_user(supabase, str(user_id))


@router.patch("/users/{user_id}", response_model=UserRecord)
def update_user(
    user_id: UUID,
    payload: UserUpdate,
    admin: AdminDependency,
    supabase: SupabaseDependency,
) -> dict[str, object]:
    return kyc.update_user(
        supabase,
        str(user_id),
        payload,
        admin.email,
    )


@router.get("/users/{user_id}/kyc", response_model=KycOverview)
def get_kyc_overview(
    user_id: UUID,
    admin: AdminDependency,
    supabase: SupabaseDependency,
) -> dict[str, object]:
    del admin
    return kyc.get_kyc_overview(supabase, str(user_id))


@router.post(
    "/users/{user_id}/consents",
    status_code=status.HTTP_201_CREATED,
)
def record_consent(
    user_id: UUID,
    payload: ConsentRequest,
    admin: AdminDependency,
    supabase: SupabaseDependency,
) -> dict[str, object]:
    return kyc.record_consent(
        supabase,
        str(user_id),
        admin.email,
        payload.verification_type,
        payload.consent_given,
        payload.consent_version,
        payload.consent_confirmed,
    )


@router.post(
    "/users/{user_id}/documents/{document_type}",
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    user_id: UUID,
    document_type: Literal["aadhaar", "pan", "photo"],
    admin: AdminDependency,
    supabase: SupabaseDependency,
    file: Annotated[UploadFile, File()],
) -> dict[str, object]:
    return await kyc.upload_document(
        supabase,
        str(user_id),
        admin.email,
        document_type,
        file,
    )


@router.get("/users/{user_id}/documents/search")
def search_user_documents(
    user_id: UUID,
    admin: AdminDependency,
    supabase: SupabaseDependency,
    query: str = Query(min_length=1, max_length=120),
) -> list[dict[str, object]]:
    del admin
    return kyc.search_document_text(supabase, str(user_id), query)


@router.get("/users/{user_id}/documents/{document_id}/ocr")
def get_document_ocr(
    user_id: UUID,
    document_id: UUID,
    admin: AdminDependency,
    supabase: SupabaseDependency,
) -> dict[str, object]:
    del admin
    return kyc.get_document_ocr(supabase, str(user_id), str(document_id))


@router.post("/users/{user_id}/documents/{document_id}/ocr/retry")
def retry_document_ocr(
    user_id: UUID,
    document_id: UUID,
    admin: AdminDependency,
    supabase: SupabaseDependency,
) -> dict[str, str]:
    del admin
    return kyc.retry_document_ocr(supabase, str(user_id), str(document_id))


@router.patch("/users/{user_id}/documents/{document_id}/ocr/review")
def review_document_ocr(
    user_id: UUID,
    document_id: UUID,
    payload: OcrReviewRequest,
    admin: AdminDependency,
    supabase: SupabaseDependency,
) -> dict[str, object]:
    return kyc.review_document_ocr(
        supabase,
        str(user_id),
        str(document_id),
        admin.email,
        payload,
    )


@router.delete(
    "/users/{user_id}/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_document(
    user_id: UUID,
    document_id: UUID,
    admin: AdminDependency,
    supabase: SupabaseDependency,
) -> Response:
    kyc.delete_document(supabase, str(user_id), str(document_id), admin.email)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/users/{user_id}/verify/{document_type}",
    response_model=KycStatusResponse,
)
def verify_document(
    user_id: UUID,
    document_type: VerificationType,
    admin: AdminDependency,
    supabase: SupabaseDependency,
) -> dict[str, object]:
    result = kyc.verify_document(
        supabase,
        str(user_id),
        admin.email,
        document_type,
    )
    return {
        "status": result["status"],
        "provider_name": result["provider_name"],
        "message": result["message"],
    }


@router.post("/users/{user_id}/photo-review")
def review_photo(
    user_id: UUID,
    payload: ManualPhotoReview,
    admin: AdminDependency,
    supabase: SupabaseDependency,
) -> dict[str, object]:
    return kyc.review_photo(
        supabase,
        str(user_id),
        admin.email,
        payload,
    )


@router.get("/users/{user_id}/documents/{document_id}/signed-url")
def get_document_signed_url(
    user_id: UUID,
    document_id: UUID,
    admin: AdminDependency,
    supabase: SupabaseDependency,
) -> dict[str, object]:
    return kyc.get_document_signed_url(
        supabase,
        str(user_id),
        str(document_id),
        admin.email,
    )


@router.get("/users/{user_id}/history", response_model=KycHistory)
def get_history(
    user_id: UUID,
    admin: AdminDependency,
    supabase: SupabaseDependency,
) -> dict[str, object]:
    del admin
    return kyc.get_history(supabase, str(user_id))


@router.post("/admin/kyc/cleanup-expired")
def cleanup_expired_documents(
    admin: AdminDependency,
    supabase: SupabaseDependency,
) -> dict[str, int]:
    del admin
    return kyc.cleanup_expired_documents(supabase)
