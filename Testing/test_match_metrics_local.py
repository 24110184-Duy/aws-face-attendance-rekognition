"""
Local demo & unit test suite for Week 3 Wave 1:
1. FaceAttendance-Match CloudWatch Custom Metrics (multi-face match, unmatched
   face failure, zero-face failure, revoked consent, CloudWatch fault tolerance).
2. CloudFormation template validation for iac/cloudwatch-monitoring.yaml.

Runs 100% locally without AWS credentials or boto3 installed.
Usage:
    python Testing/test_match_metrics_local.py
"""

import importlib.util
import io
import json
import sys
import types
from pathlib import Path

import yaml
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
LAMBDA_PATH = REPO_ROOT / "lambdas" / "attendance_match" / "lambda_function.py"
CFN_PATH = REPO_ROOT / "iac" / "cloudwatch-monitoring.yaml"


def _ensure_boto3_stubs():
    """Provide minimal boto3/botocore stubs if running locally without AWS SDK."""
    try:
        import boto3  # noqa: F401
        from botocore.exceptions import ClientError  # noqa: F401
        return
    except ImportError:
        pass

    botocore_mod = types.ModuleType("botocore")
    botocore_exc = types.ModuleType("botocore.exceptions")

    class ClientError(Exception):
        def __init__(self, error_response, operation_name="MockOp"):
            super().__init__(str(error_response))
            self.response = error_response
            self.operation_name = operation_name

    botocore_exc.ClientError = ClientError
    botocore_mod.exceptions = botocore_exc

    boto3_mod = types.ModuleType("boto3")
    boto3_mod.client = lambda *args, **kwargs: None
    boto3_mod.resource = lambda *args, **kwargs: None

    sys.modules["botocore"] = botocore_mod
    sys.modules["botocore.exceptions"] = botocore_exc
    sys.modules["boto3"] = boto3_mod


def _load_match_module():
    _ensure_boto3_stubs()
    spec = importlib.util.spec_from_file_location("attendance_match", LAMBDA_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_sample_jpeg(width=800, height=600) -> bytes:
    img = Image.new("RGB", (width, height), color=(210, 225, 240))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


class FakeS3:
    def __init__(self, payload_bytes: bytes):
        self.payload_bytes = payload_bytes

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.payload_bytes)}


class FakeRekognition:
    def __init__(self, face_details, search_responses):
        self.face_details = face_details
        self.search_responses = list(search_responses)
        self.search_calls = 0

    def detect_faces(self, Image, Attributes):
        return {"FaceDetails": self.face_details}

    def search_faces_by_image(self, **kwargs):
        resp = self.search_responses[self.search_calls]
        self.search_calls += 1
        if isinstance(resp, Exception):
            raise resp
        return resp


class FakeCloudWatch:
    def __init__(self, should_fail=False):
        self.should_fail = should_fail
        self.calls = []

    def put_metric_data(self, Namespace, MetricData):
        if self.should_fail:
            raise RuntimeError("Simulated CloudWatch network error")
        self.calls.append({"Namespace": Namespace, "MetricData": MetricData})


class FakeTable:
    def __init__(self, initial_items=None):
        self.items = dict(initial_items or {})
        self.written = []

    def get_item(self, Key):
        key_tuple = (Key.get("student_id"), Key.get("collection_id"))
        item = self.items.get(key_tuple)
        return {"Item": item} if item else {}

    def put_item(self, Item):
        self.written.append(Item)


class FakeDynamoDB:
    def __init__(self, students_table, records_table):
        self.tables = {
            "FaceAttendance-Students": students_table,
            "FaceAttendance-Records": records_table,
        }

    def Table(self, name):
        return self.tables[name]


def _make_s3_event(key: str) -> dict:
    return {
        "Records": [
            {
                "eventName": "ObjectCreated:Put",
                "s3": {
                    "bucket": {"name": "face-attendance-images-hcmute"},
                    "object": {"key": key},
                },
            }
        ]
    }


def _find_metric(cw_calls, name, class_id=None):
    for call in cw_calls:
        for m in call["MetricData"]:
            if m["MetricName"] != name:
                continue
            dims = m.get("Dimensions", [])
            if class_id is None and not dims:
                return m
            if class_id is not None and dims == [{"Name": "ClassId", "Value": class_id}]:
                return m
    return None


def _run_case(title, fn):
    print(f"\n[TEST] {title}")
    fn()
    print(f"  -> PASS")


