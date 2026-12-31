from datetime import timedelta
from uuid import uuid4
from app.storage.projections import execute
from app.storage.replenishment import refresh_from_forecast
from app.engine.router import forecast

async def history_for(db, shop, sku, today, days=180):
    start = today - timedelta(days=days)
    rows = (await execute(db, """SELECT DATE(demand_hour) AS d,SUM(qty) AS qty FROM sku_hourly_demand
      WHERE shop_id=:shop AND sku_id=:sku AND demand_hour>=:start AND demand_hour<:today
      GROUP BY DATE(demand_hour)""", shop=shop,sku=sku,start=start,today=today)).mappings().all()
    demand = {r["d"]:int(r["qty"]) for r in rows}
    ratios = (await execute(db, """SELECT demand_date,in_stock_ratio FROM daily_sku_demand
      WHERE shop_id=:shop AND sku_id=:sku AND demand_date>=:start AND demand_date<:today""",
      shop=shop,sku=sku,start=start,today=today)).mappings().all()
    stock = {r["demand_date"]:float(r["in_stock_ratio"]) for r in ratios}
    return [{"date":start+timedelta(days=i), "sold_qty":demand.get(start+timedelta(days=i),0),
             "in_stock_ratio":stock.get(start+timedelta(days=i),1.0)}
            for i in range(days)]

async def generate(db, config, now, loader, threshold=60):
    today = now.date()
    sku, shop = config["sku_id"], config["shop_id"]
    history = await history_for(db,shop,sku,today)
    # History begins on the first observed demand; new SKUs must retain their true age.
    first = (await execute(db, """SELECT MIN(demand_hour) FROM sku_hourly_demand
      WHERE shop_id=:shop AND sku_id=:sku""", shop=shop,sku=sku)).scalar_one()
    if first:
        history = [r for r in history if r["date"] >= first.date()]
    else:
        history = []
    baseline = (await execute(db, """SELECT COALESCE(AVG(d.qty),0) FROM (
      SELECT SUM(h.qty) qty FROM sku_hourly_demand h JOIN sku_replenishment_configs c ON c.sku_id=h.sku_id
      WHERE c.shop_id=:shop AND c.category_id=:cat AND h.demand_hour>=:start AND h.demand_hour<:today
      GROUP BY h.sku_id,DATE(h.demand_hour)) d""",
      shop=shop,cat=config["category_id"],start=today-timedelta(days=28),today=today)).scalar_one()
    model, version = await loader.active(db)
    import json
    dates = config["planned_promo_dates_json"] or []
    if isinstance(dates,str):
        dates=json.loads(dates)
    from datetime import date
    promo = {date.fromisoformat(d) for d in dates}
    horizon = max(30, config["lead_time_days"]+config["review_period_days"])
    method, result = forecast(history,today,horizon,float(baseline),promo,
                              float(config["planned_discount_pct"]),model)
    for i, row in enumerate(result,1):
        params = dict(id=str(uuid4()),sku=sku,shop=shop,day=row["date"],h=i,p50=row["pred_p50"],
                      p90=row["pred_p90"],method=method,version=version or "baseline",now=now)
        await execute(db, """INSERT INTO demand_forecasts
          (forecast_id,sku_id,shop_id,forecast_date,horizon_day,pred_p50,pred_p90,model_used,model_version,generated_at)
          VALUES (:id,:sku,:shop,:day,:h,:p50,:p90,:method,:version,:now)
          ON DUPLICATE KEY UPDATE horizon_day=VALUES(horizon_day),pred_p50=VALUES(pred_p50),
          pred_p90=VALUES(pred_p90),model_used=VALUES(model_used),model_version=VALUES(model_version),
          generated_at=VALUES(generated_at)""", **params)
        await execute(db, """INSERT IGNORE INTO forecast_snapshots
          (sku_id,shop_id,forecast_date,generated_at,pred_p50,pred_p90,model_version)
          VALUES (:sku,:shop,:day,:now,:p50,:p90,:version)""",
          sku=sku,shop=shop,day=row["date"],now=now,p50=row["pred_p50"],p90=row["pred_p90"],version=version or "baseline")
    return await refresh_from_forecast(db,sku,now,threshold)

