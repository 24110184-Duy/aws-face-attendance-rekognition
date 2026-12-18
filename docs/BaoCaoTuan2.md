# Báo Cáo Tiến Độ Tuần 2 — Student Attendance via Face Recognition with Amazon Rekognition

- **Môn học:** Điện toán đám mây (Cloud Computing) — Đợt 2, HK1 2026-2027
- **Đề tài:** Student Attendance via Face Recognition with Amazon Rekognition (Group: AI/ML)
- **GitHub Repository:** https://github.com/24110184-Duy/aws-face-attendance-rekognition

---

## 1. Thông tin nhóm và quy ước Tuần 2

| Mục | Nội dung chi tiết |
| :--- | :--- |
| **GVHD** | Huỳnh Xuân Phụng |
| **Sinh viên 1 (Phần B — Code & Web)** | Võ Lý Quốc Duy (`24110184`) — Viết 3 hàm Lambda Python (`lambdas/`), giao diện web tĩnh (`web/index.html`), chuẩn bị bộ ảnh mẫu & Consent Log, quản lý GitHub và tổng hợp báo cáo Tuần 2 |
| **Sinh viên 2 (Phần A — AWS & Test)** | Phạm Lê Phát Đạt (`24110196`) — Tạo 3 Rekognition Collections bằng CloudFormation, build Pillow Layer, deploy 3 hàm Lambda, cấu hình S3 Event Triggers, API Gateway, Static Web Hosting, viết & chạy `Testing/kiemthu_week2.sh` (15/15 PASS), chụp 16 ảnh minh chứng |
| **Môi trường AWS** | AWS Academy, Account ID `4961-4795-0597`, cố định Region `us-east-1` (US East - N. Virginia) |
| **Quyền IAM & Resource Tags** | Dùng sẵn `LabRole` (không tạo IAM mới); gắn đồng bộ `Project=FaceAttendance`, `Owner=24110184-24110196` |
| **Quy ước tên ảnh** | Enroll: `enroll/<class_id>/<student_id>_<HoTenKhongDau>.jpg` \| Upload: `uploads/<class_id>/<YYYY-MM-DD>_<ten>.jpg` |
| **Biến môi trường Lambda** | `STUDENTS_TABLE=FaceAttendance-Students`, `RECORDS_TABLE=FaceAttendance-Records`, `IMAGE_BUCKET=face-attendance-images-hcmute`, `SIMILARITY_THRESHOLD=85` |

---

## 2. Mã nguồn ứng dụng Serverless (Phần B — Võ Lý Quốc Duy)

Toàn bộ mã nguồn 3 hàm Lambda (Python 3.12) và giao diện web tĩnh đã được xây dựng, kiểm thử cục bộ (unit test với Pillow EXIF + mock AWS) và đẩy lên GitHub:

- **Commit mã nguồn Lambda & Web (`2d1ffb3`):** https://github.com/24110184-Duy/aws-face-attendance-rekognition/commit/2d1ffb358bff8e190302893111b1bd28b81bb22b

| Thành phần | Đường dẫn mã nguồn | Chức năng chính |
| :--- | :--- | :--- |
| **Lambda Enroll/Delete** | [`lambdas/enroll_delete/lambda_function.py`](https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/lambdas/enroll_delete/lambda_function.py) | Kích hoạt bởi S3 Event (`enroll/`): dùng `unquote_plus`, tách `student_id` & `full_name` (tự tách CamelCase), gọi Rekognition `IndexFaces` (xóa `face_id` cũ nếu đăng ký lại) và ghi `FaceAttendance-Students` (`consent_status=GRANTED`). Hỗ trợ nhánh xóa đồng bộ 3 dịch vụ (`action=delete`): xóa mặt trên Rekognition (`DeleteFaces` + quét `ListFaces`), xóa ảnh gốc trên S3, xóa bản ghi trên cả `FaceAttendance-Students` và `FaceAttendance-Records` (có phân trang). |
| **Lambda Attendance Match** | [`lambdas/attendance_match/lambda_function.py`](https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/lambdas/attendance_match/lambda_function.py) | Kích hoạt bởi S3 Event (`uploads/`): đọc ảnh vào RAM (`BytesIO`, không ghi ngược lên S3 tránh vòng lặp), chuẩn hóa góc xoay EXIF bằng `ImageOps.exif_transpose` và nén dưới 4,8 MB, gọi `DetectFaces` → cắt từng khuôn mặt có padding bằng Pillow → `SearchFacesByImage` (ngưỡng `>= 85%`), khử trùng lặp giữ độ khớp cao nhất, kiểm tra `consent_status != REVOKED` và ghi `FaceAttendance-Records`. |
| **Lambda Query Attendance** | [`lambdas/query_attendance/lambda_function.py`](https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/lambdas/query_attendance/lambda_function.py) | Phục vụ `GET /attendance?class_id=<class_id>&date=<YYYY-MM-DD>` và `OPTIONS` preflight; kiểm tra định dạng ngày, query phân trang bảng `FaceAttendance-Records` theo `session_key`, chuyển đổi `Decimal` sang `float`, sắp xếp theo MSSV và trả JSON kèm header CORS (`Access-Control-Allow-Origin: *`). |
| **Giao diện Web tĩnh** | [`web/index.html`](https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/web/index.html) | Giao diện chọn lớp (`class-01..03`), chọn ngày (mặc định giờ Việt Nam), gọi API Gateway hiển thị thẻ thống kê (Session Key, tổng sinh viên có mặt, độ khớp trung bình) và bảng chi tiết (STT, MSSV, Họ và tên, Độ khớp %, Giờ điểm danh VN, Ảnh lớp học). |

