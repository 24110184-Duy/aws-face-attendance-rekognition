# BÁO CÁO TIẾN ĐỘ TUẦN 3

**Môn học:** Điện toán đám mây (Cloud Computing) - Đợt 2, HK1 2026-2027  
**Đề tài:** Student Attendance via Face Recognition with Amazon Rekognition (Group: AI/ML)  
**GitHub Repository:** https://github.com/24110184-Duy/aws-face-attendance-rekognition

## 1. Thông tin nhóm và quy ước Tuần 3

| Mục | Nội dung chi tiết |
| --- | --- |
| GVHD | Huỳnh Xuân Phụng |
| Sinh viên 1 (Phần B) | Võ Lý Quốc Duy (MSSV: 24110184) - Nâng cấp `FaceAttendance-Match` đẩy CloudWatch Custom Metrics, viết CloudFormation IaC `iac/cloudwatch-monitoring.yaml`, viết script Load Test 3 lớp `Testing/load_test_week3.py` & unit test cục bộ, chuẩn hóa bộ minh chứng/script, quản lý GitHub (`main`, `README.md`) và tổng hợp báo cáo Tuần 3 |
| Sinh viên 2 (Phần A) | Phạm Lê Phát Đạt (MSSV: 24110196) - Thực nghiệm đa khuôn mặt & xóa đồng bộ 3 dịch vụ trên AWS, deploy Lambda & CloudFormation `FaceAttendance-Monitoring`, kích hoạt CloudWatch Alarm, chạy Load Test 3 lớp, viết & chạy `Testing/dr_drill_pitr.sh` và `Testing/kiemthu_week3.sh` (14/14 PASS), dọn tài nguyên tạm và chụp 17 ảnh minh chứng |
| Môi trường AWS | AWS Academy, Account ID `4961-4795-0597`, cố định Region `us-east-1` (US East - N. Virginia) |
| Quyền IAM & Tags | Dùng sẵn `LabRole` (không tạo IAM mới); Resource Tags `Project=FaceAttendance`, `Owner=24110184-24110196` |
| CloudWatch Monitoring | Namespace `FaceAttendance`; 5 Custom Metrics (`FacesDetected`, `FacesMatched`, `MatchFailures`, `MatchLatencyMs`, `AverageConfidence`); 2 Alarm (`FaceAttendance-MatchFailures-Alarm`, `FaceAttendance-LambdaErrors-Alarm`); Dashboard `FaceAttendance-Monitoring-Dashboard` |
| Stack IaC Tuần 3 | CloudFormation Stack `FaceAttendance-Monitoring` từ `iac/cloudwatch-monitoring.yaml` |
| Mục tiêu Load Test & DR | Song song `>= 3` lớp (`class-01..03`), `>= 30 ảnh/phút`, báo cáo Accuracy/Latency; DR Drill bằng DynamoDB PITR (`FaceAttendance-Records-Restored`), ghi nhận RPO/RTO và dọn sạch bảng tạm |

## 2. Hoàn thiện kiểm thử đa khuôn mặt và xóa dữ liệu đồng bộ 3 dịch vụ (Đầu tuần 3)

Nhóm hoàn tất đầy đủ hai nội dung còn lại từ nhận xét Tuần 2 của GVHD trên bộ dữ liệu mở rộng (12 ảnh chân dung có đồng thuận/ẩn danh và 3 ảnh chụp nhóm, chỉ lưu trên S3 Private `face-attendance-images-hcmute`, không đẩy lên GitHub):

### 2.1. Đăng ký 12 khuôn mặt và kiểm thử điểm danh nhiều khuôn mặt
- **Đăng ký (`enroll/class-01/`):** Tải bộ 12 ảnh mẫu lên S3 Private; Amazon Rekognition Collection `class-01` ghi nhận đủ **12 khuôn mặt** và bảng DynamoDB `FaceAttendance-Students` ghi nhận đủ **12 bản ghi**.
  - Minh chứng đăng ký 12 sinh viên: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week3/01_enroll_12_students.png
