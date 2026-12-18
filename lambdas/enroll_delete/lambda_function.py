import json
import os
import re
import urllib.parse
from datetime import datetime, timezone

import boto3
from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError

s3 = boto3.client("s3")
rekognition = boto3.client("rekognition")
dynamodb = boto3.resource("dynamodb")

STUDENTS_TABLE = os.environ.get("STUDENTS_TABLE", "FaceAttendance-Students")
RECORDS_TABLE = os.environ.get("RECORDS_TABLE", "FaceAttendance-Records")
IMAGE_BUCKET = os.environ.get("IMAGE_BUCKET", "face-attendance-images-hcmute")

ALLOWED_EXTENSIONS = (".jpg", ".jpeg", ".png")
CORS_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type,X-Amz-Date,Authorization,X-Api-Key",
    "Access-Control-Allow-Methods": "POST,DELETE,OPTIONS",
    "Content-Type": "application/json",
}


def _format_full_name(raw_name: str) -> str:
    """Convert 'VoLyQuocDuy' or 'Vo_Ly_Quoc_Duy' -> 'Vo Ly Quoc Duy'."""
    spaced = raw_name.replace("_", " ").replace("-", " ")
    spaced = re.sub(r"(?<!^)(?<![\sA-Z])(?=[A-Z])", " ", spaced)
    return re.sub(r"\s+", " ", spaced).strip()


def _sanitize_external_id(student_id: str) -> str:
    """Rekognition ExternalImageId allows only [a-zA-Z0-9_.\\-:]+."""
    return re.sub(r"[^a-zA-Z0-9_.\-:]", "_", student_id)


def _parse_enroll_key(key: str):
    """Parse enroll/<class_id>/<student_id>_<HoTenKhongDau>.jpg."""
    if not key or key.endswith("/"):
        return None, None, None
    if not key.lower().endswith(ALLOWED_EXTENSIONS):
        return None, None, None

    parts = key.split("/")
    if len(parts) < 3 or parts[0] != "enroll":
        return None, None, None

    collection_id = parts[1].strip()
    filename = parts[-1]
    stem = filename.rsplit(".", 1)[0].strip()
    if not collection_id or not stem:
        return None, None, None

    if "_" in stem:
        student_id, raw_name = stem.split("_", 1)
        student_id = student_id.strip()
        full_name = _format_full_name(raw_name) or student_id
    else:
        student_id = stem
        full_name = stem

    return collection_id, student_id, full_name


def _list_collection_face_ids_for_student(collection_id: str, external_image_id: str) -> list:
    """Paginate Rekognition ListFaces to find all FaceIds matching ExternalImageId."""
    face_ids = []
    kwargs = {"CollectionId": collection_id, "MaxResults": 1000}
    try:
        while True:
            resp = rekognition.list_faces(**kwargs)
            for face in resp.get("Faces", []):
                if face.get("ExternalImageId") == external_image_id and face.get("FaceId"):
                    face_ids.append(face["FaceId"])
            next_token = resp.get("NextToken")
            if not next_token:
                break
            kwargs["NextToken"] = next_token
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ResourceNotFoundException":
            print(f"Collection not found while listing faces: {collection_id}")
            return []
        raise
    return face_ids


def _delete_rekognition_faces(collection_id: str, face_ids: list) -> list:
    """Delete face IDs from a Rekognition collection safely in chunks."""
    unique_ids = list(dict.fromkeys(fid for fid in face_ids if fid))
    if not unique_ids:
        return []

    deleted = []
    try:
        for i in range(0, len(unique_ids), 4096):
            chunk = unique_ids[i : i + 4096]
            resp = rekognition.delete_faces(CollectionId=collection_id, FaceIds=chunk)
            deleted.extend(resp.get("DeletedFaces", []))
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ResourceNotFoundException":
            print(f"Collection not found during delete_faces: {collection_id}")
            return deleted
        raise
    return deleted


