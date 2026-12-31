---
name: td-common-mistakes
description: TouchDesigner Python mistake-and-correction reference. Use this to avoid common TD API, parameter, and callback mistakes.
---

# TouchDesigner Python — Common Mistakes

Concrete mistake/correction pairs. Use this as an anti-hallucination reference when writing TD Python.

---

## 1. Importing `td`

**Wrong:**
```python
import td
import touchdesigner
```

**Correct:** `td`, `op`, `me`, `parent`, `ui`, `absTime` are pre-loaded globals. Never import them.

TD embeds its own Python interpreter. Standard library modules import normally, but to share code between DATs use `mod` (e.g., `mod.myModule.myFunction()`), not relative imports. Do not use `from td import *` or attempt to import TD globals from another module.

---

## 2. Inventing Parameter Names

**Wrong:**
```python
op('noise1').par.frequency       # Guessed — doesn't exist
op('moviefilein1').par.filename   # Guessed — actual name is 'file'
```

**Correct:** Parameter identifiers are the backtick names in the documentation (e.g., `roughness`, `resolutionw`, `file`). Always look them up — they are not consistently named and cannot be reliably guessed. For Text TOP font size, `par.fontsizex` is the canonical name; `par.fontsize` may exist as an alias in some builds, so verify on the parameter page.

---

## 3. Operator Dimensions via Parameters

**Wrong:**
```python
op('noise1').par.width
op('noise1').par.height
```

**Correct:**
```python
op('noise1').width     # Operator property — actual pixel width after cooking
op('noise1').height    # Operator property — actual pixel height
```

Resolution *parameters* exist (e.g., `par.resolutionw`, `par.resolutionh`) but they control the *requested* resolution. The `.width`/`.height` properties give you the *actual* cooked output dimensions.

---

## 4. DAT Cell Access with Double Indexing

**Wrong:**
```python
op('table1')[0][0]              # Python list-of-lists syntax — doesn't work
op('table1').row(0)[0]          # Not how TD works
```

**Correct:**
```python
op('table1')[0, 0].val          # Tuple indexing — row, col
op('table1')['name', 'col'].val # By header names
```

Always use `[row, col]` tuple syntax. Always append `.val` to read the cell's value as a string. To use it as a number, cast explicitly: `float(op('table1')[0, 0].val)` or `int(op('table1')[0, 0].val)`.

---

## 5. `.val` vs `.eval()`

**Common confusion:** `.val` and `.eval()` are treated as if they do completely different things when reading parameters.

**Correct:** For reading a parameter value, both `.val` and `.eval()` return the evaluated result. Prefer `.eval()` for clarity. The distinction matters when *setting*:

```python
# Reading — both work
op('noise1').par.roughness.eval()   # Preferred
op('noise1').par.roughness.val      # Also works

# Setting
op('noise1').par.roughness = 0.5        # Sets value
op('noise1').par.roughness.val = 0.5    # Same thing
op('noise1').par.roughness.expr = '...' # Sets expression string
```

`op()` returns `None` if the operator does not exist — it does not raise an exception. Always guard: `n = op('path'); if n is None: return`. Calling `.par`, `.width`, or any attribute on a `None` result raises `AttributeError`, not a TD-specific error.

---

## 6. Par Object Coercion

**Wrong:**
```python
result = round(op('noise1').par.roughness)      # Par object, not a number
x = op('noise1').par.tx + 10                    # Par + int — type error
```

**Correct:**
```python
result = round(op('noise1').par.roughness.eval())
x = op('noise1').par.tx.eval() + 10
```

`par.Name` returns a `Par` object, not a numeric value. Always call `.eval()` before arithmetic.

---

## 7. `me` Context Varies

**Wrong assumption:** `me` always refers to the same thing.

**Correct:** `me` depends on execution context:

| Context | `me` refers to |
|---------|---------------|
| Parameter expression | The operator owning the parameter |
| Text DAT script | The Text DAT itself |
| Execute DAT callback | The Execute DAT |
| Extension method | The COMP owning the extension |

Use explicit `op()` references when the context could be ambiguous.

---

## 8. Threading with TD Objects

**Wrong:**
```python
import threading
def worker():
    op('table1')[0, 0].val = 'updated'  # Crash or undefined behavior
threading.Thread(target=worker).start()
```

**Correct:** TouchDesigner operator access is **not thread-safe**. All operator reads/writes must happen on the main thread. For async work, use the global `run()` function with delays (not `td.run()`), or process data in the thread and pass results back via storage or a queue that the main thread reads. Violations of thread safety in TD often produce silent failures or non-deterministic crashes that do not surface as Python exceptions in the textport. If threading-related bugs are suspected, eliminate all `op()` access from worker threads as the first debugging step.

---

## 9. Pull-Based Cook Model

**Wrong assumption:** Setting a parameter immediately causes downstream operators to update.

