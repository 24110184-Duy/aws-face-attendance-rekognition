# BÁO CÁO TIẾN ĐỘ TUẦN 4 & TỔNG KẾT ĐỒ ÁN

**Môn học:** Điện toán đám mây (Cloud Computing) - Đợt 2, HK1 2026-2027  
**Đề tài:** Student Attendance via Face Recognition with Amazon Rekognition (Group: AI/ML)  
**GitHub Repository:** https://github.com/24110184-Duy/aws-face-attendance-rekognition  
**Video Demo (`08:26` <= 10 phút):** https://drive.google.com/file/d/13UlizIpVzMa0TUmBru4waXVGz94NHdut/view?usp=drivesdk

## 1. Thông tin nhóm và tổng quan kết quả 4 tuần

| Mục | Nội dung chi tiết |
| --- | --- |
| GVHD | Huỳnh Xuân Phụng |
| Sinh viên 1 (Phần B) | Võ Lý Quốc Duy (MSSV: 24110184, Nhóm trưởng) - Thiết kế kiến trúc Serverless & schema DynamoDB, sơ đồ Draw.io, mã nguồn 3 hàm Lambda + CloudWatch Custom Metrics, CloudFormation IaC, giao diện Web tĩnh, script Load Test (`Testing/load_test_week3.py`), script dọn tài nguyên an toàn (`Testing/cleanup_week4.py/.sh`), 3 bộ unit test cục bộ, kịch bản demo, tài liệu tối ưu chi phí & ôn phản biện, quản lý GitHub (`main`, `README.md`) và tổng hợp báo cáo 4 tuần |
| Sinh viên 2 (Phần A) | Phạm Lê Phát Đạt (MSSV: 24110196) - Triển khai & vận hành toàn bộ hạ tầng AWS (S3, KMS CMK, DynamoDB + PITR, 3 Rekognition Collections, Pillow Layer, 3 Lambda, S3 Triggers, API Gateway, Static Web Hosting, CloudWatch Monitoring), chạy Load Test 3 lớp, viết & chạy `Testing/kiemthu.sh`, `Testing/kiemthu_week2.sh`, `Testing/dr_drill_pitr.sh`, `Testing/kiemthu_week3.sh`, `Testing/demo_06_bao_mat_phuc_hoi.py`, `Testing/demo_07_load_test_dr_drill.py`, quay Video Demo, thống kê chi phí, thực hiện Cleanup & chụp toàn bộ 52 ảnh minh chứng (4 tuần) |
| Môi trường AWS | AWS Academy, Account ID `4961-4795-0597`, cố định Region `us-east-1` (US East - N. Virginia) |
| Quyền IAM & Tags | Dùng sẵn `LabRole` (không tạo IAM User/Role mới); Resource Tags `Project=FaceAttendance`, `Owner=24110184-24110196` |
| Sơ đồ kiến trúc | [docs/architecture-diagram.png](https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/docs/architecture-diagram.png) (nguồn: [docs/architecture-diagram.drawio](https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/docs/architecture-diagram.drawio)) |
| Video Demo hoàn chỉnh | https://drive.google.com/file/d/13UlizIpVzMa0TUmBru4waXVGz94NHdut/view?usp=drivesdk (`08 phút 26 giây`, 1280×720, mở quyền xem công khai) |

### Bảng tổng hợp hoàn thành 4 Yêu cầu nâng cao

