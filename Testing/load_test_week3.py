#!/usr/bin/env python3
"""
Week 3 Load Test Script - Student Attendance via Face Recognition (AWS)

Uploads >= 30 images/minute concurrently across >= 3 Rekognition collections
(class-01, class-02, class-03), waits for S3 -> Lambda -> Rekognition -> DynamoDB
processing, and reports per-class and overall Matching Accuracy (%) and Latency
(min / avg / p50 / p95 / max).

Usage on AWS CloudShell (uses enrolled S3 images automatically as ground truth):
    python3 Testing/load_test_week3.py \
        --bucket face-attendance-images-hcmute \
        --records-table FaceAttendance-Records \
        --classes class-01,class-02,class-03 \
        --total-images 36 \
        --duration 55 \
        --workers 9 \
        --cleanup \
        --output-json load_test_week3_result.json
"""

import argparse
import concurrent.futures
import json
import math
import os
import statistics
import sys
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ALLOWED_EXTENSIONS = (".jpg", ".jpeg", ".png")
SYNTHETIC_BASE_DATE = date(2099, 1, 1)


def percentile(values, p: float) -> float:
    """Compute linear-interpolated percentile p in [0, 100]."""
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    k = (len(ordered) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return float(ordered[int(k)])
    return float(ordered[f] + (ordered[c] - ordered[f]) * (k - f))


def parse_student_id_from_filename(filename: str) -> str:
    """Extract student_id from '<student_id>_<HoTenKhongDau>.jpg'."""
    stem = Path(filename).stem
    return stem.split("_", 1)[0].strip()


def load_samples_from_s3(s3_client, bucket: str, classes: list) -> dict:
    """
    Download enrolled sample images from s3://<bucket>/enroll/<class_id>/ into RAM
    so each class has ground-truth (student_id, bytes, ext) test samples.
    """
    samples = {}
    for class_id in classes:
        prefix = f"enroll/{class_id}/"
        class_samples = []
        continuation = None
        while True:
            kwargs = {"Bucket": bucket, "Prefix": prefix}
            if continuation:
                kwargs["ContinuationToken"] = continuation
            resp = s3_client.list_objects_v2(**kwargs)
            for obj in resp.get("Contents", []):
                key = obj["Key"]
                if key.endswith("/") or not key.lower().endswith(ALLOWED_EXTENSIONS):
                    continue
                filename = key.rsplit("/", 1)[-1]
                student_id = parse_student_id_from_filename(filename)
                if not student_id:
                    continue
                raw = s3_client.get_object(Bucket=bucket, Key=key)["Body"].read()
                ext = Path(filename).suffix.lower() or ".jpg"
                class_samples.append(
                    {
                        "class_id": class_id,
                        "source_ref": f"s3://{bucket}/{key}",
                        "expected_student_ids": [student_id],
                        "image_bytes": raw,
                        "ext": ext,
                    }
                )
            if not resp.get("IsTruncated"):
                break
            continuation = resp.get("NextContinuationToken")

        if not class_samples:
            raise RuntimeError(
                f"No enrolled sample images found under s3://{bucket}/{prefix}. "
                f"Please upload at least 1 enrolled face to '{prefix}' before running Load Test."
            )
        samples[class_id] = class_samples
    return samples


def load_samples_from_dir(image_dir: Path, classes: list) -> dict:
    """
    Load sample images from a local directory structured either as:
      <image_dir>/<class_id>/<student_id>_<Name>.jpg
    or flat files under <image_dir>/ reused across classes.
    """
    samples = {}
    for class_id in classes:
        class_dir = image_dir / class_id
        search_dir = class_dir if class_dir.is_dir() else image_dir
        class_samples = []
        for path in sorted(search_dir.iterdir()):
            if not path.is_file() or path.suffix.lower() not in ALLOWED_EXTENSIONS:
                continue
            student_id = parse_student_id_from_filename(path.name)
            if not student_id:
                continue
            class_samples.append(
                {
                    "class_id": class_id,
                    "source_ref": str(path),
                    "expected_student_ids": [student_id],
                    "image_bytes": path.read_bytes(),
                    "ext": path.suffix.lower(),
                }
            )
        if not class_samples:
            raise RuntimeError(
                f"No sample images found in '{search_dir}' for class '{class_id}'."
            )
        samples[class_id] = class_samples
    return samples


def build_load_schedule(
    classes: list,
    samples_by_class: dict,
    total_images: int,
    duration_sec: float,
    run_id: str,
) -> list:
    """
    Create a round-robin schedule across all classes so >= 3 collections receive
    concurrent traffic evenly spaced across the target window.
    Each task uses a distinct synthetic date (2099-01-01 + seq days) so every
    upload produces an isolated DynamoDB session_key without touching real dates.
    """
    if len(classes) < 3:
        raise ValueError(
            f"At least 3 concurrent classes are required, got {len(classes)}: {classes}"
        )
    if total_images < 1:
        raise ValueError("total_images must be >= 1")

    interval = (duration_sec / total_images) if duration_sec > 0 else 0.0
    per_class_seq = defaultdict(int)
    tasks = []

    for idx in range(total_images):
        class_id = classes[idx % len(classes)]
        c_seq = per_class_seq[class_id]
        per_class_seq[class_id] += 1

        sample_list = samples_by_class[class_id]
        sample = sample_list[c_seq % len(sample_list)]

        synthetic_date = (SYNTHETIC_BASE_DATE + timedelta(days=c_seq)).strftime("%Y-%m-%d")
        s3_key = f"uploads/{class_id}/{synthetic_date}_loadtest_{run_id}_{idx + 1:03d}{sample['ext']}"
        session_key = f"{class_id}#{synthetic_date}"

        tasks.append(
            {
                "seq": idx + 1,
                "class_id": class_id,
                "synthetic_date": synthetic_date,
                "session_key": session_key,
                "s3_key": s3_key,
                "expected_student_ids": list(sample["expected_student_ids"]),
                "image_bytes": sample["image_bytes"],
                "content_type": "image/png" if sample["ext"] == ".png" else "image/jpeg",
                "target_offset_sec": round(idx * interval, 4),
            }
        )
    return tasks


def _query_session_records(ddb_client, records_table: str, session_key: str) -> list:
    """Query DynamoDB low-level client for all items matching session_key."""
    items = []
    kwargs = {
        "TableName": records_table,
        "KeyConditionExpression": "session_key = :sk",
        "ExpressionAttributeValues": {":sk": {"S": session_key}},
    }
    while True:
        resp = ddb_client.query(**kwargs)
        items.extend(resp.get("Items", []))
        last_key = resp.get("LastEvaluatedKey")
        if not last_key:
            break
        kwargs["ExclusiveStartKey"] = last_key
    return items


def _execute_single_task(
    task: dict,
    start_monotonic: float,
    s3_client,
    ddb_client,
    bucket: str,
    records_table: str,
    poll_interval_sec: float,
    poll_timeout_sec: float,
) -> dict:
    # Pace upload evenly across target window
    wait_sec = (start_monotonic + task["target_offset_sec"]) - time.monotonic()
    if wait_sec > 0:
        time.sleep(wait_sec)

    t_upload_start = time.monotonic()
    try:
        s3_client.put_object(
            Bucket=bucket,
            Key=task["s3_key"],
            Body=task["image_bytes"],
            ContentType=task["content_type"],
        )
    except Exception as exc:
        return {
            "seq": task["seq"],
            "class_id": task["class_id"],
            "session_key": task["session_key"],
            "s3_key": task["s3_key"],
            "expected_student_ids": task["expected_student_ids"],
            "matched_student_ids": [],
            "true_positives": 0,
            "expected_count": len(task["expected_student_ids"]),
            "confidences": [],
            "status": "upload_error",
            "error": str(exc),
            "upload_offset_sec": round(t_upload_start - start_monotonic, 3),
            "upload_ms": round((time.monotonic() - t_upload_start) * 1000.0, 2),
            "e2e_latency_ms": None,
        }

    t_upload_done = time.monotonic()
    upload_ms = round((t_upload_done - t_upload_start) * 1000.0, 2)
    deadline = t_upload_done + poll_timeout_sec
    expected_set = set(task["expected_student_ids"])
    matched_items = []

    while time.monotonic() <= deadline:
        try:
            items = _query_session_records(ddb_client, records_table, task["session_key"])
        except Exception as exc:
            return {
                "seq": task["seq"],
                "class_id": task["class_id"],
                "session_key": task["session_key"],
                "s3_key": task["s3_key"],
                "expected_student_ids": task["expected_student_ids"],
                "matched_student_ids": [],
                "true_positives": 0,
                "expected_count": len(expected_set),
                "confidences": [],
                "status": "query_error",
                "error": str(exc),
                "upload_offset_sec": round(t_upload_start - start_monotonic, 3),
                "upload_ms": upload_ms,
                "e2e_latency_ms": None,
            }

        matching_source = [
            it for it in items if it.get("source_image", {}).get("S") == task["s3_key"]
        ]
        if matching_source:
            matched_items = matching_source
            break
        time.sleep(poll_interval_sec)

    t_matched = time.monotonic()
    matched_ids = [
        it["student_id"]["S"] for it in matched_items if "student_id" in it and "S" in it["student_id"]
    ]
    confidences = []
    for it in matched_items:
        conf_val = it.get("confidence", {}).get("N")
        if conf_val is not None:
            confidences.append(float(conf_val))

    if not matched_items:
        return {
            "seq": task["seq"],
            "class_id": task["class_id"],
            "session_key": task["session_key"],
            "s3_key": task["s3_key"],
            "expected_student_ids": task["expected_student_ids"],
            "matched_student_ids": [],
            "true_positives": 0,
            "expected_count": len(expected_set),
            "confidences": [],
            "status": "timeout_or_unmatched",
            "error": None,
            "upload_offset_sec": round(t_upload_start - start_monotonic, 3),
            "upload_ms": upload_ms,
            "e2e_latency_ms": None,
        }

    true_positives = len(expected_set.intersection(matched_ids))
    e2e_latency_ms = round((t_matched - t_upload_done) * 1000.0, 2)
    status = "matched" if true_positives == len(expected_set) else "partial_or_wrong_match"

    return {
        "seq": task["seq"],
        "class_id": task["class_id"],
        "session_key": task["session_key"],
        "s3_key": task["s3_key"],
        "expected_student_ids": task["expected_student_ids"],
        "matched_student_ids": matched_ids,
        "true_positives": true_positives,
        "expected_count": len(expected_set),
        "confidences": confidences,
        "status": status,
        "error": None,
        "upload_offset_sec": round(t_upload_start - start_monotonic, 3),
        "upload_ms": upload_ms,
        "e2e_latency_ms": e2e_latency_ms,
    }


def summarize_results(
    results: list,
    classes: list,
    upload_window_sec: float,
    total_wall_sec: float,
) -> dict:
    def _aggregate(subset: list) -> dict:
        uploaded = sum(1 for r in subset if r["status"] != "upload_error")
        matched_reqs = sum(1 for r in subset if r["status"] == "matched")
        expected_faces = sum(r["expected_count"] for r in subset)
        true_positives = sum(r["true_positives"] for r in subset)
        latencies = [r["e2e_latency_ms"] for r in subset if r["e2e_latency_ms"] is not None]
        all_conf = [c for r in subset for c in r["confidences"]]

        accuracy_pct = (
            round((true_positives / expected_faces) * 100.0, 2) if expected_faces > 0 else 0.0
        )
        avg_conf = round(statistics.mean(all_conf), 2) if all_conf else 0.0

        return {
            "total_requests": len(subset),
            "uploaded_ok": uploaded,
            "matched_requests": matched_reqs,
            "failed_or_timeout": len(subset) - matched_reqs,
            "expected_faces": expected_faces,
            "true_positives": true_positives,
            "accuracy_pct": accuracy_pct,
            "avg_confidence_pct": avg_conf,
            "latency_min_ms": round(min(latencies), 2) if latencies else None,
            "latency_avg_ms": round(statistics.mean(latencies), 2) if latencies else None,
            "latency_p50_ms": round(percentile(latencies, 50), 2) if latencies else None,
            "latency_p95_ms": round(percentile(latencies, 95), 2) if latencies else None,
            "latency_max_ms": round(max(latencies), 2) if latencies else None,
        }

    overall = _aggregate(results)
    effective_window = max(upload_window_sec, 1e-6)
    throughput_ipm = round((overall["uploaded_ok"] / effective_window) * 60.0, 2)

    per_class = {}
    for cid in classes:
        per_class[cid] = _aggregate([r for r in results if r["class_id"] == cid])

    return {
        "concurrent_classes": len(classes),
        "classes": classes,
        "upload_window_sec": round(upload_window_sec, 2),
        "total_wall_sec": round(total_wall_sec, 2),
        "throughput_images_per_min": throughput_ipm,
        "meets_rate_requirement": throughput_ipm >= 30.0 and len(classes) >= 3,
        "overall": overall,
        "per_class": per_class,
    }


def cleanup_test_artifacts(s3_client, ddb_client, bucket: str, records_table: str, results: list) -> dict:
    """Remove only temporary synthetic S3 uploads (2099-*) and DynamoDB records from this run."""
    deleted_s3 = 0
    deleted_ddb = 0

    for r in results:
        if r["status"] != "upload_error":
            try:
                s3_client.delete_object(Bucket=bucket, Key=r["s3_key"])
                deleted_s3 += 1
            except Exception as exc:
                print(f"[WARN] Failed to delete S3 key {r['s3_key']}: {exc}")

        try:
            items = _query_session_records(ddb_client, records_table, r["session_key"])
            for it in items:
                if it.get("source_image", {}).get("S") != r["s3_key"]:
                    continue
                ddb_client.delete_item(
                    TableName=records_table,
                    Key={
                        "session_key": it["session_key"],
                        "student_id": it["student_id"],
                    },
                )
                deleted_ddb += 1
        except Exception as exc:
            print(f"[WARN] Failed to delete DynamoDB items for {r['session_key']}: {exc}")

    return {"deleted_s3_objects": deleted_s3, "deleted_dynamodb_items": deleted_ddb}


def run_load_test(
    s3_client,
    ddb_client,
    bucket: str,
    records_table: str,
    classes: list,
    samples_by_class: dict,
    total_images: int = 36,
    duration_sec: float = 55.0,
    workers: int = 9,
    poll_interval_sec: float = 0.3,
    poll_timeout_sec: float = 30.0,
    cleanup: bool = False,
    run_id: str = None,
) -> dict:
    run_id = run_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    tasks = build_load_schedule(
        classes=classes,
        samples_by_class=samples_by_class,
        total_images=total_images,
        duration_sec=duration_sec,
        run_id=run_id,
    )

    started_at_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    start_monotonic = time.monotonic()

    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [
            executor.submit(
                _execute_single_task,
                task,
                start_monotonic,
                s3_client,
                ddb_client,
                bucket,
                records_table,
                poll_interval_sec,
                poll_timeout_sec,
            )
            for task in tasks
        ]
        for fut in concurrent.futures.as_completed(futures):
            results.append(fut.result())

    total_wall_sec = time.monotonic() - start_monotonic
    results.sort(key=lambda r: r["seq"])

    upload_offsets = [r["upload_offset_sec"] for r in results if r["status"] != "upload_error"]
    if len(upload_offsets) >= 2:
        upload_window_sec = max(upload_offsets) - min(upload_offsets)
    else:
        upload_window_sec = total_wall_sec
    # Guard against instant mock runs inflating rate infinitely when duration_sec > 0
    if duration_sec > 0:
        upload_window_sec = max(upload_window_sec, 0.01)

    summary = summarize_results(results, classes, upload_window_sec, total_wall_sec)
    cleanup_summary = None
    if cleanup:
        cleanup_summary = cleanup_test_artifacts(
            s3_client, ddb_client, bucket, records_table, results
        )

    return {
        "run_id": run_id,
        "started_at_utc": started_at_iso,
        "bucket": bucket,
        "records_table": records_table,
        "config": {
            "classes": classes,
            "total_images": total_images,
            "target_duration_sec": duration_sec,
            "workers": workers,
            "poll_timeout_sec": poll_timeout_sec,
            "cleanup": cleanup,
        },
        "summary": summary,
        "cleanup": cleanup_summary,
        "details": results,
    }


def format_report_text(report: dict) -> str:
    s = report["summary"]
    ov = s["overall"]

    def _fmt_ms(val):
        return f"{val:.1f}" if val is not None else "N/A"

    lines = [
        "=" * 78,
        "WEEK 3 LOAD TEST REPORT - FACE ATTENDANCE (AMAZON REKOGNITION)",
        "=" * 78,
        f"Run ID          : {report['run_id']}",
        f"Started (UTC)   : {report['started_at_utc']}",
        f"Classes (n={s['concurrent_classes']})   : {', '.join(s['classes'])}",
        f"Upload Window   : {s['upload_window_sec']:.2f}s (Total wall: {s['total_wall_sec']:.2f}s)",
        f"Throughput      : {s['throughput_images_per_min']:.2f} images/min "
        f"({'PASS >= 30 img/min' if s['meets_rate_requirement'] else 'FAIL < 30 img/min'})",
        f"Overall Accuracy: {ov['accuracy_pct']:.2f}% "
        f"({ov['true_positives']}/{ov['expected_faces']} faces matched, "
        f"Avg Confidence: {ov['avg_confidence_pct']:.2f}%)",
        f"E2E Latency (ms): min={_fmt_ms(ov['latency_min_ms'])} | "
        f"avg={_fmt_ms(ov['latency_avg_ms'])} | p50={_fmt_ms(ov['latency_p50_ms'])} | "
        f"p95={_fmt_ms(ov['latency_p95_ms'])} | max={_fmt_ms(ov['latency_max_ms'])}",
        "-" * 78,
        f"{'Class':<10} {'Imgs':>4} {'OK':>4} {'Fail':>4} {'Acc(%)':>8} "
        f"{'Conf(%)':>8} {'Avg(ms)':>9} {'p95(ms)':>9} {'Max(ms)':>9}",
        "-" * 78,
    ]
    for cid in s["classes"]:
        c = s["per_class"][cid]
        lines.append(
            f"{cid:<10} {c['total_requests']:>4} {c['matched_requests']:>4} "
            f"{c['failed_or_timeout']:>4} {c['accuracy_pct']:>8.2f} "
            f"{c['avg_confidence_pct']:>8.2f} {_fmt_ms(c['latency_avg_ms']):>9} "
            f"{_fmt_ms(c['latency_p95_ms']):>9} {_fmt_ms(c['latency_max_ms']):>9}"
        )
    lines.append("=" * 78)
    if report.get("cleanup"):
        cl = report["cleanup"]
        lines.append(
            f"Cleanup         : deleted {cl['deleted_s3_objects']} S3 test objects, "
            f"{cl['deleted_dynamodb_items']} DynamoDB test items"
        )
    return "\n".join(lines)


def create_aws_clients(region: str):
    import boto3

    return (
        boto3.client("s3", region_name=region),
        boto3.client("dynamodb", region_name=region),
    )


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Week 3 Load Test (>= 30 images/min across >= 3 concurrent classes)"
    )
    parser.add_argument(
        "--region", default=os.environ.get("AWS_REGION", "us-east-1"), help="AWS Region (default: us-east-1)"
    )
    parser.add_argument(
        "--bucket",
        default=os.environ.get("IMAGE_BUCKET", "face-attendance-images-hcmute"),
        help="Private S3 images bucket",
    )
    parser.add_argument(
        "--records-table",
        default=os.environ.get("RECORDS_TABLE", "FaceAttendance-Records"),
        help="DynamoDB attendance records table",
    )
    parser.add_argument(
        "--classes",
        default="class-01,class-02,class-03",
        help="Comma-separated list of >= 3 collection IDs",
    )
    parser.add_argument(
        "--image-dir",
        default=None,
        help="Optional local folder of sample images; if omitted, pulls enrolled images from S3 enroll/<class_id>/",
    )
    parser.add_argument(
        "--total-images", type=int, default=36, help="Total images to upload across all classes (default: 36)"
    )
    parser.add_argument(
        "--duration", type=float, default=55.0, help="Target upload window in seconds (default: 55s -> ~39 img/min)"
    )
    parser.add_argument(
        "--workers", type=int, default=9, help="Concurrent worker threads (default: 9)"
    )
    parser.add_argument(
        "--poll-interval", type=float, default=0.35, help="DynamoDB polling interval in seconds (default: 0.35)"
    )
    parser.add_argument(
        "--poll-timeout", type=float, default=30.0, help="Per-image matching timeout in seconds (default: 30)"
    )
    parser.add_argument(
        "--cleanup", action="store_true", help="Delete synthetic 2099-* S3 uploads and DynamoDB rows after test"
    )
    parser.add_argument(
        "--output-json", default=None, help="Optional file path to save detailed JSON results"
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    classes = [c.strip() for c in args.classes.split(",") if c.strip()]

    s3_client, ddb_client = create_aws_clients(args.region)
    if args.image_dir:
        samples_by_class = load_samples_from_dir(Path(args.image_dir), classes)
    else:
        print(f"Loading ground-truth sample images from s3://{args.bucket}/enroll/...")
        samples_by_class = load_samples_from_s3(s3_client, args.bucket, classes)

    for cid in classes:
        print(f"  - {cid}: {len(samples_by_class[cid])} sample image(s) ready")

    print(
        f"\nStarting concurrent load test: {args.total_images} images across "
        f"{len(classes)} classes over ~{args.duration:.0f}s (workers={args.workers})..."
    )
    report = run_load_test(
        s3_client=s3_client,
        ddb_client=ddb_client,
        bucket=args.bucket,
        records_table=args.records_table,
        classes=classes,
        samples_by_class=samples_by_class,
        total_images=args.total_images,
        duration_sec=args.duration,
        workers=args.workers,
        poll_interval_sec=args.poll_interval,
        poll_timeout_sec=args.poll_timeout,
        cleanup=args.cleanup,
    )

    print("\n" + format_report_text(report))

    if args.output_json:
        out_path = Path(args.output_json)
        out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Saved JSON report to: {out_path}")

    if not report["summary"]["meets_rate_requirement"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
