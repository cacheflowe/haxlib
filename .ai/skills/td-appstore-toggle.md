---
name: td-appstore-toggle
description: haxlib AppStoreToggle — eased show/hide value for bringing content on and off screen, from AppStore keys, Python, pulses or CHOP inputs, with delays, queueing and callbacks. Use when adding show/hide transitions, cloning the toggle, or changing it.
---

# AppStoreToggle

`tox/haxlib/data/AppStoreToggle.tox`, master at `op.AppStoreToggle`. Clone it wherever something needs to animate on and off: pulse `Create Clone`, or call `op.AppStoreToggle.CreateClone(parentComp)`. See [docs/TOOLS.md](docs/TOOLS.md).

## Triggers

- **AppStore (optional):** shows while `Appstorekey` has the value in `Appstorevals`, and hides otherwise. List several with spaces: keys and values match in pairs, any match shows, and extra values belong to the last key. `app_state` with `attract gameplay` shows in both states.
- **Python:** `Show()`, `Hide()`, `Reset()` (jump to hidden, no transition or callbacks), `SetValue(0 or 1)` (no delay), `Active()` (shown or on the way).
- **Show and Hide pulse parameters**, and two CHOP inputs: first shows, second hides, when they go above 0.

## Outputs

| Channel | Value |
|---|---|
| `show` | 0 hidden to 1 shown, eased |
| `hide` | 1 - `show` |
| `in_out` | -1 to 0 on the way in, 0 to 1 on the way out. Use it to slide in from one side and out the other |
| `visible` | 1 while `show` is above 0. Use it to turn off cooking or rendering |
| `will_show`, `showing`, `will_hide`, `hidden` | 1 for one frame at the start and end of each transition |

## Options

- `Showduration`, `Hideduration`, `Showdelay`, `Hidedelay` in seconds, and `Easingfunc`.
- `Queuetransitions`: a call made mid-transition waits for it to finish. Off, it reverses right away.
- `Callbacksactive`: calls `On_show`, `On_will_show`, `On_showing`, `On_hide`, `On_will_hide` and `On_hidden` on the parent COMP's extension, if they exist. Each gets the toggle's extension as its argument.

## Editing

- Never write to nodes inside it from Python. TD copies a master's values to its clones. The values in `const_out` are expressions that call `Output(name)`, which reads each clone's own extension.
- `execute1` is active only while `Running`, so idle toggles cost nothing.
- TD restarts the extension in every clone when the code is edited, the master's tox reloads, or the master's cooking is turned back on. `_remember()` and `_restore()` keep each toggle's state through that. An interrupted transition plays again from its start. State isn't kept after TD restarts or when a comp is copied, so those start hidden.
- The master's cooking can be off. Its clones keep working.
- Avoid loading a second copy of the tox while the first is in the project, because both claim `op.AppStoreToggle`.
