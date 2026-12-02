"""Token expiry must be right whether expirationTimeSecs is an epoch or a lifetime.

Read as an epoch time, a lifetime such as 3600 is a moment in 1970, so
`expiration - now < 300` was always true and the client logged in again
before every request (about 3,200 logins a day per bed at 30 s polling).
"""
import asyncio
import time

import pytest

from tempur_sleeptracker_ai.api import TempurPedicApiClient, _normalize_expiration

NOW = 1_800_000_000  # 2027-01-15


@pytest.mark.parametrize(
    "raw,expected",
    [
        (3600, NOW + 3600),                 # lifetime in seconds
        (86400 * 30, NOW + 86400 * 30),     # long lifetime
        (NOW + 3600, NOW + 3600),           # epoch seconds
        ((NOW + 3600) * 1000, NOW + 3600),  # epoch milliseconds
        ("3600", NOW + 3600),               # numeric string
        (None, None),
        (0, None),
        ("junk", None),
    ],
)
def test_normalize_expiration(raw, expected):
    assert _normalize_expiration(raw, NOW) == expected


def test_fresh_300s_epoch_token_is_not_refreshed():
    """Pilot fact: epoch expiry, 300 s tokens. A fresh one must be used."""
    client = TempurPedicApiClient(session=object(), email="user@example.com",
                                  password="x", token="t",
                                  token_expiration=int(time.time()) + 300)
    logins = []

    async def fake_login(*args, **kwargs):
        logins.append(1)

    client.async_login = fake_login
    asyncio.run(client.async_ensure_authenticated())
    assert logins == []


def test_lifetime_token_is_reused():
    """After a login that returned a lifetime, the next request must not log in."""
    client = TempurPedicApiClient(session=object(), email="user@example.com", password="x")
    logins = []

    async def fake_login(*args, **kwargs):
        logins.append(1)
        client._token = "t"
        client._token_expiration = _normalize_expiration(3600, int(time.time()))

    client.async_login = fake_login

    async def scenario():
        for _ in range(5):
            await client.async_ensure_authenticated()

    asyncio.run(scenario())
    assert len(logins) == 1