---

## 3. Triển khai các dịch vụ lõi trên AWS và ảnh minh chứng (Phần A — Phạm Lê Phát Đạt)

Toàn bộ các thành phần lõi Tuần 2 đã được triển khai trên AWS Academy (Account `4961-4795-0597`, Region `us-east-1`):

- **Commit script kiểm thử Tuần 2 (`26e5824`):** https://github.com/24110184-Duy/aws-face-attendance-rekognition/commit/26e58247afa39860d195d43701d8ee2c7b17a21a
- **Commit 16 ảnh minh chứng Tuần 2 (`98b1240`):** https://github.com/24110184-Duy/aws-face-attendance-rekognition/commit/98b124048e12bd03226e257490d6638aee043dbd

### 3.1. Khởi tạo 3 Rekognition Collections
Triển khai CloudFormation stack `FaceAttendance-Collections` tại `us-east-1` tạo tự động 3 Collection riêng biệt (`class-01`, `class-02`, `class-03`) phục vụ điểm danh song song nhiều lớp.
- Minh chứng: [`MinhChung/Week2/rekognition_collections.png`](https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/rekognition_collections.png)

### 3.2. Build Pillow Layer và triển khai 3 hàm AWS Lambda
- Tạo Lambda Layer `FaceAttendance-Pillow` tương thích **Python 3.12 (`x86_64`)** và gắn vào hàm `FaceAttendance-Match`.
  - Minh chứng: [`MinhChung/Week2/pillow_layer_setup.png`](https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/pillow_layer_setup.png)
- Triển khai 3 hàm Lambda với `LabRole`, Python 3.12 (`x86_64`), biến môi trường và Resource Tags đầy đủ:

| Hàm Lambda | RAM / Timeout | Chức năng | Minh chứng cấu hình |
| :--- | :---: | :--- | :--- |
| `FaceAttendance-EnrollDelete` | 258 MB / 30s | Đăng ký & xóa khuôn mặt | [`face_attendance-enroll_delete_setup.png`](https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/face_attendance-enroll_delete_setup.png) |
| `FaceAttendance-Match` | 512 MB / 60s | Nhận diện & ghi điểm danh | [`face_attendance-match_setup.png`](https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/face_attendance-match_setup.png) |
| `FaceAttendance-Query` | 256 MB / 10s | Truy vấn kết quả điểm danh | [`face_attendance-query_setup.png`](https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/face_attendance-query_setup.png) |

- Minh chứng danh sách 3 hàm Lambda: [`MinhChung/Week2/lambda_function.png`](https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/lambda_function.png)

### 3.3. Cấu hình S3 Event Notifications (Event-driven)
Thiết lập 2 S3 Event Notifications trên bucket private `face-attendance-images-hcmute` (vẫn giữ **Block Public Access = ON**):
- Prefix `enroll/` → tự động gọi `FaceAttendance-EnrollDelete`.
- Prefix `uploads/` → tự động gọi `FaceAttendance-Match`.
- Minh chứng: [`MinhChung/Week2/s3_face-attendance-images-hcmute_images_event_notifications.png`](https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/s3_face-attendance-images-hcmute_images_event_notifications.png)

