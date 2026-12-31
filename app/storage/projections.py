import json
from sqlalchemy import text
from app.workers.events import Event, InvalidEvent, required, nonnegative

async def execute(db, sql, **params):
    return await db.execute(text(sql), params)

async def add_outbox(db, event_id, sku, payload, now):
    await execute(db, """INSERT IGNORE INTO outbox_events
      (event_id,aggregate_id,event_type,payload_json,created_at)
      VALUES (:id,:sku,'inventory.forecast.alert_raised',:payload,:now)""",
      id=event_id, sku=sku, payload=json.dumps(payload), now=now)

async def apply_event(db, event: Event, topic: str):
    """Run inside a single transaction. Return affected hourly counters for cache refresh."""
    inserted = await execute(db, """INSERT IGNORE INTO processed_events
        (event_id,source_topic,processed_at) VALUES (:id,:topic,:now)""",
        id=event.id, topic=topic, now=event.occurred_at)
    if not inserted.rowcount:
        return []
    p = event.payload
    touched = []
    if topic == "product.events.v1" and event.type in {"product.created", "product.published", "product.skus_updated", "sku.created", "sku.updated"}:
        shop = required(p.get("shop_id"), "shop_id")
        category = p.get("primary_category_id") or p.get("category_id")
        skus = p.get("skus") or p.get("sku_ids") or ([p] if p.get("sku_id") else [])
        for item in skus:
            sku = required(item if isinstance(item, str) else item.get("sku_id"), "sku_id")
            name = item.get("name") if isinstance(item, dict) else None
            await execute(db, """INSERT INTO sku_replenishment_configs
              (sku_id,shop_id,category_id,sku_name) VALUES (:sku,:shop,:cat,:name)
              ON DUPLICATE KEY UPDATE category_id=COALESCE(VALUES(category_id),category_id),
              sku_name=COALESCE(VALUES(sku_name),sku_name)""", sku=sku, shop=shop, cat=category, name=name)
    elif topic == "inventory.events.v1" and event.type == "inventory.stock_snapshot.updated":
        sku = required(p.get("sku_id"), "sku_id")
        qty = nonnegative(p.get("available_qty"), "available_qty")
        version = p.get("source_version")
        if version is not None:
            version = nonnegative(version, "source_version")
        row = (await execute(db, "SELECT * FROM sku_replenishment_configs WHERE sku_id=:sku FOR UPDATE", sku=sku)).mappings().first()
        if not row:
            raise InvalidEvent("SKU metadata not yet available")
        if (version is not None and row["source_version"] is not None and version <= row["source_version"]) or (
            row["stock_as_of"] and event.occurred_at < row["stock_as_of"]):
            return []
        await execute(db, """UPDATE sku_replenishment_configs SET current_available=:qty,
          source_version=:version,stock_as_of=:stamp WHERE sku_id=:sku""",
          qty=qty, version=version, stamp=event.occurred_at, sku=sku)
        await execute(db, """INSERT IGNORE INTO stock_observations (sku_id,observed_at,available_qty)
          VALUES (:sku,:stamp,:qty)""", sku=sku,stamp=event.occurred_at,qty=qty)
        # Re-evaluate the last computed forecast after every stock update.
        from app.storage.replenishment import refresh_from_forecast
        await refresh_from_forecast(db, sku, event.occurred_at)
    elif topic == "order.events.v1" and event.type in {"order.created", "order.confirmed"}:
        order = required(p.get("order_id"), "order_id")
        shop = required(p.get("shop_id"), "shop_id")
        items = p.get("items")
        if event.type == "order.confirmed" and not items:
            return []
        if not isinstance(items, list) or not items:
            raise InvalidEvent("order items required for demand")
        hour = event.occurred_at.replace(minute=0, second=0, microsecond=0)
        quantities = {}
        for item in items:
            sku = required(item.get("sku_id"), "sku_id")
            qty = nonnegative(item.get("quantity", item.get("qty")), "quantity")
            quantities[sku] = quantities.get(sku, 0) + qty
        for sku, qty in quantities.items():
            inserted = await execute(db, """INSERT IGNORE INTO order_demand_items
              (order_id,sku_id,shop_id,demand_at,qty) VALUES (:order,:sku,:shop,:at,:qty)""",
              order=order, sku=sku, shop=shop, at=event.occurred_at, qty=qty)
            if inserted.rowcount:
                await execute(db, """INSERT INTO sku_hourly_demand (shop_id,sku_id,demand_hour,qty)
                  VALUES (:shop,:sku,:hour,:qty) ON DUPLICATE KEY UPDATE qty=qty+VALUES(qty)""",
                  shop=shop, sku=sku, hour=hour, qty=qty)
                touched.append((shop, sku, hour))
    return touched

