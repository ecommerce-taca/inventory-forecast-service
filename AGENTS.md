# Inventory Forecast Service
- Follow docs/inventory-forecast-docs/docs/{api,db,lld,ml} in the parent docs repository and implementation-roadmap.md.
- Implement each roadmap phase on its own branch named by functionality, without phase numbers.
- After each phase write a local report in .local-reports/ (ignored by Git). Never push reports to GitHub.
- Keep inventorydb ownership with inventory-services. Forecasts and replenishment are recommendations.
- Preserve tenant isolation, idempotency and documented event contracts. Run tests and record limitations.

