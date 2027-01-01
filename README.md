# Student Attendance via Face Recognition with Amazon Rekognition

Đồ án môn **Điện toán đám mây (Cloud Computing)** - Đợt 2, HK1 2026-2027 (Nhóm chủ đề: AI/ML).

- **Giảng viên hướng dẫn:** Huỳnh Xuân Phụng
- **Môi trường triển khai:** AWS Academy | Account ID: `4961-4795-0597` | Region: `us-east-1` | IAM: `LabRole`
- **Resource Tags:** `Project=FaceAttendance`, `Owner=24110184-24110196`
- **Video Demo hoàn chỉnh (`08:26` <= 10 phút):** https://drive.google.com/file/d/13UlizIpVzMa0TUmBru4waXVGz94NHdut/view?usp=drivesdk

## Thành viên nhóm

| Thành viên | MSSV | Phụ trách chính |
| :--- | :---: | :--- |
| Võ Lý Quốc Duy | `24110184` | Phần B (Nhóm trưởng): Thiết kế kiến trúc & schema DynamoDB, vẽ sơ đồ, viết 3 hàm Lambda (`lambdas/`) + CloudWatch Custom Metrics, viết CloudFormation IaC (`iac/`), giao diện web tĩnh (`web/index.html`), script Load Test (`Testing/load_test_week3.py`), công cụ Cleanup (`Testing/cleanup_week4.py/.sh`) & 3 bộ unit test cục bộ, tài liệu tối ưu chi phí & ôn phản biện, quy trình Consent/xóa dữ liệu, quản lý GitHub và tổng hợp báo cáo |
| Phạm Lê Phát Đạt | `24110196` | Phần A: Triển khai & vận hành hạ tầng AWS (S3, KMS, DynamoDB PITR, Rekognition Collections, Pillow Layer, Lambda, S3 Triggers, API Gateway, Static Web Hosting, CloudWatch Monitoring), chạy Load Test & DR Drill PITR, viết & chạy các script kiểm thử (`kiemthu.sh`, `kiemthu_week2.sh`, `dr_drill_pitr.sh`, `kiemthu_week3.sh`, `demo_06_bao_mat_phuc_hoi.py`, `demo_07_load_test_dr_drill.py`), quay Video Demo, thống kê chi phí, thực hiện Cleanup & chụp ảnh minh chứng |

## Kiến trúc tổng quan

Hệ thống được thiết kế theo mô hình Serverless hoàn toàn trên AWS với 3 luồng chính:
1. **Đăng ký & xóa khuôn mặt mẫu:** Ảnh sinh viên tải lên `enroll/` (Private) kích hoạt Lambda `FaceAttendance-EnrollDelete` lưu thông tin vào DynamoDB (`FaceAttendance-Students`) và đánh chỉ mục khuôn mặt trên Amazon Rekognition (`IndexFaces` / `DeleteFaces`). Hỗ trợ xóa đồng bộ trên 3 dịch vụ khi thu hồi đồng thuận.
2. **Điểm danh tự động & Giám sát:** Ảnh lớp học tải lên `uploads/class-01..03/` kích hoạt Lambda `FaceAttendance-Match` (gắn `FaceAttendance-Pillow` Layer) gọi Rekognition nhận diện nhiều khuôn mặt (`DetectFaces`, `SearchFacesByImage`), ghi kết quả vào DynamoDB (`FaceAttendance-Records`) và phát 5 Custom Metrics lên CloudWatch (kèm Alarm và Dashboard triển khai qua CloudFormation).
3. **Tra cứu kết quả:** Giao diện web tĩnh trên S3 (`face-attendance-web-hcmute`) gọi API Gateway (`FaceAttendance-API`) và Lambda `FaceAttendance-Query` để đọc lịch sử điểm danh từ DynamoDB.

![Sơ đồ kiến trúc hệ thống](docs/architecture-diagram.png)

## Cấu trúc thư mục

