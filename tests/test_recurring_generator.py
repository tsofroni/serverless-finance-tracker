"""Daily job that adds the due repeats of recurring transactions."""
from datetime import date
from decimal import Decimal

import pytest
from boto3.dynamodb.conditions import Key

from conftest import ALICE, BOB, call, load_handler

generator = load_handler("recurring-generator")
from shared.recurrence import first_occurrence_on_or_after, next_due, occurrence  # noqa: E402

TABLE = "finance-tracker-transactions"
MONTHLY = {"interval": Decimal(1), "unit": "month"}


# --- date arithmetic ---------------------------------------------------------

@pytest.mark.parametrize(
    "anchor,recurrence,k,expected",
    [
        ("2026-01-31", {"interval": 1, "unit": "month"}, 1, "2026-02-28"),
        ("2026-01-31", {"interval": 1, "unit": "month"}, 2, "2026-03-31"),  # back to the 31st
        ("2024-02-29", {"interval": 1, "unit": "year"}, 1, "2025-02-28"),
        ("2024-02-29", {"interval": 1, "unit": "year"}, 4, "2028-02-29"),
        ("2026-12-28", {"interval": 1, "unit": "week"}, 1, "2027-01-04"),
        ("2026-11-15", {"interval": 3, "unit": "month"}, 1, "2027-02-15"),
        ("2026-05-10", {"interval": 2, "unit": "week"}, 3, "2026-06-21"),
    ],
)
def test_occurrence(anchor, recurrence, k, expected):
    assert occurrence(date.fromisoformat(anchor), recurrence, k).isoformat() == expected


def test_first_occurrence_is_never_the_anchor():
    anchor = date(2026, 3, 1)
    assert first_occurrence_on_or_after(anchor, MONTHLY, anchor) == date(2026, 4, 1)
    assert first_occurrence_on_or_after(anchor, MONTHLY, date(2026, 1, 1)) == date(2026, 4, 1)


def test_next_due_does_not_backfill_past_repeats():
    assert next_due("2026-01-15", MONTHLY, today=date(2026, 6, 20)) == "2026-07-15"
    assert next_due("2026-01-15", MONTHLY, today=date(2026, 6, 15)) == "2026-06-15"


# --- API stores nextDue --------------------------------------------------------

@pytest.mark.parametrize("name,key", [("expenses", "expenses"), ("income", "income")])
def test_api_sets_and_clears_next_due(aws, name, key):
    base = {"amount": 5, "category": "other", "date": "2026-01-10"}
    _, created = call(name, "POST", ALICE, {**base, "recurring": True, "recurrence": {"interval": 1, "unit": "week"}})
    item = call(name, "GET", ALICE)[1][key][0]
    assert item["nextDue"] == next_due("2026-01-10", {"interval": 1, "unit": "week"})

    call(name, "POST", ALICE, {**base, "action": "update", "transactionId": created["transactionId"], "recurring": False})
    assert "nextDue" not in call(name, "GET", ALICE)[1][key][0]


def test_api_rejects_bad_date_for_recurring(aws):
    status, body = call("expenses", "POST", ALICE, {"amount": 5, "category": "other", "date": "31.01.2026",
                                                     "recurring": True})
    assert status == 400
    assert "YYYY-MM-DD" in body["error"]


# --- generator -----------------------------------------------------------------

def put_source(aws, user=ALICE, tid="2026-01-31T09:00:00+00:00#abc", **extra):
    item = {"userId": user, "transactionId": tid, "type": "expense", "amount": Decimal("850"),
            "category": "rent", "description": "Flat", "date": "2026-01-31", "recurring": True,
            "recurrence": MONTHLY, **extra}
    aws.Table(TABLE).put_item(Item=item)
    return item


def items(aws, user=ALICE):
    return aws.Table(TABLE).query(KeyConditionExpression=Key("userId").eq(user))["Items"]


def copies(aws, user=ALICE):
    return sorted((i for i in items(aws, user) if "generatedFrom" in i), key=lambda i: i["date"])


def source(aws, user=ALICE):
    return next(i for i in items(aws, user) if "generatedFrom" not in i)


