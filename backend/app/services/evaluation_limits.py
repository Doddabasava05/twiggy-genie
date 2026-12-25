"""One worker, shared across evaluation turns. Only retry the rejected model request."""
import asyncio
import json
import math
import random
import time
from collections import deque
from email.utils import parsedate_to_datetime


def retry_delay(response):
    hints = [0.0]
    header = response.headers.get("Retry-After", "")
    try:
        hints.append(float(header))
    except ValueError:
        try:
            hints.append(parsedate_to_datetime(header).timestamp() - time.time())
        except (TypeError, ValueError, OverflowError):
            pass
    try:
        for item in response.json()["error"]["details"]:
            if item.get("@type", "").endswith("google.rpc.RetryInfo"):
                hints.append(float(item["retryDelay"].removesuffix("s")))
    except (KeyError, TypeError, ValueError, AttributeError):
        pass
    return max(x for x in hints if math.isfinite(x))


class EvaluationLimiter:
    def __init__(self, rpm, tpm, retries):
        self.rpm, self.tpm, self.retries = rpm, tpm, retries
        self.lock = asyncio.Lock()
        self.window = deque()
        self.next_request = 0.0

    async def send(self, post, body, stats):
        # UTF-8 bytes provide a conservative input estimate before usage is available.
        estimate = len(json.dumps(body, ensure_ascii=False).encode())
        if self.tpm and estimate > self.tpm:
            raise PromptTooLarge
        async with self.lock:
            if self.next_request - time.monotonic() > 180:
                raise QuotaPaused
            for attempt in range(self.retries + 1):
                while True:
                    now = time.monotonic()
                    while self.window and self.window[0][0] <= now - 60:
                        self.window.popleft()
                    ready = self.next_request
                    if self.tpm and sum(n for _, n in self.window) + estimate > self.tpm:
                        ready = max(ready, self.window[0][0] + 60)
                    if ready <= now:
                        break
                    await asyncio.sleep(min(ready - now, 60))
                    stats["wait_seconds"] += time.monotonic() - now
                self.next_request = now + 60 / self.rpm
                self.window.append((now, estimate))
                stats["requests"] += 1
                stats["retries"] += int(attempt > 0)
                response = await post()
                if response.status_code != 429:
                    if response.is_success:
                        usage = response.json().get("usageMetadata") or {}
                        tokens = usage.get("promptTokenCount")
                        if type(tokens) is int and tokens > 0:
                            self.window[-1] = (now, tokens)
                    return response
                stats["rate_limits"] += 1
                delay = max(retry_delay(response), min(120, 15 * 2**attempt)) + random.uniform(0, 5)
                self.next_request = max(self.next_request, time.monotonic() + delay)
                # Do not retry early when the provider gives a long reset time.
                if delay > 180 or attempt == self.retries:
                    stats["cooldown_seconds"] = math.ceil(self.next_request - time.monotonic())
                    return response


class PromptTooLarge(Exception):
    pass


class QuotaPaused(Exception):
    pass
