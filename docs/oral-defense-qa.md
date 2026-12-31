# Tài Liệu Tối Ưu Chi Phí & Ôn Tập Phản Biện / Hội Đồng

- **Môn học:** Điện toán đám mây (Cloud Computing) – Đợt 2, HK1 2026–2027
- **Đề tài:** Student Attendance via Face Recognition with Amazon Rekognition (Group: AI/ML)
- **GVHD:** Huỳnh Xuân Phụng
- **Nhóm thực hiện:** Võ Lý Quốc Duy (`24110184` – Nhóm trưởng, Phần B) & Phạm Lê Phát Đạt (`24110196` – Phần A)
- **Môi trường AWS:** AWS Academy | Account ID: `4961-4795-0597` | Region: `us-east-1` | IAM: `LabRole`
- **Phục vụ các mốc:** Báo cáo Tuần 4 (`01/01`), Phản biện (`04/01`) và Hội đồng (`12/01`)

---

## 1. Bảng đối chiếu nhanh 4 Yêu cầu nâng cao & Số liệu thực đo

| # | Yêu cầu nâng cao | Giải pháp nhóm triển khai | Số liệu thực đo đã kiểm chứng |
| :-: | :--- | :--- | :--- |
| 1 | **Event-driven pipeline + CloudWatch Metrics & Alarm** | S3 Event (`enroll/`, `uploads/`) kích hoạt Lambda trong vài giây; `FaceAttendance-Match` đẩy 5 Custom Metrics (`FaceAttendance` namespace); CloudFormation `iac/cloudwatch-monitoring.yaml` dựng 2 Alarm + Dashboard | Đủ **5/5 Custom Metrics** (tổng + từng lớp `class-01..03`); `FaceAttendance-MatchFailures-Alarm` kích hoạt thật **`In alarm`** lúc `2026-12-24T09:49:53Z`; ảnh nhóm khớp **4/5 mặt (100% độ khớp)** |
| 2 | **Bảo mật & Quyền riêng tư (KMS CMK + Consent + Xóa đồng bộ)** | Mã hóa 2 bảng DynamoDB bằng **KMS CMK `face-attendance-key`** (`37b5c2a9-c93a-4e1f-9d8f-0d487a521d6c`); giữ bucket ảnh `Block Public Access = ON` + SSE-S3; sổ Consent 12 người (ẩn danh mã `24110001..24110010`); xóa đồng bộ 3 dịch vụ (`action=delete`) | Test xóa SV `24110002` qua `FaceAttendance-EnrollDelete`: còn lại **Rekognition = 0, S3 = 0, Students = 0, Records = 0**; không đẩy ảnh thật lên GitHub Public |
| 3 | **Scale `>= 3` collections + Load Test `>= 30 ảnh/phút`** | 3 Rekognition Collections (`class-01`, `class-02`, `class-03`) qua CloudFormation `FaceAttendance-Collections`; script `Testing/load_test_week3.py` dùng `ThreadPoolExecutor` (9 workers) | Bộ ảnh mẫu đăng ký sẵn: **`11 / 7 / 5`** (`class-01 / class-02 / class-03`). Gửi tải kiểm thử: **`12 / 12 / 12`** (**tổng 36 ảnh**) trong **53,47s** → **40,39 ảnh/phút** (`>= 30`); **Accuracy 100% (36/36)**, độ khớp TB **98,91%**, độ trễ E2E: `avg = 2.220,8 ms`, `p50 = 2.139,2 ms`, `p95 = 3.221,7 ms`, `max = 3.562,0 ms`, `0` lỗi |
| 4 | **DR Drill bằng DynamoDB PITR + RPO/RTO** | Bật PITR (35 ngày) trên 2 bảng DynamoDB; script `Testing/dr_drill_pitr.sh` chèn bản ghi giả lập định danh riêng, chốt mốc `T0`, xóa chỉ bản ghi thử nghiệm, khôi phục sang `FaceAttendance-Records-Restored` và đối chiếu từng item | Khớp **49/49 bản ghi (100,00%)** (`missing=0, extra=0, different=0`), 48 bản ghi gốc giữ nguyên vẹn; **RPO = 2,76 giây**, **RTO = 180,84 giây (~3 phút)**; đã xóa sạch bảng tạm |

> **Lưu ý đính chính số liệu Load Test (theo góp ý Tuần 3 của GVHD):**
> - **`11 / 7 / 5`** là **số lượng ảnh mẫu đã đăng ký sẵn (enrolled ground-truth pool)** trong 3 Collection `class-01`, `class-02`, `class-03` (tổng 23 khuôn mặt, nằm dưới giới hạn 50 mặt của đề tài).
> - **`12 / 12 / 12` (tổng 36 ảnh)** là **số lượt ảnh được script Load Test gửi lên `uploads/class-01..03/`** (luân phiên chọn từ bộ ảnh mẫu của từng lớp, gắn ngày giả lập `2099-01-01..2099-01-12` để mỗi lượt ghi độc lập không đè lên nhau và không chạm dữ liệu thật).

---

## 2. Phân tích Chi phí & Các biện pháp Tối ưu chi phí (Cost Optimization)

