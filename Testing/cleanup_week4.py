#!/usr/bin/env python3
"""
Week 4 Resource Cleanup, Log-Retention Cost Optimization & Post-Cleanup Verification
Student Attendance via Face Recognition with Amazon Rekognition (AWS)

Safety-first design:
  - Defaults to READ-ONLY `--dry-run` (never deletes anything by accident).
  - Refuses to run if AWS Account ID != 496147950597.
  - Only touches explicitly named project resources (never touches LabRole or
    AWS Academy system stacks).
  - Requires `--execute --confirm-delete-all` (or interactive confirmation on TTY)
    so the demo environment is never wiped before the Demo Video is finalized.

Usage on AWS CloudShell:
  1) Inspect all existing project resources (read-only):
       bash Testing/cleanup_week4.sh --dry-run

  2) Apply CloudWatch Log retention cost optimization (before cleanup / demo):
       bash Testing/cleanup_week4.sh --set-log-retention 14

  3) Execute full resource & biometric data cleanup (ONLY AFTER demo video is done!):
       bash Testing/cleanup_week4.sh --execute --confirm-delete-all

  4) Verify 100% clean post-cleanup state (10/10 PASS for Week 4 evidence):
       bash Testing/cleanup_week4.sh --verify
"""

import argparse
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

REGION = os.environ.get("AWS_REGION", "us-east-1")
EXPECTED_ACCOUNT = "496147950597"

# Explicitly scoped project resources ONLY (never touches LabRole or AWS Academy defaults)
REKOGNITION_COLLECTIONS = ("class-01", "class-02", "class-03")
S3_BUCKETS = ("face-attendance-images-hcmute", "face-attendance-web-hcmute")
IMAGES_BUCKET = "face-attendance-images-hcmute"
DYNAMODB_TABLES = (
    "FaceAttendance-Students",
    "FaceAttendance-Records",
    "FaceAttendance-Records-Restored",
)
LAMBDA_FUNCTIONS = (
    "FaceAttendance-EnrollDelete",
    "FaceAttendance-Match",
    "FaceAttendance-Query",
)
LAMBDA_LAYER_NAME = "FaceAttendance-Pillow"
API_GATEWAY_NAME = "FaceAttendance-API"
CFN_STACKS = ("FaceAttendance-Monitoring", "FaceAttendance-Collections")
CLOUDWATCH_ALARMS = (
    "FaceAttendance-MatchFailures-Alarm",
    "FaceAttendance-LambdaErrors-Alarm",
)
CLOUDWATCH_DASHBOARD = "FaceAttendance-Monitoring-Dashboard"
LOG_GROUPS = tuple(f"/aws/lambda/{fn}" for fn in LAMBDA_FUNCTIONS)
KMS_ALIAS = "alias/face-attendance-key"
KMS_FALLBACK_KEY_ID = "37b5c2a9-c93a-4e1f-9d8f-0d487a521d6c"
KMS_PENDING_DAYS = 7

UTC = dt.timezone.utc


def _err_code(exc: Exception) -> str:
    resp = getattr(exc, "response", None)
    if isinstance(resp, dict):
        return resp.get("Error", {}).get("Code", "")
    return ""


def _utc_now_iso() -> str:
    return dt.datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def create_aws_clients(region: str = REGION) -> dict:
    import boto3
    from botocore.config import Config

    cfg = Config(connect_timeout=10, read_timeout=30, retries={"max_attempts": 3, "mode": "standard"})
    services = (
        "sts",
        "s3",
        "rekognition",
        "dynamodb",
        "lambda",
        "apigateway",
        "cloudformation",
        "cloudwatch",
        "logs",
        "kms",
    )
    return {svc: boto3.client(svc, region_name=region, config=cfg) for svc in services}


def verify_account(clients: dict, expected_account: str = EXPECTED_ACCOUNT) -> str:
    account = clients["sts"].get_caller_identity()["Account"]
    if account != expected_account:
        raise RuntimeError(
            f"Refusing to run on unexpected AWS account '{account}' "
            f"(expected '{expected_account}')."
        )
    return account


# ---------------------------------------------------------------------------
# Discovery helpers (read-only)
# ---------------------------------------------------------------------------

