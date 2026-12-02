"""A stateful fake of the Sleeptracker-AI cloud, for sandbox testing only.

It answers the four endpoints the integration calls (auth, getByType,
adjustableBaseControls, webui) and keeps per-side bed state so tests can
check what the bed would actually have done. Behaviour is modelled on
what the integration's own comments and the smartbed-mqtt project say
about the real cloud; it is NOT the real cloud. Where the real behaviour
is unknown, the knob is exposed so a test can try each possibility.
"""
from __future__ import annotations

import base64
import time
from dataclasses import dataclass, field
from http import HTTPStatus
from typing import Any

from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMockResponse,
)
from yarl import URL

AUTH_URL = "https://auth.tsi.sleeptracker.com/v1/app/user/session"
BASE = "https://app.tsi.sleeptracker.com/actrack-client/v2"
CONTROLS_URL = BASE + "/fpcsiot/processor/adjustableBaseControls"
GETBYTYPE_URL = BASE + "/fpcsiot/processor/getByType"
WEBUI_URL = BASE + "/actrack/webui"

MOTOR_START = {110: ("head", 1), 111: ("head", -1), 112: ("foot", 1),
               113: ("foot", -1), 114: ("lumbar", 1), 115: ("lumbar", -1)}
MOTOR_STOP = {107: "head", 108: "foot", 106: "lumbar"}
PRESET_POSITIONS = {  # (head pulses, foot pulses) the base drives to
    0: (3000, 4000),   # Zero-G
    2: (0, 0),         # Flat
    3: (8000, 2000),   # TV
    4: (2800, 0),      # Quiet Mode
    6: (5000, 1000),   # Favorite 1
    9: (6000, 3000),   # Favorite 2
}
STRENGTH_CYCLE = [0, 4, 6, 8]


@dataclass
class Side:
    head: int = 0
    foot: int = 0
    light: bool = False
    head_massage: int = 0
    foot_massage: int = 0
    running: dict[str, int] = field(default_factory=dict)  # motor -> direction