### 2.1. Mô hình định giá các dịch vụ AWS sử dụng (`us-east-1`)

Toàn bộ kiến trúc được xây dựng **100% Serverless (pay-per-use)** nên không phát sinh phí duy trì máy chủ 24/7 khi không có người dùng:

| Dịch vụ AWS | Đơn giá tham chiếu (`us-east-1`) | Mức sử dụng của đồ án (4 tuần) | Ghi chú chi phí |
| :--- | :--- | :--- | :--- |
| **Amazon Rekognition** | `~$1.00 / 1.000 ảnh` (`IndexFaces`, `DetectFaces`, `SearchFacesByImage`); lưu vector mặt `~$0.00001 / mặt / tháng` | Vài trăm lượt API (enroll, test đa mặt, load test 36 ảnh) & `<= 23` mặt lưu trữ | Rất nhỏ (~vài xu) |
| **AWS KMS (CMK)** | `$1.00 / khóa CMK / tháng` (tính theo tỷ lệ ngày tồn tại) + `$0.03 / 10.000` yêu cầu mã hóa | 1 khóa CMK (`face-attendance-key`) tồn tại trong ~3 tuần của đợt | **Thành phần chiếm tỷ trọng lớn nhất** (~$0,60–$0,75 trong tổng chi phí) |
| **Amazon DynamoDB** | On-Demand (`PAY_PER_REQUEST`): `$1.25 / triệu WRU`, `$0.25 / triệu RRU`; lưu trữ `$0.25 / GB-tháng`; PITR `$0.20 / GB-tháng` | Vài trăm lượt đọc/ghi, dung lượng `< 20 KB` | Gần như `$0.00` (chỉ tốn rất nhỏ nếu quên xóa bảng restore lớn) |
| **AWS Lambda** | Free tier: `1 triệu requests` & `400.000 GB-giây/tháng` (sau đó `$0.20 / 1M req`, `$0.0000166667 / GB-s`) | Vài trăm lượt gọi (`256–512 MB`, ~1–3s/lượt) | Gần như `$0.00` |
| **Amazon S3** | Standard: `$0.023 / GB-tháng`; `PUT $0.005 / 1.000 req`; `GET $0.0004 / 1.000 req` | Tổng ảnh `< 20 MB`, vài trăm requests | Gần như `$0.00` |
| **Amazon API Gateway** | REST API: `$3.50 / triệu requests` | Vài chục – vài trăm requests tra cứu | Gần như `$0.00` |
| **Amazon CloudWatch** | Custom Metrics: `$0.30 / metric / tháng` (10 metric đầu tiên Free Tier); Alarms: `$0.10 / alarm / tháng` (10 alarm đầu Free Tier); Logs ingestion `$0.50 / GB` | 20 chuỗi metric (5 tổng + 15 theo 3 lớp), 2 Alarm, 1 Dashboard, log `< 5 MB` | Nhỏ; giảm tối đa nhờ đặt Log Retention & xóa khi Cleanup |

> **Chi phí thực tế ghi nhận:** Tính đến cuối Tuần 3 (trên ảnh Console ngày `25/12/2026`), tổng chi phí phát sinh tích lũy của cả đợt chỉ ở mức **`~$0.65`** (chủ yếu do phí duy trì theo ngày của 1 khóa KMS CMK). Chi phí chốt cuối Tuần 4 sẽ được cập nhật chính xác từ ảnh AWS Billing/Cost Explorer trước khi nộp `docs/BaoCaoTuan4.md`.

### 2.2. So sánh với phương án truyền thống (trả lời câu hỏi "Tại sao tối ưu?")

| Phương án | Chi phí ước tính / tháng (`us-east-1`) | Nhược điểm so với kiến trúc nhóm |
| :--- | :---: | :--- |
| **Serverless không VPC (Kiến trúc nhóm)** | **~$1 – $2 / tháng** (với tải lớp học) | Chỉ trả tiền khi có ảnh tải lên; tự mở rộng khi nhiều lớp nộp ảnh cùng lúc |
| Đặt Lambda trong Private Subnet + **NAT Gateway** | **+$32.40 / tháng** (`$0.045/giờ`) + phí dữ liệu xử lý | Phải trả phí NAT Gateway cố định 24/7 chỉ để Lambda gọi ra Rekognition/DynamoDB (vốn là AWS public endpoints), lại tăng độ trễ và cold start |
| Dựng **EC2 (`t3.small`) + RDS (`db.t3.micro`)** chạy 24/7 | **~$28 – $35 / tháng** | Tốn tiền ngay cả ban đêm/cuối tuần không có tiết học; phải tự quản trị OS, patch, backup và auto-scaling |