def _list_s3_objects_count(s3, bucket: str):
    """Return (exists, object_count, version_count)."""
    try:
        s3.head_bucket(Bucket=bucket)
    except Exception as exc:
        if _err_code(exc) in ("404", "NoSuchBucket", "NotFound"):
            return False, 0, 0
        raise

    obj_count = 0
    token = None
    while True:
        kwargs = {"Bucket": bucket}
        if token:
            kwargs["ContinuationToken"] = token
        resp = s3.list_objects_v2(**kwargs)
        obj_count += len(resp.get("Contents", []))
        if not resp.get("IsTruncated"):
            break
        token = resp.get("NextContinuationToken")

    ver_count = 0
    key_marker = None
    ver_marker = None
    while True:
        kwargs = {"Bucket": bucket}
        if key_marker:
            kwargs["KeyMarker"] = key_marker
        if ver_marker:
            kwargs["VersionIdMarker"] = ver_marker
        resp = s3.list_object_versions(**kwargs)
        ver_count += len(resp.get("Versions", [])) + len(resp.get("DeleteMarkers", []))
        if not resp.get("IsTruncated"):
            break
        key_marker = resp.get("NextKeyMarker")
        ver_marker = resp.get("NextVersionIdMarker")

    return True, obj_count, ver_count


def _find_rest_apis(apigw, name: str = API_GATEWAY_NAME) -> list:
    found = []
    position = None
    while True:
        kwargs = {"limit": 500}
        if position:
            kwargs["position"] = position
        resp = apigw.get_rest_apis(**kwargs)
        for item in resp.get("items", []):
            if item.get("name") == name:
                found.append({"id": item["id"], "name": item["name"]})
        position = resp.get("position")
        if not position:
            break
    return found


def _list_layer_versions(lam, layer_name: str = LAMBDA_LAYER_NAME) -> list:
    versions = []
    marker = None
    while True:
        kwargs = {"LayerName": layer_name}
        if marker:
            kwargs["Marker"] = marker
        try:
            resp = lam.list_layer_versions(**kwargs)
        except Exception as exc:
            if _err_code(exc) == "ResourceNotFoundException":
                return []
            raise
        for v in resp.get("LayerVersions", []):
            versions.append(v["Version"])
        marker = resp.get("NextMarker")
        if not marker:
            break
    return sorted(versions)


def _describe_kms_key(kms) -> dict:
    """Resolve KMS CMK by alias first, falling back to known KeyId."""
    for target in (KMS_ALIAS, KMS_FALLBACK_KEY_ID):
        try:
            meta = kms.describe_key(KeyId=target)["KeyMetadata"]
            return {
                "exists": True,
                "key_id": meta["KeyId"],
                "state": meta.get("KeyState", "Unknown"),
                "deletion_date": str(meta.get("DeletionDate")) if meta.get("DeletionDate") else None,
            }
        except Exception as exc:
            if _err_code(exc) == "NotFoundException":
                continue
            raise
    return {"exists": False, "key_id": None, "state": "NotFound", "deletion_date": None}


