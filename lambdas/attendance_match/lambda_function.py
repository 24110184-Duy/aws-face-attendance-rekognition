import io
import json
import os
import time
import urllib.parse
from datetime import datetime, timezone
from decimal import Decimal

import boto3
from botocore.exceptions import ClientError
from PIL import Image, ImageOps

s3 = boto3.client("s3")
rekognition = boto3.client("rekognition")
cloudwatch = boto3.client("cloudwatch")
dynamodb = boto3.resource("dynamodb")

STUDENTS_TABLE = os.environ.get("STUDENTS_TABLE", "FaceAttendance-Students")
RECORDS_TABLE = os.environ.get("RECORDS_TABLE", "FaceAttendance-Records")
SIMILARITY_THRESHOLD = float(os.environ.get("SIMILARITY_THRESHOLD", "85"))
CLOUDWATCH_NAMESPACE = os.environ.get("CLOUDWATCH_NAMESPACE", "FaceAttendance")
ENABLE_CLOUDWATCH_METRICS = (
    os.environ.get("ENABLE_CLOUDWATCH_METRICS", "true").lower() == "true"
)

ALLOWED_EXTENSIONS = (".jpg", ".jpeg", ".png")
MAX_IMAGE_SIDE = 4096
MAX_REKOGNITION_BYTES = 4_800_000  # Stay safely below Rekognition's 5 MB Bytes limit
MIN_CROP_SIZE_PX = 20
CROP_PAD_X = 0.20  # 20% horizontal padding around detected face box
CROP_PAD_Y = 0.25  # 25% vertical padding around detected face box


def _parse_upload_key(key: str):
    """Parse uploads/<class_id>/<YYYY-MM-DD>_<ten>.jpg."""
    if not key or key.endswith("/"):
        return None, None
    if not key.lower().endswith(ALLOWED_EXTENSIONS):
        return None, None

    parts = key.split("/")
    if len(parts) < 3 or parts[0] != "uploads":
        return None, None

    collection_id = parts[1].strip()
    if not collection_id:
        return None, None

    filename = parts[-1]
    candidate_date = filename.split("_", 1)[0].strip()
    try:
        datetime.strptime(candidate_date, "%Y-%m-%d")
        session_date = candidate_date
    except ValueError:
        session_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    return collection_id, session_date


LANCZOS = getattr(Image, "Resampling", Image).LANCZOS


def _prepare_upright_image(raw_bytes: bytes):
    """
    Normalize EXIF orientation in RAM so Rekognition BoundingBox coordinates
    match Pillow pixel coordinates 1:1, and ensure JPEG payload is under 5 MB.
    """
    pil_img = Image.open(io.BytesIO(raw_bytes))
    pil_img = ImageOps.exif_transpose(pil_img).convert("RGB")

    # Downscale oversized photos while preserving aspect ratio
    if max(pil_img.size) > MAX_IMAGE_SIDE:
        pil_img.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE), LANCZOS)

    quality = 92
    while True:
        buf = io.BytesIO()
        pil_img.save(buf, format="JPEG", quality=quality)
        jpeg_bytes = buf.getvalue()
        if len(jpeg_bytes) <= MAX_REKOGNITION_BYTES:
            return pil_img, jpeg_bytes

        if quality > 75:
            quality -= 7
        else:
            new_w = max(640, int(pil_img.width * 0.8))
            new_h = max(640, int(pil_img.height * 0.8))
            pil_img = pil_img.resize((new_w, new_h), LANCZOS)


def _crop_face_bytes(pil_img: Image.Image, bbox: dict) -> bytes:
    """Crop a single face in RAM (BytesIO) with safe padding."""
    img_w, img_h = pil_img.size
    box_w = bbox["Width"] * img_w
    box_h = bbox["Height"] * img_h
    pad_x = box_w * CROP_PAD_X
    pad_y = box_h * CROP_PAD_Y

    left = max(0, int(bbox["Left"] * img_w - pad_x))
    top = max(0, int(bbox["Top"] * img_h - pad_y))
    right = min(img_w, int((bbox["Left"] + bbox["Width"]) * img_w + pad_x))
    bottom = min(img_h, int((bbox["Top"] + bbox["Height"]) * img_h + pad_y))

    if (right - left) < MIN_CROP_SIZE_PX or (bottom - top) < MIN_CROP_SIZE_PX:
        return b""

    crop_buf = io.BytesIO()
    pil_img.crop((left, top, right, bottom)).save(crop_buf, format="JPEG", quality=92)
    return crop_buf.getvalue()


