# haxlib tools

Reusable TouchDesigner components from `tox/haxlib/`. You can use one by itself in any project, or many together in a haxlib project.

## The ideas behind them

- **Each tool works alone.** Drop the `.tox` into a project that has nothing else from haxlib and it does its job.
- **AppStore is optional.** If `op.AppStore` exists, a tool can read from it and publish to it. If not, it works from its own inputs, parameters and Python methods.
- **Logic is in Python, and nodes handle signals.** Most tools are one extension plus a few nodes, so there's one file to read and compare in git.
- **Clone freely.** Keep one master of a tool and clone it wherever you need it. A fix to the master reaches every clone, and each clone keeps its own parameter values.

## Using a tool in another project

1. Drag the `.tox` into your network.
2. Set its parameters, and wire its inputs and output.

You don't need the `.py` file. The code is saved inside the `.tox`. If the comp's External .tox path is set and there's no `.py` beside it, TouchDesigner shows a "File not found for sync" warning and uses the saved code. The warning is harmless.

To edit the code as a file, copy the `.py` too, keep it next to the `.tox`, and set the comp's External .tox path.

## Using tools in a haxlib project

Put AppStore in the project and tools find it through `op.AppStore`. For example, AudioPlayer plays a sound when an AppStore key changes, and the beat helpers find the project's audio analysis without any wires. See [.ai/skills/td-appstore.md](../.ai/skills/td-appstore.md).

## Cloning

Masters have a Global OP Shortcut, such as `op.BeatBump`.

1. Pulse **Create Clone** on the master. A new clone appears below it, selected and ready to use.
2. Cut and paste it to where you need it.

Pulse it on an existing clone to get another with the same settings. From Python, `op.BeatBump.CreateClone(op('/project1/scene'))` puts one straight into a comp.

If you set up a clone by hand, you also need to copy the master's Extension parameters. TouchDesigner clones what's inside a comp, but not those, so the clone would have no Python methods. The button does this for you.

AppStoreToggle and the beat helpers are made for cloning. Copy AudioPlayer, SamplePlayer and AudioSystem instead: their Python writes to the nodes inside them, and TouchDesigner would pass those changes from the master to every clone.

## The tools

### Work on their own

| Tool | What it does | With AppStore |
|---|---|---|
| **AppStore** `data/` | Shared key-value state for a project, with change listeners and WebSocket sync. [Guide](../.ai/skills/td-appstore.md) | |
| **AppStoreToggle** `data/` | Eased show/hide value for bringing things on and off screen. [Guide](../.ai/skills/td-appstore-toggle.md) | Shows while a key has a given value |
| **PerformUI** `ui/` | Output window and perform mode. [Guide](../.ai/skills/td-startup.md) | Follows and updates the perform mode key |
| **AudioSystem** `media/audio/` | Sound playback plus beat analysis of an audio input. [Guide](../.ai/skills/td-audio.md) | Publishes the beat count and analysis path |
| **AudioPlayer** `media/audio/` | Plays sounds listed in a table | Plays rows when their key changes |
| **SamplePlayer** `media/audio/` | Plays any audio file, with notes, loops and overlapping voices | Not used |
| **BeatBump** `media/audio/` | Jumps up on each beat, then settles | Finds the audio analysis |
| **BeatSpeed** `media/audio/` | A rising number that speeds up on beats, for rotation or noise | Finds the audio analysis |
| **AudioAmp** `media/audio/` | Smoothed audio level | Finds the audio analysis |
| **TriggerEveryXBeats** `media/audio/` | On for one frame every X beats | Finds the audio analysis |

These were tested inside haxlib with AppStore hidden from them, not yet in an empty project.

### Need AppStore

| Tool | What it does |
|---|---|
| **AppStoreButtons** `ui/` | Buttons for an AppStore key: a dynamic set shared with web pages, a toggle or a pulse. [Guide](../.ai/skills/td-appstore-ui.md) |
| **AppStoreSlider** `ui/` | A slider for an AppStore number, with a range and optional steps. [Guide](../.ai/skills/td-appstore-ui.md) |
| **AppStorePanel** `ui/` | A control panel of those buttons and sliders in titled groups, built from a table. Needs both of them in the project. [Guide](../.ai/skills/td-appstore-ui.md) |

Other tools may still need more of haxlib. [ROADMAP.md](ROADMAP.md) lists the ones to update.

## Making or updating a tool

- Name the extension's Text DAT, its class and the `.tox` the same, and put the `.py` beside the `.tox`. Setup steps are in [.ai/skills/td-extension-template.md](../.ai/skills/td-extension-template.md).
- **After editing the `.py`, save the `.tox` too,** and commit both. Anyone who takes only the `.tox` gets the code from its last save.
- Look AppStore up with `getattr(op, 'AppStore', None)` and handle `None`. Don't use `op.App`.
- To react to AppStore keys, tag the comp `AppStoreListener` in its extension's `__init__` and define `On_<key>` methods. It needs no check for AppStore. See [.ai/skills/td-appstore.md](../.ai/skills/td-appstore.md).
- If a tool will be cloned, don't write to its inner nodes from Python. Use expressions that read the extension, as BeatBump and AppStoreToggle do. Add a Create Clone button with the snippet in [.ai/skills/td-extension-template.md](../.ai/skills/td-extension-template.md).
- Turn off Reload Custom Parameters, so a project keeps its own settings when the `.tox` reloads.
- Remove leftover comments and network boxes.
- Load the saved `.tox` somewhere else and check that it has no errors.
- Add it to the list above.
