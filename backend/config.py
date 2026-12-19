from dataclasses import dataclass
from functools import lru_cache
import os
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


@dataclass(frozen=True)
class Settings:
    region: str
    table: str
    dynamodb_endpoint: str | None
    origins: tuple[str, ...]
    cloud_demo_enabled: bool = False
    sqs_queue_url: str | None = None

    @property
    def local_demo_allowed(self) -> bool:
        return self.dynamodb_endpoint is not None and all(urlsplit(origin).hostname in LOCAL_HOSTS for origin in self.origins)

    @property
    def secure_cookie(self) -> bool:
        return any(urlsplit(origin).scheme == "https" for origin in self.origins)


@lru_cache
def get_settings() -> Settings:
    load_dotenv(Path(__file__).with_name(".env"))
    origins = tuple(
        origin.strip().rstrip("/")
        for origin in os.getenv("FRONTEND_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
        if origin.strip()
    )
    if not origins:
        raise ValueError("Set at least one explicit frontend origin.")
    for origin in origins:
        url = urlsplit(origin)
        if (not url.hostname or url.path or url.query or url.fragment or url.username or url.password
                or not (url.scheme == "https" or url.scheme == "http" and url.hostname in LOCAL_HOSTS)):
            raise ValueError("FRONTEND_ORIGINS must contain HTTPS origins or local HTTP origins.")
    endpoint = os.getenv("DYNAMODB_ENDPOINT_URL") or None
    if endpoint:
        url = urlsplit(endpoint)
        if (url.hostname not in LOCAL_HOSTS or url.scheme not in {"http", "https"}
                or url.path not in {"", "/"} or url.query or url.fragment or url.username or url.password):
            raise ValueError("DYNAMODB_ENDPOINT_URL is only for a local DynamoDB instance.")
    region = os.getenv("AWS_REGION", "us-east-1")
    queue_url = os.getenv("SQS_QUEUE_URL", "").strip() or None
    if queue_url:
        url = urlsplit(queue_url)
        if (url.scheme != "https" or url.netloc != f"sqs.{region}.amazonaws.com" or url.query or url.fragment
                or len(url.path.strip("/").split("/")) != 2):
            raise ValueError("SQS_QUEUE_URL must be the AWS SQS queue URL in AWS_REGION.")
    return Settings(
        region=region,
        table=os.getenv("DYNAMODB_TABLE", "winter-hacks"),
        dynamodb_endpoint=endpoint,
        origins=origins,
        cloud_demo_enabled=os.getenv("ENABLE_LOCAL_CLOUD_DEMO", "false").strip().lower() == "true",
        sqs_queue_url=queue_url,
    )
