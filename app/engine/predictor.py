import asyncio
import numpy as np
import onnxruntime as ort
import boto3
from app.storage.projections import execute

class OnnxPair:
    def __init__(self, p50: bytes, p90: bytes):
        self.sessions = [ort.InferenceSession(data, providers=["CPUExecutionProvider"]) for data in (p50,p90)]
    def predict(self, features):
        x = np.asarray([features], dtype=np.float32)
        return tuple(float(s.run(None,{s.get_inputs()[0].name:x})[0].ravel()[0]) for s in self.sessions)

class ModelLoader:
    def __init__(self, settings):
        self.settings = settings
        self.key = None
        self.pair = None
        self.lock = asyncio.Lock()
    def download(self, uri):
        if not uri.startswith("s3://"):
            raise ValueError("Expected s3 URI")
        bucket, key = uri[5:].split("/",1)
        client = boto3.client("s3", endpoint_url=self.settings.s3_endpoint_url,
          aws_access_key_id=self.settings.aws_access_key_id,
          aws_secret_access_key=self.settings.aws_secret_access_key)
        return client.get_object(Bucket=bucket, Key=key)["Body"].read()
    async def active(self, db):
        rows = (await execute(db, """SELECT version,quantile_type,artifact_uri FROM forecast_model_registry
          WHERE status='ACTIVE' ORDER BY trained_at DESC""")).mappings().all()
        if not rows:
            return None, None
        version = rows[0]["version"]
        files = {r["quantile_type"]:r["artifact_uri"] for r in rows if r["version"]==version}
        if not {"P50","P90"} <= files.keys():
            return None, None
        key = (version,files["P50"],files["P90"])
        async with self.lock:
            if self.key != key:
                try:
                    data = await asyncio.gather(*(asyncio.to_thread(self.download, files[q]) for q in ("P50","P90")))
                    self.pair = await asyncio.to_thread(OnnxPair, *data)
                    self.key = key
                except Exception:
                    return None, None
            return self.pair, version

