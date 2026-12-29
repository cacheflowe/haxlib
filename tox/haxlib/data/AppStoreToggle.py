import math
import os
from typing import Any, Callable, Dict, List, Optional


def _easings() -> Dict[str, Callable[[float], float]]:
	"""Easing functions from 0 to 1, by the names in the Easingfunc menu."""
	easeIns = {
		'Quad': lambda t: t ** 2,
		'Cubic': lambda t: t ** 3,
		'Quart': lambda t: t ** 4,
		'Quint': lambda t: t ** 5,
		'Sine': lambda t: 1 - math.cos(t * math.pi / 2),
		'Expo': lambda t: 2 ** (10 * (t - 1)),
		'Circ': lambda t: 1 - math.sqrt(1 - t * t),
	}
	easings = {'linearTweenNorm': lambda t: t}
	for name, fn in easeIns.items():
		easings[f'easeIn{name}Norm'] = fn
		easings[f'easeOut{name}Norm'] = lambda t, fn=fn: 1 - fn(1 - t)
		easings[f'easeInOut{name}Norm'] = lambda t, fn=fn: fn(2 * t) / 2 if t < 0.5 else 1 - fn(2 - 2 * t) / 2
	return easings


class AppStoreToggle:
	"""
	Eased show/hide value, for bringing things on and off screen.

	Works on its own from Show(), Hide(), the Show and Hide pulses, or its two inputs.
	If op.AppStore exists, it also shows while an AppStore key has a given value.
	Appstorekey and Appstorevals can list several, separated by spaces, matched in pairs.
	It shows if any pair matches. Extra values belong to the last key.

	With Queuetransitions on, a call made mid-transition waits for it to finish.

	With Callbacksactive on, these run on the parent COMP if it has them, with this
	extension as the argument: On_show, On_will_show, On_showing, On_hide, On_will_hide,
	On_hidden.

	Never write to nodes in here: TouchDesigner copies a master's values to its clones.
	constant_out reads Output() instead, which is separate for each clone.
	"""

	SHOW = 'show'
	HIDE = 'hide'
	STATE = 'toggle_state'  # storage key
	EASINGS = _easings()

	def __init__(self, ownerComp: baseCOMP) -> None:
		self.ownerComp: baseCOMP = ownerComp
		self._running = tdu.Dependency(False)  # turns execute1 on only while there's work
		self._outputs = tdu.Dependency({})
		self._pending: Optional[Any] = None  # run() handle while a delay counts down
		self._pendingAction: Optional[str] = None
		self._queued: Optional[str] = None
		self._target = 0.0
		self._progress = 0.0  # 0 hidden to 1 shown, before easing
		self._duration = 0.5
		self._restore()
		self._updateOutputs()

	# ------------------------------------------------------------------
	# Public API
	# ------------------------------------------------------------------

	def Active(self) -> bool:
		"""True when shown or on the way there."""
		return self._target > 0

	def Show(self) -> None:
		self._start(self.SHOW)

	def Hide(self) -> None:
		self._start(self.HIDE)

	def SetValue(self, newVal: float) -> None:
		"""Move toward 0 or 1 now, without a delay or callback."""
		self._remember(newVal)
		self._moveTo(newVal)

	def Reset(self) -> None:
		"""Jump to hidden, without a transition or callbacks."""
		self._cancelPending()
		self._queued = None
		self._target = 0.0
		self._progress = 0.0
		self._remember(0)
		self._updateOutputs()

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

	def Output(self, name: str) -> float:
		"""Value of one output channel."""
		return self._outputs.val[name]

	@property
	def Running(self) -> bool:
		return self._running.val

	# ------------------------------------------------------------------
	# Keeping state when the extension restarts
	# ------------------------------------------------------------------

	def _remember(self, target: float) -> None:
		self.ownerComp.store(self.STATE, (os.getpid(), self.ownerComp.id, float(target), self._progress))

	def _restore(self) -> None:
		"""
		Pick up where the last instance left off. TouchDesigner restarts extensions when code
		is edited, and in every clone when the master reloads or its cooking is turned back on.
		State from an earlier launch, or from the comp this one was copied from, is ignored.
		"""
		processId, compId, target, progress = self.ownerComp.fetch(self.STATE, (0, 0, 0.0, 0.0), search=False)
		if (processId, compId) != (os.getpid(), self.ownerComp.id):
			return
		self._target = target
		self._progress = progress
		self._duration = (self.ownerComp.par.Showduration if target else self.ownerComp.par.Hideduration).eval()
		self._running.val = progress != target

	# ------------------------------------------------------------------
	# Transitions
	# ------------------------------------------------------------------

	def _moveTo(self, target: float) -> None:
		self._target = float(target)
		self._running.val = True

	def _start(self, action: str) -> None:
		par = self.ownerComp.par
		self._remember(action == self.SHOW)
		if self._pendingAction != action:
			self._cancelPending()
		if par.Queuetransitions.eval() and 0 < self._progress < 1:
			self._queued = action
			return
		self._queued = None
		showing = action == self.SHOW
		self._duration = (par.Showduration if showing else par.Hideduration).eval()
		if self._pending is None:
			delay = (par.Showdelay if showing else par.Hidedelay).eval()
			self._pendingAction = action
			self._pending = run('args[0](args[1])', self._delayDone, showing, delayMilliSeconds=delay * 1000)
		self._callback(action)
		if showing and self._progress > 0:
			self._callback('will_show')
		if not showing and self._progress < 1:
			self._callback('will_hide')

	def _delayDone(self, showing: bool) -> None:
		self._pending = None
		self._pendingAction = None
		self._moveTo(showing)

	def _cancelPending(self) -> None:
		if self._pending is not None:
			self._pending.kill()
		self._pending = None
		self._pendingAction = None

	def OnFrameEnd(self, seconds: float) -> None:
		"""Move the transition along by this many seconds. execute1 calls this while Running."""
		previous = self._progress
		step = seconds / self._duration if self._duration > 0 else 1.0
		remaining = self._target - previous
		self._progress = self._target if abs(remaining) <= step else previous + math.copysign(step, remaining)
		progress = self._progress

		pulses = []
		if previous == 0 and progress > 0:
			pulses.append('will_show')
		if previous < 1 and progress >= 1:
			pulses.append('showing')
		if previous == 1 and progress < 1:
			pulses.append('will_hide')
		if previous > 0 and progress <= 0:
			pulses.append('hidden')

		# Runs one extra frame after a pulse, to turn it off
		self._running.val = progress != self._target or bool(pulses)
		if 'showing' in pulses or 'hidden' in pulses:
			self._remember(progress)
		self._updateOutputs(pulses)
		for pulse in pulses:
			self._callback(pulse)
		if 'showing' in pulses:
			self.ownerComp.color = (0, 1, 0)
			self._runQueued(self.HIDE)
		if 'hidden' in pulses:
			self.ownerComp.color = (0, 0, 0)
			self._runQueued(self.SHOW)

	def _runQueued(self, action: str) -> None:
		if self._queued == action:
			self._start(action)

	def _updateOutputs(self, pulses: List[str] = []) -> None:
		t = self._progress
		ease = self.EASINGS.get(self.ownerComp.par.Easingfunc.eval(), self.EASINGS['linearTweenNorm'])
		eased = float(t) if t <= 0 or t >= 1 else ease(t)
		self._outputs.val = {
			'show': eased,
			'in_out': eased - 1 if self._target == 1 else 1 - eased,  # -1 to 0 on the way in, 0 to 1 on the way out
			'hide': 1 - eased,
			'visible': float(eased > 0),
			**{name: float(name in pulses) for name in ('will_show', 'showing', 'will_hide', 'hidden')},
		}

	def _callback(self, action: str) -> None:
		if not self.ownerComp.par.Callbacksactive.eval():
			return
		callback = getattr(self.ownerComp.parent(), f'On_{action}', None)
		if callback is not None:
			callback(self)

	# ------------------------------------------------------------------
	# AppStore (optional)
	# ------------------------------------------------------------------

	def StoreDat(self) -> Optional[DAT]:
		store = getattr(op, 'AppStore', None)
		return store.GetStoreDat() if store is not None else None

	def StoreChanged(self, dat: DAT) -> None:
		"""Show or hide to match AppStore. dat holds the rows for Appstorekey."""
		keys = self.ownerComp.par.Appstorekey.eval().split()
		values = self.ownerComp.par.Appstorevals.eval().split()
		if not keys:
			return
		keys += keys[-1:] * (len(values) - len(keys))
		if any(dat[key, 1] is not None and dat[key, 1].val == value for key, value in zip(keys, values)):
			self.Show()
		else:
			self.Hide()
