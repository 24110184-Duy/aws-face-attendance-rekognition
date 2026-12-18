# BÁO CÁO TIẾN ĐỘ TUẦN 2

**Môn học:** Điện toán đám mây (Cloud Computing) - Đợt 2, HK1 2026-2027  
**Đề tài:** Student Attendance via Face Recognition with Amazon Rekognition (Group: AI/ML)  
**GitHub Repository:** https://github.com/24110184-Duy/aws-face-attendance-rekognition

## 1. Thông tin nhóm và quy ước Tuần 2

| Mục | Nội dung chi tiết |
| --- | --- |
| GVHD | Huỳnh Xuân Phụng |
| Sinh viên 1 (Phần B) | Võ Lý Quốc Duy (MSSV: 24110184) - Viết 3 hàm AWS Lambda Python, giao diện web tĩnh `web/index.html`, chuẩn bị bộ ảnh mẫu & Consent Log, quản lý GitHub và tổng hợp báo cáo Tuần 2 |
| Sinh viên 2 (Phần A) | Phạm Lê Phát Đạt (MSSV: 24110196) - Khởi tạo 3 Rekognition Collections bằng CloudFormation, build Pillow Layer, deploy 3 hàm Lambda, cấu hình S3 Event Triggers, API Gateway, Static Web Hosting, viết & chạy `kiemthu_week2.sh`, chụp 16 ảnh minh chứng |
| Môi trường AWS | AWS Academy, Account ID `4961-4795-0597`, cố định Region `us-east-1` (US East - N. Virginia) |
| Quyền IAM | Dùng sẵn `LabRole` của Lab, không tạo thêm IAM User hay IAM Role mới |
| Resource Tags | `Project=FaceAttendance`, `Owner=24110184-24110196` |
| Quy ước tên ảnh | Enroll: `enroll/<class_id>/<student_id>_<HoTenKhongDau>.jpg` \| Upload: `uploads/<class_id>/<YYYY-MM-DD>_<ten>.jpg` |
| Tên 3 hàm Lambda | `FaceAttendance-EnrollDelete`, `FaceAttendance-Match`, `FaceAttendance-Query` (Python 3.12, `x86_64`) |
| Biến môi trường Lambda | `STUDENTS_TABLE=FaceAttendance-Students`, `RECORDS_TABLE=FaceAttendance-Records`, `IMAGE_BUCKET=face-attendance-images-hcmute`, `SIMILARITY_THRESHOLD=85` |

## 2. Xây dựng mã nguồn 3 hàm Lambda và giao diện web tĩnh (Phần B)

Nhóm hoàn thiện mã nguồn Python 3.12 cho 3 hàm Lambda và giao diện web tĩnh `web/index.html`, đã kiểm thử cục bộ (unit test với Pillow EXIF và mock AWS) trước khi triển khai lên AWS:

- Lambda `FaceAttendance-EnrollDelete`: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/lambdas/enroll_delete/lambda_function.py
- Lambda `FaceAttendance-Match`: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/lambdas/attendance_match/lambda_function.py
- Lambda `FaceAttendance-Query`: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/lambdas/query_attendance/lambda_function.py
- Giao diện Web tĩnh: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/web/index.html
- Commit mã nguồn Lambda & Web: https://github.com/24110184-Duy/aws-face-attendance-rekognition/commit/2d1ffb358bff8e190302893111b1bd28b81bb22b

### Chức năng từng thành phần mã nguồn

