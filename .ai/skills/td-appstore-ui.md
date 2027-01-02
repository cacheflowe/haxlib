---
name: td-appstore-ui
description: haxlib AppStoreButtons, AppStoreSlider, AppStorePanel and the shared button-list and panel-layout formats — dynamic sets of buttons, toggles, pulses and sliders for an AppStore key, kept in step between TouchDesigner and web pages. Use when adding or changing AppStore UI controls, publishing button lists, or building a control surface.
---

# AppStore UI controls

Controls that show and set AppStore values. They need `op.AppStore`; for anything else, use TouchDesigner's own buttons and sliders.

## Shared button lists

The app in charge publishes a list, and every surface draws the same buttons. The app can be TouchDesigner or a web app, because a list is only a key and some JSON.

- The list key is the button key plus `_buttons`. Clicking a button from `app_state_buttons` sets `app_state`.
- The value is a JSON array, sent as a string: `["attract", "gameplay", "game_over"]`
- An item can also be `{"title": "Play", "value": "gameplay"}`, to show a label that differs from the value.
- An empty list, `[]`, hides the buttons.

```python
op.AppStore.SetStringFromObj('app_state_buttons', ['attract', 'gameplay'], broadcast=True)
```

On a web page, oversite's `<buttons-for-key key="app_state_buttons">` draws the same list. Versions up to 1.0.8 fail on numbers and `{title, value}` items.

## AppStoreButtons

`tox/haxlib/ui/AppStoreButtons.tox`, master at `op.AppStoreButtons`. Pulse `Create Clone`, or call `op.AppStoreButtons.CreateClone(parentComp)`.

| Button Type | Buttons | Sets the key to |
|---|---|---|
| `Select` | One per item, with the current value lit | The item's value, as text, a number or a boolean |
| `Toggle` | One | 0 or 1, or True and False if the key holds a boolean |
| `Pulse` | One | 1 while pressed, then 0 |

- **`Values`** (Select): leave blank to follow the shared list. Fill it in for a fixed set, such as `attract, gameplay`, or a single button, such as `countdown`. It also takes a JSON list. In `attract, 2, true`, the 2 is a number and true is a boolean.
- **`Label`** (Toggle and Pulse): blank shows the key.
- **`Columns`**: buttons per row. 0 puts them all on one row.
- **`Broadcast`**: also send changes to other clients.

A list that isn't valid JSON is ignored with a textport message, and the last good buttons stay.

## AppStoreSlider

`tox/haxlib/ui/AppStoreSlider.tox`, master at `op.AppStoreSlider2`. The older slider in `AppStoreDemo` still holds the `AppStoreSlider` shortcut. Pulse `Create Clone`, or call `op.AppStoreSlider2.CreateClone(parentComp)`.

- **`Min`** and **`Max`**: the values at the left and right ends. Min can be the larger one. Before the key exists, the slider shows Min.
- **`Step`**: snap to multiples of this, counted from Min. 0 is smooth. Max is always reachable, even if the steps don't land on it. Whole-number steps send `2`, not `2.0`.
- **`Label`**: blank shows the key. The value is shown after it, with enough decimal places for the range or step.
- **`Broadcast`**: also send changes to other clients.

A value outside the range, set by something else, shows as its real number with the bar full or empty.

## AppStorePanel

`tox/haxlib/ui/AppStorePanel.tox`, master at `op.AppStorePanel`. Pulse `Create Copy`, or call `op.AppStorePanel.CreateCopy(parentComp)`. It draws titled groups of AppStoreButtons and AppStoreSlider clones, so `op.AppStoreButtons` and `op.AppStoreSlider2` must be in the project. haxlib has an example: `ControlPanel`, built from `ui_panel_table`.

- **`Table`**: the layout table. The panel is built from it, and also publishes it under the panel key.
- **`Panel Key`** (default `ui_panel`): with no table, the panel follows the layout in this key, whoever published it.
- **`Row Height`**: height of a slider, or of one row of buttons. The panel scrolls if the controls don't fit.
- **`Broadcast`**: also send the layout and control changes to other clients.

Each table row is a control. Only `type` and `key` are required, and columns can be in any order or left out:

| group | type | key | label | values | columns | min | max | step |
|---|---|---|---|---|---|---|---|---|
| Show | select | app_state | | | | | | |
| | toggle | house_lights | House lights | | | | | |
| Levels | slider | audio_volume | Volume | | | 0 | 1 | |

- `type` is `select`, `toggle`, `pulse` or `slider`. The other columns are the control's own parameters, described above.
- A blank `group` continues the group above.
- A `select` with blank `values` follows its shared `_buttons` list, and is hidden while that list is empty. A heading above the buttons shows its `label`, or the key they set.

