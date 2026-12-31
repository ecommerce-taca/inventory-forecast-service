from datetime import date, timedelta
from statistics import mean, pstdev

FEATURES = ("lag_1d", "lag_7d", "lag_14d", "lag_28d", "rolling_mean_7d",
 "rolling_mean_28d", "rolling_std_7d", "trend_ratio_7_28", "day_of_week",
 "is_weekend", "is_payday_or_double_day", "discount_pct_planned",
 "category_avg_daily_demand", "in_stock_ratio_7d")

def correct_stockouts(history: list[dict]) -> list[float]:
    result = []
    for i, row in enumerate(history):
        if row.get("in_stock_ratio", 1) < 0.5:
            neighbors = [float(r["sold_qty"]) for r in history[max(0,i-7):i+8]
                         if r.get("in_stock_ratio", 1) >= 0.5]
            result.append(mean(neighbors) if neighbors else float(row["sold_qty"]))
        else:
            result.append(float(row["sold_qty"]))
    return result

def feature_vector(history: list[float], stock_ratios: list[float], day: date,
                   discount: float = 0, category_avg: float = 0) -> list[float]:
    def lag(n):
        return history[-n] if len(history) >= n else (mean(history) if history else 0)
    last7, last28 = history[-7:], history[-28:]
    m7, m28 = (mean(last7) if last7 else 0), (mean(last28) if last28 else 0)
    return [lag(1), lag(7), lag(14), lag(28), m7, m28,
            pstdev(last7) if len(last7)>1 else 0, m7/max(m28, 1e-6),
            day.weekday(), int(day.weekday() >= 5),
            int(day.day in {1, 15, 25, 30} or day.day == day.month),
            discount, category_avg, mean(stock_ratios[-7:]) if stock_ratios else 1]

