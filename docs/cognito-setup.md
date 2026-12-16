# Cognito Sign-in Setup Guide

Adds user accounts to the Finance Tracker. Until now every request used the hard-coded user `user#001`, so anyone with the link could read and change the same data. After this guide:

- visitors sign up and sign in through the **Amazon Cognito Hosted UI** (OAuth 2.0 Authorization Code flow with PKCE, the same setup as the Serverless Task App)
- **API Gateway** checks every request's token with a Cognito authorizer before Lambda runs
- each Lambda function uses the verified user ID (`sub`) as the DynamoDB partition key, so every user sees only their own data

**Estimated time**: 30–45 minutes
**Cost**: Cognito's free tier covers 10,000 monthly active users

---

## Order of steps

The code change is in the `feature/cognito-and-oidc` pull request. **Merging it deploys the new frontend and backend**, so the steps are split around the merge:

| | Step | Effect on the live app |
|---|------|------------------------|
| Before merging | 1–5: user pool, app client, GitHub secrets, authorizer, [OIDC setup](github-oidc-setup.md) | none |
| Merge | 6: merge the pull request | app shows the sign-in screen; API calls fail until step 7 |
| Right after merging | 7–9: protect the API methods, CORS for errors, deploy the API | app works with sign-in |
| Afterwards | 10–11: budget alerts for your account, testing | |

The backend refuses every request that has no verified user. If a step is missed, the app **fails closed** (nothing works) rather than open (data visible).

---

## Step 1 — Create the user pool and app client

1. Go to **Cognito → User pools → Create user pool**
2. **Define your application**:
   - **Application type**: Single-page application (SPA)
   - **Name your application**: `finance-tracker-web`
3. **Configure options**:
   - **Options for sign-in identifiers**: Email
   - **Self-registration**: Enable (so recruiters and visitors can create an account and try the app)
   - **Required attributes for sign-up**: email
4. **Add a return URL**: `https://d26zhhheo6j6pg.cloudfront.net`
5. Click **Create user directory**

A single-page application client is created **without a client secret**. That is required: a secret can't be kept secret in browser code, and PKCE replaces it.

### 1a. Check the app client's login settings

1. Open the new user pool → **App integration → App clients** → `finance-tracker-web` → **Login pages** → **Edit**
2. **Allowed callback URLs**:
   - `https://d26zhhheo6j6pg.cloudfront.net`
   - `http://localhost:5173` (for local development)
3. **Allowed sign-out URLs**: the same two URLs
4. **OAuth 2.0 grant types**: Authorization code grant
5. **OpenID Connect scopes**: `openid`, `email`
6. Click **Save changes**

The URLs must match exactly what the app sends, without a trailing slash.

### 1b. Note the values you need next

| Value | Where to find it | Example |
|-------|------------------|---------|
| User pool ID | User pool overview | `eu-central-1_AbC123xyz` |
| Client ID | App clients → `finance-tracker-web` | `4h57k1example2m8p0q` |
| Cognito domain | **Branding → Domain** | `https://eu-central-1abc123.auth.eu-central-1.amazoncognito.com` |

---

## Step 2 — Add the Cognito settings to GitHub

The frontend reads them at build time. Go to **GitHub → Settings → Secrets and variables → Actions → New repository secret** and add:

| Secret | Value |
|--------|-------|
| `VITE_COGNITO_DOMAIN` | The Cognito domain, including `https://` |
| `VITE_COGNITO_CLIENT_ID` | The client ID |
| `VITE_COGNITO_REDIRECT_URI` | `https://d26zhhheo6j6pg.cloudfront.net` |
| `VITE_COGNITO_LOGOUT_URI` | `https://d26zhhheo6j6pg.cloudfront.net` |

None of these are secrets in the security sense (they end up in the browser bundle); storing them as secrets just keeps all deployment settings in one place.

---

## Step 3 — Create the API Gateway authorizer

Creating it changes nothing yet; it only takes effect once attached to methods in Step 7.

1. Go to **API Gateway → APIs → `finance-tracker-api` → Authorizers → Create authorizer**
2. **Authorizer name**: `cognito-finance`
3. **Authorizer type**: Cognito
4. **Cognito user pool**: the pool from Step 1 (region `eu-central-1`)
5. **Token source**: `Authorization`
6. Click **Create authorizer**

---

## Step 4 — Set up OIDC for the deployments

Follow [github-oidc-setup.md](github-oidc-setup.md) Steps 1–3. The merged workflows sign in to AWS through OIDC and fail without the role.

---

## Step 5 — Check the pull request

On GitHub, open the `feature/cognito-and-oidc` pull request and confirm both **PR Checks** jobs (backend tests and frontend build) are green. They build and test only; nothing is deployed before the merge.

