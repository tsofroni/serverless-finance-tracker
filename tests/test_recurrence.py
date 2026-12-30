"""How often a recurring expense or income repeats: stored, validated, cleared."""
import pytest

from conftest import ALICE, call

BASE = {"amount": 12.5, "category": "other", "description": "x", "date": "2026-01-31"}
HANDLERS = [("expenses", "expenses"), ("income", "income")]


def only_item(name, key):
    status, body = call(name, "GET", ALICE)
    assert status == 200
    assert len(body[key]) == 1
    return body[key][0]


def create(name, **fields):
    return call(name, "POST", ALICE, {**BASE, **fields})


@pytest.mark.parametrize("name,key", HANDLERS)
def test_recurrence_is_stored(aws, name, key):
    status, _ = create(name, recurring=True, recurrence={"interval": 2, "unit": "month"})
    assert status == 201
    item = only_item(name, key)
    assert item["recurring"] is True
    assert item["recurrence"] == {"interval": 2, "unit": "month"}


@pytest.mark.parametrize("name,key", HANDLERS)
def test_recurring_without_recurrence_defaults_to_monthly(aws, name, key):
    status, _ = create(name, recurring=True)
    assert status == 201
    assert only_item(name, key)["recurrence"] == {"interval": 1, "unit": "month"}


@pytest.mark.parametrize("name,key", HANDLERS)
def test_non_recurring_ignores_recurrence(aws, name, key):
    create(name, recurring=False, recurrence={"interval": 1, "unit": "year"})
    item = only_item(name, key)
    assert item["recurring"] is False
    assert "recurrence" not in item


@pytest.mark.parametrize("name,_key", HANDLERS)
@pytest.mark.parametrize(
    "recurrence",
    [
        {"interval": 1, "unit": "day"},
        {"interval": 0, "unit": "month"},
        {"interval": 25, "unit": "month"},
        {"interval": 53, "unit": "week"},
        {"interval": 11, "unit": "year"},
        {"interval": 1.5, "unit": "month"},
        {"interval": "2", "unit": "month"},
        {"interval": True, "unit": "month"},
        "monthly",
    ],
)
def test_invalid_recurrence_is_rejected(aws, name, _key, recurrence):
    status, body = create(name, recurring=True, recurrence=recurrence)
    assert status == 400
    assert "recurrence" in body["error"]


@pytest.mark.parametrize("name,key", HANDLERS)
def test_update_changes_and_clears_recurrence(aws, name, key):
    _, created = create(name, recurring=True, recurrence={"interval": 1, "unit": "week"})
    tid = created["transactionId"]

    status, _ = call(name, "POST", ALICE, {**BASE, "action": "update", "transactionId": tid,
                                           "recurring": True, "recurrence": {"interval": 1, "unit": "year"}})
    assert status == 200
    assert only_item(name, key)["recurrence"] == {"interval": 1, "unit": "year"}

    status, _ = call(name, "POST", ALICE, {**BASE, "action": "update", "transactionId": tid, "recurring": False})
    assert status == 200
    item = only_item(name, key)
    assert item["recurring"] is False
    assert "recurrence" not in item


@pytest.mark.parametrize("name,key", HANDLERS)
def test_invalid_update_leaves_item_unchanged(aws, name, key):
    _, created = create(name, recurring=True, recurrence={"interval": 3, "unit": "month"})
    status, _ = call(name, "POST", ALICE, {**BASE, "action": "update", "transactionId": created["transactionId"],
                                           "amount": 99, "recurring": True, "recurrence": {"interval": 0, "unit": "week"}})
    assert status == 400
    item = only_item(name, key)
    assert item["amount"] == 12.5
    assert item["recurrence"] == {"interval": 3, "unit": "month"}
