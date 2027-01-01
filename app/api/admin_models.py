from fastapi import APIRouter, Depends, Request
from app.api.deps import admin_scope, failure
from app.api.seller_forecast import envelope
from app.storage.projections import execute
from datetime import timedelta

router=APIRouter(prefix="/api/v1/admin/inventory-forecast",dependencies=[Depends(admin_scope)])

@router.get("/accuracy")
async def accuracy(request: Request):
    start=request.app.state.clock.now().date()-timedelta(days=30)
    async with request.app.state.clients.sessions() as db:
        row=(await execute(db, """SELECT SUM(wape*total_actual_qty)/NULLIF(SUM(total_actual_qty),0) AS wape,
          AVG(coverage_p90_rate) AS coverage,COUNT(*) AS samples
          FROM forecast_accuracy_daily WHERE eval_date>=:start""",start=start)).mappings().one()
    return envelope(request,{"wape":float(row["wape"]) if row["wape"] is not None else None,
      "p90_coverage_rate":float(row["coverage"]) if row["samples"] else None})

@router.get("/models")
async def models(request: Request):
    async with request.app.state.clients.sessions() as db:
        rows=(await execute(db,"SELECT * FROM forecast_model_registry ORDER BY trained_at DESC")).mappings().all()
    return envelope(request,[dict(r) for r in rows])

@router.post("/models/{model_id}/rollback")
async def rollback(model_id: str, request: Request):
    async with request.app.state.clients.sessions.begin() as db:
        row=(await execute(db,"SELECT version FROM forecast_model_registry WHERE model_id=:id FOR UPDATE",
                           id=model_id)).first()
        if not row:
            failure(404,"FORECAST_MODEL_NOT_FOUND","Model not found")
        pair=(await execute(db,"SELECT quantile_type FROM forecast_model_registry WHERE version=:v",
                            v=row.version)).scalars().all()
        if not {"P50","P90"}<=set(pair):
            failure(400,"FORECAST_INVALID_CONFIG","Incomplete model pair")
        await execute(db,"UPDATE forecast_model_registry SET status='RETIRED' WHERE status='ACTIVE'")
        await execute(db,"UPDATE forecast_model_registry SET status='ACTIVE' WHERE version=:v",v=row.version)
    return envelope(request,{"version":row.version,"status":"ACTIVE"})

