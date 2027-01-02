import math
from typing import Optional


class AppStoreSlider:
	"""
	A slider for a number in AppStore. Dragging sets the key, and the bar follows the key.

	While it's held, and briefly after, the bar follows the finger and ignores the store.
	When connected, AppStore only updates once the server echoes a value back, so late echoes
	would otherwise pull the bar backwards.
	"""

	ECHO_SECONDS = 0.5  # how long to ignore the store after a release

	def __init__(self, ownerComp: baseCOMP) -> None:
		self.ownerComp: baseCOMP = ownerComp
		self._value = tdu.Dependency(0)
		self._held: bool = False
		self._ignoreUntil: float = 0

	def onInitTD(self) -> None:
		self.Refresh()

	# ------------------------------------------------------------------
	# Drawing, read by parameter expressions
	# ------------------------------------------------------------------

	@property
	def Fraction(self) -> float:
		"""How full the bar is, from 0 to 1."""
		low, high = self._range()
		return max(0, min(1, (self._value.val - low) / (high - low))) if high != low else 0

	@property
	def Title(self) -> str:
		return self.ownerComp.par.Label.eval() or self.ownerComp.par.Appstorekey.eval()

	@property
	def ValueText(self) -> str:
		decimals = self._decimals()
		value = round(self._value.val, decimals) + 0.0  # + 0.0 turns -0.00 into 0.00
		return f'{value:.{decimals}f}'

	# ------------------------------------------------------------------
	# Updates
	# ------------------------------------------------------------------

	def Refresh(self) -> None:
		"""Match the bar to AppStore, unless it's being dragged."""
		if self._held or absTime.seconds < self._ignoreUntil:
			return
		low = self._range()[0]
		hasStore = hasattr(op, 'AppStore')
		self._value.val = op.AppStore.GetFloat(self.ownerComp.par.Appstorekey.eval(), low) if hasStore else low

	def Drag(self, fraction: float) -> None:
		"""Set the key from a position along the bar, where 0 is the left end."""
		value = self._valueAt(fraction)
		isNew = not self._held or value != self._value.val
		self._held = True
		self._value.val = value
		if isNew:
			op.AppStore.SetFloat(self.ownerComp.par.Appstorekey.eval(), value, self.ownerComp.par.Broadcast.eval())

	def Release(self) -> None:
		self._held = False
		self._ignoreUntil = absTime.seconds + self.ECHO_SECONDS
		run('args[0].valid and args[0].Refresh()', self.ownerComp, delayMilliSeconds=self.ECHO_SECONDS * 1000 + 100)

	# ------------------------------------------------------------------
	# Range
	# ------------------------------------------------------------------

	def _range(self) -> tuple[float, float]:
		return self.ownerComp.par.Min.eval(), self.ownerComp.par.Max.eval()

	def _valueAt(self, fraction: float) -> float:
		low, high = self._range()
		step = abs(self.ownerComp.par.Step.eval())
		value = low + (high - low) * max(0, min(1, fraction))
		if step:
			value = low + round((value - low) / step) * step
			value = max(min(low, high), min(max(low, high), value))
			if fraction >= 1:
				value = high  # reachable even if the steps don't land on it
		decimals = self._decimals()
		if not step:
			return round(value, decimals + 2)
		return round(value, 6) if decimals else round(value)  # whole steps send 2, not 2.0

	def _decimals(self) -> int:
		"""Decimal places to show: enough for the step, or about 100 positions if there's no step."""
		low, high = self._range()
		if self.ownerComp.par.Step.eval():
			numbers = (self.ownerComp.par.Step.eval(), low, high)
			return max(len(f'{number:.6f}'.rstrip('0').split('.')[1]) for number in numbers)
		size = abs(high - low)
		return max(0, 2 - math.floor(math.log10(size))) if size else 2

	# ------------------------------------------------------------------
	# Cloning
	# ------------------------------------------------------------------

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
