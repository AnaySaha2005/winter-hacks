import argparse

from backend.config import get_settings
from database.store import dynamodb_client


def create_table(client, table: str, enable_ttl: bool = True) -> None:
    try:
        client.create_table(
            TableName=table,
            AttributeDefinitions=[
                {"AttributeName": "pk", "AttributeType": "S"},
                {"AttributeName": "sk", "AttributeType": "S"},
            ],
            KeySchema=[
                {"AttributeName": "pk", "KeyType": "HASH"},
                {"AttributeName": "sk", "KeyType": "RANGE"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )
    except client.exceptions.ResourceInUseException:
        pass
    client.get_waiter("table_exists").wait(TableName=table)

    if enable_ttl:
        ttl = client.describe_time_to_live(TableName=table)["TimeToLiveDescription"]
        if ttl.get("TimeToLiveStatus") == "DISABLED":
            client.update_time_to_live(
                TableName=table, TimeToLiveSpecification={"Enabled": True, "AttributeName": "expiresAt"},
            )
        elif ttl.get("AttributeName") != "expiresAt":
            raise RuntimeError("The existing table uses a different TTL attribute.")


if __name__ == "__main__":
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Create the myapp DynamoDB table.")
    parser.add_argument("--cloud", action="store_true", help="Explicitly allow provisioning an AWS table.")
    args = parser.parse_args()
    if not settings.dynamodb_endpoint and not args.cloud:
        parser.error("Configure DynamoDB Local or explicitly pass --cloud to create an AWS table.")
    create_table(dynamodb_client(settings), settings.table, enable_ttl=not settings.dynamodb_endpoint)
    print(f"DynamoDB table ready: {settings.table}")