- **Nhận diện ảnh lớp học nhiều khuôn mặt (`uploads/class-01/`):** Khi tải ảnh nhóm `uploads/class-01/2026-12-18_buoi1_nhom2.jpg`, hàm `FaceAttendance-Match` phát hiện **5 khuôn mặt** và đối chiếu thành công **4 sinh viên cùng lúc** (`24110002`, `24110004`, `24110005`, `24110010`) với độ khớp **100%** (và buổi `class-01#2026-12-19` nhận diện thành công 4 sinh viên từ 1 ảnh nhóm).
  - Minh chứng log CloudWatch `MATCH_SUMMARY` nhận nhiều khuôn mặt: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week3/02_multiface_cloudwatch_logs.png
  - Minh chứng bảng DynamoDB `FaceAttendance-Records` lưu nhiều sinh viên: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week3/03_multiface_dynamodb_records.png
- **Hiển thị trên Website tĩnh (`face-attendance-web-hcmute`):** Trang web truy vấn API Gateway và hiển thị đầy đủ **5 sinh viên có mặt** của lớp `class-01` ngày `18/12/2026` (độ khớp trung bình **99,99%**), không phát sinh lỗi CORS.
  - Minh chứng giao diện Website nhiều sinh viên: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week3/04_multiface_website_ui.png

### 2.2. Kiểm thử xóa dữ liệu đồng bộ 3 dịch vụ (`action=delete`)
- Gọi test event `deleteTest` trên Lambda `FaceAttendance-EnrollDelete` để xóa sinh viên mẫu `24110002` (`TranQuocBao`) thuộc `class-01`: hàm trả về `statusCode = 200`, `status = "deleted"`, xác nhận đã xóa 1 `face_id` trên Rekognition, 1 ảnh trên S3 (`enroll/class-01/24110002_TranQuocBao.jpg`), 1 bản ghi ở `FaceAttendance-Students` và 1 bản ghi ở `FaceAttendance-Records`.
  - Minh chứng kết quả chạy Lambda Delete: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week3/05_delete_lambda_test_event.png
- Đối chiếu lại trực tiếp bằng AWS CLI trên CloudShell: số khuôn mặt còn lại trên Rekognition = `0`, số tệp trên S3 = `0`, truy vấn `FaceAttendance-Students` trả về `null` và đếm trên `FaceAttendance-Records` = `0`.
  - Minh chứng xác minh xóa đồng bộ 3 dịch vụ qua CLI: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week3/06_delete_verify_3_services_cli.png

## 3. Triển khai giám sát CloudWatch Metrics, Alarm và Dashboard bằng IaC

### 3.1. Mã nguồn nâng cấp và template CloudFormation (Phần B)
- **Nâng cấp `FaceAttendance-Match`:** Bổ sung hàm `_publish_metrics()` phát 5 Custom Metrics vào namespace `FaceAttendance` (`FacesDetected`, `FacesMatched`, `MatchFailures`, `MatchLatencyMs`, `AverageConfidence`) ở cả mức tổng (không dimension để Alarm giám sát toàn bộ 3 lớp) và mức chi tiết theo từng lớp (`Dimension: ClassId`), bọc `try/except` an toàn để lỗi giám sát không ảnh hưởng luồng ghi điểm danh.
  - Mã nguồn Lambda: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/lambdas/attendance_match/lambda_function.py
- **Hạ tầng dưới dạng mã (IaC):** Xây dựng template CloudFormation khởi tạo đồng bộ `FaceAttendance-MatchFailures-Alarm`, `FaceAttendance-LambdaErrors-Alarm` (ngưỡng `>= 1` trong chu kỳ 60 giây, gắn đủ Tag `Project=FaceAttendance`, `Owner=24110184-24110196`) và `FaceAttendance-Monitoring-Dashboard` (4 biểu đồ).
  - Template CloudFormation: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/iac/cloudwatch-monitoring.yaml
- **Unit test cục bộ:** Xây dựng và chạy `Testing/test_match_metrics_local.py` (đạt **5/5 PASS**: nhận nhiều mặt, người lạ chưa enroll tăng `MatchFailures=1`, ảnh 0 mặt tăng `MatchFailures=1`, chịu lỗi khi CloudWatch gián đoạn, kiểm tra cú pháp YAML + JSON Dashboard).
  - Mã nguồn unit test: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/Testing/test_match_metrics_local.py

