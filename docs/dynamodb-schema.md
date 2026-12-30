# DynamoDB Schema

## Table: `transactions`

Stores both expenses and income as a single table with a `type` discriminator.

| Attribute | Type | Key | Description |
|---|---|---|---|
| `userId` | String | PK | Cognito `sub` of the signed-in user (from the API Gateway authorizer) |
| `transactionId` | String | SK | `{ISO-timestamp}#{uuid4}` — sortable by insert time |
| `type` | String | — | `"expense"` or `"income"` |
| `amount` | Number | — | Transaction amount |
| `category` | String | — | Category (see below) |
| `description` | String | — | Optional free-text note |
| `date` | String | — | `YYYY-MM-DD` — used for month filtering |
| `recurring` | Boolean | — | Whether the entry repeats |
| `recurrence` | Map | — | Only when recurring: `{ "interval": 1–52, "unit": "week" \| "month" \| "year" }`, e.g. every 2 months. Max interval: 52 weeks, 24 months, 10 years. Missing on older recurring items, which count as monthly |
| `nextDue` | String | — | Only when recurring: `YYYY-MM-DD` of the next repeat the `recurring-generator` job will add |
| `generatedFrom` | String | — | Only on entries added by `recurring-generator`: the `transactionId` of the recurring entry they repeat |

**Billing mode:** On-demand (PAY_PER_REQUEST)

**Example item — expense:**
```json
{
  "userId": "3f1c9a2e-8b4d-4e6f-9a10-5c7d2b8e4f01",
  "transactionId": "2026-05-23T08:15:30.123456+00:00#550e8400-e29b-41d4-a716-446655440000",
  "type": "expense",
  "amount": 42.50,
  "category": "food",
  "description": "Grocery run",
  "date": "2026-05-23"
}
```

**Example item — income:**
```json
{
  "userId": "3f1c9a2e-8b4d-4e6f-9a10-5c7d2b8e4f01",
  "transactionId": "2026-05-01T06:00:00.000000+00:00#7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "type": "income",
  "amount": 3000.00,
  "category": "salary",
  "description": "May salary",
  "date": "2026-05-01",
  "recurring": true,
  "recurrence": { "interval": 1, "unit": "month" },
  "nextDue": "2026-06-01"
}
```

**Example item — added by the recurring job:** `transactionId` is `{date}#recurring#{uuid of the source}`, so each repeat can be written only once.
```json
{
  "userId": "3f1c9a2e-8b4d-4e6f-9a10-5c7d2b8e4f01",
  "transactionId": "2026-06-01#recurring#7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "type": "income",
  "amount": 3000.00,
  "category": "salary",
  "description": "May salary",
  "date": "2026-06-01",
  "recurring": false,
  "generatedFrom": "2026-05-01T06:00:00.000000+00:00#7c9e6679-7425-40de-944b-e07fc1f90ae7"
}
```

---

## Table: `savings_goals`

| Attribute | Type | Key | Description |
|---|---|---|---|
| `userId` | String | PK | User identifier |
| `goalId` | String | SK | UUID v4 |
| `name` | String | — | Human-readable goal name |
| `targetAmount` | Number | — | Savings target |
| `currentAmount` | Number | — | Amount saved so far (starts at 0) |
| `deadline` | String | — | `YYYY-MM-DD` target date |

**Billing mode:** On-demand (PAY_PER_REQUEST)

**Example item:**
```json
{
  "userId": "3f1c9a2e-8b4d-4e6f-9a10-5c7d2b8e4f01",
  "goalId": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "name": "Emergency Fund",
  "targetAmount": 5000.00,
  "currentAmount": 1200.00,
  "deadline": "2026-12-31"
}
```

---

## Table: `budgets`

| Attribute | Type | Key | Description |
|---|---|---|---|
| `userId` | String | PK | User identifier |
| `category` | String | SK | Expense category (used as the natural key) |
| `monthlyLimit` | Number | — | Maximum monthly spend for this category |
| `alertThreshold` | Number | — | Alert trigger as a fraction, e.g. `0.8` = 80% |

**Billing mode:** On-demand (PAY_PER_REQUEST)

**Example item:**
```json
{
  "userId": "3f1c9a2e-8b4d-4e6f-9a10-5c7d2b8e4f01",
  "category": "food",
  "monthlyLimit": 400.00,
  "alertThreshold": 0.80
}
```

---

## Notes

- All monetary values are stored as DynamoDB `Number`, retrieved as Python `Decimal`, and serialized to JSON as `float`.
- The `transactions` table uses a composite SK (`{timestamp}#{uuid}`) so items are naturally ordered by insertion time within a user's partition.
- Month-range filtering on `transactions` uses `FilterExpression=Attr('date').begins_with('YYYY-MM')` — no GSI required.
- The `budgets` table uses `category` as the SK, which acts as a natural unique key per category per user — upserts via `put_item` are safe.
