from fastapi import FastAPI
import uvicorn
import db
from routers.misc_router import router as misc_router
from routers.ticker_data_router import router as ticker_data_router
from routers.requests_router import router as requests_router

try: 
    db.init_db
except:
    raise "Could not init db"

app = FastAPI(title="Central Exchange API", version="1.0.0")
app.include_router(misc_router)
app.include_router(ticker_data_router)
app.include_router(requests_router)

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8080)