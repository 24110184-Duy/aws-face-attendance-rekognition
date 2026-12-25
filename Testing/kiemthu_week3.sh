#!/usr/bin/env bash
# FaceAttendance - Week 3 final verification (read-only for project resources).
# Run in AWS CloudShell. Existing Load Test JSON and DR drill log are required.
# Optional: LOAD_REPORT=path DR_LOG=path TEST_STUDENT_ID=id bash kiemthu_week3.sh
# No images are uploaded, no face matching/deletion is triggered, and no AWS
# resources are created, modified, or deleted. Only the attendance Query
# Lambda is invoked to verify the read path. A local text report is saved.
set -euo pipefail
export AWS_PAGER=""
umask 077
LOG="kiemthu_week3_$(date -u +%Y%m%dT%H%M%SZ).log"
echo "Report: $LOG"
python3 -u - <<'PY' | tee "$LOG"
import datetime as dt
import json
import math
import os
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

import boto3
from botocore.exceptions import ClientError
from botocore.config import Config

REGION = "us-east-1"
EXPECTED_ACCOUNT = "496147950597"
IMAGES = "face-attendance-images-hcmute"
WEB = "face-attendance-web-hcmute"
STUDENTS = "FaceAttendance-Students"
RECORDS = "FaceAttendance-Records"
RESTORED = RECORDS + "-Restored"
STACK = "FaceAttendance-Monitoring"
NAMESPACE = "FaceAttendance"
DASHBOARD = "FaceAttendance-Monitoring-Dashboard"
MATCH = "FaceAttendance-Match"
ENROLL = "FaceAttendance-EnrollDelete"
QUERY = "FaceAttendance-Query"
ALARM_MATCH = "FaceAttendance-MatchFailures-Alarm"
ALARM_ERRORS = "FaceAttendance-LambdaErrors-Alarm"
CLASSES = ["class-01", "class-02", "class-03"]
METRICS = {"FacesDetected", "FacesMatched", "MatchFailures", "MatchLatencyMs", "AverageConfidence"}
TEST_STUDENT = os.environ.get("TEST_STUDENT_ID", "24110002")
UTC = dt.timezone.utc
cfg = Config(connect_timeout=10, read_timeout=25, retries={"max_attempts": 3, "mode": "standard"})
clients = {}
results = []
cache = {}

class Blocked(Exception):
    pass

def aws(service):
    if service not in clients:
        clients[service] = boto3.client(service, region_name=REGION, config=cfg)
    return clients[service]

def require(cond, why):
    if not cond:
        raise AssertionError(why)

def safe_error(exc):
    if isinstance(exc, ClientError):
        return exc.response.get("Error", {}).get("Code", "AWS API error")
    return type(exc).__name__ + ": " + str(exc)[:220]

def test(name, fn):
    try:
        detail = fn()
        status = "PASS"
    except AssertionError as exc:
        status, detail = "FAIL", str(exc)
    except Exception as exc:
        status, detail = "BLOCKED", safe_error(exc)
    results.append((name, status))
    print(f"[{status}] {name}: {detail}", flush=True)

def pages(service, operation, field, **kwargs):
    for page in aws(service).get_paginator(operation).paginate(**kwargs):
        yield from page.get(field, [])

def av(item, key, dtype="S", default=None):
    return item.get(key, {}).get(dtype, default)

def records():
    if "records" not in cache:
        cache["records"] = list(pages("dynamodb", "scan", "Items",
            TableName=RECORDS, ConsistentRead=True,
            ProjectionExpression="session_key, student_id, source_image, confidence"))
    return cache["records"]

def s3_keys(prefix, bucket=IMAGES):
    return [o["Key"] for o in pages("s3", "list_objects_v2", "Contents",
                                    Bucket=bucket, Prefix=prefix)]

def parse_time(value):
    t = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("Timestamp must contain timezone")
    return t.astimezone(UTC)

def locate_load():
    if "load" in cache:
        return cache["load"]
    explicit = os.environ.get("LOAD_REPORT")
    candidates = ([Path(explicit)] if explicit else
                  [Path("load_test_result.json"), Path("load_test_week3_result.json")])
    path = next((p for p in candidates if p.is_file()), None)
    if path is None:
        raise Blocked("Load Test JSON missing; set LOAD_REPORT to your saved report")
    data = json.loads(path.read_text(encoding="utf-8"))
    cache["load"] = (path, data)
    return path, data