### 2.3. 7 biện pháp tối ưu chi phí nhóm đã áp dụng thực tế
1. **Không đặt Lambda trong VPC:** Tránh hoàn toàn chi phí NAT Gateway (~`$32/tháng`) và Interface VPC Endpoints.
2. **DynamoDB chế độ `PAY_PER_REQUEST` (On-Demand):** Phù hợp lưu lượng điểm danh đột biến theo đầu giờ học rồi bằng 0 trong phần lớn thời gian, không lãng phí RCU/WCU cố định như Provisioned.
3. **Tinh chỉnh Memory & Timeout riêng từng hàm Lambda:** Chỉ cấp `512 MB / 60s` cho `FaceAttendance-Match` (xử lý Pillow + nhiều khuôn mặt); giữ mức nhẹ `258 MB / 30s` cho `EnrollDelete` và `256 MB / 10s` cho `Query`.
4. **Cắt khuôn mặt trong RAM (`io.BytesIO`), không ghi ảnh trung gian ra S3:** Giảm số lần S3 `PUT`/`GET`/`DELETE`, giảm dung lượng lưu trữ S3 và tránh tuyệt đối lỗi vòng lặp trigger vô hạn gây nổ chi phí Lambda.
5. **Đặt chính sách hết hạn Log (`CloudWatch Log Retention = 14 ngày`):** Tránh log mặc định *Never expire* phình to theo thời gian (`bash Testing/cleanup_week4.sh --set-log-retention 14`).
6. **Tự động dọn dữ liệu thử nghiệm & bảng DR tạm:** Cờ `--cleanup` trong `Testing/load_test_week3.py` xóa sạch 36 ảnh `2099-*` và 36 bản ghi test ngay sau Load Test; xóa bảng `FaceAttendance-Records-Restored` ngay sau khi chụp minh chứng DR Drill.
7. **Dọn toàn bộ tài nguyên cuối đợt & bấm End Lab sau mỗi phiên:** Chạy `Testing/cleanup_week4.sh --execute --confirm-delete-all` (gồm lên lịch hủy khóa KMS CMK 7 ngày để dừng hẳn phí `$1/tháng`) và xác minh 10/10 PASS với `--verify`.

---

## 3. Bản đồ cấu hình trên AWS Console (Ôn thao tác nhanh cho Phản biện)

Bảng này giúp cả hai thành viên trả lời ngay lập tức khi hội đồng hỏi *"Cấu hình X nằm ở màn hình nào trên AWS Console?"*:

| Dịch vụ | Đường dẫn trên AWS Console (`us-east-1`) | Thông số trọng tâm cần nhớ |
| :--- | :--- | :--- |
| **IAM (`LabRole`)** | *IAM → Roles → `LabRole`* | Không tạo IAM User/Role mới (quy định AWS Academy). Dùng chung `LabRole` cho cả 3 hàm Lambda và quyền đọc/ghi S3, Rekognition, DynamoDB, KMS, CloudWatch. |
| **Amazon S3 (Bucket ảnh)** | *S3 → `face-attendance-images-hcmute` → Permissions & Properties* | **Block all public access = ON**; Default encryption = **SSE-S3 (AES-256)**; **Properties → Event notifications** có 2 rule: prefix `enroll/` → `FaceAttendance-EnrollDelete`, prefix `uploads/` → `FaceAttendance-Match`. |
| **Amazon S3 (Bucket Web)** | *S3 → `face-attendance-web-hcmute` → Properties & Permissions* | Chỉ mở Public cho riêng bucket Web (tắt Block Public Access + gắn Bucket Policy `s3:GetObject`); bật **Properties → Static website hosting** (`index.html`). |
| **AWS KMS (CMK)** | *KMS → Customer managed keys → `face-attendance-key`* | Symmetric key (`37b5c2a9-c93a-4e1f-9d8f-0d487a521d6c`), gắn Tag `Project`/`Owner`. Key Policy cấp quyền cho `LabRole`. Khi dọn tài nguyên phải chọn **Schedule key deletion** (tối thiểu **7 ngày** → trạng thái `PendingDeletion`). |
| **Amazon DynamoDB** | *DynamoDB → Tables → `FaceAttendance-Students` / `FaceAttendance-Records`* | Capacity mode = **On-demand**; **Additional settings → Encryption at rest** chọn **KMS CMK** (`face-attendance-key`); tab **Backups → Point-in-time recovery (PITR) = On** (35 ngày), khôi phục bằng nút **Restore** hoặc CLI `restore-table-to-point-in-time`. |
| **Amazon Rekognition** | *CloudFormation → `FaceAttendance-Collections`* (hoặc CloudShell `aws rekognition list-collections`) | 3 Collection độc lập: `class-01`, `class-02`, `class-03`. Lưu đặc trưng khuôn mặt (vector/FaceId + `ExternalImageId = student_id`), không lưu lại ảnh gốc. |
| **AWS Lambda & Layer** | *Lambda → Functions / Layers* | Python 3.12 (`x86_64`), Role `LabRole`, **không gắn VPC**. Layer `FaceAttendance-Pillow` build trên Linux CloudShell (`python/...` trong file zip), chỉ gắn vào `FaceAttendance-Match`. Kiểm tra biến môi trường ở **Configuration → Environment variables** và Tags ở **Configuration → Tags**. |
| **API Gateway** | *API Gateway → `FaceAttendance-API` → Resources / Stages* | REST API với resource `/attendance`, method `GET` (bật **Lambda Proxy Integration** trỏ tới `FaceAttendance-Query`) + `OPTIONS` (**Enable CORS**), bấm **Deploy API** ra stage `dev` lấy **Invoke URL** dán vào `web/index.html`. |
| **CloudFormation & CloudWatch** | *CloudFormation → `FaceAttendance-Monitoring`* & *CloudWatch → Metrics / Alarms / Dashboards* | Stack tạo từ `iac/cloudwatch-monitoring.yaml`; xem Custom Metrics ở *CloudWatch → All metrics → `FaceAttendance`*; xem 2 Alarm (`MatchFailures >= 1`, `Errors >= 1`) ở *Alarms → All alarms*; xem 4 biểu đồ ở *Dashboards → `FaceAttendance-Monitoring-Dashboard`*. |

