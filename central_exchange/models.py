from dataclasses import dataclass
import secrets
from typing import Literal
from db import get_conn

OrderSide = Literal["BUY", "SELL"]
OrderStatus = Literal["OPEN", "FILLED", "CANCELLED"]


@dataclass
class Broker:
    id: int
    name: str
    api_key: str

    @classmethod
    def create(cls, name: str, api_key: str | None = None) -> "Broker":
        key = api_key or secrets.token_hex(24)
        with get_conn() as conn:
            row = conn.execute(
                "INSERT INTO brokers (name, api_key) VALUES (?, ?) RETURNING *",
                (name, key),
            ).fetchone()
        return cls(**row)

    @classmethod
    def get(cls, broker_id: int) -> "Broker | None":
        with get_conn() as conn:
            row = conn.execute("SELECT * FROM brokers WHERE id = ?", (broker_id,)).fetchone()
        return cls(**row) if row else None

    @classmethod
    def get_by_api_key(cls, api_key: str) -> "Broker | None":
        with get_conn() as conn:
            row = conn.execute("SELECT * FROM brokers WHERE api_key = ?", (api_key,)).fetchone()
        return cls(**row) if row else None


@dataclass
class Stock:
    ticker: str
    name: str
    last_price: int = 0

    @classmethod
    def create(cls, ticker: str, name: str, last_price: int = 0) -> "Stock":
        with get_conn() as conn:
            row = conn.execute(
                "INSERT INTO stocks (ticker, name, last_price) VALUES (?, ?, ?) RETURNING *",
                (ticker.upper(), name, last_price),
            ).fetchone()
        return cls(**row)

    @classmethod
    def get(cls, ticker: str) -> "Stock | None":
        with get_conn() as conn:
            row = conn.execute(
                "SELECT * FROM stocks WHERE ticker = ?",
                (ticker.upper(),),
            ).fetchone()
        return cls(**row) if row else None

    @classmethod
    def all(cls) -> list["Stock"]:
        with get_conn() as conn:
            rows = conn.execute("SELECT * FROM stocks ORDER BY ticker").fetchall()
        return [cls(**r) for r in rows]

    def update_price(self, new_price: int) -> None:
        self.last_price = new_price
        with get_conn() as conn:
            conn.execute(
                "UPDATE stocks SET last_price = ? WHERE ticker = ?",
                (new_price, self.ticker),
            )


