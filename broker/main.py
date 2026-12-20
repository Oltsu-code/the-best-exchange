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
import requests

load_dotenv()


SERVER_API_KEY = os.environ.get("BROKER_API_KEY")

if not SERVER_API_KEY: 
    raise RuntimeError("BROKER_API_KEY env variable not set")
api_key_header = APIKeyHeader(name="Broker-API-Key")

def verify_api_key(api_key: str = Security(api_key_header)):  # Security() wraps secrets to prevent leakage
    if not secrets.compare_digest(api_key, SERVER_API_KEY):
        raise HTTPException(status_code=403, detail="Invalid API Key")
    return api_key

EXCHANGE_URL = os.environ.get("EXCHANGE_URL")
EXCHANGE_API_KEY = os.environ.get("EXCHANGE_API_KEY")
EXCHANGE_BROKER_ID = os.environ.get("EXCHANGE_BROKER_ID")

if not (EXCHANGE_URL and EXCHANGE_API_KEY and EXCHANGE_BROKER_ID):
    raise RuntimeError("EXCHANGE_URL, EXCHANGE_API_KEY and EXCHANGE_BROKER_ID must be set")
EXCHANGE_BROKER_ID = int(EXCHANGE_BROKER_ID)

broker = FastAPI(dependencies=[Depends(verify_api_key)]) # the FastAPI depends on the API key verification; doesn't start without it. 

class User(BaseModel):
    name: str
    uuid: UUID
    money: float
    password: str

class Order(BaseModel):
    ticker: str
    user_uuid: UUID
    quantity: int = Field(gt=0) # Field must be greater that 0
    price: int = Field(gt=0)
    side: Literal["BUY", "SELL"] = "BUY"
def get_db(): 
    os.makedirs("data", exist_ok=True)
    conn = sqlite3.connect("data/broker.db")
    conn.row_factory = sqlite3.Row 
    return conn

def intit_db():
    # runs once at startup; creates the tables if they don't exist yet
    with get_db() as conn:
        # one row per account
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                uuid TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                money REAL NOT NULL,
                password TEXT NOT NULL
            )
        """)

        # one row per order the user placed through this broker
        conn.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticker TEXT NOT NULL,
                user_uuid TEXT NOT NULL,
                side TEXT NOT NULL DEFAULT 'BUY',
                quantity INTEGER NOT NULL,
                price INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (user_uuid) REFERENCES users (uuid)
            )
        """)

        # migration: CREATE TABLE IF NOT EXISTS does nothing for a table that already exists,
        # so databases made before price was added need the column added by hand
        if "price" not in [r["name"] for r in conn.execute("PRAGMA table_info(orders)")]:
            conn.execute("ALTER TABLE orders ADD COLUMN price INTEGER NOT NULL DEFAULT 0")

        # migration: columns used to track the exchange side of an order
        #   exchange_order_id - the order's id on the exchange (used to look up its fills)
        #   settled_quantity  - shares already applied to the user's account
        #   settled_value     - money already counted for those shares
        # PRAGMA table_info lists the table's existing columns, so only missing ones are added
        existing = [r["name"] for r in conn.execute("PRAGMA table_info(orders)")]
        for col in ("exchange_order_id INTEGER", "settled_quantity INTEGER NOT NULL DEFAULT 0", "settled_value INTEGER NOT NULL DEFAULT 0"):
            if col.split()[0] not in existing:
                conn.execute(f"ALTER TABLE orders ADD COLUMN {col}")

        # how many shares of each stock each user owns (one row per user and ticker)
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

# Forward orders to CE.
def send_to_exchange(ref: str, ticker: str, side: str, price: int, quantity: int) -> dict:
    try:
        r = requests.post(
            f"{EXCHANGE_URL}/api/v1/order",
            json={
                "broker_id": EXCHANGE_BROKER_ID,
                "broker_order_ref": ref,
                "ticker": ticker,
                "side": side,
                "price": price,
                "quantity": quantity,
            },
            headers={"Exchange-API-Key": EXCHANGE_API_KEY},
            timeout=10,
        )
    except requests.exceptions.RequestException:
        raise HTTPException(status_code=502, detail="Exchange unreachable")
    if not r.ok:
        raise HTTPException(status_code=502, detail=f"Exchange rejected order: {r.text}")
    return r.json()


def settle(conn, row, filled: int, trades: list) -> None:
    value = sum(t["price"] * t["quantity"] for t in trades)  # total money traded so far

    delta_q = filled - row["settled_quantity"]  # new shares filled since the last settle
    delta_v = value - row["settled_value"]      # money value of those new shares
    if delta_q <= 0:
        return  # nothing new to apply

    if row["side"] == "BUY":
        # give the buyer the shares that filled
        conn.execute(
            """
            INSERT INTO holdings (user_uuid, ticker, quantity) VALUES (?, ?, ?)
            ON CONFLICT (user_uuid, ticker) DO UPDATE SET quantity = quantity + excluded.quantity
            """,
            (row["user_uuid"], row["ticker"], delta_q),
        )
        # held back at the limit price, paid at the real trade price; return the difference
        refund = row["price"] * delta_q - delta_v
        conn.execute("UPDATE users SET money = money + ? WHERE uuid = ?", (refund, row["user_uuid"]))
    else:
        # seller gets paid for what filled
        conn.execute("UPDATE users SET money = money + ? WHERE uuid = ?", (delta_v, row["user_uuid"]))

    # remember how much is settled so the next call only applies new fills
    conn.execute(
        "UPDATE orders SET settled_quantity = ?, settled_value = ? WHERE id = ?",
        (filled, value, row["id"]),
    )

