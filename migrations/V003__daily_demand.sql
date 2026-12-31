CREATE TABLE daily_sku_demand (
  shop_id VARCHAR(64) NOT NULL,
  sku_id VARCHAR(64) NOT NULL,
  demand_date DATE NOT NULL,
  sold_qty INT UNSIGNED NOT NULL,
  in_stock_ratio DECIMAL(5,4) NOT NULL DEFAULT 1,
  PRIMARY KEY (shop_id,sku_id,demand_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

