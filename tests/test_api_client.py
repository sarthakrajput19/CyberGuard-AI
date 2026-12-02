"""Dashboard HTTP client: envelope parsing and error mapping (no server needed)."""

from __future__ import annotations

import pytest
import requests

from frontend.api_client import ApiClient, ApiRequestError, ApiUnavailable


class FakeResponse:
    def __init__(self, status_code=200, body=None, json_error=False):
        self.status_code = status_code
        self.ok = 200 <= status_code < 400
        self._body, self._json_error = body, json_error

    def json(self):
        if self._json_error:
            raise ValueError("no json")
        return self._body


@pytest.fixture
def client():
    return ApiClient("http://127.0.0.1:8000/")


def respond(client, monkeypatch, response):
    calls = []

    def fake_request(method, url, **kwargs):
        calls.append((method, url, kwargs))
        if isinstance(response, Exception):
            raise response
        return response

    monkeypatch.setattr(client._session, "request", fake_request)
    return calls


def test_success_returns_data_and_latency(client, monkeypatch):
    calls = respond(client, monkeypatch, FakeResponse(200, {"success": True, "data": {"status": "ok"}, "error": None}))
    result = client.health()
    assert result.data == {"status": "ok"} and result.latency_ms >= 0
    assert calls[0][1] == "http://127.0.0.1:8000/health"  # trailing slash of base_url handled


def test_error_envelope_becomes_api_request_error(client, monkeypatch):
    body = {"success": False, "data": None, "error": {"code": "model_not_ready", "message": "Not trained", "details": None}}
    respond(client, monkeypatch, FakeResponse(503, body))
    with pytest.raises(ApiRequestError) as caught:
        client.predict({"port": 1})
    assert caught.value.status_code == 503 and caught.value.code == "model_not_ready"
    assert "Not trained" in str(caught.value)


def test_validation_details_are_included_in_the_message(client, monkeypatch):
    body = {
        "success": False,
        "data": None,
        "error": {
            "code": "validation_error",
            "message": "The request data is invalid.",
            "details": [{"field": "port", "message": "Input should be less than or equal to 65535", "type": "less_than_equal"}],
        },
    }
    respond(client, monkeypatch, FakeResponse(422, body))
    with pytest.raises(ApiRequestError, match="port"):
        client.predict({"port": 99999})


def test_non_json_answer_is_reported(client, monkeypatch):
    respond(client, monkeypatch, FakeResponse(502, json_error=True))
    with pytest.raises(ApiRequestError, match="non-JSON"):
        client.health()


def test_connection_problems_become_api_unavailable(client, monkeypatch):
    respond(client, monkeypatch, requests.exceptions.ConnectionError("refused"))
    with pytest.raises(ApiUnavailable, match="Is the backend running"):
        client.health()
    respond(client, monkeypatch, requests.exceptions.Timeout("slow"))
    with pytest.raises(ApiUnavailable):
        client.model_info()


def test_train_sends_only_the_parameters_that_were_given(client, monkeypatch):
    calls = respond(client, monkeypatch, FakeResponse(200, {"success": True, "data": {}, "error": None}))
    client.train(contamination=0.2)
    assert calls[0][2]["json"] == {"contamination": 0.2}
    client.train()
    assert calls[1][2]["json"] == {}


def test_batch_and_snapshot_request_shapes(client, monkeypatch):
    calls = respond(client, monkeypatch, FakeResponse(200, {"success": True, "data": {}, "error": None}))
    client.predict_batch([{"port": 80}])
    client.snapshot(limit=10, resolve_processes=False)
    assert calls[0][2]["json"] == {"records": [{"port": 80}]}
    assert calls[1][2]["params"] == {"limit": 10, "resolve_processes": "false"}
