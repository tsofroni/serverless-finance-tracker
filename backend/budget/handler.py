import json
import os
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

from shared.auth import get_user_id
from shared.response_helper import error, success


def _get_table():
    return boto3.resource("dynamodb").Table(os.environ["BUDGETS_TABLE"])


def handler(event, context):
    method = event.get("httpMethod", "")

    if method == "OPTIONS":
        return success({})

    user_id = get_user_id(event)
    if not user_id:
        return error("Unauthorized", 401)

    if method == "POST":
        return _upsert(user_id, event)
    if method == "GET":
        return _list(user_id)
    return error("Method not allowed", 405)


def _upsert(user_id, event):
    try:
        body = json.loads(event.get("body") or "{}")
        category = body.get("category")
        monthly_limit = body.get("monthlyLimit")
        alert_threshold = body.get("alertThreshold")

        if not category or monthly_limit is None or alert_threshold is None:
            return error("Missing required fields: category, monthlyLimit, alertThreshold")

        _get_table().put_item(
            Item={
                "userId": user_id,
                "category": category,
                "monthlyLimit": Decimal(str(monthly_limit)),
                "alertThreshold": Decimal(str(alert_threshold)),
            }
        )
        return success({"message": "Budget saved"})
    except Exception as exc:
        return error(str(exc), 500)


def _list(user_id):
    try:
        response = _get_table().query(
            KeyConditionExpression=Key("userId").eq(user_id)
        )
        return success({"budgets": response.get("Items", [])})
    except Exception as exc:
        return error(str(exc), 500)