---

## 4. Giải thích sâu từng tệp mã nguồn chính (Phục vụ đọc code tại chỗ)

### 4.1. `lambdas/enroll_delete/lambda_function.py` (`FaceAttendance-EnrollDelete`)
- **2 nhánh xử lý trong `lambda_handler`:**
  1. **Nhánh xóa đồng bộ (`handle_delete`):** Nhận payload trực tiếp `{"action": "delete", "student_id": "...", "collection_id": "..."}` (hoặc `DELETE` qua API Gateway). Nếu bỏ trống `collection_id`, hàm tự query toàn bộ các lớp của sinh viên đó. Xóa đồng bộ trên **3 dịch vụ**:
     - *Rekognition:* Gộp cả `face_id` lưu trong `Students` lẫn kết quả phân trang `list_faces` khớp `ExternalImageId` → gọi `delete_faces` (đảm bảo không còn khuôn mặt mồ côi).
     - *S3:* Xóa tệp ảnh gốc tại `s3_enroll_key`.
     - *DynamoDB:* Xóa bản ghi trên `FaceAttendance-Students`, sau đó scan phân trang (`LastEvaluatedKey`) + `batch_writer()` xóa toàn bộ lịch sử điểm danh liên quan trên `FaceAttendance-Records`.
  2. **Nhánh đăng ký (`handle_enroll`):** Nhận S3 Event `ObjectCreated:*` từ `enroll/<class_id>/<student_id>_<HoTenKhongDau>.jpg`. Dùng `urllib.parse.unquote_plus(key)` giải mã tên file, `_format_full_name()` tách CamelCase (`VoLyQuocDuy` → `Vo Ly Quoc Duy`), gọi `index_faces` truyền `S3Object` trực tiếp (nên **không cần Pillow Layer**), đặt `MaxFaces=1` và `QualityFilter="AUTO"`. Nếu sinh viên đã tồn tại trước đó, hàm tự xóa `old_face_id` cũ sau khi index mặt mới thành công để tránh rác vector.

### 4.2. `lambdas/attendance_match/lambda_function.py` (`FaceAttendance-Match`)
- **Tại sao phải dùng `DetectFaces` + Pillow cắt từng mặt thay vì gọi thẳng `SearchFacesByImage` 1 lần?**
  - Vì `SearchFacesByImage` của Rekognition **chỉ nhận diện duy nhất khuôn mặt lớn nhất** trong ảnh. Ảnh lớp học có nhiều sinh viên bắt buộc phải gọi `DetectFaces` lấy danh sách `BoundingBox`, cắt từng mặt trong RAM (`BytesIO`, thêm padding `20%` ngang / `25%` dọc để giữ trọn cằm & trán), rồi mới gọi `SearchFacesByImage` cho từng khuôn mặt cắt ra.
- **Xử lý lỗi thực tế đã cài đặt sẵn:**
  - `ImageOps.exif_transpose(pil_img)`: Chuẩn hóa góc xoay ảnh chụp điện thoại trước khi gửi Rekognition để tọa độ `BoundingBox` khớp 1:1 với ảnh Pillow.
  - Tự nén/thu nhỏ JPEG xuống `<= 4.8 MB` (`MAX_REKOGNITION_BYTES = 4_800_000`) vì Rekognition giới hạn payload `Bytes` tối đa `5 MB`.
  - Khử trùng lặp theo `student_id` (giữ độ tương đồng `Similarity` cao nhất), bỏ qua sinh viên nếu `consent_status == "REVOKED"`.
- **Cơ chế đẩy CloudWatch Custom Metrics (`_publish_metrics`):**
  - Gửi 5 chỉ số (`FacesDetected`, `FacesMatched`, `MatchFailures`, `MatchLatencyMs`, `AverageConfidence`) ở **2 cấp đồng thời**: không dimension (để Alarm tổng bắt lỗi cả 3 lớp) và có `Dimension: ClassId` (để Dashboard vẽ riêng `class-01`, `class-02`, `class-03`).
  - Quy ước `match_failures`: nếu ảnh không phát hiện khuôn mặt nào (`faces_detected == 0`) → `match_failures = 1`; ngược lại bằng số mặt không khớp ngưỡng `85%` (hoặc cắt quá nhỏ/không searchable).
  - Bọc `try/except Exception` riêng: nếu CloudWatch lỗi mạng/throttle thì chỉ ghi `[WARN]` ra log, **không làm gián đoạn việc ghi điểm danh vào DynamoDB**.