def discover_resources(clients: dict) -> dict:
    """Collect a read-only inventory of all project resources."""
    inv = {}

    # 1. Rekognition Collections
    collections = {}
    for cid in REKOGNITION_COLLECTIONS:
        try:
            desc = clients["rekognition"].describe_collection(CollectionId=cid)
            collections[cid] = {"exists": True, "face_count": desc.get("FaceCount", 0)}
        except Exception as exc:
            if _err_code(exc) == "ResourceNotFoundException":
                collections[cid] = {"exists": False, "face_count": 0}
            else:
                raise
    inv["rekognition_collections"] = collections

    # 2. S3 Buckets
    buckets = {}
    for b in S3_BUCKETS:
        exists, objs, vers = _list_s3_objects_count(clients["s3"], b)
        buckets[b] = {"exists": exists, "objects": objs, "versions_and_markers": vers}
    inv["s3_buckets"] = buckets

    # 3. DynamoDB Tables
    tables = {}
    for tbl in DYNAMODB_TABLES:
        try:
            t = clients["dynamodb"].describe_table(TableName=tbl)["Table"]
            tables[tbl] = {
                "exists": True,
                "status": t.get("TableStatus", "Unknown"),
                "item_count": t.get("ItemCount", 0),
            }
        except Exception as exc:
            if _err_code(exc) == "ResourceNotFoundException":
                tables[tbl] = {"exists": False, "status": "NotFound", "item_count": 0}
            else:
                raise
    inv["dynamodb_tables"] = tables

    # 4. Lambda Functions
    lambdas = {}
    for fn in LAMBDA_FUNCTIONS:
        try:
            cfg = clients["lambda"].get_function_configuration(FunctionName=fn)
            lambdas[fn] = {"exists": True, "state": cfg.get("State", "Unknown")}
        except Exception as exc:
            if _err_code(exc) == "ResourceNotFoundException":
                lambdas[fn] = {"exists": False, "state": "NotFound"}
            else:
                raise
    inv["lambda_functions"] = lambdas

    # 5. Lambda Layer
    inv["lambda_layer"] = {
        "name": LAMBDA_LAYER_NAME,
        "versions": _list_layer_versions(clients["lambda"], LAMBDA_LAYER_NAME),
    }

    # 6. API Gateway
    inv["api_gateways"] = _find_rest_apis(clients["apigateway"], API_GATEWAY_NAME)

    # 7. CloudFormation Stacks (only project stacks!)
    stacks = {}
    for st in CFN_STACKS:
        try:
            s = clients["cloudformation"].describe_stacks(StackName=st)["Stacks"][0]
            status = s.get("StackStatus", "Unknown")
            stacks[st] = {
                "exists": status != "DELETE_COMPLETE",
                "status": status,
            }
        except Exception as exc:
            msg = str(exc)
            if _err_code(exc) == "ValidationError" and "does not exist" in msg:
                stacks[st] = {"exists": False, "status": "NotFound"}
            else:
                raise
    inv["cloudformation_stacks"] = stacks

    # 8. CloudWatch Alarms & Dashboard
    alarms_resp = clients["cloudwatch"].describe_alarms(
        AlarmNames=list(CLOUDWATCH_ALARMS)
    ).get("MetricAlarms", [])
    existing_alarms = {a["AlarmName"]: a.get("StateValue", "Unknown") for a in alarms_resp}
    inv["cloudwatch_alarms"] = {
        name: {"exists": name in existing_alarms, "state": existing_alarms.get(name, "NotFound")}
        for name in CLOUDWATCH_ALARMS
    }

    try:
        clients["cloudwatch"].get_dashboard(DashboardName=CLOUDWATCH_DASHBOARD)
        dash_exists = True
    except Exception as exc:
        if _err_code(exc) in ("ResourceNotFound", "DashboardNotFoundError"):
            dash_exists = False
        else:
            raise
    inv["cloudwatch_dashboard"] = {"name": CLOUDWATCH_DASHBOARD, "exists": dash_exists}

    # 9. CloudWatch Log Groups
    log_groups = {}
    for lg in LOG_GROUPS:
        resp = clients["logs"].describe_log_groups(logGroupNamePrefix=lg)
        match = next((g for g in resp.get("logGroups", []) if g.get("logGroupName") == lg), None)
        if match:
            log_groups[lg] = {
                "exists": True,
                "retention_days": match.get("retentionInDays"),
                "stored_bytes": match.get("storedBytes", 0),
            }
        else:
            log_groups[lg] = {"exists": False, "retention_days": None, "stored_bytes": 0}
    inv["cloudwatch_log_groups"] = log_groups

    # 10. KMS CMK
    inv["kms_cmk"] = _describe_kms_key(clients["kms"])

    return inv


# ---------------------------------------------------------------------------
# Cost optimization helper: set CloudWatch Log retention
# ---------------------------------------------------------------------------

def apply_log_retention(clients: dict, retention_days: int = 14) -> dict:
    """Set CloudWatch Log Group retention policy on all existing Lambda log groups."""
    valid_days = {1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1827, 3653}
    if retention_days not in valid_days:
        raise ValueError(f"Unsupported CloudWatch retentionInDays={retention_days}")

    inv = discover_resources(clients)
    updated = []
    skipped = []
    for lg, info in inv["cloudwatch_log_groups"].items():
        if not info["exists"]:
            skipped.append(lg)
            continue
        clients["logs"].put_retention_policy(
            logGroupName=lg,
            retentionInDays=retention_days,
        )
        updated.append(lg)
    return {"retention_days": retention_days, "updated": updated, "skipped_missing": skipped}


