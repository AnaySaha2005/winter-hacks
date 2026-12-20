from collections.abc import Iterator
from functools import lru_cache
from typing import Any

import boto3
from boto3.dynamodb.types import TypeDeserializer, TypeSerializer
from botocore.config import Config
from botocore.exceptions import ClientError

from backend.config import Settings, get_settings

DynamoItem = dict[str, Any]
serializer = TypeSerializer()
deserializer = TypeDeserializer()


def encode(values: DynamoItem) -> DynamoItem:
    return {key: serializer.serialize(value) for key, value in values.items()}


def decode(values: DynamoItem) -> DynamoItem:
    return {key: deserializer.deserialize(value) for key, value in values.items()}


def account_key(email: str) -> str:
    return "USER#" + email


def dynamodb_client(settings: Settings):
    options = {"region_name": settings.region}
    if settings.dynamodb_endpoint:
        options.update(
            endpoint_url=settings.dynamodb_endpoint,
            aws_access_key_id="local",
            aws_secret_access_key="local",
            config=Config(connect_timeout=2, read_timeout=4, retries={"mode": "standard", "total_max_attempts": 3}),
        )
    return boto3.client("dynamodb", **options)


class Store:
    def __init__(self, client, table: str):
        self.client = client
        self.table = table
        self.collections_table = table + "-collection-stores"
        self.inventory_table = table + "-inventory"
        self.deliveries_table = table + "-deliveries"

    def key(self, pk: str, sk: str) -> DynamoItem:
        return encode({"pk": pk, "sk": sk})

    def get(self, pk: str, sk: str) -> DynamoItem | None:
        item = self.client.get_item(TableName=self.table, Key=self.key(pk, sk), ConsistentRead=True).get("Item")
        return decode(item) if item else None

    def create(self, item: DynamoItem) -> bool:
        try:
            self.client.put_item(
                TableName=self.table, Item=encode(item),
                ConditionExpression="attribute_not_exists(pk)",
            )
            return True
        except self.client.exceptions.ConditionalCheckFailedException:
            return False

    def update(self, pk: str, sk: str, changes: DynamoItem) -> DynamoItem:
        names = {"#field" + str(index): name for index, name in enumerate(changes)}
        values = {":value" + str(index): value for index, value in enumerate(changes.values())}
        result = self.client.update_item(
            TableName=self.table, Key=self.key(pk, sk),
            UpdateExpression="SET " + ", ".join(f"{name} = {value}" for name, value in zip(names, values)),
            ExpressionAttributeNames=names, ExpressionAttributeValues=encode(values),
            ConditionExpression="attribute_exists(pk)", ReturnValues="ALL_NEW",
        )
        return decode(result["Attributes"])

    def delete(self, pk: str, sk: str) -> None:
        self.client.delete_item(TableName=self.table, Key=self.key(pk, sk))

    def remove_request(self, pk: str, sk: str, expected_status: str) -> bool:
        try:
            self.client.delete_item(
                TableName=self.table, Key=self.key(pk, sk),
                ConditionExpression="#status = :expected",
                ExpressionAttributeNames={"#status": "status"},
                ExpressionAttributeValues=encode({":expected": expected_status}),
            )
            return True
        except self.client.exceptions.ConditionalCheckFailedException:
            return False

    def query(self, pk: str, prefix: str) -> Iterator[DynamoItem]:
        params = {
            "TableName": self.table, "ConsistentRead": True,
            "KeyConditionExpression": "pk = :pk AND begins_with(sk, :prefix)",
            "ExpressionAttributeValues": encode({":pk": pk, ":prefix": prefix}),
        }
        while True:
            page = self.client.query(**params)
            yield from (decode(item) for item in page["Items"])
            if "LastEvaluatedKey" not in page:
                return
            params["ExclusiveStartKey"] = page["LastEvaluatedKey"]

    def count_attempt(self, pk: str, window: str, expiry: int, limit: int) -> bool:
        try:
            self.client.update_item(
                TableName=self.table, Key=self.key(pk, window),
                UpdateExpression="SET expiresAt = :expiry ADD attempts :one",
                ConditionExpression="attribute_not_exists(attempts) OR attempts < :limit",
                ExpressionAttributeValues=encode({":expiry": expiry, ":one": 1, ":limit": limit}),
            )
            return True
        except self.client.exceptions.ConditionalCheckFailedException:
            return False

    def transaction(self, *operations: DynamoItem) -> bool:
        transaction = [
            {operation: {"TableName": self.table, **values}}
            for entry in operations
            for operation, values in entry.items()
        ]
        try:
            self.client.transact_write_items(TransactItems=transaction)
            return True
        except ClientError as failure:
            if failure.response["Error"]["Code"] != "TransactionCanceledException":
                raise
            reasons = failure.response.get("CancellationReasons", [])
            if not reasons or any(reason.get("Code") not in {None, "None", "ConditionalCheckFailed", "TransactionConflict"} for reason in reasons):
                raise
            return False


@lru_cache
def store_for(settings: Settings) -> Store:
    return Store(dynamodb_client(settings), settings.table)

def get_store() -> Store:
    return store_for(get_settings())
