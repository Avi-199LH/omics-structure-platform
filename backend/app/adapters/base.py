"""Shared machinery for every external database adapter.

Each public source gets its own adapter module, but they all share this base so
that caching, retrying, rate limiting and provenance recording are written once
and behave identically. Getting this wrong in seven places would be the fastest
way to get our tool blocked by a public API.

Three things every adapter inherits:

1. **Retry with exponential backoff.** Public bioinformatics APIs are busy, not
   broken. On the very first test run of this project, PubChem answered
   `PUGREST.ServerBusy` and then worked perfectly on retry three seconds later.
   Transient 429/5xx responses are retried; a 404 is not, because asking again
   will not conjure the record into existence.

2. **A cache.** Not an optimisation — a courtesy. KEGG's gene-to-pathway link
   table is 40,087 rows; fetching it per user analysis instead of once per day
   would be abusive. Redis holds responses, and the adapter falls back to an
   in-process dictionary when Redis is absent so the test suite and a bare
   `uvicorn` both still work.

3. **Provenance.** Every response records which source answered, when, and
   whether it came from cache. The report module turns these into the
   "retrieved on" citations the conference abstract's reproducibility claim
   rests on.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx

from app.config import get_settings
from app.errors import UpstreamDataError, UpstreamUnavailableError

logger = logging.getLogger(__name__)

# Status codes worth trying again. 429 is explicit rate limiting; 5xx is the
# server having a bad moment. Everything else is our fault or genuinely absent.
RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504}


@dataclass
class Provenance:
    """Where one piece of data came from, for the report."""

    source: str
    endpoint: str
    retrieved_at: datetime
    from_cache: bool
    source_version: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "endpoint": self.endpoint,
            "retrieved_at": self.retrieved_at.isoformat(),
            "from_cache": self.from_cache,
            "source_version": self.source_version,
        }


@dataclass
class FetchResult:
    text: str
    provenance: Provenance

    def json(self) -> Any:
        try:
            return json.loads(self.text)
        except json.JSONDecodeError as exc:
            raise UpstreamDataError(
                f"{self.provenance.source} returned a response that is not valid JSON.",
                {"source": self.provenance.source, "endpoint": self.provenance.endpoint},
            ) from exc


class _MemoryCache:
    """Fallback cache for when Redis is not running.

    Deliberately simple: a dict with expiry timestamps. It exists so that the
    test suite and a bare development server work without infrastructure, not
    to be a good cache.
    """

    def __init__(self) -> None:
        self._store: dict[str, tuple[float, str]] = {}

    def get(self, key: str) -> str | None:
        entry = self._store.get(key)
        if entry is None:
            return None
        expires_at, value = entry
        if expires_at < time.time():
            del self._store[key]
            return None
        return value

    def set(self, key: str, value: str, ttl: int) -> None:
        self._store[key] = (time.time() + ttl, value)

    def clear(self) -> None:
        self._store.clear()


_memory_cache = _MemoryCache()


def _get_redis():  # pragma: no cover - exercised only with Redis present
    if not get_settings().redis_url:
        return None
    try:
        import redis

        client = redis.Redis.from_url(get_settings().redis_url, decode_responses=True)
        client.ping()
        return client
    except Exception as exc:
        logger.info("Redis unavailable, using in-process cache", extra={"ctx_error": str(exc)})
        return None


@dataclass
class BaseAdapter:
    """Parent of every source adapter.

    Subclasses set `source_name` and `base_url`, then call `self.fetch(path)`.
    """

    source_name: str = "unknown"
    base_url: str = ""
    default_ttl: int = field(default_factory=lambda: get_settings().cache_ttl_entity)

    def __post_init__(self) -> None:
        self._settings = get_settings()
        self._redis = _get_redis()

    # -- cache -------------------------------------------------------------

    def _cache_key(self, path: str) -> str:
        return f"adapter:{self.source_name}:{path}"

    def _cache_get(self, path: str) -> str | None:
        key = self._cache_key(path)
        if self._redis is not None:
            try:
                return self._redis.get(key)
            except Exception:  # pragma: no cover - Redis died mid-flight
                logger.warning("Redis read failed, falling back to memory cache")
        return _memory_cache.get(key)

    def _cache_set(self, path: str, value: str, ttl: int) -> None:
        key = self._cache_key(path)
        if self._redis is not None:
            try:
                self._redis.setex(key, ttl, value)
                return
            except Exception:  # pragma: no cover
                logger.warning("Redis write failed, falling back to memory cache")
        _memory_cache.set(key, value, ttl)

    # -- fetching ----------------------------------------------------------

    async def fetch(
        self,
        path: str,
        *,
        ttl: int | None = None,
        use_cache: bool = True,
        accept: str = "application/json",
    ) -> FetchResult:
        """GET `base_url + path`, through the cache, with retries.

        Raises UpstreamUnavailableError if the source cannot be reached after
        the configured number of attempts. It never returns an empty result in
        place of an error: a module that cannot get its data says so.
        """
        ttl = ttl if ttl is not None else self.default_ttl

        if use_cache:
            cached = self._cache_get(path)
            if cached is not None:
                logger.debug(
                    "cache hit",
                    extra={"ctx_source": self.source_name, "ctx_path": path},
                )
                return FetchResult(
                    text=cached,
                    provenance=Provenance(
                        source=self.source_name,
                        endpoint=path,
                        retrieved_at=datetime.now(UTC),
                        from_cache=True,
                    ),
                )

        # An absolute URL is passed through unchanged. Some sources serve
        # metadata and bulk files from different hosts (RCSB's data.rcsb.org
        # and files.rcsb.org), and both must go through this method's retry,
        # timeout and User-Agent handling rather than a bare httpx call.
        if path.startswith(("http://", "https://")):
            url = path
        else:
            url = f"{self.base_url.rstrip('/')}/{path.lstrip('/')}"
        headers = {
            "User-Agent": self._settings.http_user_agent,
            "Accept": accept,
        }

        last_error: str = "no attempt was made"
        attempts = max(1, self._settings.http_max_retries)

        async with httpx.AsyncClient(
            timeout=self._settings.http_timeout_seconds, follow_redirects=True
        ) as client:
            for attempt in range(1, attempts + 1):
                try:
                    response = await client.get(url, headers=headers)
                except httpx.RequestError as exc:
                    last_error = f"network error: {exc.__class__.__name__}"
                    logger.warning(
                        "upstream request failed",
                        extra={
                            "ctx_source": self.source_name,
                            "ctx_path": path,
                            "ctx_attempt": attempt,
                            "ctx_error": last_error,
                        },
                    )
                else:
                    if response.status_code == 404:
                        # Not retryable, and not an error the user can fix by
                        # waiting. Let the caller turn this into NotFoundError
                        # with a message that names the identifier.
                        raise UpstreamDataError(
                            f"{self.source_name} has no record at this endpoint.",
                            {"source": self.source_name, "endpoint": path, "status": 404},
                        )

                    if response.status_code in RETRYABLE_STATUS:
                        last_error = f"HTTP {response.status_code}"
                        retry_after = _parse_retry_after(response)
                        logger.warning(
                            "upstream busy",
                            extra={
                                "ctx_source": self.source_name,
                                "ctx_path": path,
                                "ctx_attempt": attempt,
                                "ctx_status": response.status_code,
                            },
                        )
                        if attempt < attempts:
                            await asyncio.sleep(retry_after or self._backoff(attempt))
                        continue

                    if response.status_code >= 400:
                        raise UpstreamDataError(
                            f"{self.source_name} rejected the request "
                            f"(HTTP {response.status_code}).",
                            {
                                "source": self.source_name,
                                "endpoint": path,
                                "status": response.status_code,
                            },
                        )

                    text = response.text

                    # Some sources answer 200 with an error body rather than an
                    # error status. PubChem is the notable one.
                    if self._looks_like_soft_error(text):
                        last_error = "source reported it is busy"
                        if attempt < attempts:
                            await asyncio.sleep(self._backoff(attempt))
                            continue
                        raise UpstreamUnavailableError(
                            f"{self.source_name} reported that it is too busy to answer.",
                            {"source": self.source_name, "endpoint": path},
                        )

                    if use_cache:
                        self._cache_set(path, text, ttl)

                    return FetchResult(
                        text=text,
                        provenance=Provenance(
                            source=self.source_name,
                            endpoint=path,
                            retrieved_at=datetime.now(UTC),
                            from_cache=False,
                        ),
                    )

                if attempt < attempts:
                    await asyncio.sleep(self._backoff(attempt))

        raise UpstreamUnavailableError(
            f"{self.source_name} did not respond after {attempts} attempts ({last_error}).",
            {"source": self.source_name, "endpoint": path, "attempts": attempts},
        )

    def _backoff(self, attempt: int) -> float:
        """Exponential backoff with jitter.

        Jitter matters: without it, several simultaneous requests that all fail
        would retry in lockstep and hit the struggling server together.
        """
        base = self._settings.http_backoff_base_seconds
        return base * (2 ** (attempt - 1)) * (0.5 + random.random())  # noqa: S311

    def _looks_like_soft_error(self, text: str) -> bool:
        """Overridden by adapters whose source signals errors inside a 200."""
        return False


def _parse_retry_after(response: httpx.Response) -> float | None:
    """Honour an explicit Retry-After header when the source sends one."""
    value = response.headers.get("Retry-After")
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        return None