def _publish_metrics(
    collection_id: str,
    faces_detected: int,
    faces_matched: int,
    match_failures: int,
    latency_ms: float,
    average_confidence=None,
) -> bool:
    """
    Publish custom CloudWatch metrics for both aggregate monitoring (used by
    Alarms across all classes) and per-class breakdown (Dimension: ClassId).
    Never raises so monitoring failures cannot break attendance recording.
    """
    if not ENABLE_CLOUDWATCH_METRICS:
        return False

    metric_data = []

    def _add(name: str, value: float, unit: str):
        metric_data.append({"MetricName": name, "Value": float(value), "Unit": unit})
        if collection_id:
            metric_data.append(
                {
                    "MetricName": name,
                    "Dimensions": [{"Name": "ClassId", "Value": collection_id}],
                    "Value": float(value),
                    "Unit": unit,
                }
            )

    _add("FacesDetected", faces_detected, "Count")
    _add("FacesMatched", faces_matched, "Count")
    _add("MatchFailures", match_failures, "Count")
    _add("MatchLatencyMs", latency_ms, "Milliseconds")
    if average_confidence is not None:
        _add("AverageConfidence", average_confidence, "Percent")

    try:
        cloudwatch.put_metric_data(
            Namespace=CLOUDWATCH_NAMESPACE,
            MetricData=metric_data,
        )
        return True
    except Exception as exc:
        print(f"[WARN] Failed to publish CloudWatch metrics: {exc}")
        return False


