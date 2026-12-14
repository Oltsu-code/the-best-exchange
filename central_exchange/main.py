from fastapi import FastAPI
import uvicorn

app = FastAPI()

@app.get("/api/health")
async def root():
    return {"hello": "world"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("central_exchange.main:app", host="0.0.0.0", port=8080, reload=True)