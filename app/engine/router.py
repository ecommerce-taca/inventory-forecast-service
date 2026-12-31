from datetime import date, timedelta
from statistics import median
from app.engine.features import correct_stockouts, feature_vector

def route(history: list[dict], model_available: bool = True) -> str:
    if len(history) < 14:
        return "CATEGORY_BASELINE"
    active = sum(row["sold_qty"] > 0 for row in history) / len(history)
    if len(history) >= 28 and active >= 0.30 and model_available:
        return "LIGHTGBM_QUANTILE"
    return "CROSTON_SBA"

def croston_sba(values: list[float], alpha: float = 0.1) -> float:
    positives = [(i, v) for i,v in enumerate(values) if v > 0]
    if not positives:
        return 0.0
    previous, size = positives[0]
    interval = float(previous + 1)
    for index, value in positives[1:]:
        size += alpha * (value - size)
        interval += alpha * ((index-previous) - interval)
        previous = index
    return max(0, (1-alpha/2) * size / max(interval, 1))

def forecast(history: list[dict], start: date, horizon: int, category_baseline: float,
             discount_dates: set[date], discount: float, model=None) -> tuple[str,list[dict]]:
    method = route(history, model is not None)
    values = correct_stockouts(history)
    ratios = [float(r.get("in_stock_ratio", 1)) for r in history]
    result = []
    for i in range(horizon):
        day = start + timedelta(days=i)
        if method == "LIGHTGBM_QUANTILE":
            features = feature_vector(values, ratios, day, discount if day in discount_dates else 0, category_baseline)
            try:
                p50, p90 = model.predict(features)
            except Exception:
                method = "CROSTON_SBA"
                p50 = croston_sba(correct_stockouts(history))
                p90 = p50 * 1.5
        elif method == "CROSTON_SBA":
            p50 = croston_sba(correct_stockouts(history))
            p90 = p50 * 1.5
        else:
            weight = min(len(history)/14, 1)
            observed = sum(values)/len(values) if values else category_baseline
            p50 = max(0, category_baseline*(1-weight) + observed*weight)
            p90 = p50 * 1.5
        p50, p90 = max(0, round(float(p50))), max(0, round(float(p90)))
        p90 = max(p50, p90)
        result.append({"date": day, "pred_p50": p50, "pred_p90": p90})
        values.append(p50)
        ratios.append(1)
    return method, result