def test_adds_due_copy_and_advances_next_due(aws):
    put_source(aws, nextDue="2026-02-28")
    assert generator.run(date(2026, 2, 28)) == {"added": 1, "failed": 0}

    [copy] = copies(aws)
    assert copy["date"] == "2026-02-28"
    assert copy["amount"] == Decimal("850")
    assert copy["category"] == "rent" and copy["type"] == "expense"
    assert copy["recurring"] is False
    assert copy["generatedFrom"] == "2026-01-31T09:00:00+00:00#abc"
    assert source(aws)["nextDue"] == "2026-03-31"  # anchored on the 31st


def test_nothing_due_adds_nothing(aws):
    put_source(aws, nextDue="2026-03-31")
    assert generator.run(date(2026, 3, 30))["added"] == 0
    assert copies(aws) == []
    assert source(aws)["nextDue"] == "2026-03-31"


def test_running_twice_adds_once(aws):
    put_source(aws, nextDue="2026-02-28")
    generator.run(date(2026, 2, 28))
    # Simulate a crash between adding the copy and advancing nextDue.
    aws.Table(TABLE).update_item(Key={"userId": ALICE, "transactionId": "2026-01-31T09:00:00+00:00#abc"},
                                 UpdateExpression="SET nextDue = :d", ExpressionAttributeValues={":d": "2026-02-28"})
    assert generator.run(date(2026, 2, 28))["added"] == 0
    assert len(copies(aws)) == 1
    assert source(aws)["nextDue"] == "2026-03-31"


def test_catches_up_missed_days(aws):
    put_source(aws, nextDue="2026-02-28")
    assert generator.run(date(2026, 4, 2))["added"] == 2
    assert [c["date"] for c in copies(aws)] == ["2026-02-28", "2026-03-31"]
    assert source(aws)["nextDue"] == "2026-04-30"


def test_catch_up_is_capped(aws):
    put_source(aws, recurrence={"interval": Decimal(1), "unit": "week"}, nextDue="2026-01-01")
    assert generator.run(date(2028, 1, 1))["added"] == generator.MAX_CATCH_UP


def test_legacy_item_without_next_due_or_recurrence(aws):
    put_source(aws, recurrence=None)
    aws.Table(TABLE).update_item(Key={"userId": ALICE, "transactionId": "2026-01-31T09:00:00+00:00#abc"},
                                 UpdateExpression="REMOVE recurrence")
    assert generator.run(date(2026, 3, 31))["added"] == 1  # treated as monthly, from today on
    assert [c["date"] for c in copies(aws)] == ["2026-03-31"]
    assert source(aws)["nextDue"] == "2026-04-30"


def test_non_recurring_items_are_ignored(aws):
    put_source(aws, recurring=False, nextDue="2026-02-28")
    assert generator.run(date(2026, 3, 1))["added"] == 0


def test_processes_every_user(aws):
    put_source(aws, user=ALICE, nextDue="2026-02-28")
    put_source(aws, user=BOB, tid="2026-01-31T10:00:00+00:00#def", nextDue="2026-02-28")
    assert generator.run(date(2026, 2, 28))["added"] == 2
    assert len(copies(aws, ALICE)) == 1 and len(copies(aws, BOB)) == 1


def test_does_not_resurrect_a_deleted_source(aws):
    item = put_source(aws, nextDue="2026-02-28")
    generator._advance(aws.Table(TABLE), item, "2026-02-28", "2026-03-31")  # fine while it exists
    aws.Table(TABLE).delete_item(Key={"userId": ALICE, "transactionId": item["transactionId"]})
    generator._advance(aws.Table(TABLE), item, "2026-03-31", "2026-04-30")
    assert items(aws) == []


def test_bad_item_does_not_stop_the_others(aws):
    put_source(aws, tid="2026-01-01T00:00:00+00:00#bad", date="not-a-date")
    put_source(aws, nextDue="2026-02-28")
    result = generator.run(date(2026, 2, 28))
    assert result == {"added": 1, "failed": 1}
    status = generator.handler({}, None)["statusCode"]
    assert status == 500