| # | Yêu cầu nâng cao | Giải pháp triển khai | Kết quả thực đo & Bằng chứng |
| :---: | :--- | :--- | :--- |
| 1 | **Event-driven pipeline + CloudWatch Metrics & Alarm** | S3 Event (`enroll/`, `uploads/`) gọi Lambda trong vài giây; `FaceAttendance-Match` đẩy 5 Custom Metrics (`FaceAttendance`); CloudFormation `iac/cloudwatch-monitoring.yaml` tạo 2 Alarm + Dashboard | Đủ 5/5 Custom Metrics (tổng + 3 lớp); `FaceAttendance-MatchFailures-Alarm` kích hoạt thật `In alarm` (24/12 & 31/12) rồi tự hồi `OK`; đặt Log Retention 14 ngày |
| 2 | **Bảo mật & Quyền riêng tư (KMS CMK + Consent + Xóa đồng bộ)** | Mã hóa 2 bảng DynamoDB bằng KMS CMK `face-attendance-key`; S3 bucket ảnh giữ Private (`Block Public Access = ON`) + SSE-S3; sổ Consent 12 người (10 mẫu ẩn danh); xóa đồng bộ 3 dịch vụ (`action=delete`) | Rà soát bảo mật `8/8 PASS`; kiểm thử xóa SV `24110002` còn `0/0/0/0` ở cả 3 dịch vụ; toàn bộ dữ liệu sinh trắc đã được xóa sạch sau khi quay Video Demo |
| 3 | **Scale `>= 3` collections + Load Test `>= 30 ảnh/phút`** | 3 Rekognition Collections (`class-01`, `class-02`, `class-03`) qua CloudFormation; script đa luồng `Testing/load_test_week3.py` | **Đính chính rõ số liệu:** bộ ảnh mẫu đã đăng ký sẵn gồm **`11 / 7 / 5`** ảnh (`class-01 / class-02 / class-03`, tổng 23 mặt `<= 50`); số ảnh gửi lên để kiểm thử tải gồm **`12 / 12 / 12`** (**tổng 36 ảnh**) trong **53,47s** → **40,39 ảnh/phút**, **Accuracy 100% (36/36)**, avg latency `2.220,8 ms`, p95 `3.221,7 ms` |
| 4 | **DR Drill bằng DynamoDB PITR + RPO/RTO** | Bật PITR 35 ngày trên 2 bảng DynamoDB; diễn tập bằng `Testing/dr_drill_pitr.sh` dùng bản ghi giả lập định danh riêng không ảnh hưởng dữ liệu gốc | Khôi phục `FaceAttendance-Records-Restored` khớp **49/49 bản ghi (100%)**, **RPO = 2,76 giây**, **RTO = 180,84 giây (~3 phút)**, dữ liệu gốc nguyên vẹn; đã xóa bảng tạm |

## 2. Kiểm thử tổng thể, bảo mật và giám sát trước khi dọn tài nguyên (Ngày 31/12/2026)

Trước khi tiến hành quay demo và dọn tài nguyên cuối đợt, nhóm thực hiện rà soát tổng thể toàn bộ hệ thống trên AWS (`us-east-1`):

1. **Kiểm thử tự động cuối đợt (`Testing/kiemthu_week3.sh`):** Đạt **14/14 PASS** (`0 FAIL`, `0 BLOCKED`), xác nhận 3 Collection, 3 Lambda, S3 triggers, 5 Custom Metrics, Alarms, Load Test, DR Drill và việc đã dọn sạch bảng phục hồi tạm cùng dữ liệu test `2099-*`.
   - Minh chứng: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week4/overall_testing.png
2. **Xác minh giao diện Website tĩnh (`face-attendance-web-hcmute`):** Truy vấn trực tiếp lớp `class-01` ngày `31/12/2026`, giao diện hiển thị đầy đủ **3 bản ghi điểm danh** (`24110004`, `24110005`, `24110010`) với độ tương đồng từ **99,99% đến 100,00%** (trung bình hiển thị **100,00%**, không lỗi CORS).
   - Minh chứng: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week4/website_attendance.png
3. **Rà soát cấu hình bảo mật & hạ tầng (`Testing/demo_06_bao_mat_phuc_hoi.py`):** Kiểm tra chỉ đọc 8 tiêu chí (S3 Block Public Access, Lambda `LabRole`, KMS CMK do khách hàng quản lý, mã hóa KMS chung 1 khóa cho 2 bảng DynamoDB, PITR 35 ngày, Tags `Project`/`Owner` trên S3/DynamoDB/KMS, 3 Collections, CloudFormation Stack) đạt **8/8 PASS (100%)**.
   - Mã nguồn script: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/Testing/demo_06_bao_mat_phuc_hoi.py
   - Minh chứng: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week4/security_verification.png
