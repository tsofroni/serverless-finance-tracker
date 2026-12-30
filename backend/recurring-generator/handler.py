"""Daily job: add the repeats of recurring expenses and income that are due.

EventBridge Scheduler invokes this once a day. For every recurring
transaction (all users) whose nextDue is today or earlier, it adds a copy
dated nextDue and moves nextDue on to the following repeat.

Safe to run twice: a copy's transactionId is derived from its source and
date, and is written only if it does not exist yet.
"""
import json
import os
from datetime import date, datetime, timedelta, timezone

import boto3
from boto3.dynamodb.conditions import Attr
from botocore.exceptions import ClientError

from shared.recurrence import DEFAULT, first_occurrence_on_or_after

# Upper bound on copies added for one transaction in one run, in case the
# job was paused for a long time.
MAX_CATCH_UP = 60


def _get_table():
    return boto3.resource("dynamodb").Table(os.environ["TRANSACTIONS_TABLE"])


def handler(event, context):
    result = run(datetime.now(timezone.utc).date())
    return {"statusCode": 500 if result["failed"] else 200, "body": json.dumps(result)}


def run(today):
    table = _get_table()
    added = 0
    failed = 0

    for item in _recurring_items(table):
        try:
            added += _process(table, item, today)
        except Exception as exc:  # one bad item must not stop the rest
            failed += 1
            print(json.dumps({"error": str(exc), "transactionId": item.get("transactionId")}))

    result = {"added": added, "failed": failed}
    print(json.dumps(result))
    return result


def _recurring_items(table):
    """All recurring transactions of every user, following Scan pagination."""
    kwargs = {"FilterExpression": Attr("recurring").eq(True)}
    while True:
        page = table.scan(**kwargs)
        yield from page.get("Items", [])
        if "LastEvaluatedKey" not in page:
            return
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def copy_id(source_id, occurrence_date):
    """transactionId of the copy of source_id dated occurrence_date."""
    return f"{occurrence_date}#recurring#{source_id.split('#')[-1]}"


def _process(table, item, today):
    recurrence = item.get("recurrence") or DEFAULT
    anchor = date.fromisoformat(item["date"])
    old_due = item.get("nextDue")
    due = date.fromisoformat(old_due) if old_due else first_occurrence_on_or_after(anchor, recurrence, today)

    added = 0
    while due <= today and added < MAX_CATCH_UP:
        if _add_copy(table, item, due.isoformat()):
            added += 1
        due = first_occurrence_on_or_after(anchor, recurrence, due + timedelta(days=1))

    new_due = due.isoformat()
    if new_due != old_due:
        _advance(table, item, old_due, new_due)
    return added


def _add_copy(table, item, occurrence_date):
    copy = {
        "userId": item["userId"],
        "transactionId": copy_id(item["transactionId"], occurrence_date),
        "type": item["type"],
        "amount": item["amount"],
        "category": item["category"],
        "description": item.get("description", ""),
        "date": occurrence_date,
        "recurring": False,
        "generatedFrom": item["transactionId"],
    }
    try:
        table.put_item(Item=copy, ConditionExpression="attribute_not_exists(transactionId)")
        return True
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False  # already added by an earlier run
        raise


def _advance(table, item, old_due, new_due):
    """Move nextDue on, unless the user changed or stopped the series meanwhile."""
    if old_due:
        condition = "recurring = :true AND nextDue = :old"
        values = {":true": True, ":old": old_due, ":new": new_due}
    else:
        condition = "recurring = :true AND attribute_not_exists(nextDue)"
        values = {":true": True, ":new": new_due}
    try:
        table.update_item(
            Key={"userId": item["userId"], "transactionId": item["transactionId"]},
            UpdateExpression="SET nextDue = :new",
            ConditionExpression=condition,
            ExpressionAttributeValues=values,
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
