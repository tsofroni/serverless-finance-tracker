# GitHub Actions → AWS with OIDC (no stored access keys)

The deployment workflows used to sign in to AWS with the long-lived access key of an IAM user (`AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` in GitHub Secrets). Anyone who obtains those keys can use them until someone notices and deletes them.

With **OpenID Connect (OIDC)**, GitHub proves to AWS *which repository and branch* a workflow runs from, and AWS hands back temporary credentials for one IAM role. They expire after an hour, and there is nothing long-lived to leak. The resume site and the task app already deploy this way.

**Estimated time**: 15 minutes
**Do this before merging** the `feature/cognito-and-oidc` pull request; after the merge the workflows expect the role to exist.

---

## Step 1 — Check for the GitHub identity provider

An AWS account needs the GitHub OIDC provider only once. If your other projects deploy from the same account, it already exists.

1. Go to **IAM → Identity providers**
2. If `token.actions.githubusercontent.com` is listed, skip to Step 2
3. Otherwise click **Add provider**:
   - **Provider type**: OpenID Connect
   - **Provider URL**: `https://token.actions.githubusercontent.com`
   - **Audience**: `sts.amazonaws.com`
   - Click **Add provider**

---

## Step 2 — Create the deploy role

1. Go to **IAM → Roles → Create role**
2. **Trusted entity type**: Web identity
3. **Identity provider**: `token.actions.githubusercontent.com`
4. **Audience**: `sts.amazonaws.com`
5. **GitHub organization**: `tsofroni`
6. **GitHub repository**: `serverless-finance-tracker`
7. **GitHub branch**: `main`
8. Click **Next**, skip the managed policies (click **Next** again)
9. **Role name**: `github-actions-finance-tracker-deploy`
10. Click **Create role**

The trust policy AWS generates should look like this. The `sub` condition is what limits the role to workflows on `main` of this one repository:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {
        "Federated": "arn:aws:iam::YOUR-ACCOUNT-ID:oidc-provider/token.actions.githubusercontent.com"
      },
      "Action": "sts:AssumeRoleWithWebIdentity",
      "Condition": {
        "StringEquals": {
          "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
          "token.actions.githubusercontent.com:sub": "repo:tsofroni/serverless-finance-tracker:ref:refs/heads/main"
        }
      }
    }
  ]
}
```

### 2a. Give the role exactly what the workflows need

1. Open the new role → **Permissions** → **Add permissions → Create inline policy** → **JSON**
2. Paste the policy below and replace the placeholders. These are the same permissions the old IAM user had: upload the frontend, invalidate the CDN, update the seven Lambda functions.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "S3Frontend",
      "Effect": "Allow",
      "Action": ["s3:PutObject", "s3:GetObject", "s3:DeleteObject", "s3:ListBucket"],
      "Resource": [
        "arn:aws:s3:::YOUR-BUCKET-NAME",
        "arn:aws:s3:::YOUR-BUCKET-NAME/*"
      ]
    },
    {
      "Sid": "CloudFrontInvalidation",
      "Effect": "Allow",
      "Action": "cloudfront:CreateInvalidation",
      "Resource": "arn:aws:cloudfront::YOUR-ACCOUNT-ID:distribution/YOUR-DISTRIBUTION-ID"
    },
    {
      "Sid": "LambdaDeploy",
      "Effect": "Allow",
      "Action": "lambda:UpdateFunctionCode",
      "Resource": "arn:aws:lambda:eu-central-1:YOUR-ACCOUNT-ID:function:finance-tracker-*"
    }
  ]
}
```

3. **Policy name**: `finance-tracker-deploy` → **Create policy**
4. Copy the role's **ARN** from the summary at the top (`arn:aws:iam::<account-id>:role/github-actions-finance-tracker-deploy`)

---

## Step 3 — Add the role to GitHub

1. Go to the repository on GitHub → **Settings → Secrets and variables → Actions**
2. Click **New repository secret**
   - **Name**: `AWS_ROLE_ARN`
   - **Secret**: the role ARN from Step 2a
3. Keep `AWS_REGION`, `S3_BUCKET_NAME`, `CLOUDFRONT_DISTRIBUTION_ID` and `VITE_API_URL` as they are

---

## Step 4 — After the first successful deployment: remove the old keys

Once the merged pull request has deployed successfully (both workflows green in the **Actions** tab):

1. **GitHub** → Settings → Secrets and variables → Actions → delete `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`
2. **AWS** → IAM → Users → `github-actions-finance-tracker` → **Security credentials**
   - Under **Access keys**: **Actions → Deactivate**, then **Delete**
3. If nothing else uses that IAM user, delete it (**IAM → Users → select → Delete**)

Until the old key is deleted it remains a working credential, even though no workflow uses it.

---

## Troubleshooting

| Error in the workflow log | Cause and fix |
|---------------------------|---------------|
| `Could not load credentials from any providers` / `Credentials could not be loaded` | The workflow lacks `permissions: id-token: write` (already set in this repo), or the `AWS_ROLE_ARN` secret is missing or misspelled. |
| `Not authorized to perform sts:AssumeRoleWithWebIdentity` | The trust policy doesn't match: check the `sub` condition (owner, repository name and `refs/heads/main`) and that the provider's audience is `sts.amazonaws.com`. Workflows started from other branches are rejected on purpose. |
| `AccessDenied` on `s3:PutObject`, `cloudfront:CreateInvalidation` or `lambda:UpdateFunctionCode` | The inline policy's placeholders don't match the real bucket, distribution ID, region or function names. |