4. **Kiểm tra CloudWatch Dashboard, Alarm & Log Retention:**
   - Dashboard `FaceAttendance-Monitoring-Dashboard` hiển thị đồng bộ 4 nhóm biểu đồ nhận diện, độ trễ/độ tương đồng, theo từng lớp và thống kê Lambda.
     Minh chứng: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week4/cloudwatch_dashboard.png
   - Hai Alarm `FaceAttendance-MatchFailures-Alarm` và `FaceAttendance-LambdaErrors-Alarm` hoạt động ổn định với ngưỡng `>= 1` trong 1 phút *(cột Actions là `No actions` nên xác nhận cơ chế chuyển trạng thái cảnh báo nội bộ trên CloudWatch)*; lịch sử ngày `31/12/2026` ghi nhận `MatchFailures-Alarm` chuyển `OK → In alarm` lúc `09:26:15` & `10:01:15 (UTC)` và tự hồi `OK` lúc `09:32:15` & `10:07:15 (UTC)`.
     Minh chứng 2 Alarm: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week4/cloudwatch_alarms.png  
     Minh chứng lịch sử chuyển trạng thái: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week4/cloudwatch_alarm_history.png
   - Áp dụng tối ưu lưu trữ nhật ký: cả 3 CloudWatch Log Groups của 3 hàm Lambda đều được cấu hình **`RetentionDays = 14`** (thay vì *Never expire*).
     Minh chứng: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week4/cloudwatch_log_retention.png
5. **Đối chiếu lại báo cáo Load Test & DR Drill (`Testing/demo_07_load_test_dr_drill.py`):** Kiểm chứng độc lập file JSON Load Test (`40,39 ảnh/phút`, 36/36, avg `2.220,8 ms`, p95 `3.221,7 ms`) và log DR Drill (`49/49`, RPO `2,76s`, RTO `180,84s`) đạt **2/2 PASS**.
   - Mã nguồn script: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/Testing/demo_07_load_test_dr_drill.py
   - Minh chứng: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week4/load_test_dr_drill.png
6. **Kiểm thử tự động cục bộ (3 bộ unit test Python):** Cả 3 bộ kiểm thử cục bộ trên nhánh `main` đều đạt **100% PASS** (`Testing/test_match_metrics_local.py`: **5/5 PASS**, `Testing/test_load_test_local.py`: **3/3 PASS**, `Testing/test_cleanup_week4_local.py`: **5/5 PASS**).

## 3. Video Demo hệ thống & Tài liệu Phản biện / Hội đồng

- **Video Demo hoàn chỉnh (`08 phút 26 giây` <= 10 phút, 1280×720):** https://drive.google.com/file/d/13UlizIpVzMa0TUmBru4waXVGz94NHdut/view?usp=drivesdk
  - Thực hiện quay trực tiếp toàn bộ thao tác thực tế trên AWS Console (`4961-4795-0597`, `us-east-1`, ngày `31/12/2026`) và Website tĩnh **trước khi dọn tài nguyên**, bao gồm: đăng ký khuôn mặt (`enroll/class-01/`), upload ảnh nhóm đa khuôn mặt (`uploads/class-01/`), xem CloudWatch Logs & DynamoDB `Students`/`Records`, truy vấn Website, giám sát CloudWatch và chạy kiểm chứng bảo mật (`8/8 PASS`) cùng báo cáo Load Test & DR Drill (`2/2 PASS`).
  - Video đã được căn chỉnh tốc độ gọn mạch xuống `08:26` (tuân thủ nghiêm quy định `<= 10 phút`) và mở quyền chia sẻ công khai (*Anyone with the link can view*).
