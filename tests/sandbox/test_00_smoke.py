"""Smoke test: one side sets up and a preset reaches the right side."""
from homeassistant.config_entries import ConfigEntryState

from .conftest import SLEEPER_A, add_bed, eid, split_king_one_processor


async def test_setup_and_flat(hass, aioclient_mock, freezer):
    cloud = split_king_one_processor(aioclient_mock)
    result = await add_bed(hass, SLEEPER_A)
    assert result["type"] == "create_entry", result

    entry = hass.config_entries.async_entries("tempur_sleeptracker_ai")[0]
    assert entry.state is ConfigEntryState.LOADED

    states = [s for s in hass.states.async_all()
              if s.entity_id.split(".")[1].startswith("master_bedroom")]
    print("\nENTITIES:", len(states))
    for s in sorted(states, key=lambda s: s.entity_id):
        print(f"  {s.entity_id} = {s.state}")

    cloud.side_of(SLEEPER_A).head = 5000
    flat = eid(hass, "button", "PSN-A_preset_flat")
    await hass.services.async_call("button", "press", {"entity_id": flat}, blocking=True)
    await hass.async_block_till_done()
    assert cloud.side_of(SLEEPER_A).head == 0
    assert [c["command"] for c in cloud.commands(SLEEPER_A)] == [2]