### 3.2. Kết quả triển khai và kích hoạt cảnh báo thực tế trên AWS (Phần A)
- **CloudFormation Stack `FaceAttendance-Monitoring`:** Triển khai thành công tại `us-east-1`, trạng thái **`CREATE_COMPLETE`**, tạo đủ 2 Alarm và 1 Dashboard *(lưu ý: 2 tài nguyên Alarm bên trong template đã được gắn đủ Tag `Project`/`Owner`; tag cấp Stack được kiểm tra thủ công trong báo cáo kiểm thử)*.
  - Minh chứng Stack `CREATE_COMPLETE`: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week3/07_cloudformation_monitoring_stack.png
- **CloudWatch Custom Metrics:** Xác nhận namespace `FaceAttendance` nhận đủ **5/5 Custom Metrics** ở cả mức tổng và từng lớp `class-01..03` *(ảnh chụp ban đầu hiển thị 4 chỉ số trước thời điểm ghi nhận sự kiện có độ tương đồng; kiểm thử tự động `TC07` xác nhận đủ 5/5 chỉ số)*.
  - Minh chứng danh sách Custom Metrics: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week3/08_cloudwatch_custom_metrics.png
- **Kích hoạt Alarm thực tế & Dashboard:** Khi phát sinh lỗi nhận diện, `FaceAttendance-MatchFailures-Alarm` chuyển sang trạng thái **`In alarm`** (lúc `2026-12-24T09:49:53Z`), còn `FaceAttendance-LambdaErrors-Alarm` duy trì trạng thái `OK`. Dashboard `FaceAttendance-Monitoring-Dashboard` hiển thị trực quan số mặt phát hiện/khớp/lỗi, độ trễ, độ tương đồng và số lần gọi Lambda.
  - Minh chứng Alarm `In alarm`: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week3/09_cloudwatch_alarm_in_alarm.png
  - Minh chứng CloudWatch Dashboard: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week3/10_cloudwatch_dashboard.png

## 4. Kiểm thử tải đồng thời trên 3 lớp học (`>= 30 ảnh/phút`)

- **Công cụ Load Test:** Xây dựng `Testing/load_test_week3.py` (kèm unit test cục bộ `Testing/test_load_test_local.py` đạt **3/3 PASS**) bắn tải song song đa luồng (`ThreadPoolExecutor`, 9 workers) trải đều trên 3 Collection (`class-01=11 ảnh mẫu`, `class-02=7 ảnh mẫu`, `class-03=5 ảnh mẫu`), dùng ngày giả lập riêng (`2099-*`) để không ảnh hưởng dữ liệu điểm danh thật và tự động dọn sạch tài nguyên thử nghiệm (`--cleanup`).
  - Mã nguồn script Load Test: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/Testing/load_test_week3.py
  - Mã nguồn unit test Load Test: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/Testing/test_load_test_local.py
- **Kết quả chạy thực tế trên AWS CloudShell (`Run ID: 20261224T094808Z`):**
  - Tổng tải: **36 ảnh trong 53,47 giây** (tổng thời gian chờ xử lý hoàn tất `56,01s`) → **Thông lượng đạt 40,39 ảnh/phút** (`PASS >= 30 ảnh/phút`).
  - Độ chính xác tổng thể (Matching Accuracy): **100,00% (36/36 ảnh khớp đúng)**, độ tương đồng trung bình **98,91%**, **0 lỗi / 0 timeout**.
  - Độ trễ End-to-End (S3 → Lambda → Rekognition → DynamoDB): `min = 1.437,0 ms` | `avg = 2.220,8 ms` | `p50 = 2.139,2 ms` | `p95 = 3.221,7 ms` | `max = 3.562,0 ms`.
  - Số phiên Lambda `FaceAttendance-Match` chạy đồng thời tối đa quan sát trên CloudWatch: **2** (chu kỳ 60 giây). Sau khi hoàn tất, dữ liệu tải thử được dọn sạch (`S3 = 0`, `DynamoDB = 0`).

