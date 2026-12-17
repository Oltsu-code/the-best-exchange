# The best stock exchange 

# Spec

- Python REST api using FastAPI and SQLite where brokers connect to it.
    - routes (everythig under /api/v1):
        - GET /health - health check
        - GET /{TICKER}/price - the price of a certin ticker
        - POST /{TICKER}/request/buy - place a buy request
        - POST /{TICKER}/request/sell - place a sell request
        - GET /{TICKER}/history/{T1}/{T2} - price histor of a stock 

- Example broker, that connects to the exchange




## API USAGE

