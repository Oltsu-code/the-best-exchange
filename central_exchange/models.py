from dataclasses import dataclass
import secrets
from typing import Literal
from db import get_conn

OrderSide = Literal["BUY", "SELL"]
OrderStatus = Literal["OPEN", "FILLED", "CANCELLED"]

# broker data class 
# a broker is created with the cli or Broker.create in code
@dataclass
class Broker:
    id: int       # id of the broker
    name: str     # readable name of the broker
    api_key: str  # api key to talk with the broker

    # create a broker and write it to the db
    @classmethod
    def create(cls, name: str, api_key: str | None = None) -> "Broker":
        key = api_key or secrets.token_hex(24)
        with get_conn() as conn:
            row = conn.execute(
                "INSERT INTO brokers (name, api_key) VALUES (?, ?) RETURNING *",
                (name, key),
            ).fetchone()
        return cls(**row)

    # get a broker by id
    # return null if none found
    @classmethod
    def get(cls, broker_id: int) -> "Broker | None":
        with get_conn() as conn:
            row = conn.execute("SELECT * FROM brokers WHERE id = ?", (broker_id,)).fetchone()
        return cls(**row) if row else None

    # get a broker by api key
    # return null if none found
    @classmethod
    def get_by_api_key(cls, api_key: str) -> "Broker | None":
        with get_conn() as conn:
            row = conn.execute("SELECT * FROM brokers WHERE api_key = ?", (api_key,)).fetchone()
        return cls(**row) if row else None


# stock data class
# a stock is created with the cli tool or with Stock.create in code
@dataclass
class Stock:
    ticker: str            # the ticker of the stock
    name: str              # the name of the stock
    last_price: int = 0    # the last price of the stock

    # create a stock
    @classmethod
    def create(cls, ticker: str, name: str, last_price: int = 0) -> "Stock":
        with get_conn() as conn:
            row = conn.execute(
                "INSERT INTO stocks (ticker, name, last_price) VALUES (?, ?, ?) RETURNING *",
                (ticker.upper(), name, last_price),
            ).fetchone()
        return cls(**row)

    # get a stock by ticker
    @classmethod
    def get(cls, ticker: str) -> "Stock | None":
        with get_conn() as conn:
            row = conn.execute(
                "SELECT * FROM stocks WHERE ticker = ?",
                (ticker.upper(),),
            ).fetchone()
        return cls(**row) if row else None

    # get all the stocks ordered alphabetically by the ticker
    @classmethod
    def all(cls) -> list["Stock"]:
        with get_conn() as conn:
            rows = conn.execute("SELECT * FROM stocks ORDER BY ticker").fetchall()
        return [cls(**r) for r in rows]

    # update the last price for a stock
    def update_price(self, new_price: int) -> None:
        self.last_price = new_price
        with get_conn() as conn:
            conn.execute(
                "UPDATE stocks SET last_price = ? WHERE ticker = ?",
                (new_price, self.ticker),
            )


# the order data class created with the cli tool or with Order.create in code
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

    # create a Order and write it to thve db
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
            # take the write lock now so two orders can't match against the same
            # resting order at once; everything below commits or rolls back together
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute( # write the order to db
                """
                INSERT INTO orders (broker_id, broker_order_ref, ticker, side, price, quantity)
                VALUES (?, ?, ?, ?, ?, ?)
                RETURNING *
                """,
                (broker_id, broker_order_ref, ticker.upper(), side.upper(), price, quantity),
            ).fetchone()
            order = cls(**row)
            remaining = order.quantity  # shares of this new order still unmatched
            # price-time priority: a buy takes the cheapest sells first, a sell takes
            # the highest-priced buys first; ties go to the oldest order (created_at, id)
            # the price filter means orders only match if the prices cross
            if order.side == "BUY":
                matches = conn.execute( # check matching orders (selling)
                    """
                    SELECT * FROM orders
                    WHERE ticker = ? AND side = 'SELL' AND status = 'OPEN' AND price <= ?
                    ORDER BY price ASC, created_at ASC, id ASC
                    """,
                    (order.ticker, order.price),
                ).fetchall()
            else:
                matches = conn.execute( # check matching orders (buying)
                    """
                    SELECT * FROM orders
                    WHERE ticker = ? AND side = 'BUY' AND status = 'OPEN' AND price >= ?
                    ORDER BY price DESC, created_at ASC, id ASC
                    """,
                    (order.ticker, order.price),
                ).fetchall()

            # walk the best matches until this order is filled or nothing else crosses
            for match_row in matches:
                if remaining == 0:
                    break
                
                # do the trade if it matches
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
                        resting_order.price,  # trades happen at the resting order's price, not the new order's
                        fill_quantity,
                    ),
                )
                conn.execute(  # last_price always follows the most recent trade
                    "UPDATE stocks SET last_price = ? WHERE ticker = ?",
                    (resting_order.price, order.ticker),
                )

                # figure out if the order is filled yet or not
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

    # get an order by id
    @classmethod
    def get(cls, order_id: int) -> "Order | None":
        with get_conn() as conn:
            row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        return cls(**row) if row else None

    # find a prior submission so a broker can safely retry after a lost response
    @classmethod
    def get_by_reference(cls, broker_id: int, broker_order_ref: str) -> "Order | None":
        with get_conn() as conn:
            row = conn.execute(
                "SELECT * FROM orders WHERE broker_id = ? AND broker_order_ref = ?",
                (broker_id, broker_order_ref),
            ).fetchone()
        return cls(**row) if row else None

    # get open orders by ticker and order side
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

    # cancel an order
    def cancel(self) -> None:
        with get_conn() as conn:
            # the status = 'OPEN' check stops filled or already-cancelled orders being
            # cancelled; rowcount 0 below means nothing matched. partial fills are kept
            cursor = conn.execute(
                "UPDATE orders SET status = 'CANCELLED' WHERE id = ? AND status = 'OPEN'",
                (self.id,),
            )
        if cursor.rowcount == 0:
            raise ValueError("Only open orders can be cancelled")
        self.status = "CANCELLED"


@dataclass
class Trade:
    id: int                         # id of the trade
    ticker: str                     # ticker of the stock the trade happened for
    buy_order_id: int
    sell_order_id: int
    price: int                      # price agreed on for the trade
    quantity: int                   # amount of stocks traded
    executed_at: str | None = None  # time of the trade
    
    # create a trade and write it to the db
    @classmethod
    def create(
        cls,
        ticker: str,        # the ticker of the stock the trade happened for
        buy_order_id: int,  # the buy order id
        sell_order_id: int, # the sell order id
        price: int,         # the price agreed on the trade
        quantity: int,      # the amount of stocks traded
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

