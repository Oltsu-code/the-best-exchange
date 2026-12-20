# The Best Exchange

The Best Exchange is a FastAPI and SQLite stock-exchange prototype. It includes a
central exchange API and an example broker API.

## Services

| Service | Default address | Description |
| --- | --- | --- |
| Central exchange | `http://localhost:8080` | Exchange data and order endpoints |
| Broker example | `http://localhost:8001` | Example broker API backed by SQLite |
| Browser client | `http://localhost:3000` | Web interface for accounts, trading, balances, holdings, and orders |

## Getting started

### Start the services

Create a local `.env` file and set `BROKER_API_KEY` and `EXCHANGE_ADMIN_API_KEY` to
different random secrets. The admin key must be at least 32 bytes. Set `EXCHANGE_URL` to
the exchange address (`http://localhost:8080` for this local Compose stack). Compose starts
without the exchange broker credentials; those are securely provisioned through the admin
API below. The checked-in `.env.example` contains no secrets.

```bash
cp .env.example .env
# Run this twice; put the two different values in BROKER_API_KEY and EXCHANGE_ADMIN_API_KEY.
python -c "import secrets; print(secrets.token_urlsafe(32))"
# Install once in the Python environment used to run the CLI.
pip install -r central_exchange/requirements.txt
docker compose up --build
```

The first run starts the web services, but trading stays disabled until the broker is
registered. Create an exchange broker using the remote admin CLI:

```bash
python central_exchange/cli.py broker browser-client
```

Copy the printed broker ID and exchange API key into `EXCHANGE_BROKER_ID` and
`EXCHANGE_API_KEY` in `.env`, then restart the broker to apply them:

```bash
docker compose up -d --force-recreate broker
```

The exchange API key is shown only when the broker is created; save it in `.env`.
The admin key is separate and grants full administrative access, so keep it private.

Add stocks through the same remote admin CLI:

```bash
python central_exchange/cli.py stock AAPL "Apple Inc." 100
```

The CLI uses `EXCHANGE_URL` and `EXCHANGE_ADMIN_API_KEY` from `.env`. Admin access is
disabled when the admin key is unset or shorter than 32 bytes. Use HTTPS for remote
exchange URLs; plain HTTP is accepted only for loopback development.

The central exchange is available on port `8080`, the broker on port `8001`, and the browser
client at `http://localhost:3000`. The exchange and broker keep their SQLite data in local
`data/` directories.

### Per-service Docker environment

| Docker service | Variable | Value |
| --- | --- | --- |
| `central-exchange` | `EXCHANGE_ADMIN_API_KEY` | A private random secret of at least 32 bytes |
| `broker` | `BROKER_API_KEY` | A private random secret; use the same value in `client` |
| `broker` | `EXCHANGE_URL` | Private exchange URL, for example `http://central-exchange:8080` |
| `broker` | `EXCHANGE_API_KEY` | Exchange API key returned when the broker is registered |
| `broker` | `EXCHANGE_BROKER_ID` | Broker ID returned when the broker is registered |
| `client` | `BROKER_URL` | Private broker URL, for example `http://broker:8001` |
| `client` | `BROKER_API_KEY` | The same value configured on `broker` |
| `client` | `EXCHANGE_URL` | Private exchange URL, for example `http://central-exchange:8080` |

### Run the broker without Docker

```bash
pip install -r broker/requirements.txt
BROKER_API_KEY="<your-broker-api-key>" \
EXCHANGE_URL="http://localhost:8080" \
EXCHANGE_API_KEY="<your-exchange-api-key>" \
EXCHANGE_BROKER_ID="<your-exchange-broker-id>" \
python -m uvicorn main:broker --app-dir broker --host 0.0.0.0 --port 8001
```

To run the central exchange without Docker, install its dependencies and launch it separately:

```bash
pip install -r central_exchange/requirements.txt
python -m uvicorn main:app --app-dir central_exchange --host 0.0.0.0 --port 8080
```

## API endpoints

### Central exchange

Public and broker endpoints use `/api/v1`; administrative endpoints use `/admin/v1` and
require the `Exchange-Admin-API-Key` header.

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/v1/health` | Health check |
| `GET` | `/api/v1/stocks` | List available stocks |
| `GET` | `/api/v1/book/{ticker}` | Public aggregated buy and sell price levels |
| `GET` | `/api/v1/trades/{ticker}` | Recent executed trades |
| `GET` | `/api/v1/{ticker}/price` | Latest price for a ticker |
| `POST` | `/api/v1/order` | Submit a limit order |
| `GET` | `/api/v1/order/{order_id}` | Get order status |
| `GET` | `/api/v1/order/{order_id}/trades` | List order trades |
| `POST` | `/api/v1/order/{order_id}/cancel` | Cancel an open order |
| `POST` | `/admin/v1/brokers` | Create broker credentials |
| `POST` | `/admin/v1/stocks` | Add a stock |
| `GET` | `/admin/v1/stocks` | List stocks |
| `PUT` | `/admin/v1/stocks/{ticker}/price` | Update a stock price |
| `GET` | `/admin/v1/book/{ticker}` | View the order book |
| `POST` | `/admin/v1/orders` | Place an administrative order |
| `GET` | `/admin/v1/orders/{order_id}` | Get order status |
| `POST` | `/admin/v1/orders/{order_id}/cancel` | Cancel an open order |
| `GET` | `/admin/v1/trades/{ticker}` | List recent trades |

Example:

```bash
curl http://localhost:8080/api/v1/AAPL/price
```

### Broker

Broker routes require the `Broker-API-Key` header.

| Method | Path | Description |
| --- | --- | --- |
| `POST` | `/user/new` | Create a broker user |
| `POST` | `/user/signin` | Sign in |
| `POST` | `/user/buy` | Place a limit buy order |
| `POST` | `/user/sell` | Place a limit sell order |
| `GET` | `/user/{user_uuid}/money` | Get account balance |
| `GET` | `/user/{user_uuid}/holdings` | Get holdings |
| `GET` | `/user/{user_uuid}/orders` | Get order history |
| `POST` | `/user/{user_uuid}/orders/{order_id}/cancel` | Cancel one of the user's open orders |

Cash and holdings change only when the exchange reports confirmed fills. Open buy orders
reserve buying power at their limit price; open sell orders reserve shares. The money
endpoint returns `money` (settled cash), `reserved_money`, and `available_money`. Holdings
include total, reserved, and available share quantities. Cancelling an open order releases
its unfilled reservation; any partial fills remain settled. The order book is aggregated by
price and does not expose broker identifiers.

Example:

```bash
curl -X POST http://localhost:8001/user/new \
  -H "Content-Type: application/json" \
  -H "Broker-API-Key: $BROKER_API_KEY" \
  -d '{
    "name": "Example User",
    "uuid": "123e4567-e89b-12d3-a456-426614174000",
    "money": 10000,
    "password": "example"
  }'
```
### Client

The client is an HTML web client served by `client/client.py`. Its helper routes proxy
account requests to the broker and public market data to the exchange. The page shows the
order book, recent trades, account balances, holdings, and order history, with cancellation
for open orders.

## Project structure

```text
central_exchange/  Central exchange FastAPI application
broker/            Example broker API
client/            Browser client and broker API proxy
compose.yaml       Docker Compose configuration
```