---

## Step 6 — Merge

Merge the pull request. Open the **Actions** tab and wait until **Deploy Backend Lambdas** (it runs the tests first) and **Deploy Frontend** are both green, about 2–3 minutes. Continue straight away with Step 7.

---

## Step 7 — Protect the API methods

For each method below: **API Gateway → `finance-tracker-api` → Resources** → select the method → **Method request** → **Edit** → **Authorization**: `cognito-finance` → **Save**.

| Resource | Methods |
|----------|---------|
| `/expenses` | GET, POST |
| `/income` | GET, POST |
| `/savings` | GET, POST |
| `/budget` | GET, POST |
| `/summary` | GET |

**Leave every `OPTIONS` method on `NONE`.** Browsers send the CORS preflight request without the token; protecting it breaks every call.

---

## Step 8 — Add CORS headers to error responses

When the authorizer rejects a request (missing or expired token), API Gateway answers itself with a 401, and by default without CORS headers. The browser then hides the response, so the app sees a "network error" instead of "session expired" and can't send the user back to the sign-in screen.

1. **API Gateway → `finance-tracker-api` → Gateway responses**
2. Select **Default 4XX** → **Edit** → **Add response header**:
   - `Access-Control-Allow-Origin` = `'*'`
   - `Access-Control-Allow-Headers` = `'Content-Type,Authorization'`
3. **Save**, then repeat for **Default 5XX**

(The single quotes are part of the value. API Gateway expects static header values in quotes.)

---

## Step 9 — Deploy the API

API Gateway changes only go live after a deployment:

1. **Resources** → **Deploy API**
2. **Stage**: `prod` → **Deploy**

The app now works with sign-in. Open it, click **Sign in / Sign up**, create your account (Cognito emails you a verification code) and add a test expense.

---

## Step 10 — Budget alert emails for your account

The weekly analyzer emails budget alerts through SES to `SES_RECIPIENT_EMAIL`. While SES is in sandbox mode it can only send to verified addresses, so alerts are limited to one account: yours.

1. **Cognito → User pools →** your pool **→ Users** → open your user → copy the **User ID (Sub)**
2. **Lambda → `finance-tracker-weekly-analyzer` → Configuration → Environment variables → Edit → Add environment variable**:
   - **Key**: `ALERT_USER_ID`
   - **Value**: your Sub
3. **Save**

Without this variable the analyzer skips the run and logs `ALERT_USER_ID not configured`. To email every user their own alerts, SES would need production access and the analyzer would look up each user's email in Cognito: a possible future improvement.

---

## Step 11 — Test it

| Check | Expected result |
|-------|-----------------|
| Open the app in a private browser window | Sign-in screen, no data |
| Sign up and sign in | Dashboard loads |
| Add an expense, reload the page | The expense is still there, still signed in |
| Sign up a second test account in another private window | Its dashboard is empty; it can't see the first account's data |
| **Sign out** | Back to the sign-in screen |
| `curl https://<api-id>.execute-api.eu-central-1.amazonaws.com/prod/expenses` | `401` with `{"message":"Unauthorized"}` |

### Old data

Items saved before this change belong to `user#001`, which no Cognito account maps to, so they no longer appear. They are test data, so you can delete them in **DynamoDB → Explore items** (filter `userId = user#001`) or leave them.

---

## Troubleshooting

| Symptom | Cause and fix |
|---------|---------------|
| Cognito shows `redirect_mismatch` | The app's URL isn't in the app client's allowed callback URLs (Step 1a), or `VITE_COGNITO_REDIRECT_URI` differs (for example a trailing slash). |
| `invalid_client` after signing in | The app client has a client secret. Create a new app client of type SPA (no secret) and update `VITE_COGNITO_CLIENT_ID`. |
| "Network error" right after signing in | Step 8 (CORS on gateway responses) or Step 9 (deploy) is missing. |
| Signed in, but every request returns 401 | The authorizer points at a different user pool, its token source isn't `Authorization`, or the API wasn't redeployed after Step 7. |
| Sign-in button is disabled | The frontend was built without the `VITE_COGNITO_*` secrets (Step 2). Re-run the **Deploy Frontend** workflow after adding them. |
| No budget alert emails | `ALERT_USER_ID` isn't set (Step 10), or the recipient address isn't verified in SES. |

## Moving to the custom domain later

When the app moves to `https://finance.theosofroni.com` (see the resume repository's custom domain guide), add that URL to the app client's callback and sign-out URLs **first**, then update `VITE_COGNITO_REDIRECT_URI` and `VITE_COGNITO_LOGOUT_URI`.
