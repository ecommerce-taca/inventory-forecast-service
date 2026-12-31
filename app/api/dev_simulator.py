import asyncio
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from app.api.seller_forecast import envelope
from app.simulation import simulate

router=APIRouter(prefix="/api/v1/dev/inventory-forecast")

class Advance(BaseModel):
    days: int=Field(ge=1,le=90)
    skus: int=Field(default=30,ge=1,le=30)

@router.post("/time-travel/advance")
async def advance(body: Advance, request: Request):
    clock=request.app.state.clock
    result=await asyncio.to_thread(simulate,body.days,body.skus,clock.now().date())
    return envelope(request,{"now":clock.advance(body.days).isoformat(),"simulation":result})

