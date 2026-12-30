import re
from typing import Any, List, Optional

class Voice:
	"""
	One Audio File In CHOP from the pool, and what it's playing.

	The node's File parameter is an expression that reads `file` from here, so this
	machine's paths are never saved in the .tox.
	"""

	END_FRAMES = 6  # the file has ended once its position hasn't moved for this long
	OPEN_FRAMES = 120  # wait longer than that at position 0, where the file may still be opening

	def __init__(self, player: 'SamplePlayer', node: audiofileinCHOP) -> None:
		self.player = player
		self.node = node
		self._file = tdu.Dependency('')
		self.order = 0  # rises with each play, so the lowest is the oldest
		self.Free()

	@property
	def file(self) -> str:
		return self._file.val

	@file.setter
	def file(self, path: str) -> None:
		if path != self._file.val:
			self._file.val = path

	def Preload(self, file: str) -> None:
		self.node.bypass = False
		self.file = file
		self.node.cook(force=True)  # opens the file
		self.node.bypass = True

	def Start(self, settings: dict, order: int) -> None:
		self.settings = settings
		self.order = order
		self.startTime = absTime.seconds
		self.fade: Optional[tuple] = None  # (start time, level) of a fade-out from Stop()
		self.position = -1.0
		self.movedFrame = absTime.frame
		self.file = settings['file']
		self.node.par.repeat = 1 if self._get('loop') else 0
		self.node.par.play = 1
		self.node.bypass = False
		self.node.par.cuepulse.pulse()
		self._apply(self.Envelope())

	def Stop(self) -> None:
		"""Stop now, or fade out over Release if it's a loop with no Sustain."""
		level = self.Envelope()
		if self._get('loop') and self._get('sustain') < 0 and self._get('release') > 0 and level > 0:
			self.fade = self.fade or (absTime.seconds, level)
		else:
			self.Free()

	def Free(self) -> None:
		self.settings: Optional[dict] = None  # None = free
		self.node.bypass = True  # idle voices don't cook
		self.node.par.play = 0
		self.node.par.volume = 0
		self.node.par.speed = 1  # so the last pitch isn't saved in the .tox

	def Update(self) -> None:
		"""Runs every frame while playing."""
		level = self.Envelope()
		if self._fadedOut(level) or self._fileEnded():
			self.Free()
		else:
			self._apply(level)

	def Envelope(self) -> float:
		"""Level from 0 to 1: rise over Attack, hold for Sustain, fall over Release."""
		now, release = absTime.seconds, self._get('release')
		if self.fade:
			return self.fade[1] * self._fall(now - self.fade[0], release)
		elapsed, attack, sustain = now - self.startTime, self._get('attack'), self._get('sustain')
		if elapsed < attack:
			return elapsed / attack
		return 1.0 if sustain < 0 else self._fall(elapsed - attack - sustain, release)

	def _fall(self, elapsed: float, release: float) -> float:
		if elapsed <= 0:
			return 1.0
		return max(0.0, 1 - elapsed / release) if release > 0 else 0.0

	def _fadedOut(self, level: float) -> bool:
		fadingIn = not self.fade and absTime.seconds - self.startTime <= self._get('attack')
		return level < 0.001 and not fadingIn

	def _fileEnded(self) -> bool:
		position = self.node.timecode.totalSeconds
		if position != self.position:
			self.position, self.movedFrame = position, absTime.frame
		wait = self.END_FRAMES / min(1.0, self.node.par.speed.eval()) if position > 0 else self.OPEN_FRAMES
		return not self._get('loop') and absTime.frame - self.movedFrame > wait

	def _apply(self, level: float) -> None:
		self.node.par.volume = level * self.settings['volume'] * self.player.ownerComp.par.Volume.eval()
		self.node.par.speed = self._speed()

	def _speed(self) -> float:
		"""From the tempo if the file has beats, otherwise from the pitch."""
		bpm, beats = self._get('bpm'), self._get('beats')
		match = re.search(r'_loop_(\d+)_', self.file)
		if beats <= 0 and match:
			beats = float(match.group(1))
		if bpm > 0 and beats > 0:
			info = self.node.metadata.get('default', {})
			seconds = float(info.get('num_samples', 0)) / float(info.get('sample_rate', 1))
			if seconds > 0:
				return seconds * (bpm / 60) / beats
		pitch = self.settings.get('pitch')
		if pitch is None:
			pitch = self._get('pitch') + self.player.NoteToPitch(self._get('note'))
		return 2 ** (pitch / 12)

	def _get(self, name: str) -> Any:
		"""This play's own setting, or else the live parameter."""
		value = self.settings.get(name)
		return self.player.ownerComp.par[name.capitalize()].eval() if value is None else value


