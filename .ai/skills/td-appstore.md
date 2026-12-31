---
name: td-appstore
description: AppStore state management for haxlib — typed API, reactivity system, WebSocket sync, persistence, and Bootstrap load order. Use when reading/writing app state, setting up listeners, or debugging sync behavior.
---

# AppStore

AppStore is the centralized state management extension for haxlib TouchDesigner projects. It provides a reactive key-value store with type-aware getters/setters, end-of-frame batched notifications, WebSocket synchronization, and file persistence.

---

## Quick Reference

```python
# Read values (from any script or extension)
from AppStore import AppStore

AppStore.i.GetFloat('app_w')              # → 1920.0
AppStore.i.GetString('app_state')         # → 'gameplay'
AppStore.i.GetBoolean('is_production')    # → False
AppStore.i.HasValue('some_key')           # → True/False

# Write values
AppStore.i.SetFloat('app_w', 1920)
AppStore.i.SetString('app_state', 'attract')
AppStore.i.SetBoolean('is_production', True)

# Write + broadcast over WebSocket
AppStore.i.SetFloat('score', 100, broadcast=True)

# Listen for changes
self.ownerComp.tags.add('AppStoreListener')
# then define On_app_state(key, value, type), or OnAppStoreValueChanged(key, value, type) for every key
```

---

## Architecture

### Three-Layer Storage

AppStore maintains three parallel representations of state, each serving a different consumer:

| Layer | Type | Purpose |
|-------|------|---------|
| `self.dependencies` | `Dict[str, tdu.Dependency]` | Granular reactivity — only operators reading a specific key cook when it changes |
| `self.storeTable` | `tableDAT` | Persistent table (`table_store_dictionary`) — any operator watching the whole table cooks on any change |
| `self.numericTable` | `dattoCHOP` | CHOP mirror of numeric values — for operators that need channel data |

`SetValue()` updates all three in sequence. The table has columns: `[key, value, valueType, sender, eventId]`.

### Singleton Access

AppStore uses the singleton pattern for typed access from any script:

```python
from AppStore import AppStore

# After App.RegisterSingletons() has run:
AppStore.i.GetFloat('app_w')   # fully typed, autocomplete works
```

Inside `App.py`, use the `@property` pattern instead (see `docs/VSCODE_PYTHON_SETUP.md` for why):

```python
self.AppStore.GetFloat('app_w')  # resolves via op.AppStore at runtime
```

---

## Reactivity System

### tdu.Dependency (immediate, TD-level)

When `SetValue()` updates `self.dependencies[key].val`, any TD operator that previously read that dependency will cook immediately within the same frame. This is TD's native reactivity — it cannot be deferred.

Use case: a parameter expression like `op.AppStore.GetFloat('app_w')` in a node will automatically re-cook when `app_w` changes, with no listener registration needed.

### Python listeners (end of frame)

Python methods are called at the **end of each frame**, not immediately on `SetValue()`, so all values are settled before any listener reacts. A COMP opts in with a tag, and the tag decides what it hears:

| | `AppStoreListener` | `AppStoreEveryChange` |
|---|---|---|
| Use for | State: what's true now | Triggers and messages, where each one counts |
| Set to 1, 2, 3 in one frame | 3 | 1, 2, 3 |
| Set to the value it already has | not called | called |
| Quick tap: 1, then 0 | 1, 0 | 1, 0 |

TouchDesigner tags are text labels on an operator. They're saved with it, in the `.toe` and `.tox`. To see or edit them by hand, use the tags at the top of the operator's parameter window. An OP Find DAT can search for them too.

#### How it works

1. `SetValue()` queues every set, and separately notes which keys changed value
2. At frame end, an Execute DAT calls `FlushNotifications()`
3. `FlushNotifications()` finds every COMP tagged `AppStoreListener` or `AppStoreEveryChange` and calls the matching methods on its current extensions

```
SetValue('x', 1)  ─┐
SetValue('x', 2)  ─┤  within same frame
SetValue('x', 3)  ─┘
                        ... frame end ...
AppStoreListener     → On_x('x', 3, 'number')
AppStoreEveryChange  → On_x with 1, then 2, then 3
```

