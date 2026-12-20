import os
import secrets
import sqlite3
from typing import Literal
from uuid import UUID
from pathlib import Path

import requests
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Security
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field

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

broker = FastAPI(dependencies=[Depends(verify_api_key)]) # the FastAPI depends on the API key verification; doesn't start without it. 

class User(BaseModel):
    name: str
    uuid: UUID
    money: float = Field(ge=0)
    password: str


class UserResponse(BaseModel):
    name: str
    uuid: UUID
    money: float

class Order(BaseModel):
    ticker: str
    user_uuid: UUID
    quantity: int = Field(gt=0) # Field must be greater that 0
    price: int = Field(gt=0)
    side: Literal["BUY", "SELL"] = "BUY"
def get_db(): 
    data_dir = Path(__file__).resolve().parent / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(data_dir / "broker.db")
    conn.row_factory = sqlite3.Row 
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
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
        migrate_old_accounting = "status" not in existing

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
        if migrate_old_accounting:
            old_orders = conn.execute(
                "SELECT user_uuid, ticker, side, quantity, price, settled_quantity FROM orders"
            ).fetchall()
            for row in old_orders:
                remaining = row["quantity"] - row["settled_quantity"]
                if remaining > 0 and row["side"] == "BUY":
                    conn.execute(
                        "UPDATE users SET money = money + ? WHERE uuid = ?",
                        (row["price"] * remaining, row["user_uuid"]),
                    )
                elif remaining > 0 and row["side"] == "SELL":
                    conn.execute(
                        "INSERT INTO holdings (user_uuid, ticker, quantity) VALUES (?, ?, ?) "
                        "ON CONFLICT (user_uuid, ticker) DO UPDATE SET quantity = quantity + excluded.quantity",
                        (row["user_uuid"], row["ticker"], remaining),
                    )
            conn.execute("ALTER TABLE orders ADD COLUMN status TEXT NOT NULL DEFAULT 'OPEN'")
            conn.execute("UPDATE orders SET status = 'FILLED' WHERE settled_quantity >= quantity")

init_db()


class SignIn(BaseModel):
    name: str
    password: str

@broker.post("/user/new", response_model=UserResponse)
async def create_user(user: User):
    with get_db() as conn: 
        try: 
            conn.execute(
                "INSERT INTO users (uuid, name, money, password) VALUES (?, ?, ?, ?)", 
                (str(user.uuid), user.name, user.money, user.password)
            )
        except sqlite3.IntegrityError: # Thrown if UUID already exists
            raise HTTPException(status_code=409, detail="User already exists with same UUID") # 409: Request interferes with target endpoint data. 
    return UserResponse(name=user.name, uuid=user.uuid, money=user.money)

@broker.post("/user/signin", response_model=UserResponse)
async def sign_in(creds: SignIn):
    with get_db() as conn:
        row = conn.execute(
            "SELECT uuid, name, money, password FROM users WHERE name = ?", (creds.name,)
        ).fetchone()
    if not row or not secrets.compare_digest(row["password"], creds.password):
        raise HTTPException(status_code=401, detail="Wrong name or password")
    return UserResponse(name=row["name"], uuid=row["uuid"], money=row["money"])

