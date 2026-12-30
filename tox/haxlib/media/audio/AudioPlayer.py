from typing import Any, Dict, List, Optional

class AudioPlayer:
	"""
	Plays the sounds listed in the input table, one per row, on a shared SamplePlayer.

	Works on its own: Play('file_name'), Stop('file_name') or Trigger(key, value).
	If op.AppStore exists, rows also play when their store_key changes to store_value,
	and the audio_volume key scales the output.
	"""

	AUDIO_VOLUME = 'audio_volume'
	DUPLICATE_FRAMES = 2  # AppStore changes arrive from both its table and its listener
	# Blank or missing columns use these
	DEFAULTS = {'volume': 1, 'loops': 0, 'pitch': 0, 'note': 0, 'beats': 0, 'delay': 0, 'voices': 1, 'attack': 0, 'sustain': -1, 'release': 0}

	def __init__(self, ownerComp: baseCOMP) -> None:
		self.ownerComp: baseCOMP = ownerComp
		self._volumeChanged = tdu.Dependency(0)
		self._rows: List[Dict[str, str]] = []
		self._events: Dict[str, str] = {}  # store key: last AppStore event seen
		self._lastChange: Dict[str, tuple] = {}  # store key: (value, frame)
		ownerComp.tags.add('AppStoreListener')  # AppStore calls OnAppStoreValueChanged
		run('args[0].TableChanged()', self, delayFrames=1)
		# Bootstrap loads saved values without notifying, so look again after it
		run('args[0].VolumeChanged()', self, delayFrames=10)

	@property
	def Sampler(self) -> baseCOMP:
		return self.ownerComp.op('SamplePlayer')

	# ===============================================
	# Sound table
	# ===============================================

	def TableChanged(self) -> None:
		"""Read the table and open its files. Sounds that are already playing carry on."""
		table = self.ownerComp.op('in_audio_data')
		names = [c.val for c in table.row(0)] if table.numRows else []
		rows = [dict(zip(names, [c.val.strip() for c in table.row(i)])) for i in range(1, table.numRows)]
		self._rows = [row for row in rows if row.get('file')]
		self._newEvents()  # new rows shouldn't play for changes from before they existed
		self.Sampler.Preload([self._path(row) for row in self._rows])

	def _path(self, row: Dict[str, str]) -> str:
		return self.ownerComp.par.Baseaudiopath.eval() + row['file']

	def _number(self, row: Dict[str, str], column: str) -> float:
		try:
			return float(row.get(column, ''))
		except ValueError:
			return self.DEFAULTS[column]

	def _tag(self, row: Dict[str, str]) -> str:
		return '|'.join(row.get(column, '') for column in ('file', 'store_key', 'store_value'))

	def _named(self, name: str) -> List[Dict[str, str]]:
		name = name.lower()
		return [row for row in self._rows if name in (row['file'].lower(), row['file'].lower().rsplit('.', 1)[0])]

	# ===============================================
	# Direct control
	# ===============================================

	def Play(self, name: str, **options: Any) -> bool:
		"""Play a sound by file name, with or without the extension. Returns False if not found.

		options: pitch (semitones), volume, delay (seconds) and SamplePlayer.Play()'s others.
		"""
		rows = self._named(name)
		for row in rows:
			self._playRow(row, **options)
		if not rows:
			print(f"[AudioPlayer] No sound named '{name}' in the table")
		return bool(rows)

	def PlayNote(self, name: str, step: int, **options: Any) -> bool:
		"""Play a sound at a step of the Scale parameter. 0 is the file's own pitch."""
		return self.Play(name, pitch=self.Sampler.NoteToPitch(step), **options)

	def Stop(self, name: Optional[str] = None) -> None:
		"""Stop one sound, or all of them. Looping sounds fade out."""
		if name is None:
			self.Sampler.Stop()
		else:
			for row in self._named(name):
				self.Sampler.Stop(self._tag(row))

	def Trigger(self, key: str, value: Any) -> None:
		"""Act as if this key changed to this value, without needing AppStore."""
		self._keyChanged(key, value, force=True)

	def PlayingCount(self, name: Optional[str] = None) -> int:
		if name is None:
			return self.Sampler.PlayingCount()
		return sum(self.Sampler.PlayingCount(tag) for tag in {self._tag(row) for row in self._named(name)})

	def IsPlaying(self, name: Optional[str] = None) -> bool:
		return self.PlayingCount(name) > 0

	def _playRow(self, row: Dict[str, str], volume: float = 1.0, **options: Any) -> None:
		settings = {name: self._number(row, name) for name in ('beats', 'delay', 'voices', 'attack', 'sustain', 'release')}
		settings['loop'] = self._loops(row)
		settings['pitch'] = self._number(row, 'pitch') + self.Sampler.NoteToPitch(self._number(row, 'note'))
		settings.update(options)
		self.Sampler.Play(self._path(row), volume=volume * self._number(row, 'volume'), tag=self._tag(row), **settings)

	def _loops(self, row: Dict[str, str]) -> bool:
		return self._number(row, 'loops') != 0

	# ===============================================
	# Volume
	# ===============================================

	def OutputVolume(self) -> float:
		"""Mixer gain: the Global Volume parameter times AppStore's audio_volume."""
		self._volumeChanged.val  # re-evaluate even if the key didn't exist last time
		store = self.Store()
		storeVolume = store.GetFloat(self.AUDIO_VOLUME, 1.0) if store is not None else 1.0
		return max(0.0, self.ownerComp.par.Globalvolume.eval() * storeVolume)

	def VolumeChanged(self) -> None:
		self._volumeChanged.val += 1

	# ===============================================
	# Triggers from AppStore (optional)
	# ===============================================

	def Store(self) -> Any:
		return getattr(op, 'AppStore', None)

	def StoreDat(self) -> Optional[DAT]:
		store = self.Store()
		return store.GetStoreDat() if store is not None else None

	def OnAppStoreValueChanged(self, key: str, value: Any, type: str) -> None:
		"""Catches quick taps, which are over before the table is checked."""
		if key == self.AUDIO_VOLUME:
			self.VolumeChanged()
		self._keyChanged(key, value)

	def StoreTableChanged(self, dat: DAT) -> None:
		"""Catches a key being set to the same value again, which doesn't notify listeners."""
		for key in self._newEvents():
			self._keyChanged(key, dat[key, 1].val)

	def _newEvents(self) -> List[str]:
		"""Keys used by the sound table that AppStore has set since the last call."""
		dat = self.StoreDat()
		if dat is None:
			return []
		keys = {row.get(column) for row in self._rows for column in ('store_key', 'store_key_stop')} - {'', None}
		events = {key: dat[key, 4].val for key in keys if dat[key, 4] is not None}
		last, self._events = self._events, events
		return [key for key in events if events[key] != last.get(key)]

	def _keyChanged(self, key: str, value: Any, force: bool = False) -> None:
		"""Play or stop the rows that watch this key."""
		rows = [row for row in self._rows if key and key in (row.get('store_key'), row.get('store_key_stop'))]
		if not rows:
			return
		value = self._normalize(value)
		lastValue, lastFrame = self._lastChange.get(key, (None, 0))
		self._lastChange[key] = (value, absTime.frame)
		if not force and value == lastValue and absTime.frame - lastFrame <= self.DUPLICATE_FRAMES:
			return
		for row in rows:
			if key == row.get('store_key'):
				if self._normalize(row.get('store_value', '')) in ('', value):
					print(f"[AudioPlayer] {row['file']}: {key} = {value}")
					self._playRow(row)
				elif self._loops(row):
					self.Sampler.Stop(self._tag(row))
			if key == row.get('store_key_stop') and self._normalize(row.get('store_value_stop', '')) in ('', value):
				self.Sampler.Stop(self._tag(row))

	def _normalize(self, value: Any) -> str:
		"""Make 1, 1.0 and True compare equal, as AppStore stores all three."""
		text = str(value).strip()
		if text.lower() in ('true', 'false'):
			return '1' if text.lower() == 'true' else '0'
		try:
			return f'{float(text):g}'
		except ValueError:
			return text
