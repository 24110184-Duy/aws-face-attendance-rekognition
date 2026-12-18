python3 - <<'PY'

# Mục đích:
# Kiểm thử tự động cấu hình hạ tầng AWS và xác minh các
# chức năng đã triển khai trong Tuần 2 của hệ thống điểm danh
# sinh viên bằng nhận diện khuôn mặt.
#
# Chức năng:
# 1. Kiểm tra 3 Rekognition Collections.
# 2. Kiểm tra cấu hình 3 Lambda Functions:
#    - Runtime, Architecture, Memory, Timeout.
#    - IAM Role, Tags và Pillow Layer.
# 3. Kiểm tra S3 Event Notifications cho Enroll và Match.
# 4. Kiểm tra cấu hình bảo mật S3 Images Bucket.
# 5. Kiểm tra dữ liệu đăng ký sinh viên trong DynamoDB Students.
# 6. Kiểm tra kết quả điểm danh trong DynamoDB Records.
# 7. Kiểm thử truy vấn dữ liệu thông qua Lambda Query.
# 8. Kiểm tra API Gateway, GET, OPTIONS và Stage dev.
# 9. Kiểm tra S3 Static Website Hosting và kết nối HTTP.
# 10. Tổng hợp kết quả kiểm thử dưới dạng PASS hoặc FAIL/BLOCKED.

import boto3
import json
import urllib.request
from decimal import Decimal
from boto3.dynamodb.conditions import Attr, Key

REGION = "us-east-1"

s3 = boto3.client("s3", region_name=REGION)
rek = boto3.client("rekognition", region_name=REGION)
lam = boto3.client("lambda", region_name=REGION)
api = boto3.client("apigateway", region_name=REGION)
ddb = boto3.resource("dynamodb", region_name=REGION)

IMAGE_BUCKET = "face-attendance-images-hcmute"
WEB_BUCKET = "face-attendance-web-hcmute"
API_ID = "p7xm3trwul"

CLASS_ID = "class-01"
DATE = "2026-12-18"
SESSION_KEY = CLASS_ID + "#" + DATE

results = []


def test(name, func):
    try:
        detail = func()
        results.append(True)
        print("[PASS] " + name, detail or "")

    except Exception as e:
        results.append(False)
        print("[FAIL/BLOCKED] " + name, str(e))


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def check_collection(cid):
    data = rek.describe_collection(
        CollectionId=cid
    )

    return "Faces=" + str(data["FaceCount"])


def check_lambda(name, memory, timeout):

    data = lam.get_function(FunctionName=name)

    config = data["Configuration"]
    tags = data.get("Tags", {})

    require(
        config["Runtime"] == "python3.12",
        "Runtime mismatch"
    )

    require(
        config["Architectures"] == ["x86_64"],
        "Architecture mismatch"
    )

    require(
        config["MemorySize"] == memory,
        f"Memory mismatch: actual={config['MemorySize']} MB"
    )

    require(
        config["Timeout"] == timeout,
        f"Timeout mismatch: actual={config['Timeout']}s"
    )

    require(
        config["Role"].endswith("/LabRole"),
        "Incorrect IAM Role"
    )

    require(
        config["State"] == "Active",
        "Function not active"
    )

    require(
        tags.get("Project") == "FaceAttendance",
        "Missing Project Tag"
    )

    require(
        tags.get("Owner") == "24110184-24110196",
        "Missing Owner Tag"
    )

    if name == "FaceAttendance-Match":

        layers = config.get("Layers", [])

        require(
            any(
                "FaceAttendance-Pillow" in l["Arn"]
                for l in layers
            ),
            "Missing Pillow Layer"
        )

    return (
        f"Runtime={config['Runtime']}, "
        f"Memory={config['MemorySize']} MB, "
        f"Timeout={config['Timeout']}s, "
        f"State={config['State']}, "
        "Role=LabRole"
    )


def check_trigger(prefix, function):

    data = s3.get_bucket_notification_configuration(
        Bucket=IMAGE_BUCKET
    )

    for item in data.get(
        "LambdaFunctionConfigurations", []
    ):

        rules = item.get(
            "Filter", {}
        ).get(
            "Key", {}
        ).get(
            "FilterRules", []
        )

        if (
            item["LambdaFunctionArn"].endswith(
                ":" + function
            )

            and "s3:ObjectCreated:*" in item["Events"]

            and any(
                r["Name"].lower() == "prefix"
                and r["Value"] == prefix
                for r in rules
            )
        ):

            return prefix + " -> " + function

    raise AssertionError("Trigger not found")


def check_students():

    table = ddb.Table("FaceAttendance-Students")

    items = []

    kwargs = {
        "FilterExpression": Attr(
            "collection_id"
        ).eq(CLASS_ID)
    }

    while True:

        response = table.scan(**kwargs)

        items.extend(response.get("Items", []))

        last_key = response.get("LastEvaluatedKey")

        if not last_key:
            break

        kwargs["ExclusiveStartKey"] = last_key

    require(
        len(items) > 0,
        "No registered students"
    )

    require(
        any(i.get("face_id") for i in items),
        "No Face ID"
    )

    return "Registered students: " + str(len(items))


