#!/usr/bin/env python3
"""Update Cognito Identity Pool role policy for per-user S3 prefix access."""
import boto3
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import config

IDENTITY_POOL_ID = config.COGNITO_IDENTITY_POOL_ID
BUCKET_NAME = config.USER_UPLOADS_BUCKET
REGION = config.AWS_REGION
ACCOUNT_ID = config.AWS_ACCOUNT_ID


def get_authenticated_role_arn():
    """Get the authenticated role ARN from the Identity Pool."""
    client = boto3.client("cognito-identity", region_name=REGION)
    response = client.get_identity_pool_roles(IdentityPoolId=IDENTITY_POOL_ID)
    return response["Roles"]["authenticated"]


def get_appsync_api_arn():
    """Resolve the AppSync API ARN by name, returns "" if not found."""
    client = boto3.client("appsync", region_name=REGION)
    paginator = client.get_paginator("list_graphql_apis")
    for page in paginator.paginate():
        for api in page.get("graphqlApis", []):
            if "sketch-to-3d" in api.get("name", "").lower():
                return api["arn"]
    return ""


def update_role_policy(role_arn, appsync_api_arn):
    """Update the role's inline policy — S3 prefix + AppSync scoped.

    Replaces the prior S3UserPrefixAccess + AppSyncAuthAccess inline
    policies. AppSync access is scoped to the specific API ARN instead
    of the wildcard apis/* that setup_prerequisites.py seeds initially.
    """
    iam = boto3.client("iam")

    role_path_and_name = role_arn.split(":role/")[-1]
    role_name = role_path_and_name.split("/")[-1]

    print(f"Role ARN: {role_arn}")
    print(f"Role name: {role_name}")

    statements = [
        {
            "Sid": "AllowUserToReadWriteOwnPrefix",
            "Effect": "Allow",
            "Action": [
                "s3:GetObject",
                "s3:PutObject",
                "s3:DeleteObject",
            ],
            "Resource": [
                f"arn:aws:s3:::{BUCKET_NAME}/public/users/${{cognito-identity.amazonaws.com:sub}}/*"
            ],
        },
        {
            "Sid": "AllowListBucket",
            "Effect": "Allow",
            "Action": "s3:ListBucket",
            "Resource": f"arn:aws:s3:::{BUCKET_NAME}",
        },
    ]

    if appsync_api_arn:
        statements.append({
            "Sid": "AppSyncScopedToAPI",
            "Effect": "Allow",
            "Action": ["appsync:GraphQL"],
            "Resource": f"{appsync_api_arn}/*",
        })

    iam.put_role_policy(
        RoleName=role_name,
        PolicyName="S3UserPrefixAccess",
        PolicyDocument=json.dumps({"Version": "2012-10-17", "Statement": statements}),
    )

    # Remove the earlier, wildcard-scoped AppSync policy emitted by
    # setup_prerequisites.py — it's now subsumed by S3UserPrefixAccess above.
    try:
        iam.delete_role_policy(
            RoleName=role_name,
            PolicyName="Sketch3DAuthPolicy",
        )
        print("Removed prior wildcard AppSync policy (Sketch3DAuthPolicy)")
    except iam.exceptions.NoSuchEntityException:
        pass

    print(f"Updated policy for role: {role_name}")
    print(f"Users can now only access: s3://{BUCKET_NAME}/public/users/{{identityId}}/*")
    if appsync_api_arn:
        print(f"AppSync access scoped to: {appsync_api_arn}/*")
    else:
        print("WARNING: AppSync API not found — leaving AppSync scope untouched")

def main():
    print("Getting authenticated role from Identity Pool...")
    role_arn = get_authenticated_role_arn()
    print(f"Authenticated role: {role_arn}")

    print("Resolving AppSync API ARN...")
    appsync_api_arn = get_appsync_api_arn()
    print(f"AppSync API: {appsync_api_arn or '(not found)'}")

    print("\nUpdating role policy...")
    update_role_policy(role_arn, appsync_api_arn)

    print("\nDone!")

if __name__ == "__main__":
    main()
