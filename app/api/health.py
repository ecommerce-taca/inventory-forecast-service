from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from redis.exceptions import RedisError

router = APIRouter()

@router.get("/health/live")
async def live():
    return {"status": "alive"}

@router.get("/health/ready")
async def ready(request: Request):
    clients = request.app.state.clients
    checks = {"mysql": False, "redis": False}
    try:
        async with clients.engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        checks["mysql"] = True
    except (SQLAlchemyError, OSError):
        pass
    try:
        checks["redis"] = bool(await clients.redis.ping())
    except (RedisError, OSError):
        pass
    return JSONResponse({"status": "ready" if all(checks.values()) else "unavailable", "checks": checks},
                        status_code=200 if all(checks.values()) else 503)

