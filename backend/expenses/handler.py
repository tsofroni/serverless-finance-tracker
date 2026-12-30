import json
import os
import uuid
from datetime import datetime, timezone
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Attr, Key

from shared.auth import get_user_id
from shared.recurrence import next_due, parse_recurrence
from shared.response_helper import error, success


def _get_table():
    return boto3.resource("dynamodb").Table(os.environ["TRANSACTIONS_TABLE"])


def handler(event, context):
    method = event.get("httpMethod", "")

    if method == "OPTIONS":
        return success({})

    user_id = get_user_id(event)
    if not user_id:
        return error("Unauthorized", 401)

    if method == "GET":
        return _list(user_id)
    if method == "POST":
        try:
            body = json.loads(event.get("body") or "{}")
        except Exception:
            return error("Invalid JSON in request body")

        action = body.get("action", "create")
        if action == "create":
            return _create(user_id, body)
        if action == "update":
            return _update(user_id, body)
        if action == "delete":
            return _delete(user_id, body.get("transactionId"))
        return error(f"Unknown action: '{action}'")

    return error("Method not allowed", 405)


def _create(user_id, body):
    try:
        amount = body.get("amount")
        category = body.get("category")
        description = body.get("description", "")
        date = body.get("date")

        if amount is None or not category or not date:
            return error("Missing required fields: amount, category, date")

        recurring, recurrence, rec_error = parse_recurrence(body)
        if rec_error:
            return error(rec_error)
        due = None
        if recurrence:
            try:
                due = next_due(date, recurrence)
            except (TypeError, ValueError):
                return error("date must be in YYYY-MM-DD format")

        timestamp = datetime.now(timezone.utc).isoformat()
        transaction_id = f"{timestamp}#{uuid.uuid4()}"

        item = {
            "userId": user_id,
            "transactionId": transaction_id,
            "type": "expense",
            "amount": Decimal(str(amount)),
            "category": category,
            "description": description,
            "date": date,
            "recurring": recurring,
        }
        if recurrence:
            item["recurrence"] = recurrence
            item["nextDue"] = due
        _get_table().put_item(Item=item)
        return success({"message": "Expense created", "transactionId": transaction_id}, 201)
    except Exception as exc:
        return error(str(exc), 500)


def _update(user_id, body):
    transaction_id = body.get("transactionId")
    if not transaction_id:
        return error("transactionId is required")
    try:
        amount = body.get("amount")
        category = body.get("category")
        description = body.get("description", "")
        date = body.get("date")

        if amount is None or not category or not date:
            return error("Missing required fields: amount, category, date")

        recurring, recurrence, rec_error = parse_recurrence(body)
        if rec_error:
            return error(rec_error)
        due = None
        if recurrence:
            try:
                due = next_due(date, recurrence)
            except (TypeError, ValueError):
                return error("date must be in YYYY-MM-DD format")

        values = {
            ":amt": Decimal(str(amount)),
            ":cat": category,
            ":desc": description,
            ":date": date,
            ":rec": recurring,
        }
        update = "SET amount = :amt, category = :cat, description = :desc, #dt = :date, recurring = :rec"
        if recurrence:
            update += ", recurrence = :recurrence, nextDue = :due"
            values[":recurrence"] = recurrence
            values[":due"] = due
        else:
            update += " REMOVE recurrence, nextDue"

        # 'date' is a DynamoDB reserved word — must be aliased
        _get_table().update_item(
            Key={"userId": user_id, "transactionId": transaction_id},
            UpdateExpression=update,
            ExpressionAttributeNames={"#dt": "date"},
            ExpressionAttributeValues=values,
        )
        return success({"message": "Expense updated"})
    except Exception as exc:
        return error(str(exc), 500)


def _delete(user_id, transaction_id):
    if not transaction_id:
        return error("transactionId is required")
    try:
        _get_table().delete_item(
            Key={"userId": user_id, "transactionId": transaction_id}
        )
        return success({"message": "Expense deleted"})
    except Exception as exc:
        return error(str(exc), 500)


def _list(user_id):
    try:
        response = _get_table().query(
            KeyConditionExpression=Key("userId").eq(user_id),
            FilterExpression=Attr("type").eq("expense"),
        )
        return success({"expenses": response.get("Items", [])})
    except Exception as exc:
        return error(str(exc), 500)
