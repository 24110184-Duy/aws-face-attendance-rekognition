# Student Attendance via Face Recognition with Amazon Rekognition

Đồ án môn **Điện toán đám mây (Cloud Computing)** - Đợt 2, HK1 2026-2027 (Nhóm chủ đề: AI/ML).

- **Giảng viên hướng dẫn:** Huỳnh Xuân Phụng
- **Môi trường triển khai:** AWS Academy | Account ID: `4961-4795-0597` | Region: `us-east-1` | IAM: `LabRole`
- **Resource Tags:** `Project=FaceAttendance`, `Owner=24110184-24110196`

## Thành viên nhóm

| Thành viên | MSSV | Phụ trách chính |
| :--- | :---: | :--- |
| Võ Lý Quốc Duy | `24110184` | Phần B: Nghiên cứu Rekognition/Lambda/API Gateway, thiết kế kiến trúc & schema DynamoDB, vẽ sơ đồ, quy trình Consent/xóa dữ liệu, lập GitHub và tổng hợp báo cáo |
| Phạm Lê Phát Đạt | `24110196` | Phần A: Nghiên cứu IAM LabRole/S3/KMS/DynamoDB PITR, dựng hạ tầng nền trên AWS Console/CloudShell, xây dựng & chạy `kiemthu.sh`, chụp ảnh minh chứng |

## Kiến trúc tổng quan

Hệ thống được thiết kế theo mô hình Serverless hoàn toàn trên AWS với 3 luồng chính:
1. **Đăng ký & xóa khuôn mặt mẫu:** Ảnh sinh viên tải lên `enroll/` (Private) kích hoạt Lambda lưu thông tin vào DynamoDB (`FaceAttendance-Students`) và đánh chỉ mục khuôn mặt trên Amazon Rekognition (`IndexFaces` / `DeleteFaces`).
2. **Điểm danh tự động:** Ảnh lớp học tải lên `uploads/class-01..03/` kích hoạt Lambda gọi Rekognition nhận diện (`DetectFaces`, `SearchFacesByImage`) và ghi kết quả vào DynamoDB (`FaceAttendance-Records`), kèm giám sát lỗi bằng CloudWatch.
3. **Tra cứu kết quả:** Giao diện web tĩnh trên S3 gọi API Gateway và Lambda để đọc lịch sử điểm danh từ DynamoDB.

![Sơ đồ kiến trúc hệ thống](docs/architecture-diagram.png)

## Cấu trúc thư mục

```text
aws-face-attendance-rekognition/
├── docs/
│   ├── BaoCaoTuan1.docx             # Báo cáo tiến độ Tuần 1
│   ├── architecture-diagram.drawio  # File nguồn sơ đồ kiến trúc (Draw.io)
│   └── architecture-diagram.png     # Ảnh xuất sơ đồ kiến trúc
├── MinhChung/
│   └── Week1/                       # Ảnh chụp minh chứng triển khai Tuần 1 trên AWS
│       ├── S3Buckets.png
│       ├── Tags.png
│       ├── KMS.png
│       └── DynamoDB.png
├── Testing/
│   └── kiemthu.sh                   # Script tự động kiểm thử hạ tầng nền Tuần 1
└── README.md
```

## Tiến độ Tuần 1

- **Amazon S3:** Khởi tạo 2 bucket `face-attendance-images-hcmute` (cấu trúc `enroll/`, `uploads/class-01/`, `uploads/class-02/`, `uploads/class-03/`) và `face-attendance-web-hcmute`, bật Block Public Access và mã hóa SSE-S3.
- **AWS KMS (CMK):** Tạo khóa `face-attendance-key` (`37b5c2a9-c93a-4e1f-9d8f-0d487a521d6c`) để mã hóa dữ liệu DynamoDB.
- **Amazon DynamoDB:** Tạo 2 bảng `FaceAttendance-Students` và `FaceAttendance-Records`, tích hợp mã hóa KMS CMK và bật Point-in-Time Recovery (PITR).
- **Quy ước Rekognition Collections:** `class-01`, `class-02`, `class-03`.
- **Kiểm thử tự động:** Chạy script `Testing/kiemthu.sh` trên AWS CloudShell đạt **6/6 hạng mục PASS** (IAM LabRole, S3 Buckets & bảo mật/I/O, Resource Tags, KMS CMK, DynamoDB schema/KMS/PITR/CRUD).
