"""Sandbox scenarios for ha-tempur-sleeptracker-ai.

Each test asserts what a reliable, household-friendly integration SHOULD
do. A failing test is a finding. Every test prints a RESULT line saying
what actually happened.
"""
from __future__ import annotations

import asyncio

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.exceptions import HomeAssistantError

from .conftest import (
    PW, SLEEPER_A, SLEEPER_B, add_bed, advance, eid, poll_for,
    split_king_one_processor, split_king_two_processors,
)
from .fake_cloud import FakeCloud

DOMAIN = "tempur_sleeptracker_ai"


def entries(hass):
    return hass.config_entries.async_entries(DOMAIN)


async def press(hass, entity_id):
    await hass.services.async_call("button", "press", {"entity_id": entity_id},
                                   blocking=True)
    await hass.async_block_till_done()


# --------------------------------------------------------------- split king
async def test_01_split_king_second_side_can_be_added(hass, aioclient_mock):
    """Both sleepers' accounts on one processor should each get a side."""
    split_king_one_processor(aioclient_mock)
    r1 = await add_bed(hass, SLEEPER_A)
    r2 = await add_bed(hass, SLEEPER_B)
    print(f"\nRESULT: A -> {r1['type']}; B -> {r2['type']} "
          f"({r2.get('reason')})")
    assert r2["type"] == "create_entry"


async def test_02_split_king_two_processors_routes_per_account(hass, aioclient_mock):
    """If each base had its own processor: B's Flat must move only B's side."""
    cloud = split_king_two_processors(aioclient_mock)
    await add_bed(hass, SLEEPER_A)
    await add_bed(hass, SLEEPER_B)
    cloud.side_of(SLEEPER_A).head = 5000
    cloud.side_of(SLEEPER_B).head = 5000
    await press(hass, eid(hass, "button", "PSN-B_preset_flat"))
    print(f"\nRESULT: entries={len(entries(hass))}; A head="
          f"{cloud.side_of(SLEEPER_A).head}, B head={cloud.side_of(SLEEPER_B).head}")
    assert cloud.side_of(SLEEPER_B).head == 0 and cloud.side_of(SLEEPER_A).head == 5000


async def test_03_shows_own_side_state(hass, aioclient_mock, freezer, motor_holds):
    """A on side 1: A's entities must show A's side, not side 0's."""
    cloud = FakeCloud(
        aioclient_mock,
        accounts={SLEEPER_A: {"password": PW, "side": 1, "processor": "PSN-A"},
                  SLEEPER_B: {"password": PW, "side": 0, "processor": "PSN-A"}},
        processors={"PSN-A": {"id": 101, "name": "Master Bedroom", "sides": [0, 1]}},
    )
    await add_bed(hass, SLEEPER_A)
    cloud.side_of(SLEEPER_A).head = 0          # A flat
    cloud.side_of(SLEEPER_B).head = 8000       # B sitting up (TV)
    await advance(hass, freezer, 31)
    angle = float(hass.states.get("sensor.master_bedroom_head_angle").state)
    cover = hass.states.get("cover.master_bedroom_head_elevation")
    print(f"\nRESULT: A's real head=0 pulses; HA shows head angle {angle} deg, "
          f"cover position {cover.attributes.get('current_position')}%")
    assert angle == 0.0


# --------------------------------------------------------------- login / auth
@pytest.mark.parametrize("mode", ["absolute", "relative"])
async def test_04_token_reused_not_relogin_every_poll(hass, aioclient_mock, freezer, mode):
    """Over one hour of polling, a reused token means only 1-2 logins."""
    cloud = split_king_one_processor(aioclient_mock, expiration=mode)
    await add_bed(hass, SLEEPER_A)
    before = len(cloud.logins())
    await poll_for(hass, freezer, 3600)
    n = len(cloud.logins()) - before
    polls = len([e for e in cloud.log if e["endpoint"] == "controls"])
    print(f"\nRESULT ({mode} expirationTimeSecs): {n} logins in 1 h "
          f"({n*24}/day) across {polls} status polls")
    assert n <= 2


