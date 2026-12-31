import math
from dataclasses import dataclass

@dataclass(frozen=True)
class Metrics:
    safety_stock: int
    reorder_point: int
    days_of_supply: float
    suggested_order_qty: int
    risk_level: str
    reason_text: str

def optimize(forecasts: list[dict], available: int, on_order: int, lead: int,
             review: int, moq: int, overstock_threshold: float = 60) -> Metrics:
    if lead < 1 or review < 1 or moq < 1 or min(available, on_order) < 0:
        raise ValueError("Invalid replenishment configuration")
    if len(forecasts) < lead + review:
        raise ValueError("Forecast must cover lead time plus review period")
    d50 = sum(r["pred_p50"] for r in forecasts[:lead])
    d90 = sum(r["pred_p90"] for r in forecasts[:lead])
    cycle = sum(r["pred_p90"] for r in forecasts[:lead+review])
    safety = max(0, d90-d50)
    raw = max(0, cycle-available-on_order)
    qty = math.ceil(raw/moq)*moq if raw else 0
    # Convert expected daily demand to days of supply.
    rate = sum(r["pred_p50"] for r in forecasts[:lead+review])/(lead+review)
    dos = min(99999.9, available/rate) if rate > 0 else (99999.9 if available else 0.0)
    if dos < lead:
        risk = "STOCKOUT_CRITICAL"
    elif available+on_order <= d90:
        risk = "REORDER_SOON"
    elif dos > overstock_threshold:
        risk = "OVERSTOCK_SLOW_MOVING"
    else:
        risk = "HEALTHY"
    reason = (f"Tồn khả dụng {available}, đang về {on_order}; nhu cầu P90 trong {lead} ngày "
              f"là {d90}, điểm đặt hàng {d90}. Đề xuất nhập {qty} sản phẩm.")
    return Metrics(safety, d90, round(dos,1), qty, risk, reason)

