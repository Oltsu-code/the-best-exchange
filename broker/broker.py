from fastapi import FastAPI
from pydantic import BaseModel

class User(BaseModel):
    name: str
    uuid: int

class Order(BaseModel):
    ticker: str
    uuid: int

broker = FastAPI()

@broker.post("/user/new")
async def create_item(user: User):
    return user

@broker.post("/user/buy")
async def create_item(order: Order):
    return order