The call comes from `execute1` inside the AppStore COMP, in its `onFrameEnd`.

### Listening for changes

Tag the COMP, then define a method for each key you want:

```python
class MyExtension:
	def __init__(self, ownerComp):
		self.ownerComp = ownerComp
		ownerComp.tags.add('AppStoreListener')

	def On_app_state(self, key, value, type):  # one key
		print(f'State is now: {value}')

	def OnAppStoreValueChanged(self, key, value, type):  # every key
		print(f'{key} changed to {value}')
```

- **No registration per key.** A tagged COMP gets every key it has an `On_<key>` method for. If both methods exist, both are called.
- **Avoid keys that match other callbacks.** A key named `show` would call `On_show`, which AppStoreToggle also uses.
- **Load order doesn't matter,** and AppStore doesn't need to exist. Loading saved values at launch doesn't call listeners, so read any starting value yourself.
- `AddListener(self)` and `AddListener(self, 'app_state')` still work. They add the tag, and print a message if the method is missing. `RemoveListener(self)` removes either tag.
- An error in a listener is printed with its traceback, and the other listeners still run.
- Finding tagged COMPs takes about 1 ms in haxlib (2,500 COMPs), once per frame in which any key is set.

#### Hearing every change

`AppStoreListener` gives one call per key per frame, with the latest value, and none when a key is set to the value it already has. For triggers and messages where each one counts, use the other tag instead:

```python
ownerComp.tags.add('AppStoreEveryChange')
```

- The methods are the same, but they're called for every set, in the order they happened, including repeats and several WebSocket messages in one frame.
- If a COMP has both tags, this one wins, so it never gets a change twice.
- Calls still come at frame end, so use the `value` argument: `GetFloat(key)` already returns the final value.
- Don't always set a key from its own callback. Repeats count here, so it would run again every frame.
- Avoid it for sliders and other fast sources unless you need every step.
- AudioPlayer uses it, so the same sound can be triggered twice in a row.

#### Quick button taps

If a number goes from non-zero to 0 before listeners were told about it, they're called for both: `1`, then `0`. This keeps momentary buttons working when TD has a slow frame. Other repeated changes in a frame give one call with the final value, unless the COMP is tagged `AppStoreEveryChange`. During the `1` call, `GetFloat(key)` already returns the final value, so use the `value` argument. Parameter expressions only see the final value.

#### If a listener isn't called

1. Is the tag on the COMP? `op('/project1/MyComp').tags`
2. Has its extension started? `op('/project1/MyComp').extensions` is empty if the COMP's cooking, or a parent's, has been off since launch.
3. Is the method named exactly `On_<key>`, and does it take `(self, key, value, type)`? Errors are printed in the textport.
4. Did the value change? `AppStoreListener` isn't called when a key is set to the value it already has.
5. Is AppStore's global shortcut `op.AppStore` in place?

To list every listener in the project:

```python
root.findChildren(type=COMP, tags=['AppStoreListener', 'AppStoreEveryChange'])
```

#### Converting older code

Remove `AddListener()` calls and add the tag in `__init__`. The methods stay the same. Code that worked around missed repeats, such as comparing `eventId` in the table, can use `AppStoreEveryChange` instead.

#### Reloads

AppStore keeps no list of listeners, so neither side has anything to restore when it reloads. The tag stays on the COMP, and is saved in its `.tox`. Only `AppStore.i` and the "already hydrated" flag carry over, through a session dict on the `td` module (`initSession()`).

---

## Value Types

All values are stored as strings in the table but accessed through typed getters/setters:

| Type | Constant | Setter | Getter | Storage |
|------|----------|--------|--------|---------|
| Number | `TYPE_NUMBER` | `SetFloat(key, 1.5)` | `GetFloat(key, default=0.0)` | `"1.5"` |
| String | `TYPE_STRING` | `SetString(key, 'hello')` | `GetString(key, default='')` | `"hello"` |
| Boolean | `TYPE_BOOLEAN` | `SetBoolean(key, True)` | `GetBoolean(key, default=False)` | `"True"` |