**Correct:** TD uses a pull-based, demand-driven model. Operators only cook when their output is requested by something downstream (a viewer, a connected node, etc.). Setting a parameter marks the node dirty, but cooking happens later when demanded.

```python
op('noise1').par.roughness = 0.5
# noise1 has NOT cooked yet — it's just marked dirty
# It will cook when something downstream requests its output
```

To force immediate cooking: `op('noise1').cook(force=True)`.

---

## 10. GLSL Uniforms

**Wrong:** Assuming custom uniforms in a GLSL TOP are automatically available.

**Correct:** Custom uniforms must be declared in the shader AND the "Load Uniform Names" button must be pressed (or the parameter page refreshed) before uniform parameters appear on the operator. After loading, uniforms appear as parameters with their declared names.

---

## 11. Storing Operator References

**Wrong:**
```python
# In an extension __init__:
self.myNoise = op('noise1')     # Reference goes stale if op is deleted/renamed
```

**Correct:**
```python
# Look up fresh each time
def getNoiseValue(self):
    n = self.ownerComp.op('noise1')
    if n is not None:
        return n.par.roughness.eval()
```

Operator references can become invalid. For long-lived code, look up operators by path when needed, or guard against `None`.

---

## 12. Wrong Callback Signatures

**Wrong:**
```python
# CHOP Execute — missing parameters
def onValueChange(channel, val):
    pass

# Panel Execute — wrong parameters
def onOffToOn(panel, value, prev):
    pass
```

**Correct:** Callback signatures are exact. See [.ai/skills/td-python-patterns.md](.ai/skills/td-python-patterns.md) for the complete list. The three signatures below are illustrative only. Do not infer other callback signatures from these examples — always treat unlisted signatures as unknown and tell the user to verify in the documentation. Key signatures:

- CHOP Execute: `def onValueChange(channel, sampleIndex, val, prev)`
- Panel Execute: `def onOffToOn(panelValue)`
- DAT Execute: `def onTableChange(dat)`

---

## 13. Querying / Accessing Utility & Annotation Nodes

**Wrong:**
```python
# comment1 has its Utility parameter set to True
my_node = op('/project1/InstagramPreview/comment1')  # Evaluates to None!
nodes = op('/project1/InstagramPreview').ops('*')     # Skips utility nodes completely!
```

**Correct:**
```python
# Use parents .children list for direct children
nodes = op('/project1/InstagramPreview').children      # Includes ALL children including utilities!

# Or use findChildren with includeUtility=True explicitly
nodes = parent().findChildren(name='comment*', includeUtility=True)
my_node = nodes[0] if nodes else None
```

In TouchDesigner, both Comment boxes (`Shift+C`) and Annotation templates (`Shift+A` or `Shift+B`) are built as `annotateCOMP` operators and are classified as "Utility Nodes" (with their custom properties utility set to True internally). TouchDesigner hides utility-flagged nodes from standard direct paths like `op('path')` and generic glob lists. To query, locate, or programmatically delete them, always traverse `.children` or call `.findChildren(includeUtility=True)`.

---

## 14. Performance Misattributions: `cpuCookTime` alone is a False Metric

**Wrong:**
```python
# Sorting nodes strictly by raw cpuCookTime to find active bottlenecks
expensive_nodes = sorted(all_nodes, key=lambda n: n.cpuCookTime) # High noise/false readings!
```

**Correct:**
```python
# Track cook frequency (cooks/second) combined with cook timing to find active overhead
ms_per_second = cooks_per_second * node.cpuCookTime
```

`node.cpuCookTime` represents the duration of the **last measured cook** (in milliseconds) and is preserved statically. If a node (e.g. circles, geometry compilation, custom script loads) cooks exactly *once* during startup or edit, its `cpuCookTime` remains high (e.g. `200ms`) forever, even though its frametime cost on succeeding frames is absolute zero! 

In addition, running deep recursive queries (such as `findChildren`) on the main thread blocks execution. During this blockage, other active temporal structures (like audio devices or hardware controllers) get delayed, forcing their subsequent locks to stretch and causing their measured cook times to spike fictitiously. 

Always assess **Active Performance Overhead (ms/sec)** by profiling over a frame window, measuring delta `totalCooks` to determine cooking frequency alongside cook times.

---

## 15. Getting Delta Time / Frame Rate

**Wrong:**
```python
dt = scriptOp.time.deltaTime   # AttributeError: 'timeCOMP' has no attribute 'deltaTime'
dt = 1.0 / scriptOp.time.rate  # works but fragile — timeCOMP.rate reflects local timeline
```

**Correct:**
```python
dt = absTime.stepSeconds  # seconds elapsed between previous and current frame
```

`absTime` members: `.frame`, `.seconds`, `.step` (frames elapsed), `.stepSeconds` (seconds elapsed).
There is no `.rate` or `.deltaTime` — use `absTime.stepSeconds` for frame-rate-independent physics.

---

## 16. Live / Native Objects in OP Storage