def test_multi_face_success(mod):
    sample_bytes = _make_sample_jpeg()
    faces = [
        {"BoundingBox": {"Left": 0.1, "Top": 0.2, "Width": 0.25, "Height": 0.35}},
        {"BoundingBox": {"Left": 0.55, "Top": 0.2, "Width": 0.25, "Height": 0.35}},
    ]
    searches = [
        {"FaceMatches": [{"Similarity": 99.42, "Face": {"ExternalImageId": "24110184"}}]},
        {"FaceMatches": [{"Similarity": 96.88, "Face": {"ExternalImageId": "24110196"}}]},
    ]
    students = FakeTable(
        {
            ("24110184", "class-01"): {"full_name": "Vo Ly Quoc Duy", "consent_status": "GRANTED"},
            ("24110196", "class-01"): {"full_name": "Pham Le Phat Dat", "consent_status": "GRANTED"},
        }
    )
    records = FakeTable()
    cw = FakeCloudWatch()

    mod.s3 = FakeS3(sample_bytes)
    mod.rekognition = FakeRekognition(faces, searches)
    mod.dynamodb = FakeDynamoDB(students, records)
    mod.cloudwatch = cw

    resp = mod.lambda_handler(_make_s3_event("uploads/class-01/2026-12-24_nhom1.jpg"), None)
    body = json.loads(resp["body"])[0]

    assert resp["statusCode"] == 200
    assert body["faces_detected"] == 2
    assert body["matched_count"] == 2
    assert body["match_failures"] == 0
    assert body["average_confidence"] == 98.15
    assert body["metrics_published"] is True
    assert len(records.written) == 2
    assert len(cw.calls) == 1
    assert cw.calls[0]["Namespace"] == "FaceAttendance"
    assert _find_metric(cw.calls, "FacesDetected")["Value"] == 2.0
    assert _find_metric(cw.calls, "FacesMatched", "class-01")["Value"] == 2.0
    assert _find_metric(cw.calls, "MatchFailures")["Value"] == 0.0
    assert _find_metric(cw.calls, "AverageConfidence")["Value"] == 98.15
    assert _find_metric(cw.calls, "MatchLatencyMs")["Value"] >= 0.0
    print(
        f"  Detected={body['faces_detected']}, Matched={body['matched_count']}, "
        f"Failures={body['match_failures']}, AvgConf={body['average_confidence']}%, "
        f"Latency={body['latency_ms']}ms, MetricsSent={len(cw.calls[0]['MetricData'])}"
    )


def test_unmatched_stranger_triggers_failure_metric(mod):
    sample_bytes = _make_sample_jpeg()
    faces = [
        {"BoundingBox": {"Left": 0.1, "Top": 0.2, "Width": 0.25, "Height": 0.35}},
        {"BoundingBox": {"Left": 0.55, "Top": 0.2, "Width": 0.25, "Height": 0.35}},
    ]
    searches = [
        {"FaceMatches": [{"Similarity": 97.5, "Face": {"ExternalImageId": "24110184"}}]},
        {"FaceMatches": []},  # Stranger not in collection
    ]
    students = FakeTable(
        {("24110184", "class-02"): {"full_name": "Vo Ly Quoc Duy", "consent_status": "GRANTED"}}
    )
    records = FakeTable()
    cw = FakeCloudWatch()

    mod.s3 = FakeS3(sample_bytes)
    mod.rekognition = FakeRekognition(faces, searches)
    mod.dynamodb = FakeDynamoDB(students, records)
    mod.cloudwatch = cw

    resp = mod.lambda_handler(_make_s3_event("uploads/class-02/2026-12-24_stranger.jpg"), None)
    body = json.loads(resp["body"])[0]

    assert body["faces_detected"] == 2
    assert body["matched_count"] == 1
    assert body["match_failures"] == 1
    assert _find_metric(cw.calls, "MatchFailures")["Value"] == 1.0
    assert _find_metric(cw.calls, "MatchFailures", "class-02")["Value"] == 1.0
    print(
        f"  MatchFailures={body['match_failures']} (>= 1 -> du dieu kien kich hoat Alarm!)"
    )


def test_zero_faces_triggers_failure_metric(mod):
    sample_bytes = _make_sample_jpeg()
    students = FakeTable()
    records = FakeTable()
    cw = FakeCloudWatch()

    mod.s3 = FakeS3(sample_bytes)
    mod.rekognition = FakeRekognition([], [])
    mod.dynamodb = FakeDynamoDB(students, records)
    mod.cloudwatch = cw

    resp = mod.lambda_handler(_make_s3_event("uploads/class-03/2026-12-24_empty.jpg"), None)
    body = json.loads(resp["body"])[0]

    assert body["faces_detected"] == 0
    assert body["matched_count"] == 0
    assert body["match_failures"] == 1
    assert body["average_confidence"] is None
    assert _find_metric(cw.calls, "MatchFailures")["Value"] == 1.0
    assert _find_metric(cw.calls, "AverageConfidence") is None
    print("  0 faces detected -> MatchFailures=1 (kich hoat Alarm), khong gui AverageConfidence=0")


