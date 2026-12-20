import code
import ipaddress
import json
import os
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from dotenv import load_dotenv

USAGE = (
    "commands: broker <NAME> | stock <TICKER> <NAME> [PRICE] | "
    "price <TICKER> <PRICE> | stocks | book <TICKER> | "
    "order <BROKER_ID> <REF> <TICKER> <BUY|SELL> <PRICE> <QUANTITY> | "
    "order-get <ORDER_ID> | cancel <ORDER_ID> | trades <TICKER>"
)


class _NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class AdminClient:
    def __init__(self, base_url: str, api_key: str):
        parsed = urlsplit(base_url)
        if (
            parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("EXCHANGE_URL must be an HTTP(S) base URL without credentials or query parameters")
        if parsed.scheme != "https" and not self._is_loopback(parsed.hostname):
            raise ValueError("Use HTTPS for the remote exchange admin API")
        if len(api_key.encode("utf-8")) < 32:
            raise ValueError("EXCHANGE_ADMIN_API_KEY must contain at least 32 bytes")
        self.base_url = base_url.rstrip("/") + "/admin/v1"
        self.api_key = api_key

    @staticmethod
    def _is_loopback(hostname: str) -> bool:
        if hostname.lower() == "localhost":
            return True
        try:
            return ipaddress.ip_address(hostname).is_loopback
        except ValueError:
            return False

    def request(self, method: str, path: str, payload: dict | None = None):
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = Request(
            f"{self.base_url}/{path.lstrip('/')}",
            data=data,
            headers={
                "Accept": "application/json",
                "Exchange-Admin-API-Key": self.api_key,
                **({"Content-Type": "application/json"} if data is not None else {}),
            },
            method=method,
        )
        try:
            with build_opener(_NoRedirectHandler).open(request, timeout=10) as response:
                body = response.read()
        except HTTPError as error:
            body = error.read()
            try:
                message = json.loads(body).get("detail", body.decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError, AttributeError):
                message = body.decode("utf-8", errors="replace")
            raise RuntimeError(f"Exchange admin API returned {error.code}: {message}") from error
        except URLError as error:
            raise RuntimeError(f"Cannot reach exchange admin API: {error.reason}") from error
        if not body:
            return {}
        try:
            return json.loads(body)
        except json.JSONDecodeError as error:
            raise RuntimeError("Exchange admin API returned invalid JSON") from error


def run_remote(client: AdminClient, args: list[str]) -> bool:
    if not args:
        return False

    command = args[0]
    if command == "broker" and len(args) == 2:
        result = client.request("POST", "/brokers", {"name": args[1]})
        print(f"Broker ID: {result['id']}\nExchange API key: {result['api_key']}")
        return True
    if command == "stock" and len(args) in (3, 4):
        result = client.request(
            "POST",
            "/stocks",
            {
                "ticker": args[1],
                "name": args[2],
                "last_price": int(args[3]) if len(args) == 4 else 0,
            },
        )
    elif command == "price" and len(args) == 3:
        result = client.request(
            "PUT",
            f"/stocks/{quote(args[1], safe='')}/price",
            {"price": int(args[2])},
        )
    elif command == "stocks" and len(args) == 1:
        result = client.request("GET", "/stocks")
    elif command == "book" and len(args) == 2:
        result = client.request("GET", f"/book/{quote(args[1], safe='')}")
    elif command == "order" and len(args) == 7:
        result = client.request(
            "POST",
            "/orders",
            {
                "broker_id": int(args[1]),
                "broker_order_ref": args[2],
                "ticker": args[3],
                "side": args[4].upper(),
                "price": int(args[5]),
                "quantity": int(args[6]),
            },
        )
    elif command == "order-get" and len(args) == 2:
        result = client.request("GET", f"/orders/{int(args[1])}")
    elif command == "cancel" and len(args) == 2:
        result = client.request("POST", f"/orders/{int(args[1])}/cancel")
    elif command == "trades" and len(args) == 2:
        result = client.request("GET", f"/trades/{quote(args[1], safe='')}")
    else:
        return False

    print(json.dumps(result, indent=2))
    return True


def main():
    load_dotenv()
    args = sys.argv[1:]
    exchange_url = os.getenv("EXCHANGE_URL", "").strip()
    admin_key = os.getenv("EXCHANGE_ADMIN_API_KEY", "")

    if exchange_url or admin_key:
        if not exchange_url or not admin_key:
            print("Remote CLI requires both EXCHANGE_URL and EXCHANGE_ADMIN_API_KEY.", file=sys.stderr)
            raise SystemExit(2)
        try:
            client = AdminClient(exchange_url, admin_key)
        except ValueError as error:
            print(error, file=sys.stderr)
            raise SystemExit(1) from error
        try:
            if not run_remote(client, args):
                print(USAGE, file=sys.stderr)
                raise SystemExit(2)
        except RuntimeError as error:
            print(error, file=sys.stderr)
            raise SystemExit(1) from error
        except (TypeError, ValueError) as error:
            print(f"Invalid command argument: {error}", file=sys.stderr)
            raise SystemExit(2) from error
        return

    import db
    from models import Broker, Order, Stock, Trade

    db.init_db()
    if args:
        cmd = args[0]
        if cmd == "broker" and len(args) == 2:
            broker = Broker.create(args[1])
            print(f"Broker ID: {broker.id}\nAPI key: {broker.api_key}")
        elif cmd == "stock" and len(args) in (3, 4):
            price = int(args[3]) if len(args) > 3 else 0
            print(Stock.create(args[1], args[2], price))
        elif cmd == "price" and len(args) == 3:
            stock = Stock.get(args[1])
            if stock:
                stock.update_price(int(args[2]))
                print(stock)
        elif cmd == "stocks" and len(args) == 1:
            for stock in Stock.all():
                print(stock)
        elif cmd == "book" and len(args) == 2:
            print("BUYS:", Order.get_open(args[1], side="BUY"))
            print("SELLS:", Order.get_open(args[1], side="SELL"))
        elif cmd == "order" and len(args) == 7:
            order = Order.create(
                broker_id=int(args[1]),
                broker_order_ref=args[2],
                ticker=args[3],
                side=args[4].upper(),
                price=int(args[5]),
                quantity=int(args[6]),
            )
            print(
                f"Order {order.id}: {order.status}; "
                f"filled {order.filled_quantity}/{order.quantity}; "
                f"remaining {order.remaining_quantity}"
            )
            for trade in Trade.for_order(order.id):
                print("Trade:", trade)
        elif cmd == "order-get" and len(args) == 2:
            order = Order.get(int(args[1]))
            print(order if order else "Order not found")
        elif cmd == "cancel" and len(args) == 2:
            order = Order.get(int(args[1]))
            if order:
                order.cancel()
                print(order)
            else:
                print("Order not found")
        elif cmd == "trades" and len(args) == 2:
            for trade in Trade.recent(args[1]):
                print(trade)
        else:
            print(USAGE)
        return

    banner = (
        "Central Exchange REPL ready.\n"
        "Interact with the central exchange."
    )
    code.interact(
        banner=banner,
        local={"db": db, "Stock": Stock, "Order": Order, "Broker": Broker, "Trade": Trade},
    )


if __name__ == "__main__":
    main()
