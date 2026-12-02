"""Command failures must be visible, and visible as HomeAssistantError.

Before this fix a command reply's statusCode was never checked, so a
press while the bed was offline "succeeded" with nothing moving; and
failures escaped entity actions as raw integration exceptions, which HA
shows as "Unknown error".
"""
import asyncio

import pytest
from homeassistant.exceptions import HomeAssistantError

from tempur_sleeptracker_ai.api import (
    TempurPedicApiClient,
    TempurPedicCommandError,
    TempurPedicConnectionError,
)
from tempur_sleeptracker_ai.button import TempurPedicFlatPresetButton

from conftest import FakeApi, FakeCoordinator, make_entry


def run(coro):
    return asyncio.run(coro)


def client_replying(reply):
    client = TempurPedicApiClient(session=object())

    async def fake_post(url, payload):
        return reply

    client._async_post_authorized = fake_post
    return client


def test_nonzero_status_code_is_an_error():
    client = client_replying({"statusCode": 28, "statusMessage": "PROCESSOR_OFFLINE"})
    with pytest.raises(TempurPedicCommandError, match="PROCESSOR_OFFLINE"):
        run(client.async_preset_flat())


@pytest.mark.parametrize("reply", [{"statusCode": 0}, {}])
def test_zero_or_missing_status_code_is_ok(reply):
    assert run(client_replying(reply).async_preset_flat()) == reply


def test_entity_action_raises_home_assistant_error():
    api = FakeApi()

    async def failing():
        raise TempurPedicConnectionError("HTTP error 500")

    api.async_preset_flat = failing
    button = TempurPedicFlatPresetButton(FakeCoordinator(), api, make_entry())
    with pytest.raises(HomeAssistantError, match="HTTP error 500"):
        run(button.async_press())
