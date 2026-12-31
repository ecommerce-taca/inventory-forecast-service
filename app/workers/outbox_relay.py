import asyncio
import json
from uuid import uuid4
from aiokafka import AIOKafkaProducer
from app.config import get_settings
from app.clock import ClockProvider
from app.storage.clients import Clients
from app.storage.projections import execute

async def relay_once(clients, producer, clock):
    # Lock rows until broker acknowledgement. A crash can redeliver the same event_id.
    async with clients.sessions.begin() as db:
        rows = (await execute(db, """SELECT * FROM outbox_events WHERE status='PENDING'
          ORDER BY created_at LIMIT 100 FOR UPDATE SKIP LOCKED""")).mappings().all()
        for row in rows:
            now = clock.now().replace(tzinfo=None)
            payload = row["payload_json"]
            if isinstance(payload, str):
                payload = json.loads(payload)
            envelope = {"event_id": row["event_id"], "schema_version": 1,
              "event_type": row["event_type"], "aggregate_id": row["aggregate_id"],
              "occurred_at": row["created_at"].isoformat() + "Z", "payload": payload}
            await producer.send_and_wait("inventory.forecast.events.v1",
                json.dumps(envelope).encode(), key=row["aggregate_id"].encode(),
                headers=[("event_id", row["event_id"].encode()), ("event_type", row["event_type"].encode())])
            await execute(db, "UPDATE outbox_events SET status='PUBLISHED',published_at=:now WHERE event_id=:id",
                          now=now, id=row["event_id"])

async def run():
    settings = get_settings()
    clients = Clients(settings)
    producer = AIOKafkaProducer(bootstrap_servers=settings.kafka_brokers)
    await producer.start()
    try:
        while True:
            await relay_once(clients, producer, ClockProvider(settings))
            await asyncio.sleep(1)
    finally:
        await producer.stop()
        await clients.close()

if __name__ == "__main__":
    asyncio.run(run())

