import atexit
import json
import logging
import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

import openai
from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from openai import OpenAI
from openai.types.responses import ResponseInputContentParam

from archmorph.model_usage import DailyUsage, LimitReached, Usage, UsageUnavailable

logger = logging.getLogger("uvicorn.error.archmorph.models")
logging.getLogger("openai").setLevel(logging.WARNING)

LIMIT_MESSAGE = (
    "The AI limit for today is used up. It starts again at midnight UTC. "
    "Reading Terraform and all tests still work."
)
USAGE_UNAVAILABLE = "The AI limit could not be checked. Please try again."


@dataclass(frozen=True)
class ModelSettings:
    deployment: str
    reasoning_effort: Literal["low", "medium", "high"]
    max_output_tokens: int
    timeout: int = 60


ROLES = {
    "capture": ModelSettings("capture", "low", 16000),
    # The same deployment. A design needs more thought than reading what is there.
    "design": ModelSettings("capture", "medium", 32000, timeout=180),
}
_slots = threading.BoundedSemaphore(4)
_credential_lock = threading.Lock()
_token_provider: Callable[[], str] | None = None


class ModelError(Exception):
    def __init__(self, detail: str, *, retry_after: int | None = None, status: int = 503) -> None:
        self.detail = detail
        self.status = status
        self.retry_after = retry_after
        super().__init__(detail)


def token_provider() -> Callable[[], str]:
    global _token_provider
    with _credential_lock:
        if _token_provider is None:
            credential = DefaultAzureCredential()
            try:
                provider = get_bearer_token_provider(credential, "https://ai.azure.com/.default")
            except Exception:
                credential.close()
                raise
            atexit.register(credential.close)
            _token_provider = provider
        return _token_provider


def _reservation_tokens(
    settings: ModelSettings,
    instructions: str,
    content: list[ResponseInputContentParam],
    schema: dict[str, Any],
) -> int:
    # Budget one token per serialized byte plus framing room for structured output.
    # Image data URLs are decoded, not tokenized; allow up to 64k per image.
    text = [part for part in content if part["type"] != "input_image"]
    return (
        len(json.dumps([instructions, text, schema]).encode())
        + 4096
        + 64000 * (len(content) - len(text))
        + settings.max_output_tokens
    )


def _settled(
    budget: DailyUsage, day: date, reserved: int, actual: int, *, sent: bool = True
) -> Usage | None:
    """Replace a reservation by the real use. When that fails, the reservation stays, which
    counts too much and never too little, so an answer that was paid for is not lost."""
    try:
        if actual < 0:
            raise UsageUnavailable
        return budget.reconcile(day, reserved, actual, sent=sent)
    except UsageUnavailable:
        logger.warning("model usage not corrected: day=%s reserved=%d", day, reserved)
        return None


def read(
    role: str, instructions: str, content: list[ResponseInputContentParam], schema: dict[str, Any]
) -> str:
    endpoint = os.environ.get("ARCHMORPH_MODEL_ENDPOINT", "").strip()
    if not endpoint:
        raise ModelError("Reading diagrams and descriptions is not set up on this server.")
    if not _slots.acquire(blocking=False):
        raise ModelError("The reading service is busy. Please try again.", retry_after=5)

    start = time.monotonic()
    result = "error"
    input_tokens = output_tokens = 0
    day: date | None = None
    daily: Usage | None = None
    budget: DailyUsage | None = None
    reserved = 0
    try:
        settings = ROLES[role]
        budget = DailyUsage.configured()
        provider = token_provider()
        with OpenAI(
            base_url=endpoint,
            api_key=provider() if budget is not None else provider,
            timeout=settings.timeout,
            max_retries=0 if budget is not None else 1,
        ) as client:
            if budget is not None:
                reserved = _reservation_tokens(settings, instructions, content, schema)
                day, daily = budget.reserve(reserved)
            response = client.responses.create(
                model=settings.deployment,
                store=False,
                instructions=instructions,
                reasoning={"effort": settings.reasoning_effort},
                max_output_tokens=settings.max_output_tokens,
                input=[{"role": "user", "content": content}],
                text={
                    "format": {
                        "type": "json_schema",
                        "name": "architecture",
                        "strict": True,
                        "schema": schema,
                    }
                },
            )
        if response.usage:
            input_tokens = response.usage.input_tokens
            output_tokens = response.usage.output_tokens
            if budget is not None and day is not None:
                known = min(input_tokens, output_tokens) >= 0
                actual = input_tokens + output_tokens if known else -1
                if actual > reserved:
                    logger.error(
                        "model usage exceeded reservation: actual=%d reserved=%d", actual, reserved
                    )
                daily = _settled(budget, day, reserved, actual) or daily
        if response.status != "completed":
            result = "incomplete"
            raise ModelError("The reading service returned an incomplete answer.")
        for item in response.output:
            if item.type == "message":
                for part in item.content:
                    if part.type == "refusal":
                        result = "refused"
                        raise ModelError("The reading service refused this request.")
        if not response.output_text:
            result = "empty"
            raise ModelError("The reading service returned an empty answer.")
        result = "success"
        return response.output_text
    except LimitReached as exc:
        result = "daily_limit"
        raise ModelError(LIMIT_MESSAGE, retry_after=exc.retry_after, status=429) from None
    except UsageUnavailable:
        result = "usage_unavailable"
        raise ModelError(USAGE_UNAVAILABLE) from None
    except openai.APITimeoutError:
        result = "timeout"
        raise ModelError("The reading service timed out. Please try again.") from None
    except openai.RateLimitError:
        result = "throttled"
        # A call that Azure turned away costs nothing. Without this, a busy minute could use up
        # the day.
        if budget is not None and day is not None:
            daily = _settled(budget, day, reserved, 0, sent=False) or daily
        raise ModelError(
            "The reading service is throttled. Please try again.", retry_after=5
        ) from None
    except openai.BadRequestError as exc:
        if exc.code == "content_filter":
            result = "filtered"
            raise ModelError(
                "The AI safety filter blocked this text. Say it in another way.", status=422
            ) from None
        raise ModelError("The reading service is unavailable. Please try again.") from None
    except ModelError:
        raise
    except Exception:
        raise ModelError("The reading service is unavailable. Please try again.") from None
    finally:
        if daily is not None:
            logger.info("model daily day=%s calls=%d tokens=%d", day, daily.calls, daily.tokens)
        logger.info(
            "model role=%s input_tokens=%d output_tokens=%d duration_ms=%d result=%s",
            role,
            input_tokens,
            output_tokens,
            int((time.monotonic() - start) * 1000),
            result,
        )
        _slots.release()