def locate_dr():
    if "dr" in cache:
        return cache["dr"]
    explicit = os.environ.get("DR_LOG")
    paths = [Path(explicit)] if explicit else sorted(Path(".").glob("dr_drill_pitr_*.log"), reverse=True)
    marker = "=== AFTER RESTORE - FINAL REPORT ==="
    # A later rerun can be blocked by the existing restored table. Use the
    # latest completed report, never mistake an incomplete rerun for success.
    for p in paths:
        if not p.is_file():
            continue
        content = p.read_text(encoding="utf-8", errors="replace")
        if marker not in content:
            continue
        try:
            data, _ = json.JSONDecoder().raw_decode(content.rsplit(marker, 1)[1].lstrip())
        except json.JSONDecodeError:
            continue
        cache["dr"] = (p, data)
        return p, data
    raise Blocked("No complete DR report found; set DR_LOG to completed drill log")

def collection_check():
    count = {}
    for cid in CLASSES:
        count[cid] = aws("rekognition").describe_collection(CollectionId=cid)["FaceCount"]
    require(all(v > 0 for v in count.values()), f"Empty collection: {count}")
    return ", ".join(f"{k}={v} faces" for k, v in count.items())

def lambda_and_triggers():
    for name in (MATCH, ENROLL, QUERY):
        c = aws("lambda").get_function_configuration(FunctionName=name)
        require(c.get("State") == "Active", f"{name} not Active")
        require(c.get("Role","").endswith("/LabRole"), f"{name} not using LabRole")
    config = aws("s3").get_bucket_notification_configuration(Bucket=IMAGES)
    functions = config.get("LambdaFunctionConfigurations", [])
    for prefix, name in (("enroll/", ENROLL), ("uploads/", MATCH)):
        found = False
        for f in functions:
            rules = f.get("Filter", {}).get("Key", {}).get("FilterRules", [])
            if (f.get("LambdaFunctionArn", "").endswith(":" + name)
                and any(e.startswith("s3:ObjectCreated:") for e in f.get("Events", []))
                and any(r["Name"].lower() == "prefix" and r["Value"] == prefix for r in rules)):
                found = True
        require(found, f"Missing S3 trigger {prefix} -> {name}")
    return "3 Lambdas Active; LabRole; S3 enroll/ and uploads/ triggers"

def multiface_check():
    grouped = defaultdict(set)
    for item in records():
        session, sid, source = (av(item, x, default="") for x in ("session_key","student_id","source_image"))
        if (re.fullmatch(r"class-01#2026-12-(18|19)", session)
            and source.startswith("uploads/class-01/")
            and source.lower().endswith((".jpg",".jpeg",".png"))
            and sid and float(av(item,"confidence","N",0)) >= 85):
            grouped[(session,source)].add(sid)
    require(bool(grouped), "No qualifying real-session group records")
    (session, source), students = max(grouped.items(), key=lambda x: len(x[1]))
    require(len(students) >= 2, "No single source image matched >= 2 students")
    cache["group"] = (session, students)
    return f"{len(students)} unique students from one group image; session={session}"

def web_query_check():
    if "group" not in cache:
        multiface_check()
    session, students = cache["group"]
    cid, date = session.split("#", 1)
    payload = {"class_id": cid, "date": date}
    response = aws("lambda").invoke(FunctionName=QUERY, InvocationType="RequestResponse",
                                    Payload=json.dumps(payload).encode())
    require(not response.get("FunctionError"), "Query Lambda returned an error")
    output = json.loads(response["Payload"].read())
    require(output.get("statusCode") == 200, "Query did not return HTTP 200")
    body = output.get("body")
    if isinstance(body, str):
        body = json.loads(body)
    require(isinstance(body, dict), "Unexpected Query response body")
    returned = {str(r["student_id"]) for r in body.get("records", []) if "student_id" in r}
    require(students <= returned, "Query result lacks group attendance records")
    aws("s3").head_object(Bucket=WEB, Key="index.html")
    return f"Query HTTP 200, {len(returned)} students; index.html exists (UI screenshot manual)"

