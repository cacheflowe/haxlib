# Roadmap

## Now

Listeners were rebuilt on 2026-12-30: comps are found by tag, and can opt in to every change. See [.ai/skills/td-appstore.md](.ai/skills/td-appstore.md). Other AppStore work was set aside on 2026-12-28, and what's left is under "AppStore: still to test".

### Goal: tools that work on their own

Any haxlib tool should be useful when dropped into a project that has none of the others. haxlib projects will often use many of them together, but that should be a choice, not a requirement. AppStore is the model: it was dropped into a project without the rest of the toolkit and worked well.

Comps that referenced `op.App`, `op.AppStore` or `op.Colors` on 2026-12-26 (DAT text only, so references in parameter expressions aren't counted):

| Comp | Depends on |
|---|---|
| Gradients | App, AppStore, Colors |
| SensorInput (a demo, not planned) | App, AppStore |
| Debug, KeyboardInput, VideoTriggers | AppStore |
| UI controls (sliders, buttons) | AppStore, by design |

Ideas to decide on:
- Treat AppStore as optional: use it if it's there, otherwise work from the comp's own parameters and callbacks.
- Remove dependencies on `op.App`. Most comps only use it for key names such as `op.App.PERFORM_TOGGLE`, which could be parameters on the comp.
- Test each tool by loading its `.tox` into an empty project.
- List finished tools in [TOOLS.md](TOOLS.md), and give each a `.py` beside its `.tox`.

### AudioSystem

Reworked on 2026-12-28. AudioSystem and AudioPlayer no longer need App or AppStore. See [.ai/skills/td-audio.md](.ai/skills/td-audio.md).

- [ ] **AudioSystem in an empty project.** Tested only inside haxlib with AppStore hidden from it.
- [x] Notes, scales, tempo-matched loops and delay, based on Interphase. Playback is now its own comp, SamplePlayer, with a fixed pool of voices shared by every sound.
- [x] AudioAmp, BeatBump, BeatSpeed and TriggerEveryXBeats work alone, each as one extension with a wired input.
- [ ] Ideas from Interphase not brought over yet: random sample from a folder, level and spectrum outputs, high-pass filter, output limiter.
- [x] Overlapping plays of the same sound (`Voices`).
- [ ] Use SamplePlayer inside Interphase's channels. Interphase also needs `op.AppStore` made optional and its hard-coded samples folder turned into a parameter.

### AppStoreToggle

Reworked on 2026-12-28. Works without AppStore or `penner.py`, does nothing while idle, and has the `Reset()` that `SectionBase` already called. Outputs and callbacks are unchanged. See [.ai/skills/td-appstore-toggle.md](.ai/skills/td-appstore-toggle.md).

- [x] Clones keep their state when the master reloads or its cooking is turned off and on.
- [x] `Create Clone` button, here and on the beat helpers.
- [x] Check a project launch: toggles start hidden, then follow AppStore. Checked on 2026-12-30.

### AppStore control surfaces

Started on 2027-01-01. One set of controls for TouchDesigner and web pages, whichever app is in charge. These require AppStore by design. Keep them simple. See [.ai/skills/td-appstore-ui.md](.ai/skills/td-appstore-ui.md).

- [x] **AppStoreButtons:** follows the shared `_buttons` list, or works as a fixed set, toggle or pulse.
- [x] **AppStoreSlider:** same approach, with a range and an optional step.
- [x] **AppStorePanel:** titled groups of controls built from a table, published as JSON under `ui_panel`.
- [x] **Theme:** Tungsten, one look shared by TouchDesigner and the web. In oversite it's optional, and plain Pico CSS stays the default. Not yet seen on a real iPad.
- [x] **oversite:** `<app-store-panel>` builds the same panel on a web page, and can publish it. `<buttons-for-key>` takes `{title, value}` items and ignores bad lists. Not yet tested on a real iPad.
- [ ] Replace the older controls in `UI`, `AppStoreDemo` and `VideoTriggers`. Then rename the new slider's shortcut from `AppStoreSlider2` to `AppStoreSlider`, which the old one holds until then.

### App.py and the main UI

Reworked on 2026-12-28. PerformUI no longer needs App or AppStore, perform mode can't get stuck in an on/off loop, and startup steps run once per launch. See "Output window and perform mode" in [.ai/skills/td-startup.md](.ai/skills/td-startup.md).

- [ ] **Restart with `is_production` on.** The output window and perform mode should come up after the launch delay (17 seconds).
- [ ] **PerformUI in an empty project.** Tested only inside haxlib with AppStore hidden from it.
- [ ] `App.py` still requires AppStore and Colors.

## AppStore: still to test

These additions passed live tests against a local oversite server, but not these real-world cases:

- [ ] **Cold launch.** App start was only simulated. List a few real keys in `Initkeys` (not `*`) and turn on `Loadserverstate`. Turn off `Reload Custom Parameters` on the AppStore comp, or the `.tox` values replace yours at launch. Then save and reopen the project. The keys should load once, win over the defaults and the backup TSV, and fire listeners.
- [x] **Listeners on a fresh launch and from a real server.** Checked on 2027-01-01 with both tags, including several messages in one frame.
- [ ] **Auth key from `.env`.** On a fresh launch, `APPSTORE_AUTH_KEY` should connect on the first retry (about 5 seconds) and never appear in the textport or the store.
- [ ] **Real iPad.** Button taps, sliders, a message sent only to that iPad (`receiver=`), and sleep/wake reconnects.
- [ ] **Hosted server.** `Secure`, `Channel` and the auth key against a real address.

Also to do:

- [x] Merge `appstore-improvements` into `main`.
- [ ] Update oversite's docs: TD can message a single client, and `HydrateFromServer()` reconnects to get the saved state. A "send me the state" message in oversite would avoid that reconnect.

## Later

- AppStore deletes: `RemoveValue(broadcast=True)` sends a null, so the key comes back. Needs oversite to relay `state_delete`.
- AppStore: keep the server's own keys (`clients`, heartbeats) out of the backup TSV.
