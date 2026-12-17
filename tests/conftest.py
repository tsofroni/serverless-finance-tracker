"""Shared fixtures: moto-mocked DynamoDB tables and helpers to call handlers.

The credentials below are dummies and the real AWS config/credentials files
are hidden, so the tests can never reach a real AWS account.
"""
import importlib.util
import json
import os
import sys
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

REGION = "eu-central-1"
ACCOUNT_ID = "123456789012"  # moto's default account

os.environ.update(
    {
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",
        "AWS_SESSION_TOKEN": "testing",
        "AWS_DEFAULT_REGION": REGION,
        "AWS_REGION": REGION,
        "AWS_CONFIG_FILE": os.devnull,
        "AWS_SHARED_CREDENTIALS_FILE": os.devnull,
        "TRANSACTIONS_TABLE": "finance-tracker-transactions",
        "SAVINGS_TABLE": "finance-tracker-savings",
        "BUDGETS_TABLE": "finance-tracker-budgets",
        "SNS_TOPIC_ARN": f"arn:aws:sns:{REGION}:{ACCOUNT_ID}:finance-tracker-budget-alerts",
    }
)
os.environ.pop("AWS_PROFILE", None)

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND_DIR))  # handlers import `shared.*` as in their ZIP

ALICE = "11111111-aaaa-4aaa-8aaa-111111111111"
BOB = "22222222-bbbb-4bbb-8bbb-222222222222"

_handlers = {}


def load_handler(name):
    """Import backend/<name>/handler.py under a unique module name."""
    if name not in _handlers:
        spec = importlib.util.spec_from_file_location(
            f"finance_handler_{name.replace('-', '_')}", BACKEND_DIR / name / "handler.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _handlers[name] = module
    return _handlers[name]


def api_event(method, user_id=None, body=None, query=None):
    """An API Gateway Lambda-proxy event. user_id=None means no verified token."""
    event = {
        "httpMethod": method,
        "body": json.dumps(body) if body is not None else None,
        "queryStringParameters": query,
        "requestContext": {},
    }
    if user_id is not None:
        event["requestContext"]["authorizer"] = {"claims": {"sub": user_id, "email": "user@example.com"}}
    return event


def call(name, method, user_id=None, body=None, query=None):
    """Invoke a handler and return (status code, parsed JSON body)."""
    response = load_handler(name).handler(api_event(method, user_id, body, query), None)
    return response["statusCode"], json.loads(response["body"])


@pytest.fixture
def aws():
    with mock_aws():
        dynamodb = boto3.resource("dynamodb", region_name=REGION)
        for table, sort_key in [
            (os.environ["TRANSACTIONS_TABLE"], "transactionId"),
            (os.environ["SAVINGS_TABLE"], "goalId"),
            (os.environ["BUDGETS_TABLE"], "category"),
        ]:
            dynamodb.create_table(
                TableName=table,
                KeySchema=[
                    {"AttributeName": "userId", "KeyType": "HASH"},
                    {"AttributeName": sort_key, "KeyType": "RANGE"},
                ],
                AttributeDefinitions=[
                    {"AttributeName": "userId", "AttributeType": "S"},
                    {"AttributeName": sort_key, "AttributeType": "S"},
                ],
                BillingMode="PAY_PER_REQUEST",
            )
        boto3.client("sns", region_name=REGION).create_topic(Name="finance-tracker-budget-alerts")
        yield dynamodb