| Thành phần | Tệp mã nguồn | Nhiệm vụ và xử lý chính |
| --- | --- | --- |
| `FaceAttendance-EnrollDelete` | `lambdas/enroll_delete/lambda_function.py` | Nhận sự kiện S3 từ `enroll/`, giải mã key bằng `unquote_plus`, tách `student_id` và `full_name` (tự tách CamelCase), gọi Rekognition `IndexFaces` (xóa `face_id` cũ nếu đăng ký lại) và ghi bảng `FaceAttendance-Students` (`consent_status=GRANTED`). Có nhánh xóa đồng bộ 3 dịch vụ (`action=delete`): xóa mặt trên Rekognition (`DeleteFaces` + quét `ListFaces`), xóa ảnh gốc trên S3 và xóa bản ghi trên cả 2 bảng DynamoDB. |
| `FaceAttendance-Match` | `lambdas/attendance_match/lambda_function.py` | Nhận sự kiện S3 từ `uploads/`, đọc ảnh vào RAM (`BytesIO`, không ghi ngược lên S3 tránh vòng lặp vô hạn), chuẩn hóa góc xoay EXIF bằng `ImageOps.exif_transpose` và nén dưới 4,8 MB, gọi `DetectFaces` → cắt từng khuôn mặt có padding bằng Pillow → `SearchFacesByImage` (ngưỡng `>= 85%`), khử trùng lặp giữ độ khớp cao nhất, kiểm tra `consent_status != REVOKED` và ghi vào `FaceAttendance-Records`. |
| `FaceAttendance-Query` | `lambdas/query_attendance/lambda_function.py` | Phục vụ `GET /attendance?class_id=<class_id>&date=<YYYY-MM-DD>` và `OPTIONS` preflight; kiểm tra định dạng ngày `YYYY-MM-DD`, query phân trang bảng `FaceAttendance-Records` theo `session_key`, chuyển `Decimal` sang `float`, sắp xếp theo MSSV và trả JSON kèm header CORS (`Access-Control-Allow-Origin: *`). |
| Giao diện Web tĩnh | `web/index.html` | Giao diện chọn lớp (`class-01..03`), chọn ngày (mặc định giờ Việt Nam), gọi API Gateway hiển thị thẻ thống kê (Session Key, số sinh viên có mặt, độ khớp trung bình) và bảng chi tiết (STT, MSSV, Họ và tên, Độ khớp %, Giờ điểm danh, Ảnh lớp học). |

## 3. Kết quả triển khai các dịch vụ lõi trên AWS và ảnh minh chứng (Phần A)

Toàn bộ các thành phần lõi Tuần 2 đã được triển khai trên AWS Academy (Account `4961-4795-0597`, Region `us-east-1`):

- **Amazon Rekognition Collections:** Triển khai stack CloudFormation `FaceAttendance-Collections` khởi tạo 3 Collection riêng biệt (`class-01`, `class-02`, `class-03`) phục vụ điểm danh theo từng lớp.  
  Minh chứng: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/rekognition_collections.png
- **AWS Lambda Pillow Layer:** Tạo Layer `FaceAttendance-Pillow` tương thích Python 3.12 (`x86_64`), kiểm thử cắt/chuyển đổi JPEG và gắn vào hàm `FaceAttendance-Match`.  
  Minh chứng: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/pillow_layer_setup.png
- **3 hàm AWS Lambda (`LabRole`, Python 3.12, `x86_64`):** Triển khai đồng bộ mã nguồn với cấu hình tài nguyên phù hợp từng nhiệm vụ:

| Hàm Lambda | Memory / Timeout | Chức năng | Ảnh minh chứng cấu hình |
| --- | --- | --- | --- |
| `FaceAttendance-EnrollDelete` | 258 MB / 30 giây | Đăng ký và xóa khuôn mặt | https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/face_attendance-enroll_delete_setup.png |
| `FaceAttendance-Match` | 512 MB / 60 giây | Nhận diện và ghi điểm danh | https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/face_attendance-match_setup.png |
| `FaceAttendance-Query` | 256 MB / 10 giây | Truy vấn kết quả điểm danh | https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/face_attendance-query_setup.png |

  Danh sách 3 hàm Lambda đã triển khai: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/lambda_function.png
- **S3 Event Notifications:** Cấu hình 2 sự kiện tạo đối tượng trên bucket private `face-attendance-images-hcmute` (`enroll/` gọi `FaceAttendance-EnrollDelete`, `uploads/` gọi `FaceAttendance-Match`), vẫn giữ Block Public Access = ON.  
  Minh chứng: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/s3_face-attendance-images-hcmute_images_event_notifications.png
- **Amazon API Gateway:** Cấu hình REST API `FaceAttendance-API` với `GET /attendance`, `OPTIONS` và bật CORS, tích hợp `FaceAttendance-Query` và deploy tại stage `dev`.  
  Minh chứng cấu hình GET/OPTIONS & CORS: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/api_gateway.png  
  Minh chứng Stage `dev` và Invoke URL: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/api__gateway_dev.png
- **Static Website Hosting (Amazon S3):** Bật Static Website Hosting cho riêng bucket `face-attendance-web-hcmute`, điền Invoke URL vào `index.html` và tải lên S3.  
  Minh chứng: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/s3_website_fe_deployment.png