# ---------------------------------------------------------------------------
# Execution helpers (dependency-ordered, idempotent)
# ---------------------------------------------------------------------------

def _empty_and_delete_bucket(s3, bucket: str) -> dict:
    exists, _, _ = _list_s3_objects_count(s3, bucket)
    if not exists:
        return {"status": "already_absent", "deleted_objects": 0}

    # Clear S3 event notifications on images bucket first
    if bucket == IMAGES_BUCKET:
        try:
            s3.put_bucket_notification_configuration(
                Bucket=bucket,
                NotificationConfiguration={},
            )
        except Exception:
            pass

    deleted_total = 0

    # Delete all versions & delete markers (works whether versioning is enabled or not)
    key_marker = None
    ver_marker = None
    while True:
        kwargs = {"Bucket": bucket}
        if key_marker:
            kwargs["KeyMarker"] = key_marker
        if ver_marker:
            kwargs["VersionIdMarker"] = ver_marker
        resp = s3.list_object_versions(**kwargs)
        batch = []
        for entry in resp.get("Versions", []) + resp.get("DeleteMarkers", []):
            item = {"Key": entry["Key"]}
            if entry.get("VersionId") and entry["VersionId"] != "null":
                item["VersionId"] = entry["VersionId"]
            batch.append(item)
        if batch:
            for i in range(0, len(batch), 1000):
                s3.delete_objects(Bucket=bucket, Delete={"Objects": batch[i : i + 1000], "Quiet": True})
                deleted_total += len(batch[i : i + 1000])
        if not resp.get("IsTruncated"):
            break
        key_marker = resp.get("NextKeyMarker")
        ver_marker = resp.get("NextVersionIdMarker")

    # Fallback plain object deletion (in case any unversioned objects remain)
    token = None
    while True:
        kwargs = {"Bucket": bucket}
        if token:
            kwargs["ContinuationToken"] = token
        resp = s3.list_objects_v2(**kwargs)
        objs = [{"Key": o["Key"]} for o in resp.get("Contents", [])]
        if objs:
            for i in range(0, len(objs), 1000):
                s3.delete_objects(Bucket=bucket, Delete={"Objects": objs[i : i + 1000], "Quiet": True})
                deleted_total += len(objs[i : i + 1000])
        if not resp.get("IsTruncated"):
            break
        token = resp.get("NextContinuationToken")

    s3.delete_bucket(Bucket=bucket)
    return {"status": "deleted", "deleted_objects": deleted_total}


def _wait_stack_deleted(cfn, stack_name: str, poll_sec: float = 5.0, timeout_sec: float = 300.0):
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() <= deadline:
        try:
            st = cfn.describe_stacks(StackName=stack_name)["Stacks"][0]
            status = st.get("StackStatus", "")
            if status == "DELETE_COMPLETE":
                return
            if status == "DELETE_FAILED":
                raise RuntimeError(f"CloudFormation stack '{stack_name}' failed to delete.")
        except Exception as exc:
            if _err_code(exc) == "ValidationError" and "does not exist" in str(exc):
                return
            raise
        time.sleep(poll_sec)
    raise TimeoutError(f"Timed out waiting for stack '{stack_name}' deletion.")


def _wait_table_deleted(ddb, table_name: str, poll_sec: float = 4.0, timeout_sec: float = 180.0):
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() <= deadline:
        try:
            ddb.describe_table(TableName=table_name)
        except Exception as exc:
            if _err_code(exc) == "ResourceNotFoundException":
                return
            raise
        time.sleep(poll_sec)
    raise TimeoutError(f"Timed out waiting for DynamoDB table '{table_name}' deletion.")