`GetBoolean` accepts `"true"`, `"1"`, or `"1.0"` (case-insensitive) as True — matches TD's convention that 0/1 is interchangeable with False/True. Anything else is False.

`GetFloat` returns the default if the stored value can't be parsed as a float.

**Null:** if another client sends `null`, all three getters return the default.

**Arrays and objects:** lists and dicts are stored as JSON strings, keeping the sender's `array`/`object` type. Read them with `json.loads(AppStore.i.GetString(key))`. Listeners receive the JSON string too. Write them with `SetStringFromObj()`.

---

## Persistence

### File Backup (TSV)

AppStore can save/load its table to a TSV file on disk:

- **SaveFile()** — writes `storeTable` to the path in the `Backupfile` parameter. Skipped during the first 5 seconds after launch to avoid saving incomplete init state.
- **LoadFile()** — reads the TSV and merges each row into the store via `SetValue()`. Keys not in the file are preserved (row-by-row merge, not table replace).

### .toe File

TD automatically persists DAT table contents in the `.toe` project file. When the project opens, `storeTable` already contains whatever was present at last save. This is the lowest-priority data source — everything else overwrites it during Bootstrap.

### Defaults Table

A `in_default_values` DAT inside the AppStore COMP defines baseline key/value/type rows. `SetDefaults(force=True)` writes all of them into the store unconditionally.

---

## Bootstrap Load Order

During `App.Bootstrap()`, configuration sources are loaded in precedence order (later wins):

| Order | Source | Method | Behavior |
|-------|--------|--------|----------|
| 0 | `.toe` file | (automatic) | Already in storeTable when AppStore initializes |
| 1 | Defaults table | `SetDefaults(force=True)` | Overwrites .toe values — establishes baseline |
| 2 | Persisted TSV | `LoadFile()` | Merges persisted runtime state (row-by-row) |
| 3 | `.env` file | `config.LoadEnvFile()` | Overwrites for environment-specific config |

Notifications are fully suppressed during Bootstrap (`_suppressNotify = True`). No listeners fire until after all layers are loaded and Bootstrap completes.

Hard-coded values set after Bootstrap (e.g. `App.AddOpPaths()`) have the highest precedence.

---

## WebSocket Synchronization

AppStore is designed as part of a multi-app system on a local network, where a central WebSocket server is the authoritative source for shared state. TD apps broadcast their intent to change a value; the server validates and echoes the change back to all connected clients (including the originating one). This **server-as-truth** pattern ensures all clients converge on the same state.

### Local vs. shared state — when to use `broadcast`

Every value in AppStore is one of two things:

- **Local state** (`broadcast=False`, the default) — internal to this TD app. Used for communication between components inside a single project: UI toggles, render flags, intermediate computed values, anything that doesn't need to leave this process. Listeners react via the standard end-of-frame batched notifications.

- **Shared state** (`broadcast=True`) — part of the distributed system. The value is owned by the WebSocket server and synchronized across all connected clients (other TD apps, browser UIs, control surfaces, etc.). Useful even within a single-app deployment: it lets a browser-based control panel drive TD state without bespoke integration code, and scales naturally if you later add a second app to the network.

The same key/value/listener machinery is used for both — the only difference is whether the write goes through the server first.

### The `broadcast=True` flag

Pass `broadcast=True` to any setter to participate in distributed state:

```python
AppStore.i.SetFloat('score', 100, broadcast=True)
```

Behavior depends on connection state:

| Connection | Behavior |
|------------|----------|
| Connected | Sends over the wire, **does NOT update local state**. Waits for the server echo via `MessageReceived` to update locally. |
| Disconnected | Falls back to a local-only update so the app keeps working offline. The key + write count is tracked silently. |

This connectivity check is centralized inside `SetValue()` — callers don't need to call `IsConnected()` themselves.

A single multiline banner is printed on each connection toggle (disconnect, then reconnect). The reconnect banner includes a summary of broadcast writes that fell back to local during the outage — so a flood of fallback writes produces one log block, not one line per write.

