"""Weekly budget analysis: whose data is checked and when an alert is published."""
import json
from datetime import datetime, timezone
from decimal import Decimal

import boto3
import pytest

from conftest import ALICE, BOB, REGION, load_handler

analyzer = load_handler("weekly-analyzer")
THIS_MONTH = datetime.now(timezone.utc).strftime("%Y-%m")


@pytest.fixture
def inbox(aws):
    """Subscribe an SQS queue to the alert topic to capture published alerts."""
    sqs = boto3.client("sqs", region_name=REGION)
    sns = boto3.client("sns", region_name=REGION)
    queue_url = sqs.create_queue(QueueName="alerts")["QueueUrl"]
    queue_arn = sqs.get_queue_attributes(QueueUrl=queue_url, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
    sns.subscribe(TopicArn=analyzer.os.environ["SNS_TOPIC_ARN"], Protocol="sqs", Endpoint=queue_arn)

    def read():
        messages = sqs.receive_message(QueueUrl=queue_url, MaxNumberOfMessages=10).get("Messages", [])
        return [json.loads(json.loads(m["Body"])["Message"]) for m in messages]

    return read


def add_budget(aws, user, category, limit, threshold="0.8"):
    aws.Table("finance-tracker-budgets").put_item(
        Item={"userId": user, "category": category, "monthlyLimit": Decimal(limit), "alertThreshold": Decimal(threshold)}
    )


def add_expense(aws, user, category, amount, day="01"):
    aws.Table("finance-tracker-transactions").put_item(
        Item={"userId": user, "transactionId": f"{THIS_MONTH}-{day}#{user}#{category}#{amount}", "type": "expense",
              "amount": Decimal(amount), "category": category, "date": f"{THIS_MONTH}-{day}"}
    )


def test_skips_when_no_alert_user_is_configured(aws, inbox, monkeypatch):
    monkeypatch.delenv("ALERT_USER_ID", raising=False)
    add_budget(aws, ALICE, "food", "100")
    add_expense(aws, ALICE, "food", "95")

    result = analyzer.handler({}, None)

    assert "not configured" in json.loads(result["body"])["message"]
    assert inbox() == []


@pytest.mark.parametrize(
    "spent, alerts",
    [
        ("79", 0),     # below 80 % of the limit
        ("80", 1),     # exactly at the threshold
        ("120", 1),    # over budget
    ],
)
def test_alert_threshold_boundaries(aws, inbox, monkeypatch, spent, alerts):
    monkeypatch.setenv("ALERT_USER_ID", ALICE)
    add_budget(aws, ALICE, "food", "100")
    add_expense(aws, ALICE, "food", spent)

    result = analyzer.handler({}, None)

    assert json.loads(result["body"])["alertsSent"] == alerts
    assert len(inbox()) == alerts


def test_only_the_configured_users_spending_is_analysed(aws, inbox, monkeypatch):
    monkeypatch.setenv("ALERT_USER_ID", ALICE)
    add_budget(aws, ALICE, "food", "100")
    add_expense(aws, BOB, "food", "500")      # someone else's spending
    add_budget(aws, BOB, "rent", "10")
    add_expense(aws, BOB, "rent", "999")

    result = analyzer.handler({}, None)

    assert json.loads(result["body"])["alertsSent"] == 0
    assert inbox() == []


def test_alert_message_content(aws, inbox, monkeypatch):
    monkeypatch.setenv("ALERT_USER_ID", ALICE)
    add_budget(aws, ALICE, "food", "200")
    add_expense(aws, ALICE, "food", "150", day="02")
    add_expense(aws, ALICE, "food", "50", day="03")

    analyzer.handler({}, None)

    [alert] = inbox()
    assert alert == {"category": "food", "monthlyLimit": 200.0, "currentSpending": 200.0, "percentage": 100.0, "month": THIS_MONTH}
