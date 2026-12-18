# The Best Exchange

The Best Exchange is a FastAPI and SQLite stock-exchange prototype. It includes a
central exchange API and an example broker API.

## Services

| Service | Default address | Description |
| --- | --- | --- |
| Central exchange | `http://localhost:8080` | Exchange data and order endpoints |
| Broker example | `http://localhost:8001` | Example broker API backed by SQLite |

Interactive API documentation is available at `/docs` for each service.

## Getting started

### Central exchange

Start the central exchange with Docker Compose:

```bash
docker compose up --build
```

Verify that the service is running:

```bash
curl http://localhost:8080/api/v1/health
```

### Broker

Set the broker API key before starting the example broker:

```bash
cp .env.example .env
export BROKER_API_KEY="<your-broker-api-key>"
python broker/broker.py
```

The broker listens on port `8001`. Install the central exchange and broker
dependencies first if you are running outside Docker:

```bash
pip install -r central_exchange/requirements.txt
pip install fastapi uvicorn python-dotenv
```

## API endpoints

### Central exchange

All current central-exchange routes use the `/api/v1` prefix.

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/v1/health` | Health check |
| `GET` | `/api/v1/{ticker}/price` | Latest price for a ticker |
| `GET` | `/api/v1/{ticker}/buy` | Example buy endpoint |
| `GET` | `/api/v1/{ticker}/sell` | Example sell endpoint |

Example:

```bash
curl http://localhost:8080/api/v1/AAPL/price
```

### Broker

Broker routes require the `Broker-API-Key` header.

| Method | Path | Description |
| --- | --- | --- |
| `POST` | `/user/new` | Create a broker user |
| `POST` | `/user/buy` | Create a broker buy order |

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

> [!IMPORTANT]
> The broker API key must be provided through `BROKER_API_KEY`. Do not commit
> credentials or real passwords to the repository.

## Project structure

```text
central_exchange/  Central exchange FastAPI application
broker/            Example broker API
client/            Broker client experiments
compose.yaml       Docker Compose configuration
```

