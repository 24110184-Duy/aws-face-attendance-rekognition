"""
Local demo & unit test suite for Week 4 Wave 1 (Testing/cleanup_week4.py).

Verifies all safety guards, cost optimization, dependency-ordered cleanup,
post-cleanup 10/10 verification, and idempotency 100% locally without AWS
credentials or boto3 installed:
  1. Account ID guard blocks execution on any account != 496147950597.
  2. Read-only --dry-run discovers all 10 project resource groups and deletes nothing.
  3. Cost optimization (--set-log-retention 14) updates retention on all 3 Lambda
     log groups without touching or deleting any service.
  4. Full --execute cleans all 10 project resource groups in dependency order,
     schedules KMS CMK deletion (7 days), preserves unrelated AWS Academy system
     stacks, and achieves 10/10 PASS on --verify.
  5. Re-running --execute on an already-clean account is 100% idempotent.

Usage:
    python -B Testing/test_cleanup_week4_local.py
"""

import importlib.util
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CLEANUP_PATH = REPO_ROOT / "Testing" / "cleanup_week4.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("cleanup_week4", CLEANUP_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeAwsError(Exception):
    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.response = {"Error": {"Code": code, "Message": message or code}}


class FakeAwsAccount:
    """In-memory mock of all 10 AWS services used by cleanup_week4.py."""

    def __init__(self, account_id: str = "496147950597"):
        self.account_id = account_id
        self.collections = {"class-01": 11, "class-02": 7, "class-03": 5}
        self.buckets = {
            "face-attendance-images-hcmute": {
                "objects": [
                    "enroll/class-01/24110184_VoLyQuocDuy.jpg",
                    "uploads/class-01/2026-12-18_buoi1_nhom2.jpg",
                ],
                "notifications": [{"Id": "enroll-trigger"}],
            },
            "face-attendance-web-hcmute": {
                "objects": ["index.html"],
                "notifications": [],
            },
        }
        self.tables = {
            "FaceAttendance-Students": {"status": "ACTIVE", "items": 11},
            "FaceAttendance-Records": {"status": "ACTIVE", "items": 48},
        }
        self.lambdas = {
            "FaceAttendance-EnrollDelete": "Active",
            "FaceAttendance-Match": "Active",
            "FaceAttendance-Query": "Active",
        }
        self.layer_versions = {"FaceAttendance-Pillow": [1, 2]}
        self.apis = [{"id": "abc123api", "name": "FaceAttendance-API"}]
        # Include an unrelated AWS Academy default stack that MUST NEVER be touched!
        self.stacks = {
            "FaceAttendance-Monitoring": "CREATE_COMPLETE",
            "FaceAttendance-Collections": "CREATE_COMPLETE",
            "c240753a60363461f90298771w496147950597": "CREATE_COMPLETE",
        }
        self.alarms = {
            "FaceAttendance-MatchFailures-Alarm": "OK",
            "FaceAttendance-LambdaErrors-Alarm": "OK",
        }
        self.dashboards = {"FaceAttendance-Monitoring-Dashboard"}
        self.log_groups = {
            "/aws/lambda/FaceAttendance-EnrollDelete": {"retention": None, "bytes": 4096},
            "/aws/lambda/FaceAttendance-Match": {"retention": None, "bytes": 32768},
            "/aws/lambda/FaceAttendance-Query": {"retention": None, "bytes": 2048},
        }
        self.kms_key = {
            "KeyId": "37b5c2a9-c93a-4e1f-9d8f-0d487a521d6c",
            "KeyState": "Enabled",
            "DeletionDate": None,
        }
        self.action_order = []

    def clients(self) -> dict:
        env = self

        class _STS:
            def get_caller_identity(self):
                return {"Account": env.account_id}

        class _Rek:
            def describe_collection(self, CollectionId):
                if CollectionId not in env.collections:
                    raise FakeAwsError("ResourceNotFoundException")
                return {"FaceCount": env.collections[CollectionId]}

            def delete_collection(self, CollectionId):
                if CollectionId not in env.collections:
                    raise FakeAwsError("ResourceNotFoundException")
                env.action_order.append(f"rek:delete:{CollectionId}")
                del env.collections[CollectionId]

        class _S3:
            def head_bucket(self, Bucket):
                if Bucket not in env.buckets:
                    raise FakeAwsError("404")

            def list_objects_v2(self, Bucket, **kwargs):
                if Bucket not in env.buckets:
                    raise FakeAwsError("NoSuchBucket")
                return {
                    "Contents": [{"Key": k} for k in env.buckets[Bucket]["objects"]],
                    "IsTruncated": False,
                }

            def list_object_versions(self, Bucket, **kwargs):
                if Bucket not in env.buckets:
                    raise FakeAwsError("NoSuchBucket")
                return {
                    "Versions": [{"Key": k, "VersionId": "null"} for k in env.buckets[Bucket]["objects"]],
                    "DeleteMarkers": [],
                    "IsTruncated": False,
                }

            def put_bucket_notification_configuration(self, Bucket, NotificationConfiguration):
                env.action_order.append(f"s3:clear_notif:{Bucket}")
                env.buckets[Bucket]["notifications"] = []

            def delete_objects(self, Bucket, Delete):
                keys = {o["Key"] for o in Delete["Objects"]}
                env.buckets[Bucket]["objects"] = [
                    k for k in env.buckets[Bucket]["objects"] if k not in keys
                ]

            def delete_bucket(self, Bucket):
                if env.buckets[Bucket]["objects"]:
                    raise FakeAwsError("BucketNotEmpty", "Bucket must be emptied before delete")
                env.action_order.append(f"s3:delete_bucket:{Bucket}")
                del env.buckets[Bucket]

        class _DDB:
            def describe_table(self, TableName):
                if TableName not in env.tables:
                    raise FakeAwsError("ResourceNotFoundException")
                t = env.tables[TableName]
                return {"Table": {"TableStatus": t["status"], "ItemCount": t["items"]}}

            def delete_table(self, TableName):
                if TableName not in env.tables:
                    raise FakeAwsError("ResourceNotFoundException")
                env.action_order.append(f"ddb:delete:{TableName}")
                del env.tables[TableName]

        class _Lam:
            def get_function_configuration(self, FunctionName):
                if FunctionName not in env.lambdas:
                    raise FakeAwsError("ResourceNotFoundException")
                return {"State": env.lambdas[FunctionName]}

            def delete_function(self, FunctionName):
                if FunctionName not in env.lambdas:
                    raise FakeAwsError("ResourceNotFoundException")
                env.action_order.append(f"lambda:delete:{FunctionName}")
                del env.lambdas[FunctionName]

            def list_layer_versions(self, LayerName, **kwargs):
                vers = env.layer_versions.get(LayerName, [])
                return {"LayerVersions": [{"Version": v} for v in vers]}

            def delete_layer_version(self, LayerName, VersionNumber):
                env.action_order.append(f"layer:delete:{LayerName}:{VersionNumber}")
                env.layer_versions[LayerName].remove(VersionNumber)

        class _ApiGw:
            def get_rest_apis(self, **kwargs):
                return {"items": list(env.apis)}

            def delete_rest_api(self, restApiId):
                env.action_order.append(f"apigw:delete:{restApiId}")
                env.apis = [a for a in env.apis if a["id"] != restApiId]

        class _CFN:
            def describe_stacks(self, StackName):
                if StackName not in env.stacks:
                    raise FakeAwsError("ValidationError", f"Stack with id {StackName} does not exist")
                return {"Stacks": [{"StackStatus": env.stacks[StackName]}]}

            def delete_stack(self, StackName):
                if StackName not in env.stacks:
                    raise FakeAwsError("ValidationError", f"Stack with id {StackName} does not exist")
                env.action_order.append(f"cfn:delete:{StackName}")
                del env.stacks[StackName]
                # Simulate CloudFormation deleting managed resources
                if StackName == "FaceAttendance-Monitoring":
                    env.alarms.clear()
                    env.dashboards.discard("FaceAttendance-Monitoring-Dashboard")
                elif StackName == "FaceAttendance-Collections":
                    env.collections.clear()

        class _CW:
            def describe_alarms(self, AlarmNames):
                return {
                    "MetricAlarms": [
                        {"AlarmName": n, "StateValue": env.alarms[n]}
                        for n in AlarmNames
                        if n in env.alarms
                    ]
                }

            def delete_alarms(self, AlarmNames):
                for n in AlarmNames:
                    env.alarms.pop(n, None)

            def get_dashboard(self, DashboardName):
                if DashboardName not in env.dashboards:
                    raise FakeAwsError("ResourceNotFound")
                return {"DashboardName": DashboardName}

            def delete_dashboards(self, DashboardNames):
                for n in DashboardNames:
                    env.dashboards.discard(n)

        class _Logs:
            def describe_log_groups(self, logGroupNamePrefix):
                return {
                    "logGroups": [
                        {
                            "logGroupName": k,
                            "retentionInDays": v["retention"],
                            "storedBytes": v["bytes"],
                        }
                        for k, v in env.log_groups.items()
                        if k.startswith(logGroupNamePrefix)
                    ]
                }

            def put_retention_policy(self, logGroupName, retentionInDays):
                env.log_groups[logGroupName]["retention"] = retentionInDays

            def delete_log_group(self, logGroupName):
                if logGroupName not in env.log_groups:
                    raise FakeAwsError("ResourceNotFoundException")
                env.action_order.append(f"logs:delete:{logGroupName}")
                del env.log_groups[logGroupName]

        class _KMS:
            def describe_key(self, KeyId):
                return {"KeyMetadata": dict(env.kms_key)}

            def schedule_key_deletion(self, KeyId, PendingWindowInDays):
                env.action_order.append(f"kms:schedule:{PendingWindowInDays}d")
                env.kms_key["KeyState"] = "PendingDeletion"
                env.kms_key["DeletionDate"] = "2027-01-06T00:00:00Z"
                return {"DeletionDate": env.kms_key["DeletionDate"]}

        return {
            "sts": _STS(),
            "rekognition": _Rek(),
            "s3": _S3(),
            "dynamodb": _DDB(),
            "lambda": _Lam(),
            "apigateway": _ApiGw(),
            "cloudformation": _CFN(),
            "cloudwatch": _CW(),
            "logs": _Logs(),
            "kms": _KMS(),
        }