def execute_cleanup(clients: dict, poll_sec: float = 5.0) -> dict:
    """
    Delete all project resources in dependency-safe order.
    Idempotent: safely skips resources that are already absent or PendingDeletion.
    """
    actions = {}

    # Step 1: Clear S3 Event Notifications on private images bucket
    try:
        clients["s3"].head_bucket(Bucket=IMAGES_BUCKET)
        clients["s3"].put_bucket_notification_configuration(
            Bucket=IMAGES_BUCKET, NotificationConfiguration={}
        )
        actions["s3_notifications"] = "cleared"
    except Exception as exc:
        if _err_code(exc) in ("404", "NoSuchBucket", "NotFound"):
            actions["s3_notifications"] = "bucket_already_absent"
        else:
            raise

    # Step 2: Delete API Gateway REST API
    apis = _find_rest_apis(clients["apigateway"], API_GATEWAY_NAME)
    deleted_apis = []
    for api in apis:
        clients["apigateway"].delete_rest_api(restApiId=api["id"])
        deleted_apis.append(api["id"])
    actions["api_gateway"] = deleted_apis if deleted_apis else "already_absent"

    # Step 3: Delete Lambda functions
    lam_res = {}
    for fn in LAMBDA_FUNCTIONS:
        try:
            clients["lambda"].delete_function(FunctionName=fn)
            lam_res[fn] = "deleted"
        except Exception as exc:
            if _err_code(exc) == "ResourceNotFoundException":
                lam_res[fn] = "already_absent"
            else:
                raise
    actions["lambda_functions"] = lam_res

    # Step 4: Delete all versions of Pillow Lambda Layer
    layer_versions = _list_layer_versions(clients["lambda"], LAMBDA_LAYER_NAME)
    for ver in layer_versions:
        clients["lambda"].delete_layer_version(LayerName=LAMBDA_LAYER_NAME, VersionNumber=ver)
    actions["lambda_layer"] = (
        f"deleted_versions:{layer_versions}" if layer_versions else "already_absent"
    )

    # Step 5: Delete CloudFormation stacks (Monitoring & Collections)
    cfn_res = {}
    for st in CFN_STACKS:
        try:
            info = clients["cloudformation"].describe_stacks(StackName=st)["Stacks"][0]
            if info.get("StackStatus") == "DELETE_COMPLETE":
                cfn_res[st] = "already_absent"
                continue
        except Exception as exc:
            if _err_code(exc) == "ValidationError" and "does not exist" in str(exc):
                cfn_res[st] = "already_absent"
                continue
            raise
        clients["cloudformation"].delete_stack(StackName=st)
        _wait_stack_deleted(clients["cloudformation"], st, poll_sec=poll_sec)
        cfn_res[st] = "deleted"
    actions["cloudformation_stacks"] = cfn_res

    # Step 6: Fallback delete any lingering CloudWatch Alarms, Dashboard, or Rekognition Collections
    remaining_alarms = clients["cloudwatch"].describe_alarms(
        AlarmNames=list(CLOUDWATCH_ALARMS)
    ).get("MetricAlarms", [])
    if remaining_alarms:
        clients["cloudwatch"].delete_alarms(
            AlarmNames=[a["AlarmName"] for a in remaining_alarms]
        )
        actions["cloudwatch_alarms_fallback"] = [a["AlarmName"] for a in remaining_alarms]
    else:
        actions["cloudwatch_alarms_fallback"] = "none_remaining"

    try:
        clients["cloudwatch"].get_dashboard(DashboardName=CLOUDWATCH_DASHBOARD)
        clients["cloudwatch"].delete_dashboards(DashboardNames=[CLOUDWATCH_DASHBOARD])
        actions["cloudwatch_dashboard_fallback"] = "deleted"
    except Exception as exc:
        if _err_code(exc) in ("ResourceNotFound", "DashboardNotFoundError"):
            actions["cloudwatch_dashboard_fallback"] = "none_remaining"
        else:
            raise

    rek_res = {}
    for cid in REKOGNITION_COLLECTIONS:
        try:
            clients["rekognition"].delete_collection(CollectionId=cid)
            rek_res[cid] = "deleted_fallback"
        except Exception as exc:
            if _err_code(exc) == "ResourceNotFoundException":
                rek_res[cid] = "already_absent"
            else:
                raise
    actions["rekognition_collections"] = rek_res

    # Step 7: Delete CloudWatch Log Groups
    lg_res = {}
    for lg in LOG_GROUPS:
        try:
            clients["logs"].delete_log_group(logGroupName=lg)
            lg_res[lg] = "deleted"
        except Exception as exc:
            if _err_code(exc) == "ResourceNotFoundException":
                lg_res[lg] = "already_absent"
            else:
                raise
    actions["cloudwatch_log_groups"] = lg_res

    # Step 8: Empty & Delete S3 Buckets (Consent biometric images + static website)
    s3_res = {}
    for b in S3_BUCKETS:
        s3_res[b] = _empty_and_delete_bucket(clients["s3"], b)
    actions["s3_buckets"] = s3_res

    # Step 9: Delete DynamoDB Tables (Students, Records, and any stray Restored table)
    ddb_res = {}
    for tbl in DYNAMODB_TABLES:
        try:
            clients["dynamodb"].delete_table(TableName=tbl)
            _wait_table_deleted(clients["dynamodb"], tbl, poll_sec=poll_sec)
            ddb_res[tbl] = "deleted"
        except Exception as exc:
            if _err_code(exc) == "ResourceNotFoundException":
                ddb_res[tbl] = "already_absent"
            else:
                raise
    actions["dynamodb_tables"] = ddb_res

    # Step 10: Schedule KMS CMK deletion (7-day minimum AWS window; keep alias for auditability)
    kms_info = _describe_kms_key(clients["kms"])
    if not kms_info["exists"]:
        actions["kms_cmk"] = "already_absent"
    elif kms_info["state"] == "PendingDeletion":
        actions["kms_cmk"] = f"already_pending_deletion ({kms_info['key_id']})"
    else:
        resp = clients["kms"].schedule_key_deletion(
            KeyId=kms_info["key_id"],
            PendingWindowInDays=KMS_PENDING_DAYS,
        )
        actions["kms_cmk"] = (
            f"scheduled_deletion_in_{KMS_PENDING_DAYS}d "
            f"(key={kms_info['key_id']}, date={resp.get('DeletionDate')})"
        )

    return actions


