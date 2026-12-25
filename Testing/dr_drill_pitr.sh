#!/usr/bin/env bash
set -euo pipefail
export AWS_PAGER=""
umask 077
LOG="dr_drill_pitr_$(date -u +%Y%m%dT%H%M%SZ).log"
echo "Report log: $LOG"
python3 -u - <<'PY' | tee "$LOG"
import datetime as dt
import json
import time
import uuid
import boto3
from botocore.exceptions import ClientError

REGION = "us-east-1"
SOURCE = "FaceAttendance-Records"
TARGET = "FaceAttendance-Records-Restored"
UTC = dt.timezone.utc
ddb = boto3.client("dynamodb", region_name=REGION)
token = uuid.uuid4().hex
key = {
    "session_key": {"S": "DR-TEST#" + token},
    "student_id": {"S": "DR-TEST-" + token},
}
marker = {
    **key,
    "full_name": {"S": "Synthetic DR Test"},
    "confidence": {"N": "100"},
    "source_image": {"S": "test/dr-synthetic-no-image"},
    "timestamp": {"S": dt.datetime.now(UTC).isoformat()},
    "dr_test_token": {"S": token},
}
owned = False

def now():
    return dt.datetime.now(UTC)

def stamp(t):
    return t.isoformat(timespec="milliseconds")

def pitr():
    return ddb.describe_continuous_backups(
        TableName=SOURCE
    )["ContinuousBackupsDescription"]["PointInTimeRecoveryDescription"]

def get(table):
    return ddb.get_item(
        TableName=table, Key=key, ConsistentRead=True
    ).get("Item")

def scan(table):
    # Read all pages, compare entire items (not just item counts).
    items = {}
    for page in ddb.get_paginator("scan").paginate(
        TableName=table, ConsistentRead=True
    ):
        for item in page.get("Items", []):
            k = (item["session_key"]["S"], item["student_id"]["S"])
            items[k] = item
    return items

def remove_marker():
    # Cannot delete another student's record; both the unique keys and
    # the unique token must match the record inserted by this run.
    ddb.delete_item(
        TableName=SOURCE,
        Key=key,
        ConditionExpression="#token = :token",
        ExpressionAttributeNames={"#token": "dr_test_token"},
        ExpressionAttributeValues={":token": {"S": token}},
    )

def table_exists(name):
    try:
        ddb.describe_table(TableName=name)
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] == "ResourceNotFoundException":
            return False
        raise

