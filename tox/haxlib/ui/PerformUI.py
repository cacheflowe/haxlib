from typing import Any, Optional

class PerformUI:
	"""
	PerformUI Extension Class

	Opens/closes the output window and toggles perform mode. The two are independent, so
	the output can stay open while authoring in the network editor.

	ui.performMode is the only source of truth: F1, Esc, the button and AppStore all
	change it, then the button and AppStore are updated from it.

	Works on its own. If op.AppStore exists, these keys also control it:
	- perform_toggle: on/off, always reflects the real perform mode
	- launch_window / close_window: send 1 to trigger, resets itself to 0
	"""

	PERFORM_TOGGLE = 'perform_toggle'
	LAUNCH_WINDOW = 'launch_window'
	CLOSE_WINDOW = 'close_window'

	STORE_RESET_DELAY_FRAMES = 10  # after App.Bootstrap has loaded saved values
	VERIFY_DELAY_FRAMES = 30

	def __init__(self, ownerComp: COMP) -> None:
		self.ownerComp = ownerComp
		self._performMode = tdu.Dependency(bool(ui.performMode))
		self._ownWrite: Optional[tuple] = None  # (value, frame) of our last perform_toggle write
		self.AddStoreListeners()
		run('args[0].ResetStore()', self, delayFrames=self.STORE_RESET_DELAY_FRAMES)

	# ===============================================
	# Startup
	# ===============================================

	def OnProjectStart(self) -> None:
		"""Called by execute_start when the project opens."""
		if self.ownerComp.par.Autolaunch.eval():
			self.LaunchAfterDelay()

	def LaunchAfterDelay(self) -> None:
		"""Open the output window and enter perform mode once the project has warmed up."""
		delay = self.ownerComp.par.Launchdelay.eval()
		print(f'[PerformUI] Launching output window and perform mode in {delay:g}s')
		run(f"op('{self.ownerComp.path}').LaunchOutputWindow(True)", delayFrames=max(1, int(delay * project.cookRate)))

	# ===============================================
	# Output window
	# ===============================================

	def LaunchOutputWindow(self, performMode: Optional[bool] = None) -> None:
		"""Open the output window. performMode: None leaves the current mode alone."""
		window = self._outputWindow()
		if window is not None:
			display = window.par.display.eval()
			if window.par.justifyoffsetto.eval() == 'specifydisplay' and display >= len(monitors):
				print(f'[PerformUI] Output window is set to display {display}, but only {len(monitors)} connected')
			window.par.winopen.pulse()
		if performMode is not None:
			self.SetPerformMode(performMode)

	def CloseOutputWindow(self) -> None:
		window = self._outputWindow()
		if window is not None:
			window.par.winclose.pulse()

	def _outputWindow(self) -> Optional[windowCOMP]:
		window = self.ownerComp.par.Outputwindow.eval()
		if window is None:
			print('[PerformUI] No output window: set the Output Window parameter to a Window COMP')
		return window

	# ===============================================
	# Perform mode
	# ===============================================

	@property
	def IsPerformMode(self) -> bool:
		"""Current perform mode. Reading this in a parameter expression makes it update."""
		return self._performMode.val

	def SetPerformMode(self, performMode: bool) -> None:
		if bool(ui.performMode) != performMode:
			ui.performMode = performMode
		# If TD refuses the change nothing else fires, so correct AppStore here
		run('args[0].SyncPerformMode()', self, delayFrames=self.VERIFY_DELAY_FRAMES)

	def TogglePerformMode(self) -> None:
		self.SetPerformMode(not ui.performMode)

	def SyncPerformMode(self) -> None:
		"""Update the button and AppStore from the real perform mode.

		Always reads the current mode. Acting on an earlier value makes AppStore and TD
		correct each other forever after a quick on/off.
		"""
		performMode = bool(ui.performMode)
		self._performMode.val = performMode
		store = self._store()
		if store is not None and store.GetBoolean(self.PERFORM_TOGGLE) != performMode:
			self._ownWrite = (performMode, absTime.frame)
			store.SetFloat(self.PERFORM_TOGGLE, 1 if performMode else 0)

	# ===============================================
	# Buttons
	# ===============================================

	def OnButton(self, name: str) -> None:
		"""Called by panelexec_buttons on press."""
		if name == 'button_launch':
			self.LaunchOutputWindow()
		elif name == 'button_close':
			self.CloseOutputWindow()
		elif name == 'button_perform':
			self.TogglePerformMode()

	# ===============================================
	# AppStore (optional)
	# ===============================================

	def _store(self) -> Any:
		return getattr(op, 'AppStore', None)

	def _isOn(self, value: Any) -> bool:
		return str(value).lower() in ('1', '1.0', 'true')

	def AddStoreListeners(self) -> None:
		store = self._store()
		if store is None:
			return
		for key in (self.PERFORM_TOGGLE, self.LAUNCH_WINDOW, self.CLOSE_WINDOW):
			store.AddListener(self, key)

	def ResetStore(self) -> None:
		"""Clear values saved by an earlier session: a leftover 1 would hide the next request."""
		self.SyncPerformMode()
		self._clearCommand(self.LAUNCH_WINDOW)
		self._clearCommand(self.CLOSE_WINDOW)

	def _clearCommand(self, key: str) -> None:
		store = self._store()
		if store is not None and store.GetBoolean(key):
			store.SetFloat(key, 0)

	def On_perform_toggle(self, key: str, value: Any, type: str) -> None:
		performMode = self._isOn(value)
		ownWrite, self._ownWrite = self._ownWrite, None
		if ownWrite and ownWrite[0] == performMode and absTime.frame - ownWrite[1] <= 1:
			return  # SyncPerformMode wrote this, it isn't a request
		self.SetPerformMode(performMode)

	def On_launch_window(self, key: str, value: Any, type: str) -> None:
		if self._isOn(value):
			self.LaunchOutputWindow()
			self._clearCommand(key)

	def On_close_window(self, key: str, value: Any, type: str) -> None:
		if self._isOn(value):
			self.CloseOutputWindow()
			self._clearCommand(key)