# ---------------------------------------------------------------------------
# Post-cleanup verification (10 read-only checks)
# ---------------------------------------------------------------------------

def verify_clean_state(clients: dict) -> dict:
    """Verify all 10 project resource groups are cleanly removed (or PendingDeletion for KMS)."""
    inv = discover_resources(clients)
    checks = []

    def _add(tc: str, name: str, ok: bool, detail: str):
        checks.append({"id": tc, "name": name, "status": "PASS" if ok else "FAIL", "detail": detail})

    # VC01: Rekognition Collections (Consent compliance)
    rem_cols = [c for c, v in inv["rekognition_collections"].items() if v["exists"]]
    _add(
        "VC01",
        "Rekognition collections deleted (Consent)",
        len(rem_cols) == 0,
        "0/3 collections remaining" if not rem_cols else f"Remaining: {rem_cols}",
    )

    # VC02: S3 Buckets (biometric images + static web)
    rem_buckets = [b for b, v in inv["s3_buckets"].items() if v["exists"]]
    _add(
        "VC02",
        "S3 buckets emptied & deleted",
        len(rem_buckets) == 0,
        "0/2 buckets remaining" if not rem_buckets else f"Remaining: {rem_buckets}",
    )

    # VC03: DynamoDB Tables
    rem_tables = [t for t, v in inv["dynamodb_tables"].items() if v["exists"]]
    _add(
        "VC03",
        "DynamoDB tables deleted",
        len(rem_tables) == 0,
        "0/3 tables remaining" if not rem_tables else f"Remaining: {rem_tables}",
    )

    # VC04: Lambda Functions
    rem_lambdas = [f for f, v in inv["lambda_functions"].items() if v["exists"]]
    _add(
        "VC04",
        "Lambda functions deleted",
        len(rem_lambdas) == 0,
        "0/3 functions remaining" if not rem_lambdas else f"Remaining: {rem_lambdas}",
    )

    # VC05: Pillow Lambda Layer
    rem_vers = inv["lambda_layer"]["versions"]
    _add(
        "VC05",
        "Lambda Pillow layer versions deleted",
        len(rem_vers) == 0,
        "0 layer versions remaining" if not rem_vers else f"Remaining versions: {rem_vers}",
    )

    # VC06: API Gateway
    rem_apis = inv["api_gateways"]
    _add(
        "VC06",
        "API Gateway FaceAttendance-API deleted",
        len(rem_apis) == 0,
        "0 matching REST APIs remaining" if not rem_apis else f"Remaining: {rem_apis}",
    )

    # VC07: CloudFormation Stacks
    rem_stacks = [s for s, v in inv["cloudformation_stacks"].items() if v["exists"]]
    _add(
        "VC07",
        "CloudFormation stacks deleted",
        len(rem_stacks) == 0,
        "0/2 project stacks remaining" if not rem_stacks else f"Remaining: {rem_stacks}",
    )

    # VC08: CloudWatch Alarms & Dashboard
    rem_alarms = [a for a, v in inv["cloudwatch_alarms"].items() if v["exists"]]
    dash_exists = inv["cloudwatch_dashboard"]["exists"]
    _add(
        "VC08",
        "CloudWatch alarms & dashboard deleted",
        len(rem_alarms) == 0 and not dash_exists,
        "0 alarms, dashboard absent"
        if (not rem_alarms and not dash_exists)
        else f"Alarms={rem_alarms}, dashboard_exists={dash_exists}",
    )

    # VC09: CloudWatch Log Groups
    rem_logs = [lg for lg, v in inv["cloudwatch_log_groups"].items() if v["exists"]]
    _add(
        "VC09",
        "Lambda CloudWatch Log Groups deleted",
        len(rem_logs) == 0,
        "0/3 log groups remaining" if not rem_logs else f"Remaining: {rem_logs}",
    )

    # VC10: KMS CMK PendingDeletion (or absent)
    kms = inv["kms_cmk"]
    kms_ok = (not kms["exists"]) or (kms["state"] == "PendingDeletion")
    _add(
        "VC10",
        "KMS CMK scheduled for deletion (7d)",
        kms_ok,
        f"state={kms['state']} (key={kms['key_id']})",
    )

    passed = sum(1 for c in checks if c["status"] == "PASS")
    return {
        "total": len(checks),
        "passed": passed,
        "failed": len(checks) - passed,
        "all_passed": passed == len(checks),
        "checks": checks,
    }