# Forward orders to CE.
def send_to_exchange(ref: str, ticker: str, side: str, price: int, quantity: int) -> dict:
    if not (EXCHANGE_URL and EXCHANGE_API_KEY and EXCHANGE_BROKER_ID):
        raise HTTPException(
            status_code=503,
            detail="Exchange integration is not configured. Register this broker with the exchange admin CLI.",
        )
    try:
        exchange_broker_id = int(EXCHANGE_BROKER_ID)
    except ValueError as exc:
        raise HTTPException(status_code=503, detail="Invalid EXCHANGE_BROKER_ID configuration") from exc

    try:
        r = requests.post(
            f"{EXCHANGE_URL}/api/v1/order",
            json={
                "broker_id": exchange_broker_id,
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
    value = sum(t["price"] * t["quantity"] for t in trades)  # total value of confirmed trades

    delta_q = filled - row["settled_quantity"]
    delta_v = value - row["settled_value"]
    if delta_q <= 0:
        return

    if row["side"] == "BUY":
        # give the buyer the shares that filled
        conn.execute(
            """
            INSERT INTO holdings (user_uuid, ticker, quantity) VALUES (?, ?, ?)
            ON CONFLICT (user_uuid, ticker) DO UPDATE SET quantity = quantity + excluded.quantity
            """,
            (row["user_uuid"], row["ticker"], delta_q),
        )
        conn.execute("UPDATE users SET money = money - ? WHERE uuid = ?", (delta_v, row["user_uuid"]))
    else:
        conn.execute(
            "UPDATE holdings SET quantity = quantity - ? WHERE user_uuid = ? AND ticker = ?",
            (delta_q, row["user_uuid"], row["ticker"]),
        )
        conn.execute("UPDATE users SET money = money + ? WHERE uuid = ?", (delta_v, row["user_uuid"]))

    conn.execute(
        "UPDATE orders SET settled_quantity = ?, settled_value = ?, status = ? WHERE id = ?",
        (filled, value, "FILLED" if filled >= row["quantity"] else "OPEN", row["id"]),
    )

def sync_orders(user_uuid: str) -> None:
    if not (EXCHANGE_URL and EXCHANGE_API_KEY and EXCHANGE_BROKER_ID):
        return
    with get_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        # fetch fills for orders that can still change the account balance
        pending = conn.execute(
            "SELECT * FROM orders WHERE user_uuid = ? AND settled_quantity < quantity AND exchange_order_id IS NOT NULL",
            (user_uuid,),
        ).fetchall()
        for row in pending:
            try:
                base = f"{EXCHANGE_URL}/api/v1/order/{row['exchange_order_id']}"
                headers = {"Exchange-API-Key": EXCHANGE_API_KEY}
                info = requests.get(base, headers=headers, timeout=10)
                trades = requests.get(f"{base}/trades", headers=headers, timeout=10)
                if not (info.ok and trades.ok):
                    continue
                order_info = info.json()
                settle(conn, row, order_info["filled_quantity"], trades.json())
                conn.execute(
                    "UPDATE orders SET status = ? WHERE id = ?",
                    (order_info["status"], row["id"]),
                )
            except requests.exceptions.RequestException:
                return


def place_order(order: Order, side: str) -> dict:
    ticker = order.ticker.upper()
    cost = order.price * order.quantity
    sync_orders(str(order.user_uuid))
    with get_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        user = conn.execute(
            "SELECT uuid, money FROM users WHERE uuid = ?", (str(order.user_uuid),)
        ).fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        if side == "BUY":
            reserved = conn.execute(
                "SELECT COALESCE(SUM((quantity - settled_quantity) * price), 0) FROM orders WHERE user_uuid = ? AND side = 'BUY' AND status = 'OPEN'",
                (str(order.user_uuid),),
            ).fetchone()[0]
            available = user["money"] - reserved
            if available < cost:
                raise HTTPException(status_code=400, detail=f"Not enough available money: need {cost}, have {available}")
        else:
            row = conn.execute(
                "SELECT quantity FROM holdings WHERE user_uuid = ? AND ticker = ?",
                (str(order.user_uuid), ticker),
            ).fetchone()
            owned = row["quantity"] if row else 0
            reserved = conn.execute(
                "SELECT COALESCE(SUM(quantity - settled_quantity), 0) FROM orders WHERE user_uuid = ? AND ticker = ? AND side = 'SELL' AND status = 'OPEN'",
                (str(order.user_uuid), ticker),
            ).fetchone()[0]
            available = owned - reserved
            if available < order.quantity:
                raise HTTPException(status_code=400, detail=f"Not enough available {ticker} shares: need {order.quantity}, have {available}")

        cur = conn.execute(
            "INSERT INTO orders (ticker, user_uuid, side, quantity, price, status) VALUES (?, ?, ?, ?, ?, 'OPEN')",
            (ticker, str(order.user_uuid), side, order.quantity, order.price),
        )
        result = send_to_exchange(str(cur.lastrowid), ticker, side, order.price, order.quantity)
        conn.execute("UPDATE orders SET exchange_order_id = ? WHERE id = ?", (result["orderId"], cur.lastrowid))
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (cur.lastrowid,)).fetchone()
        settle(conn, row, result["order"]["filled_quantity"], result["trades"])
        conn.execute("UPDATE orders SET status = ? WHERE id = ?", (result["order"]["status"], cur.lastrowid))
    return {
        "order_id": cur.lastrowid,
        "ticker": ticker,
        "side": side,
        "quantity": order.quantity,
        "price": order.price,
        "filled_quantity": result["order"]["filled_quantity"],
        "remaining_quantity": order.quantity - result["order"]["filled_quantity"],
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
            "SELECT id, ticker, side, quantity, price, settled_quantity, status FROM orders WHERE user_uuid = ? ORDER BY id DESC",
            (str(user_uuid),),
        ).fetchall()
    return [
        {
            **dict(row),
            "filled_quantity": row["settled_quantity"],
            "remaining_quantity": row["quantity"] - row["settled_quantity"],
        }
        for row in rows
    ]


@broker.post("/user/{user_uuid}/orders/{order_id}/cancel")
def cancel_user_order(user_uuid: UUID, order_id: int):
    with get_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM orders WHERE id = ? AND user_uuid = ?",
            (order_id, str(user_uuid)),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Order not found")
        if row["status"] != "OPEN":
            raise HTTPException(status_code=409, detail="Only open orders can be cancelled")
        if not row["exchange_order_id"]:
            conn.execute(
                "UPDATE orders SET status = 'CANCELLED' WHERE id = ?",
                (order_id,),
            )
            return {
                "id": order_id,
                "status": "CANCELLED",
                "cancelled": True,
                "filled_quantity": row["settled_quantity"],
                "remaining_quantity": row["quantity"] - row["settled_quantity"],
                "message": "Cancelled locally; this order was never sent to the exchange.",
            }
        if not (EXCHANGE_URL and EXCHANGE_API_KEY):
            raise HTTPException(status_code=503, detail="Exchange integration is not configured")

        headers = {"Exchange-API-Key": EXCHANGE_API_KEY}
        base = f"{EXCHANGE_URL}/api/v1/order/{row['exchange_order_id']}"
        try:
            response = requests.post(f"{base}/cancel", headers=headers, timeout=10)
            if not response.ok and response.status_code != 409:
                raise HTTPException(status_code=502, detail=f"Exchange rejected cancellation: {response.text}")
            info = requests.get(base, headers=headers, timeout=10)
            trades = requests.get(f"{base}/trades", headers=headers, timeout=10)
        except requests.exceptions.RequestException as exc:
            raise HTTPException(status_code=502, detail="Exchange unreachable") from exc
        if not (info.ok and trades.ok):
            raise HTTPException(status_code=502, detail="Could not confirm cancellation")
        order_info = info.json()
        if not response.ok and order_info["status"] == "OPEN":
            raise HTTPException(status_code=409, detail="Order is still open and could not be cancelled")
        settle(conn, row, order_info["filled_quantity"], trades.json())
        conn.execute("UPDATE orders SET status = ? WHERE id = ?", (order_info["status"], order_id))
    return {
        "id": order_id,
        "status": order_info["status"],
        "cancelled": response.ok,
        "filled_quantity": order_info["filled_quantity"],
        "remaining_quantity": order_info["remaining_quantity"],
    }

@broker.get("/user/{user_uuid}/holdings")
def get_holdings(user_uuid: UUID):
    sync_orders(str(user_uuid))
    with get_db() as conn:
        rows = conn.execute(
            "SELECT ticker, quantity FROM holdings WHERE user_uuid = ? AND quantity > 0 ORDER BY ticker",
            (str(user_uuid),),
        ).fetchall()
        result = []
        for row in rows:
            reserved = conn.execute(
                "SELECT COALESCE(SUM(quantity - settled_quantity), 0) FROM orders WHERE user_uuid = ? AND ticker = ? AND side = 'SELL' AND status = 'OPEN'",
                (str(user_uuid), row["ticker"]),
            ).fetchone()[0]
            result.append({
                "ticker": row["ticker"],
                "quantity": row["quantity"],
                "reserved_quantity": reserved,
                "available_quantity": row["quantity"] - reserved,
            })
    return result

@broker.get("/user/{user_uuid}/money")
def get_money(user_uuid: UUID):
    sync_orders(str(user_uuid))
    with get_db() as conn:
        row = conn.execute("SELECT money FROM users WHERE uuid = ?", (str(user_uuid),)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="User not found")
        reserved = conn.execute(
            "SELECT COALESCE(SUM((quantity - settled_quantity) * price), 0) FROM orders WHERE user_uuid = ? AND side = 'BUY' AND status = 'OPEN'",
            (str(user_uuid),),
        ).fetchone()[0]
    return {"money": row["money"], "reserved_money": reserved, "available_money": row["money"] - reserved}

import uvicorn
if __name__ == "__main__":
    uvicorn.run(broker, host="0.0.0.0", port=8001)