- **Kịch bản demo chi tiết:** https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/docs/demo-script.md
- **Tài liệu tối ưu chi phí & bộ 20 câu hỏi ôn Phản biện (`04/01`) / Hội đồng (`12/01`):** https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/docs/oral-defense-qa.md

## 4. Thống kê chi phí cuối đợt và tối ưu chi phí

### 4.1. Thống kê chi phí thực tế trước khi dọn tài nguyên

Nhóm trích xuất số liệu từ 3 góc nhìn trên tài khoản AWS Academy (`4961-4795-0597`) và ghi nhận tách bạch phạm vi từng nguồn (không cộng gộp giữa các báo cáo):

| Nguồn thống kê | Phạm vi đo | Giá trị thực đo | Minh chứng |
| :--- | :--- | :---: | :--- |
| **AWS Console Home (Cost & Usage)** | Chi phí phát sinh tháng 12/2026 (CloudWatch, KMS, Rekognition, S3, DynamoDB) | **`$1.56`** *(dự báo cuối tháng `$1.64`)* | https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week4/billing_overview.png |
| **AWS Cost Explorer** | Tổng chi phí toàn tài khoản trong kỳ báo cáo hiển thị *(đã loại Credit, chưa lọc theo Tag Project)* | **`$1.97`** *(TB `$0.28`/tháng)* | https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week4/cost_explorer.png |
| **AWS Academy Learner Lab Budget** | Ngân sách sử dụng của phiên Lab trên hạn mức `$50.00` | **Đã dùng `$1.60 / $50.00` (`3,2%`)**, còn lại **`$48.40`** | https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week4/learner_lab_budget.png |

### 4.2. Các biện pháp tối ưu chi phí đã áp dụng

1. **Kiến trúc 100% Serverless không đặt Lambda trong VPC:** Tránh hoàn toàn chi phí cố định của NAT Gateway (`~$32.40/tháng`) và không tốn chi phí EC2/RDS chạy chờ 24/7 (`~$28–$35/tháng`).
2. **DynamoDB `PAY_PER_REQUEST` (On-Demand):** Phù hợp tải điểm danh ngắn theo đầu tiết học, không lãng phí RCU/WCU nhàn rỗi.
3. **Tinh chỉnh Memory & Timeout riêng từng hàm Lambda:** Chỉ cấp `512 MB / 60s` cho `FaceAttendance-Match`; giữ `258 MB / 30s` cho `EnrollDelete` và `256 MB / 10s` cho `Query`.
4. **Cắt khuôn mặt trong RAM (`io.BytesIO`):** Không ghi ảnh cắt ngược lên S3, tiết kiệm phí S3 PUT/GET và triệt tiêu nguy cơ vòng lặp Lambda vô hạn.
5. **Đặt `RetentionDays = 14` cho cả 3 CloudWatch Log Groups:** Ngăn log tích lũy vô thời hạn.
6. **Tự động dọn dữ liệu thử nghiệm & bảng DR tạm:** Dọn sạch 36 ảnh/bản ghi `2099-*` sau Load Test và xóa bảng `FaceAttendance-Records-Restored` ngay sau DR Drill.
7. **Dọn toàn bộ tài nguyên & lên lịch hủy KMS CMK (7 ngày) sau khi chốt demo:** Chấm dứt phí duy trì `$1.00/tháng` của khóa KMS và các chi phí phát sinh dài hạn, kết hợp bấm **End Lab** sau mỗi phiên làm việc.

## 5. Dọn tài nguyên AWS và xóa 100% dữ liệu khuôn mặt (Ngày 01/01/2027)

