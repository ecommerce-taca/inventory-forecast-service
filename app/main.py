from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.config import get_settings
from app.clock import ClockProvider
from app.storage.clients import Clients
from app.api.health import router as health_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.settings = settings
    app.state.clock = ClockProvider(settings)
    app.state.clients = Clients(settings)
    try:
        yield
    finally:
        await app.state.clients.close()

app = FastAPI(title="Inventory Forecast Service", lifespan=lifespan)
app.include_router(health_router)

