from statistics import median

def is_spike(recent_qty: int, comparable_six_hour_totals: list[int], multiplier: float = 2.0) -> bool:
    """Compare a six-hour window against historical matching windows."""
    if len(comparable_six_hour_totals) < 3:
        return False
    baseline = median(comparable_six_hour_totals)
    return recent_qty > max(1, baseline) * multiplier

