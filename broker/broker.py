from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from uuid import UUID
import sqlite3
import os
import secrets
from fastapi import FastAPI, HTTPException, Depends, Security
from fastapi.security import APIKeyHeader
from dotenv import load_dotenv
from typing import Literal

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
    quantity: int = Field(gt=0)
    side: Literal["BUY", "SELL"] = "BUY"

def get_db(): 
    os.makedirs("data", exist_ok=True)
    conn = sqlite3.connect("data/broker.db")
    conn.row_factory = sqlite3.Row 
    return conn

@broker.on_event("startup")
def intit_db():
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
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
                side TEXT NOT NULL DEFAULT 'BUY',
                quantity INTEGER NOT NULL,
                FOREIGN KEY (user_uuid) REFERENCES users (uuid)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS holdings (
                user_uuid TEXT NOT NULL,
                ticker TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                PRIMARY KEY (user_uuid, ticker),
                FOREIGN KEY (user_uuid) REFERENCES users (uuid)
            )
        """)
        
class SignIn(BaseModel):
    name: str
    password: str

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

class SignIn(BaseModel):
    name: str
    password: str

@broker.post("/user/signin", response_model=User)
async def sign_in(creds: SignIn):
    with get_db() as conn:
        row = conn.execute(
            "SELECT uuid, name, money, password FROM users WHERE name = ?", (creds.name,)
        ).fetchone()
    if not row or not secrets.compare_digest(row["password"], creds.password):
        raise HTTPException(status_code=401, detail="Wrong name or password")
    return User(**dict(row))

def place_order(order: Order, side: str) -> Order:
    ticker = order.ticker.upper()
    with get_db() as conn:
        user = conn.execute( # Does user exist
            "SELECT uuid FROM users WHERE uuid = ?", (str(order.user_uuid),)
        ).fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        if side == "SELL":
            row = conn.execute( # Holdings after this order
                "SELECT quantity FROM holdings WHERE user_uuid = ? AND ticker = ?",
                (str(order.user_uuid), ticker),
            ).fetchone()
            owned = row["quantity"] if row else 0
            if owned < order.quantity:
                raise HTTPException(status_code=400, detail=f"You only own {owned} {ticker}")

                # Holdings after this order
        change = order.quantity if side == "BUY" else -order.quantity
        conn.execute( # save the new amount and log the order
            """
            INSERT INTO holdings (user_uuid, ticker, quantity) VALUES (?, ?, ?)
            ON CONFLICT (user_uuid, ticker) DO UPDATE SET quantity = quantity + excluded.quantity
            """,
            (str(order.user_uuid), ticker, change),
        )
        conn.execute( # Save the new amount and log the order
            "INSERT INTO orders (ticker, user_uuid, side, quantity) VALUES (?, ?, ?, ?)",
            (ticker, str(order.user_uuid), side, order.quantity),
        )
    return order.model_copy(update={"ticker": ticker, "side": side})

@broker.post("/user/buy", response_model=Order)
async def create_buy(order: Order):
    return place_order(order, "BUY")

@broker.post("/user/sell", response_model=Order)
async def create_sell(order: Order):
    return place_order(order, "SELL")

@broker.get("/user/{user_uuid}/holdings")
async def get_holdings(user_uuid: UUID):
    with get_db() as conn:
        rows = conn.execute(
            "SELECT ticker, quantity FROM holdings WHERE user_uuid = ? AND quantity > 0 ORDER BY ticker",
            (str(user_uuid),),
        ).fetchall()
    return [dict(r) for r in rows]

@broker.get("/user/{user_uuid}/money")
async def get_money(user_uuid: UUID):
    with get_db() as conn:
        row = conn.execute(
            "SELECT money FROM users WHERE uuid = ?", (str(user_uuid),)
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="User not found")
    return {"money": row["money"]}

import uvicorn
if __name__ == "__main__":
    uvicorn.run(broker, host="0.0.0.0", port=8001)


