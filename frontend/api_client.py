"""HTTP client for the CyberGuard API.

Every method returns an :class:`ApiResult` holding the ``data`` part of the
JSON envelope plus the measured round-trip time. Failures are raised as one of
two exceptions so the dashboard can tell "backend is down" from "backend said no".
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import requests


class ApiUnavailable(RuntimeError):
    """The API could not be reached (connection refused, timeout, DNS, ...)."""


class ApiRequestError(RuntimeError):
    """The API answered with an error envelope or an unexpected response."""

    def __init__(self, message: str, status_code: int | None = None, code: str | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code


@dataclass(frozen=True)
class ApiResult:
    data: Any
    latency_ms: float


class ApiClient:
    def __init__(self, base_url: str, timeout: float = 15.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._session = requests.Session()

    # ---------------------------------------------------------------- endpoints
    def health(self) -> ApiResult:
        return self._request("GET", "/health", timeout=3.0)

    def model_info(self) -> ApiResult:
        return self._request("GET", "/model/info", timeout=5.0)

    def train(
        self,
        contamination: float | None = None,
        n_estimators: int | None = None,
        preprocessing: str | None = None,
    ) -> ApiResult:
        body = {
            key: value
            for key, value in (
                ("contamination", contamination),
                ("n_estimators", n_estimators),
                ("preprocessing", preprocessing),
            )
            if value is not None
        }
        return self._request("POST", "/model/train", json=body, timeout=120.0)

    def evaluate(
        self,
        records: list[dict[str, int]] | None = None,
        labels: list[int | None] | None = None,
    ) -> ApiResult:
        """Evaluate the server dataset (no arguments) or uploaded records with optional labels."""
        body: dict[str, Any] = {}
        if records is not None:
            body["records"] = records
            if labels is not None:
                body["labels"] = labels
        return self._request("POST", "/model/evaluate", json=body, timeout=300.0)

    def predict(self, record: dict[str, int]) -> ApiResult:
        return self._request("POST", "/predict", json=record)

    def predict_batch(self, records: list[dict[str, int]]) -> ApiResult:
        return self._request("POST", "/predict/batch", json={"records": records}, timeout=60.0)

    def snapshot(self, limit: int = 2000, resolve_processes: bool = True) -> ApiResult:
        params = {"limit": limit, "resolve_processes": str(resolve_processes).lower()}
        return self._request("GET", "/network/snapshot", params=params, timeout=30.0)

    # ---------------------------------------------------------------- transport
    def _request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> ApiResult:
        started = time.perf_counter()
        try:
            response = self._session.request(
                method,
                f"{self.base_url}{path}",
                json=json,
                params=params,
                timeout=timeout or self.timeout,
            )
        except requests.exceptions.RequestException as exc:
            raise ApiUnavailable(
                f"Cannot reach the API at {self.base_url} ({type(exc).__name__}). "
                "Is the backend running?"
            ) from exc
        latency_ms = (time.perf_counter() - started) * 1000.0

        try:
            body = response.json()
        except ValueError as exc:
            raise ApiRequestError(
                f"Unexpected non-JSON answer from the API (HTTP {response.status_code}).",
                response.status_code,
            ) from exc

        if isinstance(body, dict) and response.ok and body.get("success") is True:
            return ApiResult(data=body.get("data"), latency_ms=latency_ms)

        error = body.get("error") if isinstance(body, dict) else None
        error = error if isinstance(error, dict) else {}
        message = error.get("message") or f"The API returned HTTP {response.status_code}."
        details = error.get("details")
        if isinstance(details, list) and details:
            first = details[0]
            if isinstance(first, dict) and first.get("field"):
                message = f"{message} ({first['field']}: {first.get('message', 'invalid')})"
        raise ApiRequestError(message, response.status_code, error.get("code"))
