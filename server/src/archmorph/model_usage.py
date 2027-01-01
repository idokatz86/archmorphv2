import atexit
import json
import os
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from email.utils import formatdate
from functools import cache
from http.client import HTTPSConnection
from math import ceil

from azure.identity import ManagedIdentityCredential


class LimitReached(Exception):
    def __init__(self, retry_after: int) -> None:
        self.retry_after = retry_after


class UsageUnavailable(Exception):
    pass


@cache
def _credential() -> ManagedIdentityCredential:
    credential = ManagedIdentityCredential(client_id=os.environ.get("AZURE_CLIENT_ID"))
    atexit.register(credential.close)
    return credential


@dataclass(frozen=True)
class Usage:
    calls: int
    tokens: int


@dataclass(frozen=True)
class DailyUsage:
    host: str
    prefix: str
    limit: int

    @classmethod
    def configured(cls) -> DailyUsage | None:
        address = os.environ.get("ARCHMORPH_USAGE_BLOB")
        daily_tokens = os.environ.get("ARCHMORPH_DAILY_TOKENS")
        if address is None and daily_tokens is None:
            return None
        match = re.fullmatch(
            r"https://([a-z0-9]{3,24}\.blob\.core\.windows\.net)"
            r"(/[a-z0-9-]{3,63}/[a-zA-Z0-9_-]+)",
            (address or "").strip(),
        )
        try:
            limit = int(daily_tokens or "")
        except ValueError:
            raise UsageUnavailable from None
        if not match or limit <= 0:
            raise UsageUnavailable
        return cls(match[1], match[2], limit)

    def _request(
        self, method: str, day: date, headers: dict[str, str], body: bytes | None = None
    ) -> tuple[int, str | None, str | None, bytes]:
        connection = HTTPSConnection(self.host, timeout=5)
        try:
            token = _credential().get_token("https://storage.azure.com/.default").token
            connection.request(
                method,
                f"{self.prefix}-{day.isoformat()}.json",
                body=body,
                headers={
                    "Authorization": "Bearer " + token,
                    "x-ms-date": formatdate(usegmt=True),
                    "x-ms-version": "2023-11-03",
                    **headers,
                },
            )
            response = connection.getresponse()
            return (
                response.status,
                response.getheader("ETag"),
                response.getheader("x-ms-error-code"),
                response.read(1025),
            )
        except Exception:
            raise UsageUnavailable from None
        finally:
            connection.close()

    def _load(self, day: date) -> tuple[Usage, str | None]:
        status, etag, error, body = self._request("GET", day, {})
        if status == 404 and error == "BlobNotFound":
            return Usage(0, 0), None
        if status != 200 or not etag or len(body) > 1024:
            raise UsageUnavailable
        try:
            data = json.loads(body)
            calls, tokens = data["calls"], data["tokens"]
        except ValueError, KeyError, TypeError:
            raise UsageUnavailable from None
        if type(calls) is not int or type(tokens) is not int or min(calls, tokens) < 0:
            raise UsageUnavailable
        return Usage(calls, tokens), etag

    def _save(self, day: date, usage: Usage, etag: str | None) -> bool:
        condition = {"If-Match": etag} if etag else {"If-None-Match": "*"}
        status, _, error, _ = self._request(
            "PUT",
            day,
            {"x-ms-blob-type": "BlockBlob", "Content-Type": "application/json", **condition},
            json.dumps({"calls": usage.calls, "tokens": usage.tokens}).encode(),
        )
        if status == 412 or (status == 409 and error == "BlobAlreadyExists"):
            return False
        if status != 201:
            raise UsageUnavailable
        return True

    def reserve(self, tokens: int) -> tuple[date, Usage]:
        for _ in range(8):
            day = datetime.now(UTC).date()
            previous, etag = self._load(day)
            now = datetime.now(UTC)
            if now.date() != day:
                continue
            usage = Usage(previous.calls + 1, previous.tokens + tokens)
            if usage.tokens > self.limit:
                midnight = datetime.combine(day + timedelta(days=1), time(), UTC)
                raise LimitReached(ceil((midnight - now).total_seconds()))
            if self._save(day, usage, etag):
                if datetime.now(UTC).date() == day:
                    return day, usage
                self.reconcile(day, tokens, 0, sent=False)
        raise UsageUnavailable

    def reconcile(self, day: date, reserved: int, actual: int, *, sent: bool = True) -> Usage:
        for _ in range(8):
            previous, etag = self._load(day)
            # A missing or reset ledger cannot safely be credited.
            if etag is None or previous.tokens < reserved or not previous.calls:
                raise UsageUnavailable
            usage = Usage(previous.calls - (not sent), previous.tokens - reserved + actual)
            if self._save(day, usage, etag):
                return usage
        raise UsageUnavailable
