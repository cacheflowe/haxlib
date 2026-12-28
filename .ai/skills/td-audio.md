---
name: td-audio
description: haxlib AudioSystem and AudioPlayer — playing sounds from a table, triggering them from AppStore or Python, volume, looping and fades. Use when adding sounds, wiring triggers, or changing the audio comps.
---

# AudioSystem and AudioPlayer

- **AudioPlayer** (`tox/haxlib/media/audio/AudioPlayer.tox`) plays the sounds in its input table, one `Sound` replicant per row.
- **AudioSystem** (`AudioSystem.tox`, `op.Audio`) contains an AudioPlayer, plus beat analysis of the audio input device.

Both work without `op.App` or `op.AppStore`.

## The table

Wire a Table DAT into the input. Files are relative to the AudioPlayer's `Baseaudiopath`.

| Column | Notes |
|---|---|
| `file` | File name |
| `volume` | Blank = 1 |
| `loops` | 1 to loop. Blank or 0 = play once |
| `store_key`, `store_value` | Play when this key gets this value. Blank value = any value |
| `attack`, `sustain`, `release` | Seconds. Blank sustain = play to the end |
| `store_key_stop`, `store_value_stop` | Stop on this key and value |

`1`, `1.0` and `True` count as the same value. A loop also stops when its `store_key` changes to another value, fading out over `release`.

## Playing sounds

```python
op.Audio.Play('cui_00352')            # by file name, extension optional
op.Audio.Stop('cui_00352')            # or Stop() for everything
op.Audio.PlaySFX('airhorn')           # rows with store_key 'sfx' and store_value 'airhorn'
op.Audio.Player.Trigger('door', 1)    # as if the key changed, without AppStore
```

With AppStore, rows also play when their key changes, including quick taps and repeats of the same value. The `perform_toggle` sound plays when perform mode turns on, if the table has a row for it (`store_key` = `sfx`, `store_value` = `perform_toggle`).

## Volume

Output volume is the AudioPlayer's `Globalvolume` times AppStore's `audio_volume`, if there is one.

## Editing

- `Sound` is the replicator master. After changing it, call `RecreatePlayers()` on the AudioPlayer.
- AppStore changes reach a `Sound` twice: from a DAT (catches repeats of the same value) and from a listener (catches quick taps). `KeyChanged()` drops the duplicate.
- AudioPlayer is an external tox inside AudioSystem. Save AudioPlayer first, then AudioSystem.