def handle_enroll(bucket: str, key: str) -> dict:
    collection_id, student_id, full_name = _parse_enroll_key(key)
    if not collection_id or not student_id:
        print(f"Skipping non-enrollment or unsupported key: {key}")
        return {"status": "skipped", "key": key}

    students_table = dynamodb.Table(STUDENTS_TABLE)
    existing_item = students_table.get_item(
        Key={"student_id": student_id, "collection_id": collection_id}
    ).get("Item")
    old_face_id = existing_item.get("face_id") if existing_item else None

    ext_id = _sanitize_external_id(student_id)
    resp = rekognition.index_faces(
        CollectionId=collection_id,
        Image={"S3Object": {"Bucket": bucket, "Name": key}},
        ExternalImageId=ext_id,
        DetectionAttributes=["DEFAULT"],
        MaxFaces=1,
        QualityFilter="AUTO",
    )

    face_records = resp.get("FaceRecords", [])
    if not face_records:
        raise ValueError(f"No valid face detected in s3://{bucket}/{key}")

    new_face_id = face_records[0]["Face"]["FaceId"]

    # Remove previous FaceId if this student was re-enrolled so no orphan face remains
    if old_face_id and old_face_id != new_face_id:
        _delete_rekognition_faces(collection_id, [old_face_id])

    consent_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    students_table.put_item(
        Item={
            "student_id": student_id,
            "collection_id": collection_id,
            "full_name": full_name,
            "face_id": new_face_id,
            "s3_enroll_key": key,
            "consent_status": "GRANTED",
            "consent_date": consent_date,
        }
    )

    result = {
        "status": "enrolled",
        "student_id": student_id,
        "collection_id": collection_id,
        "full_name": full_name,
        "face_id": new_face_id,
        "s3_enroll_key": key,
        "consent_date": consent_date,
    }
    print(f"ENROLL_SUCCESS: {json.dumps(result, ensure_ascii=False)}")
    return result