- Commit 16 ảnh minh chứng Tuần 2: https://github.com/24110184-Duy/aws-face-attendance-rekognition/commit/98b124048e12bd03226e257490d6638aee043dbd

## 4. Kết quả kiểm thử thực tế End-to-End (Enroll → Match → Query → Web)

1. **Đăng ký khuôn mặt (Enroll):** Tải ảnh mẫu có đồng thuận vào `enroll/class-01/`, hệ thống tự động đánh chỉ mục khuôn mặt trên Rekognition và lưu `face_id`, `consent_status=GRANTED` vào bảng `FaceAttendance-Students`.
   - Ảnh tải lên S3 (`enroll/class-01/`): https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/s3_enroll_image_upload.png
   - Kết quả trong DynamoDB (`FaceAttendance-Students`): https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/eroll_success.png
2. **Nhận diện và ghi điểm danh (Match):** Tải ảnh điểm danh vào `uploads/class-01/`, hàm `FaceAttendance-Match` đối chiếu với Collection `class-01` và ghi thành công vào bảng `FaceAttendance-Records` cho buổi `class-01#2026-12-18` với độ tương đồng **99,96%**.
   - Ảnh tải lên S3 (`uploads/class-01/`): https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/s3_attendance_image_upload.png
   - Kết quả trong DynamoDB (`FaceAttendance-Records`): https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/match_success.png
3. **Truy vấn API và giao diện Website:** Hàm `FaceAttendance-Query` trả về HTTP `200` với `count = 1`; giao diện web tĩnh hiển thị đầy đủ bản ghi điểm danh ngày `18/12/2026` của lớp `class-01` với độ khớp **99,96%**, không phát sinh lỗi CORS.
   - Minh chứng giao diện Website thực tế: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/website.png

## 5. Công cụ tự động kiểm thử `kiemthu_week2.sh` và kết quả (15/15 PASS)

Nhóm xây dựng script `Testing/kiemthu_week2.sh` chạy trên AWS CloudShell để tự động đối chiếu cấu hình và kết quả hoạt động của toàn bộ thành phần Tuần 2 (đạt **15/15 PASS**, 0 FAIL, 0 BLOCKED):

- Mã nguồn script: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/Testing/kiemthu_week2.sh
- Commit script kiểm thử Tuần 2: https://github.com/24110184-Duy/aws-face-attendance-rekognition/commit/26e58247afa39860d195d43701d8ee2c7b17a21a
- Ảnh minh chứng kết quả chạy trên CloudShell: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week2/test_result.png

| Hạng mục kiểm thử | Kết quả |
| --- | --- |
| Rekognition Collections (`class-01`, `class-02`, `class-03`) | PASS (3/3) |
| Lambda Configuration (`Match` 512MB/60s, `EnrollDelete` 258MB/30s, `Query` 256MB/10s) | PASS (3/3) |
| S3 Event Notifications (`enroll/` → EnrollDelete, `uploads/` → Match) | PASS (2/2) |
| S3 Security (`face-attendance-images-hcmute` giữ Private / Block Public Access = ON) | PASS (1/1) |
| Student Enrollment Records, Attendance Match Records & Lambda Query Results | PASS (3/3) |
| API Gateway (`FaceAttendance-API`, `GET /attendance`, CORS, stage `dev`) | PASS (1/1) |
| S3 Website Configuration & Website HTTP (`face-attendance-web-hcmute`) | PASS (2/2) |

*Lưu ý:* Trong lần chạy kiểm thử này, nhóm ưu tiên xác minh trọn vẹn luồng end-to-end với 1 khuôn mặt; kiểm thử ảnh lớp học nhiều khuôn mặt và xóa dữ liệu đồng bộ 3 nơi (mã nguồn đã viết và unit-test sẵn) sẽ được thực hiện đầy đủ với bộ ảnh mở rộng vào đầu Tuần 3.

## 6. Cập nhật quản lý ảnh mẫu và Consent Log

- Toàn bộ ảnh khuôn mặt mẫu và ảnh lớp học chỉ lưu cục bộ và trên S3 Private (`face-attendance-images-hcmute`), **không đẩy lên GitHub Public**.
- Ngoài 2 thành viên nhóm đã xác nhận đồng thuận từ Tuần 1, nhóm đã chuẩn bị thêm bộ dữ liệu mở rộng (10 ảnh chân dung đã ẩn danh mã số `24110001`–`24110010` và 3 ảnh chụp nhóm) để phục vụ kiểm thử nhiều khuôn mặt, xóa đồng bộ 3 nơi và Load Test ở Tuần 3. Toàn bộ dữ liệu sẽ được xóa sạch sau khi chấm điểm.

