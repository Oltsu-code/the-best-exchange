from fastapi import APIRouter

router = APIRouter(prefix="/api/v1", tags=["misc"])

@router.get("/health")
async def health():
    return {"status": "ok"}