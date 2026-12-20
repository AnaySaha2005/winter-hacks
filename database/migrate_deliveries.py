"""Move existing DynamoDB deliveries and saved routes into the deliveries table."""

from database.deliveries import migrate_legacy_delivery
from database.store import Store, decode, encode, get_store


def migrate_deliveries(store: Store) -> int:
    moved = 0
    pages = store.client.get_paginator("scan").paginate(
        TableName=store.table, ConsistentRead=True,
        FilterExpression="begins_with(sk, :delivery) AND attribute_not_exists(request_id)",
        ExpressionAttributeValues=encode({":delivery": "DELIVERY#"}),
    )
    for page in pages:
        for row in page.get("Items", []):
            legacy = decode(row)
            if not migrate_legacy_delivery(store, legacy):
                current = store.get(legacy["pk"], legacy["sk"])
                if not current or ("request_id" not in current and not migrate_legacy_delivery(store, current)):
                    raise RuntimeError("A delivery changed during migration. Rerun to resume.")
            moved += 1
    return moved


if __name__ == "__main__":
    print(f"Migrated {migrate_deliveries(get_store())} existing deliveries.")
