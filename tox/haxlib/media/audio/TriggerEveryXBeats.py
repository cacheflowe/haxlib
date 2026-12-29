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

	def CreateClone(self, parentComp: Optional[COMP] = None) -> COMP:
		"""
		Make a ready-to-use clone with this comp's settings, below it or inside parentComp.

		Works in any extension that has self.ownerComp. Cloning fills in the nodes and custom
		parameters, but not the comp's own settings, such as its extensions, so copy those here.
		"""
		source = self.ownerComp
		master = source.par.clone.eval() or source
		parentComp = parentComp or source.parent()
		shortcut = master.par.opshortcut.eval()
		masterOnly = ('clone', 'opshortcut', 'externaltox', 'enableexternaltox', 'reloadcustom', 'reloadbuiltin')
		ui.undo.startBlock(f'Create {master.name} clone')
		clone = parentComp.create(type(master), f'{master.name}1')
		clone.par.clone.expr = f'op.{shortcut}' if shortcut else f'op({master.path!r})'
		clone.seq.ext.numBlocks = source.seq.ext.numBlocks
		for par in source.pars():
			if par.isDefault or par.isPulse or par.readOnly or par.name in masterOnly:
				continue
			target = clone.par[par.name]
			if par.mode == ParMode.EXPRESSION:
				target.expr = par.expr
			elif par.mode == ParMode.BIND:
				target.bindExpr = par.bindExpr
			else:
				target.val = par.val
		column = [o for o in parentComp.children if o != clone and o.nodeX == source.nodeX]
		clone.nodeX = source.nodeX
		clone.nodeY = min([o.nodeY for o in column], default=source.nodeY) - clone.nodeHeight - 40
		clone.current = True
		ui.undo.endBlock()
		return clone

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
