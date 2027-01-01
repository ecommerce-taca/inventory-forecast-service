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

## Vận hành
Chạy toàn bộ API và worker bằng `docker compose up --build`. Tạo bucket
`taca-forecast` trên MinIO trước khi chạy batch và training. Các migration
trong `migrations/` phải được áp dụng theo thứ tự cho database đã tồn tại.
Gateway phải xác thực JWT, xóa header identity từ client và tự gắn
`X-User-Roles` cùng `X-User-Shop-Scope`. Chỉ cho phép truy cập API qua gateway.

Consumer đọc ba topic order, inventory và product. Event cần có event ID,
timestamp và schema version 1. Inventory cần gửi SKU đã được đăng ký qua
product event. Order cần có shop ID, order ID và items có SKU, số lượng.
Các dịch vụ nguồn cần được đối chiếu contract trước khi tích hợp thực tế.
Notification cần đăng ký topic `inventory.forecast.events.v1`.

Chạy mô phỏng độc lập bằng `python scripts/time_travel_simulator.py --days 90 --skus 30`.
Thêm `--no-retrain` để kiểm tra nhanh. Mô phỏng dùng dữ liệu trong bộ nhớ,
không thay đổi tồn kho thật. Để bật endpoint dev, đặt
`ENABLE_DEV_SIMULATOR=true` và `ENVIRONMENT=development`.
Endpoint không được đăng ký ở production hoặc staging.

Các nhánh triển khai được xếp nối tiếp theo thứ tự roadmap. Mỗi nhánh có tên
theo chức năng và có báo cáo cục bộ trong `.local-reports/`.

## Tích hợp theo roadmap

- Inventory đã phát snapshot qua outbox trên `inventory.events.v1`. Giữ
  `INVENTORY_OUTBOX_ENABLED=true`. Contract test kiểm tra các trường SKU,
  shop, số lượng, phiên bản và thời điểm.
- Notification đăng ký topic cảnh báo và topic `shop.events.v1`. Consumer
  riêng đọc lại `shop.created` để ánh xạ shop sang owner. Chạy migration
  `1750000000012` trước khi khởi động. Nếu Kafka đã hết thời gian lưu
  sự kiện tạo shop, cần khôi phục projection owner từ dữ liệu Auth đáng tin cậy
  trước khi phát cảnh báo. Cảnh báo hiện được gửi qua IN_APP cho owner.
- Seller mở trang `/seller/inventory-forecast`, Admin mở
  `/admin/forecast-models`. API đi qua client chung và Gateway.
- Kong chưa có repository trong workspace. Bộ ghép cấu hình nằm ở
  `deploy/kong/`. Áp dụng trong pipeline của Gateway sau khi kiểm tra
  schema plugin và các ca xác thực. Không mở route dev.
- Chạy kiểm thử end-to-end với Kafka, MySQL, Redis, MinIO và Gateway trước
  khi phát hành. Cần kiểm tra cách ly shop, replay event và rollback mô hình.

## E2E cục bộ

Sau khi cài dependencies vào `.venv`, chạy `./scripts/run_e2e.ps1` trên
Windows với Docker Desktop. Script tạo Compose project riêng, dùng cổng
loopback ngẫu nhiên và dọn container sau khi kết thúc.

Bài kiểm tra dùng Kafka, MySQL, Redis và MinIO thật cùng HTTP API trên
localhost. Dữ liệu lịch sử được tạo từ fixture. Header danh tính được mô phỏng
để kiểm tra cách ly gian hàng. Gateway, Notification và trình duyệt cần một
lần nghiệm thu tích hợp riêng.

