import json
import os
from datetime import datetime
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

dynamodb = boto3.resource("dynamodb")
RECORDS_TABLE = os.environ.get("RECORDS_TABLE", "FaceAttendance-Records")

CORS_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type,X-Amz-Date,Authorization,X-Api-Key,X-Amz-Security-Token",
    "Access-Control-Allow-Methods": "GET,OPTIONS",
    "Content-Type": "application/json; charset=utf-8",
}


class DecimalEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, Decimal):
            return float(obj)
        return super().default(obj)


def _response(status_code: int, body_obj: dict) -> dict:
    return {
        "statusCode": status_code,
        "headers": CORS_HEADERS,
        "body": json.dumps(body_obj, cls=DecimalEncoder, ensure_ascii=False),
    }


def lambda_handler(event, context):
    if not isinstance(event, dict):
        return _response(400, {"error": "Invalid event payload"})

    # Handle CORS preflight (REST API v1 & HTTP API v2)
    method = (
        event.get("httpMethod")
        or event.get("requestContext", {}).get("http", {}).get("method")
        or "GET"
    ).upper()
    if method == "OPTIONS":
        return {"statusCode": 200, "headers": CORS_HEADERS, "body": ""}

    # Support API Gateway queryStringParameters AND direct Lambda console test payload
    params = event.get("queryStringParameters") or {}
    class_id = (params.get("class_id") or event.get("class_id") or "").strip()
    date_str = (params.get("date") or event.get("date") or "").strip()

    if not class_id or not date_str:
        return _response(
            400,
            {
                "error": "Missing required query parameters: class_id and date",
                "example": "/attendance?class_id=class-01&date=2026-12-16",
            },
        )

    try:
        datetime.strptime(date_str, "%Y-%m-%d")
    except ValueError:
        return _response(
            400,
            {"error": f"Invalid date format '{date_str}'. Expected YYYY-MM-DD."},
        )

    session_key = f"{class_id}#{date_str}"
    table = dynamodb.Table(RECORDS_TABLE)

    try:
        items = []
        query_kwargs = {"KeyConditionExpression": Key("session_key").eq(session_key)}
        while True:
            resp = table.query(**query_kwargs)
            items.extend(resp.get("Items", []))
            last_key = resp.get("LastEvaluatedKey")
            if not last_key:
                break
            query_kwargs["ExclusiveStartKey"] = last_key

        items.sort(key=lambda item: str(item.get("student_id", "")))
        return _response(
            200,
            {
                "class_id": class_id,
                "date": date_str,
                "session_key": session_key,
                "count": len(items),
                "records": items,
            },
        )
    except Exception as exc:
        print(f"QUERY_ERROR for {session_key}: {exc}")
        return _response(500, {"error": "Internal server error", "detail": str(exc)})