### 4.3. `lambdas/query_attendance/lambda_function.py` & `web/index.html`
- **Lambda Query:** Hỗ trợ `OPTIONS` preflight + trả đủ `CORS_HEADERS` ở mọi nhánh (`200/400/500`), kiểm tra định dạng ngày `YYYY-MM-DD`, truy vấn phân trang `table.query(KeyConditionExpression=Key("session_key").eq(session_key))`, dùng `DecimalEncoder` chuyển `Decimal` của DynamoDB sang `float`, sắp xếp theo `student_id`. Hỗ trợ cả gọi qua API Gateway (`queryStringParameters`) lẫn test trực tiếp trên Lambda Console (`{"class_id": "...", "date": "..."}`).
- **Web tĩnh `web/index.html`:** Hiển thị ngày mặc định theo giờ Việt Nam, chống XSS bằng `.textContent` (không chèn HTML thô từ API), tự xử lý thừa dấu `/` ở `API_BASE_URL` và tự động hiển thị thẻ thống kê (Session Key, tổng SV, độ khớp TB) + bảng chi tiết.

### 4.4. `iac/cloudwatch-monitoring.yaml`
- Khai báo 2 `AWS::CloudWatch::Alarm` (`FaceAttendance-MatchFailures-Alarm`, `FaceAttendance-LambdaErrors-Alarm`) với `Period: 60`, `EvaluationPeriods: 1`, `Threshold: 1`, `ComparisonOperator: GreaterThanOrEqualToThreshold`, `TreatMissingData: notBreaching` (tránh báo động giả khi lớp không học nên không có dữ liệu), gắn đủ Tag `Project` và `Owner`.
- Khai báo `AWS::CloudWatch::Dashboard` với 4 widget dùng `!Sub` tự nội suy `${AWS::Region}`, `${MetricNamespace}` và tên 3 hàm Lambda. *(Lưu ý: loại tài nguyên `AWS::CloudWatch::Dashboard` của CloudFormation không hỗ trợ thuộc tính `Tags`, nên chỉ gắn Tags ở 2 Alarm và cấp Stack khi deploy.)*

### 4.5. Các script tự động hóa trong `Testing/`
- `load_test_week3.py`: Tự lấy ảnh mẫu từ `enroll/class-01..03/` làm ground truth, điều phối bằng `ThreadPoolExecutor` rải đều tốc độ trong cửa sổ 55s để vừa vượt `>= 30 ảnh/phút` vừa không tạo burst gây throttling Rekognition, gắn ngày giả lập `2099-*` để không chạm dữ liệu thật `2026-12-*`, poll DynamoDB đo E2E latency thực tế (`min/avg/p50/p95/max`) và dọn sạch bằng `--cleanup`.
- `dr_drill_pitr.sh`: Bảo vệ dữ liệu thật bằng cách chèn đúng 1 bản ghi giả lập `DR-TEST#<uuid>` có token riêng, xóa có điều kiện `ConditionExpression="#token = :token"`, đợi `LatestRestorableDateTime >= T0`, gọi `restore-table-to-point-in-time` ra bảng mới `FaceAttendance-Records-Restored` rồi đối chiếu toàn bộ từng thuộc tính của 49/49 phần tử và xuất RPO/RTO.
- `cleanup_week4.py` / `cleanup_week4.sh`: Mặc định `--dry-run` chỉ đọc; chặn chạy nhầm tài khoản khác `496147950597`; không đụng `LabRole` hay stack mặc định của AWS Academy; xóa theo đúng thứ tự phụ thuộc (gỡ S3 Notification → API Gateway → Lambda & Layer → 2 stack CFN → Log Groups → làm rỗng & xóa S3 → xóa DynamoDB → lên lịch hủy KMS 7 ngày) và kiểm tra sạch 10/10 PASS với `--verify`.

---

## 5. Ngân hàng 20 câu hỏi Phản biện & Hội đồng thường gặp (kèm trả lời mẫu)

### Nhóm A: Kiến trúc & Dịch vụ AWS

**1. Vì sao nhóm không đặt AWS Lambda trong VPC?**
> Vì cả 3 dịch vụ Lambda cần gọi là **S3, Rekognition và DynamoDB** (cùng CloudWatch) đều là AWS managed services truy cập qua public HTTPS endpoints (bảo mật bằng TLS + IAM SigV4). Nếu đưa Lambda vào Private Subnet của VPC, nhóm phải dựng thêm **NAT Gateway** (`~$32/tháng`) hoặc các Interface VPC Endpoints — vừa tốn chi phí lớn trên AWS Academy vừa tăng độ trễ và thời gian khởi tạo ENI, mà không tăng thêm giá trị bảo mật cần thiết cho bài toán này.

**2. Điểm khác nhau giữa S3 và DynamoDB trong hệ thống là gì? Sao không lưu hết vào 1 nơi?**
> **S3** là Object Storage tối ưu để lưu tệp nhị phân lớn (ảnh chân dung, ảnh lớp học `.jpg/.png`, file `index.html`). **DynamoDB** là NoSQL key-value/document database tối ưu cho truy vấn cấu trúc độ trễ vài mili-giây theo khóa (`session_key = class-01#2026-12-18`, `student_id`), hỗ trợ mã hóa KMS CMK và khôi phục theo từng giây PITR. Kết hợp cả hai (S3 giữ file ảnh, DynamoDB giữ metadata + đường dẫn `source_image`) là đúng chuẩn kiến trúc AWS.

