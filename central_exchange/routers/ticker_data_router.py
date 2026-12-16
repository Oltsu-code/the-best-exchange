from fastapi import APIRouter

router = APIRouter(prefix="/api/v1", tags=["ticker"])

@router.get("/{ticker}/price")
async def root(ticker: str):
    return {"yes": "this works", "TICKER": ticker}