| Lớp (Collection) | Số ảnh | Khớp thành công | Lỗi | Accuracy (%) | Avg Confidence (%) | Avg (ms) | p50 (ms) | p95 (ms) | Max (ms) |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `class-01` | 12 | 12 | 0 | 100,00% | 98,81% | 2.263,5 | 2.139,9 | 3.038,5 | 3.267,1 |
| `class-02` | 12 | 12 | 0 | 100,00% | 100,00% | 2.139,8 | 1.786,1 | 3.366,5 | 3.562,0 |
| `class-03` | 12 | 12 | 0 | 100,00% | 97,97% | 2.259,2 | 2.142,1 | 2.852,3 | 2.855,2 |
| **Tổng cộng (3 lớp)** | **36** | **36** | **0** | **100,00%** | **98,91%** | **2.220,8** | **2.139,2** | **3.221,7** | **3.562,0** |

- Minh chứng kết quả Load Test trên CloudShell: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week3/11_load_test_cli_report.png
- Minh chứng CloudWatch Dashboard trong đợt Load Test: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week3/12_load_test_cloudwatch_dashboard.png

## 5. Diễn tập phục hồi thảm họa (DR Drill) bằng DynamoDB PITR

- **Thiết kế kịch bản an toàn (`Testing/dr_drill_pitr.sh`):** Xác minh bảng `FaceAttendance-Records` đang bật PITR (lưu khôi phục 35 ngày), ghi thêm đúng 1 bản ghi thử nghiệm định danh riêng (`DR-TEST#a3295ec9026144bc9594f1e09f199a93`) nâng tổng từ **48 lên 49 bản ghi**, chốt mốc khôi phục `T0`, sau đó chỉ xóa bản ghi thử nghiệm (còn 48 bản ghi, toàn bộ dữ liệu điểm danh thật giữ nguyên vẹn), gọi `restore-table-to-point-in-time` sang `FaceAttendance-Records-Restored`, đối chiếu từng phần tử giữa bảng gốc trước xóa và bảng khôi phục, rồi xóa bảng tạm sau khi chụp ảnh minh chứng.
  - Mã nguồn script DR Drill: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/Testing/dr_drill_pitr.sh
- **Kết quả đối chiếu & chỉ số RPO/RTO:** Bảng `FaceAttendance-Records-Restored` chuyển sang trạng thái **`Active`** với **49/49 bản ghi khớp chính xác 100%** (`missing = 0`, `extra = 0`, `different = 0`, bản ghi thử nghiệm được phục hồi nguyên vẹn và 48 bản ghi gốc không đổi).

| Mốc thời gian / Chỉ số (UTC, 24/12/2026) | Giá trị thực đo |
| --- | --- |
| `T0` – Điểm khôi phục trước khi xóa (`RestoreDateTime`) | `2026-12-24T15:26:16.000Z` |
| `T_delete` – Thời điểm xóa bản ghi mô phỏng sự cố | `2026-12-24T15:26:18.760Z` |
| `T_start` – Thời điểm bắt đầu gọi lệnh `restore-table-to-point-in-time` | `2026-12-24T15:31:19.145Z` |
| `T_active` – Thời điểm bảng `Restored` đạt `ACTIVE` và xác minh xong 49/49 | `2026-12-24T15:34:19.985Z` |
| **RPO (Recovery Point Objective = `T_delete - T0`)** | **2,76 giây** |
| **RTO (Recovery Time Objective = `T_active - T_start`)** | **180,84 giây (~3 phút)** |
| Tổng thời gian từ lúc xóa đến khi xác minh xong (gồm 300,39s chờ cửa sổ PITR) | 481,23 giây (~8 phút) |
| Tỷ lệ khớp dữ liệu sau khôi phục | **49 / 49 (100,00%)** |

