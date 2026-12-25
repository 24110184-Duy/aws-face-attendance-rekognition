"""
Local demo & unit test suite for Week 3 Wave 2 (Testing/load_test_week3.py).

Simulates an end-to-end 3-class concurrent load test (36 images across
class-01, class-02, class-03) with realistic async S3 -> Lambda -> DynamoDB
processing, verifying:
  1. Ground-truth sample loading from S3 enroll/<class_id>/ prefixes
  2. Concurrent 3-class load execution & >= 30 images/min throughput check
  3. Accurate Accuracy (%), Confidence (%), and Latency (avg/p50/p95/max) math
  4. Safe --cleanup removes ONLY temporary 2099-* load test data, preserving
     real attendance records (e.g. 2026-12-18).

Runs 100% locally without AWS credentials or boto3 installed.
Usage:
    python -B Testing/test_load_test_local.py
"""

import importlib.util
import io
import threading
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
LOAD_TEST_PATH = REPO_ROOT / "Testing" / "load_test_week3.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("load_test_week3", LOAD_TEST_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeAwsPipeline:
    """Thread-safe mock S3 + DynamoDB that mimics async S3->Lambda->DynamoDB matching."""

    def __init__(self, fail_every_n: int = 0):
        self.lock = threading.Lock()
        self.objects = {
            "enroll/class-01/24110184_VoLyQuocDuy.jpg": b"fake-jpeg-duy-c1",
            "enroll/class-01/24110196_PhamLePhatDat.jpg": b"fake-jpeg-dat-c1",
            "enroll/class-02/24110001_NguyenMinhAnh.jpg": b"fake-jpeg-anh-c2",
            "enroll/class-03/24110002_TranQuocBao.jpg": b"fake-jpeg-bao-c3",
        }
        # Pre-existing real Week 2 attendance record (must NEVER be touched by cleanup!)
        self.ddb_items = {
            ("class-01#2026-12-18", "24110184"): {
                "session_key": {"S": "class-01#2026-12-18"},
                "student_id": {"S": "24110184"},
                "confidence": {"N": "99.96"},
                "source_image": {"S": "uploads/class-01/2026-12-18_real.jpg"},
            }
        }
        self.upload_counter = 0
        self.fail_every_n = fail_every_n
        self.class_student_map = {
            b"fake-jpeg-duy-c1": ("24110184", 99.62),
            b"fake-jpeg-dat-c1": ("24110196", 98.85),
            b"fake-jpeg-anh-c2": ("24110001", 97.90),
            b"fake-jpeg-bao-c3": ("24110002", 98.40),
        }

    # --- S3 methods ---
    def list_objects_v2(self, Bucket, Prefix, **kwargs):
        with self.lock:
            contents = [{"Key": k} for k in sorted(self.objects) if k.startswith(Prefix)]
        return {"Contents": contents, "IsTruncated": False}

    def get_object(self, Bucket, Key):
        with self.lock:
            data = self.objects[Key]
        return {"Body": io.BytesIO(data)}

    def put_object(self, Bucket, Key, Body, ContentType="image/jpeg"):
        with self.lock:
            self.objects[Key] = Body
            self.upload_counter += 1
            seq = self.upload_counter

        # Simulate async S3 Event -> Lambda -> Rekognition -> DynamoDB write
        def _async_lambda():
            # Varied realistic simulated latency (40ms - 140ms for fast local demo)
            time.sleep(0.04 + (seq % 5) * 0.025)
            if self.fail_every_n and (seq % self.fail_every_n == 0):
                return  # Simulate an unmatched / failed image
            parts = Key.split("/")
            class_id = parts[1]
            session_date = parts[2].split("_", 1)[0]
            student_id, conf = self.class_student_map[Body]
            session_key = f"{class_id}#{session_date}"
            with self.lock:
                self.ddb_items[(session_key, student_id)] = {
                    "session_key": {"S": session_key},
                    "student_id": {"S": student_id},
                    "confidence": {"N": str(conf)},
                    "source_image": {"S": Key},
                }

        threading.Thread(target=_async_lambda, daemon=True).start()

    def delete_object(self, Bucket, Key):
        with self.lock:
            self.objects.pop(Key, None)

    # --- DynamoDB methods ---
    def query(self, TableName, KeyConditionExpression, ExpressionAttributeValues, **kwargs):
        sk = ExpressionAttributeValues[":sk"]["S"]
        with self.lock:
            matched = [v for (k_sk, _), v in self.ddb_items.items() if k_sk == sk]
        return {"Items": matched}

    def delete_item(self, TableName, Key):
        k = (Key["session_key"]["S"], Key["student_id"]["S"])
        with self.lock:
            self.ddb_items.pop(k, None)


