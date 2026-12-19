from fastapi import APIRouter, HTTPException
from models import Stock
from dataclasses import asdict

router = APIRouter(prefix="/api/v1", tags=["ticker"])

@router.get("/{ticker}/price")
async def get_price(ticker: str):
    stock = Stock.get(ticker)
    if not stock:
        raise HTTPException(status_code=404, detail="Ticker not found")
    return {"latestPrice": stock.last_price}

@router.get("/stocks")
async def list_stocks():
    return [asdict(s) for s in Stock.all()]