def delete_check():
    face_count = sum(f.get("ExternalImageId") == TEST_STUDENT for f in
                     pages("rekognition", "list_faces", "Faces", CollectionId="class-01"))
    keys = s3_keys(f"enroll/class-01/{TEST_STUDENT}_")
    student = aws("dynamodb").get_item(TableName=STUDENTS, ConsistentRead=True, Key={
        "student_id":{"S":TEST_STUDENT}, "collection_id":{"S":"class-01"}}).get("Item")
    attendance = sum(1 for r in records() if av(r,"student_id")==TEST_STUDENT
                     and av(r,"session_key",default="").startswith("class-01#"))
    detail = f"class-01 remaining: faces={face_count}, S3={len(keys)}, Students={int(bool(student))}, Records={attendance}"
    require(face_count == 0 and not keys and not student and attendance == 0, detail)
    return detail

def monitoring_stack():
    stack = aws("cloudformation").describe_stacks(StackName=STACK)["Stacks"][0]
    status = stack["StackStatus"]
    require(status in ("CREATE_COMPLETE","UPDATE_COMPLETE","IMPORT_COMPLETE"), f"Stack status={status}")
    aws("cloudwatch").get_dashboard(DashboardName=DASHBOARD)
    tags = {t["Key"]:t["Value"] for t in stack.get("Tags",[])}
    tag_ok = tags.get("Project")=="FaceAttendance" and tags.get("Owner")=="24110184-24110196"
    cache["stack_tags_ok"] = tag_ok
    return f"{status}; dashboard exists; stack tags={'OK' if tag_ok else 'CHECK MANUALLY'}"

def metrics_check():
    metrics = list(pages("cloudwatch", "list_metrics", "Metrics", Namespace=NAMESPACE))
    by_group = defaultdict(set)
    for m in metrics:
        dims = m.get("Dimensions", [])
        if not dims:
            by_group["aggregate"].add(m["MetricName"])
        elif len(dims)==1 and dims[0]["Name"]=="ClassId":
            by_group[dims[0]["Value"]].add(m["MetricName"])
    groups = ["aggregate"] + CLASSES
    missing = {g:sorted(METRICS - by_group[g]) for g in groups if METRICS - by_group[g]}
    require(not missing, "Missing custom metrics: " + str(missing))
    return "5/5 metrics in aggregate and each of 3 classes"

def alarms_check():
    alarms = aws("cloudwatch").describe_alarms(AlarmNames=[ALARM_MATCH,ALARM_ERRORS]).get("MetricAlarms", [])
    alarms = {a["AlarmName"]:a for a in alarms}
    for name, ns, metric in ((ALARM_MATCH,NAMESPACE,"MatchFailures"),(ALARM_ERRORS,"AWS/Lambda","Errors")):
        a = alarms.get(name)
        require(a is not None, f"Missing alarm {name}")
        # Support a direct metric or an equivalent single-metric alarm.
        if a.get("MetricName"):
            found = (a.get("Namespace")==ns and a["MetricName"]==metric)
        else:
            found = any(q.get("MetricStat",{}).get("Metric",{}).get("Namespace")==ns and
                        q.get("MetricStat",{}).get("Metric",{}).get("MetricName")==metric
                        for q in a.get("Metrics",[]))
        require(found and float(a.get("Threshold",-1))==1.0 and
                a.get("ComparisonOperator")=="GreaterThanOrEqualToThreshold",
                f"{name}: wrong namespace, metric or >=1 threshold")
    # Historical transition is necessary; current OK is normal after the test.
    history = pages("cloudwatch", "describe_alarm_history", "AlarmHistoryItems",
                    AlarmName=ALARM_MATCH, HistoryItemType="StateUpdate",
                    StartDate=dt.datetime.now(UTC)-dt.timedelta(days=14))
    found_at = None
    for h in history:
        try:
            if json.loads(h.get("HistoryData","{}")).get("newState",{}).get("stateValue")=="ALARM":
                found_at = h["Timestamp"]
                break
        except (TypeError,ValueError,KeyError):
            continue
    if found_at is None:
        raise Blocked("Both alarms configured; historical ALARM transition not found (check saved screenshot)")
    return f"Both thresholds >=1; MatchFailures entered ALARM at {found_at.isoformat()}"

def number(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)