Nhóm xây dựng công cụ tự động hóa an toàn **`Testing/cleanup_week4.py`** và wrapper **`Testing/cleanup_week4.sh`** (chặn sai Account ID `4961-4795-0597`, bảo toàn `LabRole` & stack hệ thống AWS Academy, mặc định `--dry-run`, hỗ trợ `--set-log-retention`, `--execute --confirm-delete-all` và `--verify` 10/10 tiêu chí), kèm bộ unit test cục bộ **`Testing/test_cleanup_week4_local.py`** (**5/5 PASS**):

- Mã nguồn công cụ cleanup & unit test:
  - https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/Testing/cleanup_week4.py
  - https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/Testing/cleanup_week4.sh
  - https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/Testing/test_cleanup_week4_local.py

### Trình tự thực hiện Cleanup trên AWS CloudShell (`01/01/2027`)

1. **Bước 1 – Kiểm kê chỉ đọc (`bash Testing/cleanup_week4.sh --dry-run` lúc `04:56:28Z`):** Xác nhận toàn bộ tài nguyên dự án đang tồn tại trước khi xóa (3 Collections `11/0/0`, bucket ảnh 22 object, bucket web 1 object, 2 bảng DynamoDB, 3 Lambda, 1 Pillow Layer, 1 REST API, 2 stack CloudFormation, 2 Alarm, 1 Dashboard, 3 Log Groups retention 14d và khóa KMS `Enabled`).
   - Minh chứng: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week4/cleanup_dry_run.png
2. **Bước 2 – Thực thi dọn sạch (`bash Testing/cleanup_week4.sh --execute --confirm-delete-all`):** Lần chạy đầu gặp `ValidationException` do bảng `FaceAttendance-Records` đang bật bảo vệ chống xóa (*Deletion Protection*); nhóm tắt tính năng bảo vệ chống xóa trên bảng rồi chạy lại script (tính năng idempotent tự bỏ qua các mục đã xóa trước đó, xóa hoàn tất `FaceAttendance-Records` và lên lịch hủy khóa KMS sau 7 ngày), xác minh ngay sau khi dọn đạt **10/10 PASS**.
   - Minh chứng: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week4/cleanup_execution.png
3. **Bước 3 – Xác minh độc lập sau cleanup (`bash Testing/cleanup_week4.sh --verify` lúc `05:02:05Z`):** Đạt **10/10 PASS, 0 FAIL** — xác nhận không còn bất kỳ ảnh/khuôn mặt mẫu nào trên Rekognition, S3 và DynamoDB theo đúng cam kết Consent.
   - Minh chứng: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week4/cleanup_verification.png
4. **Bước 4 – Xác minh khóa KMS trên Console:** Khóa `face-attendance-key` (`37b5c2a9-c93a-4e1f-9d8f-0d487a521d6c`) chuyển sang trạng thái **`Pending deletion`** (thời gian chờ bắt buộc 7 ngày của AWS KMS, dự kiến xóa vĩnh viễn ngày **`08/01/2027 UTC`**). Sau khi chụp ảnh xác nhận, nhóm bấm **End Lab**.
   - Minh chứng: https://github.com/24110184-Duy/aws-face-attendance-rekognition/blob/main/MinhChung/Week4/kms_pending_deletion.png

| Mã VC | Hạng mục xác minh hậu Cleanup (`--verify`) | Kết quả thực đo | Trạng thái |
| :---: | :--- | :--- | :---: |
| VC01 | Rekognition collections deleted (Consent) | `0/3 collections remaining` | PASS |
| VC02 | S3 buckets emptied & deleted | `0/2 buckets remaining` | PASS |
| VC03 | DynamoDB tables deleted | `0/3 tables remaining` | PASS |
| VC04 | Lambda functions deleted | `0/3 functions remaining` | PASS |
| VC05 | Lambda Pillow layer versions deleted | `0 layer versions remaining` | PASS |
| VC06 | API Gateway `FaceAttendance-API` deleted | `0 matching REST APIs remaining` | PASS |
| VC07 | CloudFormation stacks deleted | `0/2 project stacks remaining` | PASS |
| VC08 | CloudWatch alarms & dashboard deleted | `0 alarms, dashboard absent` | PASS |
| VC09 | Lambda CloudWatch Log Groups deleted | `0/3 log groups remaining` | PASS |
| VC10 | KMS CMK scheduled for deletion (7d) | `state=PendingDeletion (08/01/2027 UTC)` | PASS |