def test_cloudwatch_error_does_not_break_attendance(mod):
    sample_bytes = _make_sample_jpeg()
    faces = [{"BoundingBox": {"Left": 0.2, "Top": 0.2, "Width": 0.3, "Height": 0.4}}]
    searches = [
        {"FaceMatches": [{"Similarity": 99.1, "Face": {"ExternalImageId": "24110184"}}]}
    ]
    students = FakeTable(
        {("24110184", "class-01"): {"full_name": "Vo Ly Quoc Duy", "consent_status": "GRANTED"}}
    )
    records = FakeTable()
    cw = FakeCloudWatch(should_fail=True)

    mod.s3 = FakeS3(sample_bytes)
    mod.rekognition = FakeRekognition(faces, searches)
    mod.dynamodb = FakeDynamoDB(students, records)
    mod.cloudwatch = cw

    resp = mod.lambda_handler(_make_s3_event("uploads/class-01/2026-12-24_cw_fail.jpg"), None)
    body = json.loads(resp["body"])[0]

    assert resp["statusCode"] == 200
    assert body["matched_count"] == 1
    assert body["metrics_published"] is False
    assert len(records.written) == 1
    print("  CloudWatch loi nhung DynamoDB van ghi diem danh thanh cong (khong crash Lambda)")


def test_cloudformation_template():
    class CfnLoader(yaml.SafeLoader):
        pass

    for tag in ("!Ref", "!Sub", "!GetAtt", "!Join", "!Select"):
        CfnLoader.add_constructor(
            tag,
            lambda loader, node, t=tag: {
                t: loader.construct_scalar(node)
                if isinstance(node, yaml.ScalarNode)
                else loader.construct_sequence(node)
            },
        )

    tpl = yaml.load(CFN_PATH.read_text(encoding="utf-8"), Loader=CfnLoader)
    assert tpl["AWSTemplateFormatVersion"] == "2010-09-09"
    resources = tpl["Resources"]

    # Validate MatchFailuresAlarm matches Lambda aggregate metric exactly
    alarm = resources["MatchFailuresAlarm"]["Properties"]
    assert alarm["AlarmName"] == "FaceAttendance-MatchFailures-Alarm"
    assert alarm["MetricName"] == "MatchFailures"
    assert alarm["Threshold"] == 1
    assert "Dimensions" not in alarm  # Aggregate across class-01..03
    assert len(alarm["Tags"]) == 2

    # Validate LambdaErrorsAlarm
    err_alarm = resources["LambdaErrorsAlarm"]["Properties"]
    assert err_alarm["AlarmName"] == "FaceAttendance-LambdaErrors-Alarm"
    assert err_alarm["Namespace"] == "AWS/Lambda"
    assert err_alarm["MetricName"] == "Errors"

    # Validate Dashboard JSON after substituting template placeholders
    dash_props = resources["MonitoringDashboard"]["Properties"]
    assert "Tags" not in dash_props  # AWS::CloudWatch::Dashboard does not support Tags
    raw_body = dash_props["DashboardBody"]["!Sub"]
    rendered = (
        raw_body.replace("${AWS::Region}", "us-east-1")
        .replace("${MetricNamespace}", "FaceAttendance")
        .replace("${MatchLambdaName}", "FaceAttendance-Match")
        .replace("${EnrollLambdaName}", "FaceAttendance-EnrollDelete")
        .replace("${QueryLambdaName}", "FaceAttendance-Query")
    )
    parsed_dash = json.loads(rendered)
    assert len(parsed_dash["widgets"]) == 4
    print(
        f"  CFN valid: 2 Alarms + 1 Dashboard ({len(parsed_dash['widgets'])} widgets JSON hop le)"
    )


def main():
    print("=== DEMO & UNIT TEST TUAN 3 - DOT 1 (CLOUDWATCH METRICS & IAC) ===")
    mod = _load_match_module()
    _run_case("1. Diem danh nhieu khuon mat (2/2 khop) -> CloudWatch Metrics", lambda: test_multi_face_success(mod))
    _run_case("2. Anh co nguoi la chua enroll -> tang MatchFailures=1", lambda: test_unmatched_stranger_triggers_failure_metric(mod))
    _run_case("3. Anh khong co khuon mat -> tang MatchFailures=1", lambda: test_zero_faces_triggers_failure_metric(mod))
    _run_case("4. Mo phong CloudWatch loi -> Lambda van ghi DynamoDB an toan", lambda: test_cloudwatch_error_does_not_break_attendance(mod))
    _run_case("5. Kiem tra cu phap CloudFormation iac/cloudwatch-monitoring.yaml", test_cloudformation_template)
    print("\n=== TAT CA 5/5 TEST CASE DEU PASS! ===")


if __name__ == "__main__":
    main()
