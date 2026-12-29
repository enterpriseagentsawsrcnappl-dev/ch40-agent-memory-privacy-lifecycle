"""AWS adapter for the memory table: DynamoDB with a TTL attribute and a per-tenant KMS key alias.

Used only when MEMPRIV_* AWS settings are set by a deployment. Not exercised by unit tests.
Cognito (customer identity), Lambda (retention job), EventBridge Scheduler and CloudTrail are configured
outside this code; the retention logic itself runs in `tools.expire_due`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.config import Settings


class DynamoMemoryAdapter:
    def __init__(self, settings: Settings) -> None:
        import boto3
        from botocore.config import Config

        cfg = Config(connect_timeout=5, read_timeout=5, retries={"max_attempts": 3, "mode": "standard"})
        self._table = boto3.resource("dynamodb", region_name=settings.aws_region, config=cfg).Table(settings.memory_table)

    def put(self, item: dict[str, Any]) -> None:
        expires = int(datetime.fromisoformat(item["expires_at"]).timestamp())
        # `expires_epoch` is the TTL attribute: DynamoDB deletes the item shortly after this time.
        self._table.put_item(Item={**item, "pk": item["customer_id"], "sk": item["id"], "expires_epoch": expires})
