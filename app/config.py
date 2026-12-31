from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    port: int = 8089
    mysql_dsn: str = "mysql+aiomysql://forecast:forecast@localhost:3306/forecastdb"
    redis_url: str = "redis://localhost:6379/1"
    kafka_brokers: str = "localhost:9092"
    s3_endpoint_url: str = "http://localhost:9000"
    s3_bucket: str = "taca-forecast"
    aws_access_key_id: str = "minio"
    aws_secret_access_key: str = "minio-password"
    overstock_dos_threshold: float = 60
    wape_drift_threshold: float = 0.25
    enable_dev_simulator: bool = False
    environment: str = "development"
    simulated_clock_iso: str = ""
    def simulator_enabled(self) -> bool:
        return self.enable_dev_simulator and self.environment.lower() in {"development", "dev", "test", "local"}

@lru_cache
def get_settings() -> Settings:
    return Settings()

