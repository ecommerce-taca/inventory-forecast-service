import importlib.util
from pathlib import Path
import pytest

spec = importlib.util.spec_from_file_location("forecast_routes", Path(__file__).resolve().parents[1] / "deploy/kong/add_forecast_routes.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

def test_gateway_merge_requires_secure_plugins_and_keeps_paths():
    with pytest.raises(ValueError):
        module.merge({}, "http://forecast:8089")
    base = {"plugins": [{"name": n, "config": {}} for n in
                        ("taca-request-guard", "taca-jwt", "taca-rbac")]}
    result = module.merge(base, "http://forecast:8089")
    assert "services" not in base
    assert [s["retries"] for s in result["services"]] == [1, 0]
    for service in result["services"]:
        for route in service["routes"]:
            assert not route["strip_path"]
            assert all("/dev/" not in p for p in route["paths"])
            assert route["plugins"][1]["config"]["required_roles"]
