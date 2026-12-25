"""Client for OpenAI-compatible chat endpoints, such as vLLM and llama-server."""

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

RETRY_DELAYS = (1, 4, 16)


class PromptTooLongError(Exception):
    """The prompt does not fit the model's context window."""


@dataclass(frozen=True)
class Completion:
    text: str
    finish_reason: str
    prompt_tokens: int
    completion_tokens: int  # Over all replies.
    seconds: float
    more: tuple[str, ...] = ()  # The other replies when `n` is above 1.


def complete(
    base_url: str,
    model: str,
    messages: list[dict[str, str]],
    *,
    max_tokens: int,
    temperature: float = 0.0,
    seed: int = 0,
    n: int = 1,
    timeout: float = 600.0,
) -> Completion:
    """Request `n` replies. `base_url` ends in `/v1`; the key comes from LLM_API_KEY.

    `timeout` covers all retries. Raises TimeoutError when it runs out.
    """
    if not base_url.startswith(("http://", "https://")):
        raise ValueError(f"Not an HTTP address: {base_url}")
    body = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "seed": seed,
    }
    if n > 1:
        body["n"] = n
    headers = {"Content-Type": "application/json"}
    if key := os.environ.get("LLM_API_KEY"):
        headers["Authorization"] = f"Bearer {key}"
    request = urllib.request.Request(  # noqa: S310 - scheme checked above
        f"{base_url.rstrip('/')}/chat/completions", json.dumps(body).encode(), headers
    )
    deadline = time.perf_counter() + timeout
    for delay in (*RETRY_DELAYS, None):
        start = time.perf_counter()
        if start >= deadline:
            raise TimeoutError(f"No reply from the model in {timeout:g} seconds")
        try:
            with urllib.request.urlopen(request, timeout=deadline - start) as response:  # noqa: S310
                reply = json.load(response)
            break
        except urllib.error.HTTPError as error:
            message = error.read().decode("utf-8", errors="replace")[:500]
            if error.code == 400 and "context" in message.lower():
                raise PromptTooLongError(message) from None
            if delay is None or (error.code != 429 and error.code < 500):
                raise RuntimeError(f"Model server returned {error.code}: {message}") from None
        except (urllib.error.URLError, ConnectionError, TimeoutError) as error:
            if delay is None:
                raise RuntimeError(f"Model server is unreachable: {error}") from error
        time.sleep(min(delay, max(0.0, deadline - time.perf_counter())))
    texts = [choice["message"].get("content") or "" for choice in reply["choices"]]
    return Completion(
        text=texts[0],
        more=tuple(texts[1:]),
        finish_reason=reply["choices"][0]["finish_reason"],
        prompt_tokens=reply["usage"]["prompt_tokens"],
        completion_tokens=reply["usage"]["completion_tokens"],
        seconds=time.perf_counter() - start,
    )