**NaN and Infinity:** a broadcast containing either is refused, connected or not, and the previous value is kept. They aren't valid JSON, so other clients can't read them. It's logged once per key until a valid value is sent. Local-only writes are unaffected.

### Messaging one client

Pass `receiver` with the other client's sender ID. It implies `broadcast=True`:

```python
AppStore.i.SetString('show_page', 'results', receiver='ipad_1')
```

- Local state doesn't change, because the server doesn't echo the message back to the sender.
- While disconnected, the message is dropped and logged once. It isn't queued.
- If several clients share a sender ID, all of them get it. The oversite monitor sees it too.
- It isn't private: the server saves the value in the channel's state, which every new client receives on connect.

### Wire format

Sent over the WebSocket:

```json
{"store": true, "key": "score", "value": 100, "type": "number", "sender": "td-001"}
```

The `sender` field identifies the originating client and prevents echo loops in multi-client scenarios.

### Receiving (server → TD)

`MessageReceived()` only queues the raw message. At frame end, `FlushNotifications()` applies the queue in arrival order, then notifies listeners. Messages with `{"store": true}` are applied via `SetValue(..., broadcast=False)`. This is how echoed broadcasts make it back into the local store.

**Don't process messages directly in the WebSocket DAT callback.** If the callback makes a DAT cook, TD silently drops the remaining messages from that frame. `SetValue()` triggers this by reading `storeTable` right after writing it. See mistake 17 in [.ai/skills/td-common-mistakes.md](.ai/skills/td-common-mistakes.md).

### Hydration (loading saved server state)

The server sends its saved state on every connect. TD applies it **once, on the first connection after launch**, if `Loadserverstate` is on. Later snapshots are ignored, so a reconnect can't overwrite changes made in TD during an outage. The flip side: values other clients changed during the outage don't reach TD until they're sent again.

`Initkeys` picks what to load: keys separated by spaces, or `*` for all. Blank loads nothing. Keys the server doesn't have are left alone. `*` skips the server's own keys and any `*_heartbeat`.

Prefer listing keys. `*` can replay one-shot triggers such as `sfx`, and brings in large values such as photos. Hydrated values override everything loaded during Bootstrap, and listeners fire as usual.

**Loading on demand:** pulse `Loadstatenow`, or call `HydrateFromServer()`. It uses `Initkeys` and works even with `Loadserverstate` off. Pass keys to load something else:

```python
AppStore.i.HydrateFromServer()                    # the Initkeys parameter
AppStore.i.HydrateFromServer('score app_state')   # just these
```

It overwrites local values. The server only sends its state on connect, so this reconnects briefly and values arrive a moment later, not when the call returns. During that gap broadcasts stay local, and other clients' changes to keys you aren't loading are missed. If TD is offline it logs a message and does nothing.

The browser client (`init-keys` in oversite) differs: it hydrates on every connect.

### Connection parameters

| Parameter | Notes |
|---|---|
| `Usewebsockets` | Off closes the connection and stops reconnecting. Broadcast writes then stay local. |
| `Loadserverstate` | Load saved values from the server at app start |
| `Initkeys` | Which keys to load: a list separated by spaces, or `*` |
| `Loadstatenow` | Pulse: load the `Initkeys` values from the server now |
| `Remotewsip` | Host or IP. Blank = localhost. A pasted `wss://host/ws` URL also works. |
| `Wsport` | Blank = 3003, or 443 when secure |
| `Secure` | Use `wss://`. Needed for hosted servers. |
| `Channel` | Blank = the server's default channel |
| `Authkey` | For channels with a key. Leave blank and set `APPSTORE_AUTH_KEY` in `.env` instead: a typed key is saved in the `.toe`/`.tox`. |
| `Senderid` | How this app is named to other clients |

Changing any of these reconnects, except the hydration parameters. The URL is built in the `socket_address` text DAT. `APPSTORE_AUTH_KEY` is in `ENV_ONLY_KEYS` in `python/util/config.py`, so it's never printed or copied into the store. `.env` loads after the first connection attempt, so an app using it connects on the next retry (about 5 seconds).

