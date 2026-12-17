from fastapi import FastAPI, HHTPException 
from pydantic import BaseModel
from uuid import UUID

class User(BaseModel):
    name: str
    uuid: UUID
    money: int

class Order(BaseModel):
    ticker: str
    user_uuid: UUID

broker = FastAPI()

users_db: dict[UUID, User] = {}
orders_db: list[Order] = []


@broker.post("/user/new", response_model=User)
async def create_user(user: User):
    if user.uuid in users_db: 
        raise HTTPException(status_code=409, detail="User already exists with same UUID") # 409: request not completed; clashes with state of target resource

    users_db[user.uuid] = user 
    return user

@broker.post("/user/buy", response_model=Order)
async def create_order(order: Order):
    if order.user_uuid not in users_db:
        raise HTTPException(status_code=404, detail="User not found")

    orders_db.append(order)
    return order


