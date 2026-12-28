---
name: td-audio
description: haxlib AudioSystem, AudioPlayer and SamplePlayer — playing sounds from a table or on their own, triggers from AppStore or Python, notes and scales, tempo-matched loops, volume and fades. Use when adding sounds, wiring triggers, or changing the audio comps.
---

# AudioSystem, AudioPlayer and SamplePlayer

All in `tox/haxlib/media/audio/`. Each works without the ones below it, and without `op.App` or `op.AppStore`:

- **SamplePlayer** (`SamplePlayer.tox`) plays one file, set up with its own parameters.
- **AudioPlayer** (`AudioPlayer.tox`) plays the sounds in its input table. Each row gets a `Sound` replicant, which holds a SamplePlayer and handles the row's triggers.
- **AudioSystem** (`AudioSystem.tox`, `op.Audio`) contains an AudioPlayer, plus beat analysis of the audio input device.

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
| `pitch` | Semitones up or down |
| `note` | Step of the `Scale` parameter, 0 = the file's own pitch. Added to `pitch` |
| `beats` | Length in beats, for tempo matching |
| `delay` | Seconds to wait before playing |
| `voices` | How many plays can overlap, 1 to 16. Blank = 1 |

The last five are optional: leave the columns out if you don't need them.

`1`, `1.0` and `True` count as the same value. A loop also stops when its `store_key` changes to another value, fading out over `release`.

## Playing sounds

```python
op.Audio.Play('cui_00352')            # by file name, extension optional
op.Audio.Play('cui_00352', pitch=-5, volume=0.5, delay=0.2)
op.Audio.PlayNote('cui_00352', 2)     # step 2 of the scale
op.Audio.Stop('cui_00352')            # or Stop() for everything
op.Audio.PlaySFX('airhorn')           # rows with store_key 'sfx' and store_value 'airhorn'
op.Audio.Player.Trigger('door', 1)    # as if the key changed, without AppStore
```

With AppStore, rows also play when their key changes, including quick taps and repeats of the same value. The `perform_toggle` sound plays when perform mode turns on, if the table has a row for it (`store_key` = `sfx`, `store_value` = `perform_toggle`).

## Notes and tempo

- Pitch works by changing playback speed, so higher notes are also shorter.
- **Tempo matching** is off until `Bpm` is above 0. Files with a length in beats then change speed to fit the tempo, and follow `Bpm` live. The length comes from `beats`, or from the file name: `drums_loop_4_.wav` is 4 beats. Tempo-matched files ignore pitch.
- Set `Bpm` and `Scale` on AudioSystem, which copies them to its AudioPlayer.
- A file's length isn't known until it's opened, so its first tempo-matched play can start at the wrong speed for a few frames.

## SamplePlayer on its own

Set `File`, wire the output to an Audio Device Out CHOP, then pulse `Play` or call:

```python
op('SamplePlayer').Play(pitch=3, volume=0.8, delay=0.1)
op('SamplePlayer').PlayNote(4)
op('SamplePlayer').Stop()        # loops fade out over Release
op('SamplePlayer').ToggleOff()   # stop now
op('SamplePlayer').IsPlaying
```

## Overlapping plays

`Voices` (default 1) is how many copies of a sound can play at once. With 1, playing again restarts it. With more, each play takes a free voice, or the oldest one if all are busy. A chord:

```python
for step in (0, 2, 4):
	op.Audio.PlayNote('cui_00352', step)   # needs voices >= 3
```

- Loops always use one voice, so they never stack.
- Overlapping plays add up and can get loud enough to clip. Lower the volume to leave room.
- `Stop()` stops every voice and cancels plays still waiting for their delay. `PlayingCount` is how many are playing.

## Volume

Output volume is the AudioPlayer's `Globalvolume` times AppStore's `audio_volume`, if there is one.

## Editing

- Each `Voice` calculates its fades in `Voice.Envelope()`. Don't go back to a Trigger CHOP: triggering it again during its attack makes it ignore later triggers.
- `Sound` is the replicator master. After changing it, call `RecreatePlayers()` on the AudioPlayer.
- AppStore changes reach a `Sound` twice: from a DAT (catches repeats of the same value) and from a listener (catches quick taps). `KeyChanged()` drops the duplicate.
- To change SamplePlayer, load `SamplePlayer.tox` on its own, edit and save it, then reload it in the `Sound` master. Don't save it from inside a `Sound`: there its parameters are expressions that read the table.
- AudioPlayer is an external tox inside AudioSystem. Save AudioPlayer first, then AudioSystem.
