from fastapi import FastAPI
import uvicorn

from routers.misc_router import router as misc_router

app = FastAPI(title="Central Exchange API", version="1.0.0")
app.include_router(misc_router)

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8080)