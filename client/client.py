import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen
from uuid import UUID, uuid4

from dotenv import load_dotenv

load_dotenv()

BROKER_URL = (os.getenv("BROKER_URL") or "http://localhost:8001").rstrip("/")
EXCHANGE_URL = (os.getenv("EXCHANGE_URL") or "http://localhost:8080").rstrip("/")
BROKER_API_KEY = os.getenv("BROKER_API_KEY", "")
INDEX_HTML = Path(__file__).with_name("index.html")


def api_request(method, url, payload=None, headers=None):
    request_headers = {"Accept": "application/json"}
    if headers:
        request_headers.update(headers)
    if payload is not None:
        request_headers["Content-Type"] = "application/json"

    request = Request(
        url,
        data=json.dumps(payload).encode("utf-8") if payload is not None else None,
        headers=request_headers,
        method=method,
    )

    try:
        with urlopen(request, timeout=10) as response:
            body = response.read()
            return response.status, json.loads(body) if body else {}
    except HTTPError as error:
        body = error.read()
        try:
            data = json.loads(body)
            detail = data.get("detail", body.decode("utf-8")) if isinstance(data, dict) else data
        except (json.JSONDecodeError, UnicodeDecodeError):
            detail = body.decode("utf-8", errors="replace")
        return error.code, {"detail": detail}
    except URLError:
        return 502, {"detail": "Cannot reach the service."}
    except json.JSONDecodeError:
        return 502, {"detail": "The service returned invalid JSON."}


class ClientHandler(BaseHTTPRequestHandler):
    def send_json(self, status, data):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        if not length:
            return {}
        payload = json.loads(self.rfile.read(length))
        if not isinstance(payload, dict):
            raise ValueError("JSON body must be an object")
        return payload

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/":
            body = INDEX_HTML.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        broker_headers = {"Broker-API-Key": BROKER_API_KEY}
        if path == "/api/stocks":
            status, data = api_request("GET", f"{EXCHANGE_URL}/api/v1/stocks")
            self.send_json(status, data)
            return

        parts = path.strip("/").split("/")
        # public market data goes straight to the exchange without broker credentials
        if len(parts) == 3 and parts[0] == "api" and parts[1] in ("book", "trades"):
            ticker = quote(parts[2], safe="")
            status, data = api_request("GET", f"{EXCHANGE_URL}/api/v1/{parts[1]}/{ticker}")
            self.send_json(status, data)
            return

        if len(parts) == 4 and parts[:2] == ["api", "users"]:
            try:
                user_uuid = str(UUID(parts[2]))
            except ValueError:
                self.send_json(404, {"detail": "Not found"})
                return

            endpoints = {"money": "money", "holdings": "holdings", "orders": "orders"}
            if parts[3] in endpoints:
                status, data = api_request(
                    "GET",
                    f"{BROKER_URL}/user/{user_uuid}/{endpoints[parts[3]]}",
                    headers=broker_headers,
                )
                self.send_json(status, data)
                return

        self.send_json(404, {"detail": "Not found"})

    def do_POST(self):
        path = urlsplit(self.path).path
        try:
            payload = self.read_json()
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
            self.send_json(400, {"detail": "Request body must be a JSON object"})
            return

        broker_headers = {"Broker-API-Key": BROKER_API_KEY}

        if path == "/api/accounts":
            account = {
                "name": payload.get("name"),
                "uuid": str(uuid4()),
                "money": payload.get("money"),
                "password": payload.get("password"),
            }
            status, data = api_request(
                "POST",
                f"{BROKER_URL}/user/new",
                account,
                broker_headers,
            )
            self.send_json(status, {"created": True} if status < 400 else data)
            return

        if path == "/api/signin":
            status, data = api_request(
                "POST",
                f"{BROKER_URL}/user/signin",
                {
                    "name": payload.get("name"),
                    "password": payload.get("password"),
                },
                broker_headers,
            )
            if status < 400:
                data = {key: data[key] for key in ("name", "uuid", "money")}
            self.send_json(status, data)
            return

        parts = path.strip("/").split("/")
        # account order actions stay behind the broker's API-key check
        if len(parts) == 6 and parts[:2] == ["api", "users"] and parts[3] == "orders" and parts[5] == "cancel":
            try:
                user_uuid = str(UUID(parts[2]))
                order_id = int(parts[4])
            except ValueError:
                self.send_json(404, {"detail": "Not found"})
                return
            status, data = api_request(
                "POST",
                f"{BROKER_URL}/user/{user_uuid}/orders/{order_id}/cancel",
                headers=broker_headers,
            )
            self.send_json(status, data)
            return

        if len(parts) == 4 and parts[:2] == ["api", "users"]:
            try:
                user_uuid = str(UUID(parts[2]))
            except ValueError:
                self.send_json(404, {"detail": "Not found"})
                return

            side = parts[3]
            if side in ("buy", "sell"):
                status, data = api_request(
                    "POST",
                    f"{BROKER_URL}/user/{side}",
                    {
                        "ticker": str(payload.get("ticker", "")).upper(),
                        "user_uuid": user_uuid,
                        "quantity": payload.get("quantity"),
                        "price": payload.get("price"),
                    },
                    broker_headers,
                )
                self.send_json(status, data)
                return

        self.send_json(404, {"detail": "Not found"})


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", 3000), ClientHandler)
    print("The Best Exchange client: http://localhost:3000")
    server.serve_forever()
