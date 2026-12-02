"""Cover and button platform logic tests.

Also an import test: importing every platform module under stubs that
mirror the real HA API is what guards against referencing HA attributes
that do not exist (see the conftest stub-fidelity note — cover.py's
CoverEntityFeature.STOP_COVER incident, 2026-10-26).
"""
import asyncio

import pytest

from tempur_sleeptracker_ai import button, cover
from tempur_sleeptracker_ai.const import ACTUATOR_NUDGE_SECS

from conftest import FakeApi, FakeCoordinator, make_entry


def run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------------------
# Head cover (ticks set to 10/deg so max travel = 600 pulses)
# ---------------------------------------------------------------------------
@pytest.fixture()
def head():
    api = FakeApi()
    coord = FakeCoordinator({"head_pulse": 0, "online": True})
    entity = cover.TempurPedicHeadCover(coord, api, make_entry({"head_ticks_per_degree": 10.0}))
    return entity, api, coord


def test_head_position_mapping(head):
    entity, _, coord = head
    assert entity.current_cover_position == 0
    coord.data["head_pulse"] = 300
    assert entity.current_cover_position == 50
    coord.data["head_pulse"] = 999999  # past max clamps to 100
    assert entity.current_cover_position == 100


def test_head_open_close_dispatch(head):
    entity, api, _ = head
    run(entity.async_open_cover())
    run(entity.async_close_cover())
    assert api.calls == [
        ("head_up", ACTUATOR_NUDGE_SECS),
        ("head_down", ACTUATOR_NUDGE_SECS),
    ]


def test_no_cover_advertises_set_position(head, foot, lumbar):
    """SET_POSITION was removed (2026-12-01): the hold time came from an
    estimated pulse rate and an assumed full travel, with no timed
    measurement behind either. Covers keep open/close nudges only."""
    from homeassistant.components.cover import CoverEntityFeature

    for entity, _, _ in (head, foot, lumbar):
        assert not (entity._attr_supported_features & CoverEntityFeature.SET_POSITION)


def test_no_cover_advertises_stop_feature(head, foot, lumbar):
    """The stop button was removed (2026-10-27): every move is a
    self-stopping nudge, so the button only ever appeared to do nothing.
    The covers must not advertise STOP. (The API still sends protocol
    stops at the end of each actuation — that's separate, and stays.)"""
    from homeassistant.components.cover import CoverEntityFeature

    for entity, _, _ in (head, foot, lumbar):
        assert not (entity._attr_supported_features & CoverEntityFeature.STOP)


# ---------------------------------------------------------------------------
# Foot cover (ticks 10/deg, max travel = 450 pulses)
# ---------------------------------------------------------------------------
@pytest.fixture()
def foot():
    api = FakeApi()
    coord = FakeCoordinator({"foot_pulse": 0, "online": True})
    entity = cover.TempurPedicFootCover(coord, api, make_entry({"foot_ticks_per_degree": 10.0}))
    return entity, api, coord


def test_foot_open_close_dispatch(foot):
    entity, api, _ = foot
    run(entity.async_open_cover())
    run(entity.async_close_cover())
    assert api.calls == [
        ("foot_up", ACTUATOR_NUDGE_SECS),
        ("foot_down", ACTUATOR_NUDGE_SECS),
    ]


# ---------------------------------------------------------------------------
# Lumbar cover (arrows only — no position until max travel is measured)
# ---------------------------------------------------------------------------
@pytest.fixture()
def lumbar():
    api = FakeApi()
    coord = FakeCoordinator({"lumbar_pulse": 0, "online": True})
    entity = cover.TempurPedicLumbarCover(coord, api, make_entry())
    return entity, api, coord


def test_lumbar_open_close_dispatch(lumbar):
    entity, api, _ = lumbar
    run(entity.async_open_cover())
    run(entity.async_close_cover())
    assert api.calls == [
        ("lumbar_up", ACTUATOR_NUDGE_SECS),
        ("lumbar_down", ACTUATOR_NUDGE_SECS),
    ]


def test_lumbar_cover_has_no_position(lumbar):
    """No SET_POSITION and no position value: lumbar max travel in pulses
    has never been measured, and inventing it would repeat the original
    actuator bug in percentage form."""
    from homeassistant.components.cover import CoverEntityFeature

    entity, _, _ = lumbar
    assert entity.current_cover_position is None
    assert entity.is_closed is None
    assert entity._attr_supported_features & CoverEntityFeature.OPEN
    assert entity._attr_supported_features & CoverEntityFeature.CLOSE
    assert not (entity._attr_supported_features & CoverEntityFeature.SET_POSITION)


def test_nudge_buttons_removed():
    """All three motors are cover-only controls (up/down arrows on
    the cover). The head/foot nudge buttons were removed 2026-10-26 and
    the lumbar pair 2026-10-27, all as duplicates — if one comes back,
    the device page grows another control for the same motor again."""
    for cls_name in (
        "TempurPedicHeadUpButton",
        "TempurPedicHeadDownButton",
        "TempurPedicFootUpButton",
        "TempurPedicFootDownButton",
        "TempurPedicLumbarUpButton",
        "TempurPedicLumbarDownButton",
    ):
        assert not hasattr(button, cls_name), cls_name


def test_number_platform_not_enabled():
    """The number sliders duplicated the covers (same names AND the same
    unique_ids, *_head_elevation / *_foot_elevation). The platform was
    removed 2026-10-26; it must not be re-enabled."""
    from homeassistant.const import Platform

    from tempur_sleeptracker_ai.const import PLATFORMS

    assert Platform.NUMBER not in PLATFORMS
    assert Platform.COVER in PLATFORMS
    assert Platform.BUTTON in PLATFORMS


def test_platform_modules_import():
    """Every platform module must import cleanly (stub API = real HA names)."""
    import tempur_sleeptracker_ai.api  # noqa: F401
    import tempur_sleeptracker_ai.button  # noqa: F401
    import tempur_sleeptracker_ai.const  # noqa: F401
    import tempur_sleeptracker_ai.cover  # noqa: F401
    import tempur_sleeptracker_ai.entity  # noqa: F401
    import tempur_sleeptracker_ai.sensor  # noqa: F401


def test_no_duplicate_class_definitions():
    """No top-level class may be defined twice in an integration module.

    button.py once defined FlatPreset / ZeroG / StopWindDown /
    RefreshStatus twice; the second definition silently shadowed the
    first, so edits to the first copy would have done nothing at
    runtime. Runtime imports cannot see this — parse the source AST.
    Removed 2026-10-27; guard against it returning in any module.
    """
    import ast
    from collections import Counter
    from pathlib import Path

    # Locate the package from this test file's location: the stub package
    # module used in these tests has no __file__ of its own.
    pkg_dir = (
        Path(__file__).resolve().parents[1]
        / "custom_components"
        / "tempur_sleeptracker_ai"
    )
    for path in sorted(pkg_dir.glob("*.py")):
        tree = ast.parse(path.read_text())
        names = [n.name for n in tree.body if isinstance(n, ast.ClassDef)]
        dupes = [name for name, count in Counter(names).items() if count > 1]
        assert not dupes, f"{path.name} defines classes more than once: {dupes}"