```text
aws-face-attendance-rekognition/
├── docs/
│   ├── architecture-diagram.drawio  # File nguồn sơ đồ kiến trúc (Draw.io)
│   ├── architecture-diagram.png     # Ảnh xuất sơ đồ kiến trúc
│   ├── BaoCaoTuan2.md               # Báo cáo tiến độ Tuần 2 (Markdown)
│   ├── BaoCaoTuan3.md               # Báo cáo tiến độ Tuần 3 (Markdown)
│   ├── BaoCaoTuan4.md               # Báo cáo tiến độ Tuần 4 & Tổng kết đồ án (Markdown)
│   ├── demo-script.md               # Kịch bản quay Video Demo (<= 10 phút)
│   └── oral-defense-qa.md           # Tài liệu tối ưu chi phí & ôn tập Phản biện / Hội đồng
├── iac/
│   └── cloudwatch-monitoring.yaml   # CloudFormation tạo 2 CloudWatch Alarms & Dashboard
├── lambdas/
│   ├── enroll_delete/
│   │   └── lambda_function.py       # Hàm FaceAttendance-EnrollDelete
│   ├── attendance_match/
│   │   └── lambda_function.py       # Hàm FaceAttendance-Match (Pillow + Rekognition + CloudWatch Metrics)
│   └── query_attendance/
│       └── lambda_function.py       # Hàm FaceAttendance-Query (API Gateway + CORS)
├── web/
│   └── index.html                   # Giao diện web tĩnh tra cứu điểm danh
├── MinhChung/
│   ├── Week1/                       # Ảnh minh chứng hạ tầng nền Tuần 1 (4 ảnh)
│   ├── Week2/                       # Ảnh minh chứng triển khai & kiểm thử Tuần 2 (16 ảnh)
│   ├── Week3/                       # Ảnh minh chứng đa mặt, CloudWatch, Load Test & DR Drill Tuần 3 (17 ảnh)
│   └── Week4/                       # Ảnh minh chứng tổng kiểm thử, chi phí & hậu Cleanup Tuần 4 (15 ảnh)
├── Testing/
│   ├── kiemthu.sh                   # Script kiểm thử hạ tầng nền Tuần 1 (6/6 PASS)
│   ├── kiemthu_week2.sh             # Script kiểm thử end-to-end Tuần 2 (15/15 PASS)
│   ├── test_match_metrics_local.py  # Unit test cục bộ CloudWatch Metrics & CFN IaC (5/5 PASS)
│   ├── load_test_week3.py           # Script Load Test song song 3 lớp >= 30 ảnh/phút
│   ├── test_load_test_local.py      # Unit test cục bộ Load Test & cleanup (3/3 PASS)
│   ├── dr_drill_pitr.sh             # Script diễn tập phục hồi DynamoDB PITR (đo RPO/RTO)
│   ├── kiemthu_week3.sh             # Script kiểm thử tổng hợp Tuần 3 chỉ đọc (14/14 PASS)
│   ├── demo_06_bao_mat_phuc_hoi.py  # Script rà soát cấu hình bảo mật & PITR chỉ đọc (8/8 PASS)
│   ├── demo_07_load_test_dr_drill.py# Script đối chiếu kết quả Load Test & DR Drill (2/2 PASS)
│   ├── cleanup_week4.py             # Công cụ tối ưu Log Retention, dọn tài nguyên & xác minh (10/10)
│   ├── cleanup_week4.sh             # Wrapper chạy cleanup_week4.py trên AWS CloudShell
│   └── test_cleanup_week4_local.py  # Unit test cục bộ cho cleanup & log retention (5/5 PASS)
└── README.md
```

## Tiến độ Tuần 1

- **Amazon S3:** Khởi tạo 2 bucket `face-attendance-images-hcmute` (`enroll/`, `uploads/class-01..03/`) và `face-attendance-web-hcmute`, bật Block Public Access và mã hóa SSE-S3.
- **AWS KMS (CMK):** Tạo khóa `face-attendance-key` (`37b5c2a9-c93a-4e1f-9d8f-0d487a521d6c`) để mã hóa dữ liệu DynamoDB.
- **Amazon DynamoDB:** Tạo 2 bảng `FaceAttendance-Students` và `FaceAttendance-Records`, tích hợp mã hóa KMS CMK và bật Point-in-Time Recovery (PITR).
- **Kiểm thử tự động:** Chạy script `Testing/kiemthu.sh` trên AWS CloudShell đạt **6/6 hạng mục PASS**.

## Tiến độ Tuần 2

- **Amazon Rekognition:** Triển khai CloudFormation stack `FaceAttendance-Collections` khởi tạo 3 Collections `class-01`, `class-02`, `class-03`.
- **AWS Lambda & Pillow Layer:** Build `FaceAttendance-Pillow` Layer (Python 3.12, `x86_64`) và triển khai 3 hàm Lambda (`FaceAttendance-EnrollDelete`, `FaceAttendance-Match`, `FaceAttendance-Query`) dùng `LabRole`.
- **S3 Event Notifications:** Cấu hình 2 sự kiện tự động trên `face-attendance-images-hcmute` (`enroll/` → EnrollDelete, `uploads/` → Match), giữ nguyên Block Public Access = ON.
- **API Gateway & Web tĩnh:** Triển khai REST API `FaceAttendance-API` (`GET /attendance`, `OPTIONS`, CORS, stage `dev`) và Static Website Hosting trên `face-attendance-web-hcmute` với `web/index.html`.
- **Kiểm thử tự động & thực tế:** Đăng ký & nhận diện thành công trên `class-01#2026-12-18` (độ khớp **99,96%**), hiển thị trên giao diện Web; chạy `Testing/kiemthu_week2.sh` đạt **15/15 PASS** (0 FAIL/BLOCKED).
- **Báo cáo chi tiết:** Xem [`docs/BaoCaoTuan2.md`](docs/BaoCaoTuan2.md).

## Tiến độ Tuần 3

