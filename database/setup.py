import argparse

from botocore.exceptions import BotoCoreError, ClientError

from backend.config import get_settings
from database.store import Store, dynamodb_client


def create_table(
    client, table: str, enable_ttl: bool = True, local: bool = False,
    keys: tuple[str, ...] = ("pk", "sk"),
) -> None:
    try:
        client.create_table(
            TableName=table,
            AttributeDefinitions=[{"AttributeName": name, "AttributeType": "S"} for name in keys],
            KeySchema=[{"AttributeName": name, "KeyType": kind} for name, kind in zip(keys, ("HASH", "RANGE"))],
            BillingMode="PAY_PER_REQUEST",
        )
    except client.exceptions.ResourceInUseException:
        pass
    waiter_options = {"WaiterConfig": {"Delay": 1, "MaxAttempts": 12}} if local else {}
    client.get_waiter("table_exists").wait(TableName=table, **waiter_options)

    if enable_ttl:
        ttl = client.describe_time_to_live(TableName=table)["TimeToLiveDescription"]
        if ttl.get("TimeToLiveStatus") == "DISABLED":
            client.update_time_to_live(
                TableName=table, TimeToLiveSpecification={"Enabled": True, "AttributeName": "expiresAt"},
            )
        elif ttl.get("AttributeName") != "expiresAt":
            raise RuntimeError("The existing table uses a different TTL attribute.")


def create_tables(store: Store, local: bool) -> None:
    create_table(store.client, store.table, enable_ttl=not local, local=local)
    create_table(store.client, store.collections_table, enable_ttl=False, local=local, keys=("collection_id",))
    create_table(store.client, store.inventory_table, enable_ttl=False, local=local, keys=("collection_id", "supply"))
    create_table(store.client, store.deliveries_table, enable_ttl=False, local=local, keys=("request_id",))

if __name__ == "__main__":
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Create the myapp DynamoDB tables.")
    parser.add_argument("--cloud", action="store_true", help="Explicitly allow provisioning an AWS table.")
    parser.add_argument("--no-demo", action="store_true", help="Skip the demo accounts when using DynamoDB Local.")
    args = parser.parse_args()
    if not settings.dynamodb_endpoint and not args.cloud:
        parser.error("Configure DynamoDB Local or explicitly pass --cloud to create an AWS table.")
    local = bool(settings.dynamodb_endpoint)
    print(f"Connecting to {'DynamoDB Local' if local else 'AWS DynamoDB'} for table {settings.table}…", flush=True)
    try:
        store = Store(dynamodb_client(settings), settings.table)
        create_tables(store, local)
        if settings.local_demo_allowed and not args.no_demo:
            from database.demo import seed_demo

            if seed_demo(store):
                print("Created local demo accounts and sample store inventory.")
    except RuntimeError as failure:
        parser.exit(1, str(failure) + "\n")
    except (BotoCoreError, ClientError) as failure:
        if not local:
            raise
        parser.exit(1, f"DynamoDB Local setup failed ({type(failure).__name__}). Check port 8000 and the logs with docker compose -f database/compose.yaml logs dynamodb.\n")
    print(f"DynamoDB tables ready: {store.table}, {store.collections_table}, {store.inventory_table}, {store.deliveries_table}")
