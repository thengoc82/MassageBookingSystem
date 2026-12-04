import asyncio
import logging
import re
from typing import Any

import httpx

from chatbot.gateway.config import GatewayConfig
from chatbot.observability.events import span
from chatbot.observability.tracing import get_operation_id, get_trace_id
from chatbot.gateway.errors import (
    ChatbotError,
    ChatbotErrorCode,
    GatewayConnectionError,
    GatewayTimeoutError,
    map_flask_error,
)

logger = logging.getLogger(__name__)


class HTTPClient:
    """Async HTTP client with timeout, retry, and error mapping."""

    def __init__(self, config: GatewayConfig | None = None) -> None:
        self._config = config or GatewayConfig()
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self._config.flask_base_url,
                timeout=httpx.Timeout(self._config.timeout_seconds),
            )
        return self._client

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    async def __aenter__(self) -> "HTTPClient":
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.close()

    def _calculate_backoff(self, attempt: int) -> float:
        """Calculate exponential backoff with jitter."""
        delay = min(
            self._config.retry_backoff_factor * (2 ** attempt),
            self._config.retry_backoff_max,
        )
        return delay

    async def _request_with_retry(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        client = await self._get_client()
        last_exception: Exception | None = None
        retry_budget = self._config.max_retries if method.upper() == "GET" else 0

        for attempt in range(retry_budget + 1):
            try:
                outbound_headers = dict(headers or {})
                if get_trace_id():
                    outbound_headers["X-Request-ID"] = get_trace_id()
                operation_id = (json or {}).get("idempotencyKey") or get_operation_id()
                if operation_id:
                    outbound_headers["X-Operation-ID"] = str(operation_id)
                route = re.sub(r"/\d+(?=/|$)", "/:id", path)
                with span("flask_api", f"{method.upper()} {route}", str(operation_id) if operation_id else None):
                    response = await client.request(
                        method=method,
                        url=path,
                        params=params,
                        json=json,
                        headers=outbound_headers or None,
                    )
                    if response.status_code >= 400:
                        error_data: dict[str, Any] = {}
                        try:
                            error_data = response.json()
                        except Exception as json_err:  # noqa: BLE001
                            logger.debug("Failed to parse error response: %s", json_err)

                        error_code = error_data.get("error", {}).get("code", "UNKNOWN_ERROR")
                        error_message = error_data.get("error", {}).get("message", response.text)

                        error_details = error_data.get("error", {}).get("details")
                        logger.warning(
                            "Flask API error: method=%s path=%s status=%s code=%s body=%s",
                            method,
                            path,
                            response.status_code,
                            error_code,
                            response.text[:500],
                        )
                        raise map_flask_error(
                            response.status_code, error_code, error_message,
                            error_details if isinstance(error_details, dict) else None,
                        )

                    return response.json()

            except httpx.TimeoutException as e:
                last_exception = e
                logger.warning(
                    "Request timeout (attempt %d/%d): %s %s",
                    attempt + 1,
                    retry_budget + 1,
                    method,
                    path,
                )

            except httpx.ConnectError as e:
                last_exception = e
                logger.warning(
                    "Connection error (attempt %d/%d): %s %s",
                    attempt + 1,
                    retry_budget + 1,
                    method,
                    path,
                )

            except ChatbotError as e:
                if not e.retryable or attempt >= retry_budget:
                    raise
                last_exception = e
                logger.warning(
                    "Retryable error (attempt %d/%d): %s",
                    attempt + 1,
                    retry_budget + 1,
                    e.message,
                )

            except Exception as e:  # noqa: BLE001
                last_exception = e
                logger.error(
                    "Unexpected error (attempt %d/%d): %s %s - %s",
                    attempt + 1,
                    retry_budget + 1,
                    method,
                    path,
                    e,
                )
                break

            if attempt < retry_budget:
                delay = self._calculate_backoff(attempt)
                await asyncio.sleep(delay)

        if isinstance(last_exception, httpx.TimeoutException):
            raise GatewayTimeoutError(
                f"Request timed out after {retry_budget + 1} attempts"
            ) from last_exception
        if isinstance(last_exception, httpx.ConnectError):
            raise GatewayConnectionError(
                f"Connection failed after {retry_budget + 1} attempts"
            ) from last_exception
        raise last_exception or ChatbotError(
            ChatbotErrorCode.INTERNAL_SERVER_ERROR, "Request failed"
        )


    async def get(self, path: str, params: dict[str, Any] | None = None, headers: dict[str, str] | None = None) -> dict[str, Any]:
        return await self._request_with_retry("GET", path, params=params, headers=headers)

    async def post(self, path: str, json: dict[str, Any], headers: dict[str, str] | None = None) -> dict[str, Any]:
        return await self._request_with_retry("POST", path, json=json, headers=headers)

    async def patch(self, path: str, json: dict[str, Any], headers: dict[str, str] | None = None) -> dict[str, Any]:
        return await self._request_with_retry("PATCH", path, json=json, headers=headers)

    async def put(self, path: str, json: dict[str, Any]) -> dict[str, Any]:
        return await self._request_with_retry("PUT", path, json=json)

    async def delete(self, path: str, json: dict[str, Any]) -> dict[str, Any]:
        return await self._request_with_retry("DELETE", path, json=json)


async def create_client(config: GatewayConfig | None = None) -> HTTPClient:
    """Factory to create and return an HTTP client."""
    return HTTPClient(config)
