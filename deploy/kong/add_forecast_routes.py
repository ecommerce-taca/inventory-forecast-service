"""Merge forecast routes into a Kong declarative JSON export.

Requires an existing secure gateway configuration with taca-request-guard,
taca-jwt and taca-rbac plugin configurations. Never deploy the output without
validating the custom plugin schemas in the target Kong version.
"""
import argparse
import copy
import json
from pathlib import Path

def merge(config, upstream):
    result = copy.deepcopy(config)
    services = result.setdefault("services", [])
    plugins = list(result.get("plugins", []))
    for service in services:
        plugins.extend(service.get("plugins", []))
        for route in service.get("routes", []):
            plugins.extend(route.get("plugins", []))
    def template(name):
        candidates = [p for p in plugins if p.get("name") == name and p.get("enabled", True)]
        if not candidates:
            raise ValueError(f"Missing enabled {name} configuration in gateway export")
        return copy.deepcopy(candidates[0])
    template("taca-request-guard")
    if not any(p.get("name") == "taca-request-guard" and p.get("enabled", True)
               for p in result.get("plugins", [])):
        raise ValueError("taca-request-guard must be enabled globally")
    jwt, rbac = template("taca-jwt"), template("taca-rbac")
    def scoped(plugin, roles=None):
        p = {"name":plugin["name"], "enabled":True, "config":copy.deepcopy(plugin.get("config", {}))}
        if roles is not None:
            p["config"]["required_roles"] = roles
            p["config"]["required_any_permission"] = []
        return p
    if any(s.get("name", "").startswith("svc-inventory-forecast-") for s in services):
        raise ValueError("Forecast services already present")
    for mode, methods, retries in (("read", ["GET","HEAD"], 1), ("write", ["POST","PUT"], 0)):
        routes = []
        for name, path, roles in (
            ("seller", "/api/v1/inventory-forecast", ["SELLER","SELLER_STAFF"]),
            ("admin", "/api/v1/admin/inventory-forecast", ["ADMIN","SUPER_ADMIN"]),
        ):
            routes.append({"name":f"rt-inventory-forecast-{name}-{mode}",
              "paths":[path], "methods":methods, "strip_path":False,
              "plugins":[scoped(jwt), scoped(rbac,roles)]})
        services.append({"name":f"svc-inventory-forecast-{mode}", "url":upstream,
          "retries":retries, "connect_timeout":5000, "read_timeout":10000,
          "write_timeout":10000, "routes":routes})
    return result

if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("input", type=Path, help="Kong declarative JSON export")
    p.add_argument("output", type=Path)
    p.add_argument("--upstream", required=True, help="e.g. http://inventory-forecast-service:8089")
    args=p.parse_args()
    args.output.write_text(json.dumps(merge(json.loads(args.input.read_text(encoding="utf-8")),
        args.upstream), ensure_ascii=False, indent=2),encoding="utf-8")

