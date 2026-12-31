from datetime import date
from app.engine.features import FEATURES, feature_vector, correct_stockouts
from app.engine.router import route, forecast, croston_sba
from app.engine.optimizer import optimize

def test_reference_replenishment():
    rows = [{"pred_p50":10,"pred_p90": 14 if i<5 else 12} for i in range(12)]
    rows[0]["pred_p90"] = 12
    rows[1]["pred_p90"] = 14
    rows[2]["pred_p90"] = 14
    rows[3]["pred_p90"] = 14
    rows[4]["pred_p90"] = 14
    rows[5]["pred_p90"] = 12
    rows[6]["pred_p90"] = 12
    rows[7]["pred_p90"] = 12
    rows[8]["pred_p90"] = 12
    rows[9]["pred_p90"] = 12
    rows[10]["pred_p90"] = 12
    rows[11]["pred_p90"] = 12
    m = optimize(rows,65,0,5,7,10)
    assert (m.safety_stock,m.reorder_point,m.suggested_order_qty,m.risk_level) == (18,68,90,"REORDER_SOON")

def test_routes_and_features():
    h = [{"sold_qty": 2, "in_stock_ratio":1}]*30
    assert route(h, True) == "LIGHTGBM_QUANTILE"
    assert route(h[:14], True) == "CROSTON_SBA"
    assert route(h[:5], True) == "CATEGORY_BASELINE"
    assert len(feature_vector([1]*30,[1]*30,date(2026,1,1))) == len(FEATURES) == 14
    assert correct_stockouts([{"sold_qty":4},{"sold_qty":0,"in_stock_ratio":0}]) == [4,4]
    assert croston_sba([0,0]) == 0
    method, rows = forecast(h, date(2026,1,1), 30, 2, set(), 0)
    assert method == "CROSTON_SBA" and len(rows)==30


