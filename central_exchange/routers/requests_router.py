from fastapi import APIRouter

router = APIRouter(prefix="/api/v1", tags=["ticker"])

@router.get("/{ticker}/buy")
async def root(ticker: str):
    return {"buy": "this shit", "TICKER": ticker}

@router.get("/{ticker}/sell")
async def root(ticker: str):
    return {"sell": "that shit", "TICKER": ticker}