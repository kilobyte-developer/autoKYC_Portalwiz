from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.supabase import (
    SupabaseConfigurationError,
    SupabasePersistenceError,
)
from app.providers.base import ReraProviderError
from app.routes.auth import router as auth_router
from app.routes.kyc import router as kyc_router
from app.routes.rera import router as rera_router
from app.routes.test_db import router as test_db_router

app = FastAPI(
    title="RERA Intelligence API",
    description="Maharashtra RERA project verification API.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(test_db_router)
app.include_router(auth_router)
app.include_router(kyc_router)
app.include_router(rera_router, prefix="/api/v1/rera", tags=["RERA verification"])


@app.exception_handler(SupabaseConfigurationError)
async def supabase_configuration_error(
    request: Request,
    exc: SupabaseConfigurationError,
) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.exception_handler(SupabasePersistenceError)
async def supabase_persistence_error(
    request: Request,
    exc: SupabasePersistenceError,
) -> JSONResponse:
    content = {"detail": str(exc), "error_kind": exc.error_kind}
    if exc.error_code:
        content["error_code"] = exc.error_code
    return JSONResponse(status_code=503, content=content)


@app.exception_handler(ReraProviderError)
async def rera_provider_error(
    request: Request,
    exc: ReraProviderError,
) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "detail": str(exc),
            "code": exc.code,
            "official_source_url": exc.official_source_url,
            "verification_run_id": exc.verification_run_id,
        },
    )


@app.get("/health", tags=["Health"])
def health_check() -> dict[str, str]:
    return {"status": "ok", "message": "RERA Intelligence API is running"}
