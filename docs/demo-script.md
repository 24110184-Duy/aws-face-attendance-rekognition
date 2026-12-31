# Kịch bản Quay Video Demo Hệ Thống (Tối đa 10 phút)

- **Đề tài:** Student Attendance via Face Recognition with Amazon Rekognition (Group: AI/ML)
- **Nhóm:** Võ Lý Quốc Duy (`24110184`) & Phạm Lê Phát Đạt (`24110196`)
- **Môi trường AWS:** AWS Academy | Account ID: `4961-4795-0597` | Region: `us-east-1`
- **Mục tiêu thời lượng:** **7 phút 30 giây – 8 phút 30 giây** *(an toàn dưới mức tối đa 10 phút theo quy định)*

---

## 1. Chuẩn bị trước khi bấm quay (Checklist)

1. **KHÔNG chạy `cleanup_week4.sh --execute` trước khi chốt xong video!**
2. Mở sẵn các tab trình duyệt sạch (ẩn bookmark cá nhân, zoom 100%, độ phân giải 1080p):
   - Tab 1: Sơ đồ kiến trúc `docs/architecture-diagram.png` & trang chủ GitHub repo.
   - Tab 2: AWS S3 Bucket `face-attendance-images-hcmute` (mở sẵn `enroll/class-01/` và `uploads/class-01/`).
   - Tab 3: AWS Lambda (`FaceAttendance-EnrollDelete`, `FaceAttendance-Match`, `FaceAttendance-Query`) & CloudWatch Log Group.
   - Tab 4: Amazon DynamoDB (`FaceAttendance-Students`, `FaceAttendance-Records` — tab Backups thấy PITR = On).
   - Tab 5: Giao diện Website tĩnh trên `face-attendance-web-hcmute`.
   - Tab 6: CloudWatch Alarms (`FaceAttendance-MatchFailures-Alarm`) & Dashboard (`FaceAttendance-Monitoring-Dashboard`).
   - Tab 7: AWS Cost & Usage / Billing Dashboard + AWS CloudShell.
3. Kiểm tra khung hình thấy rõ **Account ID (`4961-4795-0597`)**, **Region (`us-east-1`)** và **ngày giờ**; không chiếu ảnh mặt thật chưa được đồng ý.

---

## 2. Phân bổ kịch bản chi tiết từng phút

> **Cách quay thống nhất:** Quay liền mạch **1 video duy nhất (~7p30 – 8p30, tuyệt đối `<= 10 phút`)** theo đúng thứ tự các phân đoạn bên dưới (Đạt quay trực tiếp trên máy có phiên AWS Console/Web đang chạy, hoặc 2 thành viên chia nhau thuyết minh theo từng đoạn).

