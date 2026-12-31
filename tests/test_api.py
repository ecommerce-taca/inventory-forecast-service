from fastapi.testclient import TestClient
from app.main import app

def test_gateway_identity_and_horizon():
    with TestClient(app) as client:
        response=client.get("/api/v1/inventory-forecast/dashboard")
        assert response.status_code==401
        assert response.json()["error"]["code"]=="FORECAST_UNAUTHENTICATED"
        response=client.get("/api/v1/inventory-forecast/skus/test?horizon=3",
            headers={"X-User-Shop-Scope":"shop-a","X-User-Roles":"SELLER"})
        assert response.status_code==400
        assert response.json()["error"]["code"]=="FORECAST_INVALID_HORIZON"
        assert client.get("/health/live").status_code==200
        assert client.get("/api/v1/admin/inventory-forecast/models",
            headers={"X-User-Roles":"SELLER"}).status_code==403