## 6. Worklog Tuần 4 và danh sách Commit rải đều (`30/12/2026 – 01/01/2027`)

| Thành viên | MSSV | Công việc đã thực hiện trong Tuần 4 | Số giờ |
| --- | :---: | :--- | :---: |
| Võ Lý Quốc Duy | 24110184 | Lập kế hoạch phân công Tuần 4; xây dựng công cụ tối ưu Log Retention & dọn tài nguyên an toàn (`Testing/cleanup_week4.py`, `Testing/cleanup_week4.sh`) kèm unit test cục bộ (`5/5 PASS`); viết kịch bản quay Video Demo (`docs/demo-script.md`) và tài liệu tối ưu chi phí + 20 câu hỏi ôn Phản biện/Hội đồng (`docs/oral-defense-qa.md`); đính chính số liệu Load Test (`11/7/5` mẫu đăng ký vs `12/12/12` ảnh tải); căn chỉnh Video Demo xuống `08:26` (`<= 10 phút`) và mở quyền chia sẻ công khai; chuẩn hóa minh chứng, merge nhánh `week4-final-cleanup-report` vào `main`, cập nhật `README.md` và tổng hợp Báo cáo Tuần 4. | 8.0 |
| Phạm Lê Phát Đạt | 24110196 | Chạy kiểm thử tổng thể cuối đợt `kiemthu_week3.sh` (`14/14 PASS`) và xác minh Website tĩnh; viết & chạy `Testing/demo_06_bao_mat_phuc_hoi.py` (`8/8 PASS`) và `Testing/demo_07_load_test_dr_drill.py` (`2/2 PASS`); cấu hình & xác minh Log Retention 14 ngày; quay Video Demo thao tác thực tế trên AWS Console/Web; thống kê chi phí trên AWS Console, Cost Explorer và Learner Lab (`$1.60/$50`); chạy `cleanup_week4.sh` (`--dry-run`, `--execute`, `--verify` `10/10 PASS`), xác minh KMS `Pending deletion`, đẩy 15 ảnh minh chứng `MinhChung/Week4/` lên GitHub và bấm End Lab. | 8.0 |

*(Tổng giờ đóng góp 4 tuần: **Võ Lý Quốc Duy: 32.0 giờ**, **Phạm Lê Phát Đạt: 32.0 giờ** — đảm bảo tối thiểu 8.0 giờ/tuần/sinh viên xuyên suốt cả 4 tuần.)*

### Các commit chính Tuần 4 trên nhánh `main` (rải đều ngày 30/12, 31/12 và 01/01)

