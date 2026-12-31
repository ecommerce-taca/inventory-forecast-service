import random
from datetime import date, timedelta
from app.engine.router import forecast
from app.engine.optimizer import optimize
from app.workers.daily_forecast_job import accuracy

class TrainedPair:
    def __init__(self, models):
        self.models=models
    def predict(self, features):
        import numpy as np
        x=np.asarray([features],dtype=np.float32)
        return tuple(float(m.predict(x)[0]) for m in self.models)

def simulate(days=90, skus=30, start=date(2026,1,1), retrain=True):
    if not 1<=days<=90 or not 1<=skus<=30:
        raise ValueError("Simulation limits exceeded")
    rng=random.Random(42)
    histories=[[] for _ in range(skus)]
    inventory=[100 for _ in range(skus)]
    arrivals=[{} for _ in range(skus)]
    for i in range(60):
        day=start-timedelta(days=60-i)
        for sku in range(skus):
            qty=max(0,round((3+sku%8)*(1.3 if day.weekday()>=5 else 1)+rng.gauss(0,1.5)))
            histories[sku].append({"demand_date":day,"sold_qty":qty,"in_stock_ratio":1.0,
                "shop_id":"simulation","sku_id":str(sku),"discount_pct":0})
    model=None
    actual,p50,p90=[],[],[]
    checkpoints=[]
    retrains=stockouts=early_alerts=0
    for i in range(days):
        day=start+timedelta(days=i)
        if retrain and i%7==0 and skus>=2:
            from app.workers.trainer_worker import train_walk_forward
            try:
                models,_=train_walk_forward([r for h in histories for r in h])
                model=TrainedPair(models)
                retrains+=1
            except ValueError:
                pass
        for sku in range(skus):
            inventory[sku]+=arrivals[sku].pop(i,0)
            h=[{"sold_qty":r["sold_qty"],"in_stock_ratio":r["in_stock_ratio"]} for r in histories[sku]]
            baseline=sum(r["sold_qty"] for r in h)/len(h)
            _,pred=forecast(h,day,12,baseline,set(),0,model)
            m=optimize(pred,inventory[sku],sum(arrivals[sku].values()),5,7,10)
            if m.risk_level in {"REORDER_SOON","STOCKOUT_CRITICAL"}:
                early_alerts+=int(inventory[sku]>0)
                if m.suggested_order_qty:
                    arrivals[sku][i+5]=arrivals[sku].get(i+5,0)+m.suggested_order_qty
            demand=max(0,round((3+sku%8)*(1.3 if day.weekday()>=5 else 1)+rng.gauss(0,1.5)))
            sold=min(inventory[sku],demand)
            stockouts+=int(sold<demand)
            inventory[sku]-=sold
            histories[sku].append({"demand_date":day,"sold_qty":sold,"in_stock_ratio":1 if sold==demand else sold/max(demand,1),
                "shop_id":"simulation","sku_id":str(sku),"discount_pct":0})
            actual.append(sold); p50.append(pred[0]["pred_p50"]); p90.append(pred[0]["pred_p90"])
        if (i+1)%7==0 or i==days-1:
            wape,mae,coverage=accuracy(actual,p50,p90)
            checkpoints.append({"day":i+1,"wape":wape,"mae":mae,"p90_coverage":coverage})
    return {"days":days,"skus":skus,"retrain_cycles":retrains,"stockout_days":stockouts,
            "early_alerts":early_alerts,"checkpoints":checkpoints}