class SamplePlayer:
	"""
	Plays audio files on a fixed pool of voices: notes, tempo-matched loops, fades,
	a start delay and overlapping plays.

	Standalone: set the parameters, wire out1 to an audio output, then pulse Play or call
	op('SamplePlayer').Play(). For more voices, copy an audiofilein node and wire it to
	math_mixer.
	"""

	SCALES = {
		'chromatic': list(range(12)),
		'major': [0, 2, 4, 5, 7, 9, 11],
		'minor': [0, 2, 3, 5, 7, 8, 10],
		'pentatonic': [0, 2, 4, 7, 9],
		'dorian': [0, 2, 3, 5, 7, 9, 10],
		'blues': [0, 3, 5, 7, 10],
	}

	def __init__(self, ownerComp: baseCOMP) -> None:
		self.ownerComp = ownerComp
		nodes = sorted(ownerComp.ops('audiofilein*'), key=lambda node: node.digits)
		self._voices = [Voice(self, node) for node in nodes]
		self._waiting: dict = {}  # play number: tag, for plays waiting for their delay
		self._plays = 0

	# ===============================================
	# Playback
	# ===============================================

	def Play(self, file: Optional[str] = None, volume: float = 1.0, tag: Optional[str] = None, **options: Any) -> None:
		"""Play a file, or the File parameter's.

		volume: multiplies the Volume parameter for this play
		tag: name for Stop(). Plays with the same tag share the Voices limit
		options: pitch (semitones), loop, delay, voices, bpm, beats, attack, sustain and
			release, instead of the parameters
		"""
		tag = tag or file or ''
		settings = dict(options, file=file or self.ownerComp.par.File.eval(), volume=max(0.0, volume), tag=tag)
		self._plays += 1
		delay = settings.get('delay')
		if delay is None:
			delay = self.ownerComp.par.Delay.eval()
		if delay > 0:
			self._waiting[self._plays] = tag
			run('args[0]._startDelayed(args[1], args[2])', self, self._plays, settings, delayMilliSeconds=delay * 1000)
		else:
			self._start(self._plays, settings)

	def PlayNote(self, step: int, file: Optional[str] = None, **options: Any) -> None:
		"""Play a step of the scale. 0 is the file's own pitch; steps continue into other octaves."""
		self.Play(file, pitch=self.NoteToPitch(step), **options)

	def Stop(self, tag: Optional[str] = None) -> None:
		"""Stop plays with this tag, or everything. Loops with no Sustain fade out over Release."""
		self._waiting = {play: t for play, t in self._waiting.items() if tag is not None and t != tag}
		for voice in self._playing(tag):
			voice.Stop()

	def StopNow(self) -> None:
		"""Stop everything with no fade."""
		self._waiting = {}
		for voice in self._playing():
			voice.Free()

	def Preload(self, files: List[str]) -> None:
		"""Open files on free voices, so their first play doesn't have to."""
		loaded = [voice.file for voice in self._voices]
		free = [voice for voice in self._voices if voice.settings is None and voice.file not in files]
		for file in dict.fromkeys(files):
			if free and file not in loaded:
				free.pop(0).Preload(file)

	def PlayingCount(self, tag: Optional[str] = None) -> int:
		return len(self._playing(tag))

	def IsPlaying(self, tag: Optional[str] = None) -> bool:
		return self.PlayingCount(tag) > 0

	def NoteToPitch(self, step: int) -> int:
		"""Semitones for a step of the Scale parameter."""
		scale = self.SCALES[self.ownerComp.par.Scale.eval()]
		octave, index = divmod(int(step), len(scale))
		return octave * 12 + scale[index]

	def VoiceFile(self, name: str) -> str:
		"""File for a voice node. Each node's File parameter calls this."""
		return next((voice.file for voice in self._voices if voice.node.name == name), '')

	def Update(self) -> None:
		"""Called every frame while anything is playing."""
		for voice in self._playing():
			voice.Update()
		self.ownerComp.op('execute_update').par.framestart = self.IsPlaying()

	# ===============================================
	# Voice pool
	# ===============================================

	def _playing(self, tag: Optional[str] = None) -> List[Voice]:
		"""Busy voices, oldest first."""
		busy = [v for v in self._voices if v.settings is not None and tag in (None, v.settings['tag'])]
		return sorted(busy, key=lambda v: v.order)

	def _startDelayed(self, play: int, settings: dict) -> None:
		if self._waiting.pop(play, None) is not None:  # None = stopped during the delay
			self._start(play, settings)

	def _start(self, play: int, settings: dict) -> None:
		voice = self._nextVoice(settings)
		if voice is None:
			print(f"[SamplePlayer] Skipped {settings['file']}: all {len(self._voices)} voices are looping")
			return
		voice.Start(settings, play)
		self.ownerComp.op('execute_update').par.framestart = True

	def _nextVoice(self, settings: dict) -> Optional[Voice]:
		"""The tag's oldest voice if it's at its limit, then a free one, then the oldest that isn't a loop."""
		loop, limit = [self.ownerComp.par[name.capitalize()].eval() if settings.get(name) is None else settings[name] for name in ('loop', 'voices')]
		same = self._playing(settings['tag'])
		if len(same) >= (1 if loop else max(1, limit)):
			return same[0]
		free = [v for v in self._voices if v.settings is None]
		if free:
			return min(free, key=lambda v: (v.file != settings['file'], v.order))
		return next((v for v in self._playing() if not v._get('loop')), None)
