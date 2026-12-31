import asyncio
import logging
from datetime import timedelta
from io import BytesIO
from uuid import uuid4
import boto3
import numpy as np
import lightgbm as lgb
from app.config import get_settings
from app.clock import ClockProvider
from app.storage.clients import Clients
from app.storage.projections import execute
from app.engine.features import feature_vector, correct_stockouts
from app.workers.daily_forecast_job import accuracy

log=logging.getLogger(__name__)

def training_rows(rows):
    grouped={}
    for row in rows:
        grouped.setdefault((row["shop_id"],row["sku_id"]),[]).append(row)
    X,y,dates=[],[],[]
    for series in grouped.values():
        series.sort(key=lambda r:r["demand_date"])
        for i in range(28,len(series)):
            prefix=series[:i]
            vals=correct_stockouts(prefix)
            ratios=[float(r["in_stock_ratio"]) for r in prefix]
            row=series[i]
            # Historical discount and category baseline are derived only from earlier observations.
            cat=sum(vals)/len(vals)
            X.append(feature_vector(vals,ratios,row["demand_date"],float(row.get("discount_pct",0)),cat))
            y.append(float(row["sold_qty"]))
            dates.append(row["demand_date"])
    return np.asarray(X,dtype=np.float32),np.asarray(y),np.asarray(dates)

def train_walk_forward(rows):
    X,y,dates=training_rows(rows)
    unique=sorted(set(dates))
    if len(unique)<28 or len(y)<100:
        raise ValueError("Insufficient training history")
    scores=[]
    for cutoff in (unique[-21],unique[-14],unique[-7]):
        train=dates<cutoff
        valid=(dates>=cutoff)
        next_dates=[d for d in unique if d>cutoff]
        if next_dates and cutoff!=unique[-7]:
            end=unique[unique.index(cutoff)+7]
            valid &= dates<end
        if not train.any() or not valid.any():
            continue
        models=[]
        for q in (0.5,0.9):
            m=lgb.LGBMRegressor(objective="quantile",alpha=q,n_estimators=120,
                num_leaves=15,verbosity=-1,n_jobs=2,random_state=42)
            m.fit(X[train],y[train])
            models.append(m.predict(X[valid]))
        scores.append(accuracy(y[valid],models[0],np.maximum(models[0],models[1])))
    if not scores:
        raise ValueError("No valid walk-forward folds")
    final=[]
    for q in (0.5,0.9):
        m=lgb.LGBMRegressor(objective="quantile",alpha=q,n_estimators=120,
           num_leaves=15,verbosity=-1,n_jobs=2,random_state=42)
        m.fit(X,y)
        final.append(m)
    return final, tuple(float(v) for v in np.mean(scores,axis=0))

def export_and_upload(models,settings,version):
    import onnxmltools
    from onnxmltools.convert.common.data_types import FloatTensorType
    client=boto3.client("s3",endpoint_url=settings.s3_endpoint_url,
      aws_access_key_id=settings.aws_access_key_id,aws_secret_access_key=settings.aws_secret_access_key)
    uris=[]
    for q,model in zip(("P50","P90"),models):
        onnx=onnxmltools.convert_lightgbm(model,initial_types=[("features",FloatTensorType([None,14]))],
                                         target_opset=15)
        key=f"models/{version}/{q}.onnx"
        client.put_object(Bucket=settings.s3_bucket,Key=key,Body=onnx.SerializeToString())
        uris.append(f"s3://{settings.s3_bucket}/{key}")
    return uris

def passes_gate(wape,coverage,previous):
    if previous is None:
        return True
    return wape<=previous[0] and abs(coverage-0.9)<=abs(previous[1]-0.9)+1e-9

async def train_once(clients, settings, clock):
    async with clients.sessions() as db:
        rows=(await execute(db, """SELECT d.*,0 AS discount_pct FROM daily_sku_demand d
          ORDER BY demand_date""")).mappings().all()
    models,(wape,mae,coverage)=await asyncio.to_thread(train_walk_forward,[dict(r) for r in rows])
    version=str(uuid4())
    uris=await asyncio.to_thread(export_and_upload,models,settings,version)
    async with clients.sessions.begin() as db:
        previous=(await execute(db, """SELECT wape_val,coverage_p90_val FROM forecast_model_registry
          WHERE status='ACTIVE' AND quantile_type='P90' ORDER BY trained_at DESC LIMIT 1 FOR UPDATE""")).first()
        promote=passes_gate(wape,coverage,tuple(map(float,previous)) if previous else None)
        if promote:
            await execute(db,"UPDATE forecast_model_registry SET status='RETIRED' WHERE status='ACTIVE'")
        for q,uri in zip(("P50","P90"),uris):
            await execute(db, """INSERT INTO forecast_model_registry
              (model_id,model_name,version,quantile_type,artifact_uri,wape_val,coverage_p90_val,status,trained_at)
              VALUES (:id,'lightgbm',:version,:q,:uri,:wape,:coverage,:status,:now)""",
              id=str(uuid4()),version=version,q=q,uri=uri,wape=wape,coverage=coverage,
              status="ACTIVE" if promote else "STAGING",now=clock.now().replace(tzinfo=None))
    return version,promote

async def run():
    settings=get_settings()
    clients=Clients(settings)
    clock=ClockProvider(settings)
    try:
        while True:
            async with clients.sessions() as db:
                rows=(await execute(db, """SELECT wape FROM forecast_accuracy_daily
                  ORDER BY eval_date DESC LIMIT 3""")).scalars().all()
                last=(await execute(db,"SELECT MAX(trained_at) FROM forecast_model_registry")).scalar_one()
            now=clock.now().replace(tzinfo=None)
            drift=len(rows)==3 and all(float(w)>settings.wape_drift_threshold for w in rows)
            if last is None or now-last>=timedelta(days=7) or (drift and now-last>=timedelta(days=1)):
                try:
                    await train_once(clients,settings,clock)
                except Exception:
                    log.exception("Training failed; keeping active model")
            await asyncio.sleep(3600)
    finally:
        await clients.close()

if __name__ == "__main__":
    asyncio.run(run())

