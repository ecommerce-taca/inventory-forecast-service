import asyncio
from datetime import timedelta
from app.config import get_settings
from app.clock import ClockProvider
from app.storage.clients import Clients
from app.storage.projections import execute

async def seed():
    settings=get_settings()
    if not settings.simulator_enabled():
        raise RuntimeError("Enable the development simulator before seeding")
    clients=Clients(settings)
    today=ClockProvider(settings).now().date()
    try:
        async with clients.sessions.begin() as db:
            for i in range(30):
                sku=f"demo-forecast-{i:02d}"
                await execute(db, """INSERT IGNORE INTO sku_replenishment_configs
                  (sku_id,shop_id,category_id,sku_name,current_available,lead_time_days,review_period_days,moq)
                  VALUES (:sku,'demo-shop','demo-category',:sku,65,5,7,10)""",sku=sku)
                for n in range(60):
                    day=today-timedelta(days=60-n)
                    await execute(db, """INSERT IGNORE INTO sku_hourly_demand
                      (shop_id,sku_id,demand_hour,qty) VALUES ('demo-shop',:sku,:day,:qty)""",
                      sku=sku,day=day,qty=3+i%8+int(day.weekday()>=5))
    finally:
        await clients.close()

if __name__ == "__main__":
    asyncio.run(seed())

