from fastapi import FastAPI

app = FastAPI(title="InfraGuard API")


@app.get("/")
async def root() -> dict[str, str]:
    return {"message": "InfraGuard API is running"}