def load_check():
    path, report = locate_load()
    s, details = report["summary"], report["details"]
    ov = s["overall"]
    require(report["bucket"]==IMAGES and report["records_table"]==RECORDS, "Report belongs to another system")
    require(set(CLASSES)<=set(s["classes"]) and s["concurrent_classes"]>=3, "Fewer than 3 target classes")
    require(set(CLASSES)<=set(r["class_id"] for r in details), "No task evidence for all 3 classes")
    require(len(details)==ov["total_requests"] and len({r["s3_key"] for r in details})==len(details),
            "Report detail count/keys mismatch")
    uploaded = sum(r["status"]!="upload_error" for r in details)
    window, rate = s["upload_window_sec"], s["throughput_images_per_min"]
    require(uploaded==ov["uploaded_ok"] and uploaded>=36, f"Only {uploaded} uploaded images")
    require(number(window) and 0<window<=60 and number(rate) and rate>=30, "Upload window/rate requirement not met")
    require(abs(uploaded/window*60-rate)<0.2 and s["meets_rate_requirement"] is True, "Rate calculation mismatch")
    expected = sum(r["expected_count"] for r in details)
    positive = sum(r["true_positives"] for r in details)
    failed = sum(r["status"]!="matched" for r in details)
    require(expected>0 and 0<=positive<=expected and
            expected==ov["expected_faces"] and positive==ov["true_positives"] and failed==ov["failed_or_timeout"] and
            abs(positive/expected*100-ov["accuracy_pct"])<0.011, "Accuracy/error summary mismatch")
    def verify_latency(stats):
        values=[stats.get("latency_"+n+"_ms") for n in ("min","avg","p50","p95","max")]
        require(all(number(v) and v>=0 for v in values), "Missing latency statistics")
        mn,avg,p50,p95,mx=values
        require(mn<=avg<=mx and mn<=p50<=p95<=mx, "Invalid latency range")
    verify_latency(ov)
    for cid in CLASSES:
        c=s["per_class"][cid]
        subset=[r for r in details if r["class_id"]==cid]
        require(len(subset)==c["total_requests"] and len(subset)>0, f"Per-class detail mismatch {cid}")
        require(number(c["accuracy_pct"]) and 0<=c["accuracy_pct"]<=100, f"Invalid accuracy {cid}")
        verify_latency(c)
        print(f"       {cid}: {c['total_requests']} images, Acc={c['accuracy_pct']:.2f}%, "
              f"avg/p50/p95/max={c['latency_avg_ms']:.1f}/{c['latency_p50_ms']:.1f}/"
              f"{c['latency_p95_ms']:.1f}/{c['latency_max_ms']:.1f} ms; Fail={c['failed_or_timeout']}")
    return (f"{path.name}: {uploaded} images/{window:.2f}s, {rate:.2f} img/min, "
            f"accuracy={ov['accuracy_pct']:.2f}%, failures={failed}, avg={ov['latency_avg_ms']:.1f}ms")

def concurrency_check():
    _,report=locate_load()
    start=parse_time(report["started_at_utc"])
    end=start+dt.timedelta(seconds=report["summary"]["total_wall_sec"]+60)
    response=aws("cloudwatch").get_metric_statistics(Namespace="AWS/Lambda",
        MetricName="ConcurrentExecutions", Dimensions=[{"Name":"FunctionName","Value":MATCH}],
        StartTime=start-dt.timedelta(seconds=60), EndTime=end,
        Period=60, Statistics=["Maximum"])
    datapoints=response.get("Datapoints",[])
    if not datapoints:
        raise Blocked("No concurrency datapoints in load-test window; inspect CloudWatch manually")
    return f"Observed max concurrent executions={max(x['Maximum'] for x in datapoints):g} (60s period)"

def pitr_enabled():
    status=aws("dynamodb").describe_continuous_backups(TableName=RECORDS)[
        "ContinuousBackupsDescription"]["PointInTimeRecoveryDescription"]["PointInTimeRecoveryStatus"]
    require(status=="ENABLED", "Source PITR not enabled")
    return "Source PITR ENABLED"