async def test_04b_short_lived_epoch_token_not_relogin_every_poll(
        hass, aioclient_mock, freezer):
    """The real cloud (pilot, 2026-12-01): epoch expiry, 300 s tokens.
    One login per token lifetime, not one per poll."""
    cloud = split_king_one_processor(aioclient_mock, expiration="absolute", ttl=300)
    await add_bed(hass, SLEEPER_A)
    before = len(cloud.logins())
    await poll_for(hass, freezer, 3600)
    n = len(cloud.logins()) - before
    polls = len([e for e in cloud.log if e["endpoint"] == "controls"])
    print(f"\nRESULT (300 s epoch tokens): {n} logins in 1 h ({n*24}/day) "
          f"across {polls} status polls")
    assert n <= 3600 // (300 - 60)


async def test_05_brief_auth_glitch_recovers_without_password(hass, aioclient_mock, freezer):
    """Two 403s in a row (a cloud hiccup) must not leave the bed dead until
    someone re-types the password."""
    cloud = split_king_one_processor(aioclient_mock)
    await add_bed(hass, SLEEPER_A)
    entry = entries(hass)[0]
    cloud.fail(endpoint="controls", kind="status", status=403, count=2)
    await advance(hass, freezer, 31)
    polls_before = len([e for e in cloud.log if e["endpoint"] == "controls"])
    await poll_for(hass, freezer, 600)
    polls_after = len([e for e in cloud.log if e["endpoint"] == "controls"])
    flows = [f["context"]["source"] for f in hass.config_entries.flow.async_progress()]
    state = hass.states.get("button.master_bedroom_flat_preset").state
    print(f"\nRESULT: 10 min after a 2-request 403 blip: entry={entry.state}, "
          f"flows={flows}, polls in those 10 min={polls_after - polls_before}, "
          f"Flat button state={state}")
    assert state != STATE_UNAVAILABLE and polls_after > polls_before


async def test_06_cloud_outage_then_recovery(hass, aioclient_mock, freezer):
    """10-minute cloud outage: unavailable during, back by itself after."""
    cloud = split_king_one_processor(aioclient_mock)
    await add_bed(hass, SLEEPER_A)
    cloud.fail(endpoint="any", kind="status", status=500, count=1000)
    await poll_for(hass, freezer, 600)
    during = hass.states.get("button.master_bedroom_flat_preset").state
    cloud.fail_rules.clear()
    await poll_for(hass, freezer, 60)
    after = hass.states.get("button.master_bedroom_flat_preset").state
    print(f"\nRESULT: during outage={during}, 60 s after recovery={after}")
    assert during == STATE_UNAVAILABLE and after != STATE_UNAVAILABLE


async def test_07_restart_while_cloud_down(hass, aioclient_mock, freezer):
    """HA restarts during an outage; integration must come back on its own."""
    cloud = split_king_one_processor(aioclient_mock)
    await add_bed(hass, SLEEPER_A)
    entry = entries(hass)[0]
    await hass.config_entries.async_unload(entry.entry_id)
    cloud.fail(endpoint="any", kind="status", status=503, count=1000)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    s1 = entry.state
    cloud.fail_rules.clear()
    await poll_for(hass, freezer, 180)
    print(f"\nRESULT: boot during outage -> {s1}; 3 min after cloud returns -> {entry.state}")
    assert entry.state is ConfigEntryState.LOADED


# --------------------------------------------------------------- commands
async def test_08_failed_press_gives_a_clear_error(hass, aioclient_mock):
    """A failed press should raise HomeAssistantError (clear message in the
    app / Google), not a raw Python exception ('Unknown error')."""
    cloud = split_king_one_processor(aioclient_mock)
    await add_bed(hass, SLEEPER_A)
    cloud.fail(endpoint="controls", kind="status", status=500, count=1, commands=[2])
    with pytest.raises(Exception) as ei:
        await press(hass, "button.master_bedroom_flat_preset")
    print(f"\nRESULT: raised {type(ei.value).__module__}.{type(ei.value).__name__}: {ei.value}")
    assert isinstance(ei.value, HomeAssistantError)


