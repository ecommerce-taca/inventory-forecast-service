from dataclasses import asdict
from uuid import uuid4
from fastapi import APIRouter, Depends, Query, Request, HTTPException
from pydantic import BaseModel, Field
from app.api.deps import seller_scope, failure
from app.storage.projections import execute
from app.storage.forecasting import generate
from app.storage.replenishment import refresh_from_forecast

router = APIRouter(prefix="/api/v1/inventory-forecast")

def envelope(request, data):
    return {"data":data,"meta":{"request_id":request.state.request_id}}

async def config_for(db, sku, shop, lock=False):
    row = (await execute(db, "SELECT * FROM sku_replenishment_configs WHERE sku_id=:sku AND shop_id=:shop" +
                        (" FOR UPDATE" if lock else ""), sku=sku,shop=shop)).mappings().first()
    if not row:
        exists = (await execute(db,"SELECT sku_id FROM sku_replenishment_configs WHERE sku_id=:sku",sku=sku)).first()
        if exists:
            failure(403,"FORECAST_FORBIDDEN","Shop scope mismatch")
        failure(404,"FORECAST_SKU_NOT_FOUND","SKU not found")
    return dict(row)

@router.get("/dashboard")
async def dashboard(request: Request, shop=Depends(seller_scope)):
    async with request.app.state.clients.sessions() as db:
        rows = (await execute(db, """SELECT risk_level,COUNT(DISTINCT sku_id) n FROM replenishment_alerts
          WHERE shop_id=:shop AND status='OPEN' GROUP BY risk_level""",shop=shop)).mappings().all()
        counts = {r["risk_level"]:r["n"] for r in rows}
        total = (await execute(db,"SELECT COUNT(*) FROM sku_replenishment_configs WHERE shop_id=:shop",shop=shop)).scalar_one()
        acc = (await execute(db, """SELECT AVG(wape) wape,AVG(coverage_p90_rate) coverage FROM forecast_accuracy_daily
          WHERE shop_id=:shop AND eval_date>=:start""",shop=shop,
          start=request.app.state.clock.now().date()-__import__('datetime').timedelta(days=30))).mappings().one()
        urgent = (await execute(db, """SELECT * FROM replenishment_alerts WHERE shop_id=:shop AND status='OPEN'
          ORDER BY FIELD(risk_level,'STOCKOUT_CRITICAL','REORDER_SOON','OVERSTOCK_SLOW_MOVING'),created_at DESC LIMIT 10""",
          shop=shop)).mappings().all()
    wape = float(acc["wape"]) if acc["wape"] is not None else None
    return envelope(request, {"shop_id":shop,"summary":{
      "stockout_critical_count":counts.get("STOCKOUT_CRITICAL",0),
      "reorder_soon_count":counts.get("REORDER_SOON",0),
      "healthy_count":max(0,total-sum(counts.values())),
      "overstock_slow_moving_count":counts.get("OVERSTOCK_SLOW_MOVING",0)},
      "accuracy_30d":{"wape":wape,"accuracy_pct":round(100*(1-wape),1) if wape is not None else None,
      "p90_coverage_pct":float(acc["coverage"])*100 if acc["coverage"] is not None else None},
      "top_urgent_skus":[dict(r) for r in urgent]})

