import json
import math
from typing import Any, List, Optional, Tuple


class AppStoreButtons:
	"""
	One or more buttons for an AppStore key, drawn as cells in a single List COMP.

	select: one button per item. Clicking sets the key to that item's value. Items come from
		the Values parameter, or if it's blank, from the key's shared list: for app_state,
		that's app_state_buttons. Any app or web page can publish it.
	toggle: one button that flips the key between 0 and 1, or True and False.
	pulse: one button that sets the key to 1 while pressed, then 0.

	A list is JSON, such as ["attract", {"title": "Play", "value": "gameplay"}].
	Values can also be written as: attract, gameplay
	"""

	LIST_SUFFIX = '_buttons'  # shared with <buttons-for-key> in oversite
	# The Tungsten theme, shared with ui-themes.css in oversite
	OFF_COLOR = (0.251, 0.208, 0.29, 1)
	ON_COLOR = (0.953, 0.851, 0.627, 1)
	TEXT_COLOR = (0.941, 0.91, 0.863, 1)
	ON_TEXT_COLOR = (0.165, 0.133, 0.188, 1)
	GAP = 4  # pixels between buttons
	FONT = 'Segoe UI'

	def __init__(self, ownerComp: baseCOMP) -> None:
		self.ownerComp: baseCOMP = ownerComp
		self._buttons = tdu.Dependency([])  # (title, value) pairs

	def onInitTD(self) -> None:
		# Wait a frame. While a project loads, the list's parameters can't read this extension yet
		run('args[0].valid and args[0].Refresh()', self.ownerComp, delayFrames=1)

	# ------------------------------------------------------------------
	# Layout, read by parameter expressions
	# ------------------------------------------------------------------

	@property
	def NumButtons(self) -> int:
		return len(self._buttons.val)

	@property
	def Cols(self) -> int:
		columns = self.ownerComp.par.Columns.eval()
		return max(1, min(columns or self.NumButtons, self.NumButtons))

	@property
	def Rows(self) -> int:
		return max(1, math.ceil(self.NumButtons / self.Cols))

	# In the list, every second row and column is an empty gap

	def SizeCol(self, col: int, attribs: Any) -> None:
		# Buttons stretch to fill, from a minimum size small enough for several rows
		attribs.colWidth = self.GAP if col % 2 else 1
		attribs.colStretch = col % 2 == 0

	def SizeRow(self, row: int, attribs: Any) -> None:
		attribs.rowHeight = self.GAP if row % 2 else 1
		attribs.rowStretch = row % 2 == 0

	# ------------------------------------------------------------------
	# Updates
	# ------------------------------------------------------------------

	def Refresh(self) -> None:
		"""Match the buttons and highlights to AppStore and the parameters."""
		buttons = self._readButtons()
		if buttons != self._buttons.val:
			self._buttons.val = buttons
		buttonList = self.ownerComp.op('list')
		for row in range(0, self.Rows * 2, 2):
			for col in range(0, self.Cols * 2, 2):
				self.DrawCell(row, col, buttonList.cellAttribs[row, col])

	def _readButtons(self) -> List[Tuple[str, Any]]:
		par = self.ownerComp.par
		key = par.Appstorekey.eval()
		if par.Buttontype.eval() != 'select':
			return [(par.Label.eval() or key, 1)]
		source = par.Values.eval().strip()
		if source and not source.startswith('['):
			return [(text, self._parseValue(text)) for text in map(str.strip, source.split(',')) if text]
		listKey = key + self.LIST_SUFFIX
		if not source and hasattr(op, 'AppStore'):
			source = op.AppStore.GetString(listKey)
		if not source:
			return []
		try:
			items = json.loads(source)
			if not isinstance(items, list):
				raise ValueError('not a list')
		except ValueError as e:
			print(f"[AppStoreButtons] Ignored a bad button list for '{key}' in {self.ownerComp.path}: {e}")
			return self._buttons.val
		return [self._parseItem(item) for item in items]

	def _parseItem(self, item: Any) -> Tuple[str, Any]:
		if isinstance(item, dict):
			value = item.get('value', item.get('title', ''))
			return str(item.get('title', value)), value
		return str(item), item

	def _parseValue(self, text: str) -> Any:
		"""Turn 2, 0.5, true and false into numbers and booleans. Anything else stays text."""
		try:
			value = json.loads(text)
		except ValueError:
			return text
		return value if isinstance(value, (bool, int, float)) else text

	# ------------------------------------------------------------------
	# Drawing and clicks, called by list_callbacks
	# ------------------------------------------------------------------

	def DrawCell(self, row: int, col: int, attribs: Any) -> None:
		if attribs is None:
			return
		button = self._buttonAt(row, col)
		title = button[0] if button else ''
		width = self.ownerComp.width / self.Cols
		height = self.ownerComp.height / self.Rows
		isOn = button is not None and self._isOn(button[1])
		attribs.text = title
		attribs.textColor = self.ON_TEXT_COLOR if isOn else self.TEXT_COLOR
		attribs.fontFace = self.FONT
		attribs.textJustify = JustifyType.CENTER
		attribs.fontSizeX = max(6, min(height * 0.4, width * 1.7 / max(1, len(title))))
		attribs.bgColor = (0, 0, 0, 0) if button is None else self.ON_COLOR if isOn else self.OFF_COLOR

	def CellPressed(self, row: int, col: int) -> None:
		button = self._buttonAt(row, col)
		if button is None:
			return
		buttonType = self.ownerComp.par.Buttontype.eval()
		if buttonType == 'toggle':
			key = self.ownerComp.par.Appstorekey.eval()
			isOn = op.AppStore.GetBoolean(key)
			isBoolean = op.AppStore.GetString(key).lower() in ('true', 'false')
			self._set(not isOn if isBoolean else int(not isOn))
		else:
			self._set(button[1])

	def CellReleased(self) -> None:
		if self.ownerComp.par.Buttontype.eval() == 'pulse':
			self._set(0)

	def _buttonAt(self, row: int, col: int) -> Optional[Tuple[str, Any]]:
		if row < 0 or col < 0 or row % 2 or col % 2:
			return None
		index = row // 2 * self.Cols + col // 2
		return self._buttons.val[index] if index < self.NumButtons else None

	def _isOn(self, value: Any) -> bool:
		if not hasattr(op, 'AppStore'):
			return False
		key = self.ownerComp.par.Appstorekey.eval()
		if self.ownerComp.par.Buttontype.eval() != 'select' or isinstance(value, bool):
			return op.AppStore.HasValue(key) and op.AppStore.GetBoolean(key) == bool(value)
		current = op.AppStore.GetString(key)
		try:
			return float(current) == float(value)  # 1 and 1.0 are the same
		except (ValueError, TypeError):
			return current == str(value)

	def _set(self, value: Any) -> None:
		key = self.ownerComp.par.Appstorekey.eval()
		broadcast = self.ownerComp.par.Broadcast.eval()
		if isinstance(value, bool):
			op.AppStore.SetBoolean(key, value, broadcast)
		elif isinstance(value, (int, float)):
			op.AppStore.SetFloat(key, value, broadcast)
		else:
			op.AppStore.SetString(key, value, broadcast)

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
