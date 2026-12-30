from typing import Any, Optional

class AudioSystem:
	"""
	Sound playback, plus analysis of the audio input device.

	Works on its own. If op.AppStore exists, it also publishes the analysis path and
	beat count, and plays the 'perform_toggle' sound when perform mode turns on.
	"""

	SFX = 'sfx'
	AUDIO_ANALYSIS_DATA = 'audio_analysis_data'
	BEAT_COUNT = 'beat_count'
	PERFORM_TOGGLE = 'perform_toggle'

	def __init__(self, ownerComp: baseCOMP) -> None:
		self.ownerComp: baseCOMP = ownerComp
		self._beatCount = tdu.Dependency(0)
		ownerComp.tags.add('AppStoreListener')  # AppStore calls On_perform_toggle
		store = self.Store()
		if store is not None:
			store.SetString(self.AUDIO_ANALYSIS_DATA, ownerComp.op('null_audio_analysis').path)
		run('args[0].ApplySettings()', self, delayFrames=5)
		print('[AudioSystem] Initialized')

	def Store(self) -> Any:
		return getattr(op, 'AppStore', None)

	@property
	def Player(self) -> baseCOMP:
		return self.ownerComp.op('AudioPlayer')

	def ApplySettings(self) -> None:
		"""Copy this comp's tempo and scale to the player."""
		self.Player.par.Bpm = self.ownerComp.par.Bpm.eval()
		self.Player.par.Scale = self.ownerComp.par.Scale.eval()

	def Play(self, name: str, **options: Any) -> bool:
		"""Play a sound by file name. options: pitch, volume and delay for this play."""
		return self.Player.Play(name, **options)

	def PlayNote(self, name: str, step: int, **options: Any) -> bool:
		"""Play a sound at a step of the scale."""
		return self.Player.PlayNote(name, step, **options)

	def Stop(self, name: Optional[str] = None) -> None:
		"""Stop one sound, or all of them."""
		self.Player.Stop(name)

	def PlaySFX(self, sfxName: str) -> None:
		"""Play table rows with store_key 'sfx' and this store_value."""
		store = self.Store()
		if store is not None:
			store.SetString(self.SFX, sfxName)
		else:
			self.Player.Trigger(self.SFX, sfxName)

	@property
	def BeatCount(self) -> int:
		return self._beatCount.val

	def OnBeat(self, count: float) -> None:
		self._beatCount.val = int(count)
		store = self.Store()
		if store is not None:
			store.SetFloat(self.BEAT_COUNT, count)

	def On_perform_toggle(self, key: str, value: Any, type: str) -> None:
		if str(value).lower() in ('1', '1.0', 'true'):
			self.PlaySFX(self.PERFORM_TOGGLE)