def main():
    global owned
    print("=" * 65)
    print("WEEK 3 - DYNAMODB PITR DISASTER RECOVERY DRILL")
    print(f"Region: {REGION} | Source: {SOURCE} | Target: {TARGET}")
    print("All timestamps are UTC. Do not upload or modify attendance during this drill.")
    desc = ddb.describe_table(TableName=SOURCE)["Table"]
    if desc["TableStatus"] != "ACTIVE":
        raise RuntimeError("Source table must be ACTIVE.")
    schema = {(x["AttributeName"],x["KeyType"]) for x in desc["KeySchema"]}
    if schema != {("session_key","HASH"),("student_id","RANGE")}:
        raise RuntimeError("Unexpected source key schema. Stopped.")
    if pitr()["PointInTimeRecoveryStatus"] != "ENABLED":
        raise RuntimeError("PITR is not enabled. No data modified.")
    if table_exists(TARGET):
        raise RuntimeError("Restore target already exists. Inspect it first; no data modified.")
    print("[PASS] Source ACTIVE, PITR ENABLED, target name available.")
    real_baseline = scan(SOURCE)
    print(f"Original records (before synthetic marker): {len(real_baseline)}")

    ddb.put_item(
        TableName=SOURCE, Item=marker,
        ConditionExpression="attribute_not_exists(session_key) AND attribute_not_exists(student_id)"
    )
    owned = True
    if get(SOURCE) != marker:
        raise RuntimeError("Synthetic marker read-back did not match.")
    marker_key = (key["session_key"]["S"],key["student_id"]["S"])

    print("\n=== BEFORE DELETE ===")
    print("Synthetic session:", key["session_key"]["S"])
    print("Synthetic student:", key["student_id"]["S"])
    print("Synthetic record present: YES")
    print("Expected total:", len(real_baseline) + 1)
    print("Take screenshot of this section before continuing.")
    print("Press Enter to delete ONLY the synthetic record and start the restore drill.", flush=True)
    with open("/dev/tty", "r") as tty:
        if tty.readline() == "":
            raise RuntimeError("No interactive confirmation.")

    before = scan(SOURCE)
    if before.get(marker_key) != marker:
        raise RuntimeError("Synthetic marker is missing or changed.")
    if {k:v for k,v in before.items() if k != marker_key} != real_baseline:
        raise RuntimeError("Original records changed during preparation; stop other writes and retry.")
    # T0 is a whole-second point after the marker is durably visible.
    # Allow distance from the write and deletion to avoid boundary ambiguity.
    time.sleep(2)
    t0 = now().replace(microsecond=0)
    print("T0 (restore point):", stamp(t0))
    print("Verified count before deletion:", len(before))
    time.sleep(2)
    remove_marker()
    t_delete = now()
    owned = False
    if get(SOURCE) is not None:
        raise RuntimeError("Synthetic record not deleted.")
    after = scan(SOURCE)
    if after != real_baseline:
        raise RuntimeError("Original records differ from baseline; no restore started.")
    print("\n=== AFTER DELETE ===")
    print("T_delete:", stamp(t_delete))
    print("Synthetic record present: NO")
    print("Original records still present:", len(after))
    print("[PASS] All original records unchanged; exactly 1 synthetic record deleted.")
    print("Take screenshot now; waiting for PITR restore point to become available.")

    limit = time.monotonic() + 20*60
    while True:
        recovery = pitr()
        if recovery["PointInTimeRecoveryStatus"] != "ENABLED":
            raise RuntimeError("PITR is no longer enabled.")
        earliest = recovery.get("EarliestRestorableDateTime")
        latest = recovery.get("LatestRestorableDateTime")
        if earliest and earliest > t0:
            raise RuntimeError("Selected T0 is outside the restorable window.")
        if earliest and latest and earliest <= t0 <= latest:
            print("[PASS] T0 is available for PITR.")
            break
        if time.monotonic() >= limit:
            raise TimeoutError("T0 not available after 20 minutes. No restore started.")
        print("LatestRestorableDateTime:", latest, "| waiting 15 seconds")
        time.sleep(15)

    t_start = now()
    print("\n=== START RESTORE ===")
    print("T_start:", stamp(t_start))
    ddb.restore_table_to_point_in_time(
        SourceTableName=SOURCE,
        TargetTableName=TARGET,
        RestoreDateTime=t0,
    )
    print("Restore request accepted:", TARGET)
    limit = time.monotonic() + 40*60
    while True:
        try:
            status = ddb.describe_table(TableName=TARGET)["Table"]["TableStatus"]
        except ClientError as e:
            if e.response["Error"]["Code"] != "ResourceNotFoundException":
                raise
            status = "NOT_VISIBLE_YET"
        print("Restored table status:", status, "|", stamp(now()))
        if status == "ACTIVE":
            break
        if status in ("DELETING", "ARCHIVING", "ARCHIVED", "INACCESSIBLE_ENCRYPTION_CREDENTIALS"):
            raise RuntimeError("Unexpected restored table status: " + status)
        if time.monotonic() >= limit:
            raise TimeoutError("Restore may still be running; inspect AWS Console.")
        time.sleep(10)
    table_active = now()
    restored = scan(TARGET)
    original_now = scan(SOURCE)
    t_active = now()
    matched = sum(restored.get(k) == v for k, v in before.items())
    missing = len(before.keys() - restored.keys())
    extra = len(restored.keys() - before.keys())
    different = len(before) - matched - missing
    percent = 100.0 * matched / len(before)
    passed = (restored == before and original_now == real_baseline and
              restored.get(marker_key) == marker and get(SOURCE) is None)
    result = {
        "result": "PASS" if passed else "FAIL",
        "source_table": SOURCE,
        "restored_table": TARGET,
        "T0": stamp(t0),
        "T_delete": stamp(t_delete),
        "T_start": stamp(t_start),
        "T_table_active_observed": stamp(table_active),
        "T_active_verified": stamp(t_active),
        "RPO_seconds": round((t_delete-t0).total_seconds(),3),
        "RTO_seconds": round((t_active-t_start).total_seconds(),3),
        "wait_before_restore_seconds": round((t_start-t_delete).total_seconds(),3),
        "total_recovery_seconds_from_delete": round((t_active-t_delete).total_seconds(),3),
        "original_count_before_marker": len(real_baseline),
        "before_delete_count": len(before),
        "after_delete_count": len(after),
        "restored_count": len(restored),
        "exactly_matching_items": matched,
        "missing_items": missing,
        "extra_items": extra,
        "different_items": different,
        "match_percent": round(percent, 4),
        "synthetic_marker_restored": restored.get(marker_key) == marker,
        "original_records_unchanged": original_now == real_baseline,
    }
    print("\n=== AFTER RESTORE - FINAL REPORT ===")
    print(json.dumps(result, indent=2))
    print("Take screenshot of final report and the restored ACTIVE table.")
    print("The restored table is intentionally retained for review; no automatic table deletion.")
    if not passed:
        raise RuntimeError("Restore verification failed; keep both tables for investigation.")
    print("[PASS] All pre-delete items match exactly; original table remains intact.")

try:
    main()
except KeyboardInterrupt:
    print("\n[STOPPED] User interrupted; inspect restore target if already requested.")
    raise SystemExit(130)
except Exception as e:
    print(f"\n[FAIL/BLOCKED] {type(e).__name__}: {e}")
    raise SystemExit(1)
finally:
    if owned:
        try:
            remove_marker()
            print("Cleanup: only this run's synthetic marker was deleted.")
        except Exception as e:
            print("Synthetic marker cleanup not confirmed:", e)
            print("Inspect the exact synthetic session and student key printed above.")
PY
