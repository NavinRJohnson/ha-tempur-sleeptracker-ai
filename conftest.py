"""Root pytest config.

tests/sandbox/ runs against a real Home Assistant core (Linux, Python
3.14, pytest-homeassistant-custom-component) and must not be collected
by the default stub-based run (`python -m pytest`), which has no HA
installed. Run the sandbox on its own; see tests/sandbox/README.md.
"""
collect_ignore = ["tests/sandbox"]
