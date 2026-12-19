# The Best Exchange

The Best Exchange is a FastAPI and SQLite stock-exchange prototype. It includes a
central exchange API and an example broker API.

## Services

| Service | Default address | Description |
| --- | --- | --- |
| Central exchange | `http://localhost:8080` | Exchange data and order endpoints |
| Broker example | `http://localhost:8001` | Example broker API backed by SQLite |

## Getting started

### Start both services

Create a local `.env` file and set a non-empty `BROKER_API_KEY` in it. Compose requires this
key to start the broker; the checked-in `.env.example` contains no secret.

```bash
cp .env.example .env
# Edit .env and set BROKER_API_KEY
docker compose up --build
```

The central exchange is available on port `8080`, and the broker is available on port `8001`.
Both services keep their SQLite data in local `data/` directories.

Verify the central exchange is running:

```bash
curl http://localhost:8080/api/v1/health
```

Interactive API documentation is available at `/docs` for each service.

### Run the broker without Docker

```bash
pip install -r broker/requirements.txt
BROKER_API_KEY="<your-broker-api-key>" python -m uvicorn main:broker --app-dir broker --host 0.0.0.0 --port 8001
```

To run the central exchange without Docker, install its dependencies and launch it separately:

```bash
pip install -r central_exchange/requirements.txt
python -m uvicorn main:app --app-dir central_exchange --host 0.0.0.0 --port 8080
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

