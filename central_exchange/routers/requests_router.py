from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator
from models import Broker, Order, OrderSide, Stock, Trade

router = APIRouter(prefix="/api/v1", tags=["orders"])

class OrderIn(BaseModel):
    broker_id: int = Field(gt=0)
    broker_order_ref: str = Field(min_length=1)
    ticker: str = Field(min_length=1, max_length=20)
    side: OrderSide
    price: int = Field(gt=0)
    quantity: int = Field(gt=0)

    @field_validator("broker_order_ref")
    @classmethod
    def normalize_order_ref(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("broker_order_ref cannot be empty")
        return value

    @field_validator("ticker")
    @classmethod
    def normalize_ticker(cls, value: str) -> str:
        value = value.strip().upper()
        if not value:
            raise ValueError("ticker cannot be empty")
        return value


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


@router.post("/order")
async def create_order(payload: OrderIn):
    if not Broker.get(payload.broker_id):
        raise HTTPException(status_code=404, detail="Broker not found")
    if not Stock.get(payload.ticker):
        raise HTTPException(status_code=404, detail="Ticker not found")

    order = Order.create(**payload.model_dump())
    return {
        "success": True,
        "orderId": order.id,
        "order": order_response(order),
        "trades": [trade.__dict__ for trade in Trade.for_order(order.id)],
    }

@router.get("/order/{order_id}")
async def get_order(order_id: int):
    order = Order.get(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return order_response(order)


@router.get("/order/{order_id}/trades")
async def get_order_trades(order_id: int):
    if not Order.get(order_id):
        raise HTTPException(status_code=404, detail="Order not found")
    return [trade.__dict__ for trade in Trade.for_order(order_id)]


@router.post("/order/{order_id}/cancel")
async def cancel_order(order_id: int):
    order = Order.get(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    try:
        order.cancel()
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return order_response(order)
