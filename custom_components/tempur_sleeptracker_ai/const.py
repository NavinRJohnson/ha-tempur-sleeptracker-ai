"""Constants for the Tempur-Pedic Sleeptracker-AI integration."""
from homeassistant.const import Platform

DOMAIN = "tempur_sleeptracker_ai"
MANUFACTURER = "Tempur-Pedic"

PLATFORMS: list[Platform] = [
    Platform.COVER,
    Platform.LIGHT,
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.SELECT,
    Platform.BUTTON,
]

# API Endpoints
AUTH_URL = "https://auth.tsi.sleeptracker.com/v1/app/user/session"
ENDPOINT_BASE_CONTROLS = "https://app.tsi.sleeptracker.com/actrack-client/v2/fpcsiot/processor/adjustableBaseControls"
ENDPOINT_GET_BY_TYPE = "https://app.tsi.sleeptracker.com/actrack-client/v2/fpcsiot/processor/getByType"
ENDPOINT_GET_ACTIVE = "https://app.tsi.sleeptracker.com/actrack-client/v2/fpcsiot/processor/getActiveSleeptracker"
ENDPOINT_WEBUI = "https://app.tsi.sleeptracker.com/actrack-client/v2/actrack/webui"

# Client Identifiers
CLIENT_ID = "sleeptracker-android-tsi"
CLIENT_VERSION = "H-3.6.2"

# Bed Control Commands
# START and STOP are different commands — a STOP is NOT the opposite
# direction. Each actuator has two start commands (up/down) and ONE stop
# command that halts it regardless of which way it is moving:
#
#   Actuator   Up (start)   Down (start)   Stop
#   --------   ----------   ------------   ----
#   Head          110           111        107
#   Foot          112           113        108
#   Lumbar        114           115        106
#
# Verified 2026-10-26. The previous code conflated stop with down
# (CMD_HEAD_DOWN was 107 and CMD_FOOT_DOWN was 108 — both are actually
# the stop commands), so every "down" movement started with a stop,
# did nothing, and then ended by sending the UP start command.
CMD_HEAD_UP   = 110
CMD_HEAD_DOWN = 111
CMD_HEAD_STOP = 107

CMD_FOOT_UP   = 112
CMD_FOOT_DOWN = 113
CMD_FOOT_STOP = 108

CMD_LUMBAR_UP   = 114
CMD_LUMBAR_DOWN = 115
CMD_LUMBAR_STOP = 106

# Other commands
#
# Preset commands (verified from app captures, 2026-10-27):
#   0 Zero-G | 2 Flat | 3 TV-in-Bed | 4 QuietMode | 6 Favorite 1 | 9 Favorite 2
# (The Sleeptracker app itself labels the two saved slots "Favourite 1/2";
#  this integration uses the US spelling.)
# Codes 1, 5, 7 and 8 are unassigned as far as we know — do not guess them.
CMD_PRESET_ZERO_G     = 0
CMD_PRESET_FLAT       = 2
CMD_PRESET_TV         = 3
CMD_PRESET_QUIET_MODE = 4
CMD_PRESET_FAVORITE_1 = 6
CMD_PRESET_FAVORITE_2 = 9
CMD_TOGGLE_LIGHT   = 230
CMD_POLL_STATUS    = 500

# Massage commands (verified from app captures, 2026-10-27).
# Every captured massage command carried massageAdjustment = 1.
#   210: head zone strength step — cycles off -> 4 -> 6 -> 8 -> off
#        (wrap past max verified by capture, 2026-10-27)
#   211: foot zone strength step (+2 per press; presumed same cycle)
#   212: Wave Form 28 Hz — resets both zones to strength 4, pattern 0,
#        and restarts the 30-minute massage timer
#   213: Wave Form 40 Hz — same, at 40 Hz
#   226: cycle Wave Form pattern (snapshot pattern went 1 -> 2 -> 3)
CMD_MASSAGE_HEAD_STRENGTH = 210
CMD_MASSAGE_FOOT_STRENGTH = 211
CMD_MASSAGE_FREQ_28HZ     = 212
CMD_MASSAGE_FREQ_40HZ     = 213
CMD_MASSAGE_CYCLE_PATTERN = 226
MASSAGE_ADJUSTMENT_ACTIVE = 1

# Wind Down Program Definitions
CMD_STOP_WIND_DOWN = 31
WIND_DOWN_PROGRAMS = {
    "Prepare for Sleep": {"command": 22, "mode_id": 32},
    "Destress in Bed":   {"command": 21, "mode_id": 17},
}

WIND_DOWN_MODES = {
    0:  "Off",
    17: "Destress in Bed",
    32: "Prepare for Sleep",
}

# Actuator timing
# The Sleeptracker base uses a press-and-hold protocol: send the movement command
# to start the motor, then send that actuator's dedicated stop command to halt it.
ACTUATOR_NUDGE_SECS: float = 1.5        # seconds to hold for a plain open/close press
# Calibrated 2026-10-26 from an observed head move: 494 -> 565 pulses
# (71 pulses) in a ~1 second window, i.e. ~71 pulses/sec — not the
# 200/sec originally estimated, which made set_position holds ~2.8x
# too short. Foot rate is assumed the same until a foot move is
# measured the same way. If the observed window was actually the full
# 1.5s nudge, the true rate is ~47/sec and this needs revisiting.
ACTUATOR_PULSES_PER_SEC: float = 71.0
# Not used since set_position was removed (2026-12-01), and known to be
# wrong: a later live measurement (2026-12-01) saw ~2-3 s of head-down
# from the remote move 1,440 pulses, i.e. ~480-720 pulses/sec, 7-10x
# this value. Do not base any timed movement on it. Before re-adding
# set_position, time a full-travel move (flat -> max) for head and foot.
# A failed stop leaves the motor running to the end of its travel, so the
# stop is retried. Each attempt has its own 15 s request timeout.
STOP_ATTEMPTS: int = 3
STOP_RETRY_DELAY_SECS: float = 0.5

# Authentication
# After a 401/403 forces a fresh login, a further 401/403 within this
# window is treated as transient rather than logging in again, so a
# persistent rejection can't turn into a login on every poll.
FORCED_LOGIN_MIN_INTERVAL_SECS: float = 300.0
# Refresh a token this long before it expires. Tokens last 300 s
# (observed live, 2026-12-01), so the margin must stay well below that.
# 30 s covers one request's 15 s timeout with room to spare.
TOKEN_REFRESH_MARGIN_SECS: int = 30
# expirationTimeSecs is an absolute epoch time in seconds (observed live,
# 2026-12-01). Normalized defensively anyway: below 1e9 (2001-09-09) it
# can only be a lifetime; at or above 1e12 it is epoch milliseconds.
EPOCH_THRESHOLD_SECS: int = 1_000_000_000
EPOCH_MILLIS_THRESHOLD: int = 1_000_000_000_000

# Polling (options flow). Default unchanged from the original fixed 30 s.
DEFAULT_SCAN_INTERVAL_SECS: int = 30
MIN_SCAN_INTERVAL_SECS: int = 10
MAX_SCAN_INTERVAL_SECS: int = 3600

# Configuration Keys
CONF_DEVICE_ID        = "device_id"
CONF_PROCESSOR_SERIAL = "processor_serial"
CONF_BED_NAME         = "bed_name"
CONF_MODEL            = "model"
CONF_HEAD_TICKS       = "head_ticks_per_degree"
CONF_FOOT_TICKS       = "foot_ticks_per_degree"