def process_classroom_image(bucket: str, key: str) -> dict:
    collection_id, session_date = _parse_upload_key(key)
    if not collection_id:
        print(f"Skipping non-upload or unsupported key: {key}")
        return {"status": "skipped", "key": key}

    start_ts = time.perf_counter()

    # Download image into RAM only (never write cropped images back to S3)
    try:
        obj = s3.get_object(Bucket=bucket, Key=key)
        raw_bytes = obj["Body"].read()
        pil_img, upright_bytes = _prepare_upright_image(raw_bytes)

        detect_resp = rekognition.detect_faces(
            Image={"Bytes": upright_bytes},
            Attributes=["DEFAULT"],
        )
    except Exception:
        latency_ms = round((time.perf_counter() - start_ts) * 1000.0, 2)
        _publish_metrics(
            collection_id=collection_id,
            faces_detected=0,
            faces_matched=0,
            match_failures=1,
            latency_ms=latency_ms,
        )
        raise

    face_details = detect_resp.get("FaceDetails", [])
    print(
        f"Detected {len(face_details)} face(s) in s3://{bucket}/{key} "
        f"(size={pil_img.width}x{pil_img.height})"
    )

    # Match each detected face and deduplicate by student_id keeping highest confidence
    best_matches = {}
    unmatched_faces = 0
    for idx, face in enumerate(face_details, start=1):
        crop_bytes = _crop_face_bytes(pil_img, face["BoundingBox"])
        if not crop_bytes:
            print(f"Face #{idx}: crop too small, skipping.")
            unmatched_faces += 1
            continue

        try:
            search_resp = rekognition.search_faces_by_image(
                CollectionId=collection_id,
                Image={"Bytes": crop_bytes},
                MaxFaces=1,
                FaceMatchThreshold=SIMILARITY_THRESHOLD,
                QualityFilter="AUTO",
            )
        except ClientError as exc:
            err_code = exc.response["Error"]["Code"]
            if err_code == "InvalidParameterException":
                print(f"Face #{idx}: no searchable face in cropped region, skipping.")
                unmatched_faces += 1
                continue
            if err_code == "ResourceNotFoundException":
                print(f"ERROR: Rekognition collection '{collection_id}' does not exist.")
                latency_ms = round((time.perf_counter() - start_ts) * 1000.0, 2)
                failure_count = max(1, len(face_details))
                metrics_ok = _publish_metrics(
                    collection_id=collection_id,
                    faces_detected=len(face_details),
                    faces_matched=0,
                    match_failures=failure_count,
                    latency_ms=latency_ms,
                )
                return {
                    "status": "error",
                    "key": key,
                    "error": f"Collection '{collection_id}' not found",
                    "faces_detected": len(face_details),
                    "matched_count": 0,
                    "match_failures": failure_count,
                    "latency_ms": latency_ms,
                    "metrics_published": metrics_ok,
                }
            latency_ms = round((time.perf_counter() - start_ts) * 1000.0, 2)
            _publish_metrics(
                collection_id=collection_id,
                faces_detected=len(face_details),
                faces_matched=0,
                match_failures=max(1, unmatched_faces + 1),
                latency_ms=latency_ms,
            )
            raise

        matches = search_resp.get("FaceMatches", [])
        if not matches:
            print(f"Face #{idx}: no match >= {SIMILARITY_THRESHOLD}% in {collection_id}.")
            unmatched_faces += 1
            continue

        top_match = matches[0]
        student_id = top_match["Face"].get("ExternalImageId")
        similarity = round(float(top_match["Similarity"]), 2)
        if not student_id:
            unmatched_faces += 1
            continue

        prev = best_matches.get(student_id)
        if prev is None or similarity > prev:
            best_matches[student_id] = similarity

    students_table = dynamodb.Table(STUDENTS_TABLE)
    records_table = dynamodb.Table(RECORDS_TABLE)
    session_key = f"{collection_id}#{session_date}"
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    recorded = []
    skipped_revoked = []

    for student_id, similarity in sorted(best_matches.items()):
        student_item = students_table.get_item(
            Key={"student_id": student_id, "collection_id": collection_id}
        ).get("Item", {})

        if student_item.get("consent_status") == "REVOKED":
            print(f"Skipping student {student_id}: consent_status is REVOKED.")
            skipped_revoked.append(student_id)
            continue

        full_name = student_item.get("full_name", student_id)
        records_table.put_item(
            Item={
                "session_key": session_key,
                "student_id": student_id,
                "full_name": full_name,
                "timestamp": now_iso,
                "confidence": Decimal(str(similarity)),
                "source_image": key,
            }
        )
        recorded.append(
            {
                "student_id": student_id,
                "full_name": full_name,
                "confidence": similarity,
            }
        )

    faces_detected = len(face_details)
    matched_count = len(recorded)
    match_failures = 1 if faces_detected == 0 else unmatched_faces
    average_confidence = (
        round(sum(item["confidence"] for item in recorded) / matched_count, 2)
        if matched_count > 0
        else None
    )
    latency_ms = round((time.perf_counter() - start_ts) * 1000.0, 2)
    metrics_published = _publish_metrics(
        collection_id=collection_id,
        faces_detected=faces_detected,
        faces_matched=matched_count,
        match_failures=match_failures,
        latency_ms=latency_ms,
        average_confidence=average_confidence,
    )

    result = {
        "status": "processed",
        "key": key,
        "session_key": session_key,
        "faces_detected": faces_detected,
        "matched_count": matched_count,
        "match_failures": match_failures,
        "average_confidence": average_confidence,
        "latency_ms": latency_ms,
        "metrics_published": metrics_published,
        "matched": recorded,
        "skipped_revoked": skipped_revoked,
    }
    print(f"MATCH_SUMMARY: {json.dumps(result, ensure_ascii=False)}")
    return result


def lambda_handler(event, context):
    summary = []
    for record in event.get("Records", []):
        event_name = record.get("eventName", "")
        if event_name and not event_name.startswith("ObjectCreated"):
            print(f"Ignoring S3 event {event_name}")
            continue

        bucket = record["s3"]["bucket"]["name"]
        key = urllib.parse.unquote_plus(record["s3"]["object"]["key"])
        summary.append(process_classroom_image(bucket, key))

    return {
        "statusCode": 200,
        "body": json.dumps(summary, ensure_ascii=False),
    }
