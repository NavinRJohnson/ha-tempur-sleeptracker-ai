"""A burst of 401/403 on a data endpoint must not look like bad credentials.

Before this fix, two 403s in a row (the original request and its retry
after a successful fresh login) raised TempurPedicAuthError, which the
coordinator turns into ConfigEntryAuthFailed: polling stopped and the
entities stayed unavailable until someone re-typed the password. Only a
rejected login should do that.
"""
import asyncio

import aiohttp
import pytest

from tempur_sleeptracker_ai import const
from tempur_sleeptracker_ai.api import (
    TempurPedicApiClient,
    TempurPedicAuthError,
    TempurPedicConnectionError,
)


def run(coro):
    return asyncio.run(coro)


class FakeResponse:
    def __init__(self, status, body=None):
        self.status = status
        self._body = body or {}

    def raise_for_status(self):
        if self.status >= 400:
            raise aiohttp.ClientResponseError(status=self.status)

    async def json(self):
        return self._body


class FakeSession:
    """Replies from a script: url-kind -> list of (status, body)."""

    def __init__(self, auth, data):
        self.script = {"auth": list(auth), "data": list(data)}
        self.calls = []

    async def post(self, url, json=None, headers=None):
        kind = "auth" if url == const.AUTH_URL else "data"
        self.calls.append(kind)
        status, body = self.script[kind].pop(0)
        return FakeResponse(status, body)


LOGIN_OK = (200, {"statusCode": 0, "token": "t", "expirationTimeSecs": 2**31})
LOGIN_REJECTED = (401, {})


def client_for(session):
    return TempurPedicApiClient(session=session, email="user@example.com",
                                password="x", token="old", token_expiration=2**31)


def test_403_burst_after_accepted_login_is_transient():
    session = FakeSession(auth=[LOGIN_OK], data=[(403, {}), (403, {})])
    with pytest.raises(TempurPedicConnectionError):
        run(client_for(session).async_send_command(500))
    assert session.calls == ["data", "auth", "data"]


def test_rejected_fresh_login_is_an_auth_error():
    session = FakeSession(auth=[LOGIN_REJECTED], data=[(403, {})])
    with pytest.raises(TempurPedicAuthError):
        run(client_for(session).async_send_command(500))


def test_single_403_recovers_with_fresh_login():
    session = FakeSession(auth=[LOGIN_OK], data=[(403, {}), (200, {"statusCode": 0})])
    assert run(client_for(session).async_send_command(500)) == {"statusCode": 0}


def test_repeated_403_does_not_relogin_every_request():
    session = FakeSession(auth=[LOGIN_OK], data=[(403, {}), (403, {}), (403, {})])
    client = client_for(session)
    for _ in range(2):
        with pytest.raises(TempurPedicConnectionError):
            run(client.async_send_command(500))
    assert session.calls.count("auth") == 1