**3. Tại sao thiết kế Partition Key của `FaceAttendance-Records` là `session_key` (`class-01#YYYY-MM-DD`) và Sort Key là `student_id`?**
> Vì mẫu truy vấn chính của giảng viên trên Website là *"xem toàn bộ sinh viên có mặt của lớp X vào ngày Y"*. Khi gộp `class_id#date` làm Partition Key, truy vấn chỉ cần đúng 1 lệnh `Query` (độ phức tạp `O(số SV trong buổi)`, không cần `Scan` toàn bảng). Đặt `student_id` làm Sort Key còn tự động đảm bảo **tính duy nhất (idempotency)**: nếu cùng 1 sinh viên xuất hiện trong 2 ảnh chụp cùng 1 buổi, DynamoDB sẽ cập nhật đè bản ghi đó thay vì tạo 2 dòng điểm danh trùng lặp.

**4. Tại sao phải dựng 3 Rekognition Collections (`class-01`, `class-02`, `class-03`) thay vì gộp 1 Collection chung?**
> Chia theo lớp giúp: (1) đáp ứng yêu cầu mở rộng xử lý song song `>= 3` lớp độc lập; (2) thu hẹp không gian tìm kiếm khuôn mặt khi `SearchFacesByImage`, giảm nhầm lẫn giữa sinh viên lớp khác và tăng tốc đối chiếu; (3) dễ quản lý vòng đời dữ liệu — kết thúc học kỳ của lớp nào chỉ cần xóa Collection lớp đó.

**5. Vì sao nhóm không tạo IAM User hay IAM Role riêng mà dùng `LabRole`?**
> Thứ nhất, đó là yêu cầu bắt buộc của môi trường AWS Academy Learner Lab (tài khoản sinh viên bị giới hạn quyền `iam:CreateRole`/`iam:CreateUser`). Thứ hai, `LabRole` đã có sẵn các quyền cần thiết cho Lambda truy cập S3, Rekognition, DynamoDB, KMS và CloudWatch trong phạm vi lab. Trong môi trường production thực tế, nhóm sẽ tách thành 3 IAM Role riêng biệt theo nguyên tắc **Least Privilege** cho 3 hàm Lambda (VD: `Query` chỉ có quyền `dynamodb:Query` chỉ đọc).

### Nhóm B: Xử lý ảnh, Lambda & Web tĩnh

**6. Tại sao phải build `FaceAttendance-Pillow` Layer trên AWS CloudShell (Linux) thay vì cài trên Windows rồi zip?**
> Vì thư viện Pillow chứa các thư viện biên dịch native C (`_imaging*.so` liên kết `libjpeg`, `libz`). File cài trên Windows là `.pyd` biên dịch cho Windows nên khi đưa lên môi trường Linux (`Amazon Linux 2023`, `x86_64`) của AWS Lambda sẽ báo lỗi `cannot import name '_imaging'`. Build trực tiếp trên AWS CloudShell giúp tạo đúng binary tương thích Python 3.12 Linux `x86_64` và đóng gói đúng chuẩn thư mục `python/` mà Lambda Layer yêu cầu.

**7. Nếu chụp ảnh bằng điện thoại bị xoay ngang/dọc thì hệ thống có cắt trượt khuôn mặt không?**
> Không. Hàm `FaceAttendance-Match` gọi `ImageOps.exif_transpose()` để chuẩn hóa ảnh về đúng chiều hiển thị thực tế trước khi gửi sang Rekognition `DetectFaces`. Nhờ vậy tọa độ `BoundingBox` (tỉ lệ `0..1`) do Rekognition trả về khớp 1:1 với hệ tọa độ pixel của Pillow khi cắt khuôn mặt.

**8. Chuyện gì xảy ra nếu Lambda lưu ảnh khuôn mặt cắt ra ngược lại vào bucket `face-attendance-images-hcmute`?**
> Nếu ghi ngược vào prefix `uploads/`, S3 sẽ phát sinh sự kiện `ObjectCreated` mới và kích hoạt lại chính `FaceAttendance-Match` gây **vòng lặp vô hạn (infinite loop)** làm cạn quota và nổ chi phí. Do đó nhóm xử lý cắt ảnh hoàn toàn **trong RAM bằng `io.BytesIO`** và tuyệt đối không ghi ảnh trung gian lên S3; đồng thời cấu hình rõ 2 prefix tách biệt (`enroll/` và `uploads/`) trên S3 Event Notification.

**9. Nếu một lớp có ảnh nhóm gồm 2 người đã đăng ký và 1 người lạ chưa đăng ký, hệ thống xử lý thế nào?**
> `DetectFaces` phát hiện cả 3 khuôn mặt → Pillow cắt thành 3 vùng mặt → `SearchFacesByImage` đối chiếu với ngưỡng `SIMILARITY_THRESHOLD = 85%`: 2 người đã đăng ký sẽ khớp và ghi vào `FaceAttendance-Records`; 1 người lạ không có kết quả khớp `>= 85%` sẽ không được ghi vào bảng điểm danh, đồng thời tăng `unmatched_faces` lên 1 để đẩy metric `MatchFailures = 1` lên CloudWatch (giúp giảng viên nhận cảnh báo có người lạ hoặc nhận diện trượt).