Hosted example: `Remotewsip` = `my-app.example.com`, `Secure` on, `Channel` = `lobby`.

TD's WebSocket DAT accepted a self-signed certificate in testing (build 2025.33550), so don't rely on `wss://` to prove the server's identity.

### Connection state API

- `IsConnected()` — check if WebSocket is active
- `StartWebServer()` — launch the web server script in a background thread
- `SocketEnabled()` — check the Use Web Sockets parameter
- `ReconnectSocket()` — reconnect with the current parameters, or close if sockets are off
- `HydrateFromServer(keys=None)` — load saved server values now
- `CheckSocketReconnect()` — call `ReconnectSocket()` if disconnected (runs every 5 seconds)

The COMP color indicates connection state: yellow = disconnected, green = connected.

---

## API Reference

### Getters

| Method | Returns | Notes |
|--------|---------|-------|
| `HasValue(key)` | `bool` | Checks dependency cache |
| `GetFloat(key, default=0.0)` | `float` | Returns default on missing key or parse error |
| `GetString(key, default='')` | `str` | Reading triggers tdu.Dependency reactivity |
| `GetBoolean(key, default=False)` | `bool` | True for `"true"`, `"1"`, `"1.0"` (case-insensitive) |
| `GetStoreDat()` | `DAT` | Direct access to storeTable |
| `GetStoreChop()` | `CHOP` | Direct access to numeric CHOP |

### Setters

| Method | Notes |
|--------|-------|
| `SetValue(key, value, valueType, sender, broadcast, receiver)` | Low-level, all others call this |
| `SetFloat(key, value, broadcast=False, receiver=None)` | Stores as TYPE_NUMBER |
| `SetString(key, value, broadcast=False, receiver=None)` | Stores as TYPE_STRING |
| `SetBoolean(key, value, broadcast=False, receiver=None)` | Stores as TYPE_BOOLEAN |
| `SetStringFromObj(key, value, broadcast=False, receiver=None)` | Stores a list or dict as a JSON string |
| `SetFromString(key, rawValue, broadcast=False)` | Type-inferred setter for string-only sources (.env, env vars). Bool/float/leading-zero/string rules. |

### Listeners

| Method | Notes |
|--------|-------|
| `AddListener(listener, key=None)` | Tags the listener's `ownerComp`. Same as adding the tag yourself |
| `RemoveListener(listener)` | Removes either tag |

### Utility

| Method | Notes |
|--------|-------|
| `ClearData()` | Wipes store and re-applies defaults |
| `RemoveValue(key, broadcast=False)` | Removes from both cache and table |
| `SaveFile()` | Writes table to Backupfile path (skips first 5s) |
| `LoadFile()` | Merges TSV backup into store |
| `SetDefaults(force=False)` | Applies defaults table; force=True overwrites existing |
| `PrintValues()` | Debug dump to textport |
| `FlushNotifications()` | Applies queued WebSocket messages, then notifies listeners. Called by Execute DAT at frame end — do not call manually |

---

## Internal Nodes

These operators live inside the AppStore COMP:

| Node | Type | Purpose |
|------|------|---------|
| `table_store_dictionary` | tableDAT | Primary key-value table |
| `datto_store_numbers` | dattoCHOP | CHOP mirror of numeric values |
| `filein_backup` | tableDAT | Reads the TSV backup file |
| `in_default_values` | tableDAT | Default key/value/type definitions |
| `websocket1` | websocketDAT | WebSocket client. Its message log is saved in the `.tox`, so it's cleared after any message over 2,000 characters |
| `socket_address` | textDAT | Builds the WebSocket URL and port from the parameters |
| `constant_active` | constantCHOP | Connection state flag (0/1) |
| `constant_active_color` | constantTOP | COMP color indicator |
| `execute1` | executeDAT | Applies defaults on start, and calls FlushNotifications() at frame end |

## See Also

- [.ai/skills/td-startup.md](.ai/skills/td-startup.md) — full App bootstrap sequence and config load order
- [.ai/skills/td-oop.md](.ai/skills/td-oop.md) — extension patterns and global op references
