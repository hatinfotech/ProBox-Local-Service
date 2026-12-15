# ProBox Local Service

Ứng dụng chạy BGE-M3 trên máy người dùng để ProBox One tính embedding và gợi ý liên kết sản phẩm KiotViet với danh mục AdminProduct.

## Cài đặt và kết nối

1. Mở [GitHub Releases](https://github.com/hatinfotech/ProBox-Local-Service/releases/latest) và tải bộ cài đúng hệ điều hành. macOS có bản Apple Silicon và Intel. Windows và Ubuntu có bản x64.
2. macOS mở `.dmg` rồi kéo ứng dụng vào Applications. Windows mở `.exe`. Ubuntu chạy `sudo apt install ./<tên-tệp>.deb` tại thư mục tải xuống.
3. Mở ProBox Local Service. Nhập origin HTTPS của trang ProBox One, ví dụ `https://cong-ty.probox.one`, rồi chọn **Khởi động AI Local**. Với Angular dev trên cùng máy, dùng `http://localhost:4200`.
4. Khi BGE-M3 sẵn sàng, chọn **Sao chép token**. Trong ProBox One, mở **Hệ thống → Dịch vụ cục bộ**, dán token và chọn **Kết nối AI Local**. Cấp quyền mạng cục bộ nếu trình duyệt yêu cầu.
5. Trong **KiotViet → Chưa map**, chọn **Gợi ý bằng AI Local**. Kiểm tra ứng viên rồi bấm liên kết để lưu.

Lần đầu cần Internet để tải Python, thư viện CPU và model BGE-M3 khoảng 2,3 GB. Chừa ít nhất 6 GB đĩa trống. Sau khi tải model, suy luận và dữ liệu sản phẩm đi qua `127.0.0.1:3002`. Thu nhỏ cửa sổ để giữ service chạy. Khi đóng ứng dụng, service dừng. Nếu máy đã có một dịch vụ dùng cổng 3002, dừng dịch vụ cũ trước khi khởi động bản này.

Bản 0.1.0 dùng gói macOS chưa notarize và bộ cài Windows chưa có chữ ký nhà phát hành. macOS Gatekeeper hoặc Windows SmartScreen có thể chặn trong môi trường yêu cầu chữ ký. Kiểm tra SHA-256 tải kèm trước khi cài. [Apple Gatekeeper](https://support.apple.com/en-us/102445) · [Windows SmartScreen](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation)

## API cục bộ

- `GET /health` báo trạng thái model.
- `GET /v1/info` trả model, số chiều và giới hạn request.
- `POST /v1/embed` nhận danh sách `texts`, hỗ trợ vector JSON hoặc base64 float32 little-endian.
- Hai endpoint `/v1/*` yêu cầu bearer token riêng của ứng dụng. Chỉ origin đã nhập được truy cập từ trình duyệt.

[BAAI/bge-m3](https://huggingface.co/BAAI/bge-m3) dùng giấy phép MIT. Model được tải từ Hugging Face ở lần thiết lập đầu tiên.

## Đóng gói

Chạy `npm ci` và `npm test`. Workflow **Package installers** đặt binary uv chính thức vào `vendor/`, đóng gói trên từng hệ điều hành và kiểm tra nội dung của artifact trước khi tải lên GitHub Actions.