def check_records():

    table = ddb.Table("FaceAttendance-Records")

    records = []

    kwargs = {
        "KeyConditionExpression":
            Key("session_key").eq(SESSION_KEY)
    }

    while True:

        response = table.query(**kwargs)

        records.extend(response.get("Items", []))

        last_key = response.get("LastEvaluatedKey")

        if not last_key:
            break

        kwargs["ExclusiveStartKey"] = last_key

    require(
        len(records) > 0,
        "No attendance records"
    )

    require(
        all(
            Decimal(str(r["confidence"])) >= 85
            for r in records
        ),
        "Confidence below threshold"
    )

    return (
        "Attendance records found: "
        + str(len(records))
    )


def check_query():

    response = lam.invoke(
        FunctionName="FaceAttendance-Query",
        InvocationType="RequestResponse",
        Payload=json.dumps({
            "class_id": CLASS_ID,
            "date": DATE
        }).encode()
    )

    require(
        not response.get("FunctionError"),
        "Lambda execution failed"
    )

    result = json.loads(
        response["Payload"].read()
    )

    require(
        result["statusCode"] == 200,
        "Query failed"
    )

    body = result["body"]

    if isinstance(body, str):
        body = json.loads(body)

    require(
        body["count"] > 0,
        "No attendance results"
    )

    return (
        "HTTP 200, count="
        + str(body["count"])
    )


def check_api():

    resources = api.get_resources(
        restApiId=API_ID
    )["items"]

    resource = next(
        r for r in resources
        if r["path"] == "/attendance"
    )

    methods = resource["resourceMethods"]

    require(
        "GET" in methods,
        "Missing GET"
    )

    require(
        "OPTIONS" in methods,
        "Missing OPTIONS"
    )

    stage = api.get_stage(
        restApiId=API_ID,
        stageName="dev"
    )

    require(
        stage.get("deploymentId"),
        "API not deployed"
    )

    return "GET + OPTIONS + dev deployment"


def check_website():

    config = s3.get_bucket_website(
        Bucket=WEB_BUCKET
    )

    require(
        config["IndexDocument"]["Suffix"] == "index.html",
        "Incorrect index document"
    )

    s3.head_object(
        Bucket=WEB_BUCKET,
        Key="index.html"
    )

    return "Static Website Hosting + index.html"


def check_website_http():

    url = (
        "http://face-attendance-web-hcmute"
        ".s3-website-us-east-1.amazonaws.com"
    )

    with urllib.request.urlopen(
        url,
        timeout=20
    ) as response:

        require(
            response.status == 200,
            "Website HTTP error"
        )

        html = response.read().decode("utf-8")

        require(
            "p7xm3trwul.execute-api.us-east-1.amazonaws.com/dev"
            in html,
            "API URL not configured"
        )

    return "HTTP 200 and API URL configured"


def check_private_bucket():

    data = s3.get_public_access_block(
        Bucket=IMAGE_BUCKET
    )["PublicAccessBlockConfiguration"]

    require(
        all(data.values()),
        "Images bucket not fully private"
    )

    return "Block Public Access enabled"


print("=" * 65)
print("FACE ATTENDANCE - WEEK 2 TEST")
print("Region:", REGION)
print("Session:", SESSION_KEY)
print("=" * 65)


# 1. Rekognition Collections

for cid in [
    "class-01",
    "class-02",
    "class-03"
]:

    test(
        "Rekognition " + cid,
        lambda cid=cid: check_collection(cid)
    )


# 2. Lambda Configuration

test(
    "Lambda Match",
    lambda: check_lambda(
        "FaceAttendance-Match", 512, 60
    )
)

test(
    "Lambda EnrollDelete",
    lambda: check_lambda(
        "FaceAttendance-EnrollDelete", 258, 30
    )
)

test(
    "Lambda Query",
    lambda: check_lambda(
        "FaceAttendance-Query", 256, 10
    )
)


# 3. S3 Event Notifications

test(
    "S3 Enroll Trigger",
    lambda: check_trigger(
        "enroll/",
        "FaceAttendance-EnrollDelete"
    )
)

test(
    "S3 Match Trigger",
    lambda: check_trigger(
        "uploads/",
        "FaceAttendance-Match"
    )
)


# 4. S3 Security

test(
    "S3 Private Bucket",
    check_private_bucket
)


# 5. Enrollment and Attendance

test(
    "Student Enrollment Records",
    check_students
)

test(
    "Attendance Match Records",
    check_records
)

test(
    "Lambda Query Results",
    check_query
)


# 6. API Gateway

test(
    "API Gateway",
    check_api
)


# 7. Website

test(
    "S3 Website Configuration",
    check_website
)

test(
    "Website HTTP",
    check_website_http
)


# 8. Summary

print("=" * 65)
print("TEST SUMMARY")
print("=" * 65)

print("TOTAL:", len(results))
print("PASS:", sum(results))
print("FAIL/BLOCKED:", len(results) - sum(results))

print("SKIP: New multi-face and deletion tests")

if all(results):
    print("RESULT: ALL CHECKED ITEMS PASSED")
else:
    print("RESULT: SOME ITEMS NEED VERIFICATION")

print("=" * 65)
PY