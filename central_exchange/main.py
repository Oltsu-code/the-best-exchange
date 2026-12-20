from fastapi import FastAPI
import uvicorn
import db
from dotenv import load_dotenv
from routers.misc_router import router as misc_router
from routers.ticker_data_router import router as ticker_data_router
from routers.requests_router import router as requests_router
from routers.admin_router import router as admin_router

load_dotenv()

# init the db
db.init_db()

# create the fastapi app
app = FastAPI(title="Central Exchange API", version="1.0.0")

# add the router
app.include_router(misc_router)
app.include_router(ticker_data_router)
app.include_router(requests_router)
app.include_router(admin_router)

# run with uvicorn
if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8080)