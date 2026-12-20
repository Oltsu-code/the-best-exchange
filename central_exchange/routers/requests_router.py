from fastapi import APIRouter, Depends, HTTPException, Security
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field, field_validator
from models import Broker, Order, OrderSide, Stock, Trade

router = APIRouter(prefix="/api/v1", tags=["orders"])

api_key_header = APIKeyHeader(name="Exchange-API-Key")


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


# authentication: the Exchange-API-Key header identifies which broker is calling,
# so the broker is taken from the key and never trusted from the request body
def current_broker(api_key: str = Security(api_key_header)) -> Broker:
    broker = Broker.get_by_api_key(api_key)
    if not broker:
        raise HTTPException(status_code=401, detail="Invalid API key")
    return broker


# authorization: a broker may only touch its own orders; foreign orders return 404,
# the same as missing ones, so brokers can't discover each other's order ids
def own_order(order_id: int, broker: Broker = Depends(current_broker)) -> Order:
    order = Order.get(order_id)
    if not order or order.broker_id != broker.id:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


@router.post("/order")
async def create_order(payload: OrderIn, broker: Broker = Depends(current_broker)):
    if payload.broker_id != broker.id:
        raise HTTPException(status_code=403, detail="Key does not belong to this broker")
    if not Stock.get(payload.ticker):
        raise HTTPException(status_code=404, detail="Ticker not found")

    # a retry with the same broker reference returns the original exchange order
    order = Order.get_by_reference(broker.id, payload.broker_order_ref)
    if order:
        if (
            order.ticker != payload.ticker
            or order.side != payload.side
            or order.price != payload.price
            or order.quantity != payload.quantity
        ):
            raise HTTPException(status_code=409, detail="Order reference already used for a different order")
        return {
            "success": True,
            "orderId": order.id,
            "order": order_response(order),
            "trades": [trade.__dict__ for trade in Trade.for_order(order.id)],
        }

    order = Order.create(**payload.model_dump())
    return {
        "success": True,
        "orderId": order.id,
        "order": order_response(order),
        "trades": [trade.__dict__ for trade in Trade.for_order(order.id)],
    }


@router.get("/order/{order_id}")
async def get_order(order: Order = Depends(own_order)):
    return order_response(order)


@router.get("/order/{order_id}/trades")
async def get_order_trades(order: Order = Depends(own_order)):
    return [trade.__dict__ for trade in Trade.for_order(order.id)]


@router.post("/order/{order_id}/cancel")
async def cancel_order(order: Order = Depends(own_order)):
    try:
        order.cancel()
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return order_response(order)