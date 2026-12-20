import os
import secrets
import sqlite3
from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException, Security
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field

from models import Broker, Order, OrderSide, Stock, Trade

admin_key_header = APIKeyHeader(name="Exchange-Admin-API-Key", auto_error=False)


def require_admin_key(api_key: str | None = Security(admin_key_header)) -> None:
    configured_key = os.getenv("EXCHANGE_ADMIN_API_KEY", "")
    if len(configured_key.encode("utf-8")) < 32:
        raise HTTPException(
            status_code=503,
            detail="Admin API is disabled; configure a strong EXCHANGE_ADMIN_API_KEY.",
        )
    if not api_key or not secrets.compare_digest(
        api_key.encode("utf-8"), configured_key.encode("utf-8")
    ):
        raise HTTPException(status_code=401, detail="Invalid admin API key")


router = APIRouter(
    prefix="/admin/v1",
    tags=["admin"],
    dependencies=[Depends(require_admin_key)],
)


class BrokerIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class StockIn(BaseModel):
    ticker: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=100)
    last_price: int = Field(default=0, ge=0)


class PriceIn(BaseModel):
    price: int = Field(ge=0)


class OrderIn(BaseModel):
    broker_id: int = Field(gt=0)
    broker_order_ref: str = Field(min_length=1)
    ticker: str = Field(min_length=1, max_length=20)
    side: OrderSide
    price: int = Field(gt=0)
    quantity: int = Field(gt=0)


def order_response(order: Order) -> dict:
    return {
        "id": order.id,
        "broker_id": order.broker_id,
        "broker_order_ref": order.broker_order_ref,
        "ticker": order.ticker,
        "side": order.side,
        "price": order.price,
        "quantity": order.quantity,
        "filled_quantity": order.filled_quantity,
        "remaining_quantity": order.remaining_quantity,
        "status": order.status,
    }


@router.post("/brokers")
def create_broker(payload: BrokerIn):
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Broker name cannot be empty")
    try:
        broker = Broker.create(name)
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail="Broker name already exists") from exc
    return asdict(broker)


@router.post("/stocks")
def create_stock(payload: StockIn):
    ticker = payload.ticker.strip().upper()
    name = payload.name.strip()
    if not ticker or not name:
        raise HTTPException(status_code=422, detail="Ticker and name cannot be empty")
    try:
        stock = Stock.create(ticker, name, payload.last_price)
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail="Ticker already exists") from exc
    return asdict(stock)


@router.get("/stocks")
def list_stocks():
    return [asdict(stock) for stock in Stock.all()]


@router.put("/stocks/{ticker}/price")
def update_stock_price(ticker: str, payload: PriceIn):
    stock = Stock.get(ticker)
    if not stock:
        raise HTTPException(status_code=404, detail="Ticker not found")
    stock.update_price(payload.price)
    return asdict(stock)


@router.get("/book/{ticker}")
def get_order_book(ticker: str):
    stock = Stock.get(ticker)
    if not stock:
        raise HTTPException(status_code=404, detail="Ticker not found")
    return {
        "buys": [asdict(order) for order in Order.get_open(ticker, side="BUY")],
        "sells": [asdict(order) for order in Order.get_open(ticker, side="SELL")],
    }


@router.post("/orders")
def create_order(payload: OrderIn):
    ticker = payload.ticker.strip().upper()
    broker = Broker.get(payload.broker_id)
    if not broker:
        raise HTTPException(status_code=404, detail="Broker not found")
    if not Stock.get(ticker):
        raise HTTPException(status_code=404, detail="Ticker not found")
    try:
        order = Order.create(
            broker_id=payload.broker_id,
            broker_order_ref=payload.broker_order_ref,
            ticker=ticker,
            side=payload.side,
            price=payload.price,
            quantity=payload.quantity,
        )
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail="Order reference already exists") from exc
    return order_response(order)


@router.get("/orders/{order_id}")
def get_order(order_id: int):
    order = Order.get(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return order_response(order)


@router.post("/orders/{order_id}/cancel")
def cancel_order(order_id: int):
    order = Order.get(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    try:
        order.cancel()
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return order_response(order)


@router.get("/trades/{ticker}")
def list_trades(ticker: str):
    if not Stock.get(ticker):
        raise HTTPException(status_code=404, detail="Ticker not found")
    return [asdict(trade) for trade in Trade.recent(ticker)]