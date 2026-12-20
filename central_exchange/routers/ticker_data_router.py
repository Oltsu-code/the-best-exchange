from dataclasses import asdict

from fastapi import APIRouter, HTTPException

from models import Order, Stock, Trade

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


@router.get("/book/{ticker}")
async def get_order_book(ticker: str):
    if not Stock.get(ticker):
        raise HTTPException(status_code=404, detail="Ticker not found")

    # expose price levels and remaining size without publishing broker identifiers
    buys = {}
    sells = {}
    for order in Order.get_open(ticker, side="BUY"):
        level = buys.setdefault(order.price, {"price": order.price, "quantity": 0, "orders": 0})
        level["quantity"] += order.remaining_quantity
        level["orders"] += 1
    for order in Order.get_open(ticker, side="SELL"):
        level = sells.setdefault(order.price, {"price": order.price, "quantity": 0, "orders": 0})
        level["quantity"] += order.remaining_quantity
        level["orders"] += 1

    return {
        "ticker": ticker.upper(),
        "buys": sorted(buys.values(), key=lambda level: level["price"], reverse=True),
        "sells": sorted(sells.values(), key=lambda level: level["price"]),
    }


@router.get("/trades/{ticker}")
async def list_trades(ticker: str):
    if not Stock.get(ticker):
        raise HTTPException(status_code=404, detail="Ticker not found")
    return [asdict(trade) for trade in Trade.recent(ticker)]