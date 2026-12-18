from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from uuid import UUID
import sqlite3
import os
import secrets
from fastapi import FastAPI, HTTPException, Depends, Security
from fastapi.security import APIKeyHeader
from dotenv import load_dotenv

load_dotenv()


SERVER_API_KEY = os.environ.get("BROKER_API_KEY")

if not SERVER_API_KEY: 
    raise RuntimeError("BROKER_API_KEY env variable not set")
api_key_header = APIKeyHeader(name="Broker-API-Key")

def verify_api_key(api_key: str = Security(api_key_header)):  # Security() wraps secrets to prevent leakage
    if not secrets.compare_digest(api_key, SERVER_API_KEY):
        raise HTTPException(status_code=403, detail="Invalid API Key")
    return api_key

broker = FastAPI(dependencies=[Depends(verify_api_key)]) # the FastAPI depends on the API key verification; doesn't start without it. 

class User(BaseModel):
    name: str
    uuid: UUID
    money: float
    password: str

class Order(BaseModel):
    ticker: str
    user_uuid: UUID
    type: str

def get_db(): 
    os.makedirs("data", exist_ok=True)
    conn = sqlite3.connect("data/broker.db")
    conn.row_factory = sqlite3.Row 
    return conn

@broker.on_event("startup")
def intit_db(): 
    with get_db() as conn: 
        conn.execute(""" CREATE TABLE IF NOT EXISTS users (
                uuid TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                money REAL NOT NULL,
                password TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticker TEXT NOT NULL,
                user_uuid TEXT NOT NULL,
                FOREIGN KEY (user_uuid) REFERENCES users (uuid)
            )
        """)

@broker.post("/user/new", response_model=User)
async def create_user(user: User):
    with get_db() as conn: 
        try: 
            conn.execute(
                "INSERT INTO users (uuid, name, money, password) VALUES (?, ?, ?, ?)", 
                (str(user.uuid), user.name, user.money, user.password)
            )
        except sqlite3.IntegrityError: # Thrown if UUID already exists
            raise HTTPException(status_code=409, detail="User already exists with same UUID") # 409: Request interferes with target endpoint data. 
    return user

@broker.post("/user/buy", response_model=Order)
async def create_order(order: Order):
    with get_db() as conn: 
        existing_user = conn.execute( # returns boolean
            "SELECT uuid FROM users WHERE uuid = ?", 
            (str(order.user_uuid),)
        ).fetchone() # fetch one matching row from query response. 
 
        if not existing_user: 
            raise HTTPException(status_code=404, detail="User not found")

        conn.execute(
            "INSERT INTO orders (ticker, user_uuid) VALUES (?, ?)",
            (order.ticker, str(order.user_uuid))
        )
        conn.commit()
    return order

import uvicorn
if __name__ == "__main__":
    uvicorn.run(broker, host="0.0.0.0", port=8001)


