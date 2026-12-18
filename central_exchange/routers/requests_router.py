from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from models import Order, OrderSide

router = APIRouter(prefix="/api/v1", tags=["ticker"])

class OrderIn(BaseModel):
    broker_id: int
    broker_order_ref: str
    ticker: str
    side: OrderSide
    price: int
    quantity: int

@router.post("/order")
async def create_order(payload: OrderIn):
    try:
        new_order = Order.create(**payload.model_dump())
        return {
            "success": True,
            "orderId": new_order.id
        }
    except Exception as e:
        print(f"DB Error: {e}")
        raise HTTPException(status_code=500, detail="Could not create the order!")

@router.get("/order/{order_id}")
async def get_order(order_id: int):
    order = Order.get(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return order
