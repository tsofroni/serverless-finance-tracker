import json
import os
import uuid
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

from shared.auth import get_user_id
from shared.response_helper import error, success


def _get_table():
    return boto3.resource("dynamodb").Table(os.environ["SAVINGS_TABLE"])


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
        if action == "deposit":
            return _deposit(user_id, body)
        if action == "update":
            return _update(user_id, body)
        if action == "delete":
            return _delete(user_id, body.get("goalId"))
        return error(f"Unknown action: '{action}'")

    return error("Method not allowed", 405)


def _create(user_id, body):
    try:
        name = body.get("name")
        target_amount = body.get("targetAmount")
        deadline = body.get("deadline")

        if not name or target_amount is None or not deadline:
            return error("Missing required fields: name, targetAmount, deadline")

        goal_id = str(uuid.uuid4())

        _get_table().put_item(
            Item={
                "userId": user_id,
                "goalId": goal_id,
                "name": name,
                "targetAmount": Decimal(str(target_amount)),
                "currentAmount": Decimal("0"),
                "deadline": deadline,
            }
        )
        return success({"message": "Savings goal created", "goalId": goal_id}, 201)
    except Exception as exc:
        return error(str(exc), 500)


def _deposit(user_id, body):
    goal_id = body.get("goalId")
    if not goal_id:
        return error("goalId is required")
    try:
        amount = body.get("amount")
        if amount is None or Decimal(str(amount)) <= 0:
            return error("amount must be a positive number")

        _get_table().update_item(
            Key={"userId": user_id, "goalId": goal_id},
            UpdateExpression="ADD currentAmount :amt",
            ExpressionAttributeValues={":amt": Decimal(str(amount))},
        )
        return success({"message": "Deposit added"})
    except Exception as exc:
        return error(str(exc), 500)


def _update(user_id, body):
    goal_id = body.get("goalId")
    if not goal_id:
        return error("goalId is required")
    try:
        updates = []
        values = {}
        names = {}

        if "name" in body:
            # 'name' is a DynamoDB reserved word — must be aliased
            updates.append("#nm = :name")
            names["#nm"] = "name"
            values[":name"] = body["name"]
        if "targetAmount" in body:
            updates.append("targetAmount = :target")
            values[":target"] = Decimal(str(body["targetAmount"]))
        if "deadline" in body:
            updates.append("deadline = :deadline")
            values[":deadline"] = body["deadline"]
        if "currentAmount" in body:
            updates.append("currentAmount = :current")
            values[":current"] = Decimal(str(body["currentAmount"]))

        if not updates:
            return error("No fields to update")

        kwargs = {
            "Key": {"userId": user_id, "goalId": goal_id},
            "UpdateExpression": "SET " + ", ".join(updates),
            "ExpressionAttributeValues": values,
        }
        if names:
            kwargs["ExpressionAttributeNames"] = names

        _get_table().update_item(**kwargs)
        return success({"message": "Savings goal updated"})
    except Exception as exc:
        return error(str(exc), 500)


def _delete(user_id, goal_id):
    if not goal_id:
        return error("goalId is required")
    try:
        _get_table().delete_item(Key={"userId": user_id, "goalId": goal_id})
        return success({"message": "Savings goal deleted"})
    except Exception as exc:
        return error(str(exc), 500)


def _list(user_id):
    try:
        response = _get_table().query(
            KeyConditionExpression=Key("userId").eq(user_id)
        )
        return success({"goals": response.get("Items", [])})
    except Exception as exc:
        return error(str(exc), 500)
