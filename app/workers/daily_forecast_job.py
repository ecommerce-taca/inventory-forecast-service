import asyncio
import logging
from datetime import timedelta
from io import BytesIO
import boto3
import pyarrow as pa
import pyarrow.parquet as pq
from app.config import get_settings
from app.clock import ClockProvider
from app.storage.clients import Clients
from app.storage.projections import execute
from app.storage.forecasting import generate
from app.engine.predictor import ModelLoader

log = logging.getLogger(__name__)

def accuracy(actual, p50, p90):
    n = len(actual)
    if not n:
        return 0.0,0.0,0.0
    error = sum(abs(a-b) for a,b in zip(actual,p50))
    return error/max(sum(actual),1), error/n, sum(a<=b for a,b in zip(actual,p90))/n

def archive(settings, day, rows):
    if not rows:
        return
    table = pa.Table.from_pylist(rows)
    out = BytesIO()
    pq.write_table(table,out)
    client = boto3.client("s3",endpoint_url=settings.s3_endpoint_url,
       aws_access_key_id=settings.aws_access_key_id,aws_secret_access_key=settings.aws_secret_access_key)
    client.put_object(Bucket=settings.s3_bucket,Key=f"daily_sku_demand/month={day:%Y-%m}/{day}.parquet",
                      Body=out.getvalue())

async def run_daily(clients, clock, settings, loader):
    now = clock.now().replace(tzinfo=None)
    day = now.date()-timedelta(days=1)
    async with clients.sessions.begin() as db:
        configs = (await execute(db,"SELECT * FROM sku_replenishment_configs")).mappings().all()
        daily = []
        evaluation = {}
        for c in configs:
            sku, shop = c["sku_id"],c["shop_id"]
            qty = int((await execute(db, """SELECT COALESCE(SUM(qty),0) FROM sku_hourly_demand
              WHERE sku_id=:sku AND shop_id=:shop AND demand_hour>=:start AND demand_hour<:end""",
              sku=sku,shop=shop,start=day,end=day+timedelta(days=1))).scalar_one())
            # Carry the last observed stock state across the day, integrating time in stock.
            obs = (await execute(db, """SELECT observed_at,available_qty FROM stock_observations
              WHERE sku_id=:sku AND observed_at<:end ORDER BY observed_at""",
              sku=sku,end=day+timedelta(days=1))).mappings().all()
            start = __import__('datetime').datetime.combine(day,__import__('datetime').time())
            end = start+timedelta(days=1)
            state, cursor, in_stock = None,start,0.0
            for o in obs:
                at=o["observed_at"]
                if at <= start:
                    state=o["available_qty"]>0
                    continue
                if state is not False:
                    in_stock += (at-cursor).total_seconds()
                cursor,state=at,o["available_qty"]>0
            if state is not False:
                in_stock += (end-cursor).total_seconds()
            ratio=min(1.0,max(0.0,in_stock/86400))
            await execute(db, """INSERT INTO daily_sku_demand (shop_id,sku_id,demand_date,sold_qty,in_stock_ratio)
              VALUES (:shop,:sku,:day,:qty,:ratio) ON DUPLICATE KEY UPDATE
              sold_qty=VALUES(sold_qty),in_stock_ratio=VALUES(in_stock_ratio)""",
              shop=shop,sku=sku,day=day,qty=qty,ratio=ratio)
            daily.append({"demand_date":day.isoformat(),"sku_id":sku,"shop_id":shop,
              "category_id":c["category_id"],"sold_qty":qty,"in_stock_ratio":ratio})
            snap = (await execute(db, """SELECT pred_p50,pred_p90,model_version FROM forecast_snapshots
              WHERE sku_id=:sku AND shop_id=:shop AND forecast_date=:day AND generated_at<:cutoff
              ORDER BY generated_at DESC LIMIT 1""",sku=sku,shop=shop,day=day,cutoff=day)).mappings().first()
            if snap:
                evaluation.setdefault(shop,[]).append((qty,snap["pred_p50"],snap["pred_p90"],snap["model_version"]))
        for shop, items in evaluation.items():
            actual,p50,p90,versions=zip(*items)
            wape,mae,coverage=accuracy(actual,p50,p90)
            await execute(db, """INSERT INTO forecast_accuracy_daily
              (eval_date,shop_id,model_version,total_actual_qty,total_pred_p50,wape,mae,coverage_p90_rate)
              VALUES (:day,:shop,:ver,:actual,:pred,:wape,:mae,:coverage)
              ON DUPLICATE KEY UPDATE model_version=VALUES(model_version),total_actual_qty=VALUES(total_actual_qty),
              total_pred_p50=VALUES(total_pred_p50),wape=VALUES(wape),mae=VALUES(mae),
              coverage_p90_rate=VALUES(coverage_p90_rate)""",day=day,shop=shop,
              ver=max(set(versions),key=versions.count),actual=sum(actual),pred=sum(p50),
              wape=wape,mae=mae,coverage=coverage)
        for c in configs:
            await generate(db,c,now,loader,settings.overstock_dos_threshold)
    await asyncio.to_thread(archive,settings,day,daily)
    return len(configs)

async def run():
    settings=get_settings()
    clients=Clients(settings)
    clock=ClockProvider(settings)
    loader=ModelLoader(settings)
    try:
        while True:
            now=clock.now()
            target=now.replace(hour=1,minute=0,second=0,microsecond=0)
            if target <= now:
                target += timedelta(days=1)
            await asyncio.sleep((target-now).total_seconds())
            try:
                await run_daily(clients,clock,settings,loader)
            except Exception:
                log.exception("Daily forecast job failed")
    finally:
        await clients.close()

if __name__ == "__main__":
    asyncio.run(run())