### 3.4. Triển khai API Gateway và Static Website Hosting
- Cấu hình REST API `FaceAttendance-API` với phương thức `GET /attendance`, `OPTIONS` và bật CORS, tích hợp `FaceAttendance-Query` và deploy tại stage `dev`.
  - Minh chứng API & CORS: [`MinhChung/Week2/api_gateway.png`](https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/api_gateway.png)
  - Minh chứng Stage `dev` & Invoke URL: [`MinhChung/Week2/api__gateway_dev.png`](https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/api__gateway_dev.png)
- Bật Static Website Hosting cho riêng bucket `face-attendance-web-hcmute`, điền Invoke URL vào `web/index.html` và tải lên S3.
  - Minh chứng triển khai Web trên S3: [`MinhChung/Week2/s3_website_fe_deployment.png`](https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/s3_website_fe_deployment.png)

---

## 4. Kết quả kiểm thử End-to-End và kiểm thử tự động `kiemthu_week2.sh`

### 4.1. Kiểm thử luồng Enroll → Match → Query → Web UI
1. **Đăng ký khuôn mặt (Enroll):** Tải ảnh mẫu có đồng thuận lên `enroll/class-01/`, Lambda tự động đánh chỉ mục trên Rekognition và ghi `face_id` + `consent_status=GRANTED` vào bảng `FaceAttendance-Students`.
   - Ảnh upload S3: [`s3_enroll_image_upload.png`](https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/s3_enroll_image_upload.png)
   - Bản ghi DynamoDB Students: [`eroll_success.png`](https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/eroll_success.png)
2. **Nhận diện & ghi điểm danh (Match):** Tải ảnh điểm danh lên `uploads/class-01/`, hàm `FaceAttendance-Match` nhận diện chính xác sinh viên cho buổi `class-01#2026-12-18` với độ tương đồng **99,96%** và ghi vào `FaceAttendance-Records`.
   - Ảnh upload S3: [`s3_attendance_image_upload.png`](https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/s3_attendance_image_upload.png)
   - Bản ghi DynamoDB Records: [`match_success.png`](https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/match_success.png)
3. **Truy vấn API & hiển thị Website:** API `GET /attendance` trả về HTTP 200 JSON (`count = 1`), giao diện web tĩnh hiển thị đầy đủ bản ghi điểm danh ngày `18/12/2026` của lớp `class-01` (độ khớp **99,96%**, không lỗi CORS).
   - Giao diện Web thực tế: [`website.png`](https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/website.png)

### 4.2. Kết quả script tự động `Testing/kiemthu_week2.sh` (15/15 PASS)
- **Mã nguồn script:** [`Testing/kiemthu_week2.sh`](https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/Testing/kiemthu_week2.sh)
- **Ảnh minh chứng CloudShell:** [`MinhChung/Week2/test_result.png`](https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/test_result.png)

| STT | Hạng mục kiểm thử trong `kiemthu_week2.sh` | Kết quả |
| :---: | :--- | :---: |
| 1–3 | Rekognition Collections (`class-01`, `class-02`, `class-03`) | PASS (3/3) |
| 4–6 | Cấu hình 3 hàm Lambda (`Match` 512MB/60s, `EnrollDelete` 258MB/30s, `Query` 256MB/10s) | PASS (3/3) |
| 7–8 | S3 Event Triggers (`enroll/` → EnrollDelete, `uploads/` → Match) | PASS (2/2) |
| 9 | S3 Private Bucket (`face-attendance-images-hcmute` giữ Block Public Access = ON) | PASS |
| 10–12 | Dữ liệu `FaceAttendance-Students`, `FaceAttendance-Records` và `Lambda Query Results` | PASS (3/3) |
| 13 | API Gateway (`FaceAttendance-API`, `GET /attendance`, CORS, stage `dev`) | PASS |
| 14–15 | S3 Website Configuration & Website HTTP (`face-attendance-web-hcmute`) | PASS (2/2) |
| — | **Tổng cộng** | **15/15 PASS (0 FAIL, 0 BLOCKED)** |

> **Ghi chú:** Mã nguồn xử lý ảnh nhiều khuôn mặt (`DetectFaces` + cắt Pillow) và nhánh xóa đồng bộ 3 nơi (`action=delete`) đã được hoàn thiện và unit-test cục bộ; bộ dữ liệu mở rộng (12 ảnh chân dung đã ẩn danh + 3 ảnh chụp nhóm) cũng đã được chuẩn bị sẵn (lưu cục bộ, không đẩy lên GitHub) để chạy kiểm thử nhiều khuôn mặt, xóa đồng bộ 3 nơi và Load Test trong Tuần 3.

---

## 5. Cập nhật Consent Log và nguyên tắc bảo mật ảnh mẫu

