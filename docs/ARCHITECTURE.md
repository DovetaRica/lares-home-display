# Architecture

## State boundary

`HomeState` contains timestamp, home mode, occupancy, outdoor readings, rooms,
lighting, curtains, weather, schedule, system status, alerts, insights, maintenance
and active appliance messages.
Maintenance messages are a separate optional list: configured percentages below
their strict threshold are P1. Missing/invalid/unmapped readings never become
display messages. A separate battery_levels list retains all valid battery
percentages for the two-lowest fallback when no maintenance is due. Normalized
evidence carries kind, percent and threshold, never HA IDs. Old cached states
without either list still load.
Appliance messages contain readable status, optional progress and normalized
remaining minutes. Only explicitly mapped active states enter this list. Duration
units come from HA attributes; unknown units are omitted. Cached messages round
trip without IDs and old caches without appliances remain compatible. The renderer
hides cached activity while stale, rather than implying it is still running.
HA entities and credentials never enter it. Room labels can be user-provided; state
and preview output are household information and stay in ignored local folders.

Numeric inputs are finite and range-checked; unknown presence is distinct from
false. HA brightness is normalized to percent; temperatures to Celsius and CCT to
Kelvin. Camera/Lares estimates can arrive as HA sensors in this version. Direct
Lares state adapters are a future addition, not a parallel model.

## HA lifecycle

Authenticate → subscribe to state_changed → snapshot → reconcile buffered events
by last_updated → mapped events/heartbeat. REST is read-only fallback. Failure
produces a disconnected update, not an exception escaping the service loop.
Retries are bounded; transient disconnects preserve the last valid model and its
timestamp. Restart restores a normalized JSON snapshot, marked stale until HA
reconnects. No long-lived event history database is created.

## Insight boundary

Four pure rules use facts and an approximately 20-minute baseline. History is
bounded to 180 samples and sampled no faster than once a minute. Rules return
messages with key, priority, importance, evidence and expiry. When offline, only
unexpired previous messages survive; no fresh trend inference is invented.

The lighting rule describes a brightness rise accompanying a daylight fall. It
does not claim access to an automation's causal decision. A future Lares adapter
can provide explicit SYSTEM ACTION evidence. An optional LLM may rewrite/rank
insights but must not gain control commands or silently turn interpretation into fact.

## Layout boundary

Block contract: key/title, P0–P3, importance, preferred/minimum height, span, expiry,
render. Typography is shared rather than chosen by each block. Geometry is
determined before selection. The engine takes active blocks in priority order,
fits rows at minimum height, and distributes remaining space up to preferred size.

Eleven factory types work. Alerts/insights/home are full width; facts and supporting
information can share a row. P0 alerts are aggregated to avoid unbounded screen
height. Additional alert counts remain visible even when descriptions exceed the
three-message budget. Healthy background information can disappear.

The compact profile uses measured font heights and limits supporting lists to two
items, with omission counts. Lighting prioritizes occupied rooms; schedule items
prioritize P1 before ordinary future events. There is no pixel rescaling step.

Optional `display.layout: dense` now shows independently calculated arithmetic
means of valid mapped room temperatures and humidities. Presence, room tables,
illuminance and the related room/daylight insights are omitted from this profile.
Raw normalized room/presence/lux data stays available to the existing adapters;
the ordinary cards profile is unchanged. Explicit alerts still get P0/P1 space.
Active appliances use the freed area, with up to seven devices in one/two columns.
Idle/off/unavailable states do not produce a card; details never infer activity.
Events within 30 minutes move up; short sections can fill an earlier open column.
Fine horizontal separators and shared typography keep the page coherent. The
maintenance/battery band stays above the footer; P0 takes space first. Missing
percentages remain absent and the offline footer still marks cached data.

This is deterministic, greedy fitting, not a general document pagination engine.
It intentionally avoids multiple rotating information pages in the MVP: a glance
should expose the current most important state.

## Rendering and publication

The renderer only reads HomeState; text and geometry are direct Pillow operations.
Final thresholding produces mode 1. Default raw rows are MSB-left, one-white,
100 bytes each (48,000 total). The optional 960×640 preview uses 120-byte rows.
No photo, illustration or gray shading is necessary for understanding state.

FramePublisher writes immutable SHA-addressed raw/PNG files first, then atomically
replaces latest.json. Existing current/recent downloads remain for 48 hours.
A failed render/publication leaves the last committed manifest/frame accessible.
Health exposes frame readiness separately from HA freshness and hardware confirmation.

## Refresh and delivery

Change signatures quantize small numeric variations and omit timestamp jitter.
Periodic rendering, debounce, minimum interval and full-refresh requests are
separate policy decisions. P0/manual override ordinary waiting. HTTP POST refresh
queues rendering; the HTTP thread never runs HA or Pillow itself.

Physical latency depends on the firmware's polling interval. Manifest generation
and full_requested are reserved extensions; the existing firmware refreshes a
changed SHA with a full waveform and skips unchanged hashes. No physical display
acknowledgement is fabricated by the server.

## Scope limits

- Real-home HA and a Lares frame on the existing E-Ink require private configuration and device URL migration.
- Insight history is not persisted; trend claims need a warm-up after restart.
- Calendar uses mapped current/next state attributes, not a full calendar query.
- No LLM adapter, room-specific display, partial-refresh driver or real power
  measurement is included yet.
- HTTP exposes household state; use a private LAN/reverse proxy and optional API
  token when exposing beyond loopback. HA credentials are never returned.