| Thời gian | Màn hình hiển thị | Nội dung thuyết minh & thao tác trực tiếp |
| :---: | :--- | :--- |
| **00:00 – 00:45** *(45s)* | Trang chủ GitHub `README.md` | Giới thiệu đề tài *Student Attendance via Face Recognition with Amazon Rekognition*, 2 thành viên nhóm (`24110184` Võ Lý Quốc Duy & `24110196` Phạm Lê Phát Đạt), GVHD Huỳnh Xuân Phụng, môi trường AWS Academy (`4961-4795-0597`, `us-east-1`, `LabRole`) và tổng quan 4 yêu cầu nâng cao đã hoàn thành. |
| **00:45 – 02:00** *(1p 15s)* | `docs/architecture-diagram.png` + lướt nhanh `lambdas/` & `iac/cloudwatch-monitoring.yaml` | Giải thích kiến trúc Serverless 3 luồng (Enroll/Delete, Event-driven Match, Query/Web); nêu lý do **không đặt Lambda trong VPC** (tránh NAT Gateway tốn ~$32/tháng & tăng độ trễ); nêu schema 2 bảng DynamoDB mã hóa **KMS CMK** + bật **PITR**, và nguyên tắc **Consent** (chỉ dùng ảnh đồng thuận/ẩn danh `<= 50` mặt, không đẩy lên GitHub). |
| **02:00 – 03:50** *(1p 50s)* | S3 `uploads/class-01/` → CloudWatch Logs → DynamoDB → Website tĩnh | Demo luồng điểm danh thực tế: tải ảnh nhóm nhiều khuôn mặt lên `uploads/class-01/` → mở CloudWatch Log thấy `MATCH_SUMMARY` (xử lý EXIF, cắt từng mặt trong RAM bằng Pillow, đối chiếu Rekognition `>= 85%`) → mở bảng `FaceAttendance-Records` thấy bản ghi mới → mở **Website tĩnh** chọn lớp & ngày hiển thị danh sách nhiều sinh viên (không lỗi CORS). |
| **03:50 – 04:50** *(1p 00s)* | Lambda `FaceAttendance-EnrollDelete` (tab Test) + S3 Permissions + KMS | Demo quyền rút đồng thuận: chạy test event xóa 1 sinh viên mẫu (`action=delete`) → giải thích cơ chế xóa đồng bộ 3 dịch vụ (Rekognition `DeleteFaces`, S3, 2 bảng DynamoDB). Cho xem nhanh bucket ảnh giữ **Block Public Access = ON** và khóa KMS `face-attendance-key`. |
| **04:50 – 06:05** *(1p 15s)* | CloudFormation Stack → CloudWatch Alarms → Dashboard | Cho xem stack IaC `FaceAttendance-Monitoring` (`CREATE_COMPLETE`), 5 Custom Metrics namespace `FaceAttendance` (tổng + từng lớp `class-01..03`), lịch sử `FaceAttendance-MatchFailures-Alarm` đã kích hoạt **`In alarm`** khi có lỗi nhận diện, và 4 biểu đồ trên `FaceAttendance-Monitoring-Dashboard`. |
| **06:05 – 07:20** *(1p 15s)* | Ảnh kết quả Load Test (`11_load_test_cli_report.png`), DR Drill (`16_dr_drill_final_report_rpo_rto.png`) & `17_week3_final_test_result.png` | Trình bày số liệu thực đo:<br>• **Load Test 3 lớp song song:** từ bộ ảnh mẫu đăng ký sẵn **`11 / 7 / 5`** ở `class-01..03`, gửi tải kiểm thử **`12 / 12 / 12` (tổng 36 ảnh)** trong `53,47s` → **40,39 ảnh/phút** (`>= 30`), **Accuracy 100%**, latency TB `2.220,8 ms` (p95 `3.221,7 ms`).<br>• **DR Drill PITR:** khôi phục bảng `FaceAttendance-Records-Restored` khớp **49/49 (100%)**, **RPO = 2,76 giây**, **RTO = 180,84 giây (~3 phút)**, sau đó đã xóa bảng tạm.<br>• Kiểm thử tự động Tuần 3 đạt **14/14 PASS**. |
| **07:20 – 08:30** *(1p 10s)* | AWS Billing / Cost Dashboard + CloudShell `cleanup_week4.sh` | Báo cáo tổng chi phí thực tế cuối đợt (thấp nhờ Serverless & Pay-per-request), các biện pháp tối ưu chi phí (không NAT Gateway, đặt Log Retention 14 ngày, xóa bảng tạm), giới thiệu `Testing/cleanup_week4.sh` (`--dry-run`, `--execute`, `--verify`) đảm bảo xóa sạch 100% dữ liệu khuôn mặt & tài nguyên sau chấm điểm, và lời cảm ơn. |

---

## 3. Hậu kỳ & Chia sẻ Link (sau khi quay xong)

1. Kiểm tra lại tổng thời lượng video: bắt buộc **`<= 10:00`**.
2. Kiểm tra âm thanh nghe rõ, không bị rè hoặc nhỏ tiếng giữa 2 thành viên.
3. Upload video lên:
   - **YouTube** chế độ **Unlisted (Không công khai)** *(khuyến nghị — xem mượt, không cần tải)*, **hoặc**
   - **Google Drive** bật quyền **Anyone with the link → Viewer**.
4. Mở link bằng **cửa sổ Ẩn danh (Incognito)** xác nhận giảng viên xem trực tiếp được không cần xin quyền, sau đó gửi link để gắn vào `docs/BaoCaoTuan4.md` và `README.md`.
5. **Chỉ sau khi bước 4 đã xác nhận xong**, Đạt mới chạy `bash Testing/cleanup_week4.sh --execute --confirm-delete-all` để dọn sạch toàn bộ dữ liệu & tài nguyên trên AWS!
