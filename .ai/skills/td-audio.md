---
name: td-audio
description: haxlib AudioSystem, AudioPlayer and SamplePlayer — playing sounds from a table or on their own, triggers from AppStore or Python, notes and scales, tempo-matched loops, volume and fades, and the beat helpers (BeatBump, BeatSpeed, AudioAmp, TriggerEveryXBeats). Use when adding sounds, wiring triggers, or changing the audio comps.
---

# AudioSystem, AudioPlayer and SamplePlayer

All in `tox/haxlib/media/audio/`. Each works without the ones below it, and without `op.App` or `op.AppStore`:

- **SamplePlayer** (`SamplePlayer.tox`) plays files on a fixed pool of 8 voices.
- **AudioPlayer** (`AudioPlayer.tox`) plays the sounds in its input table. It handles the table and triggers, and all rows share the one SamplePlayer inside it.
- **AudioSystem** (`AudioSystem.tox`, `op.Audio`) contains an AudioPlayer, plus beat analysis of the audio input device.
- **Beat helpers** turn that analysis, or any beat signal, into animation values.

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
| `voices` | How many plays can overlap, 1 to 8. Blank = 1 |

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

## SamplePlayer on its own

Set `File`, wire the output to an Audio Device Out CHOP, then pulse `Play` or call:

```python
op('SamplePlayer').Play(pitch=3, volume=0.8, delay=0.1)
op('SamplePlayer').PlayNote(4)
op('SamplePlayer').Stop()        # loops fade out over Release
op('SamplePlayer').StopNow()     # no fade
op('SamplePlayer').IsPlaying()
op('SamplePlayer').Play('C:/audio/hit.wav', loop=True, attack=1)   # any file, overriding the parameters
```

## Overlapping plays

`Voices` (default 1) is how many copies of a sound can play at once. With 1, playing again restarts it. With more, plays overlap up to that limit, then replace the sound's oldest play. A chord:

```python
for step in (0, 2, 4):
	op.Audio.PlayNote('cui_00352', step, voices=3)   # or set the voices column
```

- Loops always use one voice, so they never stack.
- All sounds in one player share its 8 voices. When they're all busy, the oldest play that isn't a loop is replaced.
- Overlapping plays add up and can get loud enough to clip. Lower the volume to leave room.
- `Stop()` stops every voice and cancels plays still waiting for their delay. `PlayingCount()` is how many are playing.

## Volume

Output volume is the AudioPlayer's `Globalvolume` times AppStore's `audio_volume`, if there is one.

## Beat helpers

| Tool | Output | Reads |
|---|---|---|
| **BeatBump** | `BaseValue`, jumping up by up to `BeatAmp` on each beat | `beat` |
| **BeatSpeed** | A rising number: (`BaseSpeed` + smoothed beat) * `BeatSpeedAmp` per second. `Reset` sets it to 0 | `beat` |
| **AudioAmp** | `BaseAmp` + smoothed level * `Amp` | `avg_amp` |
| **TriggerEveryXBeats** | 1 for one frame every `BeatDivisor` beats. `Reset` restarts the count | `beat` |

Each finds its source in this order: the wired input, the CHOP path in AppStore's `audio_analysis_data`, `op.Audio`'s analysis, then nothing (reads 0). A wired input without the expected channel uses its first channel, so any 0-1 signal works.

They're made to be cloned: pulse `Create Clone` on `op.BeatBump`, `op.BeatSpeed`, `op.AudioAmp` or `op.TriggerEveryXBeats`. See [docs/TOOLS.md](docs/TOOLS.md).

`constant_out` calls the extension's `Value()`, about 0.04 ms per frame while something reads the output, and nothing otherwise. Only TriggerEveryXBeats always runs, so it never loses count.

## Editing

- Logic lives in the extensions, and nodes only handle the audio. Nothing is created or destroyed while playing.
- **Voice pool:** each `audiofilein` node in SamplePlayer is a voice, run by a `Voice` object in the extension. For more voices, copy a node and wire it to `math_mixer`. Idle voices are bypassed so they don't cook: an idle player costs about 0.003 ms per frame, against 0.12 ms without the bypass.
- AudioPlayer opens the table's files on free voices ahead of time. Other files open when played, usually within a frame.
- `Update()` runs every frame while something plays. It sets volume and speed, so tempo and parameter changes apply live, and frees each voice up to about 0.2 s after its file ends.
- Fades are calculated in `Voice.Envelope()`. Don't use a Trigger CHOP: triggering it again during its attack makes it ignore later triggers.
- `constant_silence` keeps the mix at 44.1 kHz stereo. Without it, the output rate changes when a 48 kHz file plays.
- AppStore changes reach AudioPlayer twice: from `datexec_app_store`, which compares each key's `eventId` (catches repeats of the same value), and from a listener (catches quick taps). `_keyChanged()` drops the duplicate.
- Code is in the `.py` next to each `.tox`. Edits reach every copy in the project, including the SamplePlayer inside AudioPlayer. Save the `.tox` files afterward so they contain the new code.
- To save `SamplePlayer.tox`, or change its nodes, load it on its own and save that copy. A copy loaded on its own isn't linked to `SamplePlayer.py`, so paste the current code into its `SamplePlayer` DAT before saving. Don't save it from inside AudioPlayer, where `Bpm` and `Scale` are set to `parent().par.Bpm` and `parent().par.Scale`. For node changes, then replace the copy inside AudioPlayer and set those two again.
- Each voice's `File` parameter is the expression `parent().VoiceFile(me.name)`, which reads the path from the extension. Don't assign to it: a path written there is saved in the `.tox`.
- AudioPlayer and the beat helpers are external toxes inside AudioSystem. Save them first, then AudioSystem.
