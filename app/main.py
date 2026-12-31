from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.config import get_settings
from app.clock import ClockProvider
from app.storage.clients import Clients
from app.api.health import router as health_router
from app.api.seller_forecast import router as seller_router
from app.api.admin_models import router as admin_router
from app.engine.predictor import ModelLoader
from fastapi import Request, HTTPException
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from uuid import uuid4

@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.settings = settings
    app.state.clock = ClockProvider(settings)
    app.state.clients = Clients(settings)
    app.state.loader = ModelLoader(settings)
    try:
        yield
    finally:
        await app.state.clients.close()

app = FastAPI(title="Inventory Forecast Service", lifespan=lifespan)
app.include_router(health_router)
app.include_router(seller_router)
app.include_router(admin_router)
if get_settings().simulator_enabled():
    from app.api.dev_simulator import router as dev_router
    app.include_router(dev_router)

@app.middleware("http")
async def request_identity(request: Request, call_next):
    request.state.request_id = request.headers.get("X-Request-ID") or str(uuid4())
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    return response

@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    detail = exc.detail if isinstance(exc.detail, dict) else {"code":"FORECAST_INTERNAL_ERROR","message":str(exc.detail)}
    return JSONResponse({"error":{**detail,"details":{},"trace_id":request.state.request_id}}, status_code=exc.status_code)

@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    return JSONResponse({"error":{"code":"FORECAST_INVALID_CONFIG","message":"Invalid request",
        "details":{},"trace_id":request.state.request_id}}, status_code=400)

