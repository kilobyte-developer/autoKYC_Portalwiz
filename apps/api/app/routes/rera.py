from fastapi import APIRouter

from app.core.supabase import get_supabase_client
from app.providers.factory import get_rera_provider
from app.schemas.rera import VerificationResponse, VerifyRequest
from app.services.verification import verify_rera

router = APIRouter()


@router.post("/verify", response_model=VerificationResponse)
def verify_project(request: VerifyRequest) -> VerificationResponse:
    provider = get_rera_provider()
    return verify_rera(request, get_supabase_client(), provider)
