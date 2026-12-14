from fastapi import FastAPI
from pydantic import BaseModel

class User(BaseModel):
    name: str
    uuid: int

broker = FastAPI()

@broker.post("/user/new")
async def create_item(user: User):
    return user

