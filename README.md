# Student Attendance via Face Recognition with Amazon Rekognition

Đồ án môn **Điện toán đám mây (Cloud Computing)** - Đợt 2, HK1 2026-2027 (Nhóm chủ đề: AI/ML).

- **Giảng viên hướng dẫn:** Huỳnh Xuân Phụng
- **Môi trường triển khai:** AWS Academy | Account ID: `4961-4795-0597` | Region: `us-east-1` | IAM: `LabRole`
- **Resource Tags:** `Project=FaceAttendance`, `Owner=24110184-24110196`

## Thành viên nhóm

| Thành viên | MSSV | Phụ trách chính |
| :--- | :---: | :--- |
| Võ Lý Quốc Duy | `24110184` | Phần B: Thiết kế kiến trúc & schema DynamoDB, vẽ sơ đồ, viết 3 hàm Lambda (`lambdas/`), giao diện web tĩnh (`web/index.html`), quy trình Consent/xóa dữ liệu, quản lý GitHub và tổng hợp báo cáo |
| Phạm Lê Phát Đạt | `24110196` | Phần A: Triển khai hạ tầng AWS (S3, KMS, DynamoDB PITR, Rekognition Collections, Pillow Layer, Lambda, S3 Triggers, API Gateway, Static Web Hosting), viết & chạy script kiểm thử (`kiemthu.sh`, `kiemthu_week2.sh`), chụp ảnh minh chứng |

## Kiến trúc tổng quan

Hệ thống được thiết kế theo mô hình Serverless hoàn toàn trên AWS với 3 luồng chính:
1. **Đăng ký & xóa khuôn mặt mẫu:** Ảnh sinh viên tải lên `enroll/` (Private) kích hoạt Lambda `FaceAttendance-EnrollDelete` lưu thông tin vào DynamoDB (`FaceAttendance-Students`) và đánh chỉ mục khuôn mặt trên Amazon Rekognition (`IndexFaces` / `DeleteFaces`).
2. **Điểm danh tự động:** Ảnh lớp học tải lên `uploads/class-01..03/` kích hoạt Lambda `FaceAttendance-Match` (gắn `FaceAttendance-Pillow` Layer) gọi Rekognition nhận diện (`DetectFaces`, `SearchFacesByImage`) và ghi kết quả vào DynamoDB (`FaceAttendance-Records`), kết hợp giám sát CloudWatch.
3. **Tra cứu kết quả:** Giao diện web tĩnh trên S3 (`face-attendance-web-hcmute`) gọi API Gateway (`FaceAttendance-API`) và Lambda `FaceAttendance-Query` để đọc lịch sử điểm danh từ DynamoDB.

![Sơ đồ kiến trúc hệ thống](docs/architecture-diagram.png)

## Cấu trúc thư mục

```text
aws-face-attendance-rekognition/
├── docs/
│   ├── architecture-diagram.drawio  # File nguồn sơ đồ kiến trúc (Draw.io)
│   ├── architecture-diagram.png     # Ảnh xuất sơ đồ kiến trúc
│   └── BaoCaoTuan2.md               # Báo cáo tiến độ Tuần 2 (Markdown)
├── lambdas/
│   ├── enroll_delete/
│   │   └── lambda_function.py       # Hàm FaceAttendance-EnrollDelete
│   ├── attendance_match/
│   │   └── lambda_function.py       # Hàm FaceAttendance-Match (Pillow + Rekognition)
│   └── query_attendance/
│       └── lambda_function.py       # Hàm FaceAttendance-Query (API Gateway + CORS)
├── web/
│   └── index.html                   # Giao diện web tĩnh tra cứu điểm danh
├── MinhChung/
│   ├── Week1/                       # Ảnh minh chứng hạ tầng nền Tuần 1 (4 ảnh)
│   └── Week2/                       # Ảnh minh chứng triển khai & kiểm thử Tuần 2 (16 ảnh)
├── Testing/
│   ├── kiemthu.sh                   # Script kiểm thử hạ tầng nền Tuần 1 (6/6 PASS)
│   └── kiemthu_week2.sh             # Script kiểm thử end-to-end Tuần 2 (15/15 PASS)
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
