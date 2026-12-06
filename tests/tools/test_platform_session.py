"""Verify structured local API codes, including the one permitted auth retry."""

import io
import json
import urllib.error

import pytest

from tools.dev.platform_session import PlatformRequestError, PlatformSession


def error(status, code):
    return urllib.error.HTTPError(
        "http://localhost:8080/analyses",
        status,
        "error",
        {},
        io.BytesIO(json.dumps({"code": code, "message": "body-not-for-report"}).encode()),
    )


class Opener:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.requests = []

    def open(self, request, timeout):
        self.requests.append(request)
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return io.BytesIO(json.dumps(response).encode())


def test_pipeline_error_code_survives_the_local_http_client():
    session = PlatformSession()
    session.csrf = {"headerName": "X-CSRF", "token": "test"}
    session.opener = Opener([error(422, "UNSUPPORTED_FRAMEWORK")])
    with pytest.raises(PlatformRequestError) as observed:
        session.call("/analyses", {})
    assert observed.value.code == "UNSUPPORTED_FRAMEWORK"
    assert observed.value.http_status == 422
    assert "body-not-for-report" not in str(observed.value)


def test_auth_retry_preserves_structured_errors_and_uses_new_token(monkeypatch):
    session = PlatformSession()
    session.csrf = {"headerName": "X-CSRF", "token": "before"}
    session.opener = Opener([error(401, "UNAUTHENTICATED"), error(422, "UNSUPPORTED_FRAMEWORK")])

    def login():
        session.csrf = {"headerName": "X-CSRF", "token": "after"}

    monkeypatch.setattr(session, "login", login)
    with pytest.raises(PlatformRequestError) as observed:
        session.call("/analyses", {})
    assert observed.value.code == "UNSUPPORTED_FRAMEWORK"
    assert [request.get_header("X-csrf") for request in session.opener.requests] == [
        "before",
        "after",
    ]


def test_repeated_401_does_not_retry_forever(monkeypatch):
    session = PlatformSession()
    session.csrf = {"headerName": "X-CSRF", "token": "test"}
    session.opener = Opener([error(401, "UNAUTHENTICATED"), error(401, "UNAUTHENTICATED")])
    monkeypatch.setattr(session, "login", lambda: None)
    with pytest.raises(PlatformRequestError) as observed:
        session.call("/analyses", {})
    assert observed.value.http_status == 401
    assert len(session.opener.requests) == 2
