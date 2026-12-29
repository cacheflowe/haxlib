from typing import Optional


class TriggerEveryXBeats:
	"""
	Turns on for one frame every BeatDivisor beats.

	Reads the 'beat' channel from the wired input. With nothing wired, uses the
	analysis CHOP that AppStore points to, then op.Audio. With no source it reads 0.
	"""

	CHANNEL = 'beat'
	AUDIO_ANALYSIS_DATA = 'audio_analysis_data'

	def __init__(self, ownerComp: baseCOMP) -> None:
		self.ownerComp: baseCOMP = ownerComp
		self._frame = -1  # last frame calculated
		self._count = 0
		self._previous = 0.0  # last sample, to find where beats start
		self._on = False

	def Source(self) -> Optional[CHOP]:
		wired = self.ownerComp.op('in1')
		if wired.numChans:
			return wired
		store = getattr(op, 'AppStore', None)
		source = op(store.GetString(self.AUDIO_ANALYSIS_DATA) or '') if store is not None else None
		audio = getattr(op, 'Audio', None)
		if source is None and audio is not None:
			source = audio.op('null_audio_analysis')
		return source

	def _samples(self) -> list:
		"""This frame's samples. A wired input without the expected channel uses its first one."""
		source = self.Source()
		if source is None or not source.numChans:
			return [0.0]
		channel = source[self.CHANNEL]
		return list((source[0] if channel is None else channel).vals)

	def Reset(self) -> None:
		"""Start counting again from the next beat."""
		self._count = 0

	def Value(self) -> float:
		"""Output for this frame. constant_out calls this, and more calls in a frame change nothing."""
		frame = absTime.frame
		if frame != self._frame:
			self._frame = frame
			self._on = False
			for sample in self._samples():
				if sample > 0 and self._previous <= 0:
					self._count += 1
				self._previous = sample
			if self._count >= max(1, self.ownerComp.par.Beatdivisor.eval()):
				self._count = 0
				self._on = True
		return float(self._on)
