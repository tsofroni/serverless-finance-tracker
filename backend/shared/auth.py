"""Identify the signed-in user from the request.

API Gateway's Cognito authorizer validates the JWT before the Lambda runs and
passes the token's claims in requestContext.authorizer.claims. The handlers
only read the already-verified claims; they never parse tokens themselves.
"""


def get_user_id(event):
    """Return the Cognito user ID (the `sub` claim), or None if absent.

    `sub` is a stable, unique ID per user, so it is used as the DynamoDB
    partition key: every query is scoped to the caller's own items.
    """
    request_context = event.get("requestContext") or {}
    authorizer = request_context.get("authorizer") or {}
    claims = authorizer.get("claims") or {}
    return claims.get("sub") or None