class FakeCloud:
    """Fake Sleeptracker cloud wired into HA's aiohttp client mocker."""

    def __init__(self, mocker, *, accounts, processors,
                 expiration: str = "absolute", ttl: int = 3600,
                 snapshot_order=(0, 1)) -> None:
        # accounts: {email: {"password": str, "side": int, "processor": serial}}
        # processors: {serial: {"id": int, "name": str, "sides": [ints]}}
        self.mocker = mocker
        self.accounts = accounts
        self.processors = processors
        self.expiration = expiration  # "absolute" epoch or "relative" TTL
        self.ttl = ttl
        self.snapshot_order = snapshot_order
        self.sides = {(serial, s): Side() for serial, p in processors.items()
                      for s in p["sides"]}
        self.tokens: dict[str, tuple[str, float]] = {}
        self.log: list[dict[str, Any]] = []
        self.fail_rules: list[dict[str, Any]] = []
        self.offline: set[str] = set()
        self.wedged: set[str] = set()
        self.emulate_massage_wedge = False
        self._seq = 0
        for url in (AUTH_URL, CONTROLS_URL, GETBYTYPE_URL, WEBUI_URL):
            mocker.post(url, side_effect=self._handle)

    # ------------------------------------------------------------ helpers
    def fail(self, endpoint="controls", kind="status", status=500, count=1,
             commands=None):
        """Queue a failure.

        kind: "status" -> HTTP error; "timeout" -> request never reaches the
        bed and times out; "timeout_delivered" -> the bed DOES act on it but
        the HTTP reply times out (slow cloud).
        """
        self.fail_rules.append(dict(endpoint=endpoint, kind=kind, status=status,
                                    count=count, commands=commands))

    def power_cycle(self, serial):
        self.wedged.discard(serial)

    def side_of(self, email):
        a = self.accounts[email]
        return self.sides[(a["processor"], a["side"])]

    def logins(self, email=None):
        return [e for e in self.log if e["endpoint"] == "auth"
                and (email is None or e["email"] == email)]

    def commands(self, email=None, include_polls=False):
        return [e for e in self.log if e["endpoint"] == "controls"
                and (include_polls or e["command"] != 500)
                and (email is None or e["email"] == email)]

    def running_motors(self):
        return {(k, m): d for k, s in self.sides.items() for m, d in s.running.items()}

    def _headers(self):
        return self.mocker.mock_calls[-1][3] or {}

    def _resp(self, url, status=HTTPStatus.OK, json=None):
        return AiohttpClientMockResponse("post", URL(url), status=status, json=json)

    def _match_fail(self, endpoint, command):
        for rule in self.fail_rules:
            if rule["count"] <= 0:
                continue
            if rule["endpoint"] not in (endpoint, "any"):
                continue
            if rule["commands"] is not None and command not in rule["commands"]:
                continue
            rule["count"] -= 1
            return rule
        return None

    # ----------------------------------------------------------- dispatch
    async def _handle(self, method, url, data):
        headers = self._headers()
        url = str(url)
        endpoint = {AUTH_URL: "auth", CONTROLS_URL: "controls",
                    GETBYTYPE_URL: "getbytype", WEBUI_URL: "webui"}[url]
        command = (data or {}).get("bedControlCommand")
        entry = {"t": time.time(), "endpoint": endpoint, "command": command,
                 "email": None, "payload": data}
        self.log.append(entry)

        rule = self._match_fail(endpoint, command)
        if rule and rule["kind"] == "timeout":
            raise TimeoutError
        if rule and rule["kind"] == "status":
            return self._resp(url, status=rule["status"], json={"statusCode": 99})

        if endpoint == "auth":
            return self._auth(url, headers, entry)

        email = self._bearer_email(headers)
        entry["email"] = email
        if email is None:
            return self._resp(url, status=HTTPStatus.UNAUTHORIZED, json={})

        if endpoint == "getbytype":
            return self._resp(url, json={"statusCode": 0,
                                         "deviceList": [self._device(email)]})
        if endpoint == "webui":
            return self._resp(url, json={"summary": {
                "sleepsDailySummary": {"sleepSummaryDailyDetails": []},
                "currentRecordingStatus": False}})

        result = self._controls(url, email, data)
        if rule and rule["kind"] == "timeout_delivered":
            raise TimeoutError  # the bed acted, but the reply never came back
        return result

    def _auth(self, url, headers, entry):
        raw = headers.get("Authorization", "")
        try:
            email, password = base64.b64decode(raw.split(" ", 1)[1]).decode().split(":", 1)
        except Exception:  # noqa: BLE001
            return self._resp(url, status=HTTPStatus.UNAUTHORIZED, json={})
        entry["email"] = email
        acct = self.accounts.get(email)
        if not acct or acct["password"] != password:
            return self._resp(url, status=HTTPStatus.UNAUTHORIZED, json={})
        self._seq += 1
        token = f"tok-{self._seq}"
        expires = time.time() + self.ttl
        self.tokens[token] = (email, expires)
        exp_field = int(expires) if self.expiration == "absolute" else self.ttl
        return self._resp(url, json={"statusCode": 0, "token": token,
                                     "expirationTimeSecs": exp_field,
                                     "userIDToken": f"uid-{email}"})

    def _bearer_email(self, headers):
        raw = headers.get("Authorization", "")
        if not raw.startswith("Bearer "):
            return None
        tok = self.tokens.get(raw[7:])
        if not tok or tok[1] < time.time():
            return None
        return tok[0]

    def _device(self, email):
        serial = self.accounts[email]["processor"]
        p = self.processors[serial]
        return {"deviceID": p["id"], "sleeptrackerProcessorID": p["id"],
                "processorSerialNumber": serial, "name": p["name"],
                "active": True, "macAddress": f"AA:BB:CC:00:00:{p['id'] % 100:02d}",
                "powerBase": {"modelDescription": "TEMPUR-Ergo ProSmart",
                              "headAngleTicksPerDegree": 234.0,
                              "footAngleTicksPerDegree": 306.0}}

    def _controls(self, url, email, data):
        acct = self.accounts[email]
        serial = acct["processor"]
        side = self.sides[(serial, acct["side"])]
        cmd = data.get("bedControlCommand")

        if serial in self.wedged:
            return self._resp(url, status=HTTPStatus.INTERNAL_SERVER_ERROR,
                              json={"statusCode": 500})
        if serial in self.offline:
            # Real cloud reply for an offline processor is unknown; model it as
            # HTTP 200 with a non-zero statusCode, which is what smartbed-mqtt
            # treats as an error.
            return self._resp(url, json={"statusCode": 28,
                                         "statusMessage": "PROCESSOR_OFFLINE",
                                         "body": {"connectionStatus": "offline",
                                                  "snapshots": []}})

        if cmd in MOTOR_START:
            motor, direction = MOTOR_START[cmd]
            side.running[motor] = direction
        elif cmd in MOTOR_STOP:
            side.running.pop(MOTOR_STOP[cmd], None)
        elif cmd in PRESET_POSITIONS:
            side.head, side.foot = PRESET_POSITIONS[cmd]
        elif cmd == 230:
            side.light = not side.light
        elif cmd in (210, 211):
            attr = "head_massage" if cmd == 210 else "foot_massage"
            cur = getattr(side, attr)
            nxt = STRENGTH_CYCLE[(STRENGTH_CYCLE.index(cur) + 1) % 4]
            setattr(side, attr, nxt)
            if self.emulate_massage_wedge and nxt == 0:
                self.wedged.add(serial)

        body = {"connectionStatus": "online", "snapshots": self._snapshots(serial),
                "invariants": [{"type": "controller", "model": "fake",
                                "memorySlots": 2,
                                "roster": {"motors": {"head": True, "foot": True,
                                                      "lumbar": True},
                                           "massage": {"head": True, "foot": True}}}]}
        return self._resp(url, json={"statusCode": 0, "statusMessage": "OK",
                                     "body": body})

    def _snapshots(self, serial):
        out = []
        for s in self.snapshot_order:
            if (serial, s) not in self.sides:
                continue
            st = self.sides[(serial, s)]
            out.append({
                "side": s,
                "head": {"motor": {"pulseCount": st.head},
                         "massage": {"active": st.head_massage > 0,
                                     "strength": st.head_massage}},
                "foot": {"motor": {"pulseCount": st.foot},
                         "massage": {"active": st.foot_massage > 0,
                                     "strength": st.foot_massage}},
                "lumbar": {"motor": {"pulseCount": 0}},
                "panelLightOn": st.light, "safetyLightOn": False,
                "busyWithCommand": bool(st.running),
                "windDownMode": 0, "massagePattern": 0,
            })
        return out