def format_inventory_report(account: str, inv: dict) -> str:
    lines = [
        "=" * 76,
        "FACE ATTENDANCE - WEEK 4 RESOURCE INVENTORY (DRY-RUN / READ-ONLY)",
        f"AWS Account: {account} | Region: {REGION} | UTC: {_utc_now_iso()}",
        "=" * 76,
    ]
    for cid, info in inv["rekognition_collections"].items():
        lines.append(
            f"  Rekognition {cid:<10}: {'EXISTS' if info['exists'] else 'ABSENT'} "
            f"(faces={info['face_count']})"
        )
    for b, info in inv["s3_buckets"].items():
        lines.append(
            f"  S3 Bucket   {b:<30}: {'EXISTS' if info['exists'] else 'ABSENT'} "
            f"(objects={info['objects']}, versions={info['versions_and_markers']})"
        )
    for tbl, info in inv["dynamodb_tables"].items():
        lines.append(
            f"  DynamoDB    {tbl:<31}: {info['status']} (approx_items={info['item_count']})"
        )
    for fn, info in inv["lambda_functions"].items():
        lines.append(f"  Lambda      {fn:<31}: {info['state']}")
    lines.append(
        f"  Layer       {LAMBDA_LAYER_NAME:<31}: versions={inv['lambda_layer']['versions']}"
    )
    lines.append(
        f"  API Gateway {API_GATEWAY_NAME:<31}: count={len(inv['api_gateways'])}"
    )
    for st, info in inv["cloudformation_stacks"].items():
        lines.append(f"  CFN Stack   {st:<31}: {info['status']}")
    for a, info in inv["cloudwatch_alarms"].items():
        lines.append(f"  CW Alarm    {a:<35}: {info['state']}")
    lines.append(
        f"  Dashboard   {CLOUDWATCH_DASHBOARD:<35}: "
        f"{'EXISTS' if inv['cloudwatch_dashboard']['exists'] else 'ABSENT'}"
    )
    for lg, info in inv["cloudwatch_log_groups"].items():
        ret = f"{info['retention_days']}d" if info["retention_days"] else "Never expire"
        lines.append(
            f"  Log Group   {lg:<42}: "
            f"{'EXISTS' if info['exists'] else 'ABSENT'} (retention={ret})"
        )
    kms = inv["kms_cmk"]
    lines.append(f"  KMS CMK     {KMS_ALIAS:<31}: {kms['state']} (id={kms['key_id']})")
    lines.append("=" * 76)
    lines.append("DRY-RUN COMPLETE: No resources were modified or deleted.")
    return "\n".join(lines)