**10. Làm sao xử lý lỗi CORS khi trang Web tĩnh trên S3 gọi API Gateway?**
> Phải cấu hình đồng bộ ở **cả 2 phía**: (1) trên **API Gateway** bật *Enable CORS* (tạo method `OPTIONS` trả header `Access-Control-Allow-Origin: *`) và bấm **Deploy API** ra stage `dev`; (2) trong mã nguồn **Lambda `FaceAttendance-Query`** trả kèm đầy đủ `CORS_HEADERS` trên mọi phản hồi (kể cả `OPTIONS`, `200`, `400`, `500`), vì khi bật *Lambda Proxy Integration*, API Gateway chuyển nguyên bộ header do Lambda trả về.

**11. Vì sao phải dùng `urllib.parse.unquote_plus(key)` khi đọc tên file từ S3 Event?**
> Vì Amazon S3 URL-encode khóa đối tượng trong JSON sự kiện (ví dụ dấu cách thành `+`, ký tự đặc biệt thành `%XX`). Nếu không giải mã bằng `unquote_plus`, lệnh `s3.get_object` sẽ báo `NoSuchKey` hoặc tách sai mã sinh viên.

### Nhóm C: Bảo mật, KMS & Quy trình Consent

**12. Amazon Rekognition có lưu ảnh gốc của sinh viên không? Dữ liệu sinh trắc được bảo vệ thế nào?**
> Không. Rekognition chỉ trích xuất và lưu **vector đặc trưng khuôn mặt (facial feature vector)** kèm `FaceId` và `ExternalImageId`, không lưu ảnh gốc. Ảnh gốc chỉ nằm trên bucket S3 Private `face-attendance-images-hcmute` đã bật **Block Public Access = ON** và mã hóa **SSE-S3 (AES-256)**; dữ liệu định danh + lịch sử điểm danh trên DynamoDB được mã hóa bằng **KMS CMK riêng (`face-attendance-key`)**. Toàn bộ repo GitHub Public không chứa bất kỳ ảnh mặt thật nào.

**13. Nếu một sinh viên rút đồng thuận (Consent), hệ thống đảm bảo xóa sạch dữ liệu ở đâu và làm thế nào biết không còn sót?**
> Gọi nhánh `action=delete` của `FaceAttendance-EnrollDelete`: hàm tự động xóa đồng bộ trên **cả 3 dịch vụ** gồm (1) Rekognition (`delete_faces`, kết hợp quét `list_faces` để diệt sạch mặt mồ côi), (2) S3 (`delete_object` ảnh gốc), và (3) DynamoDB (`delete_item` ở `Students` + quét phân trang `batch_writer` xóa sạch ở `Records`). Ngoài ra, hàm `Match` còn kiểm tra `consent_status == "REVOKED"` để chặn ghi điểm danh nếu trạng thái bị thu hồi. Nhóm đã kiểm chứng thực tế với SV `24110002` ra kết quả `0 / 0 / 0 / 0` qua CLI.

**14. Khi xóa tài nguyên cuối đợt, tại sao khóa KMS không xóa ngay lập tức mà ở trạng thái `PendingDeletion`?**
> Đó là cơ chế an toàn bắt buộc của AWS KMS nhằm phòng chống mất dữ liệu mã hóa vĩnh viễn do xóa nhầm: AWS bắt buộc phải đặt thời gian chờ hủy (**Pending Window**) từ **7 đến 30 ngày** (`schedule-key-deletion --pending-window-in-days 7`). Trong trạng thái `PendingDeletion`, khóa đã bị vô hiệu hóa hoàn toàn và **không còn phát sinh phí duy trì `$1/tháng`**.

### Nhóm D: CloudWatch, Load Test & DR Drill PITR

**15. Tại sao trong `FaceAttendance-Match`, nhóm lại đẩy mỗi Custom Metric làm 2 lần (có và không có Dimension `ClassId`)?**
> Trong CloudWatch, mỗi tổ hợp `(Namespace, MetricName, Dimensions)` được coi là một chuỗi thời gian riêng biệt; một Alarm cấu hình trên metric không có Dimension sẽ **không tự tổng hợp** các metric chỉ có `ClassId`. Do đó nhóm gửi đồng thời: chuỗi **không dimension** để `FaceAttendance-MatchFailures-Alarm` giám sát lỗi chung trên toàn bộ 3 lớp, và chuỗi **có `ClassId`** để Dashboard tách riêng biểu đồ từng lớp `class-01`, `class-02`, `class-03` — tất cả gói gọn trong đúng **1 lời gọi `put_metric_data`** nên không tốn thêm chi phí API.

