# Security Model

This document describes the security design decisions in this project — what protections are in place, what trade-offs were made, and what would need to change for a production multi-user deployment.

---

## Credentials and Secrets

**Rule: no credentials in source code.**

| Layer | Mechanism |
|---|---|
| Backend (Lambda) | All sensitive values via `os.environ` — table names, SNS ARN, SES addresses |
| Frontend (Vite) | API base URL via `import.meta.env.VITE_API_URL`, injected at build time |
| `.gitignore` | `.env`, `.env.local`, `.aws/`, `*.zip` — never committed |

No ARNs, account IDs, API keys, or region-specific identifiers appear in the codebase.

---

## IAM — Least Privilege

A single IAM role (`finance-tracker-lambda-role`) is used for all Lambda functions. This is a pragmatic simplification for a single-user project. The permissions granted:

### DynamoDB

```json
{
  "Effect": "Allow",
  "Action": [
    "dynamodb:PutItem",
    "dynamodb:GetItem",
    "dynamodb:UpdateItem",
    "dynamodb:DeleteItem",
    "dynamodb:Query"
  ],
  "Resource": [
    "arn:aws:dynamodb:<region>:<account-id>:table/finance-tracker-transactions",
    "arn:aws:dynamodb:<region>:<account-id>:table/finance-tracker-savings",
    "arn:aws:dynamodb:<region>:<account-id>:table/finance-tracker-budgets"
  ]
}
```

Note: `dynamodb:Scan` is intentionally omitted. All queries use `Query` with a `userId` partition key — full table scans are never needed.

### SNS (weekly-analyzer only)

```json
{
  "Effect": "Allow",
  "Action": "sns:Publish",
  "Resource": "arn:aws:sns:<region>:<account-id>:finance-tracker-budget-alerts"
}
```

### SES (alert-notifier only)

```json
{
  "Effect": "Allow",
  "Action": "ses:SendEmail",
  "Resource": "*"
}
```

The `Resource: *` for SES is a current simplification. In a hardened setup, this would be restricted to specific verified SES identity ARNs.

---

## API Gateway

- **Cognito authorizer** — every `GET` and `POST` method requires a valid Cognito ID token (`Authorization: Bearer <token>`). API Gateway verifies signature, issuer, audience and expiry before Lambda runs. `OPTIONS` methods stay unauthenticated because browsers send preflight requests without credentials.
- **Fail closed** — each handler reads the user ID only from `requestContext.authorizer.claims.sub`. If it is missing (for example because a method was left without the authorizer), the handler returns `401` instead of falling back to a default user.
- **Sign-in flow** — the frontend uses the Cognito Hosted UI with the OAuth 2.0 Authorization Code flow and PKCE. The app client has no client secret. The ID token is kept in `sessionStorage` and discarded 60 seconds before it expires.
- **CORS headers** — `Access-Control-Allow-Origin: *` is set in both the Lambda response headers and the API Gateway OPTIONS Mock integration. For stricter deployments, replace `*` with the specific CloudFront domain.
- **HTTPS only** — API Gateway enforces HTTPS on all invoke URLs.

---

## S3 and CloudFront

- The S3 bucket has **all public access blocked**. There is no public bucket policy.
- CloudFront accesses S3 via **Origin Access Control (OAC)** — a signed request mechanism that proves the request originates from the CloudFront distribution. The S3 bucket policy explicitly allows only the specific OAC.
- The frontend JavaScript bundle does not contain any secrets. `VITE_API_URL` is not sensitive — it's a public API Gateway invoke URL already exposed in browser network requests.

---

## DynamoDB Data Isolation

All items in every DynamoDB table use the signed-in user's Cognito `sub` as the `userId` partition key. Every read and write is a `Query` or key-based operation inside that partition, so one user cannot read or change another user's items, even by guessing a `transactionId` or `goalId`. The test suite (`tests/test_auth.py`) checks this isolation for every handler.

The weekly budget analyzer runs for one configured user (`ALERT_USER_ID`), because SES in sandbox mode can only email verified addresses.

---

## What Would Need to Change for Multi-User Production

| Concern | Current state | Production approach |
|---|---|---|
| Budget alerts | One configured user (`ALERT_USER_ID`), SES sandbox | SES production access; look up each user's email in Cognito |
| CORS | `Allow-Origin: *` | Restrict to specific frontend domain |
| SES Resource | `*` | Restrict to verified identity ARNs |
| IAM Role | Shared across all Lambdas | Separate role per function, minimum permissions |
| DynamoDB | On-demand | Evaluate provisioned capacity for predictable workloads |
| API rate limiting | None | API Gateway usage plans + throttling |
| CI/CD credentials | OIDC role (no stored keys) | Same, plus separate roles per workflow |

---

## Dependency Security

The frontend has minimal dependencies: React 18, Vite 5, and `@vitejs/plugin-react`. No third-party UI libraries, charting libraries, or auth SDKs are used — this minimizes the npm supply chain attack surface.

The backend has zero third-party Python dependencies beyond `boto3` (AWS SDK, pre-installed in Lambda runtime) and the Python standard library.
