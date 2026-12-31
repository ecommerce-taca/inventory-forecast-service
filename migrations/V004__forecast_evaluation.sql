CREATE TABLE forecast_snapshots (
  sku_id VARCHAR(64) NOT NULL, shop_id VARCHAR(64) NOT NULL,
  forecast_date DATE NOT NULL, generated_at DATETIME(3) NOT NULL,
  pred_p50 INT UNSIGNED NOT NULL, pred_p90 INT UNSIGNED NOT NULL,
  model_version VARCHAR(50) NOT NULL,
  PRIMARY KEY (sku_id,forecast_date,generated_at),
  KEY idx_snapshot_eval (forecast_date,shop_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE stock_observations (
  sku_id VARCHAR(64) NOT NULL, observed_at DATETIME(3) NOT NULL,
  available_qty INT UNSIGNED NOT NULL,
  PRIMARY KEY (sku_id,observed_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