- Toàn bộ ảnh khuôn mặt mẫu và ảnh lớp học chỉ lưu trữ cục bộ / S3 Private (`face-attendance-images-hcmute`), **tuyệt đối không đẩy lên GitHub Public**.
- Các thành viên nhóm xác nhận đồng ý sử dụng ảnh cho thử nghiệm (đã ghi nhận từ Tuần 1) và bộ ảnh mở rộng (10 ảnh cá nhân + 3 ảnh nhóm chuẩn bị cho test nhiều mặt Tuần 3) đều được ẩn danh mã số/tên (`24110001` – `24110010`) và sẽ xóa sạch sau khi chấm điểm.

---

## 6. Worklog Tuần 2 và danh sách Commit

| Thành viên | MSSV | Công việc đã thực hiện trong Tuần 2 | Số giờ |
| :--- | :---: | :--- | :---: |
| **Võ Lý Quốc Duy** | `24110184` | Viết mã nguồn Python cho 3 hàm Lambda (`enroll_delete`, `attendance_match`, `query_attendance`) và kiểm thử cục bộ; viết giao diện web tĩnh `web/index.html`; chuẩn bị bộ ảnh mẫu & ảnh nhóm ẩn danh (không đẩy lên GitHub); merge nhánh `week2-lambdas-web` vào `main`, cập nhật `README.md` và tổng hợp báo cáo Markdown Tuần 2. | 8.0 |
| **Phạm Lê Phát Đạt** | `24110196` | Khởi tạo 3 Rekognition Collections bằng CloudFormation; build `FaceAttendance-Pillow` Layer trên Linux/Python 3.12; deploy 3 hàm Lambda với `LabRole` & Tags; cấu hình 2 S3 Event Notifications, API Gateway (`dev` + CORS) và S3 Static Website Hosting; kiểm thử thực tế (99,96%); viết & chạy `Testing/kiemthu_week2.sh` (15/15 PASS) và chụp 16 ảnh minh chứng đẩy vào `MinhChung/Week2/`. | 8.0 |

### Danh sách Commit Tuần 2
- Mã nguồn 3 hàm Lambda & giao diện web tĩnh (`lambdas/*`, `web/index.html`): https://github.com/24110184-Duy/aws-face-attendance-rekognition/commit/2d1ffb358bff8e190302893111b1bd28b81bb22b
- Script tự động kiểm thử Tuần 2 (`Testing/kiemthu_week2.sh`): https://github.com/24110184-Duy/aws-face-attendance-rekognition/commit/26e58247afa39860d195d43701d8ee2c7b17a21a
- 16 ảnh minh chứng triển khai & kiểm thử (`MinhChung/Week2/*`): https://github.com/24110184-Duy/aws-face-attendance-rekognition/commit/98b124048e12bd03226e257490d6638aee043dbd

---

## 7. Kế hoạch Tuần 3

1. Chạy kiểm thử nhận diện **ảnh lớp học nhiều khuôn mặt** (bộ 12 ảnh cá nhân + 3 ảnh nhóm đã chuẩn bị) và **kiểm thử xóa dữ liệu đồng bộ 3 nơi** (Rekognition + S3 + DynamoDB) với đầy đủ ảnh minh chứng.
2. Cấu hình **Amazon CloudWatch Custom Metrics & Alarms** giám sát lỗi Lambda / nhận diện.
3. Thực hiện **Load Test** (`>= 30 ảnh/phút`, chạy song song `>= 3 lớp` `class-01..03`) và **DR Drill (DynamoDB Point-in-Time Recovery)**.
4. Hoàn thiện báo cáo tổng kết đồ án, slide thuyết trình và kịch bản demo cuối kỳ.

---

## 8. Khai báo sử dụng AI hỗ trợ

- **Phạm Lê Phát Đạt (`24110196`):** Sử dụng **ChatGPT** để hỗ trợ cấu hình các dịch vụ AWS (CloudFormation, Pillow Layer, API Gateway/CORS), xử lý lỗi trong quá trình triển khai và xây dựng script kiểm thử `Testing/kiemthu_week2.sh`.
- **Võ Lý Quốc Duy (`24110184`):** Sử dụng **Antigravity / Gemini** để hỗ trợ rà soát logic xử lý ảnh EXIF/Pillow trong 3 hàm Lambda, thiết kế giao diện web tĩnh `web/index.html`, viết unit test cục bộ và tổng hợp báo cáo Markdown Tuần 2. Toàn bộ mã nguồn và kết quả triển khai đều được nhóm kiểm tra, chạy thử và chịu trách nhiệm trực tiếp.