def format_verify_report(account: str, ver: dict) -> str:
    lines = [
        "=" * 76,
        "FACE ATTENDANCE - WEEK 4 POST-CLEANUP VERIFICATION (READ-ONLY)",
        f"AWS Account: {account} | Region: {REGION} | UTC: {_utc_now_iso()}",
        "=" * 76,
    ]
    for c in ver["checks"]:
        lines.append(f"[{c['status']}] {c['id']} {c['name']}: {c['detail']}")
    lines.append("=" * 76)
    lines.append(
        f"TOTAL: {ver['total']} | PASS: {ver['passed']} | FAIL: {ver['failed']} | "
        f"RESULT: {'ALL CLEANUP CHECKS PASSED' if ver['all_passed'] else 'REMAINING RESOURCES FOUND'}"
    )
    lines.append("=" * 76)
    return "\n".join(lines)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Week 4 Resource Cleanup, Log-Retention Optimization & Verification"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="Read-only inventory of existing project resources (default)",
    )
    mode.add_argument(
        "--set-log-retention",
        type=int,
        metavar="DAYS",
        help="Cost optimization: set CloudWatch Log retention (e.g., 14 days) on Lambda log groups",
    )
    mode.add_argument(
        "--execute",
        action="store_true",
        help="Delete ALL project resources & biometric data (run ONLY after Demo Video is finalized)",
    )
    mode.add_argument(
        "--verify",
        action="store_true",
        help="Read-only verification that all 10 resource groups are cleaned up (10/10 PASS)",
    )
    parser.add_argument(
        "--confirm-delete-all",
        action="store_true",
        help="Required with --execute for non-interactive confirmation",
    )
    parser.add_argument(
        "--region",
        default=REGION,
        help="AWS Region (default: us-east-1)",
    )
    parser.add_argument(
        "--output-json",
        default=None,
        help="Optional path to save structured JSON output",
    )
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    clients = create_aws_clients(args.region)
    account = verify_account(clients)

    output_payload = {"account": account, "region": args.region, "timestamp_utc": _utc_now_iso()}

    if args.set_log_retention is not None:
        res = apply_log_retention(clients, args.set_log_retention)
        output_payload["mode"] = "set_log_retention"
        output_payload["result"] = res
        print(json.dumps(output_payload, indent=2))
        exit_code = 0
    elif args.execute:
        if not args.confirm_delete_all:
            if not sys.stdin.isatty():
                print(
                    "[BLOCKED] --execute requires --confirm-delete-all in non-interactive mode.",
                    file=sys.stderr,
                )
                return 2
            print("WARNING: This will permanently delete ALL FaceAttendance resources & biometric images!")
            print("Make sure your <= 10-minute Demo Video and Cost screenshots are ALREADY saved.")
            typed = input("Type 'DELETE-FACE-ATTENDANCE' to continue: ").strip()
            if typed != "DELETE-FACE-ATTENDANCE":
                print("[CANCELLED] Confirmation phrase did not match. Nothing was deleted.")
                return 1
        actions = execute_cleanup(clients)
        ver = verify_clean_state(clients)
        output_payload["mode"] = "execute"
        output_payload["actions"] = actions
        output_payload["verification"] = ver
        print("=== CLEANUP ACTIONS SUMMARY ===")
        print(json.dumps(actions, indent=2))
        print("\n" + format_verify_report(account, ver))
        exit_code = 0 if ver["all_passed"] else 1
    elif args.verify:
        ver = verify_clean_state(clients)
        output_payload["mode"] = "verify"
        output_payload["verification"] = ver
        print(format_verify_report(account, ver))
        exit_code = 0 if ver["all_passed"] else 1
    else:
        inv = discover_resources(clients)
        output_payload["mode"] = "dry_run"
        output_payload["inventory"] = inv
        print(format_inventory_report(account, inv))
        exit_code = 0

    if args.output_json:
        Path(args.output_json).write_text(
            json.dumps(output_payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(f"Saved JSON report to: {args.output_json}")

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