def test_account_guard(mod):
    print("\n[TEST 1] Chan chay sai AWS Account ID (chi cho phep 496147950597)")
    wrong = FakeAwsAccount(account_id="999999999999")
    try:
        mod.verify_account(wrong.clients())
        raise AssertionError("Should have blocked wrong account")
    except RuntimeError as exc:
        print(f"  Chan dung quy dinh: {exc}")
        print("  -> PASS")


def test_dry_run_is_read_only(mod):
    print("\n[TEST 2] Che do --dry-run liet ke du 10 nhom tai nguyen va KHONG xoa gi")
    aws = FakeAwsAccount()
    c = aws.clients()
    inv = mod.discover_resources(c)
    report = mod.format_inventory_report(aws.account_id, inv)
    print(report)
    assert len(aws.action_order) == 0
    assert inv["rekognition_collections"]["class-01"]["face_count"] == 11
    assert inv["s3_buckets"]["face-attendance-images-hcmute"]["objects"] == 2
    assert inv["kms_cmk"]["state"] == "Enabled"
    print("  -> PASS (0 thay doi tren tai nguyen)")


def test_log_retention_optimization(mod):
    print("\n[TEST 3] Toi uu chi phi --set-log-retention 14 (khong anh huong he thong)")
    aws = FakeAwsAccount()
    res = mod.apply_log_retention(aws.clients(), retention_days=14)
    assert len(res["updated"]) == 3
    assert all(v["retention"] == 14 for v in aws.log_groups.values())
    assert len(aws.collections) == 3 and len(aws.tables) == 2
    print(f"  Da cai retention=14 ngay cho {len(res['updated'])}/3 Lambda Log Groups")
    print("  -> PASS")


