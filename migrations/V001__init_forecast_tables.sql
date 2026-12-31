CREATE TABLE sku_replenishment_configs (
  sku_id VARCHAR(64) PRIMARY KEY,
  shop_id VARCHAR(64) NOT NULL,
  category_id VARCHAR(64) NULL,
  sku_name VARCHAR(255) NULL,
  current_available INT UNSIGNED NOT NULL DEFAULT 0,
  lead_time_days TINYINT UNSIGNED NOT NULL DEFAULT 5,
  review_period_days TINYINT UNSIGNED NOT NULL DEFAULT 7,
  moq INT UNSIGNED NOT NULL DEFAULT 1,
  on_order_qty INT UNSIGNED NOT NULL DEFAULT 0,
  planned_promo_dates_json JSON NULL,
  planned_discount_pct DECIMAL(5,2) NOT NULL DEFAULT 0.00,
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  KEY idx_cfg_shop (shop_id),
  KEY idx_cfg_shop_cat (shop_id, category_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE demand_forecasts (
  forecast_id CHAR(36) PRIMARY KEY,
  sku_id VARCHAR(64) NOT NULL,
  shop_id VARCHAR(64) NOT NULL,
  forecast_date DATE NOT NULL,
  horizon_day TINYINT UNSIGNED NOT NULL,
  pred_p50 INT UNSIGNED NOT NULL,
  pred_p90 INT UNSIGNED NOT NULL,
  model_used VARCHAR(32) NOT NULL,
  model_version VARCHAR(50) NOT NULL,
  generated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  UNIQUE KEY uq_sku_forecast_date (sku_id, forecast_date),
  KEY idx_df_shop_date (shop_id, forecast_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE replenishment_alerts (
  alert_id CHAR(36) PRIMARY KEY,
  sku_id VARCHAR(64) NOT NULL,
  shop_id VARCHAR(64) NOT NULL,
  risk_level VARCHAR(32) NOT NULL,
  current_available INT UNSIGNED NOT NULL,
  days_of_supply DECIMAL(6,1) NOT NULL,
  safety_stock INT UNSIGNED NOT NULL,
  reorder_point INT UNSIGNED NOT NULL,
  suggested_order_qty INT UNSIGNED NOT NULL,
  reason_text VARCHAR(500) NOT NULL,
  status VARCHAR(24) NOT NULL DEFAULT 'OPEN',
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  KEY idx_alert_shop_risk_status (shop_id, risk_level, status),
  KEY idx_alert_sku_status (sku_id, status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE forecast_model_registry (
  model_id CHAR(36) PRIMARY KEY,
  model_name VARCHAR(100) NOT NULL,
  version VARCHAR(50) NOT NULL,
  quantile_type VARCHAR(16) NOT NULL,
  artifact_uri VARCHAR(512) NOT NULL,
  wape_val DECIMAL(6,4) NOT NULL,
  coverage_p90_val DECIMAL(6,4) NULL,
  status VARCHAR(24) NOT NULL DEFAULT 'STAGING',
  trained_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  UNIQUE KEY uq_fmr_name_ver_q (model_name, version, quantile_type),
  KEY idx_fmr_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE forecast_accuracy_daily (
  eval_date DATE NOT NULL,
  shop_id VARCHAR(64) NOT NULL,
  model_version VARCHAR(50) NOT NULL,
  total_actual_qty INT UNSIGNED NOT NULL DEFAULT 0,
  total_pred_p50 INT UNSIGNED NOT NULL DEFAULT 0,
  wape DECIMAL(6,4) NOT NULL DEFAULT 0.0000,
  mae DECIMAL(8,2) NOT NULL DEFAULT 0.00,
  coverage_p90_rate DECIMAL(6,4) NOT NULL DEFAULT 0.0000,
  PRIMARY KEY (eval_date, shop_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE outbox_events (
  event_id CHAR(36) PRIMARY KEY,
  aggregate_id VARCHAR(64) NOT NULL,
  event_type VARCHAR(64) NOT NULL,
  payload_json JSON NOT NULL,
  status VARCHAR(24) NOT NULL DEFAULT 'PENDING',
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  published_at DATETIME(3) NULL,
  KEY idx_fc_outbox_status (status, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
