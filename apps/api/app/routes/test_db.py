from typing import Annotated

from fastapi import APIRouter, Depends
from supabase import Client

from app.core.supabase import execute_supabase_query, get_supabase_client

router = APIRouter()


@router.get("/test-db")
def test_database(
    supabase: Annotated[Client, Depends(get_supabase_client)],
) -> dict[str, object]:
    response = execute_supabase_query(
        supabase.table("rera_projects").select("id").limit(1)
    )
    return {"connected": True, "data": response.data}