- Minh chứng cấu hình PITR đang bật (35 ngày): https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week3/13_dynamodb_pitr_enabled.png
- Minh chứng trạng thái trước xóa (49) và sau xóa (48): https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week3/14_dr_drill_before_after_delete.png
- Minh chứng bảng `FaceAttendance-Records-Restored` ở trạng thái `Active` (49 bản ghi): https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week3/15_dr_drill_restored_table_active.png
- Minh chứng báo cáo kết quả DR Drill (PASS, RPO/RTO): https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week3/16_dr_drill_final_report_rpo_rto.png

## 6. Công cụ tự động kiểm thử `kiemthu_week3.sh` và kết quả (14/14 PASS)

Nhóm chạy script kiểm thử tổng hợp chỉ đọc (`Testing/kiemthu_week3.sh`) trên AWS CloudShell để tự động kiểm chứng đồng bộ 14 hạng mục Tuần 3, đạt **14/14 PASS (100,00%)**, 0 FAIL, 0 BLOCKED:

- Mã nguồn script kiểm thử Tuần 3: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/Testing/kiemthu_week3.sh
- Ảnh minh chứng kết quả chạy trên CloudShell (`2026-12-25T01:05:15Z`): https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week3/17_week3_final_test_result.png

| Mã TC | Hạng mục kiểm thử | Kết quả thực đo | Trạng thái |
| :---: | :--- | :--- | :---: |
| TC01 | 3 Rekognition Collections | `class-01=11`, `class-02=7`, `class-03=5` khuôn mặt (tổng 23 <= 50) | PASS |
| TC02 | 3 Lambda & S3 Event Triggers | Cả 3 Lambda `Active`, dùng `LabRole`, đủ trigger `enroll/` & `uploads/` | PASS |
| TC03 | Điểm danh nhiều khuôn mặt | 4 sinh viên khác nhau khớp từ 1 ảnh nhóm (`class-01#2026-12-19`) | PASS |
| TC04 | Truy vấn API & Web object | Lambda Query trả HTTP `200` (4 SV); có `index.html` trên bucket web | PASS |
| TC05 | Xóa đồng bộ sinh viên mẫu (`24110002`) | Còn lại: Rekognition `0`, S3 `0`, Students `0`, Records `0` | PASS |
| TC06 | CloudFormation & Dashboard | Stack `CREATE_COMPLETE`; Dashboard tồn tại | PASS |
| TC07 | 5 Custom Metrics (`FaceAttendance`) | Đủ 5/5 chỉ số ở mức tổng và từng lớp (`class-01..03`) | PASS |
| TC08 | CloudWatch Alarms & lịch sử `ALARM` | Ngưỡng `>= 1`; `MatchFailures` đã vào `ALARM` lúc `2026-12-24T09:49:53Z` | PASS |
| TC09 | Báo cáo Load Test 3 lớp | 36 ảnh / 53,47s (`40,39 ảnh/phút`), Accuracy `100%`, avg `2.220,8 ms` | PASS |
| TC10 | Lambda Concurrency trong Load Test | Số phiên chạy đồng thời tối đa = `2` (chu kỳ 60s) | PASS |
| TC11 | Cấu hình PITR bảng nguồn | `FaceAttendance-Records` PITR = `ENABLED` | PASS |
| TC12 | Kết quả diễn tập DR Drill | Khớp `49/49` (100%), `RPO=2,76s`, `RTO=180,84s`, bảng gốc nguyên vẹn | PASS |
| TC13 | Dọn bảng tạm `FaceAttendance-Records-Restored` | Đã xóa sạch bảng tạm sau khi chụp minh chứng | PASS |
| TC14 | Dọn dữ liệu tải thử Load Test (`2099-*`) | Còn lại: `S3=0`, `DynamoDB=0` | PASS |

## 7. Cập nhật bảng xác nhận đồng thuận (Consent Log)

Toàn bộ ảnh chân dung mẫu (12 người, giới hạn `<= 50` khuôn mặt) và ảnh chụp nhóm chỉ lưu trên S3 Private (`face-attendance-images-hcmute`), không đẩy lên GitHub Public và sẽ được xóa sạch sau khi hoàn tất chấm điểm:

