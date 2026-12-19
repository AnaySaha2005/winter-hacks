import asyncio
from itertools import islice
import logging
from typing import Annotated

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from pydantic import Field, StringConstraints

from backend.config import Settings
from backend.models import Identifier, Input
from database.collections import new_item
from database.store import DynamoItem, Store, encode

OUTBOX = "OUTBOX#SHELTER_REQUESTS"
RETRY_COOLDOWN_NS = 180 * 1_000_000_000
logger = logging.getLogger(__name__)


class RequestJob(Input):
    requestId: Identifier
    attempt: Annotated[int, Field(strict=True, ge=0)] = 0
    shelterKey: Annotated[str, StringConstraints(pattern=r"^USER#[^\s]+$", max_length=325)]

    @property
    def request_key(self) -> str:
        return "REQUEST#" + self.requestId


def outbox_key(request_key: str, attempt: int) -> str:
    return f"{request_key}#{attempt}" if attempt else request_key


def outbox_record(request: DynamoItem, attempt: int) -> DynamoItem:
    return {
        "pk": OUTBOX, "sk": outbox_key(request["sk"], attempt),
        "request_id": request["id"], "shelter_key": request["pk"], "match_attempt": attempt,
    }


def enqueue_request(store: Store, request: DynamoItem) -> bool:
    return store.transaction(
        new_item(store.table, "pk", request),
        new_item(store.table, "pk", outbox_record(request, 0)),
    )


def attempt_guard(request: DynamoItem, values: DynamoItem) -> str:
    if "match_attempt" not in request:
        return "attribute_not_exists(match_attempt)"
    values[":attempt"] = request["match_attempt"]
    return "match_attempt = :attempt"


def retry_available_at(request: DynamoItem) -> int:
    return int(request.get("last_attempt_at", request["created"])) + RETRY_COOLDOWN_NS


def requeue_request(store: Store, request: DynamoItem, shelter: DynamoItem, now: int) -> bool:
    previous_attempt = int(request.get("match_attempt", 0))
    next_attempt = previous_attempt + 1
    cutoff = now - RETRY_COOLDOWN_NS
    values = {
        ":pending": "pending", ":queued": "queued", ":last": now, ":next": next_attempt,
        ":shelter": shelter, ":cutoff": cutoff,
    }
    attempt_condition = attempt_guard(request, values)
    return store.transaction(
        {"Update": {
            "Key": store.key(request["pk"], request["sk"]),
            "ConditionExpression": (
                f"#status = :pending AND {attempt_condition} AND "
                "(last_attempt_at <= :cutoff OR (attribute_not_exists(last_attempt_at) AND #created <= :cutoff))"
            ),
            "UpdateExpression": "SET match_state = :queued, last_attempt_at = :last, match_attempt = :next, #shelter = :shelter",
            "ExpressionAttributeNames": {"#status": "status", "#created": "created", "#shelter": "shelter"},
            "ExpressionAttributeValues": encode(values),
        }},
        {"Delete": {"Key": store.key(OUTBOX, outbox_key(request["sk"], previous_attempt))}},
        new_item(store.table, "pk", outbox_record(request, next_attempt)),
    )


def sqs_client(settings: Settings):
    return boto3.client(
        "sqs", region_name=settings.region,
        config=Config(connect_timeout=3, read_timeout=27, retries={"mode": "standard", "total_max_attempts": 2}),
    )


def publish_requests(store: Store, sqs, queue_url: str) -> None:
    for item in islice(store.query(OUTBOX, "REQUEST#"), 25):
        job = RequestJob(requestId=item["request_id"], shelterKey=item["shelter_key"], attempt=int(item.get("match_attempt", 0)))
        try:
            sqs.send_message(QueueUrl=queue_url, MessageBody=job.model_dump_json(exclude_defaults=True))
            store.delete(OUTBOX, item["sk"])
        except (BotoCoreError, ClientError) as failure:
            logger.warning("Could not publish shelter request %s (%s).", job.requestId, type(failure).__name__)


async def run_publisher(store: Store, sqs, queue_url: str, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            await asyncio.to_thread(publish_requests, store, sqs, queue_url)
        except (BotoCoreError, ClientError) as failure:
            logger.warning("Could not read the shelter request outbox (%s).", type(failure).__name__)
        try:
            await asyncio.wait_for(stop.wait(), timeout=2)
        except TimeoutError:
            pass
