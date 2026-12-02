"""The motor stop must be sent whatever happens to the start, and retried.

A slow cloud can deliver the start command to the bed and then time out
the HTTP reply; before this fix the start sat outside the try/finally,
so the stop was never sent and the motor ran to the end of its travel.
A stop that failed once was also never retried.
"""
import asyncio

import pytest

from tempur_sleeptracker_ai import api as api_mod
from tempur_sleeptracker_ai.api import (
    TempurPedicApiClient,
    TempurPedicConnectionError,
)


def run(coro):
    return asyncio.run(coro)


@pytest.fixture(autouse=True)
def no_retry_delay(monkeypatch):
    monkeypatch.setattr(api_mod, "STOP_RETRY_DELAY_SECS", 0)


def make_client(fail):
    """Client whose send_command records every command and raises for
    the commands listed in ``fail`` (cmd -> number of failures)."""
    client = TempurPedicApiClient(session=object())
    client.sent = []
    remaining = dict(fail)

    async def send(cmd, massage_adjustment=0, request_status=True):
        client.sent.append(cmd)
        if remaining.get(cmd, 0) > 0:
            remaining[cmd] -= 1
            raise TempurPedicConnectionError(f"simulated failure of {cmd}")
        return {}

    client.async_send_command = send
    return client


def test_stop_sent_when_start_times_out():
    client = make_client({110: 1})
    with pytest.raises(TempurPedicConnectionError):
        run(client.async_head_up(hold_secs=0.01))
    assert client.sent == [110, 107]


def test_failed_stop_is_retried():
    client = make_client({107: 1})
    run(client.async_head_up(hold_secs=0.01))
    assert client.sent == [110, 107, 107]


def test_stop_gives_up_after_bounded_attempts_and_raises():
    client = make_client({108: 99})
    with pytest.raises(TempurPedicConnectionError):
        run(client.async_foot_down(hold_secs=0.01))
    assert client.sent == [113] + [108] * api_mod.STOP_ATTEMPTS