| STT | Mã số (MSSV / Mã ẩn danh) | Tên hiển thị trên hệ thống | Ngày xác nhận | Trạng thái dữ liệu hiện tại |
| :---: | :---: | :--- | :---: | :--- |
| 1 | `24110184` | Võ Lý Quốc Duy | 09/12/2026 | Đồng ý – Đang lưu trên S3 Private |
| 2 | `24110196` | Phạm Lê Phát Đạt | 09/12/2026 | Đồng ý – Đang lưu trên S3 Private |
| 3 | `24110001` | Nguyen Minh Anh *(ẩn danh)* | 18/12/2026 | Đồng ý – Đang lưu trên S3 Private |
| 4 | `24110002` | Tran Quoc Bao *(ẩn danh)* | 18/12/2026 | **Đã test xóa đồng bộ 3 dịch vụ (24/12)** |
| 5 | `24110003` | Le Hoang Nam *(ẩn danh)* | 18/12/2026 | Đồng ý – Đang lưu trên S3 Private |
| 6 | `24110004` | Pham Ngoc Han *(ẩn danh)* | 18/12/2026 | Đồng ý – Đang lưu trên S3 Private |
| 7 | `24110005` | Vu Duc Thinh *(ẩn danh)* | 18/12/2026 | Đồng ý – Đang lưu trên S3 Private |
| 8 | `24110006` | Dang Thu Trang *(ẩn danh)* | 18/12/2026 | Đồng ý – Đang lưu trên S3 Private |
| 9 | `24110007` | Bui Gia Huy *(ẩn danh)* | 18/12/2026 | Đồng ý – Đang lưu trên S3 Private |
| 10 | `24110008` | Do Thanh Tung *(ẩn danh)* | 18/12/2026 | Đồng ý – Đang lưu trên S3 Private |
| 11 | `24110009` | Hoang Khanh Linh *(ẩn danh)* | 18/12/2026 | Đồng ý – Đang lưu trên S3 Private |
| 12 | `24110010` | Ngo Phuong Thao *(ẩn danh)* | 18/12/2026 | Đồng ý – Đang lưu trên S3 Private |

## 8. Worklog Tuần 3 và danh sách Commit

| Thành viên | MSSV | Công việc đã thực hiện | Số giờ |
| --- | :---: | :--- | :---: |
| Võ Lý Quốc Duy | 24110184 | Lập kế hoạch phân công Tuần 3; nâng cấp `FaceAttendance-Match` đẩy 5 CloudWatch Custom Metrics (tổng + theo lớp) và viết unit test cục bộ (`5/5 PASS`); viết template CloudFormation IaC `iac/cloudwatch-monitoring.yaml`; xây dựng script Load Test 3 lớp `Testing/load_test_week3.py` và unit test cục bộ (`3/3 PASS`); rà soát, chuẩn hóa 17 ảnh minh chứng & script `.sh`, merge nhánh `week3-monitoring-tests` vào `main`, cập nhật `README.md` và tổng hợp báo cáo Tuần 3. | 8.0 |
| Phạm Lê Phát Đạt | 24110196 | Thực nghiệm enroll 12 ảnh mẫu, điểm danh nhiều khuôn mặt trên ảnh nhóm (4 SV/ảnh, Website 5 SV) và xóa đồng bộ 3 dịch vụ (`24110002`); cập nhật Lambda & deploy stack CloudFormation `FaceAttendance-Monitoring`; kích hoạt thực tế Alarm sang `In alarm`; chạy Load Test 3 lớp (`40,39 ảnh/phút`, 100% accuracy); viết & chạy `Testing/dr_drill_pitr.sh` (49/49, RPO `2,76s`, RTO `180,84s`) và `Testing/kiemthu_week3.sh` (`14/14 PASS`); dọn bảng tạm & đẩy minh chứng Tuần 3 lên GitHub. | 8.0 |

### Các commit chính trên nhánh main (rải đều ngày 24/12 – 25/12/2026)

