# Sandbox: real HA core + fake Sleeptracker cloud

Behaviour tests that run the integration inside a real Home Assistant core
(via `pytest-homeassistant-custom-component`) against `fake_cloud.py`, a
stateful fake of the four cloud endpoints the integration calls. The fake
keeps per-side bed state (motor running, pulses, light, massage) so a test
can check what the bed would actually have done, and it can inject
failures: HTTP errors, timeouts before or after the bed acted, an offline
processor, and the reported massage wedge.

The fake is modelled on the integration's own comments and on the
smartbed-mqtt project, not on captures of the real cloud. Where real
behaviour is unknown there is a knob (`expiration`, `snapshot_order`,
the offline reply).

## Running it

Linux or WSL, Python 3.14. The newest harness on PyPI (0.13.375) pins
HA 2026.10.4; it can't load 2026.11.x.

```bash
uv venv --python 3.14 ~/venvs/tempur-sbx
uv pip install --python ~/venvs/tempur-sbx/bin/python \
    pytest-homeassistant-custom-component==0.13.375
tests/sandbox/run.sh            # from the repo root
```

The default `python -m pytest` run (the stub-based suite in `tests/`)
skips this directory: see the root `conftest.py`.

## Scenarios

`test_10_scenarios.py` asserts what a reliable integration should do;
each test prints a `RESULT:` line. `test_20_mitigation.py` checks HA-side
mitigations (polling off, reload watchdog). Split-king tests (01, 03) need
facts from a live pilot and are expected to fail until per-side support
lands.