## 7. Worklog Tuần 2 và danh sách Commit

| Thành viên | MSSV | Công việc đã thực hiện | Số giờ |
| --- | --- | --- | --- |
| Võ Lý Quốc Duy | 24110184 | Viết mã nguồn Python cho 3 hàm Lambda (`enroll_delete`, `attendance_match`, `query_attendance`) và chạy unit test cục bộ; viết giao diện web tĩnh `web/index.html`; chuẩn bị bộ ảnh mẫu & ảnh nhóm ẩn danh; merge nhánh `week2-lambdas-web` vào `main`, cập nhật `README.md` và tổng hợp báo cáo Tuần 2. | 8.0 |
| Phạm Lê Phát Đạt | 24110196 | Tạo 3 Rekognition Collections bằng CloudFormation; build `FaceAttendance-Pillow` Layer (Python 3.12, `x86_64`); deploy 3 hàm Lambda với `LabRole` và Tags; cấu hình 2 S3 Event Notifications, API Gateway (`dev` + CORS) và S3 Static Web Hosting; kiểm thử thực tế (99,96%); viết & chạy `Testing/kiemthu_week2.sh` (15/15 PASS) và đẩy 16 ảnh minh chứng lên GitHub. | 8.0 |

### Các commit chính trên nhánh main

- Mã nguồn 3 hàm Lambda (`lambdas/*`) và giao diện web tĩnh (`web/index.html`): https://github.com/24110184-Duy/aws-face-attendance-rekognition/commit/2d1ffb358bff8e190302893111b1bd28b81bb22b
- Script tự động kiểm thử Tuần 2 (`Testing/kiemthu_week2.sh`): https://github.com/24110184-Duy/aws-face-attendance-rekognition/commit/26e58247afa39860d195d43701d8ee2c7b17a21a
- 16 ảnh minh chứng triển khai & kiểm thử Tuần 2 (`MinhChung/Week2/*`): https://github.com/24110184-Duy/aws-face-attendance-rekognition/commit/98b124048e12bd03226e257490d6638aee043dbd
- Merge toàn bộ mã nguồn, script kiểm thử và minh chứng Tuần 2 vào nhánh `main`: https://github.com/24110184-Duy/aws-face-attendance-rekognition/commit/e9b422c

## 8. Kế hoạch Tuần 3

1. Chạy kiểm thử nhận diện ảnh lớp học nhiều khuôn mặt (bộ 12 ảnh cá nhân + 3 ảnh nhóm) và kiểm thử xóa dữ liệu đồng bộ 3 dịch vụ (Rekognition + S3 + DynamoDB) kèm ảnh minh chứng.
2. Cấu hình Amazon CloudWatch Custom Metrics và Alarm cảnh báo khi quá trình nhận diện hoặc Lambda gặp lỗi.
3. Thực hiện Load Test (`>= 30 ảnh/phút`, chạy song song `>= 3 lớp` `class-01..03`) và diễn tập khôi phục dữ liệu DR Drill bằng DynamoDB Point-in-Time Recovery (PITR).
4. Hoàn thiện báo cáo tổng kết đồ án, slide thuyết trình và kịch bản demo cuối kỳ.

## 9. AI hỗ trợ

- **Phạm Lê Phát Đạt (`24110196`):** Sử dụng ChatGPT để hỗ trợ cấu hình các dịch vụ AWS, xử lý lỗi trong quá trình triển khai và xây dựng script kiểm thử `Testing/kiemthu_week2.sh`.
- **Võ Lý Quốc Duy (`24110184`):** Sử dụng Antigravity / Gemini để hỗ trợ hoàn thiện mã nguồn 3 hàm Lambda (xử lý EXIF/Pillow, phân trang DynamoDB, CORS), xây dựng giao diện `web/index.html`, chạy unit test cục bộ và tổng hợp báo cáo Markdown Tuần 2. Toàn bộ mã nguồn và kết quả triển khai đều do nhóm tự kiểm tra, chạy thử và chịu trách nhiệm.
