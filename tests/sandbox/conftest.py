"""Sandbox fixtures: real HA core (via pytest-homeassistant-custom-component)
plus a fake Sleeptracker cloud (fake_cloud.py).

Run from the repo root on Linux / WSL with Python 3.14:

    PYTHONPATH=. python -m pytest -c tests/sandbox/pytest.ini tests/sandbox

The repo's root conftest.py keeps the stub-based suite (tests/*.py) from
collecting this directory, and this directory's pytest.ini keeps the
stub conftest (tests/conftest.py) from loading here.
"""
from __future__ import annotations

import asyncio
from datetime import timedelta
from types import SimpleNamespace

import pytest
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.tempur_sleeptracker_ai import api as api_mod
from custom_components.tempur_sleeptracker_ai.const import DOMAIN

from .fake_cloud import FakeCloud

# Two sleepers on one split-king base. Synthetic addresses only.
SLEEPER_A = "sleeper-a@example.com"
SLEEPER_B = "sleeper-b@example.com"
PW = "pw"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture
def expected_lingering_timers() -> bool:
    return True


@pytest.fixture
def expected_lingering_tasks() -> bool:
    return True


@pytest.fixture
def motor_holds(monkeypatch):
    """Replace the motor hold sleep in api.py so tests don't wait; record each hold.

    Everything else on the asyncio module stays the real thing.
    """
    holds: list[float] = []
    real_sleep = asyncio.sleep

    async def fake_sleep(secs, *args, **kwargs):
        holds.append(secs)
        await real_sleep(0)

    shim = SimpleNamespace(**{k: getattr(asyncio, k) for k in dir(asyncio)
                              if not k.startswith("__")})
    shim.sleep = fake_sleep
    monkeypatch.setattr(api_mod, "asyncio", shim)
    return holds


def split_king_one_processor(mocker, **kw):
    """Split king: one processor, side 0 = sleeper A, side 1 = sleeper B."""
    return FakeCloud(
        mocker,
        accounts={SLEEPER_A: {"password": PW, "side": 0, "processor": "PSN-A"},
                  SLEEPER_B: {"password": PW, "side": 1, "processor": "PSN-A"}},
        processors={"PSN-A": {"id": 101, "name": "Master Bedroom", "sides": [0, 1]}},
        **kw,
    )


def split_king_two_processors(mocker, **kw):
    """Alternative wiring: one processor per base."""
    return FakeCloud(
        mocker,
        accounts={SLEEPER_A: {"password": PW, "side": 0, "processor": "PSN-A"},
                  SLEEPER_B: {"password": PW, "side": 0, "processor": "PSN-B"}},
        processors={"PSN-A": {"id": 101, "name": "Side A", "sides": [0]},
                    "PSN-B": {"id": 102, "name": "Side B", "sides": [0]}},
        **kw,
    )


async def add_bed(hass, email, password=PW):
    """Run the integration's real config flow."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"email": email, "password": password})
    await hass.async_block_till_done()
    return result


def eid(hass, domain, unique_id):
    return er.async_get(hass).async_get_entity_id(domain, DOMAIN, unique_id)


async def advance(hass, freezer, seconds):
    """Move the clock and let HA's scheduled polls run."""
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


async def poll_for(hass, freezer, total_secs, step=30):
    for _ in range(int(total_secs // step)):
        await advance(hass, freezer, step)