def test_execute_cleanup_and_verify(mod):
    print("\n[TEST 4] Chay --execute don sach toan bo + bao toan stack he thong + --verify 10/10 PASS")
    aws = FakeAwsAccount()
    c = aws.clients()
    actions = mod.execute_cleanup(c, poll_sec=0.0)
    ver = mod.verify_clean_state(c)
    print(mod.format_verify_report(aws.account_id, ver))

    assert ver["all_passed"] is True
    assert ver["passed"] == 10 and ver["failed"] == 0
    assert actions["s3_notifications"] == "cleared"
    assert aws.kms_key["KeyState"] == "PendingDeletion"
    # Verify AWS Academy system stack was NEVER touched
    assert "c240753a60363461f90298771w496147950597" in aws.stacks
    # Verify S3 notifications cleared before Lambda deletion
    assert aws.action_order[0] == "s3:clear_notif:face-attendance-images-hcmute"
    print("  -> PASS (10/10 PASS, stack he thong AWS Academy duoc giu nguyen)")


def test_idempotent_rerun(mod):
    print("\n[TEST 5] Chay lai --execute lan 2 tren tai khoan da sach (Idempotent)")
    aws = FakeAwsAccount()
    c = aws.clients()
    mod.execute_cleanup(c, poll_sec=0.0)
    second_actions = mod.execute_cleanup(c, poll_sec=0.0)
    ver = mod.verify_clean_state(c)
    assert ver["all_passed"] is True
    assert second_actions["api_gateway"] == "already_absent"
    assert "already_pending_deletion" in second_actions["kms_cmk"]
    print("  Chay lap lai lan 2 khong loi, verify van 10/10 PASS")
    print("  -> PASS")


def main():
    print("=== DEMO & UNIT TEST TUAN 4 - DOT 1 (CLEANUP, LOG RETENTION & VERIFY) ===")
    mod = _load_module()
    test_account_guard(mod)
    test_dry_run_is_read_only(mod)
    test_log_retention_optimization(mod)
    test_execute_cleanup_and_verify(mod)
    test_idempotent_rerun(mod)
    print("\n=== TAT CA 5/5 TEST CASE TUAN 4 DOT 1 DEU PASS! ===")


if __name__ == "__main__":
    main()
