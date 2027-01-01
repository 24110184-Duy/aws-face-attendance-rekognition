#!/usr/bin/env python3
"""Kiểm tra chỉ đọc cấu hình bảo mật và PITR của FaceAttendance."""
import sys

REGION = "us-east-1"
ACCOUNT = "496147950597"
TAGS = {"Project": "FaceAttendance", "Owner": "24110184-24110196"}
BUCKETS = ("face-attendance-images-hcmute", "face-attendance-web-hcmute")
TABLES = ("FaceAttendance-Students", "FaceAttendance-Records")
CLASSES = ("class-01", "class-02", "class-03")
FUNCTIONS = ("FaceAttendance-EnrollDelete", "FaceAttendance-Match", "FaceAttendance-Query")
STACK = "FaceAttendance-Collections"
EXPECTED_BLOCK = ("BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets")

def main():
    try:
        import boto3
        from botocore.config import Config
        session = boto3.Session(region_name=REGION)
        cfg = Config(connect_timeout=10, read_timeout=20, retries={"max_attempts": 2, "mode": "standard"})
        client = lambda name: session.client(name, config=cfg)
        account = client("sts").get_caller_identity()["Account"]
        if account != ACCOUNT:
            print("DỪNG: Tài khoản AWS không khớp tài khoản dự án.")
            return 2
        s3, lam, kms, ddb, rek, cfn = (client(n) for n in ("s3", "lambda", "kms", "dynamodb", "rekognition", "cloudformation"))
    except Exception as exc:
        print(f"Không thể khởi tạo kiểm tra AWS: {exc}")
        return 2
    results = []
    cache = {}
    def describe(table):
        if table not in cache:
            cache[table] = ddb.describe_table(TableName=table)["Table"]
        return cache[table]
    def check(name, fn):
        print(f"\n{name}")
        try:
            ok = bool(fn())
        except Exception as exc:
            print(f"  Không thể xác minh: {exc}")
            ok = False
        results.append((name, ok))
        print("  Kết quả:", "PASS" if ok else "FAIL")
    def private():
        c = s3.get_public_access_block(Bucket=BUCKETS[0])["PublicAccessBlockConfiguration"]
        for key in EXPECTED_BLOCK:
            print(f"  {key}: {c.get(key)}")
        return all(c.get(key) is True for key in EXPECTED_BLOCK)
    def role():
        ok = True
        for name in FUNCTIONS:
            c = lam.get_function_configuration(FunctionName=name)
            arn = c.get("Role", "")
            state = c.get("State")
            print(f"  {name}: {arn.rsplit('/',1)[-1]} | {state}")
            ok &= arn == f"arn:aws:iam::{ACCOUNT}:role/LabRole" and state == "Active"
        return ok
    def cmk():
        arn = describe(TABLES[0]).get("SSEDescription", {}).get("KMSMasterKeyArn")
        if not arn:
            print("  Không tìm thấy khóa KMS của bảng Students.")
            return False
        key = kms.describe_key(KeyId=arn)["KeyMetadata"]
        for k, label in (("KeyManager","Quản lý khóa"), ("KeyState","Trạng thái"), ("KeySpec","Loại khóa"), ("KeyUsage","Mục đích")):
            print(f"  {label}: {key.get(k)}")
        return key.get("KeyManager") == "CUSTOMER" and key.get("KeyState") == "Enabled" and key.get("KeySpec") == "SYMMETRIC_DEFAULT" and key.get("KeyUsage") == "ENCRYPT_DECRYPT"
    def encryption():
        arns = set()
        ok = True
        for table in TABLES:
            c = describe(table).get("SSEDescription", {})
            arn = c.get("KMSMasterKeyArn")
            print(f"  {table}: {c.get('SSEType')} | {c.get('Status')}")
            if arn:
                arns.add(arn)
            ok &= bool(arn) and c.get("SSEType") == "KMS" and c.get("Status") == "ENABLED"
        print(f"  Hai bảng dùng chung một khóa KMS: {'Có' if len(arns)==1 else 'Không'}")
        return ok and len(arns) == 1
    def pitr():
        ok = True
        for table in TABLES:
            c = ddb.describe_continuous_backups(TableName=table)["ContinuousBackupsDescription"]["PointInTimeRecoveryDescription"]
            status = c.get("PointInTimeRecoveryStatus")
            print(f"  {table}: {status} | Thời hạn phục hồi: {c.get('RecoveryPeriodInDays', 'Không hiển thị')} ngày")
            ok &= status == "ENABLED"
        return ok
    def tags():
        ok = True
        def valid(name, items, k="Key", v="Value"):
            actual = {x[k]:x[v] for x in items}
            print(f"  {name}: Project={actual.get('Project')} | Owner={actual.get('Owner')}")
            return all(actual.get(k)==v for k,v in TAGS.items())
        for b in BUCKETS:
            ok &= valid(b, s3.get_bucket_tagging(Bucket=b)["TagSet"])
        for table in TABLES:
            ok &= valid(table, ddb.list_tags_of_resource(ResourceArn=describe(table)["TableArn"])["Tags"])
        arn = describe(TABLES[0]).get("SSEDescription", {}).get("KMSMasterKeyArn")
        if arn:
            ok &= valid("KMS", kms.list_resource_tags(KeyId=arn)["Tags"], "TagKey", "TagValue")
        else:
            ok = False
        return ok
    def collections():
        for cid in CLASSES:
            c = rek.describe_collection(CollectionId=cid)
            print(f"  {cid}: Tồn tại | {c.get('FaceCount')} khuôn mặt")
        return True
    def stack():
        s = cfn.describe_stacks(StackName=STACK)["Stacks"][0]
        print(f"  {STACK}: {s['StackStatus']}")
        return s["StackStatus"] in {"CREATE_COMPLETE","UPDATE_COMPLETE","IMPORT_COMPLETE"}
    print("KIỂM TRA BẢO MẬT VÀ CẤU HÌNH PHỤC HỒI DỮ LIỆU")
    print(f"Vùng: {REGION} | Tài khoản: {account}")
    for name, fn in (
        ("TC01 - S3 chặn truy cập công khai", private),
        ("TC02 - Lambda sử dụng IAM LabRole", role),
        ("TC03 - Khóa KMS do khách hàng quản lý", cmk),
        ("TC04 - Mã hóa KMS hai bảng DynamoDB", encryption),
        ("TC05 - Bật phục hồi PITR", pitr),
        ("TC06 - Nhãn S3, DynamoDB và KMS", tags),
        ("TC07 - Ba Rekognition Collections tồn tại", collections),
        ("TC08 - CloudFormation triển khai thành công", stack),
    ):
        check(name, fn)
    n = sum(ok for _,ok in results)
    print("\nTỔNG HỢP KẾT QUẢ")
    for name, ok in results:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}")
    print(f"Tổng: {len(results)} | Đạt: {n} | Không đạt: {len(results)-n} | Tỷ lệ: {100*n/len(results):.2f}%")
    print("Kết luận:", "Các cấu hình được kiểm tra đều đạt yêu cầu." if n == len(results) else "Cần kiểm tra các mục FAIL hoặc không xác minh được.")
    print("Chỉ đọc cấu hình; không thay đổi tài nguyên. PITR ENABLED không thay thế kết quả DR Drill.")
    return 0 if n == len(results) else 1

if __name__ == "__main__":
    sys.exit(main())