async def test_09_press_while_bed_offline_reports_failure(hass, aioclient_mock):
    """Bed unplugged / off Wi-Fi: a press must fail visibly, not 'succeed'."""
    cloud = split_king_one_processor(aioclient_mock)
    await add_bed(hass, SLEEPER_A)
    cloud.side_of(SLEEPER_A).head = 5000
    cloud.offline.add("PSN-A")
    raised = None
    try:
        await press(hass, "button.master_bedroom_flat_preset")
    except Exception as err:  # noqa: BLE001
        raised = err
    print(f"\nRESULT: cloud answered statusCode 28 PROCESSOR_OFFLINE; HA raised="
          f"{type(raised).__name__ if raised else None}; bed head still "
          f"{cloud.side_of(SLEEPER_A).head}")
    assert raised is not None


async def test_10_motor_stops_when_start_reply_times_out(hass, aioclient_mock, motor_holds):
    """Slow cloud: bed starts moving but the reply times out. The stop must
    still be sent."""
    cloud = split_king_one_processor(aioclient_mock)
    await add_bed(hass, SLEEPER_A)
    cloud.fail(endpoint="controls", kind="timeout_delivered", commands=[110])
    try:
        await hass.services.async_call("cover", "open_cover",
                                       {"entity_id": "cover.master_bedroom_head_elevation"},
                                       blocking=True)
    except Exception:  # noqa: BLE001
        pass
    sent = [c["command"] for c in cloud.commands(SLEEPER_A)]
    print(f"\nRESULT: commands sent {sent}; motors still running: {cloud.running_motors()}")
    assert not cloud.running_motors()


async def test_11_motor_stop_is_retried(hass, aioclient_mock, motor_holds):
    """If the stop command fails once, it should be retried."""
    cloud = split_king_one_processor(aioclient_mock)
    await add_bed(hass, SLEEPER_A)
    cloud.fail(endpoint="controls", kind="status", status=500, count=1, commands=[107])
    try:
        await hass.services.async_call("cover", "open_cover",
                                       {"entity_id": "cover.master_bedroom_head_elevation"},
                                       blocking=True)
    except Exception:  # noqa: BLE001
        pass
    sent = [c["command"] for c in cloud.commands(SLEEPER_A)]
    print(f"\nRESULT: commands sent {sent}; motors still running: {cloud.running_motors()}")
    assert not cloud.running_motors()


async def test_12_double_tap_and_up_down_race(hass, aioclient_mock, motor_holds):
    """Double-tap up, then up+down at once: nothing may be left running."""
    cloud = split_king_one_processor(aioclient_mock)
    await add_bed(hass, SLEEPER_A)
    cov = "cover.master_bedroom_head_elevation"
    await asyncio.gather(
        hass.services.async_call("cover", "open_cover", {"entity_id": cov}, blocking=True),
        hass.services.async_call("cover", "open_cover", {"entity_id": cov}, blocking=True),
    )
    await asyncio.gather(
        hass.services.async_call("cover", "open_cover", {"entity_id": cov}, blocking=True),
        hass.services.async_call("cover", "close_cover", {"entity_id": cov}, blocking=True),
    )
    sent = [c["command"] for c in cloud.commands(SLEEPER_A)]
    print(f"\nRESULT: commands {sent}; running after: {cloud.running_motors()}")
    assert not cloud.running_motors()


async def test_13_set_position_hold_time(hass, aioclient_mock, motor_holds):
    """No cover action may hold the motor (and the service call) open for
    long: Google gives up on slow actions after several seconds.

    v0.2.3's uncalibrated set_position held for up to the 45 s cap. With
    no sound calibration it was removed: set_cover_position must be
    refused without moving anything, and the nudges stay short."""
    cloud = split_king_one_processor(aioclient_mock)
    await add_bed(hass, SLEEPER_A)
    cov = "cover.master_bedroom_head_elevation"
    refused = None
    try:
        await hass.services.async_call("cover", "set_cover_position",
                                       {"entity_id": cov, "position": 100},
                                       blocking=True)
    except HomeAssistantError as err:
        refused = err
    moved = [c["command"] for c in cloud.commands(SLEEPER_A)]
    await hass.services.async_call("cover", "open_cover", {"entity_id": cov},
                                   blocking=True)
    print(f"\nRESULT: set_position -> "
          f"{type(refused).__name__ if refused else 'accepted'} "
          f"(commands sent {moved}); nudge holds {motor_holds}")
    assert refused is not None and moved == []
    assert motor_holds and max(motor_holds) <= 10