def dr_check():
    path,d=locate_dr()
    require(d.get("result")=="PASS", "DR report was not PASS")
    require(d["source_table"]==RECORDS and d["restored_table"]==RESTORED, "Wrong DR tables")
    n=d["before_delete_count"]
    require(n>0 and n==d["restored_count"]==d["exactly_matching_items"] and
            d["match_percent"]==100.0 and all(d[k]==0 for k in ("missing_items","extra_items","different_items")),
            "Restore mismatch")
    require(d["synthetic_marker_restored"] is True and d["original_records_unchanged"] is True and
            d["original_count_before_marker"]==d["after_delete_count"]==n-1,
            "Synthetic/real data verification mismatch")
    t0,td,ts,ta=(parse_time(d[k]) for k in ("T0","T_delete","T_start","T_active_verified"))
    rpo=(td-t0).total_seconds()
    rto=(ta-ts).total_seconds()
    require(t0<=td<=ts<=ta and 0<=rpo<60 and rto>0, "Invalid DR timestamps or RPO")
    require(abs(rpo-d["RPO_seconds"])<0.01 and abs(rto-d["RTO_seconds"])<0.01, "DR duration mismatch")
    return f"{path.name}: {n}/{n} identical, RPO={rpo:.2f}s, RTO={rto:.2f}s, original intact"

def restored_cleanup():
    try:
        d=aws("dynamodb").describe_table(TableName=RESTORED)
    except ClientError as exc:
        if exc.response.get("Error",{}).get("Code")=="ResourceNotFoundException":
            return "Temporary restored table absent"
        raise
    raise AssertionError(f"Temporary table still exists ({d['Table']['TableStatus']}); delete only after saving evidence")

def load_cleanup():
    _,report=locate_load()
    require(report["bucket"]==IMAGES and report["records_table"]==RECORDS,"Wrong Load Test report")
    keys={r["s3_key"] for r in report["details"]}
    require(bool(keys) and all(re.fullmatch(
        r"uploads/class-0[123]/2099-\d{2}-\d{2}_loadtest_[^/]+\.(?:jpg|jpeg|png)", k, re.I)
        for k in keys), "Unexpected test key pattern; inspect manually")
    # List the exact run's artifacts; no delete operations.
    present=set()
    for cid in CLASSES:
        present |= set(s3_keys(f"uploads/{cid}/2099-")) & keys
    outstanding_items=sum(av(r,"source_image") in keys for r in records())
    detail=f"Run-specific artifacts remaining: S3={len(present)}, DynamoDB={outstanding_items}"
    require(not present and outstanding_items==0,detail)
    return detail

def main():
    account = aws("sts").get_caller_identity()["Account"]
    print("="*76)
    print("FACE ATTENDANCE - WEEK 3 FINAL VERIFICATION (READ-ONLY)")
    print(f"AWS Account: {account} | Region: {REGION} | UTC: {dt.datetime.now(UTC).isoformat(timespec='seconds')}")
    print("="*76)
    if account != EXPECTED_ACCOUNT:
        print("[BLOCKED] Wrong AWS account. No further checks executed.")
        return 2
    tests=[
        ("TC01 Three Rekognition collections", collection_check),
        ("TC02 Lambda & S3 event infrastructure", lambda_and_triggers),
        ("TC03 Multi-face attendance records", multiface_check),
        ("TC04 Attendance query & web object", web_query_check),
        ("TC05 Synchronized sample deletion", delete_check),
        ("TC06 CloudFormation & dashboard", monitoring_stack),
        ("TC07 Five custom metrics (global + 3 classes)", metrics_check),
        ("TC08 Alarms & historical ALARM", alarms_check),
        ("TC09 Load Test report", load_check),
        ("TC10 Lambda concurrency during Load Test", concurrency_check),
        ("TC11 Source PITR configuration", pitr_enabled),
        ("TC12 DR Drill report & recovery", dr_check),
        ("TC13 Restored table cleanup", restored_cleanup),
        ("TC14 Load Test artifacts cleanup", load_cleanup),
    ]
    for name,fn in tests:
        test(name,fn)
    counts=Counter(status for _,status in results)
    print("="*76)
    print(f"TOTAL: {len(results)} | PASS: {counts['PASS']} | FAIL: {counts['FAIL']} | BLOCKED: {counts['BLOCKED']}")
    print(f"AUTOMATED PASS RATE: {100*counts['PASS']/len(results):.2f}%")
    print("Manual evidence still required: UI rendering screenshot, original enrollment/group uploads,")
    print("screenshots before/after sample deletion and DR, commits, tags if not shown, and End Lab.")
    print("RESULT: " + ("ALL AUTOMATED CHECKS PASSED" if counts["PASS"]==len(results)
                       else "SOME ITEMS NEED VERIFICATION OR CLEANUP"))
    print("="*76)
    return 0 if counts["PASS"]==len(results) else 1

if __name__=="__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print("[BLOCKED]",safe_error(exc))
        sys.exit(2)
PY
