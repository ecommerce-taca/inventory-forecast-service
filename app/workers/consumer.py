import asyncio
import json
import logging
from datetime import timedelta
from aiokafka import AIOKafkaConsumer, AIOKafkaProducer
from app.config import get_settings
from app.clock import ClockProvider
from app.storage.clients import Clients
from app.storage.projections import apply_event, execute, add_outbox
from app.workers.events import parse_event, InvalidEvent
from app.engine.spike_detector import is_spike
from uuid import uuid5, NAMESPACE_URL

log = logging.getLogger(__name__)
TOPICS = ("order.events.v1", "inventory.events.v1", "product.events.v1")
DLQ = "inventory.forecast.events.dlq.v1"

async def refresh_velocity(clients, touched, now):
    for shop, sku, hour in touched:
        async with clients.sessions() as db:
            recent = (await execute(db, """SELECT COALESCE(SUM(qty),0) FROM sku_hourly_demand
              WHERE shop_id=:shop AND sku_id=:sku AND demand_hour > :start AND demand_hour <= :end""",
              shop=shop, sku=sku, start=hour-timedelta(hours=6), end=hour)).scalar_one()
            baseline = []
            for weeks in range(1, 9):
                end = hour-timedelta(weeks=weeks)
                value = (await execute(db, """SELECT COALESCE(SUM(qty),0) FROM sku_hourly_demand
                  WHERE shop_id=:shop AND sku_id=:sku AND demand_hour > :start AND demand_hour <= :end""",
                  shop=shop, sku=sku, start=end-timedelta(hours=6), end=end)).scalar_one()
                if value:
                    baseline.append(int(value))
        await clients.redis.set(f"fc:vel:{sku}:{hour:%Y%m%d%H}", int(recent), ex=172800)
        if is_spike(int(recent), baseline):
            alert_id = str(uuid5(NAMESPACE_URL, f"forecast:spike:{shop}:{sku}:{hour.isoformat()}"))
            async with clients.sessions.begin() as db:
                await add_outbox(db, alert_id, sku, {"shop_id": shop, "sku_id": sku,
                  "risk_level": "DEMAND_SPIKE", "recent_qty": int(recent)}, now)

async def run():
    settings = get_settings()
    clients = Clients(settings)
    clock = ClockProvider(settings)
    consumer = AIOKafkaConsumer(*TOPICS, bootstrap_servers=settings.kafka_brokers,
       group_id="inventory-forecast-v1", enable_auto_commit=False, auto_offset_reset="earliest")
    producer = AIOKafkaProducer(bootstrap_servers=settings.kafka_brokers)
    await producer.start()
    await consumer.start()
    try:
        async for msg in consumer:
            error = None
            for attempt in range(3):
                try:
                    event = parse_event(msg.value, msg.headers, msg.key)
                    async with clients.sessions.begin() as db:
                        touched = await apply_event(db, event, msg.topic)
                    # Cache is derived; durable hourly counts remain authoritative.
                    try:
                        await refresh_velocity(clients, touched, clock.now().replace(tzinfo=None))
                    except Exception:
                        log.exception("Velocity cache refresh failed")
                    error = None
                    break
                except Exception as exc:
                    error = exc
                    await asyncio.sleep(0.2 * 2**attempt)
            if error:
                await producer.send_and_wait(DLQ, json.dumps({"topic": msg.topic,
                  "partition": msg.partition, "offset": msg.offset, "error": str(error),
                  "value": (msg.value or b"").decode(errors="replace")}).encode())
            await consumer.commit()
    finally:
        await consumer.stop()
        await producer.stop()
        await clients.close()

if __name__ == "__main__":
    asyncio.run(run())

