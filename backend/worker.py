import logging
import signal
from threading import Event, Thread

from botocore.exceptions import BotoCoreError, ClientError

from backend.config import get_settings
from backend.matching import match_request
from backend.request_queue import RequestJob, sqs_client
from backend.road_distance import RoadDistances
from database.store import store_for

logger = logging.getLogger(__name__)
VISIBILITY_SECONDS = 120


def extend_visibility(sqs, queue_url: str, receipt: str, stop: Event) -> None:
    while not stop.wait(VISIBILITY_SECONDS / 2):
        try:
            sqs.change_message_visibility(QueueUrl=queue_url, ReceiptHandle=receipt, VisibilityTimeout=VISIBILITY_SECONDS)
        except (BotoCoreError, ClientError) as failure:
            logger.warning("Could not extend shelter-job visibility (%s).", type(failure).__name__)


def process_message(store, sqs, queue_url: str, message: dict, measure_distance) -> None:
    job = RequestJob.model_validate_json(message["Body"])
    receipt = message["ReceiptHandle"]
    stop = Event()
    heartbeat = Thread(target=extend_visibility, args=(sqs, queue_url, receipt, stop), daemon=True)
    heartbeat.start()
    try:
        match_request(store, job, measure_distance)
    finally:
        stop.set()
        heartbeat.join()
    sqs.delete_message(QueueUrl=queue_url, ReceiptHandle=receipt)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    settings = get_settings()
    queue_url = settings.sqs_queue_url
    if not queue_url:
        raise SystemExit("Set SQS_QUEUE_URL to the AWS shelter request queue.")

    stop = Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    sqs = sqs_client(settings)
    store = store_for(settings)
    logger.info("Shelter request worker started.")

    while not stop.is_set():
        try:
            messages = sqs.receive_message(
                QueueUrl=queue_url, MaxNumberOfMessages=1, WaitTimeSeconds=20, VisibilityTimeout=VISIBILITY_SECONDS,
            ).get("Messages", [])
        except (BotoCoreError, ClientError) as failure:
            logger.warning("Could not poll the shelter queue (%s).", type(failure).__name__)
            stop.wait(3)
            continue

        for message in messages:
            try:
                process_message(store, sqs, queue_url, message, RoadDistances(settings.region).measure)
            except Exception as failure:
                reason = failure.response["Error"]["Code"] if isinstance(failure, ClientError) else type(failure).__name__
                logger.error("Shelter message %s was left for retry (%s).", message.get("MessageId"), reason)


if __name__ == "__main__":
    main()
