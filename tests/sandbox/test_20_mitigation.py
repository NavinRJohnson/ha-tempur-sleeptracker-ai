"""Can HA's own 'disable polling' option cut cloud traffic without a fork?"""
from homeassistant.setup import async_setup_component

from .conftest import SLEEPER_A, add_bed, poll_for, split_king_one_processor


async def test_polling_disabled_presets_still_work(hass, aioclient_mock, freezer):
    await async_setup_component(hass, "homeassistant", {})
    cloud = split_king_one_processor(aioclient_mock)
    await add_bed(hass, SLEEPER_A)
    entry = hass.config_entries.async_entries("tempur_sleeptracker_ai")[0]
    hass.config_entries.async_update_entry(entry, pref_disable_polling=True)
    await hass.async_block_till_done()  # integration's update listener reloads it
    start = len(cloud.log)
    await poll_for(hass, freezer, 3600)
    idle = len(cloud.log) - start
    cloud.side_of(SLEEPER_A).head = 5000
    await hass.services.async_call("button", "press",
        {"entity_id": "button.master_bedroom_flat_preset"}, blocking=True)
    # a 5-minute refresh, as an automation would do it
    await hass.services.async_call("homeassistant", "update_entity",
        {"entity_id": "sensor.master_bedroom_head_angle"}, blocking=True)
    await hass.async_block_till_done()
    print(f"\nRESULT: polling off -> {idle} cloud calls in an idle hour; "
          f"Flat still worked (head={cloud.side_of(SLEEPER_A).head}); "
          f"manual refresh ok, angle={hass.states.get('sensor.master_bedroom_head_angle').state}")
    assert idle == 0 and cloud.side_of(SLEEPER_A).head == 0


async def test_reload_watchdog_revives_after_auth_glitch(hass, aioclient_mock, freezer):
    """After the 403 blip kills polling, does a config-entry reload (which an
    automation can do) bring it back without re-typing the password?"""
    await async_setup_component(hass, "homeassistant", {})
    cloud = split_king_one_processor(aioclient_mock)
    await add_bed(hass, SLEEPER_A)
    entry = hass.config_entries.async_entries("tempur_sleeptracker_ai")[0]
    cloud.fail(endpoint="controls", kind="status", status=403, count=2)
    await poll_for(hass, freezer, 300)
    dead = hass.states.get("button.master_bedroom_flat_preset").state
    await hass.services.async_call("homeassistant", "reload_config_entry",
                                   {"entry_id": entry.entry_id}, blocking=True)
    await hass.async_block_till_done()
    n0 = len(cloud.log)
    await poll_for(hass, freezer, 120)
    alive = hass.states.get("button.master_bedroom_flat_preset").state
    flows = [f["context"]["source"] for f in hass.config_entries.flow.async_progress()]
    print(f"\nRESULT: after blip={dead}; after reload={alive}; polls in next 2 min="
          f"{len(cloud.log)-n0}; leftover flows={flows}")
    assert alive != "unavailable" and len(cloud.log) > n0