@router.get("/alerts")
async def alerts(request: Request, shop=Depends(seller_scope), page: int=Query(1,ge=1),
                 size: int=Query(20,ge=1,le=100), risk_level: str | None=None, status: str | None=None):
    where = "shop_id=:shop"
    params = {"shop":shop}
    if risk_level:
        where += " AND risk_level=:risk"
        params["risk"] = risk_level
    if status:
        where += " AND status=:status"
        params["status"] = status
    async with request.app.state.clients.sessions() as db:
        total = (await execute(db,"SELECT COUNT(*) FROM replenishment_alerts WHERE "+where,**params)).scalar_one()
        rows = (await execute(db,"SELECT * FROM replenishment_alerts WHERE "+where+
          " ORDER BY created_at DESC LIMIT :size OFFSET :offset",**params,size=size,offset=(page-1)*size)).mappings().all()
    return {"data":[dict(r) for r in rows],"meta":{"request_id":request.state.request_id,
      "page":page,"size":size,"total":total,"total_pages":(total+size-1)//size}}

@router.get("/skus/{sku_id}")
async def sku_detail(sku_id: str, request: Request, horizon: int=14, shop=Depends(seller_scope)):
    if horizon not in (7,14,30):
        failure(400,"FORECAST_INVALID_HORIZON","Horizon must be 7, 14 or 30")
    async with request.app.state.clients.sessions() as db:
        c = await config_for(db,sku_id,shop)
        now = request.app.state.clock.now().replace(tzinfo=None)
        forecasts = (await execute(db, """SELECT forecast_date AS date,pred_p50,pred_p90,model_used
          FROM demand_forecasts WHERE sku_id=:sku AND shop_id=:shop AND forecast_date>=:today
          ORDER BY forecast_date LIMIT :h""",sku=sku_id,shop=shop,today=now.date(),h=horizon)).mappings().all()
        history = (await execute(db, """SELECT demand_date AS date,sold_qty AS actual_qty,in_stock_ratio
          FROM daily_sku_demand WHERE sku_id=:sku AND shop_id=:shop ORDER BY demand_date DESC LIMIT 30""",
          sku=sku_id,shop=shop)).mappings().all()
    from app.engine.optimizer import optimize
    needed = c["lead_time_days"]+c["review_period_days"]
    # Fetch the full replenishment horizon independently of the chart horizon.
    async with request.app.state.clients.sessions() as db:
        full = (await execute(db, """SELECT pred_p50,pred_p90 FROM demand_forecasts
          WHERE sku_id=:sku AND forecast_date>=:today ORDER BY forecast_date LIMIT :n""",
          sku=sku_id,today=now.date(),n=needed)).mappings().all()
    metrics = asdict(optimize(full,c["current_available"],c["on_order_qty"],c["lead_time_days"],
                     c["review_period_days"],c["moq"],request.app.state.settings.overstock_dos_threshold)) if len(full)>=needed else None
    return envelope(request,{"sku_id":sku_id,"shop_id":shop,"model_used":forecasts[0]["model_used"] if forecasts else None,
      "current_available":c["current_available"],"on_order_qty":c["on_order_qty"],"metrics":metrics,
      "config":{k:c[k] for k in ("lead_time_days","review_period_days","moq","planned_promo_dates_json")},
      "history_30d":list(reversed([dict(r) for r in history])),
      "forecast":[{k:r[k] for k in ("date","pred_p50","pred_p90")} for r in forecasts],
      "reason_text":metrics["reason_text"] if metrics else None})

class ConfigUpdate(BaseModel):
    lead_time_days: int = Field(ge=1,le=90)
    review_period_days: int = Field(ge=1,le=90)
    moq: int = Field(ge=1)
    on_order_qty: int = Field(ge=0)
    planned_promo_dates: list[__import__('datetime').date] = []
    planned_discount_pct: float = Field(default=0,ge=0,le=100)

@router.put("/skus/{sku_id}/config")
async def update_config(sku_id: str, body: ConfigUpdate, request: Request, shop=Depends(seller_scope)):
    import json
    async with request.app.state.clients.sessions.begin() as db:
        await config_for(db,sku_id,shop,True)
        await execute(db, """UPDATE sku_replenishment_configs SET lead_time_days=:lead,review_period_days=:review,
          moq=:moq,on_order_qty=:qty,planned_promo_dates_json=:dates,planned_discount_pct=:discount
          WHERE sku_id=:sku AND shop_id=:shop""", lead=body.lead_time_days,review=body.review_period_days,
          moq=body.moq,qty=body.on_order_qty,dates=json.dumps([d.isoformat() for d in body.planned_promo_dates]),
          discount=body.planned_discount_pct,sku=sku_id,shop=shop)
        c = await config_for(db,sku_id,shop)
        now = request.app.state.clock.now().replace(tzinfo=None)
        metrics = await generate(db,c,now,request.app.state.loader,request.app.state.settings.overstock_dos_threshold)
    await request.app.state.clients.redis.delete(f"fc:dashboard:{shop}")
    return envelope(request,{"config":body.model_dump(mode="json"),"metrics":asdict(metrics)})

class Acknowledge(BaseModel):
    action: str
    ordered_qty: int = Field(default=0,ge=0)
    note: str | None = None

@router.post("/alerts/{alert_id}/acknowledge")
async def acknowledge(alert_id: str, body: Acknowledge, request: Request, shop=Depends(seller_scope)):
    if body.action not in ("ACKNOWLEDGED","ORDERED") or (body.action=="ORDERED" and body.ordered_qty < 1):
        failure(400,"FORECAST_INVALID_CONFIG","Invalid action or ordered quantity")
    async with request.app.state.clients.sessions.begin() as db:
        row = (await execute(db,"SELECT * FROM replenishment_alerts WHERE alert_id=:id FOR UPDATE",id=alert_id)).mappings().first()
        if not row:
            failure(404,"FORECAST_ALERT_NOT_FOUND","Alert not found")
        if row["shop_id"] != shop:
            failure(403,"FORECAST_FORBIDDEN","Shop scope mismatch")
        if row["status"] == "ORDERED" or row["status"] == "RESOLVED":
            return envelope(request,{"status":row["status"]})
        now = request.app.state.clock.now().replace(tzinfo=None)
        if body.action == "ORDERED":
            await execute(db,"UPDATE sku_replenishment_configs SET on_order_qty=on_order_qty+:qty WHERE sku_id=:sku",
                          qty=body.ordered_qty,sku=row["sku_id"])
        await execute(db,"UPDATE replenishment_alerts SET status=:status,updated_at=:now WHERE alert_id=:id",
                      status=body.action,now=now,id=alert_id)
    await request.app.state.clients.redis.delete(f"fc:dashboard:{shop}")
    return envelope(request,{"status":body.action})

