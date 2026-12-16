# Lares Home Display

Lares Home Display is a context-aware E-Ink interface for smart homes.
Instead of showing every sensor, it decides what is worth seeing.

Part of **Lares**, a local household intelligence and adaptive environment system.
A household state paper: **what is happening, what the system is doing, and why**.
Designed for a glance, with no device controls, browser dashboard or endless feed.

**Context-aware · E-Ink native · Home Assistant · Local-first · AI optional · Adaptive layout**

## Status

v0.1.5 implements HA reads, HomeState, rule-based insights, adaptive blocks, refresh
policy, offline recovery and an **800×480 mode-1** Pillow renderer. PNG and HTTP raw
frame output work without an LLM, database, cloud or display hardware.

Try it with synthetic data using the [demo](#demo-mode). The Python server provides the display frames. Firmware is separate.

Whole-home temperature/humidity ranges identify the warmest and most humid rooms,
including unoccupied areas. Coverage counts distinguish missing readings from zero.
Home Check highlights lights in unoccupied rooms and curtains not fully closed.
Its light/curtain totals cover only configured room entities, not every HA fixture.
If a row has only one card, it expands across the page; expired schedules leave
no empty half-column. Normal information still yields to alerts and insights.

**Reference display** · 800×480 monochrome E-Ink with an ESP32 client. See [hardware](docs/HARDWARE.md) and [verification](docs/ACCEPTANCE.md).

## Screenshots

Generated 800×480 black/white images, using **synthetic data**:

![Normal household state](docs/images/normal.png)

| Critical alert | Last valid state while offline |
| --- | --- |
| ![Alert](docs/images/alert.png) | ![Offline](docs/images/offline.png) |

Critical alerts replace less important content. Offline data remains visible with
its age. The header time is the render time, not a continuously updated clock.

## Architecture

```text
Sensors / Camera / HA
          ↓ read-only snapshot + state_changed
Entity mapping → HomeState → last valid JSON cache
                     ↓
          InsightEngine (rules)
                     ↓
          Block candidates P0 → P3
                     ↓
     LayoutEngine + RefreshPolicy
                     ↓
    Pillow → 800×480 1-bit PNG / raw frame
                     ↓
           HTTP → ESP32 → E-Ink
                 existing driver + OTA
```

Renderer reads only HomeState. Entity IDs are configuration data. The HA client
authenticates, reads and subscribes; it never calls device-control services.
Insights provide text/evidence/expiry, never automation commands. Optional LLM
summarization is future work. See [design decisions](docs/ARCHITECTURE.md).

## Hardware

Target: the existing 7.5-inch **800×480 black/white** screen, one bit per pixel.
Rendering uses its native dimensions, not a downscaled 960×640 image.

The server writes a 48,000-byte frame and a SHA-256 manifest. The [display client](docs/HARDWARE.md) must verify both before refreshing.

## Installation

Python **3.11+**:

```sh
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# PowerShell: .\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

The package includes portable default configuration. An installed wheel can run
demo mode outside this repository without system fonts or HA.

## Demo mode

```sh
python -m lares_display --demo --preview
python render_preview.py
# Also: lares-display --demo --preview
python -m lares_display --demo --preview --scenario alert --output-dir output/alert
python -m lares_display --demo --preview --scenario offline --output-dir output/offline
python -m lares_display --demo --preview --scenario temperature
python -m lares_display --demo --serve --port 8090
```

Output: **`output/preview.png`**, exactly **800×480**, Pillow mode **`1`**; plus
`latest.json` and an immutable **48,000-byte** frame. No hardware/HA required.
With `--serve`, open `http://localhost:8090/api/frame` for the PNG.
The demo is explicitly marked as simulated data. One-shot demos use a fixed date
for reproducible images; a served demo starts at the current time.

## Configuration

```sh
cp .env.example .env
cp config/entities.example.yaml config/entities.local.yaml
# PowerShell uses Copy-Item instead of cp.
```

Edit the ignored local files. Environment variables take precedence over `.env`.
All example IDs are synthetic; real household IDs belong only in the local mapping.

| Environment variable | Purpose |
| --- | --- |
| `HA_URL` | HTTP(S) base URL, without embedded credentials |
| `HA_TOKEN` | HA long-lived access token |
| `HA_TRANSPORT` | `auto`, `websocket` or `rest` |
| `LARES_ENTITIES` | Local entity mapping path |
| `LARES_FONT_REGULAR`, `LARES_FONT_BOLD` | Optional TTF/OTF paths |
| `LARES_API_TOKEN` | Optional bearer token for all HTTP endpoints |

Configuration files: `display.yaml` (geometry/timezone/fonts/hardware),
`refresh.yaml` (cadence/debounce/full refresh) and `insight.yaml` (rule thresholds).
Paths can be overridden with `--config-dir`, `--entities`, `--env-file`,
`--output-dir`. Restart after configuration changes.

For the Chinese household overview, set `layout: dense` and `gap: 6` in
`display.yaml`. It shows a home average temperature and humidity, each calculated
independently from valid mapped room readings. Room presence, per-room readings
and illuminance are omitted. Active appliances, lighting and upcoming items fill
the remaining space; maintenance stays in a quiet bottom band. Sections reflow
with their content. `layout: cards` retains the earlier presentation.

Set `display.timezone` to an IANA zone such as `Asia/Shanghai`; default UTC.
Calendar times without offsets use this zone. HA timestamps with offsets retain them.

### Entity mapping

```yaml
entities:
  outdoor_lux: {entity: sensor.example_outdoor_lux}
rooms:
  study:
    label: Study
    presence: {entity: binary_sensor.example_study_presence}
    lux: {entity: sensor.example_study_lux}
    target_lux: {value: 400}
    light: {entity: light.example_study_main}
alerts:
  - key: water
    entity: binary_sensor.example_water
    text: Water detected near the utility room.
    priority: 0
```

Bindings support entity + optional attribute, or constant value. Rooms can include
temperature, humidity, indoor CCT, targets, light mode and curtain position.
Brightness 0–255 becomes percent; Kelvin and legacy mired CCT are supported.
HA Fahrenheit temperatures become Celsius. Unavailable values remain unknown,
not zero or unoccupied. Alerts support active_states, priority and after_seconds.
Schedules map title/time attributes; full calendar-range fetching is future work.

The optional `maintenance` list maps battery/filter percentage sensors using
`key`, `label`, `kind` (`battery` or `filter`), `entity`, and `below`. For example,
`below: 20` triggers only below 20%; use `below: 10` for filters. Readings at the
threshold are excluded. Missing, unavailable and invalid percentages are omitted
from the display and never become zero/low readings. When nothing is below its
maintenance threshold, the two lowest valid battery readings appear instead;
filters are excluded from that fallback. Valid low readings replace the fallback.
The card shows two entries in a half-width slot or four in a full row, and counts
additional entries. Recovered readings clear on the next HA update.
Maintenance remains visible as cached data
under the existing offline/age indicator when HA disconnects. Real IDs belong only
in the private mapping.
For a known device that has no HA percentage entity yet, use `value: null` instead
of `entity`; the binding is retained privately but omitted from the display until
a real reading exists.

The optional `appliances` list uses `key`, `label`, `entity` and an explicit
`active_states` mapping from raw states to readable labels. Only matching states
are displayed: power-on, standby, finished and unavailable readings do not imply
work. Optional `progress` and `remaining` bindings add percentage and remaining
time; duration units `h`, `min` and `s` are read from the entity attributes.
The appliance grid supports up to seven running devices, including washer, dryer
and rice cooker bindings when configured. Stage codes are not treated as progress
percentages. There are no device commands. Idle appliances vanish on the next state update;
stale cached activity is also hidden until HA reconnects. Real bindings stay in
the private mapping; a synthetic example is included in entities.example.yaml.

### Fonts

One family, two weights, four levels: **34 / 26 / 20 / 16 px**. Larger configured
fonts increase block minimum sizes before layout. Overflow text is shortened.
Pillow's bundled scalable Latin font makes the English demo portable. Chinese
labels require a configured Chinese font. Existing local MiSans Regular/Demibold
can be used; font files are not redistributed in the public package.

## Home Assistant setup

1. Create a long-lived access token in HA's user profile.
2. Put it in `.env`; keep it out of source, YAML examples and chat.
3. Fill entities.local.yaml from your HA entity list.
4. Run `python -m lares_display --debug`, or add `--preview` for one bounded read.

WebSocket subscribes before the initial snapshot and reconciles buffered events
by timestamps. Timeouts, heartbeat and bounded exponential retry support recovery.
`auto` falls back to REST state reads while retrying WebSocket; REST-only polls
every 30 seconds. Rejected credentials are not retried via another protocol.

On disconnection, the last normalized state stays visible with **OFFLINE / DATA
…m OLD**. Restart restores `runtime/last_state.json`. With no valid data, an
explicit empty/offline page is rendered. Logs omit tokens and private URL details.

Protocol references: [HA WebSocket API](https://developers.home-assistant.io/docs/api/websocket/),
[HA REST API](https://developers.home-assistant.io/docs/api/rest/).

## How rendering works

Eleven candidates: HomeStatus, OutdoorLight, Lighting, WholeHome, HomeCheck, RoomComfort, Schedule,
System, Alert, Insight and Weather. Each declares priority, importance, preferred/minimum height,
width span and expiry. Layout sorts **P0 → P1 → P2 → P3**, fits minimum-sized
rows, then grows important rows. Background blocks can disappear.
Alerts aggregate counts: first three descriptions plus an additional-alert count.

The 800×480 compact profile shows two lighting rows with known light states
(occupied rooms first), two priority-selected upcoming events and two room
comfort readings when space permits; omitted items
are counted in the heading. Font metrics determine block heights before fitting.
The normal synthetic page still fits six blocks, while an alert plus insight can
replace schedule/system content. A larger software preview can use three rows.

Lighting displays measured power, brightness and colour temperature; missing
automation mode labels do not appear as placeholders. Unmapped lights are
excluded. RoomComfort prioritizes occupied rooms and displays only measured
temperature/humidity. Outdoor weather includes temperature when available.
Healthy system status is omitted; confirmed failures get a P1 System card.
The footer retains data time and explicit offline age without a connection slogan.

Pillow draws directly: large type, thick black separators, white space and simple
hand-drawn weather icons. Final thresholding produces mode 1, without gray text
or a webpage screenshot.

Four rules: daylight drop >30% over about 20 minutes; occupied room below target
lux with rising light brightness and falling daylight; unusual occupied-room
temperature; important event within 30 minutes. Evidence and expiry accompany
each insight. A new 15–25 minute history is needed after restart. Correlation is
described as observation, not proof of an automation command. Offline state cannot
produce new trend claims.

## Refresh policy

Default **one-minute** scheduled render, **30-second** burst debounce, **60-second**
minimum ordinary interval. New P0 and manual refresh bypass debounce/minimum.
Other meaningful changes wait for both debounce and minimum. Timestamps and small
numeric jitter are excluded from the semantic change signature.

Periodic renders still update the visible clock even without sensor changes.
The deployed ESP32 firmware 1.1.1 polls every minute with a 60-second guard.
Its one-time migration preserves Wi-Fi/manifest/OTA credentials; later interval
changes are retained. A full-screen waveform occurs for each changed clock frame.

Full-refresh requests default to six-hour intervals; initial/manual/P0 renders
request full refresh. Metadata carries full_requested and generation. Driver
support must be verified; inherited firmware only performs full refreshes.

Immediate means **server publication**, not device acknowledgement. ESP32 polling
sets physical latency. A driver that skips identical hashes must check generation
and full-refresh metadata for forced refreshes. Partial refresh is not assumed.

## HTTP API

Default: loopback port 8090. Use `--host 0.0.0.0` for LAN clients. With an API token,
send `Authorization: Bearer <token>` on every request.

| Method / endpoint | Output |
| --- | --- |
| GET /api/frame | Latest 1-bit PNG |
| GET /api/state | HomeState, without HA token/entity IDs |
| GET /api/health | Readiness, HA/stale, render count, layout, hardware profile |
| POST /api/refresh | JSON `{}` queues a render, HTTP 202 |
| GET /latest.json | SHA/dimensions/filename/refresh manifest |
| GET /display/frame | Latest raw framebuffer |

Raw layout: 100 bytes/row, top to bottom, MSB left, **1 white / 0 black**,
format mono-msb-1white-v1. Immutable files are written before the atomic manifest.
Current/recent 48-hour files remain available. Ready means a server frame exists,
not that the physical device displayed it.

## Deployment

See the [deployment guide](docs/DEPLOYMENT.md). Keep your token, entity map, generated images and cached states private. The Compose example binds to loopback.

## Development

```sh
python -m pytest
python -m build
python scripts/export_public.py
```

Tests cover model building, rules, priorities/layout, font sizing, refresh policy,
local WebSocket/REST peers, offline recovery, HTTP, raw bit order and exact size.
Debug logs explain connection updates, insight generation, layout, render duration
and refresh decisions. Normal logs report transitions and publications.

```text
src/lares_display/
  ha/       client + mapper
  state/    dataclasses + builder
  insight/  rules + bounded history
  layout/   block contracts + engine
  render/   renderer + typography + icons
  refresh/  policy
  display/  preview + HTTP publication
  runtime.py / server.py / main.py
config/     defaults + synthetic example
scripts/    demo/preview + explicit public export
tests/      software and protocol acceptance
```

Use the explicit file list in `scripts/export_public.py` when packaging a source archive. Review your edits for private data first.

## License

New Lares source: [MIT](LICENSE). Dependencies, fonts and inherited Arduino
libraries retain their own licenses. Public exports exclude font binaries and
legacy private deployment data. See [notices](docs/NOTICE.md).