**16. Giải thích rõ số liệu Load Test Tuần 3: tại sao ghi 11/7/5 và 12/12/12, độ trễ 2,2 giây gồm những gì?**
> - `11 / 7 / 5` là **số lượng ảnh mẫu đã đăng ký sẵn** trong 3 Collection `class-01`, `class-02`, `class-03` (tổng 23 khuôn mặt `<= 50`).
> - `12 / 12 / 12` (tổng 36 ảnh) là **số ảnh kiểm thử tải được bắn lên S3** trong **53,47 giây** → đạt **40,39 ảnh/phút** (`>= 30`), nhận diện đúng **36/36 (100%)**.
> - Độ trễ End-to-End trung bình **2.220,8 ms** (p95 `3.221,7 ms`) là tổng thời gian từ lúc hoàn tất `PutObject` lên S3 → S3 phát sự kiện gọi Lambda → Lambda tải ảnh, xử lý EXIF/Pillow, gọi Rekognition `DetectFaces` + `SearchFacesByImage` → ghi DynamoDB → và client poll thấy bản ghi trên DynamoDB. Kết quả ~2,2 giây hoàn toàn đáp ứng yêu cầu *"within seconds"*.

**17. Giải thích chỉ số RPO = 2,76 giây và RTO = 180,84 giây trong diễn tập DR Drill PITR?**
> - **RPO (Recovery Point Objective = `T_delete - T0` = 2,76s):** Là lượng dữ liệu tối đa có thể bị mất tính từ điểm khôi phục gần nhất `T0` (`15:26:16.000Z`) tới thời điểm sự cố xóa `T_delete` (`15:26:18.760Z`). Nhờ DynamoDB PITR sao lưu liên tục theo từng giây (continuous backups), RPO thực tế chỉ vài giây.
> - **RTO (Recovery Time Objective = `T_active - T_start` = 180,84s ≈ 3 phút):** Là thời gian kể từ lúc gọi lệnh `restore-table-to-point-in-time` (`15:31:19.145Z`) đến khi bảng mới `FaceAttendance-Records-Restored` đạt trạng thái `ACTIVE` và kiểm chứng khớp **49/49 bản ghi (100%)** (`15:34:19.985Z`). *(Lưu ý: `Restore` tạo bảng mới chứ không ghi đè bảng cũ, nên an toàn tuyệt đối cho dữ liệu gốc.)*

**18. Vì sao trong `dr_drill_pitr.sh` lại mất thêm ~300 giây chờ trước khi gọi Restore?**
> Vì DynamoDB PITR cần một khoảng trễ đồng bộ ngắn để cập nhật con trỏ `LatestRestorableDateTime` bao phủ mốc `T0` mới tạo (thường khoảng 1–5 phút). Script chủ động kiểm tra vòng lặp đến khi `EarliestRestorableDateTime <= T0 <= LatestRestorableDateTime` rồi mới gọi Restore để đảm bảo phục hồi chính xác 100% mốc `T0`, không bị lỗi `InvalidRestoreTimeException`.

### Nhóm E: Chi phí, Hạn chế & Hướng mở rộng

**19. Hệ thống hiện tại có những hạn chế nào nếu triển khai cho cả trường đại học (hàng nghìn sinh viên)?**
> 1. **Xác thực người dùng & Phân quyền Web:** Giao diện Web tĩnh hiện mở API công khai bằng CORS `*` để phục vụ demo; thực tế cần tích hợp **Amazon Cognito** + API Gateway Authorizer để chỉ giảng viên của lớp đó mới xem/tải ảnh lớp mình.
> 2. **Chống giả mạo ảnh (Liveness / Anti-Spoofing):** Hiện nhận diện trên ảnh tĩnh, chưa chặn trường hợp giơ ảnh chụp của bạn khác trước camera; có thể mở rộng tích hợp **Amazon Rekognition Face Liveness** hoặc chụp ảnh trực tiếp bởi giảng viên.
> 3. **Hiệu năng khi ảnh lớp học quá đông (`> 30` mặt/ảnh):** Gọi tuần tự `SearchFacesByImage` có thể tăng thời gian xử lý; có thể nâng cấp sang gọi song song nội bộ trong Lambda (hoặc tách hàng đợi **Amazon SQS** làm buffer) và dùng **Amazon CloudFront + OAC** phía trước S3 Web để hỗ trợ HTTPS.

**20. Nhóm đã sử dụng công cụ AI như thế nào và làm sao đảm bảo nhóm hiểu toàn bộ hệ thống?**
> Nhóm dùng AI (Gemini/ChatGPT) đúng vai trò trợ lý tham khảo kiến thức AWS, gợi ý xử lý các lỗi kỹ thuật cụ thể (EXIF/Pillow trong RAM, CORS, cấu trúc script kiểm thử) và rà soát trình bày báo cáo. Toàn bộ tài nguyên AWS đều được triển khai thật trên AWS Academy (`4961-4795-0597`, `us-east-1`), kiểm chứng bằng 3 bộ unit test cục bộ (`5/5`, `3/3`, `5/5`) và 3 bộ kiểm thử thực tế trên CloudShell (Tuần 1 `6/6`, Tuần 2 `15/15`, Tuần 3 `14/14`), và cả hai thành viên đều hiểu rõ kiến trúc, từng tham số cấu hình lẫn mã nguồn.
