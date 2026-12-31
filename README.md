# Inventory Forecast Service
Dự báo nhu cầu và đề xuất nhập hàng theo SKU và gian hàng. Tồn kho thực tế thuộc inventory-services.

Đặc tả gốc nằm tại ../docs/inventory-forecast-docs/docs/ (API, DB, LLD, ML, roadmap và test).

## Local
Yêu cầu Python 3.12 và Docker Compose.
```sh
python -m venv .venv
pip install -e ".[dev]"
docker compose up -d mysql redis kafka minio
uvicorn app.main:app --port 8089
pytest
```
Migration được MySQL chạy khi volume mới được tạo. Với volume hiện có, áp dụng migration bằng công cụ triển khai trước khi khởi động. Tạo bucket taca-forecast trên MinIO trước khi chạy batch.

Các báo cáo triển khai được lưu cục bộ trong .local-reports/ và bị Git bỏ qua.