def handle_delete(student_id: str, collection_id: str = None) -> dict:
    """
    Synchronously delete a student's data across all 3 services:
      1. Amazon Rekognition (DeleteFaces)
      2. Amazon S3 (DeleteObject)
      3. Amazon DynamoDB (FaceAttendance-Students & FaceAttendance-Records)
    If collection_id is omitted, deletes across all collections the student belongs to.
    """
    student_id = str(student_id).strip()
    collection_id = str(collection_id).strip() if collection_id else None
    students_table = dynamodb.Table(STUDENTS_TABLE)
    records_table = dynamodb.Table(RECORDS_TABLE)

    if collection_id:
        item = students_table.get_item(
            Key={"student_id": student_id, "collection_id": collection_id}
        ).get("Item")
        student_items = [item] if item else []
    else:
        student_items = []
        query_kwargs = {"KeyConditionExpression": Key("student_id").eq(student_id)}
        while True:
            resp = students_table.query(**query_kwargs)
            student_items.extend(resp.get("Items", []))
            last_key = resp.get("LastEvaluatedKey")
            if not last_key:
                break
            query_kwargs["ExclusiveStartKey"] = last_key

    # Track all collections to clean up (even if DynamoDB item was already removed)
    target_collections = {item["collection_id"] for item in student_items if item.get("collection_id")}
    if collection_id:
        target_collections.add(collection_id)

    ext_id = _sanitize_external_id(student_id)
    deleted_faces = []
    deleted_s3_keys = []
    deleted_students = 0

    # 1. Delete faces from Amazon Rekognition (both stored face_id and any matching ExternalImageId)
    for cid in sorted(target_collections):
        stored_ids = [
            item["face_id"]
            for item in student_items
            if item.get("collection_id") == cid and item.get("face_id")
        ]
        indexed_ids = _list_collection_face_ids_for_student(cid, ext_id)
        removed = _delete_rekognition_faces(cid, stored_ids + indexed_ids)
        deleted_faces.extend({"collection_id": cid, "face_id": fid} for fid in removed)

    # 2. Delete original enrollment image(s) from S3 & 3a. Delete from FaceAttendance-Students
    for item in student_items:
        s3_key = item.get("s3_enroll_key")
        if s3_key:
            try:
                s3.delete_object(Bucket=IMAGE_BUCKET, Key=s3_key)
                deleted_s3_keys.append(s3_key)
            except ClientError as exc:
                print(f"Warning deleting S3 key {s3_key}: {exc}")

        students_table.delete_item(
            Key={
                "student_id": item["student_id"],
                "collection_id": item["collection_id"],
            }
        )
        deleted_students += 1

    # 3b. Delete attendance records from FaceAttendance-Records (full pagination)
    filter_expr = Attr("student_id").eq(student_id)
    if collection_id:
        filter_expr = filter_expr & Attr("session_key").begins_with(f"{collection_id}#")

    deleted_records = 0
    scan_kwargs = {
        "FilterExpression": filter_expr,
        "ProjectionExpression": "session_key, student_id",
    }
    while True:
        scan_resp = records_table.scan(**scan_kwargs)
        items_page = scan_resp.get("Items", [])
        if items_page:
            with records_table.batch_writer() as batch:
                for rec in items_page:
                    batch.delete_item(
                        Key={
                            "session_key": rec["session_key"],
                            "student_id": rec["student_id"],
                        }
                    )
                    deleted_records += 1
        last_key = scan_resp.get("LastEvaluatedKey")
        if not last_key:
            break
        scan_kwargs["ExclusiveStartKey"] = last_key

    result = {
        "status": "deleted"
        if (deleted_faces or deleted_s3_keys or deleted_students or deleted_records)
        else "not_found",
        "student_id": student_id,
        "collection_id": collection_id or "ALL",
        "rekognition_faces_deleted": deleted_faces,
        "s3_keys_deleted": deleted_s3_keys,
        "students_deleted": deleted_students,
        "records_deleted": deleted_records,
        "deleted_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    print(f"DELETE_SUMMARY: {json.dumps(result, ensure_ascii=False)}")
    return result


def _extract_delete_payload(event: dict):
    """Extract (student_id, collection_id) for direct invoke or API Gateway delete events."""
    if not isinstance(event, dict):
        return None

    # Direct Lambda invoke: {"action": "delete", "student_id": "...", "collection_id": "..."}
    if str(event.get("action", "")).lower() == "delete":
        return event.get("student_id"), event.get("collection_id")

    # API Gateway proxy invoke (REST v1 or HTTP v2)
    method = (
        event.get("httpMethod")
        or event.get("requestContext", {}).get("http", {}).get("method")
        or ""
    ).upper()
    if method == "DELETE" or event.get("body"):
        payload = {}
        if event.get("body"):
            try:
                payload = json.loads(event["body"]) if isinstance(event["body"], str) else event["body"]
            except json.JSONDecodeError:
                payload = {}
        params = event.get("queryStringParameters") or {}
        action = str(payload.get("action", "")).lower()
        if method == "DELETE" or action == "delete":
            student_id = payload.get("student_id") or params.get("student_id")
            collection_id = payload.get("collection_id") or params.get("collection_id")
            return student_id, collection_id

    return None


def lambda_handler(event, context):
    # Handle CORS preflight if invoked behind API Gateway
    method = (
        event.get("httpMethod")
        or event.get("requestContext", {}).get("http", {}).get("method")
        or ""
    ).upper() if isinstance(event, dict) else ""
    if method == "OPTIONS":
        return {"statusCode": 200, "headers": CORS_HEADERS, "body": ""}

    # 1. Synchronous 3-service Delete branch
    delete_payload = _extract_delete_payload(event)
    if delete_payload is not None:
        student_id, collection_id = delete_payload
        if not student_id:
            return {
                "statusCode": 400,
                "headers": CORS_HEADERS,
                "body": json.dumps({"error": "Missing required field: student_id"}),
            }
        result = handle_delete(student_id, collection_id)
        return {
            "statusCode": 200,
            "headers": CORS_HEADERS,
            "body": json.dumps(result, ensure_ascii=False),
        }

    # 2. S3 Event Enrollment branch
    results = []
    for record in event.get("Records", []):
        event_name = record.get("eventName", "")
        if event_name and not event_name.startswith("ObjectCreated"):
            print(f"Ignoring S3 event {event_name}")
            continue

        bucket = record["s3"]["bucket"]["name"]
        key = urllib.parse.unquote_plus(record["s3"]["object"]["key"])
        results.append(handle_enroll(bucket, key))

    return {
        "statusCode": 200,
        "headers": CORS_HEADERS,
        "body": json.dumps(results, ensure_ascii=False),
    }
