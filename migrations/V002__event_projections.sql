ALTER TABLE sku_replenishment_configs
  ADD COLUMN source_version BIGINT NULL,
  ADD COLUMN stock_as_of DATETIME(3) NULL;
CREATE TABLE processed_events (
  event_id VARCHAR(128) PRIMARY KEY,
  source_topic VARCHAR(128) NOT NULL,
  processed_at DATETIME(3) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE order_demand_items (
  order_id VARCHAR(64) NOT NULL,
  sku_id VARCHAR(64) NOT NULL,
  shop_id VARCHAR(64) NOT NULL,
  demand_at DATETIME(3) NOT NULL,
  qty INT UNSIGNED NOT NULL,
  PRIMARY KEY (order_id, sku_id),
  KEY idx_demand_time (shop_id, sku_id, demand_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE sku_hourly_demand (
  shop_id VARCHAR(64) NOT NULL,
  sku_id VARCHAR(64) NOT NULL,
  demand_hour DATETIME NOT NULL,
  qty INT UNSIGNED NOT NULL,
  PRIMARY KEY (shop_id, sku_id, demand_hour)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