- **[30/12 — Duy]** Công cụ dọn tài nguyên & tối ưu Log Retention (`Testing/cleanup_week4.py/.sh`), unit test cục bộ (`5/5 PASS`) và kịch bản demo (`docs/demo-script.md`): https://github.com/24110184-Duy/aws-face-attendance-rekognition/commit/4257d9b33909d544312ae0e85266b912c5b99835
- **[31/12 — Duy]** Tài liệu tối ưu chi phí & ôn tập Phản biện/Hội đồng (`docs/oral-defense-qa.md`), cập nhật kịch bản demo và đính chính số liệu Load Test (`11/7/5` vs `12/12/12`) trong `README.md`: https://github.com/24110184-Duy/aws-face-attendance-rekognition/commit/8c0801cd8bdab101f7bf0d5e20fbe4b81f77351d
- **[31/12 — Đạt]** Bộ 11 ảnh minh chứng kiểm thử tổng thể, bảo mật, giám sát, Log Retention và thống kê chi phí (`MinhChung/Week4/*`): https://github.com/24110184-Duy/aws-face-attendance-rekognition/commit/4049470ff136b2329dc3647ece5bc269eccc927a
- **[01/01 — Đạt]** Bộ 4 ảnh minh chứng kiểm kê, thực thi & xác minh hậu Cleanup (`10/10 PASS`) và trạng thái KMS `Pending deletion`: https://github.com/24110184-Duy/aws-face-attendance-rekognition/commit/11e882ea6a19b245fa9df0cc8cae8fa06808820c
- **[01/01 — Đạt]** Mã nguồn 2 script kiểm tra chỉ đọc phục vụ demo (`Testing/demo_06_bao_mat_phuc_hoi.py`, `Testing/demo_07_load_test_dr_drill.py`): https://github.com/24110184-Duy/aws-face-attendance-rekognition/commit/40d40bdb5ceeff4d3e5b63cb764b48241b863bd7
- **[01/01 — Duy]** Chuẩn hóa tên file `kms_pending_deletion.png` và định dạng dòng `LF` cho 2 script mới: https://github.com/24110184-Duy/aws-face-attendance-rekognition/commit/bfe9fffdcca313e6fa7e5f8ee0cc846ab1935792
- **[01/01 — Duy]** Merge toàn bộ mã nguồn, tài liệu và 15 ảnh minh chứng Tuần 4 vào nhánh `main`: https://github.com/24110184-Duy/aws-face-attendance-rekognition/commit/6e907735769cd95581537e39cda2d81b39d33c93

## 7. Đánh giá tổng kết và hướng mở rộng

- **Kết quả đạt được:** Hệ thống hoàn thành 100% yêu cầu cơ bản và cả 4 yêu cầu nâng cao (Event-driven + CloudWatch Metrics/Alarm, KMS CMK + Consent + xóa đồng bộ 3 nơi, Load Test 3 lớp đạt `40,39 ảnh/phút` với 100% accuracy, và DR Drill PITR đạt RPO `2,76s` / RTO `180,84s`), giữ tổng chi phí cực thấp (`$1.60 / $50.00` Learner Lab) và đã xóa sạch 100% dữ liệu khuôn mặt & tài nguyên AWS sau khi hoàn thành demo.
- **Hướng phát triển cho môi trường thực tế:** Tích hợp xác thực giảng viên qua **Amazon Cognito** + API Gateway Authorizer; tách riêng 3 IAM Role theo nguyên tắc **Least Privilege**; bổ sung chống giả mạo ảnh (**Amazon Rekognition Face Liveness**); và phân phối Web tĩnh qua **Amazon CloudFront + OAC** hỗ trợ HTTPS.

## 8. AI hỗ trợ

- **Võ Lý Quốc Duy (`24110184`):** Sử dụng Gemini hỗ trợ rà soát logic các chế độ an toàn (`--dry-run`, `--set-log-retention`, `--execute`, `--verify`) trong `Testing/cleanup_week4.py`, góp ý cấu trúc bộ câu hỏi ôn Phản biện/Hội đồng trong `docs/oral-defense-qa.md`, kiểm tra thời lượng Video Demo và rà soát đối chiếu số liệu, liên kết minh chứng khi tổng hợp Báo cáo Tuần 4.
- **Phạm Lê Phát Đạt (`24110196`):** Sử dụng AI hỗ trợ rà soát cú pháp hai script kiểm tra chỉ đọc (`Testing/demo_06_bao_mat_phuc_hoi.py`, `Testing/demo_07_load_test_dr_drill.py`), hỗ trợ xử lý lỗi `ValidationException` (Deletion Protection của DynamoDB khi cleanup) và rà soát câu chữ phần báo cáo chi phí & dọn tài nguyên. Toàn bộ thao tác kiểm thử, quay Video Demo, thống kê chi phí và thực thi Cleanup đều do sinh viên trực tiếp thực hiện và kiểm chứng trên AWS Academy (`4961-4795-0597`, `us-east-1`).
