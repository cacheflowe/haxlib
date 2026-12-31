---
name: td-extension-template
description: Template and conventions for TouchDesigner COMP extensions. Use this when creating or refactoring extension classes with lifecycle and storage patterns.
---

# TouchDesigner Extension Template

Complete template for creating Python extensions attached to COMPs, with proper initialization, storage, lifecycle callbacks, and cleanup.

## Documentation

- [Extensions](https://derivative.ca/UserGuide/Extensions)
- [Experimental Extensions](https://derivative.ca/UserGuide/Experimental:Extensions)
- [TDStoreTools](https://derivative.ca/UserGuide/TDStoreTools)
- [TDFunctions](https://docs.derivative.ca/TDFunctions)
- [Dependency Class](https://derivative.ca/UserGuide/Dependency_Class)
- [CallbacksExt Extension](https://derivative.ca/UserGuide/CallbacksExt_Extension)

## Overview

Extensions in TouchDesigner allow you to attach Python classes to components, providing object-oriented programming capabilities. This template includes:
- Proper initialization with dependable properties
- Persistent storage using StorageManager
- Lifecycle callbacks (onInitTD, cleanup methods)
- AppStore listeners and AppStoreToggle callbacks
- Cleanup/disposal patterns for different TD versions

## Full Template

```python
from TDStoreTools import StorageManager
import TDFunctions as TDF
import tdu

class NewExtension:
	"""
	NewExtension description
	"""

	def __init__(self, ownerComp: baseCOMP):
		self.ownerComp: baseCOMP = ownerComp

		# Dependable properties — reset when extension is re-initialized
		TDF.createProperty(self, 'MyProp1', value=3, dependable=True, readOnly=False)
		self.MyProp2 = tdu.Dependency(3)

		# Update dependable props:
		# self.MyProp1 = 11
		# self.MyProp2.val = 5

		# StorageManager — persists between saves (survives file reload)
		self.stored = StorageManager(self, ownerComp, [
			{'name': 'ExampleProp', 'default': 13, 'readOnly': False,
			 'property': True, 'dependable': True},
		])
		self.ExampleProp = 14

		# AppStore calls the On_<key> methods below. Works whether or not AppStore exists
		ownerComp.tags.add('AppStoreListener')

	def onInitTD(self):
		"""Called after the extension is fully initialized and attached."""
		debug("onInitTD called")

	def Reset(self):
		"""Reset extension state."""
		return

	###################################################
	# AppStore listeners
	###################################################

	def On_app_state(self, key, value, type):
		"""Called when the AppStore key 'app_state' changes."""
		return

	###################################################
	# AppStoreToggle callbacks
	###################################################

	def On_show(self, toggle):
		self.Reset()

	def On_hidden(self, toggle):
		self.Reset()


	###################################################
	# Cleanup — handles both old and new TD versions
	###################################################

	def __delTD__(self):
		"""Pre-experimental cleanup (older TD versions)."""
		self.dispose()

	def onDestroyTD(self):
		"""Experimental cleanup (newer TD versions)."""
		self.dispose()

	def __del__(self):
		"""Called after onDestroyTD."""
		return

	def dispose(self):
		"""Centralized cleanup logic."""
		debug('[NewExtension] Cleaning up')
		# self.stored.clear()  # Uncomment to reset stored values
```

## Key Concepts

### Dependable Properties

Properties that trigger downstream updates when changed (like TD's dependency system):

```python
# Method 1: TDF.createProperty — creates a Python property with dependency tracking
TDF.createProperty(self, 'Scale', value=1.0, dependable=True, readOnly=False)
# Read: self.Scale -> 1.0
# Write: self.Scale = 2.0 (triggers dependents)

# Method 2: tdu.Dependency — lower-level, explicit .val access
self.MyDep = tdu.Dependency(5)
# Read: self.MyDep.val -> 5
# Write: self.MyDep.val = 10 (triggers dependents)
```

For complex objects (dicts, lists), use Deeply Dependable Collections from [TDStoreTools](https://derivative.ca/UserGuide/TDStoreTools#Deeply_Dependable_Collections).

### StorageManager

Persists values between saves. Because `__init__()` runs every time the extension reinitializes, normal instance variables reset on save. StorageManager solves this:

```python
self.stored = StorageManager(self, ownerComp, [
	{'name': 'Counter', 'default': 0, 'readOnly': False,
	 'property': True, 'dependable': True},
	{'name': 'Config', 'default': {}, 'readOnly': False,
	 'property': True, 'dependable': False},
])
```

Each entry creates a property on `self` backed by operator storage. `dependable: True` means changes trigger downstream cook.

### Lifecycle Methods

| Method | When Called |
|--------|-----------|
| `__init__(ownerComp)` | Extension created or re-initialized (every save) |
| `onInitTD()` | After extension is fully attached to component |
| `__delTD__()` | Pre-experimental cleanup on destroy/reinit |
| `onDestroyTD()` | Experimental cleanup on destroy/reinit |
| `__del__()` | Python garbage collection (after onDestroyTD) |

### AppStore Listeners

Tag the COMP `AppStoreListener`, then name a method `On_<key>` for each key it should react to. Use `AppStoreEveryChange` instead for triggers, where repeats count. See [.ai/skills/td-appstore.md](.ai/skills/td-appstore.md).

### AppStoreToggle Callbacks

These go on the toggle's parent COMP, and need the toggle's `Callbacksactive` on. Each gets the toggle's extension as its argument.

- **`On_show(toggle)`**: Called when the toggle is told to show, before any delay
- **`On_hidden(toggle)`**: Called when it has finished hiding

### Accessing Extensions

```python
# From within the COMP or its children
me.ext.NewExtension

# From anywhere
op('base1').ext.NewExtension
op('base1').ext.NewExtension.MyMethod()

# Check if ready
op('base1').extensionsReady  # True when compiled

# Re-initialize
op('base1').initializeExtensions()
```

### Externalizing Extension Files

Store `.py` files alongside `.tox` for version control:

```python
# Relative external file path to tox
parent().par.externaltox.eval().replace('.tox', '.py')
```

Put that expression in the extension Text DAT's `File` parameter and turn on `Sync to File`. Changes in VS Code auto-reload in TD.

- Name the `.tox`, `.py`, Text DAT and class the same.
- The `.py` is optional for anyone using the `.tox`. Without it, the DAT keeps its saved code. TD shows a "File not found for sync" warning if the comp's `externaltox` is set, and no warning if it's empty. A saved `.tox` doesn't store its own `externaltox`, so a dropped-in copy starts empty, but comps nested inside it keep theirs.
- If both exist, the `.py` wins. Save the `.tox` after editing the `.py`, or people who take only the `.tox` get old code.
- Clones follow the master's code, but not its extension parameters. Use `CreateClone()` below to make clones that have them.
- TD restarts the extension in every clone when the master's code or tox reloads, or its cooking is turned back on. Anything kept only in `self` is lost. `AppStoreToggle.py` shows how to keep it.

See [docs/TOOLS.md](docs/TOOLS.md) for the approach behind haxlib's tools.

### Create Clone Button

Paste this method into any extension that has `self.ownerComp`. It works for any COMP type and any number of extensions, and needs `from typing import Optional`.

```python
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
```

Then add the button:

1. Add a Pulse custom parameter named `Createclone`, labeled `Create Clone`.
2. Inside the comp, add a Parameter Execute DAT with `OP` = `..`, `Parameters` = `Createclone`, and `On Pulse` on:

```python
def onPulse(par):
	if par.name == 'Createclone':
		parent().CreateClone()
	return
```

The method is copied into each tool instead of imported, so each `.tox` still works alone. If you change it here, change it in the tools that have it: AppStoreToggle, AudioAmp, BeatBump, BeatSpeed and TriggerEveryXBeats.

## See Also

- [td-oop.md](td-oop.md) — OOP architecture concepts in TD
- [td-python-style.md](td-python-style.md) — Python coding conventions
- [td-python-patterns.md](td-python-patterns.md) — Code patterns (storage, extensions)