- **Kiểm thử đa khuôn mặt & Xóa đồng bộ 3 dịch vụ:** Enroll 12 ảnh mẫu vào `class-01`, nhận diện ảnh nhóm khớp **4 sinh viên cùng lúc** (độ khớp 100%, Website hiển thị đầy đủ 5 SV buổi `18/12` đạt 99,99% TB); kiểm thử xóa đồng bộ sinh viên mẫu `24110002` xác nhận mất sạch trên Rekognition (`0`), S3 (`0`), `FaceAttendance-Students` (`null`) và `FaceAttendance-Records` (`0`).
- **CloudWatch Monitoring & IaC:** Nâng cấp `FaceAttendance-Match` đẩy đủ **5/5 Custom Metrics** (`FacesDetected`, `FacesMatched`, `MatchFailures`, `MatchLatencyMs`, `AverageConfidence` — tổng & từng lớp); triển khai stack CloudFormation `FaceAttendance-Monitoring` (`iac/cloudwatch-monitoring.yaml`) đạt `CREATE_COMPLETE`; kích hoạt thực tế `FaceAttendance-MatchFailures-Alarm` sang trạng thái **`In alarm`** và theo dõi trên `FaceAttendance-Monitoring-Dashboard`.
- **Load Test 3 lớp song song (`>= 30 ảnh/phút`):** Chạy `Testing/load_test_week3.py` sử dụng bộ ảnh mẫu đăng ký sẵn **`11 / 7 / 5`** (`class-01 / class-02 / class-03`), gửi tải kiểm thử **`12 / 12 / 12`** (**tổng 36 ảnh**) trong **53,47 giây** → đạt **40,39 ảnh/phút**, **Accuracy 100,00% (36/36)**, độ tương đồng TB **98,91%**, độ trễ E2E trung bình **2.220,8 ms** (p95: `3.221,7 ms`, max: `3.562,0 ms`), 0 lỗi và đã dọn sạch dữ liệu tạm (`S3=0`, `DynamoDB=0`).
- **Diễn tập phục hồi DR Drill (DynamoDB PITR):** Chạy `Testing/dr_drill_pitr.sh` mô phỏng xóa 1 bản ghi thử nghiệm mà không ảnh hưởng 48 bản ghi gốc, khôi phục sang `FaceAttendance-Records-Restored` khớp **49/49 (100%)** với **RPO = 2,76 giây** và **RTO = 180,84 giây (~3 phút)**, sau đó xóa sạch bảng tạm.
- **Kiểm thử tự động Tuần 3:** Chạy `Testing/kiemthu_week3.sh` trên CloudShell đạt **14/14 PASS (100%)** (0 FAIL, 0 BLOCKED), kèm 17 ảnh minh chứng trong `MinhChung/Week3/`.
- **Báo cáo chi tiết:** Xem [`docs/BaoCaoTuan3.md`](docs/BaoCaoTuan3.md).

## Tiến độ Tuần 4 (Chốt đồ án)

- **Kiểm thử tổng thể & Bảo mật trước khi dọn:** Chạy lại `kiemthu_week3.sh` (**14/14 PASS**), rà soát bảo mật & hạ tầng `Testing/demo_06_bao_mat_phuc_hoi.py` (**8/8 PASS**), đối chiếu Load Test & DR Drill `Testing/demo_07_load_test_dr_drill.py` (**2/2 PASS**), xác minh Website tĩnh (`3` SV ngày `31/12/2026`, độ khớp 99,99%–100%), và cấu hình **`RetentionDays = 14`** cho cả 3 CloudWatch Log Groups.
- **Video Demo hoàn chỉnh (`08:26` <= 10 phút):** Quay trực tiếp toàn bộ thao tác trên AWS Console & Website tĩnh trước khi cleanup — xem tại https://drive.google.com/file/d/13UlizIpVzMa0TUmBru4waXVGz94NHdut/view?usp=drivesdk (kịch bản: [`docs/demo-script.md`](docs/demo-script.md), tài liệu ôn Phản biện/Hội đồng: [`docs/oral-defense-qa.md`](docs/oral-defense-qa.md)).
- **Thống kê & Tối ưu chi phí cuối đợt:** Chi phí tháng 12 trên AWS Console **`$1.56`** (dự báo `$1.64`); Cost Explorer kỳ báo cáo (loại Credit) **`$1.97`**; AWS Academy Learner Lab đã sử dụng **`$1.60 / $50.00` (`3,2%`)**, còn lại **`$48.40`**.
- **Dọn tài nguyên & Xóa 100% dữ liệu khuôn mặt:** Thực thi `Testing/cleanup_week4.sh` (`--dry-run` → `--execute` → `--verify` đạt **10/10 PASS, 0 FAIL**), khóa KMS `face-attendance-key` chuyển sang trạng thái **`Pending deletion`** (dự kiến xóa ngày `08/01/2027 UTC`), kèm 15 ảnh minh chứng trong `MinhChung/Week4/` và đã bấm **End Lab**.
- **Báo cáo tổng kết chi tiết:** Xem [`docs/BaoCaoTuan4.md`](docs/BaoCaoTuan4.md).