- **[24/12 — Duy]** Nâng cấp `FaceAttendance-Match` đẩy CloudWatch Custom Metrics, CloudFormation IaC (`iac/cloudwatch-monitoring.yaml`) và unit test cục bộ: https://github.com/24110184-Duy/aws-face-attendance-rekognition/commit/e7afd449142ad7f015e9c612567d2821dfe7bd5c
- **[24/12 — Duy]** Script Load Test song song 3 lớp `>= 30 ảnh/phút` (`Testing/load_test_week3.py`) và unit test cục bộ: https://github.com/24110184-Duy/aws-face-attendance-rekognition/commit/3da3b436c98e4194ab10ea03d9dbf55ac836d5a3
- **[25/12 — Đạt]** Bộ ảnh minh chứng triển khai & kiểm thử Tuần 3 (`MinhChung/Week3/*`): https://github.com/24110184-Duy/aws-face-attendance-rekognition/commit/3a24c1c565226768774d6dab63e57d677858805c
- **[25/12 — Đạt]** Script diễn tập phục hồi DR Drill PITR (`Testing/dr_drill_pitr.sh`) và kiểm thử tổng hợp Tuần 3 (`Testing/kiemthu_week3.sh`): https://github.com/24110184-Duy/aws-face-attendance-rekognition/commit/0154527aa550805b013d9e825590f767b64b8003
- **[25/12 — Duy]** Chuẩn hóa tên 17 ảnh minh chứng Tuần 3 (bổ sung đúng ảnh trạng thái trước/sau xóa DR Drill) và chuẩn hóa LF/shebang cho các script `.sh`: https://github.com/24110184-Duy/aws-face-attendance-rekognition/commit/39e2c092edff13458468fa496c40e66f6b088237
- **[25/12 — Duy]** Merge toàn bộ mã nguồn, IaC, script kiểm thử và 17 ảnh minh chứng Tuần 3 vào nhánh `main`: https://github.com/24110184-Duy/aws-face-attendance-rekognition/commit/878d05e7a7cde5e53705bf63e89c3f3999263fd5

## 9. Kế hoạch Tuần 4

1. Kiểm thử tổng thể lại toàn bộ luồng End-to-End trước khi chốt sản phẩm và chuẩn bị kịch bản demo + vấn đáp.
2. Thống kê và báo cáo chi phí thực tế cuối đợt trên AWS Academy (tính đến cuối Tuần 3 chi phí phát sinh ở mức `~$0.65`) và đề xuất tối ưu chi phí.
3. Quay video demo hệ thống hoàn chỉnh (tối đa 10 phút) và hoàn thiện báo cáo tổng kết cuối kỳ.
4. Thực hiện quy trình xóa sạch toàn bộ dữ liệu khuôn mặt (Rekognition Collections, ảnh S3 Private, dữ liệu DynamoDB) và dọn tài nguyên sau khi hoàn tất chấm điểm theo đúng cam kết Consent.

## 10. AI hỗ trợ

- **Võ Lý Quốc Duy (`24110184`):** Sử dụng Gemini hỗ trợ rà soát mã nguồn đẩy CloudWatch Custom Metrics trong `FaceAttendance-Match`, kiểm tra cú pháp template CloudFormation `iac/cloudwatch-monitoring.yaml`, gợi ý tối ưu cơ chế đa luồng và đo độ trễ p50/p95 trong `Testing/load_test_week3.py`, cũng như rà soát đối chiếu số liệu và liên kết minh chứng khi tổng hợp báo cáo Tuần 3. Toàn bộ mã nguồn đều được tự chạy unit test cục bộ kiểm tra trước khi commit.
- **Phạm Lê Phát Đạt (`24110196`):** Sử dụng AI hỗ trợ kiểm tra cú pháp script diễn tập PITR (`Testing/dr_drill_pitr.sh`), script kiểm thử chỉ đọc (`Testing/kiemthu_week3.sh`) và rà soát phần trình bày báo cáo. Toàn bộ thao tác triển khai CloudFormation, kiểm thử đa khuôn mặt, xóa 3 dịch vụ, kích hoạt Alarm, chạy Load Test và diễn tập DR Drill đều do sinh viên trực tiếp thực hiện trên AWS Academy (`4961-4795-0597`, `us-east-1`), kiểm chứng kết quả và chụp ảnh minh chứng.
