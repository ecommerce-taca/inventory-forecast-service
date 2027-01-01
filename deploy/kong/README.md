# Kong integration

The gateway repository is maintained separately. Export its declarative configuration
as JSON, then run

```sh
python deploy/kong/add_forecast_routes.py gateway.json gateway-with-forecast.json --upstream http://inventory-forecast-service:8089
```

The merger requires an enabled global taca-request-guard and existing taca-jwt and
taca-rbac configurations. It copies their configuration to each forecast route and
sets the allowed roles. Review the copied JWT configuration and custom plugin schema
against the target gateway before deployment. Run deck validation and security tests
for missing JWT, spoofed actor headers, seller scope mismatch, admin roles and
non-exposure of /dev. The output contains gateway configuration and may include
secrets. Keep it out of Git and deploy through the gateway's existing pipeline.