oversite's `<app-store-panel key="ui_panel">` draws the same panel on a web page, and can also be the one that publishes it. The published layout:

```json
[{"title": "Levels", "controls": [{"type": "slider", "key": "audio_volume", "label": "Volume", "min": 0, "max": 1}]}]
```

A bad layout is ignored with a textport message that names the problem, and the last good panel stays. Only one app should publish a given panel key. To send the layout to clients that connect later, add the key to AppStore's `Clientconnectedkeys`.

## How it works

### AppStoreButtons

One List COMP draws every button as a cell, so there's no replicator and no comp per button. `select_store` watches the two keys and calls `Refresh()` when either changes. That also covers AppStore's startup load, which listeners aren't told about.

- A List COMP isn't drawn until it's first viewed, so its `cellAttribs` are empty before then.
- A press and release inside one frame is missed. TouchDesigner's `interactMouse(leftClick=1)` does this. To simulate a tap, use `left=True`, then release on the next frame. The panel must also be visible, for example in an OP Viewer TOP.
- Draw from `onInitTD()`, not `__init__`: the List COMP's parameters read the extension, which isn't ready until `__init__` finishes.

### AppStoreSlider

The comp is the touch area. A Panel Execute DAT calls `Drag()` and `Release()`, and the `bar` container's right anchor follows `Fraction`. Store updates arrive through `select_store`, as in AppStoreButtons.

The slider ignores the store while it's held and for half a second after. When connected, AppStore only updates once the server echoes a value back, so late echoes would otherwise pull the bar backwards. If something else changes the key during that time, the bar catches up afterwards.

To simulate a drag, call `interactMouse` on the slider or a parent panel, not on the OP Viewer TOP.

### AppStorePanel

`controls` holds everything generated. It's rebuilt only when the layout or `Broadcast` changes, so new values and button lists don't interrupt a drag. After loading, the panel waits 30 frames to publish, because AppStore's startup load can bring back an older layout.

- Panels are copies, not clones. A clone's generated controls are replaced by its master's. Setting `cloneImmune` on them instead makes TouchDesigner open a "Delete Matching Immune Nodes?" dialog on every rebuild, and it crashed in testing. Copies still get script changes, because `CreateCopy` links them to the same `.py` file. They don't get new nodes or parameters.
- A panel inside a comp that gets cloned shows the same controls as the original.
- It builds again each time it loads, once the button and slider masters have their parameters.
- Each control is copied from its master, then given a clone expression. Inside a comp that's itself a clone, setting `clone` alone adds the nodes but not the custom parameters.
- Before saving the `.tox`, empty `controls` and clear its storage, so no generated controls are saved.

### Theme

The controls share one theme, Tungsten, with oversite's `shared/css/ui-themes.css`, where a page turns it on with `data-ui-theme="tungsten"`. Change a color in both projects:

| Color | Hex | In TouchDesigner |
|---|---|---|
| Background | `#2a2230` | AppStorePanel's background, `ON_TEXT_COLOR` in AppStoreButtons |
| Control | `#40354a` | `OFF_COLOR` in AppStoreButtons, AppStoreSlider's background |
| Slider fill | `#735a46` | AppStoreSlider's `bar` background |
| Lit | `#f3d9a0` | `ON_COLOR` in AppStoreButtons, AppStoreSlider's `bar/edge` background |
| Text | `#f0e8dc` | `TEXT_COLOR` in AppStoreButtons, `TITLE_COLOR` in AppStorePanel, AppStoreSlider's `label` and `value` |
| Key names | `#b3a5b5` | `HEADING_COLOR` in AppStorePanel |

The font is Segoe UI. Web pages fall back to the device's own system font, such as on an iPad.

Background colors set on a panel's own parameters don't reach existing copies. Script colors do. The gaps between buttons are empty rows and columns in the list (`GAP`, in pixels), because TouchDesigner rounds the ends of cell borders. `controls` is inset with anchors because TouchDesigner counts margins as content, which shows a scrollbar that isn't needed.

### Editing the scripts

Save the `.tox` after every edit to its `.py`. When a project loads, the script saved in the `.tox` wins and overwrites the `.py` file.

In a parameter expression, `op('name')` finds a sibling, not a child. AppStoreButtons waits a frame before its first draw, because its list can't read the extension while a project is loading.

## Older controls

`AppStoreButton`, `AppStorePulseButton`, `AppStoreSlider` and `AppStoreTrigger` are still in `AppStoreDemo`, along with `AppStoreArrayButtons.tox`. Use AppStoreButtons and AppStoreSlider for new controls. They have no CHOP inputs or outputs, so check for wires before replacing an old one.