@dataclass
class Order:
    id: int
    broker_id: int
    broker_order_ref: str
    ticker: str
    side: OrderSide
    price: int
    quantity: int
    filled_quantity: int = 0
    status: OrderStatus = "OPEN"
    created_at: str | None = None

    @property
    def remaining_quantity(self) -> int:
        return self.quantity - self.filled_quantity

    @classmethod
    def create(
        cls,
        broker_id: int,
        broker_order_ref: str,
        ticker: str,
        side: OrderSide,
        price: int,
        quantity: int,
    ) -> "Order":
        with get_conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                """
                INSERT INTO orders (broker_id, broker_order_ref, ticker, side, price, quantity)
                VALUES (?, ?, ?, ?, ?, ?)
                RETURNING *
                """,
                (broker_id, broker_order_ref, ticker.upper(), side.upper(), price, quantity),
            ).fetchone()
            order = cls(**row)
            remaining = order.quantity
            if order.side == "BUY":
                matches = conn.execute(
                    """
                    SELECT * FROM orders
                    WHERE ticker = ? AND side = 'SELL' AND status = 'OPEN' AND price <= ?
                    ORDER BY price ASC, created_at ASC, id ASC
                    """,
                    (order.ticker, order.price),
                ).fetchall()
            else:
                matches = conn.execute(
                    """
                    SELECT * FROM orders
                    WHERE ticker = ? AND side = 'BUY' AND status = 'OPEN' AND price >= ?
                    ORDER BY price DESC, created_at ASC, id ASC
                    """,
                    (order.ticker, order.price),
                ).fetchall()

            for match_row in matches:
                if remaining == 0:
                    break

                resting_order = cls(**match_row)
                fill_quantity = min(remaining, resting_order.remaining_quantity)
                conn.execute(
                    """
                    INSERT INTO trades (ticker, buy_order_id, sell_order_id, price, quantity)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        order.ticker,
                        order.id if order.side == "BUY" else resting_order.id,
                        resting_order.id if order.side == "BUY" else order.id,
                        resting_order.price,
                        fill_quantity,
                    ),
                )
                conn.execute(
                    "UPDATE stocks SET last_price = ? WHERE ticker = ?",
                    (resting_order.price, order.ticker),
                )

                order.filled_quantity += fill_quantity
                resting_order.filled_quantity += fill_quantity
                remaining -= fill_quantity
                order.status = "FILLED" if order.remaining_quantity == 0 else "OPEN"
                resting_order.status = (
                    "FILLED" if resting_order.remaining_quantity == 0 else "OPEN"
                )
                conn.execute(
                    "UPDATE orders SET filled_quantity = ?, status = ? WHERE id = ?",
                    (resting_order.filled_quantity, resting_order.status, resting_order.id),
                )
                conn.execute(
                    "UPDATE orders SET filled_quantity = ?, status = ? WHERE id = ?",
                    (order.filled_quantity, order.status, order.id),
                )
        return order

    @classmethod
    def get(cls, order_id: int) -> "Order | None":
        with get_conn() as conn:
            row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        return cls(**row) if row else None

    @classmethod
    def get_open(cls, ticker: str, side: OrderSide | None = None) -> list["Order"]:
        ticker = ticker.upper()
        with get_conn() as conn:
            if side == "BUY":
                rows = conn.execute(
                    """
                    SELECT * FROM orders
                    WHERE ticker = ? AND side = 'BUY' AND status = 'OPEN'
                    ORDER BY price DESC, created_at ASC, id ASC
                    """,
                    (ticker,),
                ).fetchall()
            elif side == "SELL":
                rows = conn.execute(
                    """
                    SELECT * FROM orders
                    WHERE ticker = ? AND side = 'SELL' AND status = 'OPEN'
                    ORDER BY price ASC, created_at ASC, id ASC
                    """,
                    (ticker,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM orders
                    WHERE ticker = ? AND status = 'OPEN'
                    ORDER BY created_at ASC, id ASC
                    """,
                    (ticker,),
                ).fetchall()
        return [cls(**r) for r in rows]

    def cancel(self) -> None:
        with get_conn() as conn:
            cursor = conn.execute(
                "UPDATE orders SET status = 'CANCELLED' WHERE id = ? AND status = 'OPEN'",
                (self.id,),
            )
        if cursor.rowcount == 0:
            raise ValueError("Only open orders can be cancelled")
        self.status = "CANCELLED"


@dataclass
class Trade:
    id: int
    ticker: str
    buy_order_id: int
    sell_order_id: int
    price: int
    quantity: int
    executed_at: str | None = None

    @classmethod
    def create(
        cls,
        ticker: str,
        buy_order_id: int,
        sell_order_id: int,
        price: int,
        quantity: int,
    ) -> "Trade":
        with get_conn() as conn:
            row = conn.execute(
                """
                INSERT INTO trades (ticker, buy_order_id, sell_order_id, price, quantity)
                VALUES (?, ?, ?, ?, ?)
                RETURNING *
                """,
                (ticker.upper(), buy_order_id, sell_order_id, price, quantity),
            ).fetchone()
        return cls(**row)

    @classmethod
    def recent(cls, ticker: str, limit: int = 50) -> list["Trade"]:
        with get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM trades WHERE ticker = ? ORDER BY id DESC LIMIT ?",
                (ticker.upper(), limit),
            ).fetchall()
        return [cls(**r) for r in rows]

    @classmethod
    def for_order(cls, order_id: int) -> list["Trade"]:
        with get_conn() as conn:
            rows = conn.execute(
                """
                SELECT * FROM trades
                WHERE buy_order_id = ? OR sell_order_id = ?
                ORDER BY id ASC
                """,
                (order_id, order_id),
            ).fetchall()
        return [cls(**row) for row in rows]

