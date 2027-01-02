import json
from typing import Any, Dict, List, Optional, Tuple


class AppStorePanel:
	"""
	A control panel for AppStore: titled groups of AppStoreButtons and AppStoreSlider clones.

	With a Table, the panel is built from it and the layout is published as JSON under the
	panel key, so other panels and web pages can draw the same controls. Without one, the
	panel follows whatever layout the key holds.

	Table columns: group, type, key, label, values, columns, min, max, step
	Only type and key are needed. A blank group continues the one above.

	Layout: [{"title": "Show", "controls": [{"type": "slider", "key": "volume", "max": 10}]}]
	"""

	# Layout field -> parameter on the control
	FIELDS = {'key': 'Appstorekey', 'label': 'Label', 'values': 'Values', 'columns': 'Columns', 'min': 'Min', 'max': 'Max', 'step': 'Step'}
	NUMBER_FIELDS = ('columns', 'min', 'max', 'step')
	TYPES = ('select', 'toggle', 'pulse', 'slider')
	SPACING = 8
	# The Tungsten theme, shared with ui-themes.css in oversite
	TITLE_HEIGHT = 30
	TITLE_SIZE = 21
	TITLE_COLOR = (0.941, 0.91, 0.863)
	FONT = 'Segoe UI'
	HEADING_HEIGHT = 16
	HEADING_SIZE = 13
	HEADING_COLOR = (0.702, 0.647, 0.71)
	PUBLISH_DELAY_FRAMES = 30  # after AppStore has loaded its saved values, which include an old layout

	def __init__(self, ownerComp: baseCOMP) -> None:
		self.ownerComp: baseCOMP = ownerComp
		self._isBuilt: bool = False  # so it builds again after loading, in case the saved controls are out of step

	def onInitTD(self) -> None:
		# Wait a frame, so the controls being cloned are ready too
		run('args[0].valid and args[0].Refresh()', self.ownerComp, delayFrames=1)
		run('args[0].valid and args[0].Publish()', self.ownerComp, delayFrames=self.PUBLISH_DELAY_FRAMES)

	# ------------------------------------------------------------------
	# Layout
	# ------------------------------------------------------------------

	def Refresh(self) -> None:
		"""Rebuild the controls if the layout has changed."""
		layout = self._readLayout()
		if layout is None:
			return
		controls = self.ownerComp.op('controls')
		built = json.dumps([layout, bool(self.ownerComp.par.Broadcast.eval())])
		if self._isBuilt and controls.fetch('built', None, search=False) == built:
			return
		if not self._mastersReady(layout):
			run('args[0].valid and args[0].Refresh()', self.ownerComp, delayFrames=1)
			return
		self._build(controls, layout)
		controls.store('built', built)
		self._isBuilt = True

	def _mastersReady(self, layout: List[Dict[str, Any]]) -> bool:
		"""False while a project is still loading the comps to copy. Missing ones are reported when building."""
		masters = [getattr(op, self._shortcutFor(control), None) for group in layout for control in group['controls']]
		return all(master is None or master.par['Appstorekey'] is not None for master in masters)

	def _shortcutFor(self, control: Dict[str, Any]) -> str:
		return 'AppStoreSlider2' if control['type'] == 'slider' else 'AppStoreButtons'

	def Publish(self) -> None:
		"""Share the table's layout under the panel key. Does nothing without a table."""
		layout = self._readLayout() if self.ownerComp.par.Table.eval() else None
		key = self.ownerComp.par.Panelkey.eval()
		if layout is None or not key or not hasattr(op, 'AppStore'):
			return
		if op.AppStore.GetString(key) != json.dumps(layout):
			op.AppStore.SetStringFromObj(key, layout, broadcast=self.ownerComp.par.Broadcast.eval())

	def TableChanged(self) -> None:
		self.Refresh()
		self.Publish()

	def _readLayout(self) -> Optional[List[Dict[str, Any]]]:
		"""The layout from the table or the key, or None if it can't be used."""
		table = self.ownerComp.par.Table.eval()
		key = self.ownerComp.par.Panelkey.eval()
		try:
			if table:
				layout = self._parseTable(table)
			else:
				layout = json.loads((op.AppStore.GetString(key) if hasattr(op, 'AppStore') else '') or '[]')
			self._check(layout)
			return layout
		except ValueError as e:
			print(f'[AppStorePanel] Ignored a bad layout from {table.path if table else repr(key)} in {self.ownerComp.path}: {e}')
			return None

	def _parseTable(self, table: tableDAT) -> List[Dict[str, Any]]:
		layout: List[Dict[str, Any]] = []
		if table.numRows == 0:
			return layout
		names = [cell.val.strip().lower() for cell in table.row(0)]
		for cells in table.rows()[1:]:
			row = {name: cell.val.strip() for name, cell in zip(names, cells)}
			if not row.get('type') and not row.get('key'):
				continue
			title = row.get('group', '')
			if not layout or (title and title != layout[-1]['title']):
				layout.append({'title': title, 'controls': []})
			control: Dict[str, Any] = {'type': row.get('type', '').lower()}
			for field in self.FIELDS:
				text = row.get(field, '')
				if text and field in self.NUMBER_FIELDS:
					number = float(text)
					control[field] = int(number) if number.is_integer() else number
				elif text:
					control[field] = self._parseValues(text) if field == 'values' else text
			layout[-1]['controls'].append(control)
		return layout

	def _parseValues(self, text: str) -> List[Any]:
		"""Turn 'a, 2, true' or a JSON list into a list, the same way AppStoreButtons reads it."""
		if text.startswith('['):
			return json.loads(text)
		values: List[Any] = []
		for item in filter(None, map(str.strip, text.split(','))):
			try:
				value = json.loads(item)
			except ValueError:
				value = item
			values.append(value if isinstance(value, (bool, int, float)) else item)
		return values

	def _check(self, layout: Any) -> None:
		if not isinstance(layout, list):
			raise ValueError('not a list of groups')
		for group in layout:
			if not isinstance(group, dict) or not isinstance(group.get('controls'), list):
				raise ValueError('a group has no list of controls')
			for control in group['controls']:
				if not isinstance(control, dict) or not control.get('key'):
					raise ValueError('a control has no key')
				if control.get('type') not in self.TYPES:
					raise ValueError(f"'{control['key']}' has type '{control.get('type', '')}', not {', '.join(self.TYPES)}")
				if not isinstance(control.get('values', []), list):
					raise ValueError(f"'{control['key']}' has values that aren't a list")
				for field in self.NUMBER_FIELDS:
					if not isinstance(control.get(field, 0), (int, float)):
						raise ValueError(f"'{control['key']}' has a {field} that isn't a number")

	# ------------------------------------------------------------------
	# Building
	# ------------------------------------------------------------------

	def _build(self, controls: COMP, layout: List[Dict[str, Any]]) -> None:
		for child in controls.children:
			child.destroy()
		for i, group in enumerate(layout):
			self._buildGroup(controls, i, group)

	def _buildGroup(self, controls: COMP, index: int, group: Dict[str, Any]) -> None:
		comp = controls.create(containerCOMP, f'group{index}')
		comp.nodeX, comp.nodeY = index * 200, 0
		comp.par.alignorder = index
		comp.par.hmode = 'fill'
		comp.par.align = 'verttb'
		comp.par.spacing = self.SPACING
		comp.par.h.expr = 'parent(2).StackHeight(me)'
		if group.get('title'):
			self._buildText(comp, 'title', group['title'], -1, self.TITLE_HEIGHT, self.TITLE_SIZE, self.TITLE_COLOR)
		for i, control in enumerate(group['controls']):
			if control['type'] == 'select':
				# Say what these buttons set. The other types show their own label
				text = control.get('label') or control['key']
				heading = self._buildText(comp, f'heading{i}', text, i - 0.5, self.HEADING_HEIGHT, self.HEADING_SIZE, self.HEADING_COLOR)
				heading.par.display.expr = f"op('control{i}').NumButtons > 0"
			self._buildControl(comp, i, control)

	def _buildText(self, groupComp: COMP, name: str, text: Any, order: float, height: int, size: int, color: Tuple[float, float, float]) -> COMP:
		comp = groupComp.create(textCOMP, name)
		for extra in (*comp.children, *comp.docked):
			extra.destroy()
		comp.par.text = str(text)
		comp.par.hmode = 'fill'
		comp.par.h = height
		comp.par.font = self.FONT
		comp.par.fontsizeunits = 'panelunits'
		comp.par.fontsize = size
		comp.par.alignx = 'left'
		comp.par.fontcolorr, comp.par.fontcolorg, comp.par.fontcolorb = color
		comp.par.alignorder = order
		return comp

	def _buildControl(self, groupComp: COMP, index: int, control: Dict[str, Any]) -> None:
		isSlider = control['type'] == 'slider'
		shortcut = self._shortcutFor(control)
		master = getattr(op, shortcut, None)
		if master is None:
			print(f"[AppStorePanel] '{control['key']}' needs op.{shortcut}, which isn't in this project")
			return
		# Copy, then clone. Inside a comp that's itself a clone, cloning alone doesn't add the custom parameters
		comp = groupComp.copy(master, name=f'control{index}')
		for parName in ('opshortcut', 'externaltox'):
			setattr(comp.par, parName, '')
		comp.par.clone.expr = f'op.{shortcut}'
		comp.nodeX, comp.nodeY = 0, -160 * (index + 1)
		for field, parName in self.FIELDS.items():
			par = comp.par[parName]
			if par is not None:
				value = control.get(field, par.default)
				setattr(comp.par, parName, json.dumps(value) if isinstance(value, list) else value)
		if not isSlider:
			comp.par.Buttontype = control['type']
		comp.par.Broadcast = self.ownerComp.par.Broadcast.eval()
		comp.par.alignorder = index
		comp.par.hmode = 'fill'
		comp.par.h.expr = 'parent(3).par.Rowheight' + ('' if isSlider else ' * me.Rows')

	def StackHeight(self, groupComp: COMP) -> float:
		"""Height of a group's visible controls. Read by each group's height parameter."""
		heights = [child.par.h.eval() for child in groupComp.findChildren(depth=1, type=PanelCOMP) if child.par.display.eval()]
		return sum(heights) + self.SPACING * max(0, len(heights) - 1)

	# ------------------------------------------------------------------
	# Copying
	# ------------------------------------------------------------------

	def CreateCopy(self, parentComp: Optional[COMP] = None) -> COMP:
		"""
		Make another panel with this one's settings, below it or inside parentComp.

		It's a copy, not a clone: clones would have their generated controls replaced by the
		master's. Copies still get script changes, since they share the .py file.
		"""
		source = self.ownerComp
		parentComp = parentComp or source.parent()
		ui.undo.startBlock('Create AppStorePanel copy')
		comp = parentComp.copy(source, name='AppStorePanel1')
		for parName in ('clone', 'opshortcut', 'externaltox'):
			comp.par[parName].val = ''
		comp.par.enableexternaltox = False
		script, sourceScript = comp.op('AppStorePanel'), source.op('AppStorePanel')  # copying drops the file link
		script.par.file = sourceScript.par.file.eval()
		script.par.syncfile = True
		column = [o for o in parentComp.children if o != comp and o.nodeX == source.nodeX]
		comp.nodeX = source.nodeX
		comp.nodeY = min([o.nodeY for o in column], default=source.nodeY) - comp.nodeHeight - 40
		comp.current = True
		ui.undo.endBlock()
		return comp
