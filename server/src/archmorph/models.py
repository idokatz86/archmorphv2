import atexit
import logging
import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

import openai
from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from openai import OpenAI
from openai.types.responses import ResponseInputContentParam

logger = logging.getLogger("uvicorn.error.archmorph.models")
logging.getLogger("openai").setLevel(logging.WARNING)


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
    settings = ROLES[role]
    try:
        with OpenAI(
            base_url=endpoint, api_key=token_provider(), timeout=settings.timeout, max_retries=1
        ) as client:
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
    except openai.APITimeoutError:
        result = "timeout"
        raise ModelError("The reading service timed out. Please try again.") from None
    except openai.RateLimitError:
        result = "throttled"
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
        logger.info(
            "model role=%s input_tokens=%d output_tokens=%d duration_ms=%d result=%s",
            role,
            input_tokens,
            output_tokens,
            int((time.monotonic() - start) * 1000),
            result,
        )
        _slots.release()
