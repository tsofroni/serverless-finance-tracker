"""Authentication and per-user isolation for every HTTP handler.

API Gateway's Cognito authorizer rejects requests without a valid token
before they reach Lambda; these tests check the second line of defence:
each handler refuses requests without verified claims and only ever touches
the caller's own items.
"""
import pytest

from conftest import ALICE, BOB, call

from shared.auth import get_user_id

TODAY = "2026-12-01"


class TestGetUserId:
    def test_returns_sub_claim(self):
        event = {"requestContext": {"authorizer": {"claims": {"sub": ALICE}}}}
        assert get_user_id(event) == ALICE

    @pytest.mark.parametrize(
        "event",
        [
            {},
            {"requestContext": None},
            {"requestContext": {}},
            {"requestContext": {"authorizer": None}},
            {"requestContext": {"authorizer": {"claims": {}}}},
            {"requestContext": {"authorizer": {"claims": {"sub": ""}}}},
        ],
    )
    def test_missing_or_empty_claims_return_none(self, event):
        assert get_user_id(event) is None


ENDPOINTS = [
    ("expenses", "GET", None, None),
    ("expenses", "POST", {"action": "create", "amount": 5, "category": "food", "date": TODAY}, None),
    ("income", "GET", None, None),
    ("income", "POST", {"action": "create", "amount": 5, "category": "salary", "date": TODAY}, None),
    ("savings", "GET", None, None),
    ("savings", "POST", {"action": "create", "name": "Bike", "targetAmount": 500, "deadline": "2027-06-01"}, None),
    ("budget", "GET", None, None),
    ("budget", "POST", {"category": "food", "monthlyLimit": 300, "alertThreshold": 0.8}, None),
    ("summary", "GET", None, {"month": "2026-12"}),
]


@pytest.mark.parametrize("name, method, body, query", ENDPOINTS)
def test_request_without_verified_user_is_rejected(aws, name, method, body, query):
    status, payload = call(name, method, user_id=None, body=body, query=query)
    assert status == 401
    assert payload == {"error": "Unauthorized"}


@pytest.mark.parametrize("name", ["expenses", "income", "savings", "budget", "summary"])
def test_cors_preflight_needs_no_token(aws, name):
    # Browsers send OPTIONS without the Authorization header.
    status, _ = call(name, "OPTIONS")
    assert status == 200


@pytest.mark.parametrize("name, list_key, category", [("expenses", "expenses", "food"), ("income", "income", "salary")])
class TestTransactionIsolation:
    def create(self, name, user, category, amount=10):
        status, payload = call(name, "POST", user, {"action": "create", "amount": amount, "category": category, "date": TODAY})
        assert status == 201
        return payload["transactionId"]

    def listed(self, name, user, list_key):
        status, payload = call(name, "GET", user)
        assert status == 200
        return payload[list_key]

    def test_users_only_see_their_own_items(self, aws, name, list_key, category):
        self.create(name, ALICE, category)

        assert len(self.listed(name, ALICE, list_key)) == 1
        assert self.listed(name, BOB, list_key) == []

    def test_items_are_stored_under_the_callers_id(self, aws, name, list_key, category):
        self.create(name, ALICE, category)
        [item] = self.listed(name, ALICE, list_key)
        assert item["userId"] == ALICE

    def test_user_cannot_delete_another_users_item(self, aws, name, list_key, category):
        transaction_id = self.create(name, ALICE, category)

        call(name, "POST", BOB, {"action": "delete", "transactionId": transaction_id})

        assert [i["transactionId"] for i in self.listed(name, ALICE, list_key)] == [transaction_id]

    def test_user_cannot_modify_another_users_item(self, aws, name, list_key, category):
        transaction_id = self.create(name, ALICE, category, amount=10)

        call(name, "POST", BOB, {"action": "update", "transactionId": transaction_id,
                                 "amount": 9999, "category": category, "date": TODAY})

        [item] = self.listed(name, ALICE, list_key)
        assert item["amount"] == 10


def test_savings_goals_are_isolated(aws):
    status, payload = call("savings", "POST", ALICE, {"action": "create", "name": "Bike", "targetAmount": 500, "deadline": "2027-06-01"})
    assert status in (200, 201)
    goal_id = payload["goalId"]

    call("savings", "POST", BOB, {"action": "delete", "goalId": goal_id})

    _, alice = call("savings", "GET", ALICE)
    _, bob = call("savings", "GET", BOB)
    assert [g["goalId"] for g in alice["goals"]] == [goal_id]
    assert bob["goals"] == []


def test_budgets_are_isolated(aws):
    call("budget", "POST", ALICE, {"category": "food", "monthlyLimit": 300, "alertThreshold": 0.8})
    call("budget", "POST", BOB, {"category": "food", "monthlyLimit": 50, "alertThreshold": 0.5})

    _, alice = call("budget", "GET", ALICE)
    _, bob = call("budget", "GET", BOB)
    assert [(b["category"], b["monthlyLimit"]) for b in alice["budgets"]] == [("food", 300)]
    assert [(b["category"], b["monthlyLimit"]) for b in bob["budgets"]] == [("food", 50)]


def test_summary_only_counts_the_callers_transactions(aws):
    call("expenses", "POST", ALICE, {"action": "create", "amount": 40, "category": "food", "date": TODAY})
    call("income", "POST", ALICE, {"action": "create", "amount": 100, "category": "salary", "date": TODAY})
    call("expenses", "POST", BOB, {"action": "create", "amount": 999, "category": "rent", "date": TODAY})

    _, summary = call("summary", "GET", ALICE, query={"month": "2026-12"})

    assert (summary["totalIncome"], summary["totalExpenses"], summary["balance"]) == (100, 40, 60)
    assert [c["category"] for c in summary["expensesByCategory"]] == ["food"]