**Mistake:** `comp.store('session', onnxruntime.InferenceSession(...))`, or storing Warp arrays, pymunk spaces, cv2 objects, threads, or `tdu.Matrix`/`tdu.Vector` without protection.

**Why it's risky:** every `project.save()` (Ctrl+S *and* autosave) runs `/sys/pickleUtils.prePickle`, which `copy.deepcopy`s **every op's storage dict**. Objects without real copy support get rebuilt via `__new__` with no initializer, and live handles (sessions, GPU buffers, threads) can't be meaningfully copied at all. This was investigated as a crash cause in haxlib (2026-10-10) but **not confirmed**: crashes continued after the fix. It's still bad practice, and wasteful on every save.

**Correct:** keep live objects as extension attributes (`self.session = ...`), which aren't saved, and put only plain data (numbers, strings, lists, dicts, OP references) in storage. haxlib's `Autosave.tox` (v1.2.0+) registers safe `copyreg` reducers for the `tdu` math types and prints a Textport warning naming any unsafe storage value before each save. See [docs/learnings/td-crash-dumps.md](docs/learnings/td-crash-dumps.md).

---

## 17. Doing Work Inside a WebSocket DAT Callback

**Wrong:**
```python
def onReceiveText(dat, rowIndex, message):
	table.appendRow([message])
	table.numRows   # cooks the table just written: remaining messages this frame are lost
```

**Correct:** append to a plain Python list and process it at frame end (Execute DAT `onFrameEnd`).
```python
def onReceiveText(dat, rowIndex, message):
	parent().ext.MyExt.inbox.append(message)
```

When several messages arrive in one frame, the callback runs once per message. If it makes a DAT cook (reading a table it just wrote, or reading the WebSocket DAT itself), TD skips the remaining callbacks for that frame, with no error. The rows still appear in the WebSocket DAT, so it looks fine. Measured in build 2025.33550: 200 of 200 messages arrived with a queue, 1-2 of 200 without.

---

## 18. Missing Comments and Network Boxes When Cleaning a Network

**Wrong:** `comp.children` leaves out comments and network boxes that are utility nodes, so a cleanup looks finished while they're still there.

**Correct:**
```python
comp.findChildren(type=annotateCOMP, includeUtility=True, depth=1)
```

After deleting or moving nodes, check each box's `enclosedOPs`: an empty list means it's probably left over.

---

## 19. Using absTime.frame in onFrameEnd

**Wrong:** "already ran this frame" checks that compare `absTime.frame` and also run from an Execute DAT's `onFrameEnd`. There, `absTime.frame` is already the next frame's number while CHOPs still hold this frame's values, so the next frame's real update gets skipped. Measured in build 2025.33550.

**Correct:** do the once-per-frame update from `onFrameStart`, where the frame number and the values match.

---

## 20. Filling a Project With Errors by Searching Parameter Values

**Wrong:** `findChildren(parValue='*name*')`, or looping over every parameter with `par.eval()`. Both evaluate parameters that only work during a cook, such as a Select DAT's row condition. The project then shows many errors like "Object undefined outside of cook", often on unrelated nodes.

**Correct:** read the text without evaluating it, on as few nodes as possible.
```python
for p in some_op.pars():
	text = p.expr if p.mode == ParMode.EXPRESSION else p.val
```

**If it happened:** nothing is broken, and the errors disappear when the project is reopened. To clear them now, run `cook(force=True)` on each node where `errors()` isn't empty. `clearScriptErrors()` doesn't clear them.

---

## 21. Writing to Nodes Inside a Clone Master

**Wrong:** an extension that sets `op('const_out').par.const0value` in a comp that has clones. TD copies the master's inner parameter values to every clone, so clones show the master's value.

**Correct:** make the inner parameter an expression that reads the extension, such as `parent().Output('show')`, and keep the value in a `tdu.Dependency`. Each clone then reads its own.

---

## 22. Keeping a List of Extension Instances

**Wrong:** a manager that stores extension objects passed to it, such as `self.listeners.append(listener)`. TD replaces the instance whenever its code or tox reloads, so the list fills with old ones. The list is also lost when the manager itself reloads.

**Correct:** find the COMPs when you need them, by tag or path, and read `comp.extensions` then. See "Finding Comps by Tag" in [.ai/skills/td-oop.md](.ai/skills/td-oop.md).

---

## 23. Setting an AppStore Key From Its Own Listener

**Wrong:** in a COMP tagged `AppStoreEveryChange`, an `On_score` method that always calls `op.AppStore.SetFloat('score', ...)`. Repeats count, so it runs again every frame.

**Correct:** set it only when it needs to change, or use the `AppStoreListener` tag, which ignores repeats of the same value.

---

## See Also

- [.ai/skills/td-skills.md](.ai/skills/td-skills.md) — Philosophy, retrieval strategy, class hierarchy
- [.ai/skills/td-python-patterns.md](.ai/skills/td-python-patterns.md) — Code patterns by task