def sync_orders(user_uuid: str) -> None:
    with get_db() as conn:
        # only orders that still have unsettled shares and were accepted by the exchange
        pending = conn.execute(
            "SELECT * FROM orders WHERE user_uuid = ? AND settled_quantity < quantity AND exchange_order_id IS NOT NULL",
            (user_uuid,),
        ).fetchall()
        for row in pending:
            try:
                base = f"{EXCHANGE_URL}/api/v1/order/{row['exchange_order_id']}"
                headers = {"Exchange-API-Key": EXCHANGE_API_KEY}
                info = requests.get(base, headers=headers, timeout=10)           # order state, incl. filled_quantity
                trades = requests.get(f"{base}/trades", headers=headers, timeout=10)  # the trades with their prices
                if not (info.ok and trades.ok):
                    continue  # skip this order for now and try again on the next sync
                settle(conn, row, info.json()["filled_quantity"], trades.json())
            except requests.exceptions.RequestException:
                return  # exchange unreachable: give up quietly, nothing has changed


def place_order(order: Order, side: str) -> dict:
    ticker = order.ticker.upper()
    cost = order.price * order.quantity
    with get_db() as conn:
        user = conn.execute(
            "SELECT uuid, money FROM users WHERE uuid = ?", (str(order.user_uuid),)
        ).fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        if side == "BUY":
            if user["money"] < cost:
                raise HTTPException(status_code=400, detail=f"Not enough money: need {cost}, have {user['money']}")
            conn.execute("UPDATE users SET money = money - ? WHERE uuid = ?", (cost, str(order.user_uuid)))
        else:
            row = conn.execute(
                "SELECT quantity FROM holdings WHERE user_uuid = ? AND ticker = ?",
                (str(order.user_uuid), ticker),
            ).fetchone() 
            owned = row["quantity"] if row else 0 # if quantity row is something other than 0 it goes into owned shares
            if owned < order.quantity:
                raise HTTPException(status_code=400, detail=f"You only own {owned} {ticker}")
            conn.execute(
                "UPDATE holdings SET quantity = quantity - ? WHERE user_uuid = ? AND ticker = ?",
                (order.quantity, str(order.user_uuid), ticker),
            )

        cur = conn.execute(
            "INSERT INTO orders (ticker, user_uuid, side, quantity, price) VALUES (?, ?, ?, ?, ?)",
            (ticker, str(order.user_uuid), side, order.quantity, order.price),
        )
        result = send_to_exchange(str(cur.lastrowid), ticker, side, order.price, order.quantity)
        conn.execute("UPDATE orders SET exchange_order_id = ? WHERE id = ?", (result["orderId"], cur.lastrowid))
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (cur.lastrowid,)).fetchone()
        settle(conn, row, result["order"]["filled_quantity"], result["trades"])
    return {
        "order_id": cur.lastrowid,
        "ticker": ticker,
        "side": side,
        "quantity": order.quantity,
        "price": order.price,
        "filled_quantity": result["order"]["filled_quantity"],
        "status": result["order"]["status"],
    }

@broker.post("/user/buy")
def create_buy(order: Order): # Async not needed as send_to_exchange calls requests.post() which is a synchronous call i.e. the thread holds. 
    return place_order(order, "BUY")

@broker.post("/user/sell")
def create_sell(order: Order): # Same goes here
    return place_order(order, "SELL")

@broker.get("/user/{user_uuid}/orders")
def get_orders(user_uuid: UUID):
    sync_orders(str(user_uuid))
    with get_db() as conn:
        rows = conn.execute(
            "SELECT id, ticker, side, quantity, price, settled_quantity FROM orders WHERE user_uuid = ? ORDER BY id DESC", 
            (str(user_uuid),),
        ).fetchall()
    result = []
    for r in rows:
        status = "FILLED" if r["settled_quantity"] >= r["quantity"] else ("PARTIAL" if r["settled_quantity"] > 0 else "OPEN") # status is filled if settled quantity is higher than quantity. Else it's partial or open. 
        result.append({**dict(r), "status": status})
    return result

@broker.get("/user/{user_uuid}/holdings")
def get_holdings(user_uuid: UUID):
    sync_orders(str(user_uuid))
    with get_db() as conn:
        rows = conn.execute(
            "SELECT ticker, quantity FROM holdings WHERE user_uuid = ? AND quantity > 0 ORDER BY ticker",
            (str(user_uuid),),
        ).fetchall()
    return [dict(r) for r in rows]

@broker.get("/user/{user_uuid}/money")
def get_money(user_uuid: UUID):
    sync_orders(str(user_uuid))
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


