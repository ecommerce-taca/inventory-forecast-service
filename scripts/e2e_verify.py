"""Run against the isolated infrastructure started by run_e2e.ps1."""
import asyncio
import json
import socket
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import boto3
import httpx
import uvicorn
from aiokafka import AIOKafkaConsumer, AIOKafkaProducer
from aiokafka.admin import AIOKafkaAdminClient, NewTopic

from app.config import get_settings
from app.clock import ClockProvider
from app.main import app
from app.storage.clients import Clients
from app.storage.projections import execute
from app.storage.forecasting import generate
from app.engine.predictor import ModelLoader
from app.workers import consumer
from app.workers.daily_forecast_job import run_daily
from app.workers.trainer_worker import train_once
from app.workers.outbox_relay import relay_once


async def wait_for(check, task=None, timeout=90):
    async def poll():
        while True:
            if task and task.done():
                await task
                raise RuntimeError("Consumer stopped")
            value = await check()
            if value:
                return value
            await asyncio.sleep(0.5)
    return await asyncio.wait_for(poll(), timeout)


async def main():
    settings = get_settings()
    clock = ClockProvider(settings)
    clients = Clients(settings)
    loader = ModelLoader(settings)
    s3 = boto3.client("s3", endpoint_url=settings.s3_endpoint_url,
        aws_access_key_id=settings.aws_access_key_id,
        aws_secret_access_key=settings.aws_secret_access_key)
    admin = AIOKafkaAdminClient(bootstrap_servers=settings.kafka_brokers)
    producer = AIOKafkaProducer(bootstrap_servers=settings.kafka_brokers)
    reader = None
    consumer_task = server_task = None
    sock = socket.socket()
    server = None
    try:
        await asyncio.to_thread(s3.create_bucket, Bucket=settings.s3_bucket)
        await admin.start()
        await admin.create_topics([NewTopic(t, num_partitions=1, replication_factor=1) for t in
            (*consumer.TOPICS, consumer.DLQ, "inventory.forecast.events.v1")])
        await producer.start()
        consumer_task = asyncio.create_task(consumer.run())
        now = clock.now().replace(tzinfo=None)
        shop = "e2e-shop"
        skus = [f"e2e-sku-{i}" for i in range(4)]

        async def publish(topic, typ, payload, stamp):
            body = {"event_id": str(uuid4()), "schema_version": 1, "event_type": typ,
                "occurred_at": stamp.replace(tzinfo=timezone.utc).isoformat(), "payload": payload}
            await producer.send_and_wait(topic, json.dumps(body).encode())

        await publish("product.events.v1", "product.skus_updated",
            {"shop_id": shop, "primary_category_id": "e2e-category", "skus": skus}, now)

        async def count_configs():
            async with clients.sessions() as db:
                return (await execute(db, "SELECT COUNT(*) FROM sku_replenishment_configs WHERE shop_id=:s", s=shop)).scalar_one() == 4
        await wait_for(count_configs, consumer_task)
        await publish("inventory.events.v1", "inventory.stock_snapshot.updated",
            {"sku_id": skus[0], "available_qty": 65, "source_version": 1}, now)
        await publish("order.events.v1", "order.created",
            {"order_id": "e2e-order", "shop_id": shop, "items": [{"sku_id": skus[0], "quantity": 15}]}, now)

        async def projections_ready():
            async with clients.sessions() as db:
                row = (await execute(db, "SELECT current_available FROM sku_replenishment_configs WHERE sku_id=:sku",
                                     sku=skus[0])).scalar_one()
                n = (await execute(db, "SELECT COUNT(*) FROM order_demand_items WHERE order_id='e2e-order'")).scalar_one()
                return row == 65 and n == 1
        await wait_for(projections_ready, consumer_task)
        async def cache_ready():
            return await clients.redis.get(f"fc:vel:{skus[0]}:{now:%Y%m%d%H}")
        assert await wait_for(cache_ready, consumer_task) == "15"
        print("PASS Kafka product/order/stock projections and Redis velocity", flush=True)

        # Historical fixture supplies sufficient training data. Live events above
        # exercise the real consumer and the fixture keeps the test fast.
        async with clients.sessions.begin() as db:
            hourly, daily = [], []
            for i, sku in enumerate(skus):
                for ago in range(1, 61):
                    day = now.date() - timedelta(days=ago)
                    qty = 8 + i + int(day.weekday() >= 5) * 2 + ago % 3
                    hourly.append({"shop":shop,"sku":sku,"hour":datetime.combine(day, now.time().replace(
                        minute=0,second=0,microsecond=0)), "qty":qty})
                    daily.append({"shop":shop,"sku":sku,"day":day,"qty":qty})
            from sqlalchemy import text
            await db.execute(text("""INSERT INTO sku_hourly_demand (shop_id,sku_id,demand_hour,qty)
                VALUES (:shop,:sku,:hour,:qty)"""), hourly)
            await db.execute(text("""INSERT INTO daily_sku_demand (shop_id,sku_id,demand_date,sold_qty,in_stock_ratio)
                VALUES (:shop,:sku,:day,:qty,1)"""), daily)
            await execute(db, """INSERT INTO forecast_snapshots
              (sku_id,shop_id,forecast_date,generated_at,pred_p50,pred_p90,model_version)
              VALUES (:sku,:shop,:day,:generated,9,14,'fixture')""", sku=skus[0],shop=shop,
              day=now.date()-timedelta(days=1),generated=now-timedelta(days=2))

        assert await run_daily(clients, clock, settings, loader) == 4
        key=f"daily_sku_demand/month={(now.date()-timedelta(days=1)):%Y-%m}/{now.date()-timedelta(days=1)}.parquet"
        await asyncio.to_thread(s3.head_object, Bucket=settings.s3_bucket, Key=key)
        async with clients.sessions() as db:
            assert (await execute(db, "SELECT COUNT(*) FROM forecast_accuracy_daily WHERE shop_id=:shop", shop=shop)).scalar_one() == 1
        print("PASS daily forecast, accuracy and MinIO Parquet", flush=True)

        version, promoted = await train_once(clients, settings, clock)
        assert promoted
        async with clients.sessions.begin() as db:
            pair, loaded_version = await loader.active(db)
            assert pair and loaded_version == version
            assert len(pair.predict([1.0]*14)) == 2
            config = (await execute(db, "SELECT * FROM sku_replenishment_configs WHERE sku_id=:sku",
                                    sku=skus[0])).mappings().one()
            await generate(db, config, clock.now().replace(tzinfo=None), loader)
        print("PASS LightGBM training, ONNX upload, promotion and inference", flush=True)

        await publish("inventory.events.v1", "inventory.stock_snapshot.updated",
            {"sku_id":skus[0],"available_qty":1,"source_version":2}, clock.now().replace(tzinfo=None))
        async def critical_ready():
            async with clients.sessions() as db:
                return (await execute(db, """SELECT COUNT(*) FROM replenishment_alerts
                  WHERE sku_id=:sku AND risk_level='STOCKOUT_CRITICAL' AND status='OPEN'""",sku=skus[0])).scalar_one()
        await wait_for(critical_ready, consumer_task)
        assert await relay_once(clients, producer, clock) > 0
        reader = AIOKafkaConsumer("inventory.forecast.events.v1", bootstrap_servers=settings.kafka_brokers,
                                  group_id="e2e-reader-"+str(uuid4()), auto_offset_reset="earliest")
        await reader.start()
        async def read_alert():
            while True:
                msg = await reader.getone()
                event = json.loads(msg.value)
                if event["payload"].get("sku_id") == skus[0] and event["payload"].get("risk_level") == "STOCKOUT_CRITICAL":
                    return event
        event = await asyncio.wait_for(read_alert(), 30)
        assert event["event_type"] == "inventory.forecast.alert_raised"
        print("PASS critical stock alert and Kafka outbox delivery", flush=True)

        sock.bind(("127.0.0.1", 0))
        sock.listen(128)
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", lifespan="on"))
        server_task = asyncio.create_task(server.serve(sockets=[sock]))
        async def serving():
            if server_task.done():
                await server_task
            return server.started
        await wait_for(serving)
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as http:
            seller = {"X-User-Shop-Scope":shop,"X-User-Roles":"SELLER"}
            admin_headers = {"X-User-Roles":"SUPER_ADMIN"}
            assert (await http.get("/health/ready")).status_code == 200
            assert (await http.get("/api/v1/inventory-forecast/dashboard")).status_code == 401
            dashboard = await http.get("/api/v1/inventory-forecast/dashboard", headers=seller)
            dashboard.raise_for_status()
            detail = await http.get(f"/api/v1/inventory-forecast/skus/{skus[0]}?horizon=14", headers=seller)
            detail.raise_for_status()
            assert len(detail.json()["data"]["forecast"]) == 14
            assert detail.json()["data"]["model_used"] == "LIGHTGBM_QUANTILE"
            forbidden = await http.get(f"/api/v1/inventory-forecast/skus/{skus[0]}",
                headers={"X-User-Shop-Scope":"other-shop","X-User-Roles":"SELLER"})
            assert forbidden.status_code == 403
            alerts = (await http.get("/api/v1/inventory-forecast/alerts",headers=seller,
                                     params={"risk_level":"STOCKOUT_CRITICAL"})).json()["data"]
            alert = next(a for a in alerts if a["sku_id"] == skus[0])
            response = await http.post(f"/api/v1/inventory-forecast/alerts/{alert['alert_id']}/acknowledge",
                headers=seller,json={"action":"ORDERED","ordered_qty":20})
            response.raise_for_status()
            update = await http.put(f"/api/v1/inventory-forecast/skus/{skus[0]}/config",headers=seller,
                json={"lead_time_days":5,"review_period_days":7,"moq":10,"on_order_qty":20,
                      "planned_promo_dates":[],"planned_discount_pct":0})
            update.raise_for_status()
            models = await http.get("/api/v1/admin/inventory-forecast/models",headers=admin_headers)
            models.raise_for_status()
            model_id = models.json()["data"][0]["model_id"]
            rollback = await http.post(f"/api/v1/admin/inventory-forecast/models/{model_id}/rollback",headers=admin_headers)
            rollback.raise_for_status()
            accuracy = await http.get("/api/v1/admin/inventory-forecast/accuracy",headers=admin_headers)
            accuracy.raise_for_status()
            assert accuracy.json()["data"]["wape"] is not None
        print("PASS HTTP Seller/Admin APIs, tenant isolation, order confirmation and model rollback", flush=True)
        print("E2E PASSED", flush=True)
    finally:
        if server:
            server.should_exit = True
        if server_task:
            await server_task
        sock.close()
        if consumer_task:
            consumer_task.cancel()
            await asyncio.gather(consumer_task, return_exceptions=True)
        if reader:
            await reader.stop()
        await producer.stop()
        await admin.close()
        await clients.close()


if __name__ == "__main__":
    asyncio.run(main())
