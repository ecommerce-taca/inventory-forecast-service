from dataclasses import asdict
from uuid import uuid4
from app.storage.projections import execute, add_outbox
from app.engine.optimizer import optimize

async def save_alert(db, sku, shop, metrics, available, now):
    if metrics.risk_level == "HEALTHY":
        await execute(db, """UPDATE replenishment_alerts SET status='RESOLVED',updated_at=:now
          WHERE sku_id=:sku AND status='OPEN'""", sku=sku, now=now)
        return
    existing = (await execute(db, """SELECT alert_id,risk_level FROM replenishment_alerts
      WHERE sku_id=:sku AND status='OPEN' ORDER BY created_at DESC LIMIT 1""", sku=sku)).mappings().first()
    if existing:
        await execute(db, """UPDATE replenishment_alerts SET risk_level=:risk,current_available=:available,
          days_of_supply=:dos,safety_stock=:ss,reorder_point=:rop,suggested_order_qty=:qty,
          reason_text=:reason,updated_at=:now WHERE alert_id=:id""",
          risk=metrics.risk_level, available=available, dos=metrics.days_of_supply,
          ss=metrics.safety_stock, rop=metrics.reorder_point, qty=metrics.suggested_order_qty,
          reason=metrics.reason_text, now=now, id=existing["alert_id"])
        if existing["risk_level"] != metrics.risk_level:
            await add_outbox(db, str(uuid4()), sku, {"alert_id":existing["alert_id"],
              "shop_id":shop,"sku_id":sku, **asdict(metrics)}, now)
        return
    alert_id = str(uuid4())
    await execute(db, """INSERT INTO replenishment_alerts
      (alert_id,sku_id,shop_id,risk_level,current_available,days_of_supply,safety_stock,
       reorder_point,suggested_order_qty,reason_text,status,created_at,updated_at)
      VALUES (:id,:sku,:shop,:risk,:available,:dos,:ss,:rop,:qty,:reason,'OPEN',:now,:now)""",
      id=alert_id,sku=sku,shop=shop,risk=metrics.risk_level,available=available,
      dos=metrics.days_of_supply,ss=metrics.safety_stock,rop=metrics.reorder_point,
      qty=metrics.suggested_order_qty,reason=metrics.reason_text,now=now)
    await add_outbox(db, str(uuid4()), sku, {"alert_id":alert_id,"shop_id":shop,
      "sku_id":sku, **asdict(metrics)}, now)

async def refresh_from_forecast(db, sku, now, threshold=60):
    config = (await execute(db, "SELECT * FROM sku_replenishment_configs WHERE sku_id=:sku FOR UPDATE", sku=sku)).mappings().first()
    if not config:
        return None
    rows = (await execute(db, """SELECT forecast_date,pred_p50,pred_p90 FROM demand_forecasts
      WHERE sku_id=:sku AND forecast_date>=:today ORDER BY forecast_date""",
      sku=sku,today=now.date())).mappings().all()
    needed = config["lead_time_days"] + config["review_period_days"]
    if len(rows) < needed:
        return None
    metrics = optimize(rows, config["current_available"], config["on_order_qty"],
                       config["lead_time_days"], config["review_period_days"], config["moq"], threshold)
    await save_alert(db, sku, config["shop_id"], metrics, config["current_available"], now)
    return metrics