def test_full_3_class_load_test_and_cleanup(mod):
    print("\n[TEST 1] Load Test 36 anh / 3 lop song song (class-01..03) + Cleanup an toan")
    pipe = FakeAwsPipeline(fail_every_n=0)
    classes = ["class-01", "class-02", "class-03"]

    samples = mod.load_samples_from_s3(pipe, "face-attendance-images-hcmute", classes)
    assert len(samples["class-01"]) == 2
    assert len(samples["class-02"]) == 1
    assert len(samples["class-03"]) == 1

    # Run 36 images paced over 1.2s locally (fast demo!) -> throughput > 30 img/min
    report = mod.run_load_test(
        s3_client=pipe,
        ddb_client=pipe,
        bucket="face-attendance-images-hcmute",
        records_table="FaceAttendance-Records",
        classes=classes,
        samples_by_class=samples,
        total_images=36,
        duration_sec=1.2,
        workers=9,
        poll_interval_sec=0.02,
        poll_timeout_sec=3.0,
        cleanup=True,
        run_id="demo_local",
    )

    print(mod.format_report_text(report))

    s = report["summary"]
    assert s["concurrent_classes"] == 3
    assert s["meets_rate_requirement"] is True
    assert s["overall"]["total_requests"] == 36
    assert s["overall"]["matched_requests"] == 36
    assert s["overall"]["accuracy_pct"] == 100.0
    assert s["overall"]["latency_avg_ms"] > 0
    assert s["overall"]["latency_p95_ms"] >= s["overall"]["latency_p50_ms"]

    for cid in classes:
        assert s["per_class"][cid]["total_requests"] == 12
        assert s["per_class"][cid]["accuracy_pct"] == 100.0

    # Verify cleanup removed all 36 synthetic artifacts while preserving real 2026-12-18 data
    assert report["cleanup"]["deleted_s3_objects"] == 36
    assert report["cleanup"]["deleted_dynamodb_items"] == 36
    assert ("class-01#2026-12-18", "24110184") in pipe.ddb_items
    assert len(pipe.ddb_items) == 1
    assert all(not k.startswith("uploads/") for k in pipe.objects)
    print("  -> PASS (36/36 matched, 3 lop song song, du lieu that 2026-12-18 duoc bao toan)")


def test_partial_failure_accuracy_calculation(mod):
    print("\n[TEST 2] Kiem tra tinh Accuracy (%) khi co 1/9 anh khong khop (timeout/miss)")
    pipe = FakeAwsPipeline(fail_every_n=9)  # 1 out of 9 images fails to match
    classes = ["class-01", "class-02", "class-03"]
    samples = mod.load_samples_from_s3(pipe, "face-attendance-images-hcmute", classes)

    report = mod.run_load_test(
        s3_client=pipe,
        ddb_client=pipe,
        bucket="face-attendance-images-hcmute",
        records_table="FaceAttendance-Records",
        classes=classes,
        samples_by_class=samples,
        total_images=9,
        duration_sec=0.3,
        workers=3,
        poll_interval_sec=0.02,
        poll_timeout_sec=0.35,
        cleanup=True,
        run_id="demo_partial",
    )

    ov = report["summary"]["overall"]
    assert ov["matched_requests"] == 8
    assert ov["failed_or_timeout"] == 1
    assert ov["accuracy_pct"] == round((8 / 9) * 100.0, 2)
    print(f"  Matched=8/9 -> Accuracy={ov['accuracy_pct']}% (chinh xac 88.89%)")
    print("  -> PASS")


def test_min_3_classes_guard(mod):
    print("\n[TEST 3] Chan chay neu chi truyen < 3 lop (dam bao yeu cau >= 3 collections)")
    try:
        mod.build_load_schedule(
            classes=["class-01", "class-02"],
            samples_by_class={},
            total_images=30,
            duration_sec=60,
            run_id="x",
        )
        raise AssertionError("Expected ValueError for < 3 classes")
    except ValueError as exc:
        print(f"  Chan dung quy dinh: {exc}")
        print("  -> PASS")


def main():
    print("=== DEMO & UNIT TEST TUAN 3 - DOT 2 (LOAD TEST >= 30 ANH/PHUT, 3 LOP) ===")
    mod = _load_module()
    test_full_3_class_load_test_and_cleanup(mod)
    test_partial_failure_accuracy_calculation(mod)
    test_min_3_classes_guard(mod)
    print("\n=== TAT CA 3/3 TEST CASE DOT 2 DEU PASS! ===")


if __name__ == "__main__":
    main()