async def test_14_light_turn_off_with_stale_state(hass, aioclient_mock, freezer):
    """Light turned off with the remote; 10 s later someone taps 'off' in HA
    before the next poll. Result must be OFF."""
    cloud = split_king_one_processor(aioclient_mock)
    await add_bed(hass, SLEEPER_A)
    cloud.side_of(SLEEPER_A).light = True
    await advance(hass, freezer, 31)
    cloud.side_of(SLEEPER_A).light = False      # remote turned it off
    await advance(hass, freezer, 10)            # no poll yet
    await hass.services.async_call("light", "turn_off",
                                   {"entity_id": "light.master_bedroom_underbed_light"},
                                   blocking=True)
    print(f"\nRESULT: real light after 'turn off' = "
          f"{'ON' if cloud.side_of(SLEEPER_A).light else 'off'}")
    assert cloud.side_of(SLEEPER_A).light is False


async def test_15_massage_wedge_recovery(hass, aioclient_mock, freezer):
    """Emulate the reported wedge (massage wraps to off -> processor stuck,
    500s until unplugged). HA must show unavailable, then recover by itself
    after the power cycle without an HA restart."""
    cloud = split_king_one_processor(aioclient_mock)
    await add_bed(hass, SLEEPER_A)
    cloud.emulate_massage_wedge = True
    btn = "button.master_bedroom_head_massage_strength"
    errors = 0
    for _ in range(4):
        try:
            await press(hass, btn)
        except Exception:  # noqa: BLE001
            errors += 1
    await poll_for(hass, freezer, 60)
    wedged_state = hass.states.get("button.master_bedroom_flat_preset").state
    cloud.power_cycle("PSN-A")
    await poll_for(hass, freezer, 60)
    after = hass.states.get("button.master_bedroom_flat_preset").state
    print(f"\nRESULT: press errors={errors}; while wedged={wedged_state}; "
          f"after unplug/replug={after}")
    assert wedged_state == STATE_UNAVAILABLE and after != STATE_UNAVAILABLE


async def test_16_cloud_request_volume(hass, aioclient_mock, freezer):
    """Report how hard one side hits the cloud per day while idle."""
    cloud = split_king_one_processor(aioclient_mock)
    await add_bed(hass, SLEEPER_A)
    start = len(cloud.log)
    await poll_for(hass, freezer, 3600)
    by = {}
    for e in cloud.log[start:]:
        by[e["endpoint"]] = by.get(e["endpoint"], 0) + 1
    print(f"\nRESULT: one side, idle hour: {by}; ~{sum(by.values())*24}/day")


async def test_17_poll_interval_is_configurable(hass, aioclient_mock, freezer):
    """The options flow sets the poll interval (default 30 s); saving it
    takes effect without a restart."""
    cloud = split_king_one_processor(aioclient_mock)
    await add_bed(hass, SLEEPER_A)
    entry = entries(hass)[0]

    def polls():
        return len([e for e in cloud.log
                    if e["endpoint"] == "controls" and e["command"] == 500])

    n0 = polls()
    await poll_for(hass, freezer, 600)
    default_polls = polls() - n0

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    shown = flow["data_schema"]({})  # the form's default
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"scan_interval": 120})
    await hass.async_block_till_done()
    n1 = polls()
    await poll_for(hass, freezer, 600)
    slow_polls = polls() - n1
    print(f"\nRESULT: form default={shown}; options flow -> {result['type']}; "
          f"polls in 10 min: default {default_polls}, at 120 s {slow_polls}")
    assert shown == {"scan_interval": 30}
    assert result["type"] == "create_entry"
    assert entry.state is ConfigEntryState.LOADED
    assert 19 <= default_polls <= 21 and 4 <= slow_polls <= 6